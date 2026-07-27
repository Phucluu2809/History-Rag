"""Offline factories for persistent-batch workflow tests."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from vietchronicle.batch import ids
from vietchronicle.batch.models import (
    BatchOutput,
    BatchPacket,
    ContentType,
    FactUnit,
    HierarchyState,
    OpenSpan,
    ProcessingContext,
    ReviewItem,
    ReviewStatus,
    SourceSpan,
)
from vietchronicle.batch.paths import WorkflowPaths
from vietchronicle.batch.preparation import (
    RunMetadata,
    initialize_workflow,
    prepare_claimed_batch,
)
from vietchronicle.batch.state import PipelineState

WORKER_ID = "test-worker"
FIXED_TIME = datetime(2026, 1, 1, tzinfo=UTC)


class FakePageTextReader:
    """In-memory page reader that never opens a PDF or uses the network."""

    def __init__(
        self,
        page_count: int = 40,
        page_text: dict[int, str] | None = None,
    ) -> None:
        self._page_count = page_count
        self._page_text = page_text or {}

    @property
    def page_count(self) -> int:
        """Return the configured page count."""

        return self._page_count

    def extract_text(self, page_number: int) -> str:
        """Return stable page-local fixture text."""

        if page_number < 1 or page_number > self._page_count:
            raise ValueError(f"page {page_number} outside fixture")
        return self._page_text.get(
            page_number,
            f"Raw historical fixture text on page {page_number}.",
        )


@dataclass(frozen=True, slots=True)
class WorkflowFixture:
    """Initialized but unclaimed temporary workflow."""

    paths: WorkflowPaths
    state: PipelineState
    metadata: RunMetadata
    reader: FakePageTextReader


@dataclass(frozen=True, slots=True)
class PreparedFixture(WorkflowFixture):
    """Temporary workflow with one claimed and prepared packet."""

    packet: BatchPacket
    claim_token: str


def initialize_fake_workflow(
    root: Path,
    *,
    start_page: int = 26,
    end_page: int = 30,
    batch_size: int = 5,
    page_count: int = 40,
) -> WorkflowFixture:
    """Initialize a workflow entirely beneath a test-owned directory."""

    paths = WorkflowPaths(root)
    paths.source_pdf.parent.mkdir(parents=True, exist_ok=True)
    paths.source_pdf.write_bytes(b"offline fake source bytes for hashing only")
    reader = FakePageTextReader(page_count=page_count)
    state, metadata, actual_reader = initialize_workflow(
        paths,
        start_page=start_page,
        end_page=end_page,
        batch_size=batch_size,
        reader=reader,
    )
    assert actual_reader is reader
    return WorkflowFixture(
        paths=paths,
        state=state,
        metadata=metadata,
        reader=reader,
    )


def prepare_workflow(workflow: WorkflowFixture) -> PreparedFixture:
    """Claim and prepare the first pending batch in a fixture workflow."""

    claim = workflow.state.claim_next_batch(workflow.metadata.run_id, WORKER_ID)
    assert claim is not None
    claim_token = str(claim["claim_token"])
    packet = prepare_claimed_batch(
        workflow.paths,
        workflow.state,
        workflow.metadata,
        workflow.reader,
        batch_id=str(claim["batch_id"]),
        worker_id=WORKER_ID,
        claim_token=claim_token,
        context_before_count=1,
        context_after_count=1,
    )
    return PreparedFixture(
        paths=workflow.paths,
        state=workflow.state,
        metadata=workflow.metadata,
        reader=workflow.reader,
        packet=packet,
        claim_token=claim_token,
    )


def span_for(packet: BatchPacket, page_number: int) -> SourceSpan:
    """Return the sole full-page fixture span for a packet page."""

    matches = [
        span for span in packet.source_spans if span.page_number == page_number
    ]
    if len(matches) != 1:
        raise AssertionError(
            f"expected one span for fixture page {page_number}, got {len(matches)}"
        )
    return matches[0]


def make_fact(
    packet: BatchPacket,
    evidence_pages: tuple[int, ...] = (26,),
    *,
    canonical_claim: str = "A source-grounded fixture claim.",
    review_status: ReviewStatus = ReviewStatus.VALIDATED,
) -> FactUnit:
    """Build a deterministic FactUnit over selected packet pages."""

    evidence = [span_for(packet, page) for page in evidence_pages]
    evidence_ids = [span.span_id for span in evidence]
    return FactUnit(
        document_id=packet.document_id,
        document_version_id=packet.document_version_id,
        source_sha256=packet.source_sha256,
        evidence=evidence,
        fact_id=ids.fact_id(
            packet.document_version_id,
            evidence_ids,
            canonical_claim,
        ),
        canonical_claim=canonical_claim,
        evidence_span_ids=evidence_ids,
        hierarchy_node_id="hierarchy-node-fixture",
        confidence=0.9,
        review_status=review_status,
        extraction_method="offline-test-fixture/1.0",
    )


def make_open_span(packet: BatchPacket, page_number: int = 30) -> OpenSpan:
    """Build one unresolved cross-batch span beginning in a target page."""

    evidence = [span_for(packet, page_number)]
    kind = ContentType.CHRONICLE_NARRATIVE
    return OpenSpan(
        document_id=packet.document_id,
        document_version_id=packet.document_version_id,
        source_sha256=packet.source_sha256,
        evidence=evidence,
        open_span_id=ids.open_span_id(
            packet.document_version_id,
            page_number,
            [evidence[0].span_id],
            str(kind),
        ),
        span_kind=kind,
        start_page=page_number,
        last_seen_page=page_number,
        continuation_expected_page=page_number + 1,
        raw_fragment=evidence[0].raw_text,
        originating_batch_id=packet.batch_id,
    )


def make_review_item(packet: BatchPacket) -> ReviewItem:
    """Build one deterministic blocking review item."""

    reason = "AMBIGUOUS_SOURCE"
    description = "Fixture requires manual review."
    evidence = [span_for(packet, packet.target_page_range.start_page)]
    return ReviewItem(
        document_id=packet.document_id,
        document_version_id=packet.document_version_id,
        source_sha256=packet.source_sha256,
        evidence=evidence,
        review_item_id=ids.review_item_id(
            packet.document_version_id,
            packet.batch_id,
            reason,
            description,
            [span.span_id for span in evidence],
        ),
        batch_id=packet.batch_id,
        reason_code=reason,
        description=description,
        blocking=True,
        resolved=False,
        created_at=FIXED_TIME,
    )


def make_output(
    packet: BatchPacket,
    *,
    facts: list[FactUnit] | None = None,
    open_spans: list[OpenSpan] | None = None,
    resolved_open_span_ids: list[str] | None = None,
    resolved_open_span_fact_ids: dict[str, list[str]] | None = None,
    review_items: list[ReviewItem] | None = None,
    active_entities: list[str] | None = None,
) -> BatchOutput:
    """Build a schema-valid candidate output tied exactly to a packet."""

    fact_records = facts or []
    outgoing_spans = open_spans or []
    review_records = review_items or []
    hierarchy_values: list[str | None] = [None, None, None, None, None, None, None]
    hierarchy = HierarchyState(
        document_id=packet.document_id,
        document_version_id=packet.document_version_id,
        source_sha256=packet.source_sha256,
        hierarchy_state_id=ids.hierarchy_state_id(
            packet.document_version_id,
            hierarchy_values,
            [],
        ),
    )
    last_fact_id = (
        fact_records[-1].fact_id
        if fact_records
        else packet.current_context.last_fact_id
    )
    next_context = ProcessingContext(
        document_id=packet.document_id,
        document_version_id=packet.document_version_id,
        source_sha256=packet.source_sha256,
        context_id=ids.processing_context_id(packet.document_version_id),
        last_completed_page=packet.target_page_range.end_page,
        next_page=packet.target_page_range.end_page + 1,
        last_fact_id=last_fact_id,
        active_entities=active_entities or [],
        open_spans=outgoing_spans,
        updated_at=FIXED_TIME,
    )
    review_required = any(
        fact.review_status == ReviewStatus.REVIEW_REQUIRED
        for fact in fact_records
    ) or any(item.blocking and not item.resolved for item in review_records)
    return BatchOutput(
        document_id=packet.document_id,
        document_version_id=packet.document_version_id,
        source_sha256=packet.source_sha256,
        run_id=packet.run_id,
        claim_worker_id=packet.claim_worker_id,
        claim_token=packet.claim_token,
        claim_attempt=packet.claim_attempt,
        output_id=ids.batch_output_id(packet.batch_id),
        batch_id=packet.batch_id,
        packet_content_hash=packet.content_hash,
        batch_context_id=packet.batch_context.batch_context_id,
        input_context_id=packet.current_context.context_id,
        target_page_range=packet.target_page_range,
        hierarchy_state=hierarchy,
        facts=fact_records,
        open_spans=outgoing_spans,
        resolved_open_span_ids=resolved_open_span_ids or [],
        resolved_open_span_fact_ids=resolved_open_span_fact_ids or {},
        review_items=review_records,
        next_context=next_context,
        review_required=review_required,
        created_at=FIXED_TIME,
    )
