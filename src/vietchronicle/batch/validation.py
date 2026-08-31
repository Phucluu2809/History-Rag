"""Cross-artifact validation and crash-safe batch finalization."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from pydantic import ValidationError as PydanticValidationError

from vietchronicle.batch import ids
from vietchronicle.batch.io import (
    append_jsonl_idempotent,
    atomic_write_model,
    finalize_staged_json,
    load_model,
    sha256_file,
)
from vietchronicle.batch.models import (
    BatchOutput,
    BatchPacket,
    EntityMention,
    EvidenceRecord,
    IssueSeverity,
    ProcessingContext,
    ReviewItem,
    SourceSpan,
    TemporalExpression,
    ValidationIssue,
    utc_now,
)
from vietchronicle.batch.paths import WorkflowPaths
from vietchronicle.batch.preparation import normalize_text
from vietchronicle.batch.review import render_manual_review_queue
from vietchronicle.batch.state import BatchStatus, PipelineState, ProvenanceMismatchError


class OutputValidationError(RuntimeError):
    """Raised when a candidate output fails schema or workflow validation."""

    def __init__(self, message: str, issue: ValidationIssue) -> None:
        super().__init__(message)
        self.issue = issue


@dataclass(frozen=True, slots=True)
class CommitResult:
    """Result of one bounded validate-and-commit operation."""

    batch_id: str
    status: BatchStatus
    checkpoint_advanced: bool
    output_path: Path | None
    message: str


def validate_completed_batch_artifacts(
    paths: WorkflowPaths,
    state: PipelineState,
    *,
    run_id: str,
    batch_id: str,
) -> Path:
    """Verify a completed batch's durable output and latest context projection."""

    batch = state.get_batch(run_id, batch_id)
    if BatchStatus(batch["status"]) != BatchStatus.COMPLETED:
        raise ValueError(f"batch is not COMPLETED: {batch_id}")
    if not batch["packet_path"] or not batch["packet_sha256"]:
        raise ProvenanceMismatchError("completed batch lacks registered packet artifact")
    packet_path = Path(batch["packet_path"])
    expected_packet_path = state.expected_packet_path(run_id, batch_id)
    if packet_path.resolve() != expected_packet_path.resolve():
        raise ProvenanceMismatchError("completed packet path is not deterministic")
    if not packet_path.is_file() or sha256_file(packet_path) != batch["packet_sha256"]:
        raise ProvenanceMismatchError("completed batch packet is missing or changed")
    packet = load_model(packet_path, BatchPacket)
    if not batch["output_path"] or not batch["output_sha256"]:
        raise ProvenanceMismatchError("completed batch lacks registered output artifact")
    output_path = Path(batch["output_path"])
    expected_output_path = state.expected_output_path(run_id, batch_id)
    if output_path.resolve() != expected_output_path.resolve():
        raise ProvenanceMismatchError("completed output path is not deterministic")
    if not output_path.is_file():
        raise ProvenanceMismatchError(
            f"completed output artifact is missing: {output_path}"
        )
    if sha256_file(output_path) != batch["output_sha256"]:
        raise ProvenanceMismatchError("completed output artifact hash mismatch")
    output = load_model(output_path, BatchOutput)
    if output.batch_id != batch_id or (
        output.document_id != batch["document_id"]
        or output.document_version_id != batch["document_version_id"]
        or output.source_sha256 != batch["source_sha256"]
    ):
        raise ProvenanceMismatchError("completed output artifact provenance mismatch")
    if (
        output.run_id != run_id
        or output.claim_worker_id != batch["claimed_by"]
        or output.claim_token != batch["claim_token"]
        or output.claim_attempt != batch["attempt_count"]
    ):
        raise ProvenanceMismatchError("completed output claim binding mismatch")
    validate_output_against_packet(packet, output, state=state, run_id=run_id)

    checkpoint = state.checkpoint(run_id)
    with state.read_connection() as connection:
        output_artifact = connection.execute(
            """
            SELECT * FROM artifacts
            WHERE run_id = ? AND batch_id = ? AND artifact_kind = 'batch_output'
              AND path = ? AND sha256 = ?
            """,
            (run_id, batch_id, str(output_path), batch["output_sha256"]),
        ).fetchone()
        if output_artifact is None:
            raise ProvenanceMismatchError(
                "completed output has no matching artifact registration"
            )
        if output_artifact["byte_size"] != output_path.stat().st_size:
            raise ProvenanceMismatchError("completed output artifact size mismatch")
        packet_artifact = connection.execute(
            """
            SELECT * FROM artifacts
            WHERE run_id = ? AND batch_id = ? AND artifact_kind = 'batch_packet'
              AND path = ? AND sha256 = ?
            """,
            (run_id, batch_id, str(packet_path), batch["packet_sha256"]),
        ).fetchone()
        if packet_artifact is None:
            raise ProvenanceMismatchError(
                "completed packet has no matching artifact registration"
            )
        if packet_artifact["byte_size"] != packet_path.stat().st_size:
            raise ProvenanceMismatchError("completed packet artifact size mismatch")
        expected_records = sorted(
            [
                *[(fact.fact_id, "FactUnit") for fact in output.facts],
                *[
                    (mention.entity_mention_id, "EntityMention")
                    for mention in output.entity_mentions
                ],
                *[
                    (expression.temporal_expression_id, "TemporalExpression")
                    for expression in output.temporal_expressions
                ],
                *[
                    (mention.event_mention_id, "EventMention")
                    for mention in output.event_mentions
                ],
            ]
        )
        actual_records = sorted(
            (row["record_id"], row["record_type"])
            for row in connection.execute(
                """
                SELECT record_id, record_type FROM generated_records
                WHERE run_id = ? AND batch_id = ?
                """,
                (run_id, batch_id),
            ).fetchall()
        )
        if actual_records != expected_records:
            raise ProvenanceMismatchError(
                "completed generated-record index differs from output"
            )
        if checkpoint["last_completed_batch_id"] == batch_id:
            snapshot = connection.execute(
                """
                SELECT * FROM context_snapshots
                WHERE run_id = ? AND snapshot_id = ? AND batch_id = ?
                """,
                (run_id, checkpoint["context_snapshot_id"], batch_id),
            ).fetchone()
            if snapshot is None:
                raise ProvenanceMismatchError(
                    "latest completed batch lacks its context snapshot"
                )
            context_path = Path(snapshot["context_path"])
            if context_path != paths.current_context or not context_path.is_file():
                raise ProvenanceMismatchError(
                    "latest current-context projection is missing or misplaced"
                )
            if sha256_file(context_path) != snapshot["content_sha256"]:
                raise ProvenanceMismatchError(
                    "latest current-context projection hash mismatch"
                )
            projection = load_model(context_path, ProcessingContext)
            snapshot_context = ProcessingContext.model_validate_json(
                snapshot["payload_json"]
            )
            if projection != snapshot_context or projection != output.next_context:
                raise ProvenanceMismatchError(
                    "latest current-context projection differs from SQLite snapshot"
                )
            expected_open_spans = {
                span.open_span_id: span.model_dump(mode="json")
                for span in output.open_spans
            }
            actual_open_spans = {
                row["open_span_id"]: json.loads(row["payload_json"])
                for row in connection.execute(
                    """
                    SELECT open_span_id, payload_json FROM open_spans
                    WHERE run_id = ? AND status = 'OPEN'
                    """,
                    (run_id,),
                ).fetchall()
            }
            if actual_open_spans != expected_open_spans:
                raise ProvenanceMismatchError(
                    "completed active OpenSpan state differs from output"
                )
            for open_span_id in output.resolved_open_span_ids:
                resolved = connection.execute(
                    "SELECT * FROM open_spans WHERE run_id = ? AND open_span_id = ?",
                    (run_id, open_span_id),
                ).fetchone()
                if resolved is None or (
                    resolved["status"] != "RESOLVED"
                    or resolved["resolved_by_batch_id"] != batch_id
                    or json.loads(resolved["resolved_by_fact_ids_json"])
                    != output.resolved_open_span_fact_ids[open_span_id]
                ):
                    raise ProvenanceMismatchError(
                        f"completed resolved OpenSpan mismatch: {open_span_id}"
                    )
    return output_path


