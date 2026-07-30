"""Regression coverage for state-machine trust boundaries and schema upgrades."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.unit.batch_factories import (
    WORKER_ID,
    initialize_fake_workflow,
    make_fact,
    make_output,
    make_review_item,
    prepare_workflow,
)
from vietchronicle.batch.io import atomic_write_model
from vietchronicle.batch.models import ReviewItem
from vietchronicle.batch.review import render_manual_review_queue
from vietchronicle.batch.state import (
    BatchStatus,
    InvalidTransitionError,
    SQLITE_SCHEMA_VERSION,
)
from vietchronicle.batch.validation import (
    finalize_context_projection,
    validate_and_commit,
)


def test_completion_revalidates_even_if_validated_status_was_forged(
    tmp_path: Path,
) -> None:
    """Neither the generic transition nor a forged legacy row bypasses ownership."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    invalid_output = make_output(
        prepared.packet,
        facts=[make_fact(prepared.packet, evidence_pages=(31,))],
    )
    run_id = prepared.metadata.run_id
    batch_id = prepared.packet.batch_id
    prepared.state.transition_batch(
        run_id,
        batch_id,
        BatchStatus.EXTRACTED,
        worker_id=WORKER_ID,
        claim_token=prepared.claim_token,
    )

    with pytest.raises(InvalidTransitionError, match="requires mark_validated"):
        prepared.state.transition_batch(
            run_id,
            batch_id,
            BatchStatus.VALIDATED,
            worker_id=WORKER_ID,
            claim_token=prepared.claim_token,
        )

    # Simulate a VALIDATED row left by the pre-hardening schema/API. The commit
    # boundary must distrust the status and rerun packet/output validation.
    with prepared.state.transaction(immediate=True) as connection:
        connection.execute(
            """
            UPDATE batches SET status = 'VALIDATED'
            WHERE run_id = ? AND batch_id = ?
            """,
            (run_id, batch_id),
        )
    atomic_write_model(
        prepared.state.expected_output_path(run_id, batch_id), invalid_output
    )
    finalize_context_projection(prepared.paths, invalid_output)

    with pytest.raises(ValueError, match="ending_evidence_page ownership"):
        prepared.state.commit_completed_batch(
            run_id,
            invalid_output,
            worker_id=WORKER_ID,
            claim_token=prepared.claim_token,
        )

    assert prepared.state.get_batch(run_id, batch_id)["status"] == BatchStatus.VALIDATED
    assert prepared.state.checkpoint(run_id)["last_completed_page"] == 0


def test_reopened_review_item_updates_columns_before_blocking_recheck(
    tmp_path: Path,
) -> None:
    """A retry cannot retain stale blocking columns or evade the post-upsert check."""

    first = prepare_workflow(initialize_fake_workflow(tmp_path))
    blocking_item = make_review_item(first.packet)
    first_output = make_output(first.packet, review_items=[blocking_item])
    atomic_write_model(
        first.state.expected_temporary_output_path(
            first.metadata.run_id, first.packet.batch_id
        ),
        first_output,
    )
    result = validate_and_commit(
        first.paths,
        first.state,
        run_id=first.metadata.run_id,
        batch_id=first.packet.batch_id,
        worker_id=WORKER_ID,
        claim_token=first.claim_token,
    )
    assert result.status == BatchStatus.REVIEW_REQUIRED

    first.state.resolve_review_item(
        first.metadata.run_id,
        blocking_item.review_item_id,
        reviewer="fixture-auditor",
        resolution_note="retry as a non-blocking advisory",
    )
    render_manual_review_queue(
        first.paths,
        first.state,
        run_id=first.metadata.run_id,
    )
    first.state.reset_for_resume(
        first.metadata.run_id,
        first.packet.batch_id,
        worker_id=WORKER_ID,
    )
    retried = prepare_workflow(first)
    reopened_blocking_item = make_review_item(retried.packet)
    reopened_output = make_output(
        retried.packet, review_items=[reopened_blocking_item]
    )
    retried.state.transition_batch(
        retried.metadata.run_id,
        retried.packet.batch_id,
        BatchStatus.EXTRACTED,
        worker_id=WORKER_ID,
        claim_token=retried.claim_token,
    )
    # Simulate a legacy/forged VALIDATED status so the low-level commit path,
    # rather than validate_and_commit's earlier review branch, exercises the
    # authoritative post-upsert blocking check.
    with retried.state.transaction(immediate=True) as connection:
        connection.execute(
            """
            UPDATE batches SET status = 'VALIDATED'
            WHERE run_id = ? AND batch_id = ?
            """,
            (retried.metadata.run_id, retried.packet.batch_id),
        )
    atomic_write_model(
        retried.state.expected_output_path(
            retried.metadata.run_id, retried.packet.batch_id
        ),
        reopened_output,
    )
    finalize_context_projection(retried.paths, reopened_output)
    with pytest.raises(
        InvalidTransitionError,
        match="unresolved blocking review items",
    ):
        retried.state.commit_completed_batch(
            retried.metadata.run_id,
            reopened_output,
            worker_id=WORKER_ID,
            claim_token=retried.claim_token,
        )
    with retried.state.read_connection() as connection:
        rolled_back = connection.execute(
            "SELECT * FROM review_items WHERE review_item_id = ?",
            (reopened_blocking_item.review_item_id,),
        ).fetchone()
    assert rolled_back is not None
    assert rolled_back["resolved"] == 1
    assert retried.state.checkpoint(retried.metadata.run_id)["last_completed_page"] == 0

    retried.state.mark_failed(
        retried.metadata.run_id,
        retried.packet.batch_id,
        retryable=True,
        error="expected post-upsert review rejection",
        worker_id=WORKER_ID,
        claim_token=retried.claim_token,
    )
    retried.state.reset_for_resume(
        retried.metadata.run_id,
        retried.packet.batch_id,
        worker_id=WORKER_ID,
    )
    final_retry = prepare_workflow(retried)
    item_payload = make_review_item(final_retry.packet).model_dump(mode="json")
    item_payload["blocking"] = False
    nonblocking_item = ReviewItem.model_validate(item_payload)
    assert nonblocking_item.review_item_id == blocking_item.review_item_id
    retried_output = make_output(final_retry.packet, review_items=[nonblocking_item])
    atomic_write_model(
        final_retry.state.expected_temporary_output_path(
            final_retry.metadata.run_id, final_retry.packet.batch_id
        ),
        retried_output,
    )

    completed = validate_and_commit(
        final_retry.paths,
        final_retry.state,
        run_id=final_retry.metadata.run_id,
        batch_id=final_retry.packet.batch_id,
        worker_id=WORKER_ID,
        claim_token=final_retry.claim_token,
    )
    assert completed.status == BatchStatus.COMPLETED
    with final_retry.state.read_connection() as connection:
        row = connection.execute(
            "SELECT * FROM review_items WHERE review_item_id = ?",
            (nonblocking_item.review_item_id,),
        ).fetchone()
    assert row is not None
    assert row["blocking"] == 0
    assert row["resolved"] == 0
    assert json.loads(row["payload_json"])["blocking"] is False


