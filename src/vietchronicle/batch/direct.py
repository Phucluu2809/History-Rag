"""Compile a strict, human-authored extraction draft into a staged BatchOutput.

This module is deliberately not a model adapter.  It performs no inference and
has no network boundary: a Codex worker selects exact quotes from an already
prepared packet, and this compiler derives locators, provenance, IDs, links,
and the claim-bound output deterministically.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints, model_validator

from vietchronicle.batch import ids
from vietchronicle.batch.io import atomic_write_model, load_json
from vietchronicle.batch.models import (
    BatchOutput,
    BatchPacket,
    ContentType,
    EntityMention,
    EventMention,
    FactUnit,
    HierarchyState,
    OpenSpan,
    ProcessingContext,
    ReviewItem,
    ReviewStatus,
    SourceSpan,
    TemporalExpression,
)
from vietchronicle.batch.preparation import normalize_text
from vietchronicle.batch.validation import validate_output_against_packet

DraftKey = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=120),
]
ExactText = Annotated[str, StringConstraints(min_length=1)]
Confidence = Annotated[float, Field(ge=0.0, le=1.0)]


class DirectDraftError(ValueError):
    """The draft cannot be compiled without inventing or changing source data."""


class DirectDraftModel(BaseModel):
    """Strict immutable base for the direct-Codex draft format."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        validate_default=True,
        use_enum_values=True,
    )


class QuoteSelection(DirectDraftModel):
    """One exact, one-based occurrence selected from a packet page."""

    quote_id: DraftKey
    page_number: int = Field(ge=1)
    exact_text: ExactText
    occurrence: int = Field(default=1, ge=1)
    content_type: ContentType


class HierarchyDraft(DirectDraftModel):
    """Structural state after reading the target pages."""

    hierarchy_node_id: str | None = None
    current_section: str | None = None
    current_volume: str | None = None
    current_chronicle: str | None = None
    current_dynasty: str | None = None
    current_ruler: str | None = None
    current_regnal_era: str | None = None
    evidence_quote_ids: list[DraftKey] = Field(default_factory=list)


class EntityMentionDraft(DirectDraftModel):
    """A literal entity mention selected by local draft key."""

    record_key: DraftKey
    surface_text: DraftKey
    entity_type: DraftKey
    canonical_entity_id: str | None = None
    confidence: Confidence
    review_status: ReviewStatus = ReviewStatus.VALIDATED
    evidence_quote_ids: list[DraftKey] = Field(min_length=1)


class TemporalExpressionDraft(DirectDraftModel):
    """A literal temporal expression with conservative optional normalization."""

    record_key: DraftKey
    surface_text: DraftKey
    normalized_value: str | None = None
    calendar: str | None = None
    confidence: Confidence
    review_status: ReviewStatus = ReviewStatus.VALIDATED
    evidence_quote_ids: list[DraftKey] = Field(min_length=1)


class EventMentionDraft(DirectDraftModel):
    """A source-grounded event and links to local mention keys."""

    record_key: DraftKey
    event_type: DraftKey
    entity_mention_keys: list[DraftKey] = Field(default_factory=list)
    place_mention_keys: list[DraftKey] = Field(default_factory=list)
    temporal_expression_keys: list[DraftKey] = Field(default_factory=list)
    confidence: Confidence
    review_status: ReviewStatus = ReviewStatus.VALIDATED
    evidence_quote_ids: list[DraftKey] = Field(min_length=1)


class FactDraft(DirectDraftModel):
    """One derived proposition linked to exact evidence and local records."""

    record_key: DraftKey
    canonical_claim: DraftKey
    hierarchy_node_id: str | None = None
    temporal_expression_keys: list[DraftKey] = Field(default_factory=list)
    entity_mention_keys: list[DraftKey] = Field(default_factory=list)
    place_mention_keys: list[DraftKey] = Field(default_factory=list)
    topic_labels: list[DraftKey] = Field(default_factory=list)
    confidence: Confidence
    review_status: ReviewStatus = ReviewStatus.VALIDATED
    extraction_method: DraftKey = "codex-direct/1.0.0"
    evidence_quote_ids: list[DraftKey] = Field(min_length=1)


