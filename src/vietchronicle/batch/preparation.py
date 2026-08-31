"""Offline PDF-page extraction and deterministic batch-packet preparation."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol

from vietchronicle.batch import ids
from vietchronicle.batch.io import (
    ArtifactCollisionError,
    append_jsonl_idempotent,
    atomic_write_model,
    load_model,
    sha256_file,
)
from vietchronicle.batch.models import (
    BatchContext,
    BatchOutput,
    BatchPacket,
    ContentType,
    PagePayload,
    PageRange,
    ProcessingContext,
    SourceSpan,
    IssueSeverity,
    ValidationIssue,
    render_packet_text,
    utc_now,
)
from vietchronicle.batch.paths import WorkflowPaths
from vietchronicle.batch.state import BatchStatus, PipelineState, ProvenanceMismatchError

WORKFLOW_VERSION = "1.0.0"
DEFAULT_DOCUMENT_TITLE = "Đại Việt Sử Ký Toàn Thư"

EXTRACTION_RULES = [
    "FactUnit là mệnh đề lịch sử có thể kiểm chứng độc lập; không mặc định mỗi câu là một fact.",
    "Giữ raw evidence nguyên văn trong SourceSpan; canonical_claim chỉ là mệnh đề dẫn xuất.",
    "Không tự sửa tên riêng, năm tháng, địa danh, từ bị dính, dị bản, chú thích hoặc nội dung sử liệu.",
    "Ownership dùng ending_evidence_page: record chỉ thuộc batch khi evidence kết thúc trong target pages.",
    "Context-only evidence không được sinh fact hoặc mention trùng lặp.",
    "Nội dung bắt đầu trong target và tiếp tục qua context_after phải thành OpenSpan, chưa thành FactUnit.",
    "Phân biệt chronicle_narrative, historian_commentary, editorial_note, footnote, heading, ruler_biography và temporal_heading.",
    "Nếu không chắc chắn, giảm confidence, đặt REVIEW_REQUIRED và tạo ReviewItem; không đoán.",
    "Zero facts là kết quả hợp lệ.",
]


class PageTextReader(Protocol):
    """Minimal adapter contract for future parser substitutions."""

    @property
    def page_count(self) -> int:
        """Return total source pages."""

    def extract_text(self, page_number: int) -> str:
        """Return raw parser-emitted text for one 1-based page."""


class PyPdf2PageTextReader:
    """Local native-text reader; it performs no OCR and no network calls."""

    def __init__(self, source_pdf: Path) -> None:
        if not source_pdf.exists():
            raise FileNotFoundError(f"source PDF not found: {source_pdf}")
        if not source_pdf.is_file() or source_pdf.suffix.lower() != ".pdf":
            raise ValueError(f"source must be a PDF file: {source_pdf}")
        try:
            from PyPDF2 import PdfReader
        except ImportError as exc:
            raise RuntimeError(
                "PyPDF2>=3.0 is required for local batch page extraction"
            ) from exc
        self._reader = PdfReader(source_pdf)

    @property
    def page_count(self) -> int:
        """Return the PDF page count."""

        return len(self._reader.pages)

    def extract_text(self, page_number: int) -> str:
        """Extract one 1-based page's native text without content repair."""

        if page_number < 1 or page_number > self.page_count:
            raise ValueError(
                f"page {page_number} outside source range 1..{self.page_count}"
            )
        return self._reader.pages[page_number - 1].extract_text() or ""

    def has_embedded_images(self, page_number: int) -> bool:
        """Report whether a page contains at least one PDF image XObject."""

        if page_number < 1 or page_number > self.page_count:
            raise ValueError(
                f"page {page_number} outside source range 1..{self.page_count}"
            )
        page = self._reader.pages[page_number - 1]
        resources = page.get("/Resources")
        if resources is None:
            return False
        resources = resources.get_object()
        xobjects = resources.get("/XObject")
        if xobjects is None:
            return False
        xobjects = xobjects.get_object()
        return any(
            item.get_object().get("/Subtype") == "/Image"
            for item in xobjects.values()
        )


@dataclass(frozen=True, slots=True)
class RunMetadata:
    """Deterministic identity for one bounded workflow run."""

    run_id: str
    document_id: str
    document_version_id: str
    source_sha256: str
    page_count: int
    start_page: int
    end_page: int
    batch_size: int


def normalize_text(raw_text: str) -> str:
    """Apply conservative, auditable Unicode/line-ending normalization only."""

    nfc = unicodedata.normalize("NFC", raw_text.replace("\r\n", "\n").replace("\r", "\n"))
    return "\n".join(line.rstrip() for line in nfc.split("\n")).strip("\n")


