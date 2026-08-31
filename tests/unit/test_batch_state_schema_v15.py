"""SQLite 1.4 -> 1.5 migration and run-scoped identity regressions."""

from __future__ import annotations

import json
from pathlib import Path

from vietchronicle.batch import ids
from vietchronicle.batch.io import atomic_write_model
from vietchronicle.batch.preparation import initialize_workflow
from vietchronicle.batch.state import SQLITE_SCHEMA_VERSION, PipelineState
from vietchronicle.batch.validation import (
    validate_and_commit,
    validation_issue_for_exception,
)

from tests.unit.batch_factories import (
    WORKER_ID,
    WorkflowFixture,
    initialize_fake_workflow,
    make_fact,
    make_output,
    make_review_item,
    prepare_workflow,
)


def _complete(prepared, output) -> None:
    """Commit one fixture output through the public validation path."""

    atomic_write_model(
        prepared.state.expected_temporary_output_path(
            prepared.metadata.run_id,
            prepared.packet.batch_id,
        ),
        output,
    )
    result = validate_and_commit(
        prepared.paths,
        prepared.state,
        run_id=prepared.metadata.run_id,
        batch_id=prepared.packet.batch_id,
        worker_id=WORKER_ID,
        claim_token=prepared.claim_token,
    )
    assert result.checkpoint_advanced is True


def _review(prepared):
    """Persist one deterministic review item through normal workflow APIs."""

    item = make_review_item(prepared.packet)
    atomic_write_model(
        prepared.state.expected_temporary_output_path(
            prepared.metadata.run_id,
            prepared.packet.batch_id,
        ),
        make_output(prepared.packet, review_items=[item]),
    )
    result = validate_and_commit(
        prepared.paths,
        prepared.state,
        run_id=prepared.metadata.run_id,
        batch_id=prepared.packet.batch_id,
        worker_id=WORKER_ID,
        claim_token=prepared.claim_token,
    )
    assert result.checkpoint_advanced is False
    return item


def _second_run(first, *, start_page: int, end_page: int):
    """Create a distinct run over the same immutable fake source."""

    state, metadata, reader = initialize_workflow(
        first.paths,
        start_page=start_page,
        end_page=end_page,
        batch_size=5,
        reader=first.reader,
    )
    assert metadata.run_id != first.metadata.run_id
    return prepare_workflow(
        WorkflowFixture(
            paths=first.paths,
            state=state,
            metadata=metadata,
            reader=reader,
        )
    )


def _primary_key(connection, table_name: str) -> dict[str, int]:
    return {
        str(row["name"]): int(row["pk"])
        for row in connection.execute(
            f"PRAGMA table_info({table_name})"
        ).fetchall()
        if int(row["pk"]) > 0
    }


def _rows(state: PipelineState, table_name: str) -> list[dict[str, object]]:
    with state.read_connection() as connection:
        return [
            dict(row)
            for row in connection.execute(
                f"SELECT * FROM {table_name} ORDER BY run_id"
            ).fetchall()
        ]


