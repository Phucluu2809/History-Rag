"""Security and crash-recovery regressions for the persistent batch workflow."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from vietchronicle.batch import ids
from vietchronicle.batch.io import (
    atomic_write_json,
    atomic_write_model,
    load_json,
    load_model,
    sha256_file,
)
from vietchronicle.batch.migration import migrate_completed_claim_artifacts
from vietchronicle.batch.models import (
    BatchOutput,
    BatchPacket,
    ContentType,
    FactUnit,
    OpenSpan,
    SourceSpan,
)
from vietchronicle.batch.orchestrator import LoopOptions, _validate_one
from vietchronicle.batch.preparation import (
    initialize_workflow,
    normalize_text,
    prepare_claimed_batch,
)
from vietchronicle.batch.progress import render_progress
from vietchronicle.batch.state import (
    BatchStatus,
    InvalidTransitionError,
    ProvenanceMismatchError,
)
from vietchronicle.batch.validation import (
    OutputValidationError,
    finalize_context_projection,
    validate_and_commit,
    validate_output_against_packet,
)

from tests.unit.batch_factories import (
    WORKER_ID,
    PreparedFixture,
    initialize_fake_workflow,
    make_fact,
    make_open_span,
    make_output,
    make_review_item,
    prepare_workflow,
    span_for,
)


def _complete(prepared: PreparedFixture, output: BatchOutput) -> None:
    page_range = prepared.packet.target_page_range
    atomic_write_model(
        prepared.paths.temporary_output_path(
            page_range.start_page, page_range.end_page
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
    assert result.status == BatchStatus.COMPLETED


def _commit_packet(workflow, packet: BatchPacket, claim_token: str, output: BatchOutput):
    """Commit one prepared packet belonging to an arbitrary fixture batch."""

    page_range = packet.target_page_range
    atomic_write_model(
        workflow.paths.temporary_output_path(
            page_range.start_page, page_range.end_page
        ),
        output,
    )
    return validate_and_commit(
        workflow.paths,
        workflow.state,
        run_id=workflow.metadata.run_id,
        batch_id=packet.batch_id,
        worker_id=WORKER_ID,
        claim_token=claim_token,
    )


def _continued_span(
    packet: BatchPacket,
    incoming: OpenSpan,
    *,
    originating_batch_id: str | None = None,
) -> OpenSpan:
    """Extend an incoming span with the first target page of its next batch."""

    extension = span_for(packet, packet.target_page_range.start_page)
    payload = incoming.model_dump(mode="json")
    payload.update(
        {
            "evidence": [
                *[span.model_dump(mode="json") for span in incoming.evidence],
                extension.model_dump(mode="json"),
            ],
            "last_seen_page": extension.page_number,
            "continuation_expected_page": packet.target_page_range.end_page + 1,
            "raw_fragment": extension.raw_text,
            "originating_batch_id": (
                incoming.originating_batch_id
                if originating_batch_id is None
                else originating_batch_id
            ),
        }
    )
    return OpenSpan.model_validate(payload)


def _fact_with_evidence_span(packet: BatchPacket, span: SourceSpan) -> FactUnit:
    """Rebind a fixture fact to one precise, deterministic evidence span."""

    claim = "A precise derived-span fixture claim."
    payload = make_fact(packet).model_dump(mode="json")
    payload.update(
        {
            "evidence": [span.model_dump(mode="json")],
            "evidence_span_ids": [span.span_id],
            "fact_id": ids.fact_id(
                packet.document_version_id,
                [span.span_id],
                claim,
            ),
            "canonical_claim": claim,
        }
    )
    return FactUnit.model_validate(payload)


def test_state_derives_published_artifact_metadata_from_files(tmp_path: Path) -> None:
    """Commit derives canonical paths, hashes, and sizes instead of trusting callers."""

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

    assert prepared.state.commit_completed_batch(
        run_id,
        output,
        worker_id=WORKER_ID,
        claim_token=prepared.claim_token,
    ) is True

    expected = {"batch_output": output_path}
    with prepared.state.read_connection() as connection:
        artifacts = {
            row["artifact_kind"]: row
            for row in connection.execute(
                "SELECT * FROM artifacts WHERE run_id = ? AND batch_id = ?",
                (run_id, batch_id),
            ).fetchall()
        }
    for kind, path in expected.items():
        assert artifacts[kind]["path"] == str(path.resolve())
        assert artifacts[kind]["sha256"] == sha256_file(path)
        assert artifacts[kind]["byte_size"] == path.stat().st_size
    completed = prepared.state.get_batch(run_id, batch_id)
    assert completed["output_path"] == str(output_path.resolve())
    assert completed["output_sha256"] == sha256_file(output_path)


def test_generic_transition_cannot_fabricate_validated_status(tmp_path: Path) -> None:
    """Only the cross-validating state API may enter VALIDATED."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    prepared.state.transition_batch(
        prepared.metadata.run_id,
        prepared.packet.batch_id,
        BatchStatus.EXTRACTED,
        worker_id=WORKER_ID,
        claim_token=prepared.claim_token,
    )

    with pytest.raises(InvalidTransitionError, match="requires mark_validated"):
        prepared.state.transition_batch(
            prepared.metadata.run_id,
            prepared.packet.batch_id,
            BatchStatus.VALIDATED,
            worker_id=WORKER_ID,
            claim_token=prepared.claim_token,
        )
    assert prepared.state.checkpoint(prepared.metadata.run_id)["last_completed_page"] == 0


