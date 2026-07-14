"""MinerU-only PDF parser.

This module parses source PDF pages into per-page Markdown artifacts with
checkpoint/resume semantics. It intentionally performs no cleaning,
deduplication, hierarchy detection, extraction, embedding, or indexing.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vietchronicle.core.config import settings
from vietchronicle.core.models import ParsedPage
from vietchronicle.core.utils import ensure_dirs, read_jsonl, setup_logger, write_jsonl

LOGGER = setup_logger(__name__)
BackendName = Literal["mineru"]
DEFAULT_SOURCE_PDF = "Dai-viet-su-ki-toan-thu.pdf"
DEFAULT_BATCH_SIZE = 25
MINERU_TIMEOUT_SECONDS = 600
CAPTURE_LIMIT = 16_000


class ParserError(RuntimeError):
    """Base parser exception."""


class BackendUnavailableError(ParserError):
    """Raised when a requested parser backend is unavailable."""


class PageRangeError(ValueError):
    """Raised when requested PDF page range is invalid."""


class CheckpointMismatchError(ParserError):
    """Raised when checkpoint provenance differs from current source/options."""


class PageRecord(ParsedPage):
    """Parsed page plus provenance required by Phase 1.1 artifacts."""

    backend: Literal["mineru"]
    warnings: list[str] = Field(default_factory=list)
    source_file: str
    source_page_index: int = Field(ge=0)
    mineru_version: str | None = None
    mineru_repository_commit: str | None = None
    source_sha256: str
    batch_id: str
    native_artifact_path: str

    @model_validator(mode="after")
    def validate_record(self) -> "PageRecord":
        """Validate provenance consistency."""
        if self.char_count != len(self.markdown):
            raise ValueError("char_count must equal len(markdown)")
        if self.source_page_index != self.page_number - 1:
            raise ValueError("source_page_index must equal page_number - 1")
        return self


class ParseMetadata(BaseModel):
    """Metadata persisted to parse_metadata.json."""

    model_config = ConfigDict(extra="forbid")

    source_file: str
    source_sha256: str
    source_size_bytes: int
    detected_page_count: int
    expected_page_count: int
    accounted_page_count: int
    successfully_parsed_pages: int
    empty_page_count: int
    empty_pages: list[int]
    failed_page_count: int
    requested_start_page: int
    requested_end_page: int
    backend: Literal["mineru"]
    mineru_version: str | None
    mineru_repository_commit: str | None
    mineru_command_template: list[str]
    batch_pages: int
    total_batches: int
    completed_batches: int
    failed_batches: list[str]
    started_at: str
    completed_at: str | None
    elapsed_seconds: float
    status: Literal["running", "complete", "partial", "failed", "blocked"]
    failed_pages: list[int]
    native_output_root: str
    normalized_output_root: str
    benchmark_results: list[dict[str, Any]] = Field(default_factory=list)


class BatchRange(BaseModel):
    """1-based inclusive batch range."""

    model_config = ConfigDict(extra="forbid")
    batch_id: str
    start_page: int = Field(ge=1)
    end_page: int = Field(ge=1)


class BatchCheckpoint(BaseModel):
    """Completed batch checkpoint."""

    model_config = ConfigDict(extra="forbid")
    batch_id: str
    source_file: str
    source_sha256: str
    source_page_count: int
    batch_start_page: int
    batch_end_page: int
    batch_page_count: int
    batch_pdf_sha256: str
    mineru_version: str | None
    mineru_repository_commit: str | None
    mineru_command: list[str]
    backend: Literal["mineru"]
    native_output_path: str
    normalized_pages: list[int]
    started_at: str
    completed_at: str
    elapsed_seconds: float
    status: Literal["complete"]
    warnings: list[str] = Field(default_factory=list)


@dataclass(frozen=True)
class ParseContext:
    """Immutable parse run context."""

    source_pdf: Path
    output_dir: Path
    source_sha256: str
    page_count: int
    mineru_version: str | None = None
    mineru_repository_commit: str | None = None


def atomic_write_text(path: Path, content: str) -> None:
    """Atomically write UTF-8 text."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as file_obj:
            tmp_path = Path(file_obj.name)
            file_obj.write(content)
        tmp_path.replace(path)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink()
        raise


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    """Atomically write JSON payload."""
    atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def sha256_file(path: Path) -> str:
    """Compute SHA-256 for a file."""
    digest = hashlib.sha256()
    with path.open("rb") as file_obj:
        for chunk in iter(lambda: file_obj.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def utc_now() -> str:
    """Return UTC ISO timestamp."""
    return datetime.now(timezone.utc).isoformat()


def batch_id(start_page: int, end_page: int) -> str:
    """Return canonical batch ID."""
    return f"batch_{start_page:04d}_{end_page:04d}"


def iter_batch_ranges(start_page: int, end_page: int, batch_size: int) -> list[BatchRange]:
    """Return contiguous batch ranges."""
    return [BatchRange(batch_id=batch_id(s, min(end_page, s + batch_size - 1)), start_page=s, end_page=min(end_page, s + batch_size - 1)) for s in range(start_page, end_page + 1, batch_size)]


def create_batch_pdf(source_pdf: Path, target_pdf: Path, start_page: int, end_page: int) -> str:
    """Create lossless 1-based inclusive batch PDF and return SHA-256."""
    try:
        import fitz  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ParserError("PyMuPDF required for technical batch PDF creation") from exc
    target_pdf.parent.mkdir(parents=True, exist_ok=True)
    try:
        with fitz.open(source_pdf) as source, fitz.open() as target:  # type: ignore[attr-defined]
            target.insert_pdf(source, from_page=start_page - 1, to_page=end_page - 1)
            target.save(target_pdf)
        if detect_pdf_page_count(target_pdf) != end_page - start_page + 1:
            raise ParserError(f"Batch PDF page count mismatch: {target_pdf}")
    except Exception as exc:
        raise ParserError(f"Cannot create batch PDF {target_pdf}") from exc
    return sha256_file(target_pdf)


def mineru_version() -> str | None:
    """Return installed MinerU version if known."""
    for package in ("mineru", "magic-pdf"):
        try:
            return importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            continue
    return None


def mineru_repo_commit(repo: Path = Path(".external/MinerU")) -> str | None:
    """Return official MinerU repo commit if present."""
    if not repo.exists():
        return None
    result = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], shell=False, capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else None


