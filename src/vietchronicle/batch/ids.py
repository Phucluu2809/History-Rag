"""Deterministic identifiers and canonical content hashes for batch artifacts."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Mapping, Sequence
from pydantic import JsonValue

DOCUMENT_KEY = "dvsktt"
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def canonical_text(value: str) -> str:
    """Return conservative canonical text used only for identity generation.

    This does not replace raw evidence and deliberately does not repair names,
    dates, places, stuck words, variants, or editorial content.
    """

    normalized = unicodedata.normalize("NFC", value)
    return " ".join(normalized.split())


def canonical_json(value: JsonValue) -> str:
    """Serialize JSON-compatible data in a stable UTF-8 representation."""

    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def sha256_text(value: str) -> str:
    """Return the lowercase SHA-256 digest of UTF-8 text."""

    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def content_hash(value: JsonValue) -> str:
    """Return a SHA-256 digest over canonical JSON data."""

    return sha256_text(canonical_json(value))


def deterministic_id(prefix: str, value: JsonValue, *, length: int = 20) -> str:
    """Create a readable deterministic ID from canonical JSON content."""

    return f"{prefix}-{content_hash(value)[:length]}"


def document_id(document_key: str = DOCUMENT_KEY) -> str:
    """Return the stable logical document ID, independent of source versions."""

    if document_key == DOCUMENT_KEY:
        return "document-dvsktt"
    return deterministic_id("document", document_key, length=16)


def document_version_id(logical_document_id: str, source_sha256: str) -> str:
    """Return a source-content-specific document version ID."""

    require_sha256(source_sha256)
    return deterministic_id(
        "document-version",
        [logical_document_id, source_sha256],
        length=20,
    )


def run_id(
    version_id: str,
    start_page: int,
    end_page: int,
    batch_size: int,
    workflow_version: str,
) -> str:
    """Return an idempotent run ID for one bounded workflow range."""

    return deterministic_id(
        "run",
        [version_id, start_page, end_page, batch_size, workflow_version],
        length=20,
    )


def batch_id(start_page: int, end_page: int) -> str:
    """Return the required deterministic batch ID."""

    if start_page < 1 or end_page < start_page:
        raise ValueError("invalid 1-based inclusive batch range")
    return f"batch-{DOCUMENT_KEY}-{start_page:04d}-{end_page:04d}"


def batch_file_stem(start_page: int, end_page: int) -> str:
    """Return the filename stem used for packet and output artifacts."""

    if start_page < 1 or end_page < start_page:
        raise ValueError("invalid 1-based inclusive batch range")
    return f"batch_{start_page:04d}_{end_page:04d}"


def page_id(version_id: str, page_number: int) -> str:
    """Return a deterministic page record ID."""

    return deterministic_id("page", [version_id, page_number])


def source_span_id(
    version_id: str,
    page_number: int,
    start_char: int,
    end_char: int,
    raw_text: str,
) -> str:
    """Return a deterministic page-local evidence span ID."""

    return deterministic_id(
        "span",
        [version_id, page_number, start_char, end_char, sha256_text(raw_text)],
    )


def processing_context_id(version_id: str) -> str:
    """Return the singleton current-context record ID for a source version."""

    return deterministic_id("context", [version_id, "current"])


def batch_context_id(current_batch_id: str, snapshot_hash: str) -> str:
    """Return a deterministic batch-context ID."""

    return deterministic_id("batch-context", [current_batch_id, snapshot_hash])


def batch_output_id(current_batch_id: str) -> str:
    """Return a stable output ID for a batch."""

    return deterministic_id("batch-output", current_batch_id)


def hierarchy_state_id(
    version_id: str,
    structural_values: Sequence[str | None],
    evidence_span_ids: Sequence[str],
) -> str:
    """Return a deterministic structural-context record ID."""

    return deterministic_id(
        "hierarchy",
        [version_id, list(structural_values), list(evidence_span_ids)],
    )


def fact_id(
    version_id: str,
    evidence_span_ids: Sequence[str],
    canonical_claim: str,
) -> str:
    """Return a deterministic FactUnit ID from canonical ordered evidence."""

    return deterministic_id(
        "fact",
        [version_id, list(evidence_span_ids), canonical_text(canonical_claim)],
    )


def entity_mention_id(
    version_id: str,
    evidence_span_ids: Sequence[str],
    surface_text: str,
    entity_type: str,
) -> str:
    """Return a deterministic entity-mention ID."""

    return deterministic_id(
        "entity-mention",
        [version_id, list(evidence_span_ids), surface_text, entity_type],
    )


def temporal_expression_id(
    version_id: str,
    evidence_span_ids: Sequence[str],
    surface_text: str,
) -> str:
    """Return a deterministic temporal-expression ID."""

    return deterministic_id(
        "temporal-expression",
        [version_id, list(evidence_span_ids), surface_text],
    )


def event_mention_id(
    version_id: str,
    evidence_span_ids: Sequence[str],
    event_type: str,
) -> str:
    """Return a deterministic event-mention ID."""

    return deterministic_id(
        "event-mention",
        [version_id, list(evidence_span_ids), event_type],
    )


def open_span_id(
    version_id: str,
    start_page: int,
    evidence_span_ids: Sequence[str],
    span_kind: str,
) -> str:
    """Return a stable ID that persists while a span crosses batches."""

    if not evidence_span_ids:
        raise ValueError("OpenSpan identity requires initial evidence")
    return deterministic_id(
        "open-span",
        [version_id, start_page, evidence_span_ids[0], span_kind],
    )


def issue_id(
    version_id: str,
    current_batch_id: str,
    code: str,
    message: str,
    evidence_span_ids: Sequence[str],
) -> str:
    """Return a deterministic validation-issue ID."""

    return deterministic_id(
        "validation-issue",
        [
            version_id,
            current_batch_id,
            code,
            canonical_text(message),
            list(evidence_span_ids),
        ],
    )


def review_item_id(
    version_id: str,
    current_batch_id: str,
    reason_code: str,
    description: str,
    evidence_span_ids: Sequence[str],
) -> str:
    """Return a deterministic manual-review item ID."""

    return deterministic_id(
        "review-item",
        [
            version_id,
            current_batch_id,
            reason_code,
            canonical_text(description),
            list(evidence_span_ids),
        ],
    )


def artifact_id(current_batch_id: str, artifact_kind: str, artifact_hash: str) -> str:
    """Return a deterministic artifact registration ID."""

    return deterministic_id(
        "artifact",
        [current_batch_id, artifact_kind, artifact_hash],
    )


def snapshot_id(current_batch_id: str, snapshot_hash: str) -> str:
    """Return a deterministic SQLite context-snapshot ID."""

    return deterministic_id("snapshot", [current_batch_id, snapshot_hash])


def checkpoint_id(current_run_id: str) -> str:
    """Return the singleton checkpoint ID for a run."""

    return deterministic_id("checkpoint", current_run_id)


def packet_hash(payload: Mapping[str, JsonValue]) -> str:
    """Hash packet semantics while excluding its creation timestamp and hash."""

    canonical_payload = dict(payload)
    canonical_payload.pop("content_hash", None)
    canonical_payload.pop("created_at", None)
    return content_hash(canonical_payload)


def require_sha256(value: str) -> None:
    """Raise when a value is not a lowercase full SHA-256 digest."""

    if not SHA256_PATTERN.fullmatch(value):
        raise ValueError("source_sha256 must be 64 lowercase hexadecimal characters")
