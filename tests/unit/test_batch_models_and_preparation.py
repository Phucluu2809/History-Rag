"""Schema, deterministic identity, and packet-preparation tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from vietchronicle.batch import ids
from vietchronicle.batch.io import atomic_write_model, load_model
from vietchronicle.batch.models import BatchOutput, ProcessingContext
from vietchronicle.batch.preparation import inspect_pages

from tests.unit.batch_factories import (
    initialize_fake_workflow,
    make_fact,
    make_output,
    prepare_workflow,
)


def test_deterministic_batch_and_fact_ids(tmp_path: Path) -> None:
    """IDs remain stable across retries and harmless claim whitespace."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    span_id = prepared.packet.target_pages[0].source_spans[0].span_id

    assert ids.batch_id(26, 30) == "batch-dvsktt-0026-0030"
    assert ids.batch_id(26, 30) == ids.batch_id(26, 30)
    first = ids.fact_id(
        prepared.metadata.document_version_id,
        [span_id],
        "A   source-grounded\nclaim.",
    )
    retry = ids.fact_id(
        prepared.metadata.document_version_id,
        [span_id],
        "A source-grounded claim.",
    )
    changed_evidence = ids.fact_id(
        prepared.metadata.document_version_id,
        [prepared.packet.target_pages[1].source_spans[0].span_id],
        "A source-grounded claim.",
    )

    assert first == retry
    assert changed_evidence != first


def test_processing_context_schema_is_strict_and_round_trips(tmp_path: Path) -> None:
    """The compact context requires provenance and rejects extra fields."""

    workflow = initialize_fake_workflow(tmp_path)
    original = load_model(workflow.paths.current_context, ProcessingContext)
    copy_path = tmp_path / "round-trip-context.json"
    atomic_write_model(copy_path, original)

    assert original.schema_version == "1.0"
    assert original.document_id == workflow.metadata.document_id
    assert original.document_version_id == workflow.metadata.document_version_id
    assert original.source_sha256 == workflow.metadata.source_sha256
    assert original.last_completed_page == 0
    assert original.next_page == 1
    assert load_model(copy_path, ProcessingContext) == original

    with_extra = original.model_dump(mode="json")
    with_extra["private_reasoning"] = "must never be persisted"
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        ProcessingContext.model_validate(with_extra)

    without_provenance = original.model_dump(mode="json")
    without_provenance.pop("source_sha256")
    with pytest.raises(ValidationError, match="Field required"):
        ProcessingContext.model_validate(without_provenance)


def test_prepare_packet_includes_25_target_26_to_30_and_31(tmp_path: Path) -> None:
    """The pilot packet includes boundary pages without changing their roles."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    packet = prepared.packet

    assert [page.page_number for page in packet.context_before] == [25]
    assert [page.page_number for page in packet.target_pages] == [26, 27, 28, 29, 30]
    assert [page.page_number for page in packet.context_after] == [31]
    assert packet.batch_context.context_before_page_numbers == [25]
    assert packet.batch_context.target_page_numbers == [26, 27, 28, 29, 30]
    assert packet.batch_context.context_after_page_numbers == [31]
    assert packet.batch_context.ownership_rule == "ending_evidence_page"
    assert "[CONTEXT_BEFORE PAGE 25]" in packet.raw_text
    assert "[TARGET PAGE 26]" in packet.raw_text
    assert "[TARGET PAGE 30]" in packet.raw_text
    assert "[CONTEXT_AFTER PAGE 31]" in packet.raw_text
    assert packet.content_hash == ids.packet_hash(packet.model_dump(mode="json"))
    assert prepared.paths.packet_path(26, 30).is_file()
    assert not prepared.paths.output_path(26, 30).exists()

    with prepared.state.read_connection() as connection:
        registered_pages = {
            row["page_number"]
            for row in connection.execute(
                "SELECT page_number FROM pages WHERE run_id = ?",
                (prepared.metadata.run_id,),
            ).fetchall()
        }
    assert registered_pages == set(range(25, 32))
    assert list(prepared.paths.source_pdf.parent.iterdir()) == [
        prepared.paths.source_pdf
    ]


def test_independent_page_diagnostics_do_not_create_knowledge_outputs(
    tmp_path: Path,
) -> None:
    """Pages 1, 3, and 5 can be inspected without becoming batches."""

    workflow = initialize_fake_workflow(tmp_path)
    original_batches = [
        dict(row) for row in workflow.state.list_batches(workflow.metadata.run_id)
    ]

    pages = inspect_pages(
        workflow.paths,
        workflow.state,
        workflow.metadata,
        workflow.reader,
        [1, 3, 5],
    )

    assert [page.page_number for page in pages] == [1, 3, 5]
    assert all(workflow.paths.page_path(page).is_file() for page in (1, 3, 5))
    assert [
        dict(row) for row in workflow.state.list_batches(workflow.metadata.run_id)
    ] == original_batches
    assert not workflow.paths.outputs_dir.exists() or not any(
        workflow.paths.outputs_dir.iterdir()
    )


def test_batch_output_rejects_duplicate_fact_id(tmp_path: Path) -> None:
    """A retry cannot put the same deterministic FactUnit into an output twice."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    fact = make_fact(prepared.packet)

    with pytest.raises(ValidationError, match="duplicate deterministic record ID"):
        BatchOutput.model_validate(
            make_output(prepared.packet).model_dump(mode="json")
            | {
                "facts": [
                    fact.model_dump(mode="json"),
                    fact.model_dump(mode="json"),
                ],
                "next_context": (
                    make_output(prepared.packet, facts=[fact])
                    .next_context.model_dump(mode="json")
                ),
            }
        )