def validate_output_against_packet(
    packet: BatchPacket,
    output: BatchOutput,
    *,
    state: PipelineState | None = None,
    run_id: str | None = None,
    source_page_count: int | None = None,
) -> None:
    """Enforce evidence, ownership, references, IDs, and open-span continuity."""

    if (
        output.document_id != packet.document_id
        or output.document_version_id != packet.document_version_id
        or output.source_sha256 != packet.source_sha256
    ):
        raise ValueError("output provenance differs from batch packet")
    if output.batch_id != packet.batch_id:
        raise ValueError("output batch_id differs from packet")
    if output.packet_content_hash != packet.content_hash:
        raise ValueError("output was built from a stale or different packet")
    if output.batch_context_id != packet.batch_context.batch_context_id:
        raise ValueError("output batch_context_id differs from packet")
    if output.input_context_id != packet.current_context.context_id:
        raise ValueError("output input_context_id differs from packet context")
    if output.target_page_range != packet.target_page_range:
        raise ValueError("output target page range differs from packet")
    if (
        output.run_id != packet.run_id
        or output.claim_worker_id != packet.claim_worker_id
        or output.claim_token != packet.claim_token
        or output.claim_attempt != packet.claim_attempt
    ):
        raise ProvenanceMismatchError(
            "output was not produced for the packet's current claim"
        )

    canonical_spans = {
        span.span_id: span.model_dump(mode="json") for span in packet.source_spans
    }
    for span in packet.current_context.evidence:
        canonical_spans.setdefault(span.span_id, span.model_dump(mode="json"))
    for incoming in packet.open_spans:
        for span in incoming.evidence:
            canonical_spans.setdefault(span.span_id, span.model_dump(mode="json"))

    records: list[EvidenceRecord] = [
        output,
        output.hierarchy_state,
        *output.facts,
        *output.entity_mentions,
        *output.temporal_expressions,
        *output.event_mentions,
        *output.open_spans,
        *output.validation_issues,
        *output.review_items,
        output.next_context,
    ]
    records.extend(
        fact.hierarchy_context
        for fact in output.facts
        if fact.hierarchy_context is not None
    )
    _register_derived_source_spans(packet, records, canonical_spans)
    for record in records:
        _validate_record_evidence(record, canonical_spans)

    target_start = packet.target_page_range.start_page
    target_end = packet.target_page_range.end_page
    owned_records: list[EvidenceRecord] = [
        *output.facts,
        *output.entity_mentions,
        *output.temporal_expressions,
        *output.event_mentions,
    ]
    for record in owned_records:
        if not record.evidence:
            raise ValueError(f"{type(record).__name__} has no evidence")
        ending_page = record.evidence[-1].page_number
        if not target_start <= ending_page <= target_end:
            raise ValueError(
                f"{type(record).__name__} violates ending_evidence_page ownership"
            )
        if isinstance(record, (EntityMention, TemporalExpression)) and not any(
            target_start <= span.page_number <= target_end
            and record.surface_text in span.raw_text
            for span in record.evidence
        ):
            raise ValueError(
                f"{type(record).__name__} surface_text has no target-page evidence"
            )

    local_entity_ids = {
        mention.entity_mention_id for mention in output.entity_mentions
    }
    local_temporal_ids = {
        expression.temporal_expression_id for expression in output.temporal_expressions
    }
    referenced_entity_ids = {
        reference
        for record in [*output.facts, *output.event_mentions]
        for reference in [*record.entity_mention_ids, *record.place_mention_ids]
    }
    referenced_temporal_ids = {
        reference
        for record in [*output.facts, *output.event_mentions]
        for reference in record.temporal_expression_ids
    }
    missing_references = [
        *[(record_id, "EntityMention") for record_id in referenced_entity_ids - local_entity_ids],
        *[
            (record_id, "TemporalExpression")
            for record_id in referenced_temporal_ids - local_temporal_ids
        ],
    ]
    if missing_references:
        if state is None or run_id is None:
            raise ValueError(
                "output references records that are neither local nor verifiably committed"
            )
        with state.read_connection() as connection:
            for record_id, record_type in missing_references:
                committed = connection.execute(
                    """
                    SELECT 1 FROM generated_records
                    WHERE run_id = ? AND record_id = ? AND record_type = ?
                    """,
                    (run_id, record_id, record_type),
                ).fetchone()
                if committed is None:
                    raise ValueError(
                        f"output references unknown {record_type}: {record_id}"
                    )

    incoming_ids = {span.open_span_id for span in packet.open_spans}
    outgoing_ids = {span.open_span_id for span in output.open_spans}
    resolved_ids = set(output.resolved_open_span_ids)
    if incoming_ids != (incoming_ids & outgoing_ids) | resolved_ids:
        missing = incoming_ids - outgoing_ids - resolved_ids
        raise ValueError(f"incoming OpenSpan was lost: {sorted(missing)}")
    if not resolved_ids.issubset(incoming_ids):
        raise ValueError("resolved_open_span_ids contains a non-incoming span")
    for resolved_id in resolved_ids:
        prior = next(
            span for span in packet.open_spans if span.open_span_id == resolved_id
        )
        prior_evidence_ids = [span.span_id for span in prior.evidence]
        resolving_fact = next(
            (
                fact
                for fact in output.facts
                if fact.evidence_span_ids[: len(prior_evidence_ids)]
                == prior_evidence_ids
                and target_start <= fact.evidence[-1].page_number <= target_end
            ),
            None,
        )
        if resolving_fact is None:
            raise ValueError(
                "resolved OpenSpan must be completed by a target-owned FactUnit "
                f"that preserves its evidence prefix: {resolved_id}"
            )
        declared_fact_ids = set(output.resolved_open_span_fact_ids[resolved_id])
        eligible_fact_ids = {
            fact.fact_id
            for fact in output.facts
            if fact.evidence_span_ids[: len(prior_evidence_ids)]
            == prior_evidence_ids
            and target_start <= fact.evidence[-1].page_number <= target_end
        }
        if not declared_fact_ids.issubset(eligible_fact_ids):
            raise ValueError(
                f"resolved OpenSpan declares non-resolving Fact IDs: {resolved_id}"
            )
    for open_span in output.open_spans:
        if open_span.open_span_id not in incoming_ids:
            if open_span.originating_batch_id != output.batch_id:
                raise ValueError("new OpenSpan must originate in the current batch")
            if not target_start <= open_span.start_page <= target_end:
                raise ValueError("new OpenSpan must begin in target pages")
            if not target_start <= open_span.last_seen_page <= target_end:
                raise ValueError("new OpenSpan evidence must stop in target pages")
            if open_span.continuation_expected_page <= target_end:
                raise ValueError(
                    "new OpenSpan must continue beyond the current target range"
                )
        else:
            prior = next(
                span
                for span in packet.open_spans
                if span.open_span_id == open_span.open_span_id
            )
            if open_span.start_page != prior.start_page:
                raise ValueError("continued OpenSpan changed its start_page")
            if open_span.originating_batch_id != prior.originating_batch_id:
                raise ValueError("continued OpenSpan changed its originating_batch_id")
            prior_ids = [span.span_id for span in prior.evidence]
            continued_ids = [span.span_id for span in open_span.evidence]
            if continued_ids[: len(prior_ids)] != prior_ids:
                raise ValueError("continued OpenSpan discarded or reordered evidence")
            new_evidence = open_span.evidence[len(prior_ids) :]
            if not new_evidence or not any(
                target_start <= span.page_number <= target_end
                for span in new_evidence
            ):
                raise ValueError(
                    "incoming OpenSpan must gain target-page evidence or be resolved"
                )
            if open_span.continuation_expected_page <= target_end:
                raise ValueError(
                    "continued OpenSpan must advance beyond the current target range"
                )

    if output.facts:
        expected_last_fact_id = output.facts[-1].fact_id
    else:
        expected_last_fact_id = packet.current_context.last_fact_id
    if output.next_context.last_fact_id != expected_last_fact_id:
        raise ValueError("next_context last_fact_id is not preserved correctly")
    if (
        source_page_count is not None
        and target_end == source_page_count
        and output.open_spans
        and not output.review_required
    ):
        raise ValueError(
            "source-EOF output cannot complete with an unreviewed outgoing OpenSpan"
        )

    all_ids = _all_deterministic_record_ids(output)
    if len(all_ids) != len(set(all_ids)):
        raise ValueError("duplicate deterministic ID across BatchOutput records")
    if state is not None:
        if run_id is None:
            raise ValueError("run_id required when checking committed IDs")
        with state.read_connection() as connection:
            for record_id in all_ids:
                existing = connection.execute(
                    """
                    SELECT * FROM generated_records
                    WHERE run_id = ? AND record_id = ?
                    """,
                    (run_id, record_id),
                ).fetchone()
                if (
                    existing is not None
                    and existing["batch_id"] != output.batch_id
                ):
                    raise ValueError(
                        f"deterministic record ID already owned by another batch: {record_id}"
                    )


