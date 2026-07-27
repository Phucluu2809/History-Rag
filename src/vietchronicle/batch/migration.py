"""Idempotent claim-schema migration for already completed batch artifacts."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from vietchronicle.batch import ids
from vietchronicle.batch.io import (
    atomic_write_model,
    canonical_json_bytes,
    load_json,
    load_model,
    sha256_file,
)
from vietchronicle.batch.models import BatchOutput, BatchPacket, ProcessingContext
from vietchronicle.batch.paths import WorkflowPaths
from vietchronicle.batch.state import (
    BatchStatus,
    PipelineState,
    ProvenanceMismatchError,
    utc_now_iso,
)
from vietchronicle.batch.validation import (
    validate_completed_batch_artifacts,
    validate_output_against_packet,
)


@dataclass(frozen=True, slots=True)
class ArtifactMigrationResult:
    """Auditable result of one completed-artifact migration or repair."""

    run_id: str
    batch_id: str
    changed: bool
    packet_sha256: str
    output_sha256: str
    packet_content_hash: str


MIGRATION_KIND = "completed-claim-schema-v1"


def migrate_completed_claim_artifacts(
    paths: WorkflowPaths,
    *,
    run_id: str,
    batch_id: str,
    _fault_injector: Callable[[str], None] | None = None,
) -> ArtifactMigrationResult:
    """Migrate exactly one completed packet/output pair and repair DB metadata.

    The adapter reads legacy JSON as data, derives claim fields only from the
    authoritative batch row, validates staged current-schema models, atomically
    replaces each artifact, then updates all hash references in one SQLite
    transaction. Re-entry repairs a crash after either file replacement.
    """

    state = PipelineState(paths.database)
    if not paths.database.is_file():
        raise FileNotFoundError(f"authoritative state database is missing: {paths.database}")
    batch = state.get_batch(run_id, batch_id)
    if BatchStatus(batch["status"]) != BatchStatus.COMPLETED:
        raise ValueError("artifact migration is restricted to a COMPLETED batch")
    expected_packet = paths.packet_path(batch["start_page"], batch["end_page"])
    expected_output = paths.output_path(batch["start_page"], batch["end_page"])
    intent = _load_migration_intent(state, run_id, batch_id)
    if intent is not None and intent["status"] == "PREPARED":
        _assert_intent_scope(
            intent,
            batch,
            expected_packet=expected_packet,
            expected_output=expected_output,
        )
        _assert_reentry_file_hashes(intent, expected_packet, expected_output)
        state.initialize(
            reconcile_artifact_paths=(expected_packet, expected_output),
        )
    else:
        state.initialize()
    batch = state.get_batch(run_id, batch_id)
    if Path(batch["packet_path"]).resolve() != expected_packet.resolve():
        raise ProvenanceMismatchError("registered packet path is not deterministic")
    if Path(batch["output_path"]).resolve() != expected_output.resolve():
        raise ProvenanceMismatchError("registered output path is not deterministic")
    if not expected_packet.is_file() or not expected_output.is_file():
        raise FileNotFoundError("completed packet/output pair is incomplete")

    before_checkpoint = dict(state.checkpoint(run_id))
    with state.read_connection() as connection:
        before_transition_count = connection.execute(
            "SELECT COUNT(*) FROM batch_transitions WHERE run_id = ?",
            (run_id,),
        ).fetchone()[0]

    packet_data = _require_object(load_json(expected_packet), expected_packet)
    output_data = _require_object(load_json(expected_output), expected_output)
    binding = {
        "run_id": run_id,
        "claim_worker_id": batch["claimed_by"],
        "claim_token": batch["claim_token"],
        "claim_attempt": batch["attempt_count"],
    }
    if not all(binding.values()):
        raise ProvenanceMismatchError("completed batch lacks authoritative claim binding")
    _assert_existing_binding(packet_data, binding, "packet")
    _assert_existing_binding(output_data, binding, "output")

    packet_data.update(binding)
    packet_data["output_schema"] = BatchOutput.model_json_schema(mode="validation")
    packet_data["content_hash"] = ids.packet_hash(packet_data)
    packet = BatchPacket.model_validate(packet_data)
    output_data.update(binding)
    output_data.setdefault("resolved_open_span_fact_ids", {})
    output_data["packet_content_hash"] = packet.content_hash
    output = BatchOutput.model_validate(output_data)
    validate_output_against_packet(packet, output, state=state, run_id=run_id)
    _assert_authoritative_output_identity(state, run_id, batch_id, output)

    before_ids = _knowledge_ids(output_data)
    after_ids = _knowledge_ids(output.model_dump(mode="json"))
    if before_ids != after_ids:
        raise ProvenanceMismatchError("migration would change knowledge-record IDs")

    packet_bytes = canonical_json_bytes(packet.model_dump(mode="json"))
    output_bytes = canonical_json_bytes(output.model_dump(mode="json"))
    files_already_current = (
        expected_packet.read_bytes() == packet_bytes
        and expected_output.read_bytes() == output_bytes
    )
    packet_sha256 = ids.sha256_text(packet_bytes.decode("utf-8"))
    output_sha256 = ids.sha256_text(output_bytes.decode("utf-8"))
    if intent is not None and intent["status"] == "PREPARED":
        if (
            intent["new_packet_sha256"] != packet_sha256
            or intent["new_output_sha256"] != output_sha256
        ):
            raise ProvenanceMismatchError(
                "prepared migration target hashes differ from reconstructed artifacts"
            )
    metadata_current = _metadata_is_current(
        state,
        run_id,
        batch_id,
        expected_packet,
        packet_sha256,
        len(packet_bytes),
        expected_output,
        output_sha256,
        len(output_bytes),
    )
    if files_already_current and metadata_current:
        validate_completed_batch_artifacts(
            paths, state, run_id=run_id, batch_id=batch_id
        )
        return ArtifactMigrationResult(
            run_id=run_id,
            batch_id=batch_id,
            changed=False,
            packet_sha256=packet_sha256,
            output_sha256=output_sha256,
            packet_content_hash=packet.content_hash,
        )
    if intent is None:
        intent = _prepare_migration_intent(
            state,
            batch,
            expected_packet=expected_packet,
            expected_output=expected_output,
            new_packet_sha256=packet_sha256,
            new_output_sha256=output_sha256,
        )
    elif intent["status"] != "PREPARED":
        raise ProvenanceMismatchError(
            "completed migration journal conflicts with non-current artifact metadata"
        )

    packet_temporary = expected_packet.with_name(
        f"{expected_packet.stem}.migration.tmp.json"
    )
    output_temporary = expected_output.with_name(
        f"{expected_output.stem}.migration.tmp.json"
    )
    atomic_write_model(packet_temporary, packet)
    staged_packet = load_model(packet_temporary, BatchPacket)
    atomic_write_model(output_temporary, output)
    staged_output = load_model(output_temporary, BatchOutput)
    validate_output_against_packet(
        staged_packet, staged_output, state=state, run_id=run_id
    )
    os.replace(packet_temporary, expected_packet)
    if _fault_injector is not None:
        _fault_injector("after_packet_replace")
    os.replace(output_temporary, expected_output)
    if _fault_injector is not None:
        _fault_injector("after_output_replace")

    actual_packet_sha256 = sha256_file(expected_packet)
    actual_output_sha256 = sha256_file(expected_output)
    if (
        actual_packet_sha256 != intent["new_packet_sha256"]
        or actual_output_sha256 != intent["new_output_sha256"]
    ):
        raise ProvenanceMismatchError(
            "published migration artifacts differ from journal target hashes"
        )
    packet_artifact_id = ids.artifact_id(
        batch_id, "batch_packet", actual_packet_sha256
    )
    output_artifact_id = ids.artifact_id(
        batch_id, "batch_output", actual_output_sha256
    )
    with state.transaction(immediate=True) as connection:
        current = connection.execute(
            "SELECT * FROM batches WHERE run_id = ? AND batch_id = ?",
            (run_id, batch_id),
        ).fetchone()
        if current is None or current["status"] != BatchStatus.COMPLETED:
            raise ProvenanceMismatchError("batch changed during artifact migration")
        connection.execute(
            """
            UPDATE batches SET packet_sha256 = ?, output_sha256 = ?
            WHERE run_id = ? AND batch_id = ?
            """,
            (actual_packet_sha256, actual_output_sha256, run_id, batch_id),
        )
        _update_artifact_row(
            connection,
            run_id,
            batch_id,
            "batch_packet",
            packet_artifact_id,
            expected_packet,
            actual_packet_sha256,
        )
        _update_artifact_row(
            connection,
            run_id,
            batch_id,
            "batch_output",
            output_artifact_id,
            expected_output,
            actual_output_sha256,
        )
        connection.execute(
            """
            UPDATE checkpoints SET output_artifact_id = ?
            WHERE run_id = ? AND last_completed_batch_id = ?
            """,
            (output_artifact_id, run_id, batch_id),
        )
        cursor = connection.execute(
            """
            UPDATE artifact_migrations
            SET status = 'COMPLETED', completed_at = ?
            WHERE migration_id = ? AND status = 'PREPARED'
            """,
            (utc_now_iso(), intent["migration_id"]),
        )
        if cursor.rowcount != 1:
            raise ProvenanceMismatchError(
                "migration journal was not PREPARED during metadata commit"
            )

    after_checkpoint = dict(state.checkpoint(run_id))
    for key in (
        "last_completed_page",
        "last_completed_batch_id",
        "last_fact_id",
        "context_snapshot_id",
        "updated_at",
    ):
        if after_checkpoint[key] != before_checkpoint[key]:
            raise ProvenanceMismatchError(f"migration changed checkpoint field {key}")
    with state.read_connection() as connection:
        after_transition_count = connection.execute(
            "SELECT COUNT(*) FROM batch_transitions WHERE run_id = ?",
            (run_id,),
        ).fetchone()[0]
    if after_transition_count != before_transition_count:
        raise ProvenanceMismatchError("migration changed transition history")
    validate_completed_batch_artifacts(paths, state, run_id=run_id, batch_id=batch_id)
    return ArtifactMigrationResult(
        run_id=run_id,
        batch_id=batch_id,
        changed=True,
        packet_sha256=actual_packet_sha256,
        output_sha256=actual_output_sha256,
        packet_content_hash=packet.content_hash,
    )


def _load_migration_intent(
    state: PipelineState,
    run_id: str,
    batch_id: str,
) -> sqlite3.Row | None:
    """Read a durable migration journal row before artifact verification."""

    try:
        with state.read_connection() as connection:
            return connection.execute(
                """
                SELECT * FROM artifact_migrations
                WHERE run_id = ? AND batch_id = ? AND migration_kind = ?
                """,
                (run_id, batch_id, MIGRATION_KIND),
            ).fetchone()
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc).lower():
            raise
        return None


def _assert_intent_scope(
    intent: sqlite3.Row,
    batch: sqlite3.Row,
    *,
    expected_packet: Path,
    expected_output: Path,
) -> None:
    """Bind a pending journal to the exact authoritative batch and paths."""

    if (
        intent["document_version_id"] != batch["document_version_id"]
        or intent["source_sha256"] != batch["source_sha256"]
        or Path(intent["packet_path"]).resolve() != expected_packet.resolve()
        or Path(intent["output_path"]).resolve() != expected_output.resolve()
        or intent["old_packet_sha256"] != batch["packet_sha256"]
        or intent["old_output_sha256"] != batch["output_sha256"]
    ):
        raise ProvenanceMismatchError(
            "prepared migration journal differs from authoritative batch metadata"
        )


def _assert_reentry_file_hashes(
    intent: sqlite3.Row,
    packet_path: Path,
    output_path: Path,
) -> None:
    """Allow only the three ordered file states created by the migration."""

    if not packet_path.is_file() or not output_path.is_file():
        raise FileNotFoundError("prepared migration artifact pair is incomplete")
    actual = (sha256_file(packet_path), sha256_file(output_path))
    allowed = {
        (intent["old_packet_sha256"], intent["old_output_sha256"]),
        (intent["new_packet_sha256"], intent["old_output_sha256"]),
        (intent["new_packet_sha256"], intent["new_output_sha256"]),
    }
    if actual not in allowed:
        raise ProvenanceMismatchError(
            "artifact hashes do not match a journaled migration crash window"
        )


def _prepare_migration_intent(
    state: PipelineState,
    batch: sqlite3.Row,
    *,
    expected_packet: Path,
    expected_output: Path,
    new_packet_sha256: str,
    new_output_sha256: str,
) -> sqlite3.Row:
    """Persist old/new hashes before the first atomic file replacement."""

    old_packet_sha256 = batch["packet_sha256"]
    old_output_sha256 = batch["output_sha256"]
    if not old_packet_sha256 or not old_output_sha256:
        raise ProvenanceMismatchError(
            "completed batch lacks registered pre-migration hashes"
        )
    migration_id = ids.deterministic_id(
        "artifact-migration",
        [
            batch["run_id"],
            batch["batch_id"],
            MIGRATION_KIND,
            old_packet_sha256,
            new_packet_sha256,
            old_output_sha256,
            new_output_sha256,
        ],
    )
    with state.transaction(immediate=True) as connection:
        current = connection.execute(
            "SELECT * FROM batches WHERE run_id = ? AND batch_id = ?",
            (batch["run_id"], batch["batch_id"]),
        ).fetchone()
        if current is None or (
            current["status"] != BatchStatus.COMPLETED
            or current["packet_sha256"] != old_packet_sha256
            or current["output_sha256"] != old_output_sha256
        ):
            raise ProvenanceMismatchError(
                "batch changed before migration journal creation"
            )
        connection.execute(
            """
            INSERT INTO artifact_migrations(
                migration_id, run_id, batch_id, migration_kind,
                document_version_id, source_sha256, packet_path, output_path,
                old_packet_sha256, new_packet_sha256,
                old_output_sha256, new_output_sha256,
                status, created_at, completed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PREPARED', ?, NULL)
            """,
            (
                migration_id,
                batch["run_id"],
                batch["batch_id"],
                MIGRATION_KIND,
                batch["document_version_id"],
                batch["source_sha256"],
                str(expected_packet),
                str(expected_output),
                old_packet_sha256,
                new_packet_sha256,
                old_output_sha256,
                new_output_sha256,
                utc_now_iso(),
            ),
        )
        return connection.execute(
            "SELECT * FROM artifact_migrations WHERE migration_id = ?",
            (migration_id,),
        ).fetchone()


def _assert_authoritative_output_identity(
    state: PipelineState,
    run_id: str,
    batch_id: str,
    output: BatchOutput,
) -> None:
    """Prove that migration changes schema only, never committed knowledge."""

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
    with state.read_connection() as connection:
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
                "migration output IDs differ from authoritative generated_records"
            )
        checkpoint = connection.execute(
            "SELECT * FROM checkpoints WHERE run_id = ?", (run_id,)
        ).fetchone()
        if checkpoint is None or (
            checkpoint["last_completed_batch_id"] != batch_id
            or checkpoint["last_completed_page"] != output.target_page_range.end_page
            or checkpoint["last_fact_id"] != output.next_context.last_fact_id
        ):
            raise ProvenanceMismatchError(
                "artifact migration is limited to the checkpoint's latest batch"
            )
        snapshot = connection.execute(
            """
            SELECT * FROM context_snapshots
            WHERE run_id = ? AND batch_id = ? AND snapshot_id = ?
            """,
            (run_id, batch_id, checkpoint["context_snapshot_id"]),
        ).fetchone()
        if snapshot is None:
            raise ProvenanceMismatchError(
                "migration batch lacks its authoritative context snapshot"
            )
        snapshot_context = ProcessingContext.model_validate_json(
            snapshot["payload_json"]
        )
        if snapshot_context != output.next_context:
            raise ProvenanceMismatchError(
                "migration output context differs from authoritative snapshot"
            )
        for open_span in output.open_spans:
            row = connection.execute(
                "SELECT * FROM open_spans WHERE run_id = ? AND open_span_id = ?",
                (run_id, open_span.open_span_id),
            ).fetchone()
            if row is None or (
                row["status"] != "OPEN"
                or row["originating_batch_id"] != open_span.originating_batch_id
                or json.loads(row["payload_json"])
                != open_span.model_dump(mode="json")
            ):
                raise ProvenanceMismatchError(
                    f"migration OpenSpan differs from authoritative state: "
                    f"{open_span.open_span_id}"
                )
        for open_span_id in output.resolved_open_span_ids:
            row = connection.execute(
                "SELECT * FROM open_spans WHERE run_id = ? AND open_span_id = ?",
                (run_id, open_span_id),
            ).fetchone()
            if row is None or (
                row["status"] != "RESOLVED"
                or row["resolved_by_batch_id"] != batch_id
                or json.loads(row["resolved_by_fact_ids_json"])
                != output.resolved_open_span_fact_ids[open_span_id]
            ):
                raise ProvenanceMismatchError(
                    f"resolved OpenSpan migration mismatch: {open_span_id}"
                )


def _require_object(value: object, path: Path) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"artifact must contain a JSON object: {path}")
    return dict(value)


def _assert_existing_binding(
    payload: dict[str, object], binding: dict[str, object], label: str
) -> None:
    for key, expected in binding.items():
        existing = payload.get(key)
        if existing is not None and existing != expected:
            raise ProvenanceMismatchError(
                f"legacy {label} has conflicting authoritative {key}"
            )


def _knowledge_ids(payload: dict[str, object]) -> dict[str, object]:
    return {
        "output_id": payload.get("output_id"),
        "facts": [record.get("fact_id") for record in payload.get("facts", [])],
        "entities": [
            record.get("entity_mention_id")
            for record in payload.get("entity_mentions", [])
        ],
        "temporal": [
            record.get("temporal_expression_id")
            for record in payload.get("temporal_expressions", [])
        ],
        "events": [
            record.get("event_mention_id")
            for record in payload.get("event_mentions", [])
        ],
        "open_spans": [
            record.get("open_span_id") for record in payload.get("open_spans", [])
        ],
    }


def _metadata_is_current(
    state: PipelineState,
    run_id: str,
    batch_id: str,
    packet_path: Path,
    packet_sha256: str,
    packet_size: int,
    output_path: Path,
    output_sha256: str,
    output_size: int,
) -> bool:
    batch = state.get_batch(run_id, batch_id)
    if (
        batch["packet_sha256"] != packet_sha256
        or batch["output_sha256"] != output_sha256
    ):
        return False
    with state.read_connection() as connection:
        rows = {
            row["artifact_kind"]: row
            for row in connection.execute(
                """
                SELECT * FROM artifacts
                WHERE run_id = ? AND batch_id = ?
                  AND artifact_kind IN ('batch_packet', 'batch_output')
                """,
                (run_id, batch_id),
            ).fetchall()
        }
    expected = {
        "batch_packet": (str(packet_path), packet_sha256, packet_size),
        "batch_output": (str(output_path), output_sha256, output_size),
    }
    return all(
        kind in rows
        and (rows[kind]["path"], rows[kind]["sha256"], rows[kind]["byte_size"])
        == values
        for kind, values in expected.items()
    )


def _update_artifact_row(
    connection: sqlite3.Connection,
    run_id: str,
    batch_id: str,
    artifact_kind: str,
    artifact_id: str,
    path: Path,
    sha256: str,
) -> None:
    cursor = connection.execute(
        """
        UPDATE artifacts
        SET artifact_id = ?, path = ?, sha256 = ?, byte_size = ?
        WHERE run_id = ? AND batch_id = ? AND artifact_kind = ?
        """,
        (
            artifact_id,
            str(path),
            sha256,
            path.stat().st_size,
            run_id,
            batch_id,
            artifact_kind,
        ),
    )
    if cursor.rowcount != 1:
        raise ProvenanceMismatchError(
            f"missing artifact registration during migration: {artifact_kind}"
        )