def initialize_workflow(
    paths: WorkflowPaths,
    *,
    start_page: int,
    end_page: int,
    batch_size: int,
    reader: PageTextReader | None = None,
    allow_new_source_version: bool = False,
) -> tuple[PipelineState, RunMetadata, PageTextReader]:
    """Initialize directories, source identity, run, batches, and context."""

    if start_page < 1 or end_page < start_page:
        raise ValueError("invalid bounded run page range")
    if batch_size < 1:
        raise ValueError("batch_size must be >= 1")
    paths.ensure_directories()
    actual_reader = reader or PyPdf2PageTextReader(paths.source_pdf)
    if end_page > actual_reader.page_count:
        raise ValueError(
            f"end page {end_page} exceeds PDF page count {actual_reader.page_count}"
        )
    if (
        (end_page - start_page + 1) % batch_size != 0
        and end_page != actual_reader.page_count
    ):
        raise ValueError(
            "a short terminal batch is allowed only when the run ends at source EOF"
        )
    source_hash = sha256_file(paths.source_pdf)
    logical_document_id = ids.document_id()
    version_id = ids.document_version_id(logical_document_id, source_hash)
    current_run_id = ids.run_id(
        version_id,
        start_page,
        end_page,
        batch_size,
        WORKFLOW_VERSION,
    )
    metadata = RunMetadata(
        run_id=current_run_id,
        document_id=logical_document_id,
        document_version_id=version_id,
        source_sha256=source_hash,
        page_count=actual_reader.page_count,
        start_page=start_page,
        end_page=end_page,
        batch_size=batch_size,
    )
    state = PipelineState(paths.database)
    state.initialize()
    state.register_document(
        document_id=metadata.document_id,
        document_version_id=metadata.document_version_id,
        source_path=paths.source_pdf,
        source_sha256=metadata.source_sha256,
        page_count=metadata.page_count,
        allow_new_version=allow_new_source_version,
    )
    state.register_run(
        run_id=metadata.run_id,
        document_id=metadata.document_id,
        document_version_id=metadata.document_version_id,
        source_sha256=metadata.source_sha256,
        start_page=metadata.start_page,
        end_page=metadata.end_page,
        batch_size=metadata.batch_size,
        workflow_version=WORKFLOW_VERSION,
    )
    state.schedule_batches(metadata.run_id)
    reconcile_current_context(paths, state, metadata)
    return state, metadata, actual_reader


def initial_context(
    metadata: RunMetadata,
    *,
    updated_at: datetime | None = None,
) -> ProcessingContext:
    """Build the compact source-version context before any completed batch."""

    return ProcessingContext(
        document_id=metadata.document_id,
        document_version_id=metadata.document_version_id,
        source_sha256=metadata.source_sha256,
        context_id=ids.processing_context_id(metadata.document_version_id),
        last_completed_page=0,
        next_page=1,
        updated_at=updated_at or utc_now(),
    )


def reconcile_current_context(
    paths: WorkflowPaths,
    state: PipelineState,
    metadata: RunMetadata,
) -> ProcessingContext:
    """Make the JSON projection agree with authoritative committed SQLite state."""

    authoritative = state.latest_context(metadata.run_id)
    if authoritative is None:
        checkpoint = state.checkpoint(metadata.run_id)
        if (
            int(checkpoint["last_completed_page"]) != 0
            or checkpoint["last_completed_batch_id"] is not None
            or checkpoint["last_fact_id"] is not None
            or checkpoint["output_artifact_id"] is not None
            or checkpoint["context_snapshot_id"] is not None
        ):
            raise ProvenanceMismatchError(
                "checkpoint records completed work without a context snapshot"
            )
        run = state.get_run(metadata.run_id)
        authoritative = initial_context(
            metadata,
            updated_at=datetime.fromisoformat(str(run["created_at"])),
        )
    if paths.current_context.exists():
        try:
            projected = load_model(paths.current_context, ProcessingContext)
        except Exception:
            projected = None
        if projected is not None and projected.model_dump(mode="json") == authoritative.model_dump(mode="json"):
            return authoritative
    atomic_write_model(paths.current_context, authoritative)
    return authoritative


