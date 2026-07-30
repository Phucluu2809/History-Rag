"""Repository-relative paths for persistent batch workflow artifacts."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

RUN_ID_PATTERN = re.compile(r"^run-[0-9a-f]{20}$")


def _run_scoped_directory(base: Path, run_id: str | None) -> Path:
    """Return a safe optional run namespace beneath an artifact directory."""

    if run_id is None:
        return base
    if not RUN_ID_PATTERN.fullmatch(run_id):
        raise ValueError("run_id must match the deterministic run-<20 hex> format")
    return base / "runs" / run_id


@dataclass(frozen=True, slots=True)
class WorkflowPaths:
    """Resolve every workflow artifact beneath one repository/data root."""

    root: Path

    @property
    def data_dir(self) -> Path:
        """Return the data root."""

        return self.root / "data"

    @property
    def source_pdf(self) -> Path:
        """Return the immutable source PDF path."""

        return self.data_dir / "raw" / "documents" / "Dai-viet-su-ki-toan-thu.pdf"

    @property
    def pages_dir(self) -> Path:
        """Return per-page interim artifact directory."""

        return self.data_dir / "interim" / "pages"

    @property
    def source_spans_dir(self) -> Path:
        """Return interim SourceSpan artifact directory."""

        return self.data_dir / "interim" / "source_spans"

    @property
    def packets_dir(self) -> Path:
        """Return prepared batch packet directory."""

        return self.data_dir / "interim" / "batches"

    @property
    def outputs_dir(self) -> Path:
        """Return finalized per-batch knowledge output directory."""

        return self.data_dir / "knowledge" / "batches"

    @property
    def state_dir(self) -> Path:
        """Return authoritative/projection state directory."""

        return self.data_dir / "state"

    @property
    def database(self) -> Path:
        """Return authoritative SQLite state path."""

        return self.state_dir / "pipeline_state.sqlite"

    @property
    def current_context(self) -> Path:
        """Return compact current-context projection path."""

        return self.state_dir / "current_context.json"

    @property
    def extraction_issues(self) -> Path:
        """Return extraction issues JSONL path."""

        return self.data_dir / "review" / "extraction_issues.jsonl"

    @property
    def validation_issues(self) -> Path:
        """Return validation issues JSONL path."""

        return self.data_dir / "review" / "validation_issues.jsonl"

    @property
    def manual_review_queue(self) -> Path:
        """Return manual review queue JSONL path."""

        return self.data_dir / "review" / "manual_review_queue.jsonl"

    @property
    def progress(self) -> Path:
        """Return generated human-readable progress dashboard path."""

        return self.root / "PROGRESS.md"

    def ensure_directories(self) -> None:
        """Create only derived-data directories required by the workflow."""

        for path in (
            self.pages_dir,
            self.source_spans_dir,
            self.packets_dir,
            self.outputs_dir,
            self.data_dir / "knowledge" / "hierarchy",
            self.data_dir / "knowledge" / "facts",
            self.data_dir / "knowledge" / "entities",
            self.data_dir / "knowledge" / "temporal",
            self.data_dir / "knowledge" / "events",
            self.state_dir,
            self.data_dir / "review",
        ):
            path.mkdir(parents=True, exist_ok=True)

    def packet_path(
        self,
        start_page: int,
        end_page: int,
        *,
        run_id: str | None = None,
    ) -> Path:
        """Return the legacy or explicitly run-scoped batch packet path."""

        directory = _run_scoped_directory(self.packets_dir, run_id)
        return directory / f"batch_{start_page:04d}_{end_page:04d}.json"

    def output_path(
        self,
        start_page: int,
        end_page: int,
        *,
        run_id: str | None = None,
    ) -> Path:
        """Return the legacy or explicitly run-scoped finalized output path."""

        directory = _run_scoped_directory(self.outputs_dir, run_id)
        return directory / f"batch_{start_page:04d}_{end_page:04d}.json"

    def temporary_output_path(
        self,
        start_page: int,
        end_page: int,
        *,
        run_id: str | None = None,
    ) -> Path:
        """Return the legacy or explicitly run-scoped staged output path."""

        directory = _run_scoped_directory(self.outputs_dir, run_id)
        return directory / f"batch_{start_page:04d}_{end_page:04d}.tmp.json"

    def page_path(self, page_number: int, *, run_id: str | None = None) -> Path:
        """Return the legacy or explicitly run-scoped per-page interim path."""

        directory = _run_scoped_directory(self.pages_dir, run_id)
        return directory / f"page_{page_number:04d}.json"
