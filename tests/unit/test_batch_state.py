"""Transactional SQLite state-machine tests."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest

from vietchronicle.batch import ids
from vietchronicle.batch.io import atomic_write_model
from vietchronicle.batch.state import (
    BatchStatus,
    InvalidTransitionError,
    PipelineState,
    ProvenanceMismatchError,
    SQLITE_SCHEMA_VERSION,
)
from vietchronicle.batch.validation import finalize_context_projection

from tests.unit.batch_factories import (
    WORKER_ID,
    initialize_fake_workflow,
    make_output,
    prepare_workflow,
)


def test_sqlite_initialization_creates_authoritative_schema(tmp_path: Path) -> None:
    """Initialization creates every required authoritative state table."""

    workflow = initialize_fake_workflow(tmp_path)
    expected_tables = {
        "documents",
        "runs",
        "pages",
        "batches",
        "artifacts",
        "open_spans",
        "context_snapshots",
        "validation_issues",
        "review_items",
        "checkpoints",
        "generated_records",
        "batch_transitions",
    }

    with workflow.state.read_connection() as connection:
        actual_tables = {
            row["name"]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        schema_version = connection.execute(
            "SELECT value FROM schema_metadata WHERE key = 'schema_version'"
        ).fetchone()["value"]

    assert expected_tables <= actual_tables
    assert schema_version == SQLITE_SCHEMA_VERSION
    assert workflow.state.checkpoint(workflow.metadata.run_id)[
        "last_completed_page"
    ] == 0


def test_claim_is_exclusive_under_concurrent_workers(tmp_path: Path) -> None:
    """Two simultaneous workers cannot both own the sole pending batch."""

    workflow = initialize_fake_workflow(tmp_path)
    barrier = Barrier(2)

    def claim(worker_id: str) -> dict[str, object] | None:
        barrier.wait()
        row = PipelineState(workflow.paths.database).claim_next_batch(
            workflow.metadata.run_id,
            worker_id,
        )
        return None if row is None else dict(row)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(claim, ("worker-a", "worker-b")))

    successful = [result for result in results if result is not None]
    assert len(successful) == 1
    assert successful[0]["batch_id"] == ids.batch_id(26, 30)
    assert successful[0]["status"] == BatchStatus.CLAIMED
    assert successful[0]["claimed_by"] in {"worker-a", "worker-b"}
    assert workflow.state.claim_next_batch(
        workflow.metadata.run_id,
        "worker-c",
    ) is None


def test_invalid_status_transition_leaves_checkpoint_unchanged(tmp_path: Path) -> None:
    """PENDING cannot jump directly to COMPLETED."""

    workflow = initialize_fake_workflow(tmp_path)
    batch_id = ids.batch_id(26, 30)

    with pytest.raises(InvalidTransitionError, match="invalid transition"):
        workflow.state.transition_batch(
            workflow.metadata.run_id,
            batch_id,
            BatchStatus.COMPLETED,
        )

    assert workflow.state.get_batch(workflow.metadata.run_id, batch_id)[
        "status"
    ] == BatchStatus.PENDING
    assert workflow.state.checkpoint(workflow.metadata.run_id)[
        "last_completed_page"
    ] == 0


def test_scheduling_and_claiming_do_not_duplicate_batches(tmp_path: Path) -> None:
    """Repeated initialization/scheduling preserves one deterministic row."""

    workflow = initialize_fake_workflow(tmp_path)
    first = workflow.state.schedule_batches(workflow.metadata.run_id)
    second = workflow.state.schedule_batches(workflow.metadata.run_id)

    assert first == second == [ids.batch_id(26, 30)]
    assert len(workflow.state.list_batches(workflow.metadata.run_id)) == 1


def test_checkpoint_provenance_mismatch_rolls_back_completion(
    tmp_path: Path,
) -> None:
    """Corrupt checkpoint provenance blocks and rolls back the commit transaction."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    output = make_output(prepared.packet)
    run_id = prepared.metadata.run_id
    batch_id = prepared.packet.batch_id
    prepared.state.transition_batch(
        run_id,
        batch_id,
        BatchStatus.EXTRACTED,
        worker_id=WORKER_ID,
        claim_token=prepared.claim_token,
    )
    prepared.state.mark_validated(
        run_id,
        batch_id,
        prepared.packet,
        output,
        worker_id=WORKER_ID,
        claim_token=prepared.claim_token,
    )
    output_path = prepared.paths.output_path(26, 30)
    atomic_write_model(output_path, output)
    finalize_context_projection(prepared.paths, output)
    with prepared.state.transaction(immediate=True) as connection:
        connection.execute(
            "UPDATE checkpoints SET source_sha256 = ? WHERE run_id = ?",
            ("f" * 64, run_id),
        )

    with pytest.raises(
        ProvenanceMismatchError,
        match="checkpoint provenance mismatch",
    ):
        prepared.state.commit_completed_batch(
            run_id,
            output,
            worker_id=WORKER_ID,
            claim_token=prepared.claim_token,
        )

    assert prepared.state.get_batch(run_id, batch_id)["status"] == BatchStatus.VALIDATED
    assert prepared.state.checkpoint(run_id)["last_completed_page"] == 0
    with prepared.state.read_connection() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM context_snapshots WHERE run_id = ?",
            (run_id,),
        ).fetchone()[0] == 0
        output_artifacts = connection.execute(
            """
            SELECT COUNT(*) FROM artifacts
            WHERE run_id = ? AND artifact_kind IN ('batch_output', 'current_context')
            """,
            (run_id,),
        ).fetchone()[0]
    assert output_artifacts == 0


def test_different_source_hash_requires_explicit_new_version(tmp_path: Path) -> None:
    """A logical document cannot silently reuse state for changed source bytes."""

    workflow = initialize_fake_workflow(tmp_path)
    changed_hash = ids.sha256_text("changed source")

    with pytest.raises(ProvenanceMismatchError, match="different source SHA-256"):
        workflow.state.register_document(
            document_id=workflow.metadata.document_id,
            document_version_id=ids.document_version_id(
                workflow.metadata.document_id,
                changed_hash,
            ),
            source_path=tmp_path / "changed.pdf",
            source_sha256=changed_hash,
            page_count=workflow.metadata.page_count,
        )