def test_review_resolution_requires_auditor_note_then_explicit_requeue(
    tmp_path: Path,
) -> None:
    """Review resolution is auditable, idempotent, and distinct from requeue."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    item = make_review_item(prepared.packet)
    output = make_output(prepared.packet, review_items=[item])
    atomic_write_model(prepared.paths.temporary_output_path(26, 30), output)
    result = validate_and_commit(
        prepared.paths,
        prepared.state,
        run_id=prepared.metadata.run_id,
        batch_id=prepared.packet.batch_id,
        worker_id=WORKER_ID,
        claim_token=prepared.claim_token,
    )
    assert result.status == BatchStatus.REVIEW_REQUIRED

    with pytest.raises(ValueError, match="reviewer must not be empty"):
        prepared.state.resolve_review_item(
            prepared.metadata.run_id,
            item.review_item_id,
            reviewer=" ",
            resolution_note="checked",
        )
    with pytest.raises(ValueError, match="resolution_note must not be empty"):
        prepared.state.resolve_review_item(
            prepared.metadata.run_id,
            item.review_item_id,
            reviewer="operator-a",
            resolution_note=" ",
        )
    with pytest.raises(InvalidTransitionError, match="must be resolved"):
        prepared.state.reset_for_resume(
            prepared.metadata.run_id,
            prepared.packet.batch_id,
            worker_id="operator-a",
        )

    assert prepared.state.resolve_review_item(
        prepared.metadata.run_id,
        item.review_item_id,
        reviewer="operator-a",
        resolution_note="Checked against the source image.",
    ) is True
    assert prepared.state.resolve_review_item(
        prepared.metadata.run_id,
        item.review_item_id,
        reviewer="operator-a",
        resolution_note="Checked against the source image.",
    ) is False
    assert prepared.state.get_batch(
        prepared.metadata.run_id, prepared.packet.batch_id
    )["status"] == BatchStatus.REVIEW_REQUIRED

    with prepared.state.read_connection() as connection:
        persisted = connection.execute(
            "SELECT * FROM review_items WHERE run_id = ? AND review_item_id = ?",
            (prepared.metadata.run_id, item.review_item_id),
        ).fetchone()
    assert persisted["resolved"] == 1
    assert persisted["resolved_by"] == "operator-a"
    assert json.loads(persisted["resolution_history_json"])[0]["resolution_note"]

    prepared.state.reset_for_resume(
        prepared.metadata.run_id,
        prepared.packet.batch_id,
        worker_id="operator-a",
    )
    second_claim = prepared.state.claim_next_batch(
        prepared.metadata.run_id, WORKER_ID
    )
    assert second_claim is not None
    assert second_claim["attempt_count"] == 2
    assert second_claim["claim_token"] != prepared.claim_token
    assert prepared.state.checkpoint(prepared.metadata.run_id)["last_completed_page"] == 0


def _prepare_second_batch_with_incoming_span(tmp_path: Path):
    workflow = initialize_fake_workflow(tmp_path, end_page=35)
    first = prepare_workflow(workflow)
    incoming = make_open_span(first.packet)
    _complete(first, make_output(first.packet, open_spans=[incoming]))
    claim = workflow.state.claim_next_batch(workflow.metadata.run_id, WORKER_ID)
    assert claim is not None
    packet = prepare_claimed_batch(
        workflow.paths,
        workflow.state,
        workflow.metadata,
        workflow.reader,
        batch_id=claim["batch_id"],
        worker_id=WORKER_ID,
        claim_token=claim["claim_token"],
    )
    return workflow, packet, incoming


def test_open_span_resolution_requires_declared_completing_fact_mapping(
    tmp_path: Path,
) -> None:
    """A carried span cannot disappear without an explicit eligible FactUnit map."""

    _, packet, incoming = _prepare_second_batch_with_incoming_span(tmp_path)
    completing = make_fact(packet, (30, 31), canonical_claim="Completed boundary fact.")
    unrelated = make_fact(packet, (31,), canonical_claim="Unrelated target fact.")

    with pytest.raises(ValidationError, match="keys must equal"):
        make_output(
            packet,
            facts=[completing],
            resolved_open_span_ids=[incoming.open_span_id],
        )

    wrong_map = make_output(
        packet,
        facts=[completing, unrelated],
        resolved_open_span_ids=[incoming.open_span_id],
        resolved_open_span_fact_ids={incoming.open_span_id: [unrelated.fact_id]},
    )
    with pytest.raises(ValueError, match="non-resolving Fact IDs"):
        validate_output_against_packet(packet, wrong_map)

    valid = make_output(
        packet,
        facts=[completing],
        resolved_open_span_ids=[incoming.open_span_id],
        resolved_open_span_fact_ids={incoming.open_span_id: [completing.fact_id]},
    )
    validate_output_against_packet(packet, valid)


def test_output_context_must_preserve_exact_open_span_payload(tmp_path: Path) -> None:
    """Matching IDs are insufficient when the context changes an OpenSpan payload."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    span = make_open_span(prepared.packet)
    output = make_output(prepared.packet, open_spans=[span])
    changed = output.model_dump(mode="json")
    changed["next_context"]["open_spans"][0]["raw_fragment"] = "Raw"

    with pytest.raises(ValidationError, match="without payload changes"):
        BatchOutput.model_validate(changed)


