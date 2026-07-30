"""Contract tests for the canonical, evidence-first data architecture."""

from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from vietchronicle.batch import ids
from vietchronicle.batch.models import ContentType, ReviewStatus, SourceSpan
from vietchronicle.ingest.contracts import (
    BBox,
    CoordinateSpace,
    LocatedSourceSpan,
    LocatorQuality,
    PageArtifact,
    PageGeometry,
    SourceManifest,
    SourceManifestDocument,
    SourceRecordStatus,
    TextBlock,
    WordBox,
)
from vietchronicle.knowledge.contracts import (
    CanonicalEvent,
    ClassifiedEventMention,
    DataReleaseManifest,
    EntityAlias,
    HierarchyNode,
    HierarchyNodeType,
    MentionRole,
    NodeManifest,
    PublishedArtifact,
    ResolutionStatus,
    TemporalCertainty,
    TemporalRecord,
)


DOCUMENT_ID = ids.document_id()
SOURCE_SHA256 = "a" * 64
DOCUMENT_VERSION_ID = ids.document_version_id(DOCUMENT_ID, SOURCE_SHA256)
SOURCE_PROVENANCE = {
    "document_id": DOCUMENT_ID,
    "document_version_id": DOCUMENT_VERSION_ID,
    "source_sha256": SOURCE_SHA256,
    "extractor_name": "contract-test-parser",
    "extractor_version": "1.0.0",
}
EVIDENCE_PROVENANCE = {
    "document_id": DOCUMENT_ID,
    "document_version_id": DOCUMENT_VERSION_ID,
    "source_sha256": SOURCE_SHA256,
    "extractor_name": "contract-test-extractor",
    "extractor_version": "1.0.0",
}


def make_span(
    raw_text: str = "Năm Giáp Thân vua ban chiếu.",
    *,
    page_number: int = 1,
    source_type: ContentType = ContentType.CHRONICLE_NARRATIVE,
) -> SourceSpan:
    """Build one deterministic page-local evidence span."""

    return SourceSpan(
        **EVIDENCE_PROVENANCE,
        span_id=ids.source_span_id(
            DOCUMENT_VERSION_ID,
            page_number,
            0,
            len(raw_text),
            raw_text,
        ),
        page_number=page_number,
        start_char=0,
        end_char=len(raw_text),
        raw_text=raw_text,
        normalized_text=raw_text,
        source_type=source_type,
    )


def make_geometry(page_number: int = 1) -> PageGeometry:
    page_id = ids.page_id(DOCUMENT_VERSION_ID, page_number)
    return PageGeometry(
        **SOURCE_PROVENANCE,
        page_id=page_id,
        page_number=page_number,
        width=100.0,
        height=200.0,
        rotation=0,
        media_box=BBox(x0=0, y0=0, x1=100, y1=200),
        crop_box=BBox(x0=0, y0=0, x1=100, y1=200),
        coordinate_space=CoordinateSpace.PYMUPDF_UNROTATED_TOP_LEFT_POINTS,
    )


def make_word(text: str = "Năm") -> WordBox:
    bbox = BBox(x0=10, y0=10, x1=25, y1=20)
    word_id = ids.deterministic_id(
        "word",
        [DOCUMENT_VERSION_ID, 1, 0, 0, 0, text, bbox.model_dump(mode="json")],
    )
    return WordBox(
        **SOURCE_PROVENANCE,
        word_id=word_id,
        page_id=ids.page_id(DOCUMENT_VERSION_ID, 1),
        page_number=1,
        block_number=0,
        line_number=0,
        word_number=0,
        page_local_ordinal=0,
        text=text,
        bbox=bbox,
    )


