"""Strict domain schemas aligned with SYSTEM_DESIGN v2."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vietchronicle.core.enums import (
    CanonicalizationStatus,
    ClaimStatus,
    CoverageStatus,
    EntityType,
    EventType,
    MentionRole,
    QueryMode,
    RetrieverType,
    SourceType,
)


class StrictBaseModel(BaseModel):
    """Base schema: strict, serializable, no undeclared fields."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True, use_enum_values=True)


class BBox(StrictBaseModel):
    x0: float
    y0: float
    x1: float
    y1: float


class Document(StrictBaseModel):
    document_id: str
    title: str
    path: str
    checksum: str
    edition: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class Page(StrictBaseModel):
    page_id: str
    document_id: str
    page_number: int = Field(ge=1)
    raw_text: str = ""
    normalized_text: str = ""
    width: float | None = None
    height: float | None = None


class WordBox(StrictBaseModel):
    word_id: str
    document_id: str
    page_number: int = Field(ge=1)
    text: str
    bbox: BBox
    block_id: str | None = None
    line_id: str | None = None


class HierarchyNode(StrictBaseModel):
    hierarchy_node_id: str
    document_id: str
    title: str
    level: int = Field(ge=0)
    parent_id: str | None = None
    path: list[str] = Field(default_factory=list)
    dynasty_entity_id: str | None = None
    ruler_entity_id: str | None = None
    year_start: int | None = None
    year_end: int | None = None


class SourceSpan(StrictBaseModel):
    span_id: str
    document_id: str
    page_start: int = Field(ge=1)
    page_end: int = Field(ge=1)
    folio_start: str | None = None
    folio_end: str | None = None
    raw_text: str
    normalized_text: str
    search_text: str
    word_ids: list[str] = Field(default_factory=list)
    source_type: SourceType = SourceType.HISTORICAL_NARRATIVE
    speaker: str | None = None
    hierarchy_node_id: str | None = None

    @model_validator(mode="after")
    def _valid_pages(self) -> "SourceSpan":
        if self.page_end < self.page_start:
            raise ValueError("page_end must be >= page_start")
        return self


class EntityAlias(StrictBaseModel):
    alias: str
    language: str | None = None
    source_span_id: str | None = None


class Entity(StrictBaseModel):
    entity_id: str
    name: str
    entity_type: EntityType = EntityType.UNKNOWN
    aliases: list[str] = Field(default_factory=list)
    dynasty: str | None = None
    properties: dict[str, Any] = Field(default_factory=dict)
    fact_ids: list[str] = Field(default_factory=list)


class EntityMention(StrictBaseModel):
    entity_mention_id: str
    source_span_id: str
    surface_text: str
    entity_id: str | None = None
    entity_type: EntityType = EntityType.UNKNOWN
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class TemporalRecord(StrictBaseModel):
    temporal_record_id: str
    source_span_id: str
    text: str
    year_start: int | None = None
    year_end: int | None = None
    dynasty_entity_id: str | None = None
    ruler_entity_id: str | None = None
    can_chi: str | None = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class EventMention(StrictBaseModel):
    event_mention_id: str
    source_span_ids: list[str]
    event_type: EventType = EventType.OTHER
    participant_entity_ids: list[str] = Field(default_factory=list)
    place_entity_ids: list[str] = Field(default_factory=list)
    temporal_record_ids: list[str] = Field(default_factory=list)
    mention_role: MentionRole = MentionRole.PRIMARY_ACCOUNT
    canonical_event_id: str | None = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class CanonicalEvent(StrictBaseModel):
    event_id: str
    title: str
    event_type: EventType = EventType.OTHER
    year_start: int | None = None
    year_end: int | None = None
    dynasty_entity_id: str | None = None
    ruler_entity_id: str | None = None
    participant_entity_ids: list[str] = Field(default_factory=list)
    place_entity_ids: list[str] = Field(default_factory=list)
    primary_mention_id: str | None = None
    mention_ids: list[str] = Field(default_factory=list)
    source_span_ids: list[str] = Field(default_factory=list)
    canonicalization_status: CanonicalizationStatus = CanonicalizationStatus.CANDIDATE