def test_output_bound_to_stale_claim_is_rejected_after_requeue(tmp_path: Path) -> None:
    """A retry cannot submit an output signed by the prior claim token/attempt."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    prepared.state.mark_failed(
        prepared.metadata.run_id,
        prepared.packet.batch_id,
        retryable=True,
        error="simulated interruption",
        worker_id=WORKER_ID,
        claim_token=prepared.claim_token,
    )
    prepared.state.reset_for_resume(
        prepared.metadata.run_id,
        prepared.packet.batch_id,
        worker_id=WORKER_ID,
    )
    claim = prepared.state.claim_next_batch(prepared.metadata.run_id, WORKER_ID)
    assert claim is not None
    current_packet = prepare_claimed_batch(
        prepared.paths,
        prepared.state,
        prepared.metadata,
        prepared.reader,
        batch_id=claim["batch_id"],
        worker_id=WORKER_ID,
        claim_token=claim["claim_token"],
    )
    stale_data = make_output(current_packet).model_dump(mode="json")
    stale_data.update(
        {
            "claim_worker_id": prepared.packet.claim_worker_id,
            "claim_token": prepared.packet.claim_token,
            "claim_attempt": prepared.packet.claim_attempt,
        }
    )
    stale_output = BatchOutput.model_validate(stale_data)
    atomic_write_model(prepared.paths.temporary_output_path(26, 30), stale_output)

    with pytest.raises(OutputValidationError, match="current claim"):
        validate_and_commit(
            prepared.paths,
            prepared.state,
            run_id=prepared.metadata.run_id,
            batch_id=current_packet.batch_id,
            worker_id=WORKER_ID,
            claim_token=claim["claim_token"],
        )
    assert prepared.state.checkpoint(prepared.metadata.run_id)["last_completed_page"] == 0
    assert not prepared.paths.output_path(26, 30).exists()


def test_completed_noop_verifies_artifacts_and_renders_progress(tmp_path: Path) -> None:
    """A valid completed no-op heals the dashboard; tampering is never ignored."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    _complete(prepared, make_output(prepared.packet))
    prepared.paths.progress.write_text("stale dashboard", encoding="utf-8")
    options = LoopOptions(start_page=26, end_page=30, worker_id=WORKER_ID)

    result = _validate_one(
        prepared.paths, prepared.state, prepared.metadata, options
    )
    assert result.status == BatchStatus.COMPLETED
    assert result.checkpoint_advanced is False
    assert "SYNCHRONIZED" in prepared.paths.progress.read_text(encoding="utf-8")

    output_path = prepared.paths.output_path(26, 30)
    atomic_write_json(output_path, {"tampered": True})
    with pytest.raises(ProvenanceMismatchError, match="hash mismatch"):
        _validate_one(prepared.paths, prepared.state, prepared.metadata, options)