def make_block(word: WordBox) -> TextBlock:
    bbox = BBox(x0=10, y0=10, x1=80, y1=30)
    raw_text = "Năm Giáp Thân vua ban chiếu."
    block_id = ids.deterministic_id(
        "text-block",
        [
            DOCUMENT_VERSION_ID,
            1,
            0,
            raw_text,
            bbox.model_dump(mode="json"),
            [word.word_id],
        ],
    )
    return TextBlock(
        **SOURCE_PROVENANCE,
        block_id=block_id,
        page_id=ids.page_id(DOCUMENT_VERSION_ID, 1),
        page_number=1,
        block_number=0,
        raw_text=raw_text,
        normalized_text=raw_text,
        search_text=raw_text.casefold(),
        bbox=bbox,
        word_ids=[word.word_id],
    )


def make_hierarchy_node(span: SourceSpan) -> HierarchyNode:
    title = "Năm Giáp Thân"
    node_id = ids.deterministic_id(
        "hierarchy-node",
        [DOCUMENT_VERSION_ID, None, "section", title, span.span_id],
    )
    return HierarchyNode(
        **EVIDENCE_PROVENANCE,
        evidence=[span],
        hierarchy_node_id=node_id,
        node_type=HierarchyNodeType.SECTION,
        title_raw=title,
        title_normalized=title,
        page_start=1,
        closed=False,
        confidence=1.0,
    )


def test_geometry_records_are_deterministic_and_reject_invalid_coordinates() -> None:
    word = make_word()
    block = make_block(word)
    geometry = make_geometry()

    page = PageArtifact(
        **SOURCE_PROVENANCE,
        page_id=geometry.page_id,
        page_number=1,
        raw_text=block.raw_text,
        normalized_text=block.normalized_text,
        search_text=block.search_text,
        status=SourceRecordStatus.SUCCESS,
        geometry=geometry,
        block_ids=[block.block_id],
        word_ids=[word.word_id],
    )

    assert page.geometry.coordinate_space == "pymupdf_unrotated_top_left_points"
    with pytest.raises(ValidationError, match="finite"):
        BBox(x0=0, y0=0, x1=math.inf, y1=1)
    with pytest.raises(ValidationError, match="positive width"):
        BBox(x0=1, y0=0, x1=1, y1=1)
    with pytest.raises(ValidationError, match="non-deterministic word_id"):
        WordBox.model_validate({**word.model_dump(mode="json"), "word_id": "word-bad"})


def test_page_status_cannot_hide_failed_or_unlocated_extraction() -> None:
    geometry = make_geometry()
    payload = {
        **SOURCE_PROVENANCE,
        "page_id": geometry.page_id,
        "page_number": 1,
        "raw_text": "source text",
        "normalized_text": "source text",
        "search_text": "source text",
        "status": "SUCCESS",
        "geometry": geometry,
        "block_ids": [],
        "word_ids": [],
    }
    with pytest.raises(ValidationError, match="raw text and text blocks"):
        PageArtifact.model_validate(payload)

    payload.update(raw_text="", normalized_text="", search_text="")
    with pytest.raises(ValidationError, match="raw text and text blocks"):
        PageArtifact.model_validate(payload)

    payload.update(status="FAILED")
    with pytest.raises(ValidationError, match="status_reason"):
        PageArtifact.model_validate(payload)


def test_geometry_locator_requires_block_and_word_ids() -> None:
    span = make_span()
    payload = span.model_dump(mode="json") | {
        "locator_quality": "geometry",
        "block_id": None,
        "word_ids": [],
    }
    with pytest.raises(ValidationError, match="requires block_id and word_ids"):
        LocatedSourceSpan.model_validate(payload)

    located = LocatedSourceSpan.model_validate(
        payload | {
            "block_id": "text-block-1",
            "word_ids": ["word-1"],
        }
    )
    assert located.locator_quality == LocatorQuality.GEOMETRY


