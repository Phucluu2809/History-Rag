"""Full-corpus scheduling and cross-run persistence regressions."""

from __future__ import annotations

from pathlib import Path

import pytest

from vietchronicle.batch import ids
from vietchronicle.batch.io import atomic_write_model
from vietchronicle.batch.orchestrator import LoopOptions
from vietchronicle.batch.preparation import initialize_workflow
from vietchronicle.batch.validation import OutputValidationError, validate_and_commit

from tests.unit.batch_factories import (
    WORKER_ID,
    FakePageTextReader,
    WorkflowFixture,
    initialize_fake_workflow,
    make_fact,
    make_open_span,
    make_output,
    prepare_workflow,
)


def _complete(prepared, output) -> None:
    page_range = prepared.packet.target_page_range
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
    assert result.output_path == prepared.state.expected_output_path(
        prepared.metadata.run_id,
        prepared.packet.batch_id,
    )


def test_full_source_range_schedules_one_terminal_short_batch(tmp_path: Path) -> None:
    """2,546 source pages become 509 full batches plus one terminal page."""

    LoopOptions(start_page=1, end_page=2546, batch_size=5).validate()
    workflow = initialize_fake_workflow(
        tmp_path,
        start_page=1,
        end_page=2546,
        batch_size=5,
        page_count=2546,
    )

    batches = workflow.state.list_batches(workflow.metadata.run_id)
    assert len(batches) == 510
    assert (
        batches[0]["batch_id"],
        batches[0]["start_page"],
        batches[0]["end_page"],
    ) == ("batch-dvsktt-0001-0005", 1, 5)
    assert (
        batches[-1]["batch_id"],
        batches[-1]["start_page"],
        batches[-1]["end_page"],
    ) == ("batch-dvsktt-2546-2546", 2546, 2546)


def test_first_and_terminal_packets_have_correct_context_roles(tmp_path: Path) -> None:
    """Source boundaries omit unavailable context without inventing pages."""

    first = prepare_workflow(
        initialize_fake_workflow(
            tmp_path / "first",
            start_page=1,
            end_page=5,
            batch_size=5,
            page_count=2546,
        )
    ).packet
    assert first.context_before == []
    assert [page.page_number for page in first.target_pages] == [1, 2, 3, 4, 5]
    assert [page.page_number for page in first.context_after] == [6]

    terminal = prepare_workflow(
        initialize_fake_workflow(
            tmp_path / "terminal",
            start_page=2546,
            end_page=2546,
            batch_size=5,
            page_count=2546,
        )
    ).packet
    assert [page.page_number for page in terminal.context_before] == [2545]
    assert [page.page_number for page in terminal.target_pages] == [2546]
    assert terminal.context_after == []


def test_short_batch_is_rejected_before_source_eof(tmp_path: Path) -> None:
    """A bounded middle range cannot masquerade as a terminal source batch."""

    paths = initialize_fake_workflow(
        tmp_path / "seed",
        start_page=1,
        end_page=5,
        page_count=40,
    ).paths
    other_root = tmp_path / "invalid"
    other_paths = type(paths)(other_root)
    other_paths.source_pdf.parent.mkdir(parents=True, exist_ok=True)
    other_paths.source_pdf.write_bytes(b"offline fake source bytes for hashing only")

    with pytest.raises(ValueError, match="only when the run ends at source EOF"):
        initialize_workflow(
            other_paths,
            start_page=6,
            end_page=8,
            batch_size=5,
            reader=FakePageTextReader(page_count=40),
        )


def test_identical_canonical_record_can_recur_in_independent_run(
    tmp_path: Path,
) -> None:
    """Run membership is scoped while deterministic record identity stays stable."""

    first = prepare_workflow(
        initialize_fake_workflow(
            tmp_path,
            start_page=26,
            end_page=30,
            page_count=40,
        )
    )
    first_fact = make_fact(first.packet)
    _complete(first, make_output(first.packet, facts=[first_fact]))

    reader = FakePageTextReader(page_count=40)
    second_state, second_metadata, _ = initialize_workflow(
        first.paths,
        start_page=26,
        end_page=35,
        batch_size=5,
        reader=reader,
    )
    second = prepare_workflow(
        WorkflowFixture(
            paths=first.paths,
            state=second_state,
            metadata=second_metadata,
            reader=reader,
        )
    )
    second_fact = make_fact(second.packet)
    assert second_fact.fact_id == first_fact.fact_id
    assert second_fact.model_dump(mode="json") == first_fact.model_dump(mode="json")
    _complete(second, make_output(second.packet, facts=[second_fact]))

    with second.state.read_connection() as connection:
        occurrences = connection.execute(
            "SELECT run_id, batch_id FROM generated_records WHERE record_id = ?",
            (first_fact.fact_id,),
        ).fetchall()
        canonical_count = connection.execute(
            "SELECT COUNT(*) FROM canonical_records WHERE record_id = ?",
            (first_fact.fact_id,),
        ).fetchone()[0]
    assert {row["run_id"] for row in occurrences} == {
        first.metadata.run_id,
        second.metadata.run_id,
    }
    assert canonical_count == 1
    assert ids.batch_id(26, 30) == occurrences[0]["batch_id"]


def test_terminal_source_batch_cannot_complete_with_unreviewed_open_span(
    tmp_path: Path,
) -> None:
    """An unfinished fragment at immutable EOF cannot advance the checkpoint."""

    prepared = prepare_workflow(
        initialize_fake_workflow(
            tmp_path,
            start_page=2546,
            end_page=2546,
            batch_size=5,
            page_count=2546,
        )
    )
    open_span = make_open_span(prepared.packet, page_number=2546)
    output = make_output(prepared.packet, open_spans=[open_span])
    atomic_write_model(
        prepared.state.expected_temporary_output_path(
            prepared.metadata.run_id,
            prepared.packet.batch_id,
        ),
        output,
    )

    with pytest.raises(
        OutputValidationError,
        match="source-EOF output cannot complete",
    ):
        validate_and_commit(
            prepared.paths,
            prepared.state,
            run_id=prepared.metadata.run_id,
            batch_id=prepared.packet.batch_id,
            worker_id=WORKER_ID,
            claim_token=prepared.claim_token,
        )

    assert prepared.state.checkpoint(
        prepared.metadata.run_id
    )["last_completed_page"] == 0