def _legacyize_completed_artifacts(prepared: PreparedFixture) -> dict[str, object]:
    """Rewrite a completed pair into the pre-claim-binding shape with matching DB metadata."""

    packet_path = prepared.paths.packet_path(26, 30)
    output_path = prepared.paths.output_path(26, 30)
    packet_payload = dict(load_json(packet_path))
    output_payload = dict(load_json(output_path))
    knowledge_ids = {
        "facts": [record["fact_id"] for record in output_payload["facts"]],
        "open_spans": [record["open_span_id"] for record in output_payload["open_spans"]],
    }
    for key in ("run_id", "claim_worker_id", "claim_token", "claim_attempt"):
        packet_payload.pop(key)
        output_payload.pop(key)
    output_payload.pop("resolved_open_span_fact_ids")
    atomic_write_json(packet_path, packet_payload)
    atomic_write_json(output_path, output_payload)
    packet_hash = sha256_file(packet_path)
    output_hash = sha256_file(output_path)
    packet_artifact_id = ids.artifact_id(
        prepared.packet.batch_id, "batch_packet", packet_hash
    )
    output_artifact_id = ids.artifact_id(
        prepared.packet.batch_id, "batch_output", output_hash
    )
    with prepared.state.transaction(immediate=True) as connection:
        connection.execute(
            "UPDATE batches SET packet_sha256 = ?, output_sha256 = ? "
            "WHERE run_id = ? AND batch_id = ?",
            (packet_hash, output_hash, prepared.metadata.run_id, prepared.packet.batch_id),
        )
        for kind, artifact_id, path, digest in (
            ("batch_packet", packet_artifact_id, packet_path, packet_hash),
            ("batch_output", output_artifact_id, output_path, output_hash),
        ):
            connection.execute(
                "UPDATE artifacts SET artifact_id = ?, sha256 = ?, byte_size = ? "
                "WHERE run_id = ? AND batch_id = ? AND artifact_kind = ?",
                (
                    artifact_id,
                    digest,
                    path.stat().st_size,
                    prepared.metadata.run_id,
                    prepared.packet.batch_id,
                    kind,
                ),
            )
        connection.execute(
            "UPDATE checkpoints SET output_artifact_id = ? WHERE run_id = ?",
            (output_artifact_id, prepared.metadata.run_id),
        )
    return knowledge_ids


def _completed_legacy_fixture(root: Path) -> tuple[PreparedFixture, dict[str, object]]:
    prepared = prepare_workflow(initialize_fake_workflow(root))
    fact = make_fact(prepared.packet)
    span = make_open_span(prepared.packet)
    _complete(prepared, make_output(prepared.packet, facts=[fact], open_spans=[span]))
    return prepared, _legacyize_completed_artifacts(prepared)