def command_template(executable: str | None = None) -> list[str]:
    """Return MinerU CLI template."""
    return [executable or "mineru", "-p", "<batch_pdf>", "-o", "<native_dir>", "-b", "pipeline", "-m", "ocr"]


def detect_pdf_page_count(path: Path) -> int:
    """Detect PDF page count using PyMuPDF if available, else lightweight scan."""
    try:
        import fitz  # type: ignore[import-not-found]
    except ImportError:
        data = path.read_bytes()
        count = data.count(b"/Type /Page") - data.count(b"/Type /Pages")
        if count > 0:
            return count
        raise ParserError(f"Cannot detect PDF page count without PyMuPDF: {path}")
    try:
        with fitz.open(path) as document:  # type: ignore[attr-defined]
            return int(document.page_count)
    except Exception as exc:
        raise ParserError(f"Cannot open PDF for page count: {path}") from exc


def validate_source_pdf(path: Path) -> None:
    """Validate source PDF path."""
    if not path.exists():
        raise FileNotFoundError(f"PDF not found: {path}")
    if not path.is_file():
        raise IsADirectoryError(f"PDF path is not a file: {path}")
    if path.suffix.lower() != ".pdf":
        raise ValueError(f"Source file must be a PDF: {path}")


def validate_page_range(start_page: int, end_page: int, page_count: int) -> None:
    """Validate 1-based inclusive page range."""
    if start_page < 1:
        raise PageRangeError(f"start-page must be >= 1, got {start_page}")
    if end_page < start_page:
        raise PageRangeError(f"end-page must be >= start-page, got {end_page} < {start_page}")
    if end_page > page_count:
        raise PageRangeError(f"end-page {end_page} exceeds detected page count {page_count}")


