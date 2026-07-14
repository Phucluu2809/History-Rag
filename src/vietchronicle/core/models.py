"""Strict Pydantic schemas for offline RAG pipeline artifacts."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class StrictBaseModel(BaseModel):
    """Base schema with strict validation defaults."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class ParsedPage(StrictBaseModel):
    """Parsed representation of a single source page."""

    page_number: int = Field(ge=1)
    markdown: str
    char_count: int = Field(ge=0)
    has_table: bool
    has_image: bool


class Section(StrictBaseModel):
    """Canonical hierarchical section extracted from parsed text."""

    section_id: str
    title: str
    volume: str
    hierarchy: list[str]
    clean_text: str
    char_count: int = Field(ge=0)
    page_range: tuple[int, int]
    is_duplicate: bool


class FactUnit(StrictBaseModel):
    """Atomic historical fact with provenance and confidence metadata."""

    fact_id: str
    section_id: str
    summary: str
    time_text: str
    year_ce: int | None
    dynasty: str
    emperor: str
    entities: list[str]
    evidence_quote: str
    event_type: str
    confidence: float = Field(ge=0.0, le=1.0)


class Entity(StrictBaseModel):
    """Knowledge graph entity normalized across fact units."""

    entity_id: str
    name: str
    aliases: list[str]
    entity_type: str
    dynasty: str | None
    properties: dict[str, Any]
    fact_ids: list[str]


class Relation(StrictBaseModel):
    """Knowledge graph relation grounded in a fact unit."""

    subject_id: str
    predicate: str
    object_id: str
    fact_id: str
    confidence: float = Field(ge=0.0, le=1.0)


class Manifest(StrictBaseModel):
    """Retrieval manifest for a coherent historical topic cluster."""

    manifest_id: str
    title: str
    summary: str
    keywords: list[str]
    fact_ids: list[str]
    time_range: dict[str, Any]
    dynasty: str | None
    emperor: str | None