def test_completed_artifact_migration_is_legacy_safe_and_idempotent(
    tmp_path: Path,
) -> None:
    """Legacy binding repair preserves knowledge IDs, checkpoint, and history."""

    prepared, knowledge_ids = _completed_legacy_fixture(tmp_path)
    checkpoint_before = dict(prepared.state.checkpoint(prepared.metadata.run_id))
    transitions_before = len(prepared.state.recent_transitions(prepared.metadata.run_id, 100))

    migrated = migrate_completed_claim_artifacts(
        prepared.paths,
        run_id=prepared.metadata.run_id,
        batch_id=prepared.packet.batch_id,
    )
    assert migrated.changed is True
    packet = load_model(prepared.paths.packet_path(26, 30), BatchPacket)
    output = load_model(prepared.paths.output_path(26, 30), BatchOutput)
    assert packet.claim_token == output.claim_token == prepared.claim_token
    assert [record.fact_id for record in output.facts] == knowledge_ids["facts"]
    assert [record.open_span_id for record in output.open_spans] == knowledge_ids["open_spans"]

    second = migrate_completed_claim_artifacts(
        prepared.paths,
        run_id=prepared.metadata.run_id,
        batch_id=prepared.packet.batch_id,
    )
    assert second.changed is False
    checkpoint_after = dict(prepared.state.checkpoint(prepared.metadata.run_id))
    for key in (
        "last_completed_page",
        "last_completed_batch_id",
        "last_fact_id",
        "context_snapshot_id",
        "updated_at",
    ):
        assert checkpoint_after[key] == checkpoint_before[key]
    assert len(prepared.state.recent_transitions(prepared.metadata.run_id, 100)) == transitions_before


@pytest.mark.parametrize("fault_step", ["after_packet_replace", "after_output_replace"])
def test_completed_artifact_migration_repairs_interrupted_file_replacement(
    tmp_path: Path,
    fault_step: str,
) -> None:
    """Re-entry repairs either crash window without moving the checkpoint."""

    prepared, _ = _completed_legacy_fixture(tmp_path / fault_step)
    checkpoint_before = dict(prepared.state.checkpoint(prepared.metadata.run_id))

    def fail_at(step: str) -> None:
        if step == fault_step:
            raise RuntimeError(f"fault at {step}")

    with pytest.raises(RuntimeError, match=fault_step):
        migrate_completed_claim_artifacts(
            prepared.paths,
            run_id=prepared.metadata.run_id,
            batch_id=prepared.packet.batch_id,
            _fault_injector=fail_at,
        )

    repaired = migrate_completed_claim_artifacts(
        prepared.paths,
        run_id=prepared.metadata.run_id,
        batch_id=prepared.packet.batch_id,
    )
    assert repaired.changed is True
    load_model(prepared.paths.packet_path(26, 30), BatchPacket)
    load_model(prepared.paths.output_path(26, 30), BatchOutput)
    checkpoint_after = dict(prepared.state.checkpoint(prepared.metadata.run_id))
    assert checkpoint_after["last_completed_page"] == checkpoint_before["last_completed_page"]
    assert checkpoint_after["context_snapshot_id"] == checkpoint_before["context_snapshot_id"]


def test_migration_rejects_unjournaled_artifact_tamper(tmp_path: Path) -> None:
    """A changed legacy artifact cannot be blessed before an intent is recorded."""

    prepared, _ = _completed_legacy_fixture(tmp_path)
    atomic_write_json(
        prepared.paths.output_path(26, 30),
        {"tampered_before_migration_intent": True},
    )

    with pytest.raises(
        ProvenanceMismatchError,
        match="registered artifact hash mismatch",
    ):
        migrate_completed_claim_artifacts(
            prepared.paths,
            run_id=prepared.metadata.run_id,
            batch_id=prepared.packet.batch_id,
        )
    with prepared.state.read_connection() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM artifact_migrations WHERE run_id = ?",
            (prepared.metadata.run_id,),
        ).fetchone()[0] == 0


def test_migration_rejects_tamper_inside_journaled_crash_window(
    tmp_path: Path,
) -> None:
    """A PREPARED journal permits migration writes, not arbitrary third-party bytes."""

    prepared, _ = _completed_legacy_fixture(tmp_path)

    def crash_after_packet(step: str) -> None:
        if step == "after_packet_replace":
            raise RuntimeError("simulated crash after_packet_replace")

    with pytest.raises(RuntimeError, match="after_packet_replace"):
        migrate_completed_claim_artifacts(
            prepared.paths,
            run_id=prepared.metadata.run_id,
            batch_id=prepared.packet.batch_id,
            _fault_injector=crash_after_packet,
        )
    atomic_write_json(
        prepared.paths.output_path(26, 30),
        {"tampered_during_prepared_intent": True},
    )

    with pytest.raises(ProvenanceMismatchError, match="crash window"):
        migrate_completed_claim_artifacts(
            prepared.paths,
            run_id=prepared.metadata.run_id,
            batch_id=prepared.packet.batch_id,
        )
    with prepared.state.read_connection() as connection:
        intent = connection.execute(
            "SELECT status FROM artifact_migrations WHERE run_id = ? AND batch_id = ?",
            (prepared.metadata.run_id, prepared.packet.batch_id),
        ).fetchone()
    assert intent["status"] == "PREPARED"