def extract_page_payload(
    metadata: RunMetadata,
    reader: PageTextReader,
    page_number: int,
) -> PagePayload:
    """Extract and validate one page-local payload with exact raw evidence."""

    raw_text = reader.extract_text(page_number)
    normalized = normalize_text(raw_text)
    warnings: list[str] = []
    source_spans: list[SourceSpan] = []
    if raw_text:
        source_spans.append(
            SourceSpan(
                document_id=metadata.document_id,
                document_version_id=metadata.document_version_id,
                source_sha256=metadata.source_sha256,
                span_id=ids.source_span_id(
                    metadata.document_version_id,
                    page_number,
                    0,
                    len(raw_text),
                    raw_text,
                ),
                page_number=page_number,
                start_char=0,
                end_char=len(raw_text),
                raw_text=raw_text,
                normalized_text=normalized,
                source_type=ContentType.UNKNOWN,
            )
        )
    else:
        warnings.append("empty_text_page")
        has_images = getattr(reader, "has_embedded_images", None)
        if callable(has_images) and has_images(page_number):
            warnings.append("native_text_empty_with_embedded_image")
    return PagePayload(
        document_id=metadata.document_id,
        document_version_id=metadata.document_version_id,
        source_sha256=metadata.source_sha256,
        page_id=ids.page_id(metadata.document_version_id, page_number),
        page_number=page_number,
        raw_text=raw_text,
        normalized_text=normalized,
        source_spans=source_spans,
        warnings=warnings,
    )


def persist_page_payload(
    paths: WorkflowPaths,
    state: PipelineState,
    metadata: RunMetadata,
    page: PagePayload,
) -> Path:
    """Persist and register one idempotent interim page artifact."""

    artifact_path = state.expected_page_path(metadata.run_id, page.page_number)
    if artifact_path.exists():
        existing = load_model(artifact_path, PagePayload)
        if existing.model_dump(mode="json") != page.model_dump(mode="json"):
            raise ArtifactCollisionError(
                f"existing page artifact differs: {artifact_path}"
            )
    else:
        atomic_write_model(artifact_path, page)
    state.register_page(metadata.run_id, page, artifact_path)
    return artifact_path


def inspect_pages(
    paths: WorkflowPaths,
    state: PipelineState,
    metadata: RunMetadata,
    reader: PageTextReader,
    page_numbers: list[int],
) -> list[PagePayload]:
    """Independently extract diagnostic pages without creating knowledge batches."""

    results: list[PagePayload] = []
    diagnostic_issues: list[ValidationIssue] = []
    for page_number in page_numbers:
        page = extract_page_payload(metadata, reader, page_number)
        persist_page_payload(paths, state, metadata, page)
        results.append(page)
        for warning in page.warnings:
            diagnostic_batch_id = f"diagnostic-page-{page_number:04d}"
            message = f"Page {page_number}: {warning}"
            diagnostic_issues.append(
                ValidationIssue(
                    document_id=metadata.document_id,
                    document_version_id=metadata.document_version_id,
                    source_sha256=metadata.source_sha256,
                    issue_id=ids.issue_id(
                        metadata.document_version_id,
                        diagnostic_batch_id,
                        "PAGE_EXTRACTION_WARNING",
                        message,
                        [],
                    ),
                    batch_id=diagnostic_batch_id,
                    severity=IssueSeverity.WARNING,
                    code="PAGE_EXTRACTION_WARNING",
                    message=message,
                    blocks_completion=False,
                    details={"page_number": page_number, "warning": warning},
                    created_at=utc_now(),
                )
            )
    if diagnostic_issues:
        state.save_validation_issues(metadata.run_id, diagnostic_issues)
        append_jsonl_idempotent(
            paths.extraction_issues,
            [issue.model_dump(mode="json") for issue in diagnostic_issues],
            "issue_id",
            keep_existing_on_id_conflict=True,
        )
    return results


