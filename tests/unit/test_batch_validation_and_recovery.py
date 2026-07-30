"""Ownership, atomic commit, review, idempotency, and crash-recovery tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from vietchronicle.batch.io import (
    atomic_write_json,
    atomic_write_model,
    finalize_staged_json,
    load_model,
)
from vietchronicle.batch.models import BatchOutput, ProcessingContext
from vietchronicle.batch.state import BatchStatus
from vietchronicle.batch.validation import (
    OutputValidationError,
    finalize_context_projection,
    validate_and_commit,
    validate_output_against_packet,
)

from tests.unit.batch_factories import (
    WORKER_ID,
    initialize_fake_workflow,
    make_fact,
    make_open_span,
    make_output,
    make_review_item,
    prepare_workflow,
)


def test_ending_evidence_page_ownership_accepts_only_target_owned_fact(
    tmp_path: Path,
) -> None:
    """Context-before may support a fact, but its ending page must be a target."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    allowed_fact = make_fact(prepared.packet, (25, 26))
    allowed_output = make_output(prepared.packet, facts=[allowed_fact])
    validate_output_against_packet(prepared.packet, allowed_output)

    for evidence_pages in ((25,), (31,)):
        context_owned_fact = make_fact(
            prepared.packet,
            evidence_pages,
            canonical_claim=f"Non-owned fact ending on page {evidence_pages[-1]}.",
        )
        output = make_output(prepared.packet, facts=[context_owned_fact])
        with pytest.raises(
            ValueError,
            match="violates ending_evidence_page ownership",
        ):
            validate_output_against_packet(prepared.packet, output)


def test_atomic_output_finalize_is_idempotent(tmp_path: Path) -> None:
    """A validated temporary output is renamed once and identical retry is a no-op."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    output = make_output(prepared.packet)
    temporary_path = prepared.paths.temporary_output_path(26, 30)
    final_path = prepared.paths.output_path(26, 30)
    atomic_write_model(temporary_path, output)

    validated, first_hash, renamed = finalize_staged_json(
        temporary_path,
        final_path,
        BatchOutput,
    )

    assert validated == output
    assert renamed is True
    assert final_path.is_file()
    assert not temporary_path.exists()
    assert load_model(final_path, BatchOutput) == output

    atomic_write_model(temporary_path, output)
    retried, retry_hash, retry_renamed = finalize_staged_json(
        temporary_path,
        final_path,
        BatchOutput,
    )
    assert retried == output
    assert retry_hash == first_hash
    assert retry_renamed is False
    assert not temporary_path.exists()


def test_invalid_staged_output_never_advances_checkpoint(tmp_path: Path) -> None:
    """Schema failure records a retryable failure without publishing output."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    temporary_path = prepared.paths.temporary_output_path(26, 30)
    atomic_write_json(temporary_path, {"unexpected": "invalid candidate"})

    with pytest.raises(OutputValidationError):
        validate_and_commit(
            prepared.paths,
            prepared.state,
            run_id=prepared.metadata.run_id,
            batch_id=prepared.packet.batch_id,
            worker_id=WORKER_ID,
            claim_token=prepared.claim_token,
        )

    assert prepared.state.checkpoint(prepared.metadata.run_id)[
        "last_completed_page"
    ] == 0
    assert prepared.state.get_batch(
        prepared.metadata.run_id,
        prepared.packet.batch_id,
    )["status"] == BatchStatus.FAILED_RETRYABLE
    assert not prepared.paths.output_path(26, 30).exists()
    assert temporary_path.exists()
    with prepared.state.read_connection() as connection:
        issue_count = connection.execute(
            "SELECT COUNT(*) FROM validation_issues WHERE run_id = ?",
            (prepared.metadata.run_id,),
        ).fetchone()[0]
    assert issue_count == 1