def test_source_manifest_requires_reviewed_metadata_before_acceptance() -> None:
    document = SourceManifestDocument(
        document_id=DOCUMENT_ID,
        document_version_id=DOCUMENT_VERSION_ID,
        canonical_path="data/raw/documents/Dai-viet-su-ki-toan-thu.pdf",
        filename="Dai-viet-su-ki-toan-thu.pdf",
        source_sha256=SOURCE_SHA256,
        size_bytes=1,
        page_count=1,
        title="Đại Việt sử ký toàn thư",
    )
    proposed_id = ids.deterministic_id(
        "source-manifest",
        ["dvsktt", [document.model_dump(mode="json")], "PROPOSED", None],
    )
    proposed = SourceManifest(
        manifest_id=proposed_id,
        corpus_key="dvsktt",
        documents=[document],
    )
    assert proposed.approval_status == "PROPOSED"

    with pytest.raises(ValidationError, match="edition, rights, and classification"):
        SourceManifest(
            manifest_id="source-manifest-unapproved",
            corpus_key="dvsktt",
            documents=[document],
            approval_status="ACCEPTED",
            approval_reference="ADR-source-approval",
        )

    invalid_path = document.model_dump(mode="json") | {
        "canonical_path": "../outside.pdf"
    }
    with pytest.raises(ValidationError, match="data/raw/documents"):
        SourceManifestDocument.model_validate(invalid_path)


def test_hierarchy_and_alias_records_retain_literal_evidence() -> None:
    span = make_span()
    node = make_hierarchy_node(span)
    assert node.title_raw in node.evidence[0].raw_text

    alias_id = ids.deterministic_id(
        "entity-alias",
        [DOCUMENT_VERSION_ID, "entity-king", "vua", ["mention-vua"]],
    )
    alias = EntityAlias(
        **EVIDENCE_PROVENANCE,
        evidence=[span],
        entity_alias_id=alias_id,
        entity_id="entity-king",
        surface_form="vua",
        entity_mention_ids=["mention-vua"],
        confidence=0.7,
        resolution_status=ResolutionStatus.CANDIDATE,
        review_status=ReviewStatus.REVIEW_REQUIRED,
    )
    assert alias.surface_form == "vua"

    invalid_alias = alias.model_dump(mode="json") | {
        "resolution_status": "REVIEW_REQUIRED",
        "review_status": "VALIDATED",
    }
    with pytest.raises(ValidationError, match="requires review"):
        EntityAlias.model_validate(invalid_alias)

    invalid = node.model_dump(mode="json") | {"closed": True, "page_end": None}
    with pytest.raises(ValidationError, match="closed HierarchyNode requires page_end"):
        HierarchyNode.model_validate(invalid)


def test_ambiguous_temporal_record_must_preserve_candidates_and_review() -> None:
    span = make_span()
    temporal_expression_ids = ["temporal-expression-can-chi"]
    temporal_id = ids.deterministic_id(
        "temporal-record",
        [
            DOCUMENT_VERSION_ID,
            temporal_expression_ids,
            None,
            None,
            [984, 1044],
            "Giáp Thân",
            None,
            None,
            "AMBIGUOUS",
        ],
    )
    record = TemporalRecord(
        **EVIDENCE_PROVENANCE,
        evidence=[span],
        temporal_record_id=temporal_id,
        temporal_expression_ids=temporal_expression_ids,
        candidate_years=[984, 1044],
        can_chi="Giáp Thân",
        certainty=TemporalCertainty.AMBIGUOUS,
        confidence=0.4,
        review_status=ReviewStatus.REVIEW_REQUIRED,
    )
    assert record.candidate_years == [984, 1044]

    invalid = record.model_dump(mode="json") | {"review_status": "VALIDATED"}
    with pytest.raises(ValidationError, match="requires human review"):
        TemporalRecord.model_validate(invalid)


def test_commentary_role_requires_commentary_evidence() -> None:
    narrative = make_span()
    event_type = "historian-assessment"
    event_id = ids.event_mention_id(
        DOCUMENT_VERSION_ID,
        [narrative.span_id],
        event_type,
    )
    payload = {
        **EVIDENCE_PROVENANCE,
        "evidence": [narrative],
        "event_mention_id": event_id,
        "event_type": event_type,
        "confidence": 0.8,
        "review_status": "VALIDATED",
        "mention_role": "historian_commentary",
    }
    with pytest.raises(ValidationError, match="requires commentary evidence"):
        ClassifiedEventMention.model_validate(payload)

    commentary = make_span(source_type=ContentType.HISTORIAN_COMMENTARY)
    payload["evidence"] = [commentary]
    payload["event_mention_id"] = ids.event_mention_id(
        DOCUMENT_VERSION_ID,
        [commentary.span_id],
        event_type,
    )
    assert ClassifiedEventMention.model_validate(payload).mention_role == MentionRole.HISTORIAN_COMMENTARY