def page_filename(page_number: int) -> str:
    """Return canonical page Markdown filename."""
    return f"page_{page_number:04d}.md"


def has_table(markdown: str) -> bool:
    """Heuristically detect Markdown table content."""
    return "|" in markdown and "---" in markdown


def has_image(markdown: str) -> bool:
    """Heuristically detect Markdown image references."""
    return "![" in markdown


class BaseParser(ABC):
    """Abstract parser backend interface."""

    backend_name: str

    @abstractmethod
    def is_available(self) -> bool:
        """Return whether backend can run in this environment."""

    @abstractmethod
    def parse_pages(self, source_pdf: Path, start_page: int, end_page: int) -> list[PageRecord]:
        """Parse 1-based inclusive page range into page records."""


class MinerUParser(BaseParser):
    """MinerU subprocess parser adapter."""

    backend_name = "mineru"

    def __init__(self, executable: str | None = None, timeout_seconds: int = MINERU_TIMEOUT_SECONDS, native_root: Path | None = None, source_sha256: str | None = None, source_file_name: str | None = None) -> None:
        self.executable = executable or shutil.which("mineru") or shutil.which("magic-pdf")
        self.timeout_seconds = timeout_seconds
        self.native_root = native_root
        self.source_sha256 = source_sha256
        self.source_file_name = source_file_name

    def is_available(self) -> bool:
        """Return whether MinerU executable exists."""
        return self.executable is not None

    def parse_pages(self, source_pdf: Path, start_page: int, end_page: int) -> list[PageRecord]:
        """Run MinerU safely and normalize Markdown output."""
        if self.executable is None:
            raise BackendUnavailableError("MinerU executable not found; checked mineru and magic-pdf")
        if self.native_root is None:
            raise BackendUnavailableError("MinerU native output root not configured")
        current_batch_id = batch_id(start_page, end_page)
        native_dir = self.native_root / current_batch_id
        if native_dir.exists():
            shutil.rmtree(native_dir)
        native_dir.mkdir(parents=True, exist_ok=True)
        cmd = [
            self.executable,
            "-p", str(source_pdf),
            "-o", str(native_dir),
            "-b", "pipeline",
            "-m", "ocr",
        ]
        try:
            result = subprocess.run(cmd, shell=False, capture_output=True, text=True, timeout=self.timeout_seconds)
        except subprocess.TimeoutExpired as exc:
            raise ParserError(f"MinerU subprocess timed out for {source_pdf} pages {start_page}-{end_page}") from exc
        except OSError as exc:
            raise BackendUnavailableError(f"MinerU executable failed to start: {self.executable}") from exc
        if result.returncode != 0:
            stderr = (result.stderr or "")[:CAPTURE_LIMIT]
            raise ParserError(f"MinerU subprocess failed with code {result.returncode}: {stderr}")
        json_files = sorted(native_dir.rglob("*_content_list.json"))
        if not json_files:
            raise ParserError(f"MinerU native content_list missing: {native_dir}")
        content = json.loads(json_files[0].read_text(encoding="utf-8"))
        by_local: dict[int, list[str]] = {i: [] for i in range(end_page - start_page + 1)}
        for item in content:
            local = item.get("page_idx")
            if not isinstance(local, int) or local not in by_local:
                raise ParserError(f"Invalid MinerU page_idx {local!r} in {json_files[0]}")
            text = item.get("text") or ""
            if text:
                by_local[local].append(str(text))
        records: list[PageRecord] = []
        for local, chunks in by_local.items():
            page_number = start_page + local
            markdown_body = "\n\n".join(chunks).strip()
            warnings = [] if markdown_body else ["empty_text_page"]
            native_artifact = json_files[0].as_posix()
            provenance = (
                "<!--\n"
                f"source_file: {self.source_file_name or source_pdf.name}\n"
                f"source_sha256: {self.source_sha256 or ''}\n"
                f"page_number: {page_number}\n"
                f"source_page_index: {page_number - 1}\n"
                "backend: mineru\n"
                f"mineru_version: {mineru_version() or ''}\n"
                f"mineru_repository_commit: {mineru_repo_commit() or ''}\n"
                f"batch_id: {current_batch_id}\n"
                f"native_artifact_path: {native_artifact}\n"
                "-->\n\n"
            )
            markdown = provenance + markdown_body
            records.append(PageRecord(page_number=page_number, markdown=markdown, char_count=len(markdown), has_table=has_table(markdown), has_image=has_image(markdown), backend="mineru", warnings=warnings, source_file=self.source_file_name or source_pdf.name, source_page_index=page_number - 1, mineru_version=mineru_version(), mineru_repository_commit=mineru_repo_commit(), source_sha256=self.source_sha256 or "", batch_id=current_batch_id, native_artifact_path=native_artifact))
        return records


