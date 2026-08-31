"""Transactional SQLite state machine for persistent batch processing."""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from pydantic import JsonValue

from vietchronicle.batch import ids
from vietchronicle.batch.io import load_model, sha256_file
from vietchronicle.batch.models import (
    BatchOutput,
    BatchPacket,
    OpenSpanStatus,
    PagePayload,
    ProcessingContext,
    ReviewItem,
    ValidationIssue,
)
from vietchronicle.batch.paths import WorkflowPaths

SQLITE_SCHEMA_VERSION = "1.5"


class BatchStatus(StrEnum):
    """Allowed persistent lifecycle statuses for a batch."""

    PENDING = "PENDING"
    CLAIMED = "CLAIMED"
    PROCESSING = "PROCESSING"
    EXTRACTED = "EXTRACTED"
    VALIDATED = "VALIDATED"
    COMPLETED = "COMPLETED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    FAILED_RETRYABLE = "FAILED_RETRYABLE"
    FAILED_TERMINAL = "FAILED_TERMINAL"


ALLOWED_TRANSITIONS: dict[BatchStatus, frozenset[BatchStatus]] = {
    BatchStatus.PENDING: frozenset({BatchStatus.CLAIMED}),
    BatchStatus.CLAIMED: frozenset(
        {
            BatchStatus.PROCESSING,
            BatchStatus.FAILED_RETRYABLE,
            BatchStatus.FAILED_TERMINAL,
        }
    ),
    BatchStatus.PROCESSING: frozenset(
        {
            BatchStatus.EXTRACTED,
            BatchStatus.REVIEW_REQUIRED,
            BatchStatus.FAILED_RETRYABLE,
            BatchStatus.FAILED_TERMINAL,
        }
    ),
    BatchStatus.EXTRACTED: frozenset(
        {
            BatchStatus.REVIEW_REQUIRED,
            BatchStatus.FAILED_RETRYABLE,
            BatchStatus.FAILED_TERMINAL,
        }
    ),
    BatchStatus.VALIDATED: frozenset(
        {
            BatchStatus.FAILED_RETRYABLE,
            BatchStatus.FAILED_TERMINAL,
        }
    ),
    BatchStatus.REVIEW_REQUIRED: frozenset({BatchStatus.PENDING}),
    BatchStatus.FAILED_RETRYABLE: frozenset({BatchStatus.PENDING}),
    BatchStatus.FAILED_TERMINAL: frozenset(),
    BatchStatus.COMPLETED: frozenset(),
}


class StateError(RuntimeError):
    """Base persistent-state error."""


class InvalidTransitionError(StateError):
    """Raised when a caller attempts a forbidden batch transition."""


class ClaimConflictError(StateError):
    """Raised when a claim token or worker does not own the batch."""


class ProvenanceMismatchError(StateError):
    """Raised when source provenance differs from the registered run."""


class DependencyNotReadyError(StateError):
    """Raised when the preceding batch has no committed context snapshot."""


def utc_now_iso() -> str:
    """Return an aware UTC timestamp for SQLite text columns."""

    return datetime.now(UTC).isoformat()