def validate_and_commit(
    paths: WorkflowPaths,
    state: PipelineState,
    *,
    run_id: str,
    batch_id: str,
    worker_id: str,
    claim_token: str,
) -> CommitResult:
    """Resume a claim, validate its candidate, atomically publish, and commit."""

    batch = state.get_batch(run_id, batch_id)
    status = BatchStatus(batch["status"])
    if status == BatchStatus.COMPLETED:
        output_path = validate_completed_batch_artifacts(
            paths,
            state,
            run_id=run_id,
            batch_id=batch_id,
        )
        return CommitResult(
            batch_id=batch_id,
            status=status,
            checkpoint_advanced=False,
            output_path=output_path,
            message="batch already completed; idempotent no-op",
        )
    if batch["claimed_by"] != worker_id or batch["claim_token"] != claim_token:
        raise ProvenanceMismatchError("validate caller does not own original claim")
    if status not in {
        BatchStatus.PROCESSING,
        BatchStatus.EXTRACTED,
        BatchStatus.VALIDATED,
    }:
        raise ValueError(f"batch cannot validate from status {status}")

    packet_path = Path(cast(str, batch["packet_path"]))
    packet = load_model(packet_path, BatchPacket)
    if sha256_file(packet_path) != batch["packet_sha256"]:
        raise ProvenanceMismatchError("registered packet file hash mismatch")
    temporary_path = state.expected_temporary_output_path(run_id, batch_id)
    final_path = state.expected_output_path(run_id, batch_id)
    candidate_path = temporary_path
    if not candidate_path.exists() and status == BatchStatus.VALIDATED and final_path.exists():
        candidate_path = final_path
    if not candidate_path.exists():
        raise FileNotFoundError(f"Codex staged output not found: {temporary_path}")

    try:
        output = load_model(candidate_path, BatchOutput)
    except (PydanticValidationError, ValueError, TypeError) as exc:
        issue = validation_issue_for_exception(packet, "OUTPUT_SCHEMA_INVALID", exc)
        state.save_validation_issues(run_id, [issue])
        state.mark_failed(
            run_id,
            batch_id,
            retryable=True,
            error=str(exc),
            worker_id=worker_id,
            claim_token=claim_token,
        )
        append_jsonl_idempotent(
            paths.validation_issues,
            [issue.model_dump(mode="json")],
            "issue_id",
            keep_existing_on_id_conflict=True,
        )
        raise OutputValidationError(str(exc), issue) from exc

    if status == BatchStatus.PROCESSING:
        state.transition_batch(
            run_id,
            batch_id,
            BatchStatus.EXTRACTED,
            worker_id=worker_id,
            claim_token=claim_token,
            note="candidate output passed Pydantic schema validation",
        )
        status = BatchStatus.EXTRACTED
    try:
        validate_output_against_packet(
            packet,
            output,
            state=state,
            run_id=run_id,
            source_page_count=state.document_page_count(run_id),
        )
    except (ValueError, ProvenanceMismatchError) as exc:
        issue = validation_issue_for_exception(packet, "OUTPUT_INVARIANT_INVALID", exc)
        state.save_validation_issues(run_id, [issue])
        state.mark_failed(
            run_id,
            batch_id,
            retryable=True,
            error=str(exc),
            worker_id=worker_id,
            claim_token=claim_token,
        )
        append_jsonl_idempotent(
            paths.validation_issues,
            [issue.model_dump(mode="json")],
            "issue_id",
            keep_existing_on_id_conflict=True,
        )
        raise OutputValidationError(str(exc), issue) from exc

    if output.review_required:
        if status == BatchStatus.VALIDATED:
            raise ValueError("VALIDATED batch cannot newly become review-required")
        state.mark_review_required(
            run_id,
            output,
            worker_id=worker_id,
            claim_token=claim_token,
        )
        _persist_output_review_views(paths, state, run_id, output)
        return CommitResult(
            batch_id=batch_id,
            status=BatchStatus.REVIEW_REQUIRED,
            checkpoint_advanced=False,
            output_path=None,
            message="blocking review item; output remains staged",
        )

    if status == BatchStatus.EXTRACTED:
        state.mark_validated(
            run_id,
            batch_id,
            packet,
            output,
            worker_id=worker_id,
            claim_token=claim_token,
        )
        status = BatchStatus.VALIDATED

    try:
        if candidate_path == final_path:
            canonical_output = load_model(final_path, BatchOutput)
            atomic_write_model(final_path, canonical_output)
            output = canonical_output
        else:
            replace_stale_claim = _is_replaceable_stale_claim_output(
                final_path,
                packet,
                state,
                run_id=run_id,
            )
            output, _, _ = finalize_staged_json(
                temporary_path,
                final_path,
                BatchOutput,
                replace_uncommitted=replace_stale_claim,
            )
        finalize_context_projection(paths, output)
        advanced = state.commit_completed_batch(
            run_id,
            output,
            worker_id=worker_id,
            claim_token=claim_token,
        )
    except Exception as exc:
        issue = validation_issue_for_exception(packet, "OUTPUT_COMMIT_FAILED", exc)
        state.save_validation_issues(run_id, [issue])
        current = BatchStatus(state.get_batch(run_id, batch_id)["status"])
        if current == BatchStatus.VALIDATED:
            state.mark_failed(
                run_id,
                batch_id,
                retryable=True,
                error=str(exc),
                worker_id=worker_id,
                claim_token=claim_token,
            )
        append_jsonl_idempotent(
            paths.validation_issues,
            [issue.model_dump(mode="json")],
            "issue_id",
            keep_existing_on_id_conflict=True,
        )
        raise OutputValidationError(str(exc), issue) from exc
    _persist_output_review_views(paths, state, run_id, output)
    return CommitResult(
        batch_id=batch_id,
        status=BatchStatus.COMPLETED,
        checkpoint_advanced=advanced,
        output_path=final_path,
        message="validated output and context committed atomically to SQLite",
    )


