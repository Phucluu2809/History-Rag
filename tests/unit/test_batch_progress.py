"""Generated progress-dashboard tests."""

from __future__ import annotations

from pathlib import Path

from vietchronicle.batch.io import atomic_write_model
from vietchronicle.batch.progress import build_progress_markdown, render_progress
from vietchronicle.batch.state import BatchStatus
from vietchronicle.batch.validation import validate_and_commit

from tests.unit.batch_factories import (
    WORKER_ID,
    initialize_fake_workflow,
    make_open_span,
    make_output,
    prepare_workflow,
)


def test_progress_renderer_uses_sqlite_and_validated_context(tmp_path: Path) -> None:
    """The generated dashboard reports committed state and compact context."""

    prepared = prepare_workflow(initialize_fake_workflow(tmp_path))
    open_span = make_open_span(prepared.packet)
    output = make_output(
        prepared.packet,
        open_spans=[open_span],
        active_entities=["Fixture ruler"],
    )
    atomic_write_model(prepared.paths.temporary_output_path(26, 30), output)
    committed = validate_and_commit(
        prepared.paths,
        prepared.state,
        run_id=prepared.metadata.run_id,
        batch_id=prepared.packet.batch_id,
        worker_id=WORKER_ID,
        claim_token=prepared.claim_token,
    )
    assert committed.status == BatchStatus.COMPLETED

    progress_path = render_progress(
        prepared.paths,
        run_id=prepared.metadata.run_id,
    )
    markdown = progress_path.read_text(encoding="utf-8")

    assert progress_path == prepared.paths.progress
    assert markdown == build_progress_markdown(
        prepared.paths,
        run_id=prepared.metadata.run_id,
    )
    for heading in (
        "## 1. Current state",
        "## 2. Current structural context",
        "## 3. Last completed page",
        "## 4. Next pending batch",
        "## 5. Completed batch count",
        "## 6. Review-required batches",
        "## 7. Failed batches",
        "## 8. Open spans",
        "## 9. Current active entities",
        "## 10. Recent batch history",
        "## 11. Validation summary",
    ):
        assert heading in markdown
    assert "SYNCHRONIZED" in markdown
    assert "**1 of 1 scheduled batches completed.**" in markdown
    assert open_span.open_span_id in markdown
    assert "Fixture ruler" in markdown
    assert "batch-dvsktt-0026-0030" in markdown
    assert "| 30 | 31 |" in markdown
