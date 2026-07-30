"""Canonical source-layer contracts for the data-only workflow.

These records describe immutable PDF-derived evidence.  They deliberately do
not contain embeddings, retrieval scores, answer text, or serving-index state.
"""

from __future__ import annotations

import math
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from vietchronicle.batch import ids
from vietchronicle.batch.models import EvidenceRecord, ReviewStatus, SourceSpan


SCHEMA_VERSION = "1.0"
NonEmptyString = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class SourceContractModel(BaseModel):
    """Strict immutable base for canonical source records."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        validate_assignment=True,
        validate_default=True,
        use_enum_values=True,
    )


class SourceProvenance(SourceContractModel):
    """Source/version/extractor identity shared by derived source records."""

    schema_version: Literal["1.0"] = SCHEMA_VERSION
    document_id: NonEmptyString
    document_version_id: NonEmptyString
    source_sha256: Sha256
    extractor_name: NonEmptyString
    extractor_version: NonEmptyString


class CoordinateSpace(StrEnum):
    """Supported persisted PDF coordinate systems."""

    PYMUPDF_UNROTATED_TOP_LEFT_POINTS = "pymupdf_unrotated_top_left_points"


class SourceRecordStatus(StrEnum):
    """Source-extraction disposition without invented OCR confidence."""

    SUCCESS = "SUCCESS"
    EXPECTED_BLANK = "EXPECTED_BLANK"
    DEGRADED = "DEGRADED"
    NEEDS_FALLBACK = "NEEDS_FALLBACK"
    FAILED = "FAILED"


class BBox(SourceContractModel):
    """Finite axis-aligned rectangle in the declared coordinate space."""

    x0: float
    y0: float
    x1: float
    y1: float

    @model_validator(mode="after")
    def validate_bounds(self) -> BBox:
        """Reject non-finite, empty, or reversed geometry."""

        values = (self.x0, self.y0, self.x1, self.y1)
        if not all(math.isfinite(value) for value in values):
            raise ValueError("BBox coordinates must be finite")
        if self.x1 <= self.x0 or self.y1 <= self.y0:
            raise ValueError("BBox must have positive width and height")
        return self


class PageGeometry(SourceProvenance):
    """Coordinate metadata needed to interpret WordBox locations."""

    page_id: NonEmptyString
    page_number: int = Field(ge=1)
    width: float = Field(gt=0, allow_inf_nan=False)
    height: float = Field(gt=0, allow_inf_nan=False)
    rotation: Literal[0, 90, 180, 270] = 0
    media_box: BBox
    crop_box: BBox
    coordinate_space: CoordinateSpace

    @model_validator(mode="after")
    def validate_page_id(self) -> PageGeometry:
        expected = ids.page_id(self.document_version_id, self.page_number)
        if self.page_id != expected:
            raise ValueError(f"non-deterministic page_id; expected {expected}")
        return self


class WordBox(SourceProvenance):
    """One parser-emitted word with an immutable native locator."""

    word_id: NonEmptyString
    page_id: NonEmptyString
    page_number: int = Field(ge=1)
    block_number: int = Field(ge=0)
    line_number: int = Field(ge=0)
    word_number: int = Field(ge=0)
    page_local_ordinal: int = Field(ge=0)
    text: NonEmptyString
    bbox: BBox

    @model_validator(mode="after")
    def validate_word(self) -> WordBox:
        expected_page_id = ids.page_id(self.document_version_id, self.page_number)
        if self.page_id != expected_page_id:
            raise ValueError("WordBox page_id does not match its page locator")
        expected = ids.deterministic_id(
            "word",
            [
                self.document_version_id,
                self.page_number,
                self.block_number,
                self.line_number,
                self.word_number,
                self.text,
                self.bbox.model_dump(mode="json"),
            ],
        )
        if self.word_id != expected:
            raise ValueError(f"non-deterministic word_id; expected {expected}")
        return self


class TextBlock(SourceProvenance):
    """Page-local parser block; not a semantic paragraph or FactUnit."""

    block_id: NonEmptyString
    page_id: NonEmptyString
    page_number: int = Field(ge=1)
    block_number: int = Field(ge=0)
    raw_text: NonEmptyString
    normalized_text: NonEmptyString
    search_text: NonEmptyString
    bbox: BBox
    word_ids: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_block(self) -> TextBlock:
        expected_page_id = ids.page_id(self.document_version_id, self.page_number)
        if self.page_id != expected_page_id:
            raise ValueError("TextBlock page_id does not match its page locator")
        if len(set(self.word_ids)) != len(self.word_ids):
            raise ValueError("TextBlock word_ids must be unique and ordered")
        expected = ids.deterministic_id(
            "text-block",
            [
                self.document_version_id,
                self.page_number,
                self.block_number,
                self.raw_text,
                self.bbox.model_dump(mode="json"),
                self.word_ids,
            ],
        )
        if self.block_id != expected:
            raise ValueError(f"non-deterministic block_id; expected {expected}")
        return self


class LocatorQuality(StrEnum):
    """Citation precision available for a canonical SourceSpan."""

    GEOMETRY = "geometry"
    PAGE_ONLY = "page_only"
    UNAVAILABLE = "unavailable"


class LocatedSourceSpan(SourceSpan):
    """SourceSpan augmented with optional parser-block and WordBox locators."""

    block_id: str | None = None
    word_ids: list[str] = Field(default_factory=list)
    locator_quality: LocatorQuality

    @model_validator(mode="after")
    def validate_locator(self) -> LocatedSourceSpan:
        if len(set(self.word_ids)) != len(self.word_ids):
            raise ValueError("LocatedSourceSpan word_ids must be unique and ordered")
        if self.locator_quality == LocatorQuality.GEOMETRY:
            if not self.block_id or not self.word_ids:
                raise ValueError("geometry SourceSpan requires block_id and word_ids")
        elif self.word_ids:
            raise ValueError("non-geometry SourceSpan cannot claim WordBox locators")
        return self


class PageArtifact(SourceProvenance):
    """Canonical page record linked to geometry, blocks, and words."""

    page_id: NonEmptyString
    page_number: int = Field(ge=1)
    raw_text: str
    normalized_text: str
    search_text: str
    status: SourceRecordStatus
    status_reason: str | None = None
    geometry: PageGeometry
    block_ids: list[str] = Field(default_factory=list)
    word_ids: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def validate_page(self) -> PageArtifact:
        expected = ids.page_id(self.document_version_id, self.page_number)
        if self.page_id != expected:
            raise ValueError(f"non-deterministic page_id; expected {expected}")
        if self.geometry.page_id != self.page_id:
            raise ValueError("PageArtifact geometry belongs to another page")
        if (
            self.geometry.document_id != self.document_id
            or self.geometry.document_version_id != self.document_version_id
            or self.geometry.source_sha256 != self.source_sha256
        ):
            raise ValueError("PageArtifact geometry provenance mismatch")
        if len(set(self.block_ids)) != len(self.block_ids):
            raise ValueError("PageArtifact block_ids must be unique")
        if len(set(self.word_ids)) != len(self.word_ids):
            raise ValueError("PageArtifact word_ids must be unique")
        if self.status == SourceRecordStatus.SUCCESS:
            if not self.raw_text or not self.block_ids:
                raise ValueError(
                    "successful page must contain raw text and text blocks"
                )
        if self.status == SourceRecordStatus.EXPECTED_BLANK and self.raw_text:
            raise ValueError("EXPECTED_BLANK page cannot contain raw_text")
        if self.status in {SourceRecordStatus.DEGRADED, SourceRecordStatus.NEEDS_FALLBACK, SourceRecordStatus.FAILED} and not self.status_reason:
            raise ValueError("non-success page status requires status_reason")
        return self


class NormalizationDecision(SourceProvenance):
    """Auditable, bounded transform applied without overwriting raw evidence."""

    decision_id: NonEmptyString
    source_record_id: NonEmptyString
    operation: NonEmptyString
    before_text: str
    after_text: str
    rule_name: NonEmptyString
    rule_version: NonEmptyString
    review_required: bool = False

    @model_validator(mode="after")
    def validate_decision(self) -> NormalizationDecision:
        if self.before_text == self.after_text:
            raise ValueError("normalization decision must describe an actual change")
        expected = ids.deterministic_id(
            "normalization-decision",
            [
                self.document_version_id,
                self.source_record_id,
                self.operation,
                self.before_text,
                self.after_text,
                self.rule_name,
                self.rule_version,
            ],
        )
        if self.decision_id != expected:
            raise ValueError(f"non-deterministic decision_id; expected {expected}")
        return self


class FootnoteLink(EvidenceRecord):
    """Evidence-backed link from a literal marker to its note text."""

    footnote_link_id: NonEmptyString
    marker_span_id: NonEmptyString
    note_span_id: NonEmptyString
    marker_page_number: int = Field(ge=1)
    note_page_number: int = Field(ge=1)
    note_type: NonEmptyString
    confidence: float = Field(ge=0.0, le=1.0)
    review_status: ReviewStatus

    @model_validator(mode="after")
    def validate_footnote(self) -> FootnoteLink:
        evidence_by_id = {span.span_id: span for span in self.evidence}
        if self.marker_span_id not in evidence_by_id:
            raise ValueError("FootnoteLink marker_span_id is absent from evidence")
        if self.note_span_id not in evidence_by_id:
            raise ValueError("FootnoteLink note_span_id is absent from evidence")
        if evidence_by_id[self.marker_span_id].page_number != self.marker_page_number:
            raise ValueError("FootnoteLink marker page mismatch")
        if evidence_by_id[self.note_span_id].page_number != self.note_page_number:
            raise ValueError("FootnoteLink note page mismatch")
        expected = ids.deterministic_id(
            "footnote-link",
            [
                self.document_version_id,
                self.marker_span_id,
                self.note_span_id,
                self.note_type,
            ],
        )
        if self.footnote_link_id != expected:
            raise ValueError(
                f"non-deterministic footnote_link_id; expected {expected}"
            )
        return self


class SourceManifestDocument(SourceContractModel):
    """One immutable source identity in a reviewed source manifest."""

    document_id: NonEmptyString
    document_version_id: NonEmptyString
    canonical_path: NonEmptyString
    filename: NonEmptyString
    source_sha256: Sha256
    size_bytes: int = Field(gt=0)
    page_count: int = Field(gt=0)
    title: NonEmptyString
    edition: str | None = None
    rights_evidence: str | None = None
    classification: str | None = None

    @model_validator(mode="after")
    def validate_version(self) -> SourceManifestDocument:
        canonical_path = PurePosixPath(self.canonical_path)
        if (
            canonical_path.is_absolute()
            or ".." in canonical_path.parts
            or self.canonical_path != canonical_path.as_posix()
            or canonical_path.parts[:3] != ("data", "raw", "documents")
        ):
            raise ValueError(
                "canonical_path must be a normalized repository-relative "
                "data/raw/documents path"
            )
        if canonical_path.name != self.filename:
            raise ValueError("filename must match canonical_path basename")
        expected = ids.document_version_id(self.document_id, self.source_sha256)
        if self.document_version_id != expected:
            raise ValueError(
                f"document_version_id does not match immutable source; expected {expected}"
            )
        return self


class SourceManifest(SourceContractModel):
    """Identity-only manifest; parser/run metadata belongs elsewhere."""

    schema_version: Literal["1.0"] = SCHEMA_VERSION
    manifest_id: NonEmptyString
    corpus_key: NonEmptyString
    documents: list[SourceManifestDocument] = Field(min_length=1)
    approval_status: Literal["PROPOSED", "ACCEPTED"] = "PROPOSED"
    approval_reference: str | None = None

    @model_validator(mode="after")
    def validate_manifest(self) -> SourceManifest:
        versions = [document.document_version_id for document in self.documents]
        if len(set(versions)) != len(versions):
            raise ValueError("source manifest contains duplicate document versions")
        if self.approval_status == "ACCEPTED":
            if not self.approval_reference:
                raise ValueError("accepted source manifest requires approval_reference")
            incomplete = [
                document.document_version_id
                for document in self.documents
                if not document.edition
                or not document.rights_evidence
                or not document.classification
            ]
            if incomplete:
                raise ValueError(
                    "accepted source manifest requires edition, rights, and classification"
                )
        expected = ids.deterministic_id(
            "source-manifest",
            [
                self.corpus_key,
                [document.model_dump(mode="json") for document in self.documents],
                self.approval_status,
                self.approval_reference,
            ],
        )
        if self.manifest_id != expected:
            raise ValueError(f"non-deterministic manifest_id; expected {expected}")
        return self