def create_parser(backend: BackendName, native_root: Path | None = None, source_sha256: str | None = None, timeout_seconds: int = MINERU_TIMEOUT_SECONDS, source_file_name: str | None = None) -> BaseParser:
    """Create parser backend."""
    if backend == "mineru":
        parser = MinerUParser(native_root=native_root, source_sha256=source_sha256, timeout_seconds=timeout_seconds, source_file_name=source_file_name)
        if not parser.is_available():
            raise BackendUnavailableError("MinerU requested but executable not found")
        return parser
    raise ValueError(f"Unsupported backend: {backend}")


def package_versions() -> dict[str, str | None]:
    """Return parser package versions where available."""
    versions: dict[str, str | None] = {}
    for package in ("PyMuPDF", "mineru"):
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = None
    return versions


def checkpoint_path(output_dir: Path, start_page: int, end_page: int) -> Path:
    """Return checkpoint path for a batch."""
    return output_dir / "checkpoints" / f"batch_{start_page:04d}_{end_page:04d}.json"


def load_valid_checkpoint(path: Path, source_sha256: str, backend: str, batch_size: int) -> bool:
    """Return True if checkpoint is present and matches current run."""
    if not path.exists():
        return False
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("source_sha256") != source_sha256:
        raise CheckpointMismatchError(f"Checkpoint source hash mismatch: {path}")
    if data.get("backend") != backend or data.get("batch_pages", data.get("batch_size")) != batch_size:
        raise CheckpointMismatchError(f"Checkpoint option mismatch: {path}")
    return data.get("status") == "complete"


def write_checkpoint(path: Path, context: ParseContext, backend: str, batch_size: int, start_page: int, end_page: int, batch_pdf_sha256: str) -> None:
    """Persist completed batch checkpoint."""
    completed = utc_now()
    checkpoint = BatchCheckpoint(
        batch_id=batch_id(start_page, end_page),
        source_file=str(context.source_pdf),
        source_sha256=context.source_sha256,
        source_page_count=context.page_count,
        batch_start_page=start_page,
        batch_end_page=end_page,
        batch_page_count=end_page - start_page + 1,
        batch_pdf_sha256=batch_pdf_sha256,
        mineru_version=context.mineru_version,
        mineru_repository_commit=context.mineru_repository_commit,
        mineru_command=command_template(),
        backend="mineru",
        native_output_path=str(context.output_dir / "mineru" / "native" / batch_id(start_page, end_page)),
        normalized_pages=list(range(start_page, end_page + 1)),
        started_at=completed,
        completed_at=completed,
        elapsed_seconds=0.0,
        status="complete",
    )
    payload = checkpoint.model_dump()
    payload["batch_pages"] = batch_size
    atomic_write_json(path, payload)