def test_two_completed_batches_can_reinitialize_with_latest_context_projection(
    tmp_path: Path,
) -> None:
    """The mutable current-context projection does not corrupt an earlier registration."""

    workflow = initialize_fake_workflow(tmp_path, end_page=35)
    first = prepare_workflow(workflow)
    _complete(first, make_output(first.packet))
    second_claim = workflow.state.claim_next_batch(workflow.metadata.run_id, WORKER_ID)
    assert second_claim is not None
    second_packet = prepare_claimed_batch(
        workflow.paths,
        workflow.state,
        workflow.metadata,
        workflow.reader,
        batch_id=second_claim["batch_id"],
        worker_id=WORKER_ID,
        claim_token=second_claim["claim_token"],
    )
    second_result = _commit_packet(
        workflow,
        second_packet,
        second_claim["claim_token"],
        make_output(second_packet),
    )
    assert second_result.status == BatchStatus.COMPLETED

    reloaded_state, reloaded_metadata, _ = initialize_workflow(
        workflow.paths,
        start_page=26,
        end_page=35,
        batch_size=5,
        reader=workflow.reader,
    )
    assert reloaded_metadata.run_id == workflow.metadata.run_id
    assert [row["status"] for row in reloaded_state.list_batches(reloaded_metadata.run_id)] == [
        BatchStatus.COMPLETED,
        BatchStatus.COMPLETED,
    ]
    assert reloaded_state.checkpoint(reloaded_metadata.run_id)["last_completed_page"] == 35
    assert reloaded_state.latest_context(reloaded_metadata.run_id).next_page == 36


def test_reviewed_continuation_does_not_overwrite_committed_open_span(
    tmp_path: Path,
) -> None:
    """Review output remains provisional while progress uses the committed span payload."""

    workflow, packet, incoming = _prepare_second_batch_with_incoming_span(tmp_path)
    continued = _continued_span(packet, incoming)
    review_item = make_review_item(packet)
    review_output = make_output(
        packet,
        open_spans=[continued],
        review_items=[review_item],
    )
    result = _commit_packet(
        workflow,
        packet,
        packet.claim_token,
        review_output,
    )
    assert result.status == BatchStatus.REVIEW_REQUIRED

    with workflow.state.read_connection() as connection:
        row = connection.execute(
            "SELECT status, payload_json FROM open_spans "
            "WHERE run_id = ? AND open_span_id = ?",
            (workflow.metadata.run_id, incoming.open_span_id),
        ).fetchone()
    assert row["status"] == "OPEN"
    assert json.loads(row["payload_json"]) == incoming.model_dump(mode="json")
    assert json.loads(row["payload_json"]) != continued.model_dump(mode="json")

    progress_path = render_progress(
        workflow.paths,
        run_id=workflow.metadata.run_id,
    )
    markdown = progress_path.read_text(encoding="utf-8")
    assert incoming.open_span_id in markdown
    assert packet.batch_id in markdown
    assert "REVIEW_REQUIRED" in markdown


