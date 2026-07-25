"""Stable ID helpers. Deterministic IDs preserve provenance across rebuilds."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from typing import Any


def _canonical(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, Mapping | Sequence):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return str(value)


def stable_id(prefix: str, value: Any, *, length: int = 16) -> str:
    digest = hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()[:length]
    return f"{prefix}_{digest}"


def create_document_id(filename: str, checksum: str) -> str:
    return stable_id("doc", {"filename": filename, "checksum": checksum})


def create_page_id(document_id: str, page_number: int) -> str:
    return stable_id("page", {"document_id": document_id, "page": page_number})


def create_word_box_id(document_id: str, page_number: int, word_index: int, text: str) -> str:
    return stable_id("word", [document_id, page_number, word_index, text])


def create_source_span_id(document_id: str, page_number: int, text: str) -> str:
    return create_source_span_id_v2(document_id, page_number, page_number, text)


def create_source_span_id_v2(document_id: str, page_start: int, page_end: int, raw_text: str) -> str:
    return stable_id("span", [document_id, page_start, page_end, raw_text])


def create_entity_id(name: str, entity_type: str = "unknown") -> str:
    return stable_id("ent", [entity_type, name])


def create_entity_mention_id(source_span_id: str, entity_id: str, text: str) -> str:
    return stable_id("emention", [source_span_id, entity_id, text])


def create_temporal_record_id(source_span_id: str, text: str) -> str:
    return stable_id("time", [source_span_id, text])


def create_event_mention_id(source_span_ids: list[str], event_type: str, title_hint: str = "") -> str:
    return stable_id("evm", [source_span_ids, event_type, title_hint])


def create_canonical_event_id(title: str, year_start: int | None, event_type: str) -> str:
    return stable_id("event", [event_type, year_start, title])


def create_fact_unit_id(source_span_ids: list[str], claim: str) -> str:
    return stable_id("fact", [source_span_ids, claim])


def create_manifest_id(hierarchy_node_id: str, prompt_version: str) -> str:
    return stable_id("manifest", [hierarchy_node_id, prompt_version])


def create_query_id(query: str) -> str:
    return stable_id("q", query, length=12)
