"""Shared enums for VietChronicle v2 architecture."""

from enum import StrEnum


class ExtractionStatus(StrEnum):
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"
    SKIPPED = "skipped"


class PipelineStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    ABSTAINED = "abstained"


class SourceType(StrEnum):
    PRIMARY_TEXT = "primary_text"
    HISTORICAL_NARRATIVE = "historical_narrative"
    HISTORIAN_COMMENTARY = "historian_commentary"
    LATER_REFERENCE = "later_reference"
    EDITORIAL_NOTE = "editorial_note"
    FOOTNOTE = "footnote"
    INDEX_REFERENCE = "index_reference"
    MANIFEST_SUMMARY = "manifest_summary"


class MentionRole(StrEnum):
    PRIMARY_ACCOUNT = "primary_account"
    HISTORIAN_COMMENTARY = "historian_commentary"
    LATER_REFERENCE = "later_reference"
    EDITORIAL_NOTE = "editorial_note"
    INDEX_REFERENCE = "index_reference"


class EntityType(StrEnum):
    PERSON = "person"
    PLACE = "place"
    DYNASTY = "dynasty"
    RULER = "ruler"
    OFFICE = "office"
    GROUP = "group"
    WORK = "work"
    UNKNOWN = "unknown"


class EventType(StrEnum):
    BATTLE = "battle"
    ACCESSION = "accession"
    DEATH = "death"
    BIRTH = "birth"
    APPOINTMENT = "appointment"
    REBELLION = "rebellion"
    DIPLOMACY = "diplomacy"
    LAW = "law"
    NATURAL_EVENT = "natural_event"
    COMMENTARY = "commentary"
    OTHER = "other"


class CanonicalizationStatus(StrEnum):
    CANONICAL = "canonical"
    CANDIDATE = "candidate"
    AMBIGUOUS = "ambiguous"
    NEEDS_REVIEW = "needs_review"
    REJECTED = "rejected"


class QueryMode(StrEnum):
    SINGLE_ANSWER = "single_answer"
    LIST_QUERY = "list_query"
    AGGREGATION = "aggregation"
    COMPARISON = "comparison"
    TIMELINE = "timeline"
    SOURCE_COMMENTARY = "source_commentary"
    UNANSWERABLE = "unanswerable"


class RetrieverType(StrEnum):
    BM25 = "bm25"
    DENSE = "dense"
    MENTION = "mention"
    TEMPORAL = "temporal"
    EVENT = "event"
    FOOTNOTE = "footnote"
    HIERARCHY = "hierarchy"


class CoverageStatus(StrEnum):
    COMPLETE_FOR_INDEXED_CORPUS = "complete_for_indexed_corpus"
    LIKELY_COMPLETE = "likely_complete"
    INCOMPLETE = "incomplete"
    AMBIGUOUS = "ambiguous"


class ClaimStatus(StrEnum):
    SUPPORTED = "supported"
    PARTIALLY_SUPPORTED = "partially_supported"
    CONTRADICTED = "contradicted"
    NOT_FOUND = "not_found"