def test_canonical_event_and_node_manifest_are_evidence_first_not_answer_units() -> None:
    span = make_span()
    primary_mention_id = "event-mention-primary"
    event_id = ids.deterministic_id(
        "canonical-event",
        [DOCUMENT_VERSION_ID, "political", primary_mention_id],
    )
    event = CanonicalEvent(
        **EVIDENCE_PROVENANCE,
        evidence=[span],
        event_id=event_id,
        event_type="political",
        primary_event_mention_id=primary_mention_id,
        event_mention_ids=[primary_mention_id],
        fact_ids=["fact-1"],
        resolution_status=ResolutionStatus.CANDIDATE,
        confidence=0.7,
        review_status=ReviewStatus.REVIEW_REQUIRED,
    )
    assert event.primary_event_mention_id in event.event_mention_ids

    manifest_fields = {
        "hierarchy_node_id": "hierarchy-1",
        "summary": "Derived structural summary.",
        "page_start": 1,
        "page_end": 1,
        "entity_ids": [],
        "temporal_record_ids": [],
        "fact_ids": ["fact-1"],
        "event_ids": [event.event_id],
        "event_type_counts": {"political": 1},
    }
    manifest_id = ids.deterministic_id(
        "node-manifest",
        [
            DOCUMENT_VERSION_ID,
            manifest_fields["hierarchy_node_id"],
            manifest_fields["summary"],
            1,
            1,
            [],
            [],
            ["fact-1"],
            [event.event_id],
            {"political": 1},
        ],
    )
    manifest = NodeManifest(
        **EVIDENCE_PROVENANCE,
        evidence=[span],
        manifest_id=manifest_id,
        **manifest_fields,
        confidence=0.8,
        review_status=ReviewStatus.REVIEW_REQUIRED,
    )
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        NodeManifest.model_validate(
            manifest.model_dump(mode="json") | {"embedding_vector": [0.1, 0.2]}
        )


def test_release_manifest_is_an_atomic_validation_marker() -> None:
    artifact = PublishedArtifact(
        relative_path="data/knowledge/facts/facts.jsonl",
        sha256="b" * 64,
        byte_size=12,
        record_type="FactUnit",
        record_count=1,
    )
    source_manifest_id = "source-manifest-reviewed"
    release_id = ids.deterministic_id(
        "data-release",
        [
            DOCUMENT_VERSION_ID,
            source_manifest_id,
            [artifact.model_dump(mode="json")],
            True,
        ],
    )
    release = DataReleaseManifest(
        release_id=release_id,
        document_id=DOCUMENT_ID,
        document_version_id=DOCUMENT_VERSION_ID,
        source_sha256=SOURCE_SHA256,
        source_manifest_id=source_manifest_id,
        artifacts=[artifact],
        validation_passed=True,
    )
    assert release.validation_passed is True

    invalid_id = ids.deterministic_id(
        "data-release",
        [
            DOCUMENT_VERSION_ID,
            source_manifest_id,
            [artifact.model_dump(mode="json")],
            False,
        ],
    )
    with pytest.raises(ValidationError, match="unvalidated data release"):
        DataReleaseManifest.model_validate(
            release.model_dump(mode="json")
            | {"release_id": invalid_id, "validation_passed": False}
        )

    with pytest.raises(ValidationError, match="data/knowledge"):
        PublishedArtifact.model_validate(
            artifact.model_dump(mode="json") | {"relative_path": "../escape.jsonl"}
        )