class NewOpenSpanDraft(DirectDraftModel):
    """An unfinished target-page fragment first observed in this batch."""

    record_key: DraftKey
    span_kind: ContentType
    raw_fragment: ExactText
    continuation_expected_page: int = Field(ge=1)
    evidence_quote_ids: list[DraftKey] = Field(min_length=1)


class ContinuedOpenSpanDraft(DirectDraftModel):
    """New target evidence appended to an incoming OpenSpan."""

    record_key: DraftKey
    incoming_open_span_id: DraftKey
    span_kind: ContentType
    raw_fragment: ExactText
    continuation_expected_page: int = Field(ge=1)
    evidence_quote_ids: list[DraftKey] = Field(min_length=1)


class ResolvedOpenSpanDraft(DirectDraftModel):
    """An incoming OpenSpan completed by one or more facts in this batch."""

    incoming_open_span_id: DraftKey
    resolving_fact_keys: list[DraftKey] = Field(min_length=1)


class ReviewItemDraft(DirectDraftModel):
    """A bounded manual-review declaration over local records or raw evidence."""

    review_key: DraftKey
    reason_code: DraftKey
    description: DraftKey
    record_keys: list[DraftKey] = Field(default_factory=list)
    evidence_quote_ids: list[DraftKey] = Field(default_factory=list)
    blocking: bool = True


class DirectBatchDraft(DirectDraftModel):
    """Strict local input format for one prepared and claimed packet."""

    schema_version: Literal["1.0"] = "1.0"
    run_id: DraftKey
    batch_id: DraftKey
    packet_content_hash: Annotated[
        str, StringConstraints(pattern=r"^[0-9a-f]{64}$")
    ]
    batch_context_id: DraftKey
    input_context_id: DraftKey
    quotes: list[QuoteSelection] = Field(default_factory=list)
    hierarchy: HierarchyDraft
    entity_mentions: list[EntityMentionDraft] = Field(default_factory=list)
    temporal_expressions: list[TemporalExpressionDraft] = Field(default_factory=list)
    event_mentions: list[EventMentionDraft] = Field(default_factory=list)
    facts: list[FactDraft] = Field(default_factory=list)
    new_open_spans: list[NewOpenSpanDraft] = Field(default_factory=list)
    continued_open_spans: list[ContinuedOpenSpanDraft] = Field(default_factory=list)
    resolved_open_spans: list[ResolvedOpenSpanDraft] = Field(default_factory=list)
    review_items: list[ReviewItemDraft] = Field(default_factory=list)
    active_entities: list[DraftKey] | None = None
    normalization_decisions: list[DraftKey] | None = None
    review_notes: list[DraftKey] | None = None

    @model_validator(mode="after")
    def validate_local_keys(self) -> DirectBatchDraft:
        """Reject ambiguous local references before source compilation."""

        _require_unique(
            [quote.quote_id for quote in self.quotes],
            "quote_id",
        )
        record_keys = [
            *[item.record_key for item in self.entity_mentions],
            *[item.record_key for item in self.temporal_expressions],
            *[item.record_key for item in self.event_mentions],
            *[item.record_key for item in self.facts],
            *[item.record_key for item in self.new_open_spans],
            *[item.record_key for item in self.continued_open_spans],
        ]
        _require_unique(record_keys, "record_key")
        _require_unique(
            [item.review_key for item in self.review_items],
            "review_key",
        )
        continued_ids = [
            item.incoming_open_span_id for item in self.continued_open_spans
        ]
        resolved_ids = [
            item.incoming_open_span_id for item in self.resolved_open_spans
        ]
        _require_unique(continued_ids, "continued incoming_open_span_id")
        _require_unique(resolved_ids, "resolved incoming_open_span_id")
        overlap = set(continued_ids) & set(resolved_ids)
        if overlap:
            raise ValueError(
                f"incoming OpenSpan cannot be continued and resolved: {sorted(overlap)}"
            )
        resolving_fact_keys = [
            fact_key
            for item in self.resolved_open_spans
            for fact_key in item.resolving_fact_keys
        ]
        _require_unique(
            resolving_fact_keys,
            "resolving_fact_key across OpenSpans",
        )
        for label, values in _reference_lists(self):
            _require_unique(values, label)
        return self