class PipelineState:
    """Own all authoritative workflow decisions in a transactional SQLite DB."""

    def __init__(self, database_path: Path, *, timeout_seconds: float = 10.0) -> None:
        self.database_path = database_path
        self.timeout_seconds = timeout_seconds

    def connect(self) -> sqlite3.Connection:
        """Open one configured SQLite connection."""

        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(
            self.database_path,
            timeout=self.timeout_seconds,
            isolation_level=None,
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    @contextmanager
    def transaction(self, *, immediate: bool = False) -> Iterator[sqlite3.Connection]:
        """Run a rollback-safe SQLite transaction."""

        connection = self.connect()
        try:
            connection.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @contextmanager
    def read_connection(self) -> Iterator[sqlite3.Connection]:
        """Open and always close one read-only-use connection handle."""

        connection = self.connect()
        try:
            yield connection
        finally:
            connection.close()

    def initialize(
        self,
        *,
        reconcile_artifact_paths: Sequence[Path] = (),
    ) -> None:
        """Create the versioned state schema idempotently.

        ``reconcile_artifact_paths`` is reserved for an explicit artifact
        migration recovering from a crash between an atomic file replacement
        and its metadata transaction. Hash mismatches remain fatal for every
        other registered artifact, and the caller must subsequently validate
        and reconcile each allowed path before treating the migration as done.
        """

        schema = """
        PRAGMA journal_mode = WAL;
        CREATE TABLE IF NOT EXISTS schema_metadata (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS documents (
            document_version_id TEXT PRIMARY KEY,
            document_id TEXT NOT NULL,
            source_path TEXT NOT NULL,
            source_sha256 TEXT NOT NULL UNIQUE,
            page_count INTEGER NOT NULL CHECK (page_count >= 1),
            created_at TEXT NOT NULL,
            UNIQUE (document_id, source_sha256)
        );
        CREATE TABLE IF NOT EXISTS runs (
            run_id TEXT PRIMARY KEY,
            document_id TEXT NOT NULL,
            document_version_id TEXT NOT NULL REFERENCES documents(document_version_id),
            source_sha256 TEXT NOT NULL,
            start_page INTEGER NOT NULL CHECK (start_page >= 1),
            end_page INTEGER NOT NULL CHECK (end_page >= start_page),
            batch_size INTEGER NOT NULL CHECK (batch_size >= 1),
            workflow_version TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('ACTIVE', 'COMPLETED')),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS pages (
            run_id TEXT NOT NULL REFERENCES runs(run_id),
            page_id TEXT NOT NULL,
            document_id TEXT NOT NULL,
            document_version_id TEXT NOT NULL,
            source_sha256 TEXT NOT NULL,
            page_number INTEGER NOT NULL CHECK (page_number >= 1),
            raw_text_sha256 TEXT NOT NULL,
            normalized_text_sha256 TEXT NOT NULL,
            char_count INTEGER NOT NULL CHECK (char_count >= 0),
            artifact_path TEXT NOT NULL,
            warnings_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (run_id, page_id),
            UNIQUE (run_id, page_number)
        );
        CREATE TABLE IF NOT EXISTS batches (
            batch_pk TEXT PRIMARY KEY,
            run_id TEXT NOT NULL REFERENCES runs(run_id),
            batch_id TEXT NOT NULL,
            document_id TEXT NOT NULL,
            document_version_id TEXT NOT NULL,
            source_sha256 TEXT NOT NULL,
            sequence_number INTEGER NOT NULL CHECK (sequence_number >= 0),
            start_page INTEGER NOT NULL CHECK (start_page >= 1),
            end_page INTEGER NOT NULL CHECK (end_page >= start_page),
            status TEXT NOT NULL CHECK (
                status IN (
                    'PENDING', 'CLAIMED', 'PROCESSING', 'EXTRACTED',
                    'VALIDATED', 'COMPLETED', 'REVIEW_REQUIRED',
                    'FAILED_RETRYABLE', 'FAILED_TERMINAL'
                )
            ),
            claimed_by TEXT,
            claim_token TEXT,
            claimed_at TEXT,
            attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
            packet_path TEXT,
            packet_sha256 TEXT,
            output_path TEXT,
            output_sha256 TEXT,
            last_error TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (run_id, batch_id),
            UNIQUE (run_id, sequence_number),
            UNIQUE (run_id, start_page, end_page)
        );
        CREATE TABLE IF NOT EXISTS artifacts (
            artifact_id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL REFERENCES runs(run_id),
            batch_id TEXT NOT NULL,
            artifact_kind TEXT NOT NULL,
            path TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            byte_size INTEGER NOT NULL CHECK (byte_size >= 0),
            created_at TEXT NOT NULL,
            UNIQUE (run_id, batch_id, artifact_kind)
        );
        CREATE TABLE IF NOT EXISTS artifact_migrations (
            migration_id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL,
            batch_id TEXT NOT NULL,
            migration_kind TEXT NOT NULL,
            document_version_id TEXT NOT NULL,
            source_sha256 TEXT NOT NULL,
            packet_path TEXT NOT NULL,
            output_path TEXT NOT NULL,
            old_packet_sha256 TEXT NOT NULL,
            new_packet_sha256 TEXT NOT NULL,
            old_output_sha256 TEXT NOT NULL,
            new_output_sha256 TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('PREPARED', 'COMPLETED')),
            created_at TEXT NOT NULL,
            completed_at TEXT,
            UNIQUE (run_id, batch_id, migration_kind),
            FOREIGN KEY (run_id, batch_id) REFERENCES batches(run_id, batch_id)
        );
        CREATE TABLE IF NOT EXISTS open_spans (
            open_span_pk TEXT PRIMARY KEY,
            open_span_id TEXT NOT NULL,
            run_id TEXT NOT NULL REFERENCES runs(run_id),
            originating_batch_id TEXT NOT NULL,
            resolved_by_batch_id TEXT,
            document_id TEXT NOT NULL,
            document_version_id TEXT NOT NULL,
            source_sha256 TEXT NOT NULL,
            status TEXT NOT NULL,
            resolved_by_fact_ids_json TEXT NOT NULL DEFAULT '[]',
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (run_id, open_span_id)
        );
        CREATE TABLE IF NOT EXISTS context_snapshots (
            snapshot_id TEXT NOT NULL,
            run_id TEXT NOT NULL REFERENCES runs(run_id),
            batch_id TEXT NOT NULL,
            document_id TEXT NOT NULL,
            document_version_id TEXT NOT NULL,
            source_sha256 TEXT NOT NULL,
            last_completed_page INTEGER NOT NULL CHECK (last_completed_page >= 0),
            content_sha256 TEXT NOT NULL,
            context_path TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (run_id, snapshot_id),
            UNIQUE (run_id, batch_id)
        );
        CREATE TABLE IF NOT EXISTS validation_issues (
            issue_id TEXT NOT NULL,
            run_id TEXT NOT NULL REFERENCES runs(run_id),
            batch_id TEXT NOT NULL,
            severity TEXT NOT NULL,
            code TEXT NOT NULL,
            message TEXT NOT NULL,
            blocks_completion INTEGER NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (run_id, issue_id)
        );
        CREATE TABLE IF NOT EXISTS review_items (
            review_item_id TEXT NOT NULL,
            run_id TEXT NOT NULL REFERENCES runs(run_id),
            batch_id TEXT NOT NULL,
            reason_code TEXT NOT NULL,
            description TEXT NOT NULL,
            blocking INTEGER NOT NULL,
            resolved INTEGER NOT NULL,
            resolution_note TEXT,
            resolved_by TEXT,
            resolved_at TEXT,
            resolution_history_json TEXT NOT NULL DEFAULT '[]',
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (run_id, review_item_id)
        );
        CREATE TABLE IF NOT EXISTS checkpoints (
            checkpoint_id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL UNIQUE REFERENCES runs(run_id),
            document_id TEXT NOT NULL,
            document_version_id TEXT NOT NULL,
            source_sha256 TEXT NOT NULL,
            last_completed_page INTEGER NOT NULL DEFAULT 0 CHECK (last_completed_page >= 0),
            last_completed_batch_id TEXT,
            last_fact_id TEXT,
            output_artifact_id TEXT,
            context_snapshot_id TEXT,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS canonical_records (
            record_id TEXT PRIMARY KEY,
            document_id TEXT NOT NULL,
            document_version_id TEXT NOT NULL,
            source_sha256 TEXT NOT NULL,
            record_type TEXT NOT NULL,
            payload_sha256 TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS generated_records (
            run_id TEXT NOT NULL REFERENCES runs(run_id),
            batch_id TEXT NOT NULL,
            record_id TEXT NOT NULL REFERENCES canonical_records(record_id),
            record_type TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (run_id, record_id)
        );
        CREATE TABLE IF NOT EXISTS batch_transitions (
            transition_id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL REFERENCES runs(run_id),
            batch_id TEXT NOT NULL,
            from_status TEXT,
            to_status TEXT NOT NULL,
            worker_id TEXT,
            note TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_batches_run_status
            ON batches(run_id, status, sequence_number);
        CREATE INDEX IF NOT EXISTS idx_open_spans_run_status
            ON open_spans(run_id, status);
        CREATE TRIGGER IF NOT EXISTS complete_requires_validated
        BEFORE UPDATE OF status ON batches
        WHEN NEW.status = 'COMPLETED' AND OLD.status <> 'VALIDATED'
        BEGIN
            SELECT RAISE(ABORT, 'COMPLETED requires prior VALIDATED status');
        END;
        CREATE TRIGGER IF NOT EXISTS complete_requires_durable_state
        BEFORE UPDATE OF status ON batches
        WHEN NEW.status = 'COMPLETED' AND (
            NOT EXISTS (
                SELECT 1 FROM artifacts
                WHERE run_id = NEW.run_id AND batch_id = NEW.batch_id
                  AND artifact_kind = 'batch_output' AND byte_size IS NOT NULL
            )
            OR NOT EXISTS (
                SELECT 1 FROM context_snapshots
                WHERE run_id = NEW.run_id AND batch_id = NEW.batch_id
            )
            OR NOT EXISTS (
                SELECT 1 FROM checkpoints
                WHERE run_id = NEW.run_id
                  AND last_completed_batch_id = NEW.batch_id
            )
        )
        BEGIN
            SELECT RAISE(ABORT, 'COMPLETED requires durable artifacts and checkpoint');
        END;
        """
        allowed_reconciliation_paths = {
            path.resolve() for path in reconcile_artifact_paths
        }
        connection = self.connect()
        try:
            connection.executescript(schema)
            self._migrate_pages_primary_key(connection)
            artifact_columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(artifacts)").fetchall()
            }
            if "byte_size" not in artifact_columns:
                connection.execute("ALTER TABLE artifacts ADD COLUMN byte_size INTEGER")
            review_columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(review_items)").fetchall()
            }
            if "resolved_by" not in review_columns:
                connection.execute("ALTER TABLE review_items ADD COLUMN resolved_by TEXT")
            if "resolution_history_json" not in review_columns:
                connection.execute(
                    "ALTER TABLE review_items ADD COLUMN "
                    "resolution_history_json TEXT NOT NULL DEFAULT '[]'"
                )
            open_span_columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(open_spans)").fetchall()
            }
            if "resolved_by_fact_ids_json" not in open_span_columns:
                connection.execute(
                    "ALTER TABLE open_spans ADD COLUMN "
                    "resolved_by_fact_ids_json TEXT NOT NULL DEFAULT '[]'"
                )
            connection.commit()
            self._migrate_validation_issues_primary_key(connection)
            self._migrate_review_items_primary_key(connection)
            self._migrate_context_snapshots_primary_key(connection)
            self._migrate_generated_records_registry(connection)
            # current_context.json is a mutable projection, not an immutable
            # per-batch artifact. Historical context is retained authoritatively
            # in context_snapshots; stale legacy registrations would otherwise
            # make every later batch look like artifact corruption.
            connection.execute(
                "DELETE FROM artifacts WHERE artifact_kind = 'current_context'"
            )
            for artifact in connection.execute("SELECT * FROM artifacts").fetchall():
                artifact_path = Path(artifact["path"])
                if not artifact_path.is_file():
                    raise StateError(
                        f"registered artifact is missing during schema migration: "
                        f"{artifact_path}"
                    )
                actual_sha256 = sha256_file(artifact_path)
                if (
                    actual_sha256 != artifact["sha256"]
                    and artifact_path.resolve() not in allowed_reconciliation_paths
                ):
                    raise ProvenanceMismatchError(
                        "registered artifact hash mismatch during schema migration"
                    )
                if actual_sha256 != artifact["sha256"]:
                    continue
                connection.execute(
                    "UPDATE artifacts SET byte_size = ? WHERE artifact_id = ?",
                    (artifact_path.stat().st_size, artifact["artifact_id"]),
                )
            connection.execute(
                "INSERT OR REPLACE INTO schema_metadata(key, value) VALUES (?, ?)",
                ("schema_version", SQLITE_SCHEMA_VERSION),
            )
        finally:
            connection.close()

    @staticmethod
    def _migrate_pages_primary_key(connection: sqlite3.Connection) -> None:
        """Migrate the legacy global page ID key to a run-scoped primary key.

        Page IDs intentionally identify document-version/page content, so two
        independent runs over the same source share them. Schema 1.3 made that
        identifier globally unique and consequently prevented the second run
        from registering any overlapping page. Rebuild the table transactionally
        and copy every legacy row unchanged.
        """

        page_columns = connection.execute("PRAGMA table_info(pages)").fetchall()
        primary_key = {
            str(row["name"]): int(row["pk"])
            for row in page_columns
            if int(row["pk"]) > 0
        }
        if primary_key == {"run_id": 1, "page_id": 2}:
            return
        if primary_key != {"page_id": 1}:
            raise StateError(
                "unsupported pages primary-key layout during schema migration"
            )

        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                CREATE TABLE pages_schema_v14 (
                    run_id TEXT NOT NULL REFERENCES runs(run_id),
                    page_id TEXT NOT NULL,
                    document_id TEXT NOT NULL,
                    document_version_id TEXT NOT NULL,
                    source_sha256 TEXT NOT NULL,
                    page_number INTEGER NOT NULL CHECK (page_number >= 1),
                    raw_text_sha256 TEXT NOT NULL,
                    normalized_text_sha256 TEXT NOT NULL,
                    char_count INTEGER NOT NULL CHECK (char_count >= 0),
                    artifact_path TEXT NOT NULL,
                    warnings_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (run_id, page_id),
                    UNIQUE (run_id, page_number)
                )
                """
            )
            connection.execute(
                """
                INSERT INTO pages_schema_v14(
                    run_id, page_id, document_id, document_version_id,
                    source_sha256, page_number, raw_text_sha256,
                    normalized_text_sha256, char_count, artifact_path,
                    warnings_json, created_at
                )
                SELECT
                    run_id, page_id, document_id, document_version_id,
                    source_sha256, page_number, raw_text_sha256,
                    normalized_text_sha256, char_count, artifact_path,
                    warnings_json, created_at
                FROM pages
                """
            )
            connection.execute("DROP TABLE pages")
            connection.execute("ALTER TABLE pages_schema_v14 RENAME TO pages")
            connection.commit()
        except Exception:
            connection.rollback()
            raise

    @staticmethod
    def _primary_key_layout(
        connection: sqlite3.Connection,
        table_name: str,
    ) -> dict[str, int]:
        """Return the ordered SQLite primary-key columns for ``table_name``."""

        return {
            str(row["name"]): int(row["pk"])
            for row in connection.execute(
                f"PRAGMA table_info({table_name})"
            ).fetchall()
            if int(row["pk"]) > 0
        }

    @classmethod
    def _migrate_validation_issues_primary_key(
        cls,
        connection: sqlite3.Connection,
    ) -> None:
        """Allow one deterministic issue occurrence per run.

        Issue IDs intentionally exclude run identity.  The same source,
        packet, and validation failure may therefore recur in an independent
        run and must not be silently discarded by a global primary key.
        """

        primary_key = cls._primary_key_layout(connection, "validation_issues")
        if primary_key == {"run_id": 1, "issue_id": 2}:
            return
        if primary_key != {"issue_id": 1}:
            raise StateError(
                "unsupported validation_issues primary-key layout during migration"
            )
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                CREATE TABLE validation_issues_schema_v15 (
                    issue_id TEXT NOT NULL,
                    run_id TEXT NOT NULL REFERENCES runs(run_id),
                    batch_id TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    code TEXT NOT NULL,
                    message TEXT NOT NULL,
                    blocks_completion INTEGER NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (run_id, issue_id)
                )
                """
            )
            connection.execute(
                """
                INSERT INTO validation_issues_schema_v15(
                    issue_id, run_id, batch_id, severity, code, message,
                    blocks_completion, payload_json, created_at
                )
                SELECT
                    issue_id, run_id, batch_id, severity, code, message,
                    blocks_completion, payload_json, created_at
                FROM validation_issues
                """
            )
            connection.execute("DROP TABLE validation_issues")
            connection.execute(
                "ALTER TABLE validation_issues_schema_v15 "
                "RENAME TO validation_issues"
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise

    @classmethod
    def _migrate_review_items_primary_key(
        cls,
        connection: sqlite3.Connection,
    ) -> None:
        """Allow one deterministic review-item occurrence per run."""

        primary_key = cls._primary_key_layout(connection, "review_items")
        if primary_key == {"run_id": 1, "review_item_id": 2}:
            return
        if primary_key != {"review_item_id": 1}:
            raise StateError(
                "unsupported review_items primary-key layout during migration"
            )
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                CREATE TABLE review_items_schema_v15 (
                    review_item_id TEXT NOT NULL,
                    run_id TEXT NOT NULL REFERENCES runs(run_id),
                    batch_id TEXT NOT NULL,
                    reason_code TEXT NOT NULL,
                    description TEXT NOT NULL,
                    blocking INTEGER NOT NULL,
                    resolved INTEGER NOT NULL,
                    resolution_note TEXT,
                    resolved_by TEXT,
                    resolved_at TEXT,
                    resolution_history_json TEXT NOT NULL DEFAULT '[]',
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (run_id, review_item_id)
                )
                """
            )
            connection.execute(
                """
                INSERT INTO review_items_schema_v15(
                    review_item_id, run_id, batch_id, reason_code, description,
                    blocking, resolved, resolution_note, resolved_by,
                    resolved_at, resolution_history_json, payload_json,
                    created_at
                )
                SELECT
                    review_item_id, run_id, batch_id, reason_code, description,
                    blocking, resolved, resolution_note, resolved_by,
                    resolved_at, resolution_history_json, payload_json,
                    created_at
                FROM review_items
                """
            )
            connection.execute("DROP TABLE review_items")
            connection.execute(
                "ALTER TABLE review_items_schema_v15 RENAME TO review_items"
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise

    @staticmethod
    def _typed_output_records(
        output: BatchOutput,
    ) -> list[tuple[object, str, str]]:
        """Return each generated record, its deterministic ID, and type."""

        return [
            *[(record, record.fact_id, "FactUnit") for record in output.facts],
            *[
                (record, record.entity_mention_id, "EntityMention")
                for record in output.entity_mentions
            ],
            *[
                (record, record.temporal_expression_id, "TemporalExpression")
                for record in output.temporal_expressions
            ],
            *[
                (record, record.event_mention_id, "EventMention")
                for record in output.event_mentions
            ],
        ]

    @classmethod
    def _migrate_context_snapshots_primary_key(
        cls,
        connection: sqlite3.Connection,
    ) -> None:
        """Permit the same deterministic context snapshot in separate runs."""

        primary_key = cls._primary_key_layout(connection, "context_snapshots")
        if primary_key == {"run_id": 1, "snapshot_id": 2}:
            return
        if primary_key != {"snapshot_id": 1}:
            raise StateError(
                "unsupported context_snapshots primary-key layout during migration"
            )
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                "DROP TRIGGER IF EXISTS complete_requires_durable_state"
            )
            connection.execute(
                """
                CREATE TABLE context_snapshots_schema_v15 (
                    snapshot_id TEXT NOT NULL,
                    run_id TEXT NOT NULL REFERENCES runs(run_id),
                    batch_id TEXT NOT NULL,
                    document_id TEXT NOT NULL,
                    document_version_id TEXT NOT NULL,
                    source_sha256 TEXT NOT NULL,
                    last_completed_page INTEGER NOT NULL
                        CHECK (last_completed_page >= 0),
                    content_sha256 TEXT NOT NULL,
                    context_path TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (run_id, snapshot_id),
                    UNIQUE (run_id, batch_id)
                )
                """
            )
            connection.execute(
                """
                INSERT INTO context_snapshots_schema_v15(
                    snapshot_id, run_id, batch_id, document_id,
                    document_version_id, source_sha256, last_completed_page,
                    content_sha256, context_path, payload_json, created_at
                )
                SELECT
                    snapshot_id, run_id, batch_id, document_id,
                    document_version_id, source_sha256, last_completed_page,
                    content_sha256, context_path, payload_json, created_at
                FROM context_snapshots
                """
            )
            connection.execute("DROP TABLE context_snapshots")
            connection.execute(
                "ALTER TABLE context_snapshots_schema_v15 "
                "RENAME TO context_snapshots"
            )
            connection.execute(
                """
                CREATE TRIGGER complete_requires_durable_state
                BEFORE UPDATE OF status ON batches
                WHEN NEW.status = 'COMPLETED' AND (
                    NOT EXISTS (
                        SELECT 1 FROM artifacts
                        WHERE run_id = NEW.run_id
                          AND batch_id = NEW.batch_id
                          AND artifact_kind = 'batch_output'
                          AND byte_size IS NOT NULL
                    )
                    OR NOT EXISTS (
                        SELECT 1 FROM context_snapshots
                        WHERE run_id = NEW.run_id
                          AND batch_id = NEW.batch_id
                    )
                    OR NOT EXISTS (
                        SELECT 1 FROM checkpoints
                        WHERE run_id = NEW.run_id
                          AND last_completed_batch_id = NEW.batch_id
                    )
                )
                BEGIN
                    SELECT RAISE(
                        ABORT,
                        'COMPLETED requires durable artifacts and checkpoint'
                    );
                END
                """
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise

    @classmethod
    def _migrate_generated_records_registry(
        cls,
        connection: sqlite3.Connection,
    ) -> None:
        """Split canonical record identity from run-specific occurrences."""

        primary_key = cls._primary_key_layout(connection, "generated_records")
        if primary_key == {"run_id": 1, "record_id": 2}:
            return
        if primary_key != {"record_id": 1}:
            raise StateError(
                "unsupported generated_records primary-key layout during migration"
            )

        legacy_rows = connection.execute(
            "SELECT * FROM generated_records ORDER BY run_id, batch_id, record_id"
        ).fetchall()
        canonical_payloads: dict[str, tuple[str, str, str, str, str, str]] = {}
        for row in legacy_rows:
            batch = connection.execute(
                """
                SELECT output_path FROM batches
                WHERE run_id = ? AND batch_id = ?
                """,
                (row["run_id"], row["batch_id"]),
            ).fetchone()
            if batch is None or not batch["output_path"]:
                raise StateError(
                    "cannot migrate generated record without its batch output"
                )
            output_path = Path(str(batch["output_path"]))
            if not output_path.is_file():
                raise StateError(
                    f"cannot migrate generated record; output is missing: {output_path}"
                )
            output = load_model(output_path, BatchOutput)
            records = {
                record_id: (record, record_type)
                for record, record_id, record_type in cls._typed_output_records(output)
            }
            record_id = str(row["record_id"])
            located = records.get(record_id)
            if located is None or located[1] != row["record_type"]:
                raise StateError(
                    f"generated record {record_id} is absent from its output artifact"
                )
            record, record_type = located
            payload = record.model_dump(mode="json")  # type: ignore[attr-defined]
            payload_json = json.dumps(
                payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            canonical = (
                str(record.document_id),  # type: ignore[attr-defined]
                str(record.document_version_id),  # type: ignore[attr-defined]
                str(record.source_sha256),  # type: ignore[attr-defined]
                record_type,
                ids.content_hash(payload),
                payload_json,
            )
            prior = canonical_payloads.setdefault(record_id, canonical)
            if prior != canonical:
                raise StateError(
                    f"canonical generated-record collision during migration: {record_id}"
                )

        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                CREATE TABLE generated_records_schema_v15 (
                    run_id TEXT NOT NULL REFERENCES runs(run_id),
                    batch_id TEXT NOT NULL,
                    record_id TEXT NOT NULL REFERENCES canonical_records(record_id),
                    record_type TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (run_id, record_id)
                )
                """
            )
            for record_id, canonical in canonical_payloads.items():
                (
                    document_id,
                    document_version_id,
                    source_sha256,
                    record_type,
                    payload_sha256,
                    payload_json,
                ) = canonical
                created_at = next(
                    str(row["created_at"])
                    for row in legacy_rows
                    if row["record_id"] == record_id
                )
                connection.execute(
                    """
                    INSERT OR IGNORE INTO canonical_records(
                        record_id, document_id, document_version_id,
                        source_sha256, record_type, payload_sha256,
                        payload_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record_id,
                        document_id,
                        document_version_id,
                        source_sha256,
                        record_type,
                        payload_sha256,
                        payload_json,
                        created_at,
                    ),
                )
            connection.execute(
                """
                INSERT INTO generated_records_schema_v15(
                    run_id, batch_id, record_id, record_type, created_at
                )
                SELECT run_id, batch_id, record_id, record_type, created_at
                FROM generated_records
                """
            )
            connection.execute("DROP TABLE generated_records")
            connection.execute(
                "ALTER TABLE generated_records_schema_v15 "
                "RENAME TO generated_records"
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise

    def register_document(
        self,
        *,
        document_id: str,
        document_version_id: str,
        source_path: Path,
        source_sha256: str,
        page_count: int,
        allow_new_version: bool = False,
    ) -> None:
        """Register immutable source provenance, rejecting accidental changes."""

        ids.require_sha256(source_sha256)
        with self.transaction(immediate=True) as connection:
            existing_versions = connection.execute(
                "SELECT * FROM documents WHERE document_id = ?",
                (document_id,),
            ).fetchall()
            different = [
                row for row in existing_versions if row["source_sha256"] != source_sha256
            ]
            if different and not allow_new_version:
                raise ProvenanceMismatchError(
                    "logical document already has a different source SHA-256; "
                    "explicitly create a new source-version run"
                )
            existing = connection.execute(
                "SELECT * FROM documents WHERE document_version_id = ?",
                (document_version_id,),
            ).fetchone()
            if existing is not None:
                if (
                    existing["document_id"] != document_id
                    or existing["source_sha256"] != source_sha256
                    or existing["page_count"] != page_count
                ):
                    raise ProvenanceMismatchError(
                        "document_version_id collides with different provenance"
                    )
                return
            connection.execute(
                """
                INSERT INTO documents(
                    document_version_id, document_id, source_path,
                    source_sha256, page_count, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    document_version_id,
                    document_id,
                    str(source_path),
                    source_sha256,
                    page_count,
                    utc_now_iso(),
                ),
            )

    def register_run(
        self,
        *,
        run_id: str,
        document_id: str,
        document_version_id: str,
        source_sha256: str,
        start_page: int,
        end_page: int,
        batch_size: int,
        workflow_version: str,
    ) -> None:
        """Register an idempotent, bounded run and its initial checkpoint."""

        now = utc_now_iso()
        with self.transaction(immediate=True) as connection:
            document = connection.execute(
                "SELECT * FROM documents WHERE document_version_id = ?",
                (document_version_id,),
            ).fetchone()
            if document is None:
                raise StateError("document version must be registered before its run")
            if (
                document["document_id"] != document_id
                or document["source_sha256"] != source_sha256
            ):
                raise ProvenanceMismatchError("run provenance differs from document")
            existing = connection.execute(
                "SELECT * FROM runs WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            expected = (
                document_id,
                document_version_id,
                source_sha256,
                start_page,
                end_page,
                batch_size,
                workflow_version,
            )
            if existing is not None:
                actual = tuple(
                    existing[key]
                    for key in (
                        "document_id",
                        "document_version_id",
                        "source_sha256",
                        "start_page",
                        "end_page",
                        "batch_size",
                        "workflow_version",
                    )
                )
                if actual != expected:
                    raise ProvenanceMismatchError("run_id collides with different inputs")
                return
            connection.execute(
                """
                INSERT INTO runs(
                    run_id, document_id, document_version_id, source_sha256,
                    start_page, end_page, batch_size, workflow_version,
                    status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'ACTIVE', ?, ?)
                """,
                (
                    run_id,
                    document_id,
                    document_version_id,
                    source_sha256,
                    start_page,
                    end_page,
                    batch_size,
                    workflow_version,
                    now,
                    now,
                ),
            )
            connection.execute(
                """
                INSERT INTO checkpoints(
                    checkpoint_id, run_id, document_id, document_version_id,
                    source_sha256, last_completed_page, updated_at
                ) VALUES (?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    ids.checkpoint_id(run_id),
                    run_id,
                    document_id,
                    document_version_id,
                    source_sha256,
                    now,
                ),
            )

    def schedule_batches(self, run_id: str) -> list[str]:
        """Insert every bounded run batch as PENDING without duplicating rows."""

        with self.transaction(immediate=True) as connection:
            run = self._require_run(connection, run_id)
            scheduled: list[str] = []
            sequence_number = 0
            for start_page in range(
                run["start_page"], run["end_page"] + 1, run["batch_size"]
            ):
                end_page = min(
                    run["end_page"], start_page + run["batch_size"] - 1
                )
                current_batch_id = ids.batch_id(start_page, end_page)
                batch_pk = ids.deterministic_id(
                    "batch-row", [run_id, current_batch_id]
                )
                now = utc_now_iso()
                connection.execute(
                    """
                    INSERT OR IGNORE INTO batches(
                        batch_pk, run_id, batch_id, document_id,
                        document_version_id, source_sha256, sequence_number,
                        start_page, end_page, status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', ?, ?)
                    """,
                    (
                        batch_pk,
                        run_id,
                        current_batch_id,
                        run["document_id"],
                        run["document_version_id"],
                        run["source_sha256"],
                        sequence_number,
                        start_page,
                        end_page,
                        now,
                        now,
                    ),
                )
                scheduled.append(current_batch_id)
                sequence_number += 1
            return scheduled

    def register_page(self, run_id: str, page: PagePayload, artifact_path: Path) -> None:
        """Register one idempotent page artifact with source/text hashes."""

        raw_hash = ids.sha256_text(page.raw_text)
        normalized_hash = ids.sha256_text(page.normalized_text)
        with self.transaction(immediate=True) as connection:
            run = self._require_run(connection, run_id)
            self._assert_provenance_row(run, page)
            expected_artifact_path = self._expected_page_path(
                run_id,
                page.page_number,
                connection=connection,
            )
            if artifact_path.resolve() != expected_artifact_path:
                raise ProvenanceMismatchError(
                    "page artifact path differs from deterministic workflow path"
                )
            existing = connection.execute(
                "SELECT * FROM pages WHERE run_id = ? AND page_number = ?",
                (run_id, page.page_number),
            ).fetchone()
            if existing is not None:
                if (
                    existing["page_id"] != page.page_id
                    or existing["raw_text_sha256"] != raw_hash
                    or existing["normalized_text_sha256"] != normalized_hash
                ):
                    raise ProvenanceMismatchError(
                        f"page {page.page_number} differs from registered artifact"
                    )
                return
            connection.execute(
                """
                INSERT INTO pages(
                    page_id, run_id, document_id, document_version_id,
                    source_sha256, page_number, raw_text_sha256,
                    normalized_text_sha256, char_count, artifact_path,
                    warnings_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    page.page_id,
                    run_id,
                    page.document_id,
                    page.document_version_id,
                    page.source_sha256,
                    page.page_number,
                    raw_hash,
                    normalized_hash,
                    len(page.raw_text),
                    str(expected_artifact_path),
                    json.dumps(page.warnings, ensure_ascii=False, sort_keys=True),
                    utc_now_iso(),
                ),
            )

    def claim_next_batch(self, run_id: str, worker_id: str) -> sqlite3.Row | None:
        """Atomically claim exactly one ready PENDING batch for one worker."""

        worker_id = worker_id.strip()
        if not worker_id:
            raise ValueError("worker_id must not be empty")
        if len(worker_id) > 200:
            raise ValueError("worker_id must not exceed 200 characters")
        with self.transaction(immediate=True) as connection:
            self._require_run(connection, run_id)
            candidate = connection.execute(
                """
                SELECT * FROM batches
                WHERE run_id = ? AND status = 'PENDING'
                ORDER BY sequence_number
                LIMIT 1
                """,
                (run_id,),
            ).fetchone()
            if candidate is None:
                return None
            if candidate["sequence_number"] > 0:
                previous = connection.execute(
                    """
                    SELECT * FROM batches
                    WHERE run_id = ? AND sequence_number = ?
                    """,
                    (run_id, candidate["sequence_number"] - 1),
                ).fetchone()
                if previous is None or previous["status"] != BatchStatus.COMPLETED:
                    raise DependencyNotReadyError(
                        "preceding batch is not COMPLETED"
                    )
                snapshot = connection.execute(
                    """
                    SELECT 1 FROM context_snapshots
                    WHERE run_id = ? AND batch_id = ?
                    """,
                    (run_id, previous["batch_id"]),
                ).fetchone()
                if snapshot is None:
                    raise DependencyNotReadyError(
                        "preceding batch has no committed context snapshot"
                    )
            token = uuid.uuid4().hex
            now = utc_now_iso()
            cursor = connection.execute(
                """
                UPDATE batches
                SET status = 'CLAIMED', claimed_by = ?, claim_token = ?,
                    claimed_at = ?, attempt_count = attempt_count + 1,
                    updated_at = ?, last_error = NULL
                WHERE batch_pk = ? AND status = 'PENDING'
                """,
                (worker_id, token, now, now, candidate["batch_pk"]),
            )
            if cursor.rowcount != 1:
                return None
            self._insert_transition(
                connection,
                run_id,
                candidate["batch_id"],
                BatchStatus.PENDING,
                BatchStatus.CLAIMED,
                worker_id,
                "atomic claim",
            )
            return connection.execute(
                "SELECT * FROM batches WHERE batch_pk = ?",
                (candidate["batch_pk"],),
            ).fetchone()

    def transition_batch(
        self,
        run_id: str,
        batch_id: str,
        target_status: BatchStatus,
        *,
        worker_id: str | None = None,
        claim_token: str | None = None,
        note: str | None = None,
        packet_path: Path | None = None,
        packet_sha256: str | None = None,
    ) -> None:
        """Perform one ordinary state transition in an immediate transaction.

        ``VALIDATED`` is deliberately excluded from this generic API. Callers
        must use :meth:`mark_validated`, which reruns the cross-artifact
        validator before persisting that status.
        """

        if target_status == BatchStatus.VALIDATED:
            raise InvalidTransitionError(
                "VALIDATED requires mark_validated with a packet and output"
            )

        with self.transaction(immediate=True) as connection:
            batch = self._require_batch(connection, run_id, batch_id)
            current = BatchStatus(batch["status"])
            if target_status not in ALLOWED_TRANSITIONS[current]:
                raise InvalidTransitionError(
                    f"invalid transition {current} -> {target_status}"
                )
            if current in {
                BatchStatus.CLAIMED,
                BatchStatus.PROCESSING,
                BatchStatus.EXTRACTED,
                BatchStatus.VALIDATED,
            }:
                self._assert_claim(batch, worker_id, claim_token)
            if (packet_path is None) != (packet_sha256 is None):
                raise ValueError("packet_path and packet_sha256 must be supplied together")
            packet_byte_size: int | None = None
            if packet_path is not None and packet_sha256 is not None:
                expected_packet_path = self._expected_packet_path(
                    batch, connection=connection
                )
                if packet_path.resolve() != expected_packet_path:
                    raise ProvenanceMismatchError(
                        "packet path differs from deterministic workflow path"
                    )
                if not expected_packet_path.is_file():
                    raise StateError(f"batch packet is missing: {expected_packet_path}")
                actual_packet_sha256 = sha256_file(expected_packet_path)
                if actual_packet_sha256 != packet_sha256:
                    raise ProvenanceMismatchError(
                        "caller packet hash differs from actual artifact hash"
                    )
                packet_path = expected_packet_path
                packet_sha256 = actual_packet_sha256
                packet_byte_size = expected_packet_path.stat().st_size
            updates = ["status = ?", "updated_at = ?"]
            parameters: list[str] = [str(target_status), utc_now_iso()]
            if packet_path is not None:
                updates.append("packet_path = ?")
                parameters.append(str(packet_path))
            if packet_sha256 is not None:
                updates.append("packet_sha256 = ?")
                parameters.append(packet_sha256)
            parameters.extend([run_id, batch_id])
            connection.execute(
                f"UPDATE batches SET {', '.join(updates)} "
                "WHERE run_id = ? AND batch_id = ?",
                parameters,
            )
            if packet_path is not None and packet_sha256 is not None:
                self._insert_artifact(
                    connection,
                    ids.artifact_id(batch_id, "batch_packet", packet_sha256),
                    run_id,
                    batch_id,
                    "batch_packet",
                    packet_path,
                    packet_sha256,
                    packet_byte_size,
                    utc_now_iso(),
                    allow_replace=True,
                )
            self._insert_transition(
                connection,
                run_id,
                batch_id,
                current,
                target_status,
                worker_id,
                note,
            )

    def mark_validated(
        self,
        run_id: str,
        batch_id: str,
        packet: BatchPacket,
        output: BatchOutput,
        *,
        worker_id: str,
        claim_token: str,
    ) -> None:
        """Cross-validate a claim-bound output and persist ``VALIDATED``.

        The local import avoids an import cycle while keeping the only public
        path into ``VALIDATED`` coupled to the complete packet/output validator.
        The packet file is then rechecked under the state transaction so the
        validated in-memory packet cannot be substituted between those steps.
        """

        from vietchronicle.batch.validation import validate_output_against_packet

        validate_output_against_packet(packet, output, state=self, run_id=run_id)
        if output.review_required:
            raise InvalidTransitionError(
                "review-required output cannot transition to VALIDATED"
            )
        with self.transaction(immediate=True) as connection:
            run = self._require_run(connection, run_id)
            self._assert_provenance_row(run, packet)
            self._assert_provenance_row(run, output)
            batch = self._require_batch(connection, run_id, batch_id)
            current = BatchStatus(batch["status"])
            if current != BatchStatus.EXTRACTED:
                raise InvalidTransitionError(
                    f"VALIDATED requires EXTRACTED, found {current}"
                )
            self._assert_claim(batch, worker_id, claim_token)
            if (
                packet.batch_id != batch_id
                or output.batch_id != batch_id
                or packet.run_id != run_id
                or output.run_id != run_id
                or packet.claim_worker_id != worker_id
                or output.claim_worker_id != worker_id
                or packet.claim_token != claim_token
                or output.claim_token != claim_token
                or packet.claim_attempt != batch["attempt_count"]
                or output.claim_attempt != batch["attempt_count"]
            ):
                raise ProvenanceMismatchError(
                    "validated packet/output differs from authoritative claim"
                )
            if not batch["packet_path"] or not batch["packet_sha256"]:
                raise ProvenanceMismatchError("batch lacks a registered packet")
            packet_path = self._expected_packet_path(batch, connection=connection)
            if Path(batch["packet_path"]).resolve() != packet_path:
                raise ProvenanceMismatchError(
                    "registered packet path differs from deterministic workflow path"
                )
            if not packet_path.is_file():
                raise StateError(f"registered batch packet is missing: {packet_path}")
            if sha256_file(packet_path) != batch["packet_sha256"]:
                raise ProvenanceMismatchError("registered batch packet hash mismatch")
            if load_model(packet_path, BatchPacket) != packet:
                raise ProvenanceMismatchError(
                    "validated packet differs from registered packet artifact"
                )
            now = utc_now_iso()
            connection.execute(
                """
                UPDATE batches SET status = 'VALIDATED', updated_at = ?
                WHERE run_id = ? AND batch_id = ? AND status = 'EXTRACTED'
                """,
                (now, run_id, batch_id),
            )
            self._insert_transition(
                connection,
                run_id,
                batch_id,
                BatchStatus.EXTRACTED,
                BatchStatus.VALIDATED,
                worker_id,
                "evidence, ownership, identity, and OpenSpan validation passed",
            )

    def mark_failed(
        self,
        run_id: str,
        batch_id: str,
        *,
        retryable: bool,
        error: str,
        worker_id: str | None = None,
        claim_token: str | None = None,
    ) -> None:
        """Persist a retryable or terminal failure without advancing checkpoint."""

        target = (
            BatchStatus.FAILED_RETRYABLE
            if retryable
            else BatchStatus.FAILED_TERMINAL
        )
        with self.transaction(immediate=True) as connection:
            batch = self._require_batch(connection, run_id, batch_id)
            current = BatchStatus(batch["status"])
            if target not in ALLOWED_TRANSITIONS[current]:
                raise InvalidTransitionError(f"cannot fail batch from {current}")
            if batch["claimed_by"] is not None:
                self._assert_claim(batch, worker_id, claim_token)
            connection.execute(
                """
                UPDATE batches SET status = ?, last_error = ?, updated_at = ?
                WHERE run_id = ? AND batch_id = ?
                """,
                (target, error[:4000], utc_now_iso(), run_id, batch_id),
            )
            self._insert_transition(
                connection,
                run_id,
                batch_id,
                current,
                target,
                worker_id,
                error[:500],
            )

    def reset_for_resume(
        self,
        run_id: str,
        batch_id: str,
        *,
        worker_id: str,
        include_interrupted: bool = False,
    ) -> None:
        """Explicitly release retry/review or crash-interrupted work to PENDING."""

        resettable = {BatchStatus.FAILED_RETRYABLE, BatchStatus.REVIEW_REQUIRED}
        if include_interrupted:
            resettable.update({BatchStatus.CLAIMED, BatchStatus.PROCESSING})
        with self.transaction(immediate=True) as connection:
            batch = self._require_batch(connection, run_id, batch_id)
            current = BatchStatus(batch["status"])
            if current not in resettable:
                raise InvalidTransitionError(f"cannot resume batch from {current}")
            if current == BatchStatus.REVIEW_REQUIRED:
                unresolved = connection.execute(
                    """
                    SELECT COUNT(*) FROM review_items
                    WHERE run_id = ? AND batch_id = ?
                      AND blocking = 1 AND resolved = 0
                    """,
                    (run_id, batch_id),
                ).fetchone()[0]
                if unresolved:
                    raise InvalidTransitionError(
                        "blocking review items must be resolved before requeue"
                    )
                connection.execute(
                    """
                    DELETE FROM open_spans
                    WHERE run_id = ? AND originating_batch_id = ?
                      AND status = 'REVIEW_REQUIRED'
                    """,
                    (run_id, batch_id),
                )
            now = utc_now_iso()
            connection.execute(
                """
                DELETE FROM artifacts
                WHERE run_id = ? AND batch_id = ? AND artifact_kind = 'batch_packet'
                """,
                (run_id, batch_id),
            )
            connection.execute(
                """
                UPDATE batches SET status = 'PENDING', claimed_by = NULL,
                    claim_token = NULL, claimed_at = NULL,
                    packet_path = NULL, packet_sha256 = NULL, updated_at = ?
                WHERE run_id = ? AND batch_id = ?
                """,
                (now, run_id, batch_id),
            )
            self._insert_transition(
                connection,
                run_id,
                batch_id,
                current,
                BatchStatus.PENDING,
                worker_id,
                "explicit resume recovery",
            )

    def resolve_review_item(
        self,
        run_id: str,
        review_item_id: str,
        *,
        reviewer: str,
        resolution_note: str,
    ) -> bool:
        """Resolve one persisted review item so its batch may be explicitly resumed."""

        note = resolution_note.strip()
        reviewer_id = reviewer.strip()
        if not reviewer_id:
            raise ValueError("reviewer must not be empty")
        if len(reviewer_id) > 200:
            raise ValueError("reviewer must not exceed 200 characters")
        if not note:
            raise ValueError("resolution_note must not be empty")
        if len(note) > 2000:
            raise ValueError("resolution_note must not exceed 2000 characters")
        with self.transaction(immediate=True) as connection:
            row = connection.execute(
                """
                SELECT * FROM review_items
                WHERE run_id = ? AND review_item_id = ?
                """,
                (run_id, review_item_id),
            ).fetchone()
            if row is None:
                raise KeyError(f"unknown review item: {review_item_id}")
            batch = self._require_batch(connection, run_id, row["batch_id"])
            if BatchStatus(batch["status"]) != BatchStatus.REVIEW_REQUIRED:
                raise InvalidTransitionError(
                    "review item may be resolved only while its batch is REVIEW_REQUIRED"
                )
            if row["resolved"]:
                if row["resolution_note"] == note and row["resolved_by"] == reviewer_id:
                    return False
                raise InvalidTransitionError(
                    "review item is already resolved with a different note"
                )
            item = ReviewItem.model_validate_json(row["payload_json"])
            resolved_item = item.model_copy(update={"resolved": True})
            resolved_at = utc_now_iso()
            history = json.loads(row["resolution_history_json"] or "[]")
            if not isinstance(history, list):
                raise StateError("review resolution history is invalid")
            history.append(
                {
                    "reviewer": reviewer_id,
                    "resolution_note": note,
                    "resolved_at": resolved_at,
                }
            )
            connection.execute(
                """
                UPDATE review_items
                SET resolved = 1, resolution_note = ?, resolved_by = ?, resolved_at = ?,
                    resolution_history_json = ?, payload_json = ?
                WHERE run_id = ? AND review_item_id = ? AND resolved = 0
                """,
                (
                    note,
                    reviewer_id,
                    resolved_at,
                    json.dumps(history, ensure_ascii=False, sort_keys=True),
                    json.dumps(
                        resolved_item.model_dump(mode="json"),
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                    run_id,
                    review_item_id,
                ),
            )
            return True

    def save_validation_issues(
        self,
        run_id: str,
        issues: Sequence[ValidationIssue],
    ) -> None:
        """Persist validation issues idempotently without changing checkpoint."""

        with self.transaction(immediate=True) as connection:
            run = self._require_run(connection, run_id)
            for issue in issues:
                self._assert_provenance_row(run, issue)
                self._insert_validation_issue(connection, run_id, issue)

    def mark_review_required(
        self,
        run_id: str,
        output: BatchOutput,
        *,
        worker_id: str,
        claim_token: str,
    ) -> None:
        """Persist review data and stop the batch without a completion checkpoint."""

        with self.transaction(immediate=True) as connection:
            run = self._require_run(connection, run_id)
            self._assert_provenance_row(run, output)
            batch = self._require_batch(connection, run_id, output.batch_id)
            current = BatchStatus(batch["status"])
            if current not in {BatchStatus.PROCESSING, BatchStatus.EXTRACTED}:
                raise InvalidTransitionError(
                    f"cannot mark review required from {current}"
                )
            self._assert_claim(batch, worker_id, claim_token)
            if (
                output.run_id != run_id
                or output.claim_worker_id != worker_id
                or output.claim_token != claim_token
                or output.claim_attempt != batch["attempt_count"]
            ):
                raise ProvenanceMismatchError(
                    "output claim binding differs from authoritative batch claim"
                )
            if not batch["packet_path"] or not batch["packet_sha256"]:
                raise ProvenanceMismatchError("validated batch lacks registered packet")
            packet_path = Path(batch["packet_path"])
            if not packet_path.is_file():
                raise StateError(f"registered batch packet is missing: {packet_path}")
            if sha256_file(packet_path) != batch["packet_sha256"]:
                raise ProvenanceMismatchError("registered batch packet hash mismatch")
            packet = load_model(packet_path, BatchPacket)
            if (
                packet.content_hash != output.packet_content_hash
                or packet.run_id != output.run_id
                or packet.claim_worker_id != output.claim_worker_id
                or packet.claim_token != output.claim_token
                or packet.claim_attempt != output.claim_attempt
            ):
                raise ProvenanceMismatchError(
                    "output does not bind to the registered packet and claim"
                )
            for issue in output.validation_issues:
                self._insert_validation_issue(connection, run_id, issue)
            for item in output.review_items:
                self._insert_review_item(connection, run_id, item)
            now = utc_now_iso()
            for open_span in output.open_spans:
                connection.execute(
                    """
                    INSERT INTO open_spans(
                        open_span_pk, open_span_id, run_id, originating_batch_id,
                        resolved_by_batch_id, document_id, document_version_id,
                        source_sha256, status, payload_json, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(run_id, open_span_id) DO UPDATE SET
                        updated_at = excluded.updated_at
                    """,
                    (
                        ids.deterministic_id(
                            "open-span-row", [run_id, open_span.open_span_id]
                        ),
                        open_span.open_span_id,
                        run_id,
                        open_span.originating_batch_id,
                        open_span.resolved_by_batch_id,
                        open_span.document_id,
                        open_span.document_version_id,
                        open_span.source_sha256,
                        "REVIEW_REQUIRED",
                        json.dumps(
                            open_span.model_dump(mode="json"),
                            ensure_ascii=False,
                            sort_keys=True,
                        ),
                        now,
                        now,
                    ),
                )
            connection.execute(
                """
                UPDATE batches SET status = 'REVIEW_REQUIRED', updated_at = ?
                WHERE run_id = ? AND batch_id = ?
                """,
                (utc_now_iso(), run_id, output.batch_id),
            )
            self._insert_transition(
                connection,
                run_id,
                output.batch_id,
                current,
                BatchStatus.REVIEW_REQUIRED,
                worker_id,
                "blocking review item",
            )

    def commit_completed_batch(
        self,
        run_id: str,
        output: BatchOutput,
        *,
        worker_id: str,
        claim_token: str,
    ) -> bool:
        """Atomically register artifacts, snapshot, open spans, checkpoint, completion.

        The caller must already have validated and atomically published both JSON
        files. If a crash occurs before this transaction commits, the batch stays
        VALIDATED and can safely re-enter this idempotent method.
        """

        with self.transaction(immediate=True) as connection:
            run = self._require_run(connection, run_id)
            self._assert_provenance_row(run, output)
            batch = self._require_batch(connection, run_id, output.batch_id)
            output_path = self._expected_output_path(batch, connection=connection)
            context_path = self._expected_context_path()
            if not output_path.is_file():
                raise StateError(f"published output artifact is missing: {output_path}")
            if not context_path.is_file():
                raise StateError(f"published context artifact is missing: {context_path}")
            actual_output_sha256 = sha256_file(output_path)
            actual_context_sha256 = sha256_file(context_path)
            output_sha256 = actual_output_sha256
            context_sha256 = actual_context_sha256
            output_byte_size = output_path.stat().st_size
            try:
                published_output = load_model(output_path, BatchOutput)
                published_context = load_model(context_path, ProcessingContext)
            except Exception as exc:
                raise StateError(f"published artifact failed schema validation: {exc}") from exc
            if published_output != output:
                raise ProvenanceMismatchError(
                    "published output artifact differs from commit payload"
                )
            if published_context != output.next_context:
                raise ProvenanceMismatchError(
                    "published context artifact differs from output next_context"
                )
            current = BatchStatus(batch["status"])
            if current not in {BatchStatus.VALIDATED, BatchStatus.COMPLETED}:
                raise InvalidTransitionError(
                    f"COMPLETED requires VALIDATED, found {current}"
                )
            self._assert_claim(batch, worker_id, claim_token)
            if (
                output.run_id != run_id
                or output.claim_worker_id != worker_id
                or output.claim_token != claim_token
                or output.claim_attempt != batch["attempt_count"]
            ):
                raise ProvenanceMismatchError(
                    "output claim binding differs from authoritative batch claim"
                )
            if not batch["packet_path"] or not batch["packet_sha256"]:
                raise ProvenanceMismatchError("validated batch lacks registered packet")
            packet_path = self._expected_packet_path(batch, connection=connection)
            if Path(batch["packet_path"]).resolve() != packet_path:
                raise ProvenanceMismatchError(
                    "registered packet path differs from deterministic workflow path"
                )
            if not packet_path.is_file():
                raise StateError(f"registered batch packet is missing: {packet_path}")
            actual_packet_sha256 = sha256_file(packet_path)
            if actual_packet_sha256 != batch["packet_sha256"]:
                raise ProvenanceMismatchError("registered batch packet hash mismatch")
            packet = load_model(packet_path, BatchPacket)
            if (
                packet.content_hash != output.packet_content_hash
                or packet.run_id != output.run_id
                or packet.claim_worker_id != output.claim_worker_id
                or packet.claim_token != output.claim_token
                or packet.claim_attempt != output.claim_attempt
            ):
                raise ProvenanceMismatchError(
                    "output does not bind to the registered packet and claim"
                )
            # Completion is a trust boundary of its own. Do not rely only on a
            # prior status transition: rerun the complete packet/output validator
            # so a forged or legacy VALIDATED row cannot bypass ownership,
            # evidence, deterministic-ID, or OpenSpan checks.
            from vietchronicle.batch.validation import validate_output_against_packet

            document = connection.execute(
                """
                SELECT page_count FROM documents
                WHERE document_version_id = ?
                """,
                (run["document_version_id"],),
            ).fetchone()
            if document is None:
                raise StateError("run source document is missing")
            validate_output_against_packet(
                packet,
                output,
                state=self,
                run_id=run_id,
                source_page_count=int(document["page_count"]),
            )
            unresolved_reviews = connection.execute(
                """
                SELECT COUNT(*) FROM review_items
                WHERE run_id = ? AND batch_id = ?
                  AND blocking = 1 AND resolved = 0
                """,
                (run_id, output.batch_id),
            ).fetchone()[0]
            if unresolved_reviews:
                raise InvalidTransitionError(
                    "unresolved blocking review items prevent completion"
                )
            if (
                batch["document_id"] != output.document_id
                or batch["document_version_id"] != output.document_version_id
                or batch["source_sha256"] != output.source_sha256
            ):
                raise ProvenanceMismatchError("output provenance differs from batch")
            if current == BatchStatus.COMPLETED:
                self._assert_completed_durable_state(
                    connection,
                    run_id=run_id,
                    batch=batch,
                    packet_path=packet_path,
                    packet_sha256=actual_packet_sha256,
                    output=output,
                    output_path=output_path,
                    output_sha256=output_sha256,
                    context_path=context_path,
                    context_sha256=context_sha256,
                )
                return False

            now = utc_now_iso()
            output_artifact_id = ids.artifact_id(
                output.batch_id, "batch_output", output_sha256
            )
            self._insert_artifact(
                connection,
                output_artifact_id,
                run_id,
                output.batch_id,
                "batch_output",
                output_path,
                output_sha256,
                output_byte_size,
                now,
            )
            context_payload = output.next_context.model_dump(mode="json")
            snapshot_hash = ids.content_hash(context_payload)
            context_snapshot_id = ids.snapshot_id(output.batch_id, snapshot_hash)
            connection.execute(
                """
                INSERT INTO context_snapshots(
                    snapshot_id, run_id, batch_id, document_id,
                    document_version_id, source_sha256, last_completed_page,
                    content_sha256, context_path, payload_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    context_snapshot_id,
                    run_id,
                    output.batch_id,
                    output.document_id,
                    output.document_version_id,
                    output.source_sha256,
                    output.next_context.last_completed_page,
                    context_sha256,
                    str(context_path),
                    json.dumps(context_payload, ensure_ascii=False, sort_keys=True),
                    now,
                ),
            )

            for open_span in output.open_spans:
                payload = json.dumps(
                    open_span.model_dump(mode="json"),
                    ensure_ascii=False,
                    sort_keys=True,
                )
                connection.execute(
                    """
                    INSERT INTO open_spans(
                        open_span_pk, open_span_id, run_id, originating_batch_id,
                        resolved_by_batch_id, document_id, document_version_id,
                        source_sha256, status, payload_json, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(run_id, open_span_id) DO UPDATE SET
                        resolved_by_batch_id = excluded.resolved_by_batch_id,
                        status = excluded.status,
                        payload_json = excluded.payload_json,
                        updated_at = excluded.updated_at
                    """,
                    (
                        ids.deterministic_id(
                            "open-span-row", [run_id, open_span.open_span_id]
                        ),
                        open_span.open_span_id,
                        run_id,
                        open_span.originating_batch_id,
                        open_span.resolved_by_batch_id,
                        open_span.document_id,
                        open_span.document_version_id,
                        open_span.source_sha256,
                        open_span.status,
                        payload,
                        now,
                        now,
                    ),
                )
            for open_span_id in output.resolved_open_span_ids:
                resolved_fact_ids = output.resolved_open_span_fact_ids[open_span_id]
                cursor = connection.execute(
                    """
                    UPDATE open_spans SET status = 'RESOLVED',
                        resolved_by_batch_id = ?, resolved_by_fact_ids_json = ?,
                        updated_at = ?
                    WHERE open_span_id = ? AND run_id = ? AND status = 'OPEN'
                    """,
                    (
                        output.batch_id,
                        json.dumps(resolved_fact_ids, ensure_ascii=False),
                        now,
                        open_span_id,
                        run_id,
                    ),
                )
                if cursor.rowcount != 1:
                    raise ProvenanceMismatchError(
                        f"cannot resolve unknown/non-open span {open_span_id}"
                    )

            for issue in output.validation_issues:
                self._insert_validation_issue(connection, run_id, issue)
            for item in output.review_items:
                self._insert_review_item(connection, run_id, item)
            unresolved_reviews = connection.execute(
                """
                SELECT COUNT(*) FROM review_items
                WHERE run_id = ? AND batch_id = ?
                  AND blocking = 1 AND resolved = 0
                """,
                (run_id, output.batch_id),
            ).fetchone()[0]
            if unresolved_reviews:
                raise InvalidTransitionError(
                    "unresolved blocking review items prevent completion"
                )
            self._insert_generated_records(connection, run_id, output, now)

            checkpoint = connection.execute(
                "SELECT * FROM checkpoints WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            if checkpoint is None:
                raise StateError("run checkpoint is missing")
            if (
                checkpoint["document_id"] != output.document_id
                or checkpoint["document_version_id"] != output.document_version_id
                or checkpoint["source_sha256"] != output.source_sha256
            ):
                raise ProvenanceMismatchError("checkpoint provenance mismatch")
            if checkpoint["last_completed_page"] >= output.target_page_range.end_page:
                raise StateError("checkpoint would move backward or duplicate completion")
            last_fact_id = output.facts[-1].fact_id if output.facts else checkpoint["last_fact_id"]
            connection.execute(
                """
                UPDATE checkpoints SET last_completed_page = ?,
                    last_completed_batch_id = ?, last_fact_id = ?,
                    output_artifact_id = ?, context_snapshot_id = ?, updated_at = ?
                WHERE run_id = ?
                """,
                (
                    output.target_page_range.end_page,
                    output.batch_id,
                    last_fact_id,
                    output_artifact_id,
                    context_snapshot_id,
                    now,
                    run_id,
                ),
            )
            connection.execute(
                """
                UPDATE batches SET status = 'COMPLETED', output_path = ?,
                    output_sha256 = ?, updated_at = ?
                WHERE run_id = ? AND batch_id = ? AND status = 'VALIDATED'
                """,
                (str(output_path), output_sha256, now, run_id, output.batch_id),
            )
            self._insert_transition(
                connection,
                run_id,
                output.batch_id,
                BatchStatus.VALIDATED,
                BatchStatus.COMPLETED,
                worker_id,
                "artifacts, context snapshot, and checkpoint committed",
            )
            remaining = connection.execute(
                """
                SELECT COUNT(*) FROM batches
                WHERE run_id = ? AND status <> 'COMPLETED'
                """,
                (run_id,),
            ).fetchone()[0]
            if remaining == 0:
                connection.execute(
                    "UPDATE runs SET status = 'COMPLETED', updated_at = ? WHERE run_id = ?",
                    (now, run_id),
                )
            else:
                connection.execute(
                    "UPDATE runs SET updated_at = ? WHERE run_id = ?",
                    (now, run_id),
                )
            return True

    def get_run(self, run_id: str) -> sqlite3.Row:
        """Return one registered run."""

        with self.read_connection() as connection:
            return self._require_run(connection, run_id)

    def document_page_count(self, run_id: str) -> int:
        """Return the immutable source page count registered for a run."""

        with self.read_connection() as connection:
            row = connection.execute(
                """
                SELECT documents.page_count
                FROM runs
                JOIN documents
                  ON documents.document_version_id = runs.document_version_id
                WHERE runs.run_id = ?
                """,
                (run_id,),
            ).fetchone()
        if row is None:
            raise StateError(f"run or source document not found: {run_id}")
        return int(row["page_count"])

    def get_batch(self, run_id: str, batch_id: str) -> sqlite3.Row:
        """Return one batch row."""

        with self.read_connection() as connection:
            return self._require_batch(connection, run_id, batch_id)

    def list_batches(self, run_id: str) -> list[sqlite3.Row]:
        """Return ordered batches for a run."""

        with self.read_connection() as connection:
            return connection.execute(
                "SELECT * FROM batches WHERE run_id = ? ORDER BY sequence_number",
                (run_id,),
            ).fetchall()

    def checkpoint(self, run_id: str) -> sqlite3.Row:
        """Return the authoritative run checkpoint."""

        with self.read_connection() as connection:
            row = connection.execute(
                "SELECT * FROM checkpoints WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            if row is None:
                raise StateError(f"checkpoint not found for run {run_id}")
            return row

    def latest_context(self, run_id: str) -> ProcessingContext | None:
        """Return the latest committed context snapshot from authoritative state."""

        with self.read_connection() as connection:
            row = connection.execute(
                """
                SELECT payload_json FROM context_snapshots
                WHERE run_id = ? ORDER BY last_completed_page DESC LIMIT 1
                """,
                (run_id,),
            ).fetchone()
        if row is None:
            return None
        return ProcessingContext.model_validate_json(row["payload_json"])

    def active_open_spans(self, run_id: str) -> list[dict[str, JsonValue]]:
        """Return validated JSON payloads for every authoritative OPEN span."""

        with self.read_connection() as connection:
            rows = connection.execute(
                """
                SELECT payload_json FROM open_spans
                WHERE run_id = ? AND status = 'OPEN' ORDER BY created_at, open_span_id
                """,
                (run_id,),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    def recent_transitions(self, run_id: str, limit: int = 10) -> list[sqlite3.Row]:
        """Return recent transition history for progress rendering."""

        with self.read_connection() as connection:
            return connection.execute(
                """
                SELECT * FROM batch_transitions WHERE run_id = ?
                ORDER BY transition_id DESC LIMIT ?
                """,
                (run_id, limit),
            ).fetchall()

    def latest_run_id(self) -> str | None:
        """Return the most recently updated run ID, if any."""

        with self.read_connection() as connection:
            row = connection.execute(
                "SELECT run_id FROM runs ORDER BY updated_at DESC LIMIT 1"
            ).fetchone()
            return None if row is None else str(row["run_id"])

    def _repository_root(self) -> Path:
        """Return the repository root implied by data/state/pipeline_state.sqlite."""

        database = self.database_path.resolve()
        if database.name != "pipeline_state.sqlite" or database.parent.name != "state":
            raise StateError("database path is outside the expected data/state layout")
        data_directory = database.parent.parent
        if data_directory.name != "data":
            raise StateError("database path is outside the expected data/state layout")
        return data_directory.parent

    def expected_packet_path(self, run_id: str, batch_id: str) -> Path:
        """Select the deterministic packet path without changing state."""

        with self.read_connection() as connection:
            batch = self._require_batch(connection, run_id, batch_id)
            return self._expected_packet_path(batch, connection=connection)

    def expected_output_path(self, run_id: str, batch_id: str) -> Path:
        """Select the deterministic finalized-output path without changing state."""

        with self.read_connection() as connection:
            batch = self._require_batch(connection, run_id, batch_id)
            return self._expected_output_path(batch, connection=connection)

    def expected_temporary_output_path(self, run_id: str, batch_id: str) -> Path:
        """Select the staged path paired with a batch's finalized-output path."""

        output_path = self.expected_output_path(run_id, batch_id)
        return output_path.with_name(f"{output_path.stem}.tmp.json")

    def expected_page_path(self, run_id: str, page_number: int) -> Path:
        """Select the legacy or run-scoped deterministic page artifact path."""

        with self.read_connection() as connection:
            self._require_run(connection, run_id)
            return self._expected_page_path(
                run_id,
                page_number,
                connection=connection,
            )

    def preview_packet_path(
        self,
        run_id: str,
        start_page: int,
        end_page: int,
    ) -> Path:
        """Preview packet namespace for an unregistered dry-run batch."""

        paths = self._workflow_paths()
        legacy = paths.packet_path(start_page, end_page).resolve()
        scoped = paths.packet_path(start_page, end_page, run_id=run_id).resolve()
        with self.read_connection() as connection:
            owner = connection.execute(
                """
                SELECT run_id FROM batches
                WHERE packet_path = ? AND run_id <> ?
                LIMIT 1
                """,
                (str(legacy), run_id),
            ).fetchone()
        return scoped if owner is not None else legacy

    def preview_output_path(
        self,
        run_id: str,
        start_page: int,
        end_page: int,
    ) -> Path:
        """Preview output namespace paired with an unregistered dry-run packet."""

        paths = self._workflow_paths()
        packet_path = self.preview_packet_path(run_id, start_page, end_page)
        scoped_packet = paths.packet_path(
            start_page, end_page, run_id=run_id
        ).resolve()
        return paths.output_path(
            start_page,
            end_page,
            run_id=run_id if packet_path == scoped_packet else None,
        ).resolve()

    def _workflow_paths(self) -> WorkflowPaths:
        """Return path helpers rooted at the repository containing this state DB."""

        return WorkflowPaths(self._repository_root())

    def _expected_packet_path(
        self,
        batch: sqlite3.Row,
        *,
        connection: sqlite3.Connection,
    ) -> Path:
        """Select a legacy first-owner path or this run's scoped packet path."""

        paths = self._workflow_paths()
        run_id = str(batch["run_id"])
        legacy = paths.packet_path(
            int(batch["start_page"]), int(batch["end_page"])
        ).resolve()
        scoped = paths.packet_path(
            int(batch["start_page"]),
            int(batch["end_page"]),
            run_id=run_id,
        ).resolve()
        registered = batch["packet_path"]
        if registered:
            selected = Path(str(registered)).resolve()
            if selected not in {legacy, scoped}:
                raise ProvenanceMismatchError(
                    "registered packet path is neither legacy nor run-scoped"
                )
            return selected
        owner = connection.execute(
            """
            SELECT run_id FROM batches
            WHERE packet_path = ? AND run_id <> ?
            LIMIT 1
            """,
            (str(legacy), run_id),
        ).fetchone()
        return scoped if owner is not None else legacy

    def _expected_output_path(
        self,
        batch: sqlite3.Row,
        *,
        connection: sqlite3.Connection,
    ) -> Path:
        """Select output namespace consistently with the batch packet owner."""

        paths = self._workflow_paths()
        run_id = str(batch["run_id"])
        legacy = paths.output_path(
            int(batch["start_page"]), int(batch["end_page"])
        ).resolve()
        scoped = paths.output_path(
            int(batch["start_page"]),
            int(batch["end_page"]),
            run_id=run_id,
        ).resolve()
        registered = batch["output_path"]
        if registered:
            selected = Path(str(registered)).resolve()
            if selected not in {legacy, scoped}:
                raise ProvenanceMismatchError(
                    "registered output path is neither legacy nor run-scoped"
                )
            return selected

        packet_path = batch["packet_path"]
        if packet_path:
            expected_scoped_packet = paths.packet_path(
                int(batch["start_page"]),
                int(batch["end_page"]),
                run_id=run_id,
            ).resolve()
            if Path(str(packet_path)).resolve() == expected_scoped_packet:
                return scoped
            return legacy

        owner = connection.execute(
            """
            SELECT run_id FROM batches
            WHERE output_path = ? AND run_id <> ?
            UNION ALL
            SELECT run_id FROM artifacts
            WHERE path = ? AND artifact_kind = 'batch_output' AND run_id <> ?
            LIMIT 1
            """,
            (str(legacy), run_id, str(legacy), run_id),
        ).fetchone()
        return scoped if owner is not None else legacy

    def _expected_page_path(
        self,
        run_id: str,
        page_number: int,
        *,
        connection: sqlite3.Connection,
    ) -> Path:
        """Select a legacy first-owner path or this run's scoped page path."""

        paths = self._workflow_paths()
        legacy = paths.page_path(page_number).resolve()
        scoped = paths.page_path(page_number, run_id=run_id).resolve()
        registered = connection.execute(
            """
            SELECT artifact_path FROM pages
            WHERE run_id = ? AND page_number = ?
            """,
            (run_id, page_number),
        ).fetchone()
        if registered is not None:
            selected = Path(str(registered["artifact_path"])).resolve()
            if selected not in {legacy, scoped}:
                raise ProvenanceMismatchError(
                    "registered page path is neither legacy nor run-scoped"
                )
            return selected
        owner = connection.execute(
            """
            SELECT run_id FROM pages
            WHERE artifact_path = ? AND run_id <> ?
            LIMIT 1
            """,
            (str(legacy), run_id),
        ).fetchone()
        return scoped if owner is not None else legacy

    def _expected_context_path(self) -> Path:
        """Derive the singleton current-context projection path."""

        return (self._repository_root() / "data" / "state" / "current_context.json").resolve()

    @staticmethod
    def _require_run(connection: sqlite3.Connection, run_id: str) -> sqlite3.Row:
        row = connection.execute(
            "SELECT * FROM runs WHERE run_id = ?", (run_id,)
        ).fetchone()
        if row is None:
            raise StateError(f"run not found: {run_id}")
        return row

    @staticmethod
    def _require_batch(
        connection: sqlite3.Connection, run_id: str, batch_id: str
    ) -> sqlite3.Row:
        row = connection.execute(
            "SELECT * FROM batches WHERE run_id = ? AND batch_id = ?",
            (run_id, batch_id),
        ).fetchone()
        if row is None:
            raise StateError(f"batch not found: {run_id}/{batch_id}")
        return row

    @staticmethod
    def _assert_claim(
        batch: sqlite3.Row,
        worker_id: str | None,
        claim_token: str | None,
    ) -> None:
        if not worker_id or not claim_token:
            raise ClaimConflictError("worker_id and claim_token are required")
        if batch["claimed_by"] != worker_id or batch["claim_token"] != claim_token:
            raise ClaimConflictError("batch is owned by another claim")

    @staticmethod
    def _assert_provenance_row(row: sqlite3.Row, record: object) -> None:
        for key in ("document_id", "document_version_id", "source_sha256"):
            if row[key] != getattr(record, key):
                raise ProvenanceMismatchError(f"{key} provenance mismatch")

    @staticmethod
    def _insert_transition(
        connection: sqlite3.Connection,
        run_id: str,
        batch_id: str,
        from_status: BatchStatus | None,
        to_status: BatchStatus,
        worker_id: str | None,
        note: str | None,
    ) -> None:
        connection.execute(
            """
            INSERT INTO batch_transitions(
                run_id, batch_id, from_status, to_status,
                worker_id, note, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                batch_id,
                None if from_status is None else str(from_status),
                str(to_status),
                worker_id,
                note,
                utc_now_iso(),
            ),
        )

    @staticmethod
    def _insert_artifact(
        connection: sqlite3.Connection,
        artifact_id: str,
        run_id: str,
        batch_id: str,
        artifact_kind: str,
        path: Path,
        sha256: str,
        byte_size: int,
        created_at: str,
        *,
        allow_replace: bool = False,
    ) -> None:
        existing = connection.execute(
            """
            SELECT * FROM artifacts
            WHERE run_id = ? AND batch_id = ? AND artifact_kind = ?
            """,
            (run_id, batch_id, artifact_kind),
        ).fetchone()
        if existing is not None:
            if (
                existing["path"] != str(path)
                or existing["sha256"] != sha256
                or existing["byte_size"] != byte_size
            ):
                if allow_replace:
                    connection.execute(
                        """
                        UPDATE artifacts
                        SET artifact_id = ?, path = ?, sha256 = ?, byte_size = ?,
                            created_at = ?
                        WHERE run_id = ? AND batch_id = ? AND artifact_kind = ?
                        """,
                        (
                            artifact_id,
                            str(path),
                            sha256,
                            byte_size,
                            created_at,
                            run_id,
                            batch_id,
                            artifact_kind,
                        ),
                    )
                    return
                raise ProvenanceMismatchError("artifact registration collision")
            return
        connection.execute(
            """
            INSERT INTO artifacts(
                artifact_id, run_id, batch_id, artifact_kind,
                path, sha256, byte_size, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                artifact_id,
                run_id,
                batch_id,
                artifact_kind,
                str(path),
                sha256,
                byte_size,
                created_at,
            ),
        )

    @staticmethod
    def _insert_validation_issue(
        connection: sqlite3.Connection,
        run_id: str,
        issue: ValidationIssue,
    ) -> None:
        connection.execute(
            """
            INSERT OR IGNORE INTO validation_issues(
                issue_id, run_id, batch_id, severity, code, message,
                blocks_completion, payload_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                issue.issue_id,
                run_id,
                issue.batch_id,
                issue.severity,
                issue.code,
                issue.message,
                int(issue.blocks_completion),
                json.dumps(issue.model_dump(mode="json"), ensure_ascii=False, sort_keys=True),
                issue.created_at.isoformat(),
            ),
        )

    @staticmethod
    def _insert_review_item(
        connection: sqlite3.Connection,
        run_id: str,
        item: ReviewItem,
    ) -> None:
        existing = connection.execute(
            """
            SELECT * FROM review_items
            WHERE run_id = ? AND review_item_id = ?
            """,
            (run_id, item.review_item_id),
        ).fetchone()
        payload = json.dumps(
            item.model_dump(mode="json"), ensure_ascii=False, sort_keys=True
        )
        if existing is not None:
            if existing["batch_id"] != item.batch_id:
                raise ProvenanceMismatchError("review-item ID belongs to another batch")
            if existing["resolved"] and not item.resolved:
                connection.execute(
                    """
                    UPDATE review_items
                    SET reason_code = ?, description = ?, blocking = ?,
                        resolved = 0, resolution_note = NULL, resolved_by = NULL,
                        resolved_at = NULL, payload_json = ?, created_at = ?
                    WHERE run_id = ? AND review_item_id = ?
                    """,
                    (
                        item.reason_code,
                        item.description,
                        int(item.blocking),
                        payload,
                        item.created_at.isoformat(),
                        run_id,
                        item.review_item_id,
                    ),
                )
                return
            if existing["payload_json"] != payload:
                raise ProvenanceMismatchError("review-item payload collision")
            connection.execute(
                """
                UPDATE review_items
                SET reason_code = ?, description = ?, blocking = ?,
                    resolved = ?, created_at = ?
                WHERE run_id = ? AND review_item_id = ?
                """,
                (
                    item.reason_code,
                    item.description,
                    int(item.blocking),
                    int(item.resolved),
                    item.created_at.isoformat(),
                    run_id,
                    item.review_item_id,
                ),
            )
            return
        connection.execute(
            """
            INSERT INTO review_items(
                review_item_id, run_id, batch_id, reason_code, description,
                blocking, resolved, payload_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item.review_item_id,
                run_id,
                item.batch_id,
                item.reason_code,
                item.description,
                int(item.blocking),
                int(item.resolved),
                payload,
                item.created_at.isoformat(),
            ),
        )

    @staticmethod
    def _assert_completed_durable_state(
        connection: sqlite3.Connection,
        *,
        run_id: str,
        batch: sqlite3.Row,
        packet_path: Path,
        packet_sha256: str,
        output: BatchOutput,
        output_path: Path,
        output_sha256: str,
        context_path: Path,
        context_sha256: str,
    ) -> None:
        """Reject a completed no-op unless every authoritative link is intact."""

        if (
            batch["output_path"] != str(output_path)
            or batch["output_sha256"] != output_sha256
        ):
            raise ProvenanceMismatchError(
                "completed batch collides with different output artifact"
            )
        expected_artifacts = {
            "batch_packet": (
                str(packet_path),
                packet_sha256,
                packet_path.stat().st_size,
            ),
            "batch_output": (
                str(output_path),
                output_sha256,
                output_path.stat().st_size,
            ),
        }
        artifacts = {
            row["artifact_kind"]: row
            for row in connection.execute(
                """
                SELECT * FROM artifacts
                WHERE run_id = ? AND batch_id = ?
                  AND artifact_kind IN ('batch_packet', 'batch_output')
                """,
                (run_id, output.batch_id),
            ).fetchall()
        }
        for kind, expected in expected_artifacts.items():
            row = artifacts.get(kind)
            if row is None or (row["path"], row["sha256"], row["byte_size"]) != expected:
                raise ProvenanceMismatchError(
                    f"completed batch {kind} registration mismatch"
                )

        checkpoint = connection.execute(
            "SELECT * FROM checkpoints WHERE run_id = ?", (run_id,)
        ).fetchone()
        if checkpoint is None or (
            checkpoint["last_completed_batch_id"] != output.batch_id
            or checkpoint["last_completed_page"] != output.target_page_range.end_page
            or checkpoint["last_fact_id"] != output.next_context.last_fact_id
            or checkpoint["output_artifact_id"]
            != artifacts["batch_output"]["artifact_id"]
        ):
            raise ProvenanceMismatchError("completed batch checkpoint linkage mismatch")
        snapshot = connection.execute(
            """
            SELECT * FROM context_snapshots
            WHERE run_id = ? AND batch_id = ? AND snapshot_id = ?
            """,
            (run_id, output.batch_id, checkpoint["context_snapshot_id"]),
        ).fetchone()
        if snapshot is None or (
            snapshot["context_path"] != str(context_path)
            or snapshot["content_sha256"] != context_sha256
            or snapshot["last_completed_page"] != output.target_page_range.end_page
        ):
            raise ProvenanceMismatchError(
                "completed batch context-snapshot linkage mismatch"
            )
        snapshot_context = ProcessingContext.model_validate_json(
            snapshot["payload_json"]
        )
        if snapshot_context != output.next_context:
            raise ProvenanceMismatchError(
                "completed batch context snapshot payload mismatch"
            )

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
                (run_id, output.batch_id),
            ).fetchall()
        )
        if actual_records != expected_records:
            raise ProvenanceMismatchError(
                "completed batch generated-record index mismatch"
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
                "completed batch active OpenSpan state mismatch"
            )
        for open_span_id in output.resolved_open_span_ids:
            row = connection.execute(
                "SELECT * FROM open_spans WHERE run_id = ? AND open_span_id = ?",
                (run_id, open_span_id),
            ).fetchone()
            if row is None or (
                row["status"] != "RESOLVED"
                or row["resolved_by_batch_id"] != output.batch_id
                or json.loads(row["resolved_by_fact_ids_json"])
                != output.resolved_open_span_fact_ids[open_span_id]
            ):
                raise ProvenanceMismatchError(
                    f"completed batch resolved OpenSpan mismatch: {open_span_id}"
                )

    @staticmethod
    def _insert_generated_records(
        connection: sqlite3.Connection,
        run_id: str,
        output: BatchOutput,
        created_at: str,
    ) -> None:
        for record, record_id, record_type in PipelineState._typed_output_records(output):
            payload = record.model_dump(mode="json")  # type: ignore[attr-defined]
            payload_json = json.dumps(
                payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            payload_sha256 = ids.content_hash(payload)
            canonical = connection.execute(
                "SELECT * FROM canonical_records WHERE record_id = ?",
                (record_id,),
            ).fetchone()
            if canonical is None:
                connection.execute(
                    """
                    INSERT INTO canonical_records(
                        record_id, document_id, document_version_id,
                        source_sha256, record_type, payload_sha256,
                        payload_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record_id,
                        output.document_id,
                        output.document_version_id,
                        output.source_sha256,
                        record_type,
                        payload_sha256,
                        payload_json,
                        created_at,
                    ),
                )
            elif (
                canonical["document_id"] != output.document_id
                or canonical["document_version_id"] != output.document_version_id
                or canonical["source_sha256"] != output.source_sha256
                or canonical["record_type"] != record_type
                or canonical["payload_sha256"] != payload_sha256
                or canonical["payload_json"] != payload_json
            ):
                raise StateError(
                    f"deterministic canonical-record collision: {record_id}"
                )
            try:
                connection.execute(
                    """
                    INSERT INTO generated_records(
                        run_id, batch_id, record_id, record_type, created_at
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (run_id, output.batch_id, record_id, record_type, created_at),
                )
            except sqlite3.IntegrityError as exc:
                existing = connection.execute(
                    """
                    SELECT * FROM generated_records
                    WHERE run_id = ? AND record_id = ?
                    """,
                    (run_id, record_id),
                ).fetchone()
                if existing is None or existing["batch_id"] != output.batch_id:
                    raise StateError(
                        f"duplicate generated record ID across batches: {record_id}"
                    ) from exc
                raise StateError(
                    f"duplicate generated record ID within batch: {record_id}"
                ) from exc