def render_full_text(records: list[PageRecord]) -> str:
    """Render ordered full_text.md."""
    parts = [f"<!-- PAGE_START:{record.page_number:04d} -->\n\n{record.markdown.rstrip()}\n\n<!-- PAGE_END:{record.page_number:04d} -->\n" for record in records]
    return "\n".join(parts)


def write_artifacts(output_dir: Path, records: list[PageRecord], metadata: ParseMetadata) -> None:
    """Write all normalized parser artifacts idempotently."""
    pages_dir = output_dir / "pages"
    ensure_dirs(output_dir, pages_dir, output_dir / "checkpoints")
    for record in records:
        atomic_write_text(pages_dir / page_filename(record.page_number), record.markdown)
    write_jsonl(output_dir / "pages.jsonl", [record.model_dump() for record in records])
    atomic_write_text(output_dir / "full_text.md", render_full_text(records))
    atomic_write_json(output_dir / "parse_metadata.json", metadata.model_dump())
    atomic_write_json(output_dir / "failed_pages.json", {"failed_pages": [], "failed_page_count": 0})


def run_parse(source_pdf: Path, output_dir: Path, backend: BackendName, start_page: int, end_page: int | None, batch_size: int, resume: bool, force: bool, timeout_seconds: int = MINERU_TIMEOUT_SECONDS, keep_temp: bool = False, max_retries: int = 2) -> ParseMetadata:
    """Run parsing pipeline."""
    validate_source_pdf(source_pdf)
    page_count = detect_pdf_page_count(source_pdf)
    actual_end = end_page or page_count
    validate_page_range(start_page, actual_end, page_count)
    if batch_size < 1:
        raise ValueError("batch-size must be >= 1")
    if (output_dir / "parse_metadata.json").exists() and not force and not resume:
        raise FileExistsError(f"Output exists; use --resume or --force: {output_dir}")
    if force and output_dir.exists():
        for relative in ("pages", "checkpoints", "pages.jsonl", "full_text.md", "parse_metadata.json", "failed_pages.json"):
            target = output_dir / relative
            if target.is_dir():
                shutil.rmtree(target)
            elif target.exists():
                target.unlink()
    ensure_dirs(output_dir, output_dir / "pages", output_dir / "checkpoints", output_dir / ".tmp" / "batches")
    context = ParseContext(source_pdf, output_dir, sha256_file(source_pdf), page_count, mineru_version(), mineru_repo_commit())
    parser = create_parser(backend, output_dir / "mineru" / "native", context.source_sha256, timeout_seconds, source_pdf.name)
    started = datetime.now(timezone.utc)
    start_time = time.perf_counter()
    records_by_page: dict[int, PageRecord] = {}
    if resume and (output_dir / "pages.jsonl").exists():
        for raw in read_jsonl(output_dir / "pages.jsonl"):
            record = PageRecord.model_validate(raw)
            records_by_page[record.page_number] = record
    failed_pages: list[int] = []
    backend_used = parser.backend_name
    for batch_start in range(start_page, actual_end + 1, batch_size):
        batch_end = min(actual_end, batch_start + batch_size - 1)
        cp_path = checkpoint_path(output_dir, batch_start, batch_end)
        if resume and load_valid_checkpoint(cp_path, context.source_sha256, backend_used, batch_size):
            LOGGER.info("Skipping completed batch {}-{}", batch_start, batch_end)
            continue
        LOGGER.info("Parsing batch {}-{} backend={} output={}", batch_start, batch_end, backend_used, output_dir)
        tmp_pdf = output_dir / ".tmp" / "batches" / f"{batch_id(batch_start, batch_end)}.pdf"
        batch_pdf_hash = create_batch_pdf(source_pdf, tmp_pdf, batch_start, batch_end)
        last_exc: Exception | None = None
        for attempt in range(1, max_retries + 2):
            try:
                batch_records = parser.parse_pages(tmp_pdf, batch_start, batch_end)
                last_exc = None
                break
            except Exception as exc:
                last_exc = exc
                LOGGER.warning("MinerU batch {}-{} attempt {} failed: {}", batch_start, batch_end, attempt, exc)
        if last_exc is not None:
            failed_pages.extend(range(batch_start, batch_end + 1))
            atomic_write_json(output_dir / "failed_pages.json", {"failed_pages": [{"page_number": page, "batch_id": batch_id(batch_start, batch_end), "backend": "mineru", "attempts": max_retries + 1, "error_type": type(last_exc).__name__, "error_message": str(last_exc)[:1000], "native_output_path": str(output_dir / "mineru" / "native" / batch_id(batch_start, batch_end)), "last_attempt_at": utc_now()} for page in range(batch_start, batch_end + 1)], "failed_page_count": batch_end - batch_start + 1})
            raise ParserError(f"Batch failed after retries: {batch_start}-{batch_end}") from last_exc
        for record in batch_records:
            records_by_page[record.page_number] = record
        write_checkpoint(cp_path, context, backend_used, batch_size, batch_start, batch_end, batch_pdf_hash)
        if not keep_temp and tmp_pdf.exists():
            tmp_pdf.unlink()
    records = [records_by_page[number] for number in sorted(records_by_page) if start_page <= number <= actual_end]
    completed = datetime.now(timezone.utc)
    empty_pages = [r.page_number for r in records if "empty_text_page" in r.warnings]
    total_batches = len(iter_batch_ranges(start_page, actual_end, batch_size))
    completed_batches = len(list((output_dir / "checkpoints").glob("batch_*.json")))
    status: Literal["complete", "partial", "failed"] = "complete" if not failed_pages and len(records) == (actual_end - start_page + 1) else "partial"
    metadata = ParseMetadata(
        source_file=str(source_pdf), source_sha256=context.source_sha256, source_size_bytes=source_pdf.stat().st_size,
        detected_page_count=page_count, expected_page_count=actual_end - start_page + 1, accounted_page_count=len(records) + len(failed_pages),
        successfully_parsed_pages=len(records), empty_page_count=len(empty_pages), empty_pages=empty_pages, failed_page_count=len(failed_pages),
        requested_start_page=start_page, requested_end_page=actual_end,
        backend="mineru", mineru_version=context.mineru_version, mineru_repository_commit=context.mineru_repository_commit,
        mineru_command_template=command_template(), batch_pages=batch_size, total_batches=total_batches,
        completed_batches=completed_batches, failed_batches=[],
        started_at=started.isoformat(), completed_at=completed.isoformat(), elapsed_seconds=time.perf_counter() - start_time,
        status=status, failed_pages=failed_pages,
        native_output_root=str(output_dir / "mineru" / "native"), normalized_output_root=str(output_dir),
    )
    write_artifacts(output_dir, records, metadata)
    return metadata