def _reference_lists(
    draft: DirectBatchDraft,
) -> list[tuple[str, Sequence[str]]]:
    """Return every list whose duplicate references would be ambiguous."""

    values: list[tuple[str, Sequence[str]]] = [
        ("hierarchy evidence_quote_ids", draft.hierarchy.evidence_quote_ids),
    ]
    for item in [
        *draft.entity_mentions,
        *draft.temporal_expressions,
        *draft.event_mentions,
        *draft.facts,
        *draft.new_open_spans,
        *draft.continued_open_spans,
        *draft.review_items,
    ]:
        values.append(
            (
                f"{getattr(item, 'record_key', getattr(item, 'review_key', 'record'))} "
                "evidence_quote_ids",
                item.evidence_quote_ids,
            )
        )
    for item in draft.event_mentions:
        values.extend(
            [
                (f"{item.record_key} entity_mention_keys", item.entity_mention_keys),
                (f"{item.record_key} place_mention_keys", item.place_mention_keys),
                (
                    f"{item.record_key} temporal_expression_keys",
                    item.temporal_expression_keys,
                ),
            ]
        )
    for item in draft.facts:
        values.extend(
            [
                (f"{item.record_key} entity_mention_keys", item.entity_mention_keys),
                (f"{item.record_key} place_mention_keys", item.place_mention_keys),
                (
                    f"{item.record_key} temporal_expression_keys",
                    item.temporal_expression_keys,
                ),
                (f"{item.record_key} topic_labels", item.topic_labels),
            ]
        )
    for item in draft.resolved_open_spans:
        values.append(
            (
                f"{item.incoming_open_span_id} resolving_fact_keys",
                item.resolving_fact_keys,
            )
        )
    for item in draft.review_items:
        values.append((f"{item.review_key} record_keys", item.record_keys))
    return values


def _require_unique(values: Sequence[str], label: str) -> None:
    if len(values) != len(set(values)):
        raise ValueError(f"duplicate {label}")


def load_direct_draft(path: Path) -> DirectBatchDraft:
    """Load a strict direct-Codex draft from UTF-8 JSON."""

    return DirectBatchDraft.model_validate(load_json(path))


def compile_direct_draft(
    packet: BatchPacket,
    draft: DirectBatchDraft | Mapping[str, JsonValue],
) -> BatchOutput:
    """Compile and fully validate one deterministic output against its packet."""

    parsed = (
        draft
        if isinstance(draft, DirectBatchDraft)
        else DirectBatchDraft.model_validate(draft)
    )
    return _DirectCompiler(packet, parsed).compile()


def stage_direct_output(
    packet: BatchPacket,
    draft: DirectBatchDraft | Mapping[str, JsonValue],
    destination: Path,
) -> BatchOutput:
    """Compile and atomically write only a sibling ``*.tmp.json`` candidate."""

    if not destination.name.endswith(".tmp.json"):
        raise DirectDraftError(
            "direct staging destination must end with .tmp.json; "
            "official output is finalized by validation"
        )
    output = compile_direct_draft(packet, draft)
    atomic_write_model(destination, output)
    return output