def test_schema_13_pages_migrate_without_loss_and_allow_overlapping_runs(
    tmp_path: Path,
) -> None:
    """The explicit 1.3 -> 1.4 rebuild preserves rows and scopes page IDs by run."""

    first = prepare_workflow(initialize_fake_workflow(tmp_path))
    with first.state.read_connection() as connection:
        before = [dict(row) for row in connection.execute(
            "SELECT * FROM pages ORDER BY page_number"
        ).fetchall()]
    assert before

    # Recreate the exact legacy key shape around real fixture rows, then invoke
    # normal initialization to exercise the production migration.
    with first.state.transaction(immediate=True) as connection:
        connection.execute("ALTER TABLE pages RENAME TO pages_schema_v14_backup")
        connection.execute(
            """
            CREATE TABLE pages (
                page_id TEXT PRIMARY KEY,
                run_id TEXT NOT NULL REFERENCES runs(run_id),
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
                UNIQUE (run_id, page_number)
            )
            """
        )
        connection.execute(
            """
            INSERT INTO pages(
                page_id, run_id, document_id, document_version_id,
                source_sha256, page_number, raw_text_sha256,
                normalized_text_sha256, char_count, artifact_path,
                warnings_json, created_at
            )
            SELECT
                page_id, run_id, document_id, document_version_id,
                source_sha256, page_number, raw_text_sha256,
                normalized_text_sha256, char_count, artifact_path,
                warnings_json, created_at
            FROM pages_schema_v14_backup
            """
        )
        connection.execute("DROP TABLE pages_schema_v14_backup")
        connection.execute(
            "UPDATE schema_metadata SET value = '1.3' WHERE key = 'schema_version'"
        )

    first.state.initialize()
    with first.state.read_connection() as connection:
        after = [dict(row) for row in connection.execute(
            "SELECT * FROM pages ORDER BY page_number"
        ).fetchall()]
        primary_key = {
            row["name"]: row["pk"]
            for row in connection.execute("PRAGMA table_info(pages)").fetchall()
            if row["pk"]
        }
        schema_version = connection.execute(
            "SELECT value FROM schema_metadata WHERE key = 'schema_version'"
        ).fetchone()[0]
    assert after == before
    assert primary_key == {"run_id": 1, "page_id": 2}
    assert schema_version == SQLITE_SCHEMA_VERSION == "1.4"

    second = prepare_workflow(
        initialize_fake_workflow(tmp_path, start_page=31, end_page=35)
    )
    with second.state.read_connection() as connection:
        overlapping = connection.execute(
            """
            SELECT run_id, page_id, artifact_path FROM pages
            WHERE page_number = 31 ORDER BY run_id
            """
        ).fetchall()
    assert len(overlapping) == 2
    assert overlapping[0]["page_id"] == overlapping[1]["page_id"]
    assert overlapping[0]["artifact_path"] != overlapping[1]["artifact_path"]
    assert second.packet.target_page_range.start_page == 31