def prepare_claimed_batch(
    paths: WorkflowPaths,
    state: PipelineState,
    metadata: RunMetadata,
    reader: PageTextReader,
    *,
    batch_id: str,
    worker_id: str,
    claim_token: str,
    context_before_count: int = 1,
    context_after_count: int = 1,
) -> BatchPacket:
    """Prepare the one packet owned by an existing SQLite claim."""

    if context_before_count < 0 or context_after_count < 0:
        raise ValueError("context page counts must be non-negative")
    batch = state.get_batch(metadata.run_id, batch_id)
    if batch["status"] != BatchStatus.CLAIMED:
        raise ValueError(f"batch must be CLAIMED, found {batch['status']}")
    if batch["claimed_by"] != worker_id or batch["claim_token"] != claim_token:
        raise ProvenanceMismatchError("prepare caller does not own the claim")
    current_context = reconcile_current_context(paths, state, metadata)
    target_start = int(batch["start_page"])
    target_end = int(batch["end_page"])
    before_numbers = list(
        range(max(1, target_start - context_before_count), target_start)
    )
    target_numbers = list(range(target_start, target_end + 1))
    after_numbers = list(
        range(
            target_end + 1,
            min(metadata.page_count, target_end + context_after_count) + 1,
        )
    )

    pages_by_number: dict[int, PagePayload] = {}
    for page_number in before_numbers + target_numbers + after_numbers:
        page = extract_page_payload(metadata, reader, page_number)
        persist_page_payload(paths, state, metadata, page)
        pages_by_number[page_number] = page
    before_pages = [pages_by_number[number] for number in before_numbers]
    target_pages = [pages_by_number[number] for number in target_numbers]
    after_pages = [pages_by_number[number] for number in after_numbers]
    all_pages = before_pages + target_pages + after_pages
    all_spans = [span for page in all_pages for span in page.source_spans]

    context_hash_input = {
        "processing_context_id": current_context.context_id,
        "open_span_ids": [span.open_span_id for span in current_context.open_spans],
        "before": before_numbers,
        "target": target_numbers,
        "after": after_numbers,
        "evidence": [span.span_id for span in all_spans],
    }
    current_batch_context = BatchContext(
        document_id=metadata.document_id,
        document_version_id=metadata.document_version_id,
        source_sha256=metadata.source_sha256,
        evidence=all_spans,
        batch_context_id=ids.batch_context_id(
            batch_id, ids.content_hash(context_hash_input)
        ),
        batch_id=batch_id,
        context_before_page_numbers=before_numbers,
        target_page_numbers=target_numbers,
        context_after_page_numbers=after_numbers,
        processing_context_id=current_context.context_id,
        open_span_ids=[span.open_span_id for span in current_context.open_spans],
    )
    warnings = [
        f"page_{page.page_number:04d}:{warning}"
        for page in all_pages
        for warning in page.warnings
    ]
    warnings.append("context_pages_are_non_owning")
    raw_text = render_packet_text(before_pages, target_pages, after_pages, normalized=False)
    normalized_text = render_packet_text(
        before_pages, target_pages, after_pages, normalized=True
    )
    claimed_at = batch["claimed_at"]
    if claimed_at is None:
        raise ProvenanceMismatchError("claimed batch has no claimed_at timestamp")
    packet_payload = {
        "schema_version": "1.0",
        "document_id": metadata.document_id,
        "document_version_id": metadata.document_version_id,
        "source_sha256": metadata.source_sha256,
        "extractor_name": "vietchronicle-persistent-batch",
        "extractor_version": WORKFLOW_VERSION,
        "evidence": [span.model_dump(mode="json") for span in all_spans],
        "run_id": metadata.run_id,
        "claim_worker_id": worker_id,
        "claim_token": claim_token,
        "claim_attempt": int(batch["attempt_count"]),
        "batch_id": batch_id,
        "target_page_range": {
            "start_page": target_start,
            "end_page": target_end,
        },
        "context_before": [page.model_dump(mode="json") for page in before_pages],
        "target_pages": [page.model_dump(mode="json") for page in target_pages],
        "context_after": [page.model_dump(mode="json") for page in after_pages],
        "raw_text": raw_text,
        "normalized_text": normalized_text,
        "source_spans": [span.model_dump(mode="json") for span in all_spans],
        "current_context": current_context.model_dump(mode="json"),
        "open_spans": [
            span.model_dump(mode="json") for span in current_context.open_spans
        ],
        "batch_context": current_batch_context.model_dump(mode="json"),
        "extraction_rules": EXTRACTION_RULES,
        "output_schema": BatchOutput.model_json_schema(mode="validation"),
        "content_hash": "0" * 64,
        "warnings": warnings,
        "created_at": str(claimed_at),
    }
    packet_payload["content_hash"] = ids.packet_hash(packet_payload)
    packet = BatchPacket.model_validate(packet_payload)
    packet_path = state.expected_packet_path(metadata.run_id, batch_id)
    if packet_path.exists():
        try:
            existing_packet = load_model(packet_path, BatchPacket)
        except (OSError, ValueError):
            existing_packet = None
        if existing_packet == packet:
            packet = existing_packet
        else:
            atomic_write_model(packet_path, packet)
    else:
        atomic_write_model(packet_path, packet)
    packet_file_hash = sha256_file(packet_path)
    state.transition_batch(
        metadata.run_id,
        batch_id,
        BatchStatus.PROCESSING,
        worker_id=worker_id,
        claim_token=claim_token,
        note="batch packet prepared without LLM",
        packet_path=packet_path,
        packet_sha256=packet_file_hash,
    )
    return packet