class _DirectCompiler:
    """Claim-bound deterministic compiler implementation."""

    def __init__(self, packet: BatchPacket, draft: DirectBatchDraft) -> None:
        self.packet = packet
        self.draft = draft
        self.provenance = {
            "document_id": packet.document_id,
            "document_version_id": packet.document_version_id,
            "source_sha256": packet.source_sha256,
        }
        self.pages = {
            page.page_number: page
            for page in [
                *packet.context_before,
                *packet.target_pages,
                *packet.context_after,
            ]
        }
        self.incoming = {
            span.open_span_id: span for span in packet.open_spans
        }
        self.quote_spans = self._compile_quotes()

    def compile(self) -> BatchOutput:
        """Build all records, then apply the normal packet/output validator."""

        self._validate_binding()
        hierarchy = self._compile_hierarchy()
        entities, entity_ids = self._compile_entities()
        temporals, temporal_ids = self._compile_temporals()
        events, event_ids = self._compile_events(entity_ids, temporal_ids)
        resolution_by_fact = self._resolution_by_fact()
        facts, fact_ids = self._compile_facts(
            hierarchy,
            entity_ids,
            temporal_ids,
            resolution_by_fact,
        )
        outgoing, open_record_ids = self._compile_open_spans()
        local_record_ids = {
            **entity_ids,
            **temporal_ids,
            **event_ids,
            **fact_ids,
            **open_record_ids,
        }
        reviews = self._compile_reviews(local_record_ids)
        self._validate_review_coverage()

        resolved_fact_ids = {
            declaration.incoming_open_span_id: [
                fact_ids[key] for key in declaration.resolving_fact_keys
            ]
            for declaration in self.draft.resolved_open_spans
        }
        last_fact_id = (
            facts[-1].fact_id
            if facts
            else self.packet.current_context.last_fact_id
        )
        next_context = ProcessingContext(
            **self.provenance,
            context_id=ids.processing_context_id(
                self.packet.document_version_id
            ),
            current_section=hierarchy.current_section,
            current_volume=hierarchy.current_volume,
            current_chronicle=hierarchy.current_chronicle,
            current_dynasty=hierarchy.current_dynasty,
            current_ruler=hierarchy.current_ruler,
            current_regnal_era=hierarchy.current_regnal_era,
            last_completed_page=self.packet.target_page_range.end_page,
            next_page=self.packet.target_page_range.end_page + 1,
            last_fact_id=last_fact_id,
            active_entities=self._context_list(
                self.draft.active_entities,
                self.packet.current_context.active_entities,
            ),
            open_spans=outgoing,
            normalization_decisions=self._context_list(
                self.draft.normalization_decisions,
                self.packet.current_context.normalization_decisions,
            ),
            review_notes=self._context_list(
                self.draft.review_notes,
                self.packet.current_context.review_notes,
            ),
            updated_at=self.packet.created_at,
        )
        reviewable = [
            *facts,
            *entities,
            *temporals,
            *events,
        ]
        review_required = any(
            record.review_status == ReviewStatus.REVIEW_REQUIRED
            for record in reviewable
        ) or any(item.blocking for item in reviews)
        output = BatchOutput(
            **self.provenance,
            run_id=self.packet.run_id,
            claim_worker_id=self.packet.claim_worker_id,
            claim_token=self.packet.claim_token,
            claim_attempt=self.packet.claim_attempt,
            output_id=ids.batch_output_id(self.packet.batch_id),
            batch_id=self.packet.batch_id,
            packet_content_hash=self.packet.content_hash,
            batch_context_id=self.packet.batch_context.batch_context_id,
            input_context_id=self.packet.current_context.context_id,
            target_page_range=self.packet.target_page_range,
            hierarchy_state=hierarchy,
            facts=facts,
            entity_mentions=entities,
            temporal_expressions=temporals,
            event_mentions=events,
            open_spans=outgoing,
            resolved_open_span_ids=[
                item.incoming_open_span_id
                for item in self.draft.resolved_open_spans
            ],
            resolved_open_span_fact_ids=resolved_fact_ids,
            review_items=reviews,
            next_context=next_context,
            review_required=review_required,
            created_at=self.packet.created_at,
        )
        validate_output_against_packet(self.packet, output)
        return output

    @staticmethod
    def _context_list(
        declared: list[str] | None,
        previous: list[str],
    ) -> list[str]:
        return list(previous if declared is None else declared)

    def _validate_binding(self) -> None:
        expected = {
            "run_id": self.packet.run_id,
            "batch_id": self.packet.batch_id,
            "packet_content_hash": self.packet.content_hash,
            "batch_context_id": self.packet.batch_context.batch_context_id,
            "input_context_id": self.packet.current_context.context_id,
        }
        actual = {
            "run_id": self.draft.run_id,
            "batch_id": self.draft.batch_id,
            "packet_content_hash": self.draft.packet_content_hash,
            "batch_context_id": self.draft.batch_context_id,
            "input_context_id": self.draft.input_context_id,
        }
        mismatches = [key for key in expected if actual[key] != expected[key]]
        if mismatches:
            raise DirectDraftError(
                f"draft is stale or belongs to another packet: {mismatches}"
            )

    def _compile_quotes(self) -> dict[str, SourceSpan]:
        spans: dict[str, SourceSpan] = {}
        span_payloads: dict[str, SourceSpan] = {}
        for selection in self.draft.quotes:
            page = self.pages.get(selection.page_number)
            if page is None:
                raise DirectDraftError(
                    f"quote {selection.quote_id} selects page "
                    f"{selection.page_number}, which is absent from the packet"
                )
            start = _find_occurrence(
                page.raw_text,
                selection.exact_text,
                selection.occurrence,
            )
            if start is None:
                raise DirectDraftError(
                    f"quote {selection.quote_id} occurrence "
                    f"{selection.occurrence} is absent from page "
                    f"{selection.page_number}"
                )
            end = start + len(selection.exact_text)
            span = SourceSpan(
                **self.provenance,
                span_id=ids.source_span_id(
                    self.packet.document_version_id,
                    selection.page_number,
                    start,
                    end,
                    selection.exact_text,
                ),
                page_number=selection.page_number,
                start_char=start,
                end_char=end,
                raw_text=selection.exact_text,
                normalized_text=normalize_text(selection.exact_text),
                source_type=selection.content_type,
            )
            existing = span_payloads.get(span.span_id)
            if existing is not None and existing != span:
                raise DirectDraftError(
                    "the same exact source slice was assigned conflicting "
                    f"content types: {selection.quote_id}"
                )
            spans[selection.quote_id] = span
            span_payloads[span.span_id] = span
        return spans

    def _evidence(self, quote_ids: Sequence[str]) -> list[SourceSpan]:
        missing = [key for key in quote_ids if key not in self.quote_spans]
        if missing:
            raise DirectDraftError(f"unknown evidence quote IDs: {missing}")
        by_id = {self.quote_spans[key].span_id: self.quote_spans[key] for key in quote_ids}
        return sorted(
            by_id.values(),
            key=lambda span: (
                span.page_number,
                span.start_char,
                span.end_char,
                span.span_id,
            ),
        )

    def _compile_hierarchy(self) -> HierarchyState:
        item = self.draft.hierarchy
        evidence = self._evidence(item.evidence_quote_ids)
        values = [
            item.hierarchy_node_id,
            item.current_section,
            item.current_volume,
            item.current_chronicle,
            item.current_dynasty,
            item.current_ruler,
            item.current_regnal_era,
        ]
        return HierarchyState(
            **self.provenance,
            evidence=evidence,
            hierarchy_state_id=ids.hierarchy_state_id(
                self.packet.document_version_id,
                values,
                [span.span_id for span in evidence],
            ),
            hierarchy_node_id=item.hierarchy_node_id,
            current_section=item.current_section,
            current_volume=item.current_volume,
            current_chronicle=item.current_chronicle,
            current_dynasty=item.current_dynasty,
            current_ruler=item.current_ruler,
            current_regnal_era=item.current_regnal_era,
        )

    def _compile_entities(
        self,
    ) -> tuple[list[EntityMention], dict[str, str]]:
        records: list[EntityMention] = []
        record_ids: dict[str, str] = {}
        for item in self.draft.entity_mentions:
            evidence = self._evidence(item.evidence_quote_ids)
            evidence_ids = [span.span_id for span in evidence]
            record_id = ids.entity_mention_id(
                self.packet.document_version_id,
                evidence_ids,
                item.surface_text,
                item.entity_type,
            )
            records.append(
                EntityMention(
                    **self.provenance,
                    evidence=evidence,
                    entity_mention_id=record_id,
                    surface_text=item.surface_text,
                    entity_type=item.entity_type,
                    canonical_entity_id=item.canonical_entity_id,
                    confidence=item.confidence,
                    review_status=item.review_status,
                )
            )
            record_ids[item.record_key] = record_id
        return records, record_ids

    def _compile_temporals(
        self,
    ) -> tuple[list[TemporalExpression], dict[str, str]]:
        records: list[TemporalExpression] = []
        record_ids: dict[str, str] = {}
        for item in self.draft.temporal_expressions:
            evidence = self._evidence(item.evidence_quote_ids)
            evidence_ids = [span.span_id for span in evidence]
            record_id = ids.temporal_expression_id(
                self.packet.document_version_id,
                evidence_ids,
                item.surface_text,
            )
            records.append(
                TemporalExpression(
                    **self.provenance,
                    evidence=evidence,
                    temporal_expression_id=record_id,
                    surface_text=item.surface_text,
                    normalized_value=item.normalized_value,
                    calendar=item.calendar,
                    confidence=item.confidence,
                    review_status=item.review_status,
                )
            )
            record_ids[item.record_key] = record_id
        return records, record_ids

    def _compile_events(
        self,
        entity_ids: Mapping[str, str],
        temporal_ids: Mapping[str, str],
    ) -> tuple[list[EventMention], dict[str, str]]:
        records: list[EventMention] = []
        record_ids: dict[str, str] = {}
        for item in self.draft.event_mentions:
            evidence = self._evidence(item.evidence_quote_ids)
            evidence_ids = [span.span_id for span in evidence]
            record_id = ids.event_mention_id(
                self.packet.document_version_id,
                evidence_ids,
                item.event_type,
            )
            records.append(
                EventMention(
                    **self.provenance,
                    evidence=evidence,
                    event_mention_id=record_id,
                    event_type=item.event_type,
                    entity_mention_ids=_resolve_keys(
                        item.entity_mention_keys,
                        entity_ids,
                        "entity mention",
                    ),
                    place_mention_ids=_resolve_keys(
                        item.place_mention_keys,
                        entity_ids,
                        "place mention",
                    ),
                    temporal_expression_ids=_resolve_keys(
                        item.temporal_expression_keys,
                        temporal_ids,
                        "temporal expression",
                    ),
                    confidence=item.confidence,
                    review_status=item.review_status,
                )
            )
            record_ids[item.record_key] = record_id
        return records, record_ids

    def _resolution_by_fact(self) -> dict[str, OpenSpan]:
        result: dict[str, OpenSpan] = {}
        fact_keys = {item.record_key for item in self.draft.facts}
        for declaration in self.draft.resolved_open_spans:
            incoming = self.incoming.get(declaration.incoming_open_span_id)
            if incoming is None:
                raise DirectDraftError(
                    "resolved_open_spans references a non-incoming OpenSpan: "
                    f"{declaration.incoming_open_span_id}"
                )
            for fact_key in declaration.resolving_fact_keys:
                if fact_key not in fact_keys:
                    raise DirectDraftError(
                        f"resolved OpenSpan references unknown fact key: {fact_key}"
                    )
                result[fact_key] = incoming
        return result

    def _compile_facts(
        self,
        hierarchy: HierarchyState,
        entity_ids: Mapping[str, str],
        temporal_ids: Mapping[str, str],
        resolution_by_fact: Mapping[str, OpenSpan],
    ) -> tuple[list[FactUnit], dict[str, str]]:
        records: list[FactUnit] = []
        record_ids: dict[str, str] = {}
        for item in self.draft.facts:
            selected = self._evidence(item.evidence_quote_ids)
            incoming = resolution_by_fact.get(item.record_key)
            evidence = _merge_evidence(
                [] if incoming is None else incoming.evidence,
                selected,
            )
            if incoming is not None:
                prefix = [span.span_id for span in incoming.evidence]
                if [span.span_id for span in evidence[: len(prefix)]] != prefix:
                    raise DirectDraftError(
                        "resolving Fact evidence cannot preserve incoming "
                        f"OpenSpan prefix: {item.record_key}"
                    )
            evidence_ids = [span.span_id for span in evidence]
            record_id = ids.fact_id(
                self.packet.document_version_id,
                evidence_ids,
                item.canonical_claim,
            )
            hierarchy_node_id = (
                item.hierarchy_node_id or hierarchy.hierarchy_node_id
            )
            records.append(
                FactUnit(
                    **self.provenance,
                    evidence=evidence,
                    fact_id=record_id,
                    canonical_claim=item.canonical_claim,
                    evidence_span_ids=evidence_ids,
                    hierarchy_node_id=hierarchy_node_id,
                    hierarchy_context=(
                        None if hierarchy_node_id is not None else hierarchy
                    ),
                    temporal_expression_ids=_resolve_keys(
                        item.temporal_expression_keys,
                        temporal_ids,
                        "temporal expression",
                    ),
                    entity_mention_ids=_resolve_keys(
                        item.entity_mention_keys,
                        entity_ids,
                        "entity mention",
                    ),
                    place_mention_ids=_resolve_keys(
                        item.place_mention_keys,
                        entity_ids,
                        "place mention",
                    ),
                    topic_labels=item.topic_labels,
                    confidence=item.confidence,
                    review_status=item.review_status,
                    extraction_method=item.extraction_method,
                )
            )
            record_ids[item.record_key] = record_id
        return records, record_ids

    def _compile_open_spans(
        self,
    ) -> tuple[list[OpenSpan], dict[str, str]]:
        continued = {
            item.incoming_open_span_id: item
            for item in self.draft.continued_open_spans
        }
        resolved = {
            item.incoming_open_span_id for item in self.draft.resolved_open_spans
        }
        accounted = set(continued) | resolved
        missing = set(self.incoming) - accounted
        extra = accounted - set(self.incoming)
        if missing:
            raise DirectDraftError(
                f"incoming OpenSpan was not continued or resolved: {sorted(missing)}"
            )
        if extra:
            raise DirectDraftError(
                f"draft references non-incoming OpenSpan: {sorted(extra)}"
            )

        records: list[OpenSpan] = []
        record_ids: dict[str, str] = {}
        for incoming_id, prior in self.incoming.items():
            item = continued.get(incoming_id)
            if item is None:
                continue
            if item.span_kind != prior.span_kind:
                raise DirectDraftError(
                    f"continued OpenSpan changed span_kind: {incoming_id}"
                )
            evidence = _merge_evidence(
                prior.evidence,
                self._evidence(item.evidence_quote_ids),
            )
            prior_ids = [span.span_id for span in prior.evidence]
            if [span.span_id for span in evidence[: len(prior_ids)]] != prior_ids:
                raise DirectDraftError(
                    f"continued OpenSpan cannot preserve evidence prefix: {incoming_id}"
                )
            record = OpenSpan(
                **self.provenance,
                evidence=evidence,
                open_span_id=prior.open_span_id,
                span_kind=prior.span_kind,
                start_page=prior.start_page,
                last_seen_page=max(span.page_number for span in evidence),
                continuation_expected_page=item.continuation_expected_page,
                raw_fragment=item.raw_fragment,
                originating_batch_id=prior.originating_batch_id,
            )
            records.append(record)
            record_ids[item.record_key] = record.open_span_id

        for item in self.draft.new_open_spans:
            evidence = self._evidence(item.evidence_quote_ids)
            start_page = min(span.page_number for span in evidence)
            evidence_ids = [span.span_id for span in evidence]
            record_id = ids.open_span_id(
                self.packet.document_version_id,
                start_page,
                evidence_ids,
                str(item.span_kind),
            )
            record = OpenSpan(
                **self.provenance,
                evidence=evidence,
                open_span_id=record_id,
                span_kind=item.span_kind,
                start_page=start_page,
                last_seen_page=max(span.page_number for span in evidence),
                continuation_expected_page=item.continuation_expected_page,
                raw_fragment=item.raw_fragment,
                originating_batch_id=self.packet.batch_id,
            )
            records.append(record)
            record_ids[item.record_key] = record_id
        return records, record_ids

    def _compile_reviews(
        self,
        local_record_ids: Mapping[str, str],
    ) -> list[ReviewItem]:
        records: list[ReviewItem] = []
        for item in self.draft.review_items:
            evidence = self._evidence(item.evidence_quote_ids)
            evidence_ids = [span.span_id for span in evidence]
            records.append(
                ReviewItem(
                    **self.provenance,
                    evidence=evidence,
                    review_item_id=ids.review_item_id(
                        self.packet.document_version_id,
                        self.packet.batch_id,
                        item.reason_code,
                        item.description,
                        evidence_ids,
                    ),
                    batch_id=self.packet.batch_id,
                    reason_code=item.reason_code,
                    description=item.description,
                    record_ids=_resolve_keys(
                        item.record_keys,
                        local_record_ids,
                        "local record",
                    ),
                    blocking=item.blocking,
                    resolved=False,
                    created_at=self.packet.created_at,
                )
            )
        return records

    def _validate_review_coverage(self) -> None:
        required = {
            item.record_key
            for item in [
                *self.draft.entity_mentions,
                *self.draft.temporal_expressions,
                *self.draft.event_mentions,
                *self.draft.facts,
            ]
            if item.review_status == ReviewStatus.REVIEW_REQUIRED
        }
        linked = {
            record_key
            for item in self.draft.review_items
            if item.blocking
            for record_key in item.record_keys
        }
        missing = required - linked
        if missing:
            raise DirectDraftError(
                "REVIEW_REQUIRED records need a linked blocking review item: "
                f"{sorted(missing)}"
            )


def _resolve_keys(
    keys: Sequence[str],
    mapping: Mapping[str, str],
    kind: str,
) -> list[str]:
    missing = [key for key in keys if key not in mapping]
    if missing:
        raise DirectDraftError(f"unknown {kind} keys: {missing}")
    return [mapping[key] for key in keys]


def _merge_evidence(
    prefix: Sequence[SourceSpan],
    selected: Sequence[SourceSpan],
) -> list[SourceSpan]:
    by_id = {span.span_id: span for span in [*prefix, *selected]}
    return sorted(
        by_id.values(),
        key=lambda span: (
            span.page_number,
            span.start_char,
            span.end_char,
            span.span_id,
        ),
    )


def _find_occurrence(text: str, exact_text: str, occurrence: int) -> int | None:
    """Find a one-based, non-overlapping exact occurrence."""

    cursor = 0
    found = -1
    for _ in range(occurrence):
        found = text.find(exact_text, cursor)
        if found < 0:
            return None
        cursor = found + len(exact_text)
    return found