class FactUnit(StrictBaseModel):
    fact_id: str
    claim: str | None = None
    summary: str | None = None
    source_span_ids: list[str] = Field(default_factory=list)
    canonical_event_id: str | None = None
    entity_ids: list[str] = Field(default_factory=list)
    relation_ids: list[str] = Field(default_factory=list)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)

    # Legacy migration fields.
    section_id: str | None = None
    time_text: str | None = None
    year_ce: int | None = None
    dynasty: str | None = None
    emperor: str | None = None
    entities: list[str] = Field(default_factory=list)
    evidence_quote: str | None = None
    event_type: str | None = None


class Relation(StrictBaseModel):
    relation_id: str | None = None
    subject_id: str
    predicate: str
    object_id: str
    fact_id: str | None = None
    source_span_ids: list[str] = Field(default_factory=list)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class NodeManifest(StrictBaseModel):
    manifest_id: str
    hierarchy_node_id: str
    summary: str
    entity_ids: list[str] = Field(default_factory=list)
    year_range: tuple[int | None, int | None] | None = None
    event_types: list[EventType] = Field(default_factory=list)
    source_span_ids: list[str] = Field(default_factory=list)
    prompt_version: str
    embedding_model: str | None = None


class RetrievalPlan(StrictBaseModel):
    query_id: str
    query: str
    query_mode: QueryMode
    query_type: str | None = None
    resolved_entity_ids: list[str] = Field(default_factory=list)
    year_filters: tuple[int | None, int | None] | None = None
    dynasty_entity_ids: list[str] = Field(default_factory=list)
    ruler_entity_ids: list[str] = Field(default_factory=list)
    event_types: list[EventType] = Field(default_factory=list)
    source_types: list[SourceType] = Field(default_factory=list)
    retrievers: list[RetrieverType] = Field(default_factory=list)
    hard_filters: dict[str, Any] = Field(default_factory=dict)
    require_sufficiency_check: bool = True
    require_coverage_check: bool = False


class RetrievalCandidate(StrictBaseModel):
    candidate_id: str
    source_span_id: str | None = None
    event_id: str | None = None
    retriever: RetrieverType
    rank: int = Field(ge=1)
    score: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class SufficiencyReport(StrictBaseModel):
    sufficient: bool
    reasons: list[str] = Field(default_factory=list)
    entity_coverage: float | None = Field(default=None, ge=0.0, le=1.0)
    temporal_consistency: bool | None = None
    citation_available: bool = False


class CoverageReport(StrictBaseModel):
    status: CoverageStatus
    aliases_checked: int = Field(default=0, ge=0)
    occurrences_checked: int = Field(default=0, ge=0)
    candidate_mentions: int = Field(default=0, ge=0)
    canonical_events: int = Field(default=0, ge=0)
    unresolved_mentions: int = Field(default=0, ge=0)
    limitations: list[str] = Field(default_factory=list)


class EvidenceBundle(StrictBaseModel):
    query_id: str
    query_mode: QueryMode
    source_span_ids: list[str] = Field(default_factory=list)
    fact_unit_ids: list[str] = Field(default_factory=list)
    canonical_event_ids: list[str] = Field(default_factory=list)
    sufficiency_report: SufficiencyReport | None = None
    coverage_report: CoverageReport | None = None


class Claim(StrictBaseModel):
    claim_id: str
    text: str
    source_span_ids: list[str]
    status: ClaimStatus | None = None


class Citation(StrictBaseModel):
    citation_id: str
    source_span_id: str
    document_id: str
    page_start: int = Field(ge=1)
    page_end: int = Field(ge=1)
    quote: str


class Answer(StrictBaseModel):
    query_id: str
    query_mode: QueryMode
    answer: str
    claims: list[Claim] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    coverage_report: CoverageReport | None = None
    abstained: bool = False
    limitations: list[str] = Field(default_factory=list)


# Backward-compatible legacy schemas.
class ParsedPage(StrictBaseModel):
    page_number: int = Field(ge=1)
    markdown: str
    char_count: int = Field(ge=0)
    has_table: bool = False
    has_image: bool = False


class Section(StrictBaseModel):
    section_id: str
    title: str
    volume: str = ""
    hierarchy: list[str] = Field(default_factory=list)
    clean_text: str
    char_count: int = Field(ge=0)
    page_range: tuple[int, int]
    is_duplicate: bool = False


Manifest = NodeManifest