def finalize_context_projection(paths: WorkflowPaths, output: BatchOutput) -> str:
    """Write exact current_context.json.tmp, validate it, then atomically replace."""

    temporary_context = paths.current_context.with_name("current_context.json.tmp")
    atomic_write_model(temporary_context, output.next_context)
    validated = load_model(temporary_context, type(output.next_context))
    if validated.model_dump(mode="json") != output.next_context.model_dump(mode="json"):
        raise ValueError("serialized current context changed during validation")
    os.replace(temporary_context, paths.current_context)
    return sha256_file(paths.current_context)


def _is_replaceable_stale_claim_output(
    final_path: Path,
    packet: BatchPacket,
    state: PipelineState,
    *,
    run_id: str,
) -> bool:
    """Allow replacement only for a valid orphan from an older claim attempt."""

    if not final_path.exists():
        return False
    try:
        existing = load_model(final_path, BatchOutput)
    except Exception:
        return False
    if (
        existing.batch_id != packet.batch_id
        or existing.document_id != packet.document_id
        or existing.document_version_id != packet.document_version_id
        or existing.source_sha256 != packet.source_sha256
        or existing.run_id != run_id
    ):
        return False
    stale_claim = (
        existing.claim_worker_id != packet.claim_worker_id
        or existing.claim_token != packet.claim_token
        or existing.claim_attempt != packet.claim_attempt
    )
    if not stale_claim:
        return False
    with state.read_connection() as connection:
        registered = connection.execute(
            """
            SELECT 1 FROM artifacts
            WHERE run_id = ? AND batch_id = ? AND artifact_kind = 'batch_output'
            """,
            (run_id, packet.batch_id),
        ).fetchone()
    return registered is None


