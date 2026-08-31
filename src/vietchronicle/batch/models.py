"""Strict Pydantic V2 contracts for persistent bounded processing batches."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    model_validator,
)

from vietchronicle.batch import ids

SCHEMA_VERSION = "1.0"
WORKFLOW_EXTRACTOR_NAME = "vietchronicle-persistent-batch"
WORKFLOW_EXTRACTOR_VERSION = "1.0.0"
NonEmptyString = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class ContentType(StrEnum):
    """Minimum source-content taxonomy required by the extraction contract."""

    CHRONICLE_NARRATIVE = "chronicle_narrative"
    HISTORIAN_COMMENTARY = "historian_commentary"
    EDITORIAL_NOTE = "editorial_note"
    FOOTNOTE = "footnote"
    HEADING = "heading"
    RULER_BIOGRAPHY = "ruler_biography"
    TEMPORAL_HEADING = "temporal_heading"
    UNKNOWN = "unknown"


class ReviewStatus(StrEnum):
    """Human-review disposition for extracted knowledge records."""

    VALIDATED = "VALIDATED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"


class IssueSeverity(StrEnum):
    """Validation issue severity."""

    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"


class OpenSpanStatus(StrEnum):
    """Lifecycle state of a cross-batch source span."""

    OPEN = "OPEN"
    RESOLVED = "RESOLVED"


class StrictModel(BaseModel):
    """Base class that rejects unknown fields and validates assignment."""

    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
        validate_default=True,
        use_enum_values=True,
        frozen=True,
    )


class ProvenanceModel(StrictModel):
    """Common immutable-source provenance required on workflow records."""

    schema_version: Literal["1.0"] = SCHEMA_VERSION
    document_id: NonEmptyString
    document_version_id: NonEmptyString
    source_sha256: Sha256
    extractor_name: NonEmptyString = WORKFLOW_EXTRACTOR_NAME
    extractor_version: NonEmptyString = WORKFLOW_EXTRACTOR_VERSION


class SourceSpan(ProvenanceModel):
    """Page-local raw evidence; cross-page evidence uses multiple spans."""

    span_id: NonEmptyString
    page_number: int = Field(ge=1)
    start_char: int = Field(ge=0)
    end_char: int = Field(ge=0)
    raw_text: str
    normalized_text: str
    source_type: ContentType = ContentType.UNKNOWN

    @model_validator(mode="after")
    def validate_span(self) -> SourceSpan:
        """Validate locator bounds and deterministic identity."""

        if self.end_char <= self.start_char:
            raise ValueError("evidence SourceSpan must have positive length")
        if self.end_char - self.start_char != len(self.raw_text):
            raise ValueError("SourceSpan character range must equal raw_text length")
        expected = ids.source_span_id(
            self.document_version_id,
            self.page_number,
            self.start_char,
            self.end_char,
            self.raw_text,
        )
        if self.span_id != expected:
            raise ValueError(f"non-deterministic span_id; expected {expected}")
        return self


class EvidenceRecord(ProvenanceModel):
    """Record carrying embedded SourceSpan evidence plus immutable provenance."""

    evidence: list[SourceSpan] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_evidence_provenance(self) -> EvidenceRecord:
        """Reject evidence from another document version or source hash."""

        for span in self.evidence:
            if (
                span.document_id != self.document_id
                or span.document_version_id != self.document_version_id
                or span.source_sha256 != self.source_sha256
            ):
                raise ValueError("evidence SourceSpan provenance mismatch")
        return self


class PagePayload(ProvenanceModel):
    """One extracted PDF page with distinct raw and normalized text."""

    page_id: NonEmptyString
    page_number: int = Field(ge=1)
    raw_text: str
    normalized_text: str
    source_spans: list[SourceSpan] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def validate_page(self) -> PagePayload:
        """Validate deterministic page ID and page-local source spans."""

        expected = ids.page_id(self.document_version_id, self.page_number)
        if self.page_id != expected:
            raise ValueError(f"non-deterministic page_id; expected {expected}")
        for span in self.source_spans:
            if (
                span.document_id != self.document_id
                or span.document_version_id != self.document_version_id
                or span.source_sha256 != self.source_sha256
            ):
                raise ValueError("page SourceSpan provenance mismatch")
            if span.page_number != self.page_number:
                raise ValueError("page payload contains a non-local SourceSpan")
            if span.end_char > len(self.raw_text):
                raise ValueError("SourceSpan exceeds page raw_text")
            if self.raw_text[span.start_char : span.end_char] != span.raw_text:
                raise ValueError("SourceSpan raw_text does not match its page locator")
        if self.raw_text and not self.source_spans:
            raise ValueError("non-empty page must include SourceSpan provenance")
        if not self.raw_text and "empty_text_page" not in self.warnings:
            raise ValueError("empty page must carry empty_text_page warning")
        return self


class OpenSpan(EvidenceRecord):
    """Incomplete content that must survive into a later batch."""

    open_span_id: NonEmptyString
    span_kind: ContentType
    start_page: int = Field(ge=1)
    last_seen_page: int = Field(ge=1)
    continuation_expected_page: int = Field(ge=1)
    raw_fragment: str
    status: OpenSpanStatus = OpenSpanStatus.OPEN
    originating_batch_id: NonEmptyString
    resolved_by_batch_id: str | None = None

    @model_validator(mode="after")
    def validate_open_span(self) -> OpenSpan:
        """Validate evidence order, lifecycle fields, and deterministic ID."""

        if not self.evidence:
            raise ValueError("OpenSpan requires SourceSpan evidence")
        locators = [
            (span.page_number, span.start_char, span.end_char, span.span_id)
            for span in self.evidence
        ]
        if locators != sorted(locators) or len(set(locators)) != len(locators):
            raise ValueError("OpenSpan evidence must be unique and canonically ordered")
        if self.last_seen_page < self.start_page:
            raise ValueError("last_seen_page must be >= start_page")
        if self.start_page != min(span.page_number for span in self.evidence):
            raise ValueError("start_page must equal first evidence page")
        if self.last_seen_page != max(span.page_number for span in self.evidence):
            raise ValueError("last_seen_page must equal last evidence page")
        if self.continuation_expected_page <= self.last_seen_page:
            raise ValueError("continuation_expected_page must follow last_seen_page")
        if self.raw_fragment and not any(
            self.raw_fragment in span.raw_text for span in self.evidence
        ):
            raise ValueError("OpenSpan raw_fragment is absent from raw evidence")
        evidence_ids = [span.span_id for span in self.evidence]
        expected = ids.open_span_id(
            self.document_version_id,
            self.start_page,
            evidence_ids,
            str(self.span_kind),
        )
        if self.open_span_id != expected:
            raise ValueError(f"non-deterministic open_span_id; expected {expected}")
        if self.status == OpenSpanStatus.OPEN and self.resolved_by_batch_id is not None:
            raise ValueError("OPEN span cannot have resolved_by_batch_id")
        if self.status == OpenSpanStatus.RESOLVED and not self.resolved_by_batch_id:
            raise ValueError("RESOLVED span requires resolved_by_batch_id")
        return self


class ProcessingContext(EvidenceRecord):
    """Compact projection needed to continue the immediately following batch."""

    context_id: NonEmptyString
    current_section: str | None = None
    current_volume: str | None = None
    current_chronicle: str | None = None
    current_dynasty: str | None = None
    current_ruler: str | None = None
    current_regnal_era: str | None = None
    last_completed_page: int = Field(default=0, ge=0)
    next_page: int = Field(default=1, ge=1)
    last_fact_id: str | None = None
    active_entities: list[str] = Field(default_factory=list, max_length=50)
    open_spans: list[OpenSpan] = Field(default_factory=list, max_length=50)
    normalization_decisions: list[str] = Field(default_factory=list, max_length=50)
    review_notes: list[str] = Field(default_factory=list, max_length=20)
    updated_at: AwareDatetime

    @model_validator(mode="after")
    def validate_context(self) -> ProcessingContext:
        """Validate singleton ID, bounded context, and next-page relation."""

        expected = ids.processing_context_id(self.document_version_id)
        if self.context_id != expected:
            raise ValueError(f"non-deterministic context_id; expected {expected}")
        if self.next_page != self.last_completed_page + 1:
            raise ValueError("next_page must follow last_completed_page")
        if any(span.status != OpenSpanStatus.OPEN for span in self.open_spans):
            raise ValueError("current context may contain only OPEN spans")
        return self


class HierarchyState(EvidenceRecord):
    """Structural location carried between batches."""

    hierarchy_state_id: NonEmptyString
    hierarchy_node_id: str | None = None
    current_section: str | None = None
    current_volume: str | None = None
    current_chronicle: str | None = None
    current_dynasty: str | None = None
    current_ruler: str | None = None
    current_regnal_era: str | None = None

    @model_validator(mode="after")
    def validate_hierarchy_id(self) -> HierarchyState:
        """Validate deterministic structural-state identity."""

        expected = ids.hierarchy_state_id(
            self.document_version_id,
            [
                self.hierarchy_node_id,
                self.current_section,
                self.current_volume,
                self.current_chronicle,
                self.current_dynasty,
                self.current_ruler,
                self.current_regnal_era,
            ],
            [span.span_id for span in self.evidence],
        )
        if self.hierarchy_state_id != expected:
            raise ValueError(
                f"non-deterministic hierarchy_state_id; expected {expected}"
            )
        return self


class EntityMention(EvidenceRecord):
    """A source-grounded mention without forced entity resolution."""

    entity_mention_id: NonEmptyString
    surface_text: NonEmptyString
    entity_type: NonEmptyString
    canonical_entity_id: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    review_status: ReviewStatus = ReviewStatus.VALIDATED

    @model_validator(mode="after")
    def validate_entity_mention(self) -> EntityMention:
        """Require evidence, literal surface text, and deterministic ID."""

        if not self.evidence:
            raise ValueError("EntityMention requires SourceSpan evidence")
        if not any(self.surface_text in span.raw_text for span in self.evidence):
            raise ValueError("entity surface_text is absent from raw evidence")
        expected = ids.entity_mention_id(
            self.document_version_id,
            [span.span_id for span in self.evidence],
            self.surface_text,
            self.entity_type,
        )
        if self.entity_mention_id != expected:
            raise ValueError(
                f"non-deterministic entity_mention_id; expected {expected}"
            )
        return self


class TemporalExpression(EvidenceRecord):
    """A literal temporal expression and optional conservative normalization."""

    temporal_expression_id: NonEmptyString
    surface_text: NonEmptyString
    normalized_value: str | None = None
    calendar: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    review_status: ReviewStatus = ReviewStatus.VALIDATED

    @model_validator(mode="after")
    def validate_temporal_expression(self) -> TemporalExpression:
        """Require literal evidence and deterministic ID."""

        if not self.evidence:
            raise ValueError("TemporalExpression requires SourceSpan evidence")
        if not any(self.surface_text in span.raw_text for span in self.evidence):
            raise ValueError("temporal surface_text is absent from raw evidence")
        expected = ids.temporal_expression_id(
            self.document_version_id,
            [span.span_id for span in self.evidence],
            self.surface_text,
        )
        if self.temporal_expression_id != expected:
            raise ValueError(
                f"non-deterministic temporal_expression_id; expected {expected}"
            )
        return self


class EventMention(EvidenceRecord):
    """A non-canonicalized event mention grounded in source spans."""

    event_mention_id: NonEmptyString
    event_type: NonEmptyString
    entity_mention_ids: list[str] = Field(default_factory=list)
    place_mention_ids: list[str] = Field(default_factory=list)
    temporal_expression_ids: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    review_status: ReviewStatus = ReviewStatus.VALIDATED

    @model_validator(mode="after")
    def validate_event_mention(self) -> EventMention:
        """Require evidence and deterministic ID."""

        if not self.evidence:
            raise ValueError("EventMention requires SourceSpan evidence")
        expected = ids.event_mention_id(
            self.document_version_id,
            [span.span_id for span in self.evidence],
            self.event_type,
        )
        if self.event_mention_id != expected:
            raise ValueError(
                f"non-deterministic event_mention_id; expected {expected}"
            )
        return self


class FactUnit(EvidenceRecord):
    """An independently verifiable historical proposition, not raw evidence."""

    fact_id: NonEmptyString
    canonical_claim: NonEmptyString
    evidence_span_ids: list[str] = Field(min_length=1)
    hierarchy_node_id: str | None = None
    hierarchy_context: HierarchyState | None = None
    temporal_expression_ids: list[str] = Field(default_factory=list)
    entity_mention_ids: list[str] = Field(default_factory=list)
    place_mention_ids: list[str] = Field(default_factory=list)
    topic_labels: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    review_status: ReviewStatus
    extraction_method: NonEmptyString

    @model_validator(mode="after")
    def validate_fact(self) -> FactUnit:
        """Require evidence, structural context, and canonical deterministic ID."""

        if not self.evidence:
            raise ValueError("FactUnit requires SourceSpan evidence")
        actual_ids = [span.span_id for span in self.evidence]
        if self.evidence_span_ids != actual_ids:
            raise ValueError("evidence_span_ids must match embedded evidence order")
        locators = [
            (span.page_number, span.start_char, span.end_char, span.span_id)
            for span in self.evidence
        ]
        if locators != sorted(locators):
            raise ValueError("FactUnit evidence must use canonical locator order")
        if self.hierarchy_node_id is None and self.hierarchy_context is None:
            raise ValueError("FactUnit requires hierarchy_node_id or hierarchy_context")
        if self.hierarchy_context is not None and (
            self.hierarchy_context.document_id != self.document_id
            or self.hierarchy_context.document_version_id != self.document_version_id
            or self.hierarchy_context.source_sha256 != self.source_sha256
        ):
            raise ValueError("FactUnit hierarchy_context provenance mismatch")
        expected = ids.fact_id(
            self.document_version_id,
            self.evidence_span_ids,
            self.canonical_claim,
        )
        if self.fact_id != expected:
            raise ValueError(f"non-deterministic fact_id; expected {expected}")
        return self


class ValidationIssue(EvidenceRecord):
    """Machine-readable validation failure or warning."""

    issue_id: NonEmptyString
    batch_id: NonEmptyString
    severity: IssueSeverity
    code: NonEmptyString
    message: NonEmptyString
    blocks_completion: bool = True
    details: dict[str, JsonValue] = Field(default_factory=dict)
    created_at: AwareDatetime

    @model_validator(mode="after")
    def validate_issue_id(self) -> ValidationIssue:
        """Validate deterministic issue identity."""

        expected = ids.issue_id(
            self.document_version_id,
            self.batch_id,
            self.code,
            self.message,
            [span.span_id for span in self.evidence],
        )
        if self.issue_id != expected:
            raise ValueError(f"non-deterministic issue_id; expected {expected}")
        return self


class ReviewItem(EvidenceRecord):
    """A bounded, auditable item requiring human review."""

    review_item_id: NonEmptyString
    batch_id: NonEmptyString
    reason_code: NonEmptyString
    description: NonEmptyString
    record_ids: list[str] = Field(default_factory=list)
    blocking: bool = True
    resolved: bool = False
    created_at: AwareDatetime

    @model_validator(mode="after")
    def validate_review_item_id(self) -> ReviewItem:
        """Validate deterministic review-item identity."""

        expected = ids.review_item_id(
            self.document_version_id,
            self.batch_id,
            self.reason_code,
            self.description,
            [span.span_id for span in self.evidence],
        )
        if self.review_item_id != expected:
            raise ValueError(
                f"non-deterministic review_item_id; expected {expected}"
            )
        return self


class PageRange(StrictModel):
    """A 1-based inclusive target page range."""

    start_page: int = Field(ge=1)
    end_page: int = Field(ge=1)

    @model_validator(mode="after")
    def validate_range(self) -> PageRange:
        """Reject descending ranges."""

        if self.end_page < self.start_page:
            raise ValueError("end_page must be >= start_page")
        return self


class BatchContext(EvidenceRecord):
    """Boundary context and ownership policy frozen into a batch packet."""

    batch_context_id: NonEmptyString
    batch_id: NonEmptyString
    context_before_page_numbers: list[int] = Field(default_factory=list)
    target_page_numbers: list[int] = Field(min_length=1)
    context_after_page_numbers: list[int] = Field(default_factory=list)
    processing_context_id: NonEmptyString
    open_span_ids: list[str] = Field(default_factory=list)
    ownership_rule: Literal["ending_evidence_page"] = "ending_evidence_page"

    @model_validator(mode="after")
    def validate_batch_context(self) -> BatchContext:
        """Validate disjoint page roles and deterministic context identity."""

        before = set(self.context_before_page_numbers)
        target = set(self.target_page_numbers)
        after = set(self.context_after_page_numbers)
        if any(page < 1 for page in before | target | after):
            raise ValueError("all batch-context pages must be 1-based positive")
        if len(before) != len(self.context_before_page_numbers):
            raise ValueError("duplicate context_before page")
        if len(target) != len(self.target_page_numbers):
            raise ValueError("duplicate target page")
        if len(after) != len(self.context_after_page_numbers):
            raise ValueError("duplicate context_after page")
        if before & target or before & after or target & after:
            raise ValueError("context and target page roles must be disjoint")
        snapshot_hash = ids.content_hash(
            {
                "processing_context_id": self.processing_context_id,
                "open_span_ids": self.open_span_ids,
                "before": self.context_before_page_numbers,
                "target": self.target_page_numbers,
                "after": self.context_after_page_numbers,
                "evidence": [span.span_id for span in self.evidence],
            }
        )
        expected = ids.batch_context_id(self.batch_id, snapshot_hash)
        if self.batch_context_id != expected:
            raise ValueError(
                f"non-deterministic batch_context_id; expected {expected}"
            )
        return self


def render_packet_text(
    context_before: list[PagePayload],
    target_pages: list[PagePayload],
    context_after: list[PagePayload],
    *,
    normalized: bool,
) -> str:
    """Render the canonical aggregate packet text from ordered page payloads."""

    sections: list[str] = []
    for role, pages in (
        ("CONTEXT_BEFORE", context_before),
        ("TARGET", target_pages),
        ("CONTEXT_AFTER", context_after),
    ):
        for page in pages:
            page_text = page.normalized_text if normalized else page.raw_text
            sections.append(f"[{role} PAGE {page.page_number}]\n{page_text}")
    return "\n\n".join(sections)


class BatchPacket(EvidenceRecord):
    """Self-contained packet for one Codex worker iteration.

    Normal packets contain five target pages.  The terminal packet may contain
    one to four pages when the immutable source ends before another complete
    five-page window.
    """

    run_id: NonEmptyString
    claim_worker_id: NonEmptyString
    claim_token: NonEmptyString
    claim_attempt: int = Field(ge=1)
    batch_id: NonEmptyString
    target_page_range: PageRange
    context_before: list[PagePayload] = Field(default_factory=list)
    target_pages: list[PagePayload] = Field(min_length=1)
    context_after: list[PagePayload] = Field(default_factory=list)
    raw_text: str
    normalized_text: str
    source_spans: list[SourceSpan] = Field(default_factory=list)
    current_context: ProcessingContext
    open_spans: list[OpenSpan] = Field(default_factory=list)
    batch_context: BatchContext
    extraction_rules: list[str] = Field(min_length=1)
    output_schema: dict[str, JsonValue]
    content_hash: Sha256
    warnings: list[str] = Field(default_factory=list)
    created_at: AwareDatetime

    @model_validator(mode="after")
    def validate_packet(self) -> BatchPacket:
        """Validate page roles, IDs, provenance, and semantic content hash."""

        expected_batch_id = ids.batch_id(
            self.target_page_range.start_page,
            self.target_page_range.end_page,
        )
        if self.batch_id != expected_batch_id:
            raise ValueError(f"non-deterministic batch_id; expected {expected_batch_id}")
        expected_targets = list(
            range(
                self.target_page_range.start_page,
                self.target_page_range.end_page + 1,
            )
        )
        if [page.page_number for page in self.target_pages] != expected_targets:
            raise ValueError("target_pages must exactly cover target_page_range")
        if len(self.target_pages) > 5:
            raise ValueError("a workflow batch cannot contain more than 5 target pages")
        before_numbers = [page.page_number for page in self.context_before]
        after_numbers = [page.page_number for page in self.context_after]
        if before_numbers and before_numbers != list(
            range(before_numbers[0], self.target_page_range.start_page)
        ):
            raise ValueError("context_before must be contiguous and precede target")
        if after_numbers and after_numbers != list(
            range(self.target_page_range.end_page + 1, after_numbers[-1] + 1)
        ):
            raise ValueError("context_after must be contiguous and follow target")
        all_pages = self.context_before + self.target_pages + self.context_after
        if len({page.page_number for page in all_pages}) != len(all_pages):
            raise ValueError("packet page roles contain duplicates")
        nested_records: list[ProvenanceModel] = [
            *all_pages,
            self.current_context,
            self.batch_context,
            *self.open_spans,
        ]
        for record in nested_records:
            if (
                record.document_id != self.document_id
                or record.document_version_id != self.document_version_id
                or record.source_sha256 != self.source_sha256
            ):
                raise ValueError("BatchPacket contains mismatched nested provenance")
        if self.batch_context.batch_id != self.batch_id:
            raise ValueError("batch_context belongs to another batch")
        if self.batch_context.processing_context_id != self.current_context.context_id:
            raise ValueError("batch_context processing_context_id mismatch")
        all_spans = [span for page in all_pages for span in page.source_spans]
        if self.source_spans != all_spans:
            raise ValueError(
                "source_spans must exactly match ordered packet page spans"
            )
        if self.evidence != all_spans:
            raise ValueError(
                "packet evidence must exactly contain every ordered SourceSpan"
            )
        if self.batch_context.evidence != all_spans:
            raise ValueError(
                "batch_context evidence must exactly match packet page spans"
            )
        if self.open_spans != self.current_context.open_spans:
            raise ValueError(
                "packet open_spans must equal current-context open spans exactly"
            )
        if self.batch_context.open_span_ids != [
            span.open_span_id for span in self.open_spans
        ]:
            raise ValueError("batch_context open_span_ids mismatch")
        if self.batch_context.context_before_page_numbers != before_numbers:
            raise ValueError("batch_context context_before pages mismatch")
        if self.batch_context.target_page_numbers != expected_targets:
            raise ValueError("batch_context target pages mismatch")
        if self.batch_context.context_after_page_numbers != after_numbers:
            raise ValueError("batch_context context_after pages mismatch")
        expected_raw_text = render_packet_text(
            self.context_before,
            self.target_pages,
            self.context_after,
            normalized=False,
        )
        if self.raw_text != expected_raw_text:
            raise ValueError(
                "raw_text must exactly match canonical ordered packet page text"
            )
        expected_normalized_text = render_packet_text(
            self.context_before,
            self.target_pages,
            self.context_after,
            normalized=True,
        )
        if self.normalized_text != expected_normalized_text:
            raise ValueError(
                "normalized_text must exactly match canonical ordered packet page text"
            )
        if not self.output_schema:
            raise ValueError("output_schema must not be empty")
        expected_output_schema = BatchOutput.model_json_schema(mode="validation")
        if self.output_schema != expected_output_schema:
            raise ValueError("output_schema is stale or differs from current BatchOutput")
        expected_hash = ids.packet_hash(self.model_dump(mode="json"))
        if self.content_hash != expected_hash:
            raise ValueError(f"packet content_hash mismatch; expected {expected_hash}")
        return self


class BatchOutput(EvidenceRecord):
    """Validated knowledge output staged by a Codex worker for one batch."""

    run_id: NonEmptyString
    claim_worker_id: NonEmptyString
    claim_token: NonEmptyString
    claim_attempt: int = Field(ge=1)
    output_id: NonEmptyString
    batch_id: NonEmptyString
    packet_content_hash: Sha256
    batch_context_id: NonEmptyString
    input_context_id: NonEmptyString
    target_page_range: PageRange
    hierarchy_state: HierarchyState
    facts: list[FactUnit] = Field(default_factory=list)
    entity_mentions: list[EntityMention] = Field(default_factory=list)
    temporal_expressions: list[TemporalExpression] = Field(default_factory=list)
    event_mentions: list[EventMention] = Field(default_factory=list)
    open_spans: list[OpenSpan] = Field(default_factory=list)
    resolved_open_span_ids: list[str] = Field(default_factory=list)
    resolved_open_span_fact_ids: dict[str, list[str]] = Field(default_factory=dict)
    validation_issues: list[ValidationIssue] = Field(default_factory=list)
    review_items: list[ReviewItem] = Field(default_factory=list)
    next_context: ProcessingContext
    review_required: bool = False
    created_at: AwareDatetime

    @model_validator(mode="after")
    def validate_output(self) -> BatchOutput:
        """Validate deterministic ID, internal provenance, and review signal."""

        expected_batch_id = ids.batch_id(
            self.target_page_range.start_page,
            self.target_page_range.end_page,
        )
        if self.batch_id != expected_batch_id:
            raise ValueError(f"batch_id mismatch; expected {expected_batch_id}")
        expected_output_id = ids.batch_output_id(self.batch_id)
        if self.output_id != expected_output_id:
            raise ValueError(f"non-deterministic output_id; expected {expected_output_id}")
        if self.next_context.last_completed_page != self.target_page_range.end_page:
            raise ValueError("next_context last_completed_page must equal target end page")
        if self.next_context.next_page != self.target_page_range.end_page + 1:
            raise ValueError("next_context next_page must follow target range")
        records: list[EvidenceRecord] = [
            self.hierarchy_state,
            *self.facts,
            *self.entity_mentions,
            *self.temporal_expressions,
            *self.event_mentions,
            *self.open_spans,
            *self.validation_issues,
            *self.review_items,
            self.next_context,
        ]
        for record in records:
            if (
                record.document_id != self.document_id
                or record.document_version_id != self.document_version_id
                or record.source_sha256 != self.source_sha256
            ):
                raise ValueError("BatchOutput contains mismatched record provenance")
        output_record_ids = [
            *[fact.fact_id for fact in self.facts],
            *[
                mention.entity_mention_id
                for mention in self.entity_mentions
            ],
            *[
                expression.temporal_expression_id
                for expression in self.temporal_expressions
            ],
            *[
                mention.event_mention_id
                for mention in self.event_mentions
            ],
        ]
        if len(output_record_ids) != len(set(output_record_ids)):
            raise ValueError("duplicate deterministic record ID in BatchOutput")
        if any(issue.batch_id != self.batch_id for issue in self.validation_issues):
            raise ValueError("ValidationIssue belongs to another batch")
        if any(item.batch_id != self.batch_id for item in self.review_items):
            raise ValueError("ReviewItem belongs to another batch")
        if any(item.resolved for item in self.review_items):
            raise ValueError(
                "worker output cannot pre-resolve ReviewItem; use authoritative state"
            )
        open_ids = [span.open_span_id for span in self.open_spans]
        if len(open_ids) != len(set(open_ids)):
            raise ValueError("duplicate OpenSpan in BatchOutput")
        if set(open_ids) & set(self.resolved_open_span_ids):
            raise ValueError("OpenSpan cannot be both open and resolved")
        if set(self.resolved_open_span_fact_ids) != set(self.resolved_open_span_ids):
            raise ValueError(
                "resolved_open_span_fact_ids keys must equal resolved_open_span_ids"
            )
        fact_ids = {fact.fact_id for fact in self.facts}
        for open_span_id, resolving_fact_ids in self.resolved_open_span_fact_ids.items():
            if not resolving_fact_ids or len(resolving_fact_ids) != len(
                set(resolving_fact_ids)
            ):
                raise ValueError(
                    f"resolved OpenSpan {open_span_id} requires unique resolving Fact IDs"
                )
            if not set(resolving_fact_ids).issubset(fact_ids):
                raise ValueError(
                    f"resolved OpenSpan {open_span_id} references unknown FactUnit"
                )
        if self.next_context.open_spans != self.open_spans:
            raise ValueError(
                "next_context must preserve every output OpenSpan without payload changes"
            )
        if self.facts and self.next_context.last_fact_id != self.facts[-1].fact_id:
            raise ValueError("next_context last_fact_id must equal final emitted fact")
        structural_pairs = (
            (self.hierarchy_state.current_section, self.next_context.current_section),
            (self.hierarchy_state.current_volume, self.next_context.current_volume),
            (self.hierarchy_state.current_chronicle, self.next_context.current_chronicle),
            (self.hierarchy_state.current_dynasty, self.next_context.current_dynasty),
            (self.hierarchy_state.current_ruler, self.next_context.current_ruler),
            (self.hierarchy_state.current_regnal_era, self.next_context.current_regnal_era),
        )
        if any(left != right for left, right in structural_pairs):
            raise ValueError("next_context structural fields mismatch hierarchy_state")
        reviewable_records = [
            *self.facts,
            *self.entity_mentions,
            *self.temporal_expressions,
            *self.event_mentions,
        ]
        derived_review = (
            any(
                record.review_status == ReviewStatus.REVIEW_REQUIRED
                for record in reviewable_records
            )
            or any(
                issue.blocks_completion for issue in self.validation_issues
            )
            or any(item.blocking and not item.resolved for item in self.review_items)
        )
        if self.review_required != derived_review:
            raise ValueError("review_required must reflect facts and blocking review items")
        blocking_review_items = [
            item for item in self.review_items if item.blocking and not item.resolved
        ]
        if self.review_required and not blocking_review_items:
            raise ValueError(
                "review_required output must include an unresolved blocking ReviewItem"
            )
        return self


def utc_now() -> datetime:
    """Return an aware UTC timestamp without relying on local timezone state."""

    from datetime import UTC

    return datetime.now(UTC)