def _downgrade_run_scoped_tables_to_v14(state: PipelineState) -> None:
    """Recreate the exact v1.4 key layouts around real fixture rows."""

    connection = state.connect()
    try:
        connection.execute("PRAGMA foreign_keys = OFF")
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("DROP TRIGGER IF EXISTS complete_requires_durable_state")

        connection.execute(
            "ALTER TABLE validation_issues RENAME TO validation_issues_v15"
        )
        connection.execute(
            """
            CREATE TABLE validation_issues (
                issue_id TEXT PRIMARY KEY,
                run_id TEXT NOT NULL REFERENCES runs(run_id),
                batch_id TEXT NOT NULL,
                severity TEXT NOT NULL,
                code TEXT NOT NULL,
                message TEXT NOT NULL,
                blocks_completion INTEGER NOT NULL,
                payload_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            INSERT INTO validation_issues
            SELECT * FROM validation_issues_v15
            """
        )
        connection.execute("DROP TABLE validation_issues_v15")

        connection.execute("ALTER TABLE review_items RENAME TO review_items_v15")
        connection.execute(
            """
            CREATE TABLE review_items (
                review_item_id TEXT PRIMARY KEY,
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
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            INSERT INTO review_items
            SELECT * FROM review_items_v15
            """
        )
        connection.execute("DROP TABLE review_items_v15")

        connection.execute(
            "ALTER TABLE context_snapshots RENAME TO context_snapshots_v15"
        )
        connection.execute(
            """
            CREATE TABLE context_snapshots (
                snapshot_id TEXT PRIMARY KEY,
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
                UNIQUE (run_id, batch_id)
            )
            """
        )
        connection.execute(
            """
            INSERT INTO context_snapshots
            SELECT * FROM context_snapshots_v15
            """
        )
        connection.execute("DROP TABLE context_snapshots_v15")

        connection.execute(
            "ALTER TABLE generated_records RENAME TO generated_records_v15"
        )
        connection.execute(
            """
            CREATE TABLE generated_records (
                record_id TEXT PRIMARY KEY,
                run_id TEXT NOT NULL REFERENCES runs(run_id),
                batch_id TEXT NOT NULL,
                record_type TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            INSERT INTO generated_records(
                record_id, run_id, batch_id, record_type, created_at
            )
            SELECT record_id, run_id, batch_id, record_type, created_at
            FROM generated_records_v15
            """
        )
        connection.execute("DROP TABLE generated_records_v15")
        connection.execute("DROP TABLE canonical_records")
        connection.execute(
            """
            UPDATE schema_metadata
            SET value = '1.4'
            WHERE key = 'schema_version'
            """
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def test_schema_14_to_15_migration_preserves_rows_and_builds_registry(
    tmp_path: Path,
) -> None:
    """Every v1.4 row survives while generated payloads become canonical."""

    completed = prepare_workflow(initialize_fake_workflow(tmp_path))
    fact = make_fact(completed.packet)
    issue = validation_issue_for_exception(
        completed.packet,
        "FIXTURE_VALIDATION_ERROR",
        ValueError("repeatable fixture failure"),
    )
    completed.state.save_validation_issues(completed.metadata.run_id, [issue])
    _complete(completed, make_output(completed.packet, facts=[fact]))

    review_run = prepare_workflow(
        initialize_fake_workflow(tmp_path, start_page=31, end_page=35)
    )
    _review(review_run)

    migrated_tables = (
        "validation_issues",
        "review_items",
        "context_snapshots",
        "generated_records",
    )
    before = {table: _rows(completed.state, table) for table in migrated_tables}
    assert all(before.values())

    _downgrade_run_scoped_tables_to_v14(completed.state)
    completed.state.initialize()

    after = {table: _rows(completed.state, table) for table in migrated_tables}
    assert after == before
    with completed.state.read_connection() as connection:
        schema_version = connection.execute(
            "SELECT value FROM schema_metadata WHERE key = 'schema_version'"
        ).fetchone()[0]
        primary_keys = {
            table: _primary_key(connection, table)
            for table in migrated_tables
        }
        canonical = dict(
            connection.execute(
                "SELECT * FROM canonical_records WHERE record_id = ?",
                (fact.fact_id,),
            ).fetchone()
        )
        trigger = connection.execute(
            """
            SELECT name FROM sqlite_master
            WHERE type = 'trigger' AND name = 'complete_requires_durable_state'
            """
        ).fetchone()

    assert schema_version == SQLITE_SCHEMA_VERSION == "1.5"
    assert primary_keys == {
        "validation_issues": {"run_id": 1, "issue_id": 2},
        "review_items": {"run_id": 1, "review_item_id": 2},
        "context_snapshots": {"run_id": 1, "snapshot_id": 2},
        "generated_records": {"run_id": 1, "record_id": 2},
    }
    fact_payload = fact.model_dump(mode="json")
    assert canonical["record_type"] == "FactUnit"
    assert canonical["payload_sha256"] == ids.content_hash(fact_payload)
    assert json.loads(canonical["payload_json"]) == fact_payload
    assert trigger is not None

    # Migration is idempotent after the first successful upgrade.
    completed.state.initialize()
    assert {table: _rows(completed.state, table) for table in migrated_tables} == after


def test_validation_and_review_ids_are_independent_per_run(
    tmp_path: Path,
) -> None:
    """The same deterministic issue/review IDs may recur in independent runs."""

    first = prepare_workflow(initialize_fake_workflow(tmp_path))
    first_issue = validation_issue_for_exception(
        first.packet,
        "FIXTURE_VALIDATION_ERROR",
        ValueError("repeatable fixture failure"),
    )
    first.state.save_validation_issues(first.metadata.run_id, [first_issue])
    first_item = _review(first)

    second = _second_run(first, start_page=26, end_page=35)
    second_issue = validation_issue_for_exception(
        second.packet,
        "FIXTURE_VALIDATION_ERROR",
        ValueError("repeatable fixture failure"),
    )
    second.state.save_validation_issues(second.metadata.run_id, [second_issue])
    second_item = _review(second)

    assert second_issue.issue_id == first_issue.issue_id
    assert second_item.review_item_id == first_item.review_item_id
    with second.state.read_connection() as connection:
        issue_rows = connection.execute(
            """
            SELECT run_id FROM validation_issues
            WHERE issue_id = ? ORDER BY run_id
            """,
            (first_issue.issue_id,),
        ).fetchall()
        review_rows = connection.execute(
            """
            SELECT run_id FROM review_items
            WHERE review_item_id = ? ORDER BY run_id
            """,
            (first_item.review_item_id,),
        ).fetchall()

    expected_runs = {first.metadata.run_id, second.metadata.run_id}
    assert {row["run_id"] for row in issue_rows} == expected_runs
    assert {row["run_id"] for row in review_rows} == expected_runs


def test_context_and_generated_record_ids_are_independent_per_run(
    tmp_path: Path,
) -> None:
    """Canonical payload is shared, but snapshots and occurrences belong to runs."""

    first = prepare_workflow(initialize_fake_workflow(tmp_path))
    first_fact = make_fact(first.packet)
    first_output = make_output(first.packet, facts=[first_fact])
    _complete(first, first_output)

    second = _second_run(first, start_page=26, end_page=35)
    second_fact = make_fact(second.packet)
    second_output = make_output(second.packet, facts=[second_fact])
    _complete(second, second_output)

    assert second_fact == first_fact
    with second.state.read_connection() as connection:
        generated_rows = connection.execute(
            """
            SELECT run_id, batch_id FROM generated_records
            WHERE record_id = ? ORDER BY run_id
            """,
            (first_fact.fact_id,),
        ).fetchall()
        snapshot_rows = connection.execute(
            """
            SELECT run_id, snapshot_id, payload_json FROM context_snapshots
            WHERE batch_id = ? ORDER BY run_id
            """,
            (first.packet.batch_id,),
        ).fetchall()
        canonical_count = connection.execute(
            "SELECT COUNT(*) FROM canonical_records WHERE record_id = ?",
            (first_fact.fact_id,),
        ).fetchone()[0]

    expected_runs = {first.metadata.run_id, second.metadata.run_id}
    assert {row["run_id"] for row in generated_rows} == expected_runs
    assert {row["run_id"] for row in snapshot_rows} == expected_runs
    assert len({row["snapshot_id"] for row in snapshot_rows}) == 1
    assert len({row["payload_json"] for row in snapshot_rows}) == 1
    assert canonical_count == 1
    assert second.state.latest_context(first.metadata.run_id) == first_output.next_context
    assert second.state.latest_context(second.metadata.run_id) == second_output.next_context