def validation_issue_for_exception(
    packet: BatchPacket,
    code: str,
    error: Exception,
) -> ValidationIssue:
    """Build one bounded deterministic issue from a validation exception."""

    message = f"{type(error).__name__}: {str(error)[:1000]}"
    evidence = packet.target_pages[0].source_spans[:1]
    return ValidationIssue(
        document_id=packet.document_id,
        document_version_id=packet.document_version_id,
        source_sha256=packet.source_sha256,
        evidence=evidence,
        issue_id=ids.issue_id(
            packet.document_version_id,
            packet.batch_id,
            code,
            message,
            [span.span_id for span in evidence],
        ),
        batch_id=packet.batch_id,
        severity=IssueSeverity.ERROR,
        code=code,
        message=message,
        blocks_completion=True,
        details={"packet_content_hash": packet.content_hash},
        created_at=utc_now(),
    )


def _validate_record_evidence(
    record: EvidenceRecord,
    canonical_spans: dict[str, dict[str, object]],
) -> None:
    """Resolve embedded evidence exactly to the packet/incoming canonical spans."""

    locators: list[tuple[int, int, int, str]] = []
    for span in record.evidence:
        canonical = canonical_spans.get(span.span_id)
        if canonical is None:
            raise ValueError(
                f"{type(record).__name__} references evidence absent from packet: {span.span_id}"
            )
        if span.model_dump(mode="json") != canonical:
            raise ValueError(f"SourceSpan payload mismatch for {span.span_id}")
        locators.append(
            (span.page_number, span.start_char, span.end_char, span.span_id)
        )
    if locators != sorted(locators) or len(locators) != len(set(locators)):
        raise ValueError(
            f"{type(record).__name__} evidence is not unique canonical locator order"
        )


