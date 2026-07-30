"""Regressions for boundary continuation and repeated retry diagnostics."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from vietchronicle.batch.io import atomic_write_json
from vietchronicle.batch.validation import (
    OutputValidationError,
    validate_and_commit,
    validate_output_against_packet,
)

from tests.unit.batch_factories import (
    WORKER_ID,
    initialize_fake_workflow,
    make_open_span,
    make_output,
    prepare_workflow,
)


def test_new_open_span_must_reach_beyond_the_target_range(tmp_path: Path) -> None:
    """An incomplete record cannot point at another page in the same batch."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    premature = make_open_span(prepared.packet, page_number=26)
    output = make_output(prepared.packet, open_spans=[premature])

    with pytest.raises(
        ValueError,
        match="new OpenSpan must continue beyond the current target range",
    ):
        validate_output_against_packet(prepared.packet, output)


def test_repeated_invalid_retry_keeps_diagnostic_jsonl_idempotent(
    tmp_path: Path,
) -> None:
    """The same semantic failure may recur without a JSONL collision."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    first_temporary = prepared.state.expected_temporary_output_path(
        prepared.metadata.run_id,
        prepared.packet.batch_id,
    )
    atomic_write_json(first_temporary, {"unexpected": "invalid candidate"})
    arguments = {
        "run_id": prepared.metadata.run_id,
        "batch_id": prepared.packet.batch_id,
        "worker_id": WORKER_ID,
        "claim_token": prepared.claim_token,
    }

    with pytest.raises(OutputValidationError):
        validate_and_commit(prepared.paths, prepared.state, **arguments)

    prepared.state.reset_for_resume(
        prepared.metadata.run_id,
        prepared.packet.batch_id,
        worker_id=WORKER_ID,
    )
    retried = prepare_workflow(prepared)
    retry_temporary = retried.state.expected_temporary_output_path(
        retried.metadata.run_id,
        retried.packet.batch_id,
    )
    atomic_write_json(retry_temporary, {"unexpected": "invalid candidate"})

    with pytest.raises(OutputValidationError):
        validate_and_commit(
            retried.paths,
            retried.state,
            run_id=retried.metadata.run_id,
            batch_id=retried.packet.batch_id,
            worker_id=WORKER_ID,
            claim_token=retried.claim_token,
        )

    records = [
        json.loads(line)
        for line in retried.paths.validation_issues.read_text(
            encoding="utf-8"
        ).splitlines()
        if line.strip()
    ]
    assert len(records) == 1
    assert records[0]["code"] == "OUTPUT_SCHEMA_INVALID"
