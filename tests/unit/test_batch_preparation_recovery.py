"""Regression tests for authoritative preparation and run-scoped paths."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

import vietchronicle.batch.orchestrator as orchestrator_module
from tests.unit.batch_factories import (
    WORKER_ID,
    initialize_fake_workflow,
    prepare_workflow,
)
from vietchronicle.batch import ids
from vietchronicle.batch.io import atomic_write_model, load_model, sha256_file
from vietchronicle.batch.models import BatchPacket, ProcessingContext
from vietchronicle.batch.orchestrator import (
    LoopOptions,
    OrchestratorMode,
    _prepare_one,
    dry_run_result,
)
from vietchronicle.batch.paths import WorkflowPaths
from vietchronicle.batch.preparation import (
    prepare_claimed_batch,
    reconcile_current_context,
)
from vietchronicle.batch.state import BatchStatus


def test_missing_snapshot_rebuilds_initial_context_instead_of_trusting_projection(
    tmp_path: Path,
) -> None:
    """A same-source, page-zero JSON projection cannot become authority."""

    workflow = initialize_fake_workflow(tmp_path)
    assert workflow.state.latest_context(workflow.metadata.run_id) is None
    original = load_model(workflow.paths.current_context, ProcessingContext)
    forged_payload = original.model_dump(mode="json")
    forged_payload["active_entities"] = ["forged-entity"]
    forged_payload["review_notes"] = ["uncommitted projection content"]
    forged_payload["updated_at"] = "2030-01-01T00:00:00+00:00"
    forged = ProcessingContext.model_validate(forged_payload)
    atomic_write_model(workflow.paths.current_context, forged)

    reconciled = reconcile_current_context(
        workflow.paths,
        workflow.state,
        workflow.metadata,
    )

    assert reconciled == original
    assert reconciled.active_entities == []
    assert reconciled.review_notes == []
    assert load_model(workflow.paths.current_context, ProcessingContext) == original


def test_crash_before_packet_registration_rebuilds_modified_packet_from_source(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An orphan packet is compared with a fresh candidate, never adopted by presence."""

    workflow = initialize_fake_workflow(tmp_path)
    claim = workflow.state.claim_next_batch(workflow.metadata.run_id, WORKER_ID)
    assert claim is not None
    claim_token = str(claim["claim_token"])
    original_transition = workflow.state.transition_batch

    def crash_before_registration(*args: object, **kwargs: object) -> None:
        raise RuntimeError("simulated crash before packet registration")

    monkeypatch.setattr(workflow.state, "transition_batch", crash_before_registration)
    with pytest.raises(RuntimeError, match="before packet registration"):
        prepare_claimed_batch(
            workflow.paths,
            workflow.state,
            workflow.metadata,
            workflow.reader,
            batch_id=str(claim["batch_id"]),
            worker_id=WORKER_ID,
            claim_token=claim_token,
        )

    packet_path = workflow.paths.packet_path(26, 30)
    rebuilt_from_source = load_model(packet_path, BatchPacket)
    assert workflow.state.get_batch(
        workflow.metadata.run_id, rebuilt_from_source.batch_id
    )["status"] == BatchStatus.CLAIMED

    tampered_payload = rebuilt_from_source.model_dump(mode="json")
    tampered_payload["warnings"].append("tampered_but_schema_valid")
    tampered_payload["content_hash"] = ids.packet_hash(tampered_payload)
    tampered = BatchPacket.model_validate(tampered_payload)
    atomic_write_model(packet_path, tampered)
    tampered_file_hash = sha256_file(packet_path)

    monkeypatch.setattr(workflow.state, "transition_batch", original_transition)
    recovered = prepare_claimed_batch(
        workflow.paths,
        workflow.state,
        workflow.metadata,
        workflow.reader,
        batch_id=str(claim["batch_id"]),
        worker_id=WORKER_ID,
        claim_token=claim_token,
    )

    assert recovered == rebuilt_from_source
    assert "tampered_but_schema_valid" not in recovered.warnings
    assert load_model(packet_path, BatchPacket) == rebuilt_from_source
    assert sha256_file(packet_path) != tampered_file_hash
    assert workflow.state.get_batch(
        workflow.metadata.run_id, recovered.batch_id
    )["status"] == BatchStatus.PROCESSING