def _register_derived_source_spans(
    packet: BatchPacket,
    records: list[EvidenceRecord],
    canonical_spans: dict[str, dict[str, object]],
) -> None:
    """Accept precise worker spans only when they exactly slice a packet page."""

    pages = {
        page.page_number: page
        for page in [
            *packet.context_before,
            *packet.target_pages,
            *packet.context_after,
        ]
    }
    for record in records:
        for span in record.evidence:
            payload = span.model_dump(mode="json")
            existing = canonical_spans.get(span.span_id)
            if existing is not None:
                if existing != payload:
                    raise ValueError(
                        f"SourceSpan payload collision for {span.span_id}"
                    )
                continue
            page = pages.get(span.page_number)
            if page is None:
                raise ValueError(
                    f"derived SourceSpan page is absent from packet: {span.span_id}"
                )
            if (
                span.document_id != packet.document_id
                or span.document_version_id != packet.document_version_id
                or span.source_sha256 != packet.source_sha256
                or span.end_char > len(page.raw_text)
                or page.raw_text[span.start_char : span.end_char] != span.raw_text
                or normalize_text(span.raw_text) != span.normalized_text
            ):
                raise ValueError(
                    f"derived SourceSpan does not match packet page text: {span.span_id}"
                )
            canonical_spans[span.span_id] = payload
def _all_deterministic_record_ids(output: BatchOutput) -> list[str]:
    """Return every generated record ID that must be unique in an output."""

    return [
        output.output_id,
        output.hierarchy_state.hierarchy_state_id,
        *[fact.fact_id for fact in output.facts],
        *[
            mention.entity_mention_id
            for mention in output.entity_mentions
        ],
        *[
            expression.temporal_expression_id
            for expression in output.temporal_expressions
        ],
        *[
            mention.event_mention_id
            for mention in output.event_mentions
        ],
        *[span.open_span_id for span in output.open_spans],
        *[issue.issue_id for issue in output.validation_issues],
        *[item.review_item_id for item in output.review_items],
    ]


def _persist_output_review_views(
    paths: WorkflowPaths,
    state: PipelineState,
    run_id: str,
    output: BatchOutput,
) -> None:
    """Render idempotent JSONL views of issues and manual-review items."""

    if output.validation_issues:
        append_jsonl_idempotent(
            paths.validation_issues,
            [issue.model_dump(mode="json") for issue in output.validation_issues],
            "issue_id",
            keep_existing_on_id_conflict=True,
        )
    render_manual_review_queue(paths, state, run_id=run_id)