@pytest.mark.parametrize("empty_worker", ["", "   "])
def test_empty_worker_id_cannot_claim_batch(
    tmp_path: Path,
    empty_worker: str,
) -> None:
    """Invalid worker identity is rejected before any claim mutation."""

    workflow = initialize_fake_workflow(tmp_path)
    with pytest.raises(ValueError, match="worker_id must not be empty"):
        workflow.state.claim_next_batch(workflow.metadata.run_id, empty_worker)
    batch = workflow.state.list_batches(workflow.metadata.run_id)[0]
    assert batch["status"] == BatchStatus.PENDING
    assert batch["attempt_count"] == 0
    assert batch["claimed_by"] is None
    assert batch["claim_token"] is None


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        ("nested_provenance", "mismatched nested provenance"),
        ("span_payload_alias", "source_spans must exactly match"),
    ],
)
def test_batch_packet_rejects_nested_provenance_and_span_payload_aliases(
    tmp_path: Path,
    mutation: str,
    message: str,
) -> None:
    """Top-level packet provenance cannot mask a conflicting nested payload."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    payload = prepared.packet.model_dump(mode="json")
    if mutation == "nested_provenance":
        payload["current_context"]["document_id"] = "document-alias"
    else:
        payload["source_spans"][0]["normalized_text"] += " alias"
    payload["content_hash"] = ids.packet_hash(payload)

    with pytest.raises(ValidationError, match=message):
        BatchPacket.model_validate(payload)


def test_new_and_continued_open_spans_reject_wrong_originating_batch(
    tmp_path: Path,
) -> None:
    """OpenSpan identity cannot be rebound to an unrelated batch on create or continue."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path / "new"))
    new_span_payload = make_open_span(prepared.packet).model_dump(mode="json")
    new_span_payload["originating_batch_id"] = "batch-dvsktt-0001-0005"
    wrong_new_span = OpenSpan.model_validate(new_span_payload)
    with pytest.raises(ValueError, match="originate in the current batch"):
        validate_output_against_packet(
            prepared.packet,
            make_output(prepared.packet, open_spans=[wrong_new_span]),
        )

    _, packet, incoming = _prepare_second_batch_with_incoming_span(
        tmp_path / "continued"
    )
    wrong_continuation = _continued_span(
        packet,
        incoming,
        originating_batch_id=packet.batch_id,
    )
    with pytest.raises(ValueError, match="changed its originating_batch_id"):
        validate_output_against_packet(
            packet,
            make_output(packet, open_spans=[wrong_continuation]),
        )


@pytest.mark.parametrize(
    ("missing_state", "message"),
    [
        ("generated_record", "generated-record index differs"),
        ("open_span", "active OpenSpan state differs"),
    ],
)
def test_completed_noop_rejects_missing_generated_or_open_state(
    tmp_path: Path,
    missing_state: str,
    message: str,
) -> None:
    """File hashes alone cannot hide missing authoritative generated state."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    fact = make_fact(prepared.packet)
    open_span = make_open_span(prepared.packet)
    output = make_output(prepared.packet, facts=[fact], open_spans=[open_span])
    _complete(prepared, output)
    with prepared.state.transaction(immediate=True) as connection:
        if missing_state == "generated_record":
            connection.execute(
                "DELETE FROM generated_records WHERE run_id = ? AND batch_id = ?",
                (prepared.metadata.run_id, prepared.packet.batch_id),
            )
        else:
            connection.execute(
                "DELETE FROM open_spans WHERE run_id = ? AND open_span_id = ?",
                (prepared.metadata.run_id, open_span.open_span_id),
            )

    with pytest.raises(ProvenanceMismatchError, match=message):
        validate_and_commit(
            prepared.paths,
            prepared.state,
            run_id=prepared.metadata.run_id,
            batch_id=prepared.packet.batch_id,
            worker_id=WORKER_ID,
            claim_token=prepared.claim_token,
        )


def test_retry_replaces_orphan_output_and_new_packet_registration(
    tmp_path: Path,
) -> None:
    """A new claim is not stranded by packet/output artifacts from its prior attempt."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    first_output = make_output(prepared.packet)
    prepared.state.transition_batch(
        prepared.metadata.run_id,
        prepared.packet.batch_id,
        BatchStatus.EXTRACTED,
        worker_id=WORKER_ID,
        claim_token=prepared.claim_token,
    )
    prepared.state.mark_validated(
        prepared.metadata.run_id,
        prepared.packet.batch_id,
        prepared.packet,
        first_output,
        worker_id=WORKER_ID,
        claim_token=prepared.claim_token,
    )
    atomic_write_model(prepared.paths.output_path(26, 30), first_output)
    finalize_context_projection(prepared.paths, first_output)
    old_packet_hash = prepared.state.get_batch(
        prepared.metadata.run_id, prepared.packet.batch_id
    )["packet_sha256"]
    prepared.state.mark_failed(
        prepared.metadata.run_id,
        prepared.packet.batch_id,
        retryable=True,
        error="simulated crash after orphan output publication",
        worker_id=WORKER_ID,
        claim_token=prepared.claim_token,
    )
    prepared.state.reset_for_resume(
        prepared.metadata.run_id,
        prepared.packet.batch_id,
        worker_id=WORKER_ID,
    )
    reset_row = prepared.state.get_batch(
        prepared.metadata.run_id, prepared.packet.batch_id
    )
    assert reset_row["packet_path"] is None
    assert reset_row["packet_sha256"] is None

    second_claim = prepared.state.claim_next_batch(prepared.metadata.run_id, WORKER_ID)
    assert second_claim is not None
    second_packet = prepare_claimed_batch(
        prepared.paths,
        prepared.state,
        prepared.metadata,
        prepared.reader,
        batch_id=second_claim["batch_id"],
        worker_id=WORKER_ID,
        claim_token=second_claim["claim_token"],
    )
    assert second_packet.claim_attempt == 2
    assert second_packet.claim_token != prepared.packet.claim_token
    assert prepared.state.get_batch(
        prepared.metadata.run_id, second_packet.batch_id
    )["packet_sha256"] != old_packet_hash

    second_output = make_output(second_packet)
    result = _commit_packet(
        prepared,
        second_packet,
        second_claim["claim_token"],
        second_output,
    )
    assert result.status == BatchStatus.COMPLETED
    assert load_model(prepared.paths.output_path(26, 30), BatchOutput) == second_output
    assert prepared.state.checkpoint(prepared.metadata.run_id)["last_completed_page"] == 30