def test_review_required_output_does_not_complete_or_advance(
    tmp_path: Path,
) -> None:
    """Blocking review data remains staged and checkpoint-neutral."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    review_item = make_review_item(prepared.packet)
    output = make_output(prepared.packet, review_items=[review_item])
    temporary_path = prepared.paths.temporary_output_path(26, 30)
    atomic_write_model(temporary_path, output)

    result = validate_and_commit(
        prepared.paths,
        prepared.state,
        run_id=prepared.metadata.run_id,
        batch_id=prepared.packet.batch_id,
        worker_id=WORKER_ID,
        claim_token=prepared.claim_token,
    )

    assert result.status == BatchStatus.REVIEW_REQUIRED
    assert result.checkpoint_advanced is False
    assert result.output_path is None
    assert prepared.state.checkpoint(prepared.metadata.run_id)[
        "last_completed_page"
    ] == 0
    assert prepared.state.get_batch(
        prepared.metadata.run_id,
        prepared.packet.batch_id,
    )["status"] == BatchStatus.REVIEW_REQUIRED
    assert temporary_path.is_file()
    assert not prepared.paths.output_path(26, 30).exists()
    with prepared.state.read_connection() as connection:
        persisted = connection.execute(
            "SELECT review_item_id FROM review_items WHERE run_id = ?",
            (prepared.metadata.run_id,),
        ).fetchall()
    assert [row["review_item_id"] for row in persisted] == [
        review_item.review_item_id
    ]


def test_open_span_is_persisted_in_sqlite_and_context_snapshot(
    tmp_path: Path,
) -> None:
    """An unresolved target-page span survives a successful batch commit."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    open_span = make_open_span(prepared.packet)
    output = make_output(prepared.packet, open_spans=[open_span])
    atomic_write_model(prepared.paths.temporary_output_path(26, 30), output)

    result = validate_and_commit(
        prepared.paths,
        prepared.state,
        run_id=prepared.metadata.run_id,
        batch_id=prepared.packet.batch_id,
        worker_id=WORKER_ID,
        claim_token=prepared.claim_token,
    )

    assert result.status == BatchStatus.COMPLETED
    assert result.checkpoint_advanced is True
    active = prepared.state.active_open_spans(prepared.metadata.run_id)
    assert [record["open_span_id"] for record in active] == [
        open_span.open_span_id
    ]
    authoritative_context = prepared.state.latest_context(prepared.metadata.run_id)
    assert authoritative_context is not None
    assert authoritative_context.open_spans == [open_span]
    projection = load_model(prepared.paths.current_context, ProcessingContext)
    assert projection.open_spans == [open_span]


def test_resume_after_crash_between_atomic_write_and_sqlite_commit(
    tmp_path: Path,
) -> None:
    """A VALIDATED orphan official output can resume the original claim safely."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    output = make_output(prepared.packet)
    validate_output_against_packet(prepared.packet, output)
    run_id = prepared.metadata.run_id
    batch_id = prepared.packet.batch_id
    temporary_path = prepared.paths.temporary_output_path(26, 30)
    final_path = prepared.paths.output_path(26, 30)
    atomic_write_model(temporary_path, output)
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
    finalize_staged_json(temporary_path, final_path, BatchOutput)
    finalize_context_projection(prepared.paths, output)

    assert final_path.is_file()
    assert not temporary_path.exists()
    assert prepared.state.get_batch(run_id, batch_id)["status"] == BatchStatus.VALIDATED
    assert prepared.state.checkpoint(run_id)["last_completed_page"] == 0
    assert prepared.state.latest_context(run_id) is None

    resumed = validate_and_commit(
        prepared.paths,
        prepared.state,
        run_id=run_id,
        batch_id=batch_id,
        worker_id=WORKER_ID,
        claim_token=prepared.claim_token,
    )

    assert resumed.status == BatchStatus.COMPLETED
    assert resumed.checkpoint_advanced is True
    assert prepared.state.checkpoint(run_id)["last_completed_page"] == 30
    assert prepared.state.latest_context(run_id) == output.next_context


def test_completed_retry_is_idempotent_and_does_not_duplicate_records(
    tmp_path: Path,
) -> None:
    """Revalidating a completed batch cannot reinsert facts or move checkpoint."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    fact = make_fact(prepared.packet)
    output = make_output(prepared.packet, facts=[fact])
    atomic_write_model(prepared.paths.temporary_output_path(26, 30), output)
    arguments = {
        "run_id": prepared.metadata.run_id,
        "batch_id": prepared.packet.batch_id,
        "worker_id": WORKER_ID,
        "claim_token": prepared.claim_token,
    }

    first = validate_and_commit(prepared.paths, prepared.state, **arguments)
    retry = validate_and_commit(prepared.paths, prepared.state, **arguments)

    assert first.status == retry.status == BatchStatus.COMPLETED
    assert first.checkpoint_advanced is True
    assert retry.checkpoint_advanced is False
    assert prepared.state.checkpoint(prepared.metadata.run_id)[
        "last_completed_page"
    ] == 30
    with prepared.state.read_connection() as connection:
        generated = connection.execute(
            "SELECT record_id, batch_id FROM generated_records WHERE run_id = ?",
            (prepared.metadata.run_id,),
        ).fetchall()
        snapshots = connection.execute(
            "SELECT snapshot_id FROM context_snapshots WHERE run_id = ?",
            (prepared.metadata.run_id,),
        ).fetchall()
    assert [(row["record_id"], row["batch_id"]) for row in generated] == [
        (fact.fact_id, prepared.packet.batch_id)
    ]
    assert len(snapshots) == 1
