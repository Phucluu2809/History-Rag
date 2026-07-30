"""Canonical, evidence-first historical knowledge contracts.

The data layer stores source-grounded mentions and propositions.  Query-time
EvidenceBundles, embeddings, retrieval scores, and generated answers are
intentionally excluded from these canonical records.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import PurePosixPath
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from vietchronicle.batch import ids
from vietchronicle.batch.models import (
    EvidenceRecord,
    EventMention,
    FactUnit,
    ReviewStatus,
    SourceSpan,
)
from vietchronicle.ingest.contracts import Sha256, SourceContractModel


NonEmptyString = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def _canonical_evidence(record: EvidenceRecord) -> list[tuple[int, int, int, str]]:
    """Return and validate canonical page-local evidence locator order."""

    if not record.evidence:
        raise ValueError(f"{type(record).__name__} requires SourceSpan evidence")
    locators = [
        (span.page_number, span.start_char, span.end_char, span.span_id)
        for span in record.evidence
    ]
    if locators != sorted(locators) or len(set(locators)) != len(locators):
        raise ValueError("evidence must be unique and canonically ordered")
    return locators


class HierarchyNodeType(StrEnum):
    """Structural levels represented without a brittle integer-only contract."""

    DOCUMENT = "document"
    PART = "part"
    VOLUME = "volume"
    CHRONICLE = "chronicle"
    DYNASTY = "dynasty"
    RULER = "ruler"
    REGNAL_ERA = "regnal_era"
    YEAR = "year"
    SECTION = "section"


class ResolutionStatus(StrEnum):
    """Conservative canonicalization disposition."""

    CANDIDATE = "CANDIDATE"
    VALIDATED = "VALIDATED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    REJECTED = "REJECTED"


class MentionRole(StrEnum):
    """Narrative role of one source-grounded event mention."""

    PRIMARY_ACCOUNT = "primary_account"
    HISTORIAN_COMMENTARY = "historian_commentary"
    LATER_REFERENCE = "later_reference"
    EDITORIAL_NOTE = "editorial_note"
    FOOTNOTE = "footnote"


class TemporalCertainty(StrEnum):
    """Certainty of a derived temporal normalization."""

    EXACT = "EXACT"
    APPROXIMATE = "APPROXIMATE"
    AMBIGUOUS = "AMBIGUOUS"
    UNKNOWN = "UNKNOWN"


class HierarchyNode(EvidenceRecord):
    """Source-grounded structural node, separate from its optional manifest."""

    hierarchy_node_id: NonEmptyString
    node_type: HierarchyNodeType
    parent_node_id: str | None = None
    title_raw: NonEmptyString
    title_normalized: NonEmptyString
    page_start: int = Field(ge=1)
    page_end: int | None = Field(default=None, ge=1)
    closed: bool = False
    temporal_expression_ids: list[str] = Field(default_factory=list)
    main_entity_ids: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    review_status: ReviewStatus = ReviewStatus.VALIDATED

    @model_validator(mode="after")
    def validate_node(self) -> HierarchyNode:
        locators = _canonical_evidence(self)
        if self.page_start > locators[0][0]:
            raise ValueError("HierarchyNode page_start cannot follow its title evidence")
        if self.page_end is not None and self.page_end < self.page_start:
            raise ValueError("HierarchyNode page_end must not precede page_start")
        if self.closed and self.page_end is None:
            raise ValueError("closed HierarchyNode requires page_end")
        if not self.closed and self.page_end is not None:
            raise ValueError("open HierarchyNode cannot set page_end")
        if not any(self.title_raw in span.raw_text for span in self.evidence):
            raise ValueError("HierarchyNode title_raw is absent from source evidence")
        for field_name in ("temporal_expression_ids", "main_entity_ids"):
            values = getattr(self, field_name)
            if len(set(values)) != len(values):
                raise ValueError(f"{field_name} must be unique")
        expected = ids.deterministic_id(
            "hierarchy-node",
            [
                self.document_version_id,
                self.parent_node_id,
                str(self.node_type),
                self.title_raw,
                self.evidence[0].span_id,
            ],
        )
        if self.hierarchy_node_id != expected:
            raise ValueError(
                f"non-deterministic hierarchy_node_id; expected {expected}"
            )
        return self


class Entity(EvidenceRecord):
    """Canonical entity resolved from one or more literal mentions."""

    entity_id: NonEmptyString
    canonical_name: NonEmptyString
    entity_type: NonEmptyString
    alias_mention_ids: list[str] = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)
    resolution_status: ResolutionStatus
    review_status: ReviewStatus

    @model_validator(mode="after")
    def validate_entity(self) -> Entity:
        _canonical_evidence(self)
        if len(set(self.alias_mention_ids)) != len(self.alias_mention_ids):
            raise ValueError("Entity alias_mention_ids must be unique")
        if self.resolution_status == ResolutionStatus.REVIEW_REQUIRED:
            if self.review_status != ReviewStatus.REVIEW_REQUIRED:
                raise ValueError("review-required entity resolution requires review")
        expected = ids.deterministic_id(
            "entity",
            [
                self.document_version_id,
                self.entity_type,
                self.canonical_name,
                self.evidence[0].span_id,
            ],
        )
        if self.entity_id != expected:
            raise ValueError(f"non-deterministic entity_id; expected {expected}")
        return self


class EntityAlias(EvidenceRecord):
    """Literal alias mapping that never overwrites the source surface form."""

    entity_alias_id: NonEmptyString
    entity_id: NonEmptyString
    surface_form: NonEmptyString
    entity_mention_ids: list[str] = Field(min_length=1)
    language: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    resolution_status: ResolutionStatus
    review_status: ReviewStatus

    @model_validator(mode="after")
    def validate_alias(self) -> EntityAlias:
        _canonical_evidence(self)
        if len(set(self.entity_mention_ids)) != len(self.entity_mention_ids):
            raise ValueError("EntityAlias entity_mention_ids must be unique")
        if not any(self.surface_form in span.raw_text for span in self.evidence):
            raise ValueError("EntityAlias surface_form is absent from evidence")
        if self.resolution_status == ResolutionStatus.REVIEW_REQUIRED:
            if self.review_status != ReviewStatus.REVIEW_REQUIRED:
                raise ValueError("review-required alias resolution requires review")
        expected = ids.deterministic_id(
            "entity-alias",
            [
                self.document_version_id,
                self.entity_id,
                self.surface_form,
                self.entity_mention_ids,
            ],
        )
        if self.entity_alias_id != expected:
            raise ValueError(
                f"non-deterministic entity_alias_id; expected {expected}"
            )
        return self


class ClassifiedEventMention(EventMention):
    """EventMention with an explicit source-role classification."""

    mention_role: MentionRole

    @model_validator(mode="after")
    def validate_mention_role(self) -> ClassifiedEventMention:
        if self.mention_role == MentionRole.HISTORIAN_COMMENTARY:
            if not any(
                span.source_type == "historian_commentary" for span in self.evidence
            ):
                raise ValueError(
                    "historian-commentary EventMention requires commentary evidence"
                )
        return self


class TemporalRecord(EvidenceRecord):
    """Conservative normalized time with literal-expression linkage."""

    temporal_record_id: NonEmptyString
    temporal_expression_ids: list[str] = Field(min_length=1)
    year_start: int | None = None
    year_end: int | None = None
    candidate_years: list[int] = Field(default_factory=list)
    can_chi: str | None = None
    reign_title: str | None = None
    regnal_year: int | None = Field(default=None, ge=1)
    season: str | None = None
    lunar_month: int | None = Field(default=None, ge=1, le=12)
    lunar_day: int | None = Field(default=None, ge=1, le=30)
    certainty: TemporalCertainty
    derivation_notes: list[str] = Field(default_factory=list, max_length=20)
    confidence: float = Field(ge=0.0, le=1.0)
    review_status: ReviewStatus

    @model_validator(mode="after")
    def validate_temporal_record(self) -> TemporalRecord:
        _canonical_evidence(self)
        if len(set(self.temporal_expression_ids)) != len(self.temporal_expression_ids):
            raise ValueError("temporal_expression_ids must be unique")
        if self.year_start is not None and self.year_end is not None:
            if self.year_end < self.year_start:
                raise ValueError("year_end must not precede year_start")
        if len(set(self.candidate_years)) != len(self.candidate_years):
            raise ValueError("candidate_years must be unique")
        if self.certainty == TemporalCertainty.EXACT:
            if self.year_start is None or self.candidate_years:
                raise ValueError("EXACT temporal record requires a year and no candidates")
        if self.certainty == TemporalCertainty.AMBIGUOUS:
            if len(self.candidate_years) < 2:
                raise ValueError("AMBIGUOUS temporal record requires multiple candidates")
            if self.review_status != ReviewStatus.REVIEW_REQUIRED:
                raise ValueError("AMBIGUOUS temporal record requires human review")
        expected = ids.deterministic_id(
            "temporal-record",
            [
                self.document_version_id,
                self.temporal_expression_ids,
                self.year_start,
                self.year_end,
                self.candidate_years,
                self.can_chi,
                self.reign_title,
                self.regnal_year,
                str(self.certainty),
            ],
        )
        if self.temporal_record_id != expected:
            raise ValueError(
                f"non-deterministic temporal_record_id; expected {expected}"
            )
        return self


class CanonicalEvent(EvidenceRecord):
    """Reviewed event cluster built from EventMentions, never an AnswerUnit."""

    event_id: NonEmptyString
    event_type: NonEmptyString
    title: str | None = None
    primary_event_mention_id: NonEmptyString
    event_mention_ids: list[str] = Field(min_length=1)
    fact_ids: list[str] = Field(default_factory=list)
    participant_entity_ids: list[str] = Field(default_factory=list)
    place_entity_ids: list[str] = Field(default_factory=list)
    temporal_record_ids: list[str] = Field(default_factory=list)
    resolution_status: ResolutionStatus
    confidence: float = Field(ge=0.0, le=1.0)
    review_status: ReviewStatus

    @model_validator(mode="after")
    def validate_event(self) -> CanonicalEvent:
        _canonical_evidence(self)
        if self.primary_event_mention_id not in self.event_mention_ids:
            raise ValueError("primary EventMention must belong to CanonicalEvent")
        for field_name in (
            "event_mention_ids",
            "fact_ids",
            "participant_entity_ids",
            "place_entity_ids",
            "temporal_record_ids",
        ):
            values = getattr(self, field_name)
            if len(set(values)) != len(values):
                raise ValueError(f"{field_name} must be unique")
        if self.resolution_status == ResolutionStatus.REVIEW_REQUIRED:
            if self.review_status != ReviewStatus.REVIEW_REQUIRED:
                raise ValueError("review-required event cluster requires human review")
        expected = ids.deterministic_id(
            "canonical-event",
            [
                self.document_version_id,
                self.event_type,
                self.primary_event_mention_id,
            ],
        )
        if self.event_id != expected:
            raise ValueError(f"non-deterministic event_id; expected {expected}")
        return self


class EvidenceRelation(EvidenceRecord):
    """Explicit or auditable inferred relation between canonical records."""

    relation_id: NonEmptyString
    subject_id: NonEmptyString
    predicate: NonEmptyString
    object_id: NonEmptyString
    supporting_fact_ids: list[str] = Field(default_factory=list)
    inferred: bool = False
    derivation_notes: list[str] = Field(default_factory=list, max_length=20)
    confidence: float = Field(ge=0.0, le=1.0)
    review_status: ReviewStatus

    @model_validator(mode="after")
    def validate_relation(self) -> EvidenceRelation:
        _canonical_evidence(self)
        if self.subject_id == self.object_id:
            raise ValueError("self-relations require a distinct explicit model")
        if self.inferred and not self.derivation_notes:
            raise ValueError("inferred relation requires derivation_notes")
        if len(set(self.supporting_fact_ids)) != len(self.supporting_fact_ids):
            raise ValueError("supporting_fact_ids must be unique")
        expected = ids.deterministic_id(
            "relation",
            [
                self.document_version_id,
                self.subject_id,
                self.predicate,
                self.object_id,
                [span.span_id for span in self.evidence],
            ],
        )
        if self.relation_id != expected:
            raise ValueError(f"non-deterministic relation_id; expected {expected}")
        return self


class NodeManifest(EvidenceRecord):
    """Derived routing metadata; never final historical evidence."""

    manifest_id: NonEmptyString
    hierarchy_node_id: NonEmptyString
    summary: str | None = None
    page_start: int = Field(ge=1)
    page_end: int = Field(ge=1)
    year_start: int | None = None
    year_end: int | None = None
    time_certainty: TemporalCertainty = TemporalCertainty.UNKNOWN
    entity_ids: list[str] = Field(default_factory=list)
    temporal_record_ids: list[str] = Field(default_factory=list)
    fact_ids: list[str] = Field(default_factory=list)
    event_ids: list[str] = Field(default_factory=list)
    event_type_counts: dict[str, int] = Field(default_factory=dict)
    confidence: float = Field(ge=0.0, le=1.0)
    review_status: ReviewStatus

    @model_validator(mode="after")
    def validate_manifest(self) -> NodeManifest:
        _canonical_evidence(self)
        if self.page_end < self.page_start:
            raise ValueError("NodeManifest page_end must not precede page_start")
        if self.year_start is not None and self.year_end is not None:
            if self.year_end < self.year_start:
                raise ValueError("NodeManifest year_end must not precede year_start")
        for field_name in (
            "entity_ids",
            "temporal_record_ids",
            "fact_ids",
            "event_ids",
        ):
            values = getattr(self, field_name)
            if len(set(values)) != len(values):
                raise ValueError(f"{field_name} must be unique")
        if any(count < 0 for count in self.event_type_counts.values()):
            raise ValueError("event_type_counts cannot be negative")
        expected = ids.deterministic_id(
            "node-manifest",
            [
                self.document_version_id,
                self.hierarchy_node_id,
                self.summary,
                self.page_start,
                self.page_end,
                self.entity_ids,
                self.temporal_record_ids,
                self.fact_ids,
                self.event_ids,
                self.event_type_counts,
            ],
        )
        if self.manifest_id != expected:
            raise ValueError(f"non-deterministic manifest_id; expected {expected}")
        return self


class PublishedArtifact(SourceContractModel):
    """One immutable file in a canonical data release."""

    relative_path: NonEmptyString
    sha256: Sha256
    byte_size: int = Field(ge=0)
    record_type: NonEmptyString
    record_count: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_relative_path(self) -> PublishedArtifact:
        """Keep release members within canonical knowledge storage."""

        path = PurePosixPath(self.relative_path)
        if (
            path.is_absolute()
            or ".." in path.parts
            or self.relative_path != path.as_posix()
            or path.parts[:2] != ("data", "knowledge")
        ):
            raise ValueError(
                "relative_path must be a normalized repository-relative "
                "data/knowledge path"
            )
        return self


class DataReleaseManifest(SourceContractModel):
    """Completion marker for canonical data, separate from pipeline state."""

    schema_version: Literal["1.0"] = "1.0"
    release_id: NonEmptyString
    document_id: NonEmptyString
    document_version_id: NonEmptyString
    source_sha256: Sha256
    source_manifest_id: NonEmptyString
    artifacts: list[PublishedArtifact] = Field(min_length=1)
    validation_passed: bool

    @model_validator(mode="after")
    def validate_release(self) -> DataReleaseManifest:
        paths = [artifact.relative_path for artifact in self.artifacts]
        if len(set(paths)) != len(paths):
            raise ValueError("data release contains duplicate artifact paths")
        expected = ids.deterministic_id(
            "data-release",
            [
                self.document_version_id,
                self.source_manifest_id,
                [artifact.model_dump(mode="json") for artifact in self.artifacts],
                self.validation_passed,
            ],
        )
        if self.release_id != expected:
            raise ValueError(f"non-deterministic release_id; expected {expected}")
        if not self.validation_passed:
            raise ValueError("unvalidated data release cannot be published")
        return self


__all__ = [
    "CanonicalEvent",
    "ClassifiedEventMention",
    "DataReleaseManifest",
    "Entity",
    "EntityAlias",
    "EvidenceRelation",
    "FactUnit",
    "HierarchyNode",
    "HierarchyNodeType",
    "MentionRole",
    "NodeManifest",
    "PublishedArtifact",
    "ResolutionStatus",
    "SourceSpan",
    "TemporalCertainty",
    "TemporalRecord",
]
