"""Render the generated workflow dashboard from authoritative pipeline state."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from vietchronicle.batch.io import atomic_write_bytes, load_model
from vietchronicle.batch.models import OpenSpan, ProcessingContext
from vietchronicle.batch.paths import WorkflowPaths
from vietchronicle.batch.state import BatchStatus, PipelineState, StateError


RECENT_HISTORY_LIMIT = 10
FAILED_STATUSES = (
    BatchStatus.FAILED_RETRYABLE.value,
    BatchStatus.FAILED_TERMINAL.value,
)


class ProgressRenderError(RuntimeError):
    """Raised when state cannot be represented without a misleading dashboard."""


@dataclass(frozen=True, slots=True)
class _ProgressSnapshot:
    """One transactionally consistent read of the SQLite dashboard inputs."""

    schema_version: str
    run: sqlite3.Row
    checkpoint: sqlite3.Row
    batches: list[sqlite3.Row]
    context: ProcessingContext | None
    open_spans: list[OpenSpan]
    review_open_spans: list[OpenSpan]
    transitions: list[sqlite3.Row]
    validation_counts: list[sqlite3.Row]
    recent_validation_issues: list[sqlite3.Row]


def _markdown(value: object | None) -> str:
    """Escape a scalar for use in a Markdown table cell."""

    if value is None or value == "":
        return "—"
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace("|", "\\|")
        .replace("\r\n", "<br>")
        .replace("\n", "<br>")
        .replace("\r", "<br>")
    )


def _table(headers: tuple[str, ...], rows: list[tuple[object | None, ...]]) -> str:
    """Return a compact Markdown table, or an explicit empty marker."""

    if not rows:
        return "_None._"
    header = "| " + " | ".join(headers) + " |"
    separator = "| " + " | ".join("---" for _ in headers) + " |"
    body = [
        "| " + " | ".join(_markdown(value) for value in row) + " |"
        for row in rows
    ]
    return "\n".join([header, separator, *body])


def _read_context_payload(payload_json: str, *, source: str) -> ProcessingContext:
    """Validate a serialized context and add useful source information on failure."""

    try:
        return ProcessingContext.model_validate_json(payload_json)
    except Exception as exc:
        raise ProgressRenderError(f"invalid ProcessingContext in {source}: {exc}") from exc


def _require_provenance(record: object, run: sqlite3.Row, *, source: str) -> None:
    """Reject dashboard data belonging to another immutable source version."""

    expected = (
        run["document_id"],
        run["document_version_id"],
        run["source_sha256"],
    )
    actual = (
        getattr(record, "document_id", None),
        getattr(record, "document_version_id", None),
        getattr(record, "source_sha256", None),
    )
    if actual != expected:
        raise ProgressRenderError(f"{source} provenance does not match run {run['run_id']}")


def _fetch_snapshot(
    state: PipelineState,
    run_id: str,
    *,
    history_limit: int,
) -> _ProgressSnapshot:
    """Read all authoritative dashboard inputs under one SQLite transaction."""

    with state.read_connection() as connection:
        connection.execute("BEGIN")
        try:
            schema_row = connection.execute(
                "SELECT value FROM schema_metadata WHERE key = 'schema_version'"
            ).fetchone()
            if schema_row is None:
                raise ProgressRenderError("SQLite schema_version metadata is missing")
            run = connection.execute(
                "SELECT * FROM runs WHERE run_id = ?", (run_id,)
            ).fetchone()
            if run is None:
                raise StateError(f"run not found: {run_id}")
            checkpoint = connection.execute(
                "SELECT * FROM checkpoints WHERE run_id = ?", (run_id,)
            ).fetchone()
            if checkpoint is None:
                raise ProgressRenderError(f"checkpoint not found for run {run_id}")
            batches = connection.execute(
                "SELECT * FROM batches WHERE run_id = ? ORDER BY sequence_number",
                (run_id,),
            ).fetchall()
            context_row = connection.execute(
                """
                SELECT * FROM context_snapshots
                WHERE run_id = ?
                ORDER BY last_completed_page DESC, created_at DESC
                LIMIT 1
                """,
                (run_id,),
            ).fetchone()
            open_span_rows = connection.execute(
                """
                SELECT * FROM open_spans
                WHERE run_id = ? AND status = 'OPEN'
                ORDER BY created_at, open_span_id
                """,
                (run_id,),
            ).fetchall()
            review_open_span_rows = connection.execute(
                """
                SELECT * FROM open_spans
                WHERE run_id = ? AND status = 'REVIEW_REQUIRED'
                ORDER BY created_at, open_span_id
                """,
                (run_id,),
            ).fetchall()
            transitions = connection.execute(
                """
                SELECT * FROM batch_transitions
                WHERE run_id = ?
                ORDER BY transition_id DESC
                LIMIT ?
                """,
                (run_id, history_limit),
            ).fetchall()
            validation_counts = connection.execute(
                """
                SELECT severity, COUNT(*) AS issue_count,
                       SUM(CASE WHEN blocks_completion = 1 THEN 1 ELSE 0 END)
                           AS blocking_count
                FROM validation_issues
                WHERE run_id = ?
                GROUP BY severity
                ORDER BY CASE severity
                    WHEN 'ERROR' THEN 0 WHEN 'WARNING' THEN 1 ELSE 2 END
                """,
                (run_id,),
            ).fetchall()
            recent_validation_issues = connection.execute(
                """
                SELECT issue_id, batch_id, severity, code, message,
                       blocks_completion, created_at
                FROM validation_issues
                WHERE run_id = ?
                ORDER BY created_at DESC, issue_id
                LIMIT ?
                """,
                (run_id, history_limit),
            ).fetchall()
            connection.commit()
        except Exception:
            connection.rollback()
            raise

    context: ProcessingContext | None = None
    if context_row is not None:
        context = _read_context_payload(
            context_row["payload_json"],
            source=f"SQLite context snapshot {context_row['snapshot_id']}",
        )
        _require_provenance(context, run, source="SQLite context snapshot")
        if context_row["last_completed_page"] != checkpoint["last_completed_page"]:
            raise ProgressRenderError(
                "latest SQLite context snapshot and checkpoint disagree on "
                "last_completed_page"
            )
        if context.last_completed_page != checkpoint["last_completed_page"]:
            raise ProgressRenderError(
                "validated SQLite context payload and checkpoint disagree on "
                "last_completed_page"
            )

    open_spans: list[OpenSpan] = []
    for row in open_span_rows:
        try:
            span = OpenSpan.model_validate(json.loads(row["payload_json"]))
        except Exception as exc:
            raise ProgressRenderError(
                f"invalid OpenSpan in SQLite row {row['open_span_id']}: {exc}"
            ) from exc
        _require_provenance(span, run, source=f"OpenSpan {span.open_span_id}")
        if span.open_span_id != row["open_span_id"] or span.status != row["status"]:
            raise ProgressRenderError(
                f"OpenSpan row/payload mismatch for {row['open_span_id']}"
            )
        open_spans.append(span)

    review_open_spans: list[OpenSpan] = []
    for row in review_open_span_rows:
        try:
            span = OpenSpan.model_validate(json.loads(row["payload_json"]))
        except Exception as exc:
            raise ProgressRenderError(
                f"invalid review OpenSpan in SQLite row {row['open_span_id']}: {exc}"
            ) from exc
        _require_provenance(span, run, source=f"review OpenSpan {span.open_span_id}")
        if span.open_span_id != row["open_span_id"]:
            raise ProgressRenderError(
                f"review OpenSpan row/payload mismatch for {row['open_span_id']}"
            )
        review_open_spans.append(span)

    if context is not None:
        if context.open_spans != open_spans:
            raise ProgressRenderError(
                "authoritative context snapshot and open_spans table disagree "
                "on OpenSpan payloads"
            )

    return _ProgressSnapshot(
        schema_version=str(schema_row["value"]),
        run=run,
        checkpoint=checkpoint,
        batches=batches,
        context=context,
        open_spans=open_spans,
        review_open_spans=review_open_spans,
        transitions=transitions,
        validation_counts=validation_counts,
        recent_validation_issues=recent_validation_issues,
    )


def _projection_status(
    projection: ProcessingContext,
    snapshot: _ProgressSnapshot,
) -> tuple[str, ProcessingContext | None]:
    """Report projection freshness while keeping SQLite authoritative."""

    run = snapshot.run
    projection_provenance = (
        projection.document_id,
        projection.document_version_id,
        projection.source_sha256,
    )
    run_provenance = (
        run["document_id"],
        run["document_version_id"],
        run["source_sha256"],
    )
    if projection_provenance != run_provenance:
        return "DIFFERENT_RUN", snapshot.context

    if snapshot.context is None:
        if snapshot.checkpoint["last_completed_page"] != 0:
            raise ProgressRenderError(
                "checkpoint has advanced but no authoritative context snapshot exists"
            )
        if projection.last_completed_page != 0:
            return "AHEAD_OF_SQLITE", None
        return "SYNCHRONIZED_INITIAL", projection

    if projection.model_dump(mode="json") == snapshot.context.model_dump(mode="json"):
        return "SYNCHRONIZED", snapshot.context
    return "STALE_OR_UNCOMMITTED", snapshot.context


def _batch_rows(batches: list[sqlite3.Row], statuses: set[str]) -> list[sqlite3.Row]:
    return [row for row in batches if row["status"] in statuses]


def build_progress_markdown(
    paths: WorkflowPaths,
    *,
    run_id: str | None = None,
    history_limit: int = RECENT_HISTORY_LIMIT,
) -> str:
    """Build a dashboard using SQLite state plus a validated context projection."""

    if history_limit < 1:
        raise ValueError("history_limit must be at least 1")
    if not paths.database.is_file():
        raise ProgressRenderError(f"pipeline database does not exist: {paths.database}")
    if not paths.current_context.is_file():
        raise ProgressRenderError(
            f"current-context projection does not exist: {paths.current_context}"
        )

    try:
        projection = load_model(paths.current_context, ProcessingContext)
    except Exception as exc:
        raise ProgressRenderError(
            f"invalid current-context projection {paths.current_context}: {exc}"
        ) from exc
    state = PipelineState(paths.database)
    selected_run_id = run_id or state.latest_run_id()
    if selected_run_id is None:
        raise ProgressRenderError("no pipeline run exists")
    snapshot = _fetch_snapshot(
        state,
        selected_run_id,
        history_limit=history_limit,
    )
    projection_state, context = _projection_status(projection, snapshot)

    statuses: dict[str, int] = {}
    for batch in snapshot.batches:
        statuses[batch["status"]] = statuses.get(batch["status"], 0) + 1
    status_text = ", ".join(
        f"{status}: {count}" for status, count in sorted(statuses.items())
    ) or "none"
    active_batches = _batch_rows(
        snapshot.batches,
        {
            BatchStatus.CLAIMED.value,
            BatchStatus.PROCESSING.value,
            BatchStatus.EXTRACTED.value,
            BatchStatus.VALIDATED.value,
        },
    )
    active_text = ", ".join(
        f"{row['batch_id']} ({row['status']})" for row in active_batches
    ) or "none"
    pending = next(
        (row for row in snapshot.batches if row["status"] == BatchStatus.PENDING.value),
        None,
    )
    completed = _batch_rows(snapshot.batches, {BatchStatus.COMPLETED.value})
    review_required = _batch_rows(
        snapshot.batches, {BatchStatus.REVIEW_REQUIRED.value}
    )
    failed = _batch_rows(snapshot.batches, set(FAILED_STATUSES))

    structural_fields = (
        ("Section", "current_section"),
        ("Volume", "current_volume"),
        ("Chronicle", "current_chronicle"),
        ("Dynasty", "current_dynasty"),
        ("Ruler", "current_ruler"),
        ("Regnal era", "current_regnal_era"),
    )
    structural_rows = [
        (label, getattr(context, attribute) if context is not None else None)
        for label, attribute in structural_fields
    ]

    review_rows = [
        (
            row["batch_id"],
            f"{row['start_page']}–{row['end_page']}",
            row["attempt_count"],
            row["last_error"],
            row["updated_at"],
        )
        for row in review_required
    ]
    failed_rows = [
        (
            row["batch_id"],
            row["status"],
            f"{row['start_page']}–{row['end_page']}",
            row["attempt_count"],
            row["last_error"],
            row["updated_at"],
        )
        for row in failed
    ]
    open_span_rows = [
        (
            "ACTIVE",
            span.open_span_id,
            span.span_kind,
            span.start_page,
            span.last_seen_page,
            span.continuation_expected_page,
            span.originating_batch_id,
        )
        for span in snapshot.open_spans
    ]
    open_span_rows.extend(
        (
            "REVIEW_REQUIRED",
            span.open_span_id,
            span.span_kind,
            span.start_page,
            span.last_seen_page,
            span.continuation_expected_page,
            span.originating_batch_id,
        )
        for span in snapshot.review_open_spans
    )
    entity_rows = [
        (index, entity) for index, entity in enumerate(
            context.active_entities if context is not None else [], start=1
        )
    ]
    transition_rows = [
        (
            row["created_at"],
            row["batch_id"],
            row["from_status"],
            row["to_status"],
            row["worker_id"],
            row["note"],
        )
        for row in snapshot.transitions
    ]
    validation_rows = [
        (row["severity"], row["issue_count"], row["blocking_count"])
        for row in snapshot.validation_counts
    ]
    validation_issue_rows = [
        (
            row["created_at"],
            row["batch_id"],
            row["severity"],
            row["code"],
            "yes" if row["blocks_completion"] else "no",
            row["message"],
        )
        for row in snapshot.recent_validation_issues
    ]

    next_pending = (
        _table(
            ("Batch", "Pages", "Status", "Attempts"),
            [
                (
                    pending["batch_id"],
                    f"{pending['start_page']}–{pending['end_page']}",
                    pending["status"],
                    pending["attempt_count"],
                )
            ],
        )
        if pending is not None
        else "_None._"
    )
    last_completed_page = snapshot.checkpoint["last_completed_page"]
    next_page = last_completed_page + 1
    total_validation_issues = sum(row["issue_count"] for row in snapshot.validation_counts)
    total_blocking_issues = sum(
        row["blocking_count"] or 0 for row in snapshot.validation_counts
    )

    sections = [
        "# Persistent Batch Processing Progress",
        "",
        "> Generated atomically from SQLite and a validated `current_context.json`. "
        "Do not edit this file directly.",
        "",
        "## 1. Current state",
        "",
        _table(
            ("Field", "Value"),
            [
                ("Run ID", snapshot.run["run_id"]),
                ("Run status", snapshot.run["status"]),
                ("Workflow version", snapshot.run["workflow_version"]),
                ("SQLite schema version", snapshot.schema_version),
                ("Document ID", snapshot.run["document_id"]),
                ("Document version ID", snapshot.run["document_version_id"]),
                ("Source SHA-256", snapshot.run["source_sha256"]),
                ("Projection status", projection_state),
                ("Active batch", active_text),
                ("Batch statuses", status_text),
                ("State updated at", snapshot.run["updated_at"]),
            ],
        ),
        "",
        "## 2. Current structural context",
        "",
        _table(("Field", "Value"), structural_rows),
        "",
        "## 3. Last completed page",
        "",
        _table(
            ("Last completed page", "Next page", "Last batch", "Last fact ID"),
            [
                (
                    last_completed_page,
                    next_page,
                    snapshot.checkpoint["last_completed_batch_id"],
                    snapshot.checkpoint["last_fact_id"],
                )
            ],
        ),
        "",
        "## 4. Next pending batch",
        "",
        next_pending,
        "",
        "## 5. Completed batch count",
        "",
        f"**{len(completed)} of {len(snapshot.batches)} scheduled batches completed.**",
        "",
        "## 6. Review-required batches",
        "",
        _table(
            ("Batch", "Pages", "Attempts", "Last error", "Updated at"),
            review_rows,
        ),
        "",
        "## 7. Failed batches",
        "",
        _table(
            ("Batch", "Status", "Pages", "Attempts", "Last error", "Updated at"),
            failed_rows,
        ),
        "",
        "## 8. Open spans",
        "",
        _table(
            (
                "State",
                "Open span ID",
                "Kind",
                "Start",
                "Last seen",
                "Continue at",
                "Origin",
            ),
            open_span_rows,
        ),
        "",
        "## 9. Current active entities",
        "",
        _table(("#", "Entity"), entity_rows),
        "",
        "## 10. Recent batch history",
        "",
        _table(
            ("At", "Batch", "From", "To", "Worker", "Note"),
            transition_rows,
        ),
        "",
        "## 11. Validation summary",
        "",
        f"Total issues: **{total_validation_issues}**; blocking: "
        f"**{total_blocking_issues}**.",
        "",
        _table(("Severity", "Issues", "Blocking"), validation_rows),
        "",
        "### Recent validation issues",
        "",
        _table(
            ("At", "Batch", "Severity", "Code", "Blocking", "Message"),
            validation_issue_rows,
        ),
        "",
    ]
    return "\n".join(sections)


def render_progress(
    paths: WorkflowPaths,
    *,
    run_id: str | None = None,
    history_limit: int = RECENT_HISTORY_LIMIT,
) -> Path:
    """Atomically regenerate ``PROGRESS.md`` and return its path."""

    markdown = build_progress_markdown(
        paths,
        run_id=run_id,
        history_limit=history_limit,
    )
    atomic_write_bytes(paths.progress, markdown.encode("utf-8"))
    return paths.progress


__all__ = [
    "ProgressRenderError",
    "build_progress_markdown",
    "render_progress",
]