def test_precise_derived_source_span_is_accepted_with_exact_classified_payload(
    tmp_path: Path,
) -> None:
    """A positive-length page slice may refine coarse packet evidence safely."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    page = prepared.packet.target_pages[0]
    start_char = page.raw_text.index("historical")
    end_char = start_char + len("historical")
    raw_text = page.raw_text[start_char:end_char]
    span = SourceSpan(
        document_id=prepared.packet.document_id,
        document_version_id=prepared.packet.document_version_id,
        source_sha256=prepared.packet.source_sha256,
        span_id=ids.source_span_id(
            prepared.packet.document_version_id,
            page.page_number,
            start_char,
            end_char,
            raw_text,
        ),
        page_number=page.page_number,
        start_char=start_char,
        end_char=end_char,
        raw_text=raw_text,
        normalized_text=normalize_text(raw_text),
        source_type=ContentType.CHRONICLE_NARRATIVE,
    )
    fact = _fact_with_evidence_span(prepared.packet, span)
    output = make_output(prepared.packet, facts=[fact])

    validate_output_against_packet(prepared.packet, output)
    assert fact.evidence[0].raw_text == "historical"
    assert fact.evidence[0].normalized_text == "historical"
    assert fact.evidence[0].source_type == ContentType.CHRONICLE_NARRATIVE


def test_precise_derived_source_span_rejects_zero_length_and_text_mismatch(
    tmp_path: Path,
) -> None:
    """Derived evidence must be non-empty and exactly match its page offsets."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    page = prepared.packet.target_pages[0]
    provenance = {
        "document_id": prepared.packet.document_id,
        "document_version_id": prepared.packet.document_version_id,
        "source_sha256": prepared.packet.source_sha256,
        "page_number": page.page_number,
    }
    with pytest.raises(ValidationError, match="positive length"):
        SourceSpan.model_validate(
            provenance
            | {
                "span_id": ids.source_span_id(
                    prepared.packet.document_version_id,
                    page.page_number,
                    4,
                    4,
                    "",
                ),
                "start_char": 4,
                "end_char": 4,
                "raw_text": "",
                "normalized_text": "",
            }
        )

    start_char = page.raw_text.index("historical")
    end_char = start_char + len("historical")
    wrong_text = "X" * (end_char - start_char)
    mismatched_span = SourceSpan(
        **provenance,
        span_id=ids.source_span_id(
            prepared.packet.document_version_id,
            page.page_number,
            start_char,
            end_char,
            wrong_text,
        ),
        start_char=start_char,
        end_char=end_char,
        raw_text=wrong_text,
        normalized_text=normalize_text(wrong_text),
        source_type=ContentType.CHRONICLE_NARRATIVE,
    )
    output = make_output(
        prepared.packet,
        facts=[_fact_with_evidence_span(prepared.packet, mismatched_span)],
    )
    with pytest.raises(ValueError, match="does not match packet page text"):
        validate_output_against_packet(prepared.packet, output)