def parse_args() -> argparse.Namespace:
    """Parse CLI args."""
    parser = argparse.ArgumentParser(description="Parse Dai Viet Su Ky Toan Thu PDF to per-page Markdown artifacts.")
    parser.add_argument("--backend", choices=["mineru"], default="mineru")
    parser.add_argument("--start-page", type=int, default=1)
    parser.add_argument("--end-page", type=int, default=None)
    parser.add_argument("--batch-pages", "--batch-size", dest="batch_size", type=int, default=DEFAULT_BATCH_SIZE)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--source-pdf", type=Path, default=settings.raw_dir / DEFAULT_SOURCE_PDF)
    parser.add_argument("--output-dir", type=Path, default=settings.parsed_dir)
    parser.add_argument("--keep-temp", action="store_true")
    parser.add_argument("--max-retries", type=int, default=2)
    parser.add_argument("--timeout-seconds", type=int, default=MINERU_TIMEOUT_SECONDS)
    return parser.parse_args()


def main() -> None:
    """CLI entrypoint."""
    args = parse_args()
    run_parse(args.source_pdf, args.output_dir, args.backend, args.start_page, args.end_page, args.batch_size, args.resume, args.force, args.timeout_seconds, args.keep_temp, args.max_retries)


if __name__ == "__main__":
    main()