@pytest.mark.parametrize(
    ("field_name", "message"),
    [
        ("raw_text", "raw_text must exactly match"),
        ("normalized_text", "normalized_text must exactly match"),
    ],
)
def test_batch_packet_rejects_noncanonical_aggregate_text(
    tmp_path: Path,
    field_name: str,
    message: str,
) -> None:
    """A recomputed content hash cannot bless aggregate text detached from pages."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    payload = prepared.packet.model_dump(mode="json")
    payload[field_name] += "\nforged aggregate suffix"
    payload["content_hash"] = ids.packet_hash(payload)

    with pytest.raises(ValidationError, match=message):
        BatchPacket.model_validate(payload)


def test_workflow_paths_offer_safe_opt_in_run_namespaces(tmp_path: Path) -> None:
    """Legacy pilot paths remain default while future runs can be isolated."""

    paths = WorkflowPaths(tmp_path)
    run_id = "run-" + "a" * 20

    assert paths.packet_path(26, 30) == (
        tmp_path / "data/interim/batches/batch_0026_0030.json"
    )
    assert paths.output_path(26, 30) == (
        tmp_path / "data/knowledge/batches/batch_0026_0030.json"
    )
    assert paths.temporary_output_path(26, 30) == (
        tmp_path / "data/knowledge/batches/batch_0026_0030.tmp.json"
    )
    assert paths.page_path(26) == tmp_path / "data/interim/pages/page_0026.json"

    assert paths.packet_path(26, 30, run_id=run_id) == (
        tmp_path
        / "data/interim/batches/runs"
        / run_id
        / "batch_0026_0030.json"
    )
    assert paths.output_path(26, 30, run_id=run_id) == (
        tmp_path
        / "data/knowledge/batches/runs"
        / run_id
        / "batch_0026_0030.json"
    )
    assert paths.temporary_output_path(26, 30, run_id=run_id) == (
        tmp_path
        / "data/knowledge/batches/runs"
        / run_id
        / "batch_0026_0030.tmp.json"
    )
    assert paths.page_path(26, run_id=run_id) == (
        tmp_path / "data/interim/pages/runs" / run_id / "page_0026.json"
    )

    with pytest.raises(ValueError, match="deterministic run"):
        paths.packet_path(26, 30, run_id="../escape")


def test_overlapping_runs_isolate_page_packet_and_output_namespaces(
    tmp_path: Path,
) -> None:
    """A later overlapping run cannot overwrite the first run's legacy artifacts."""

    first = prepare_workflow(initialize_fake_workflow(tmp_path, end_page=30))
    first_packet_path = first.state.expected_packet_path(
        first.metadata.run_id,
        first.packet.batch_id,
    )
    first_page_path = first.state.expected_page_path(first.metadata.run_id, 26)
    first_packet_hash = sha256_file(first_packet_path)
    first_page_hash = sha256_file(first_page_path)

    second = prepare_workflow(initialize_fake_workflow(tmp_path, end_page=35))
    assert second.metadata.run_id != first.metadata.run_id
    second_packet_path = second.state.expected_packet_path(
        second.metadata.run_id,
        second.packet.batch_id,
    )
    second_page_path = second.state.expected_page_path(second.metadata.run_id, 26)

    assert first_packet_path == first.paths.packet_path(26, 30)
    assert first_page_path == first.paths.page_path(26)
    assert second_packet_path == second.paths.packet_path(
        26,
        30,
        run_id=second.metadata.run_id,
    ).resolve()
    assert second_page_path == second.paths.page_path(
        26,
        run_id=second.metadata.run_id,
    ).resolve()
    assert second.state.expected_output_path(
        second.metadata.run_id,
        second.packet.batch_id,
    ) == second.paths.output_path(
        26,
        30,
        run_id=second.metadata.run_id,
    ).resolve()
    assert second.state.expected_temporary_output_path(
        second.metadata.run_id,
        second.packet.batch_id,
    ) == second.paths.temporary_output_path(
        26,
        30,
        run_id=second.metadata.run_id,
    ).resolve()

    assert first_packet_path.is_file()
    assert first_page_path.is_file()
    assert second_packet_path.is_file()
    assert second_page_path.is_file()
    assert sha256_file(first_packet_path) == first_packet_hash
    assert sha256_file(first_page_path) == first_page_hash
    with second.state.read_connection() as connection:
        rows = connection.execute(
            "SELECT run_id, page_id, artifact_path FROM pages "
            "WHERE page_number = 26 ORDER BY run_id"
        ).fetchall()
    assert len(rows) == 2
    assert len({row["run_id"] for row in rows}) == 2
    assert len({row["page_id"] for row in rows}) == 1
    assert len({row["artifact_path"] for row in rows}) == 2

    displayed = _prepare_one(
        second.paths,
        second.state,
        second.metadata,
        second.reader,
        LoopOptions(start_page=26, end_page=35, worker_id=WORKER_ID),
    )
    assert displayed.packet_path == second_packet_path


def test_dry_run_previews_scoped_paths_without_registering_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Dry-run reports overlap-safe paths while leaving SQLite unchanged."""

    first = prepare_workflow(initialize_fake_workflow(tmp_path, end_page=30))
    run_count_before = 0
    with first.state.read_connection() as connection:
        run_count_before = int(connection.execute("SELECT COUNT(*) FROM runs").fetchone()[0])
    monkeypatch.setattr(
        orchestrator_module,
        "PyPdf2PageTextReader",
        lambda source_pdf: first.reader,
    )
    options = LoopOptions(
        start_page=26,
        end_page=40,
        worker_id=WORKER_ID,
        dry_run=True,
    )

    result = dry_run_result(
        first.paths,
        OrchestratorMode.PREPARE_ONLY,
        options,
    )

    assert result.status == "DRY_RUN"
    assert result.packet_path == first.paths.packet_path(
        26,
        30,
        run_id=result.run_id,
    ).resolve()
    assert result.output_path == first.paths.output_path(
        26,
        30,
        run_id=result.run_id,
    ).resolve()
    with first.state.read_connection() as connection:
        run_count_after = int(connection.execute("SELECT COUNT(*) FROM runs").fetchone()[0])
        registered = connection.execute(
            "SELECT 1 FROM runs WHERE run_id = ?",
            (result.run_id,),
        ).fetchone()
    assert run_count_after == run_count_before
    assert registered is None
