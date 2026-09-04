"""Extract a conservative volume hierarchy from the printed table of contents."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Literal

from pydantic import Field, model_validator

from vietchronicle.batch import ids
from vietchronicle.batch.models import BatchPacket, PagePayload, StrictModel

TOC_SCHEMA_VERSION = "0.1-prototype"
_ENTRY_PATTERN = re.compile(
    r"DVSK\s+"
    r"(Ngoại\s+Kỷ\s+Toàn\s+Thư|Bản\s+Kỷ\s+Toàn\s+Thư|"
    r"Bản\s+Kỷ\s+Thực\s+Lục|Bản\s+Kỷ\s+Tục\s+Biên)"
    r"\s+(\d+)\s*:?\s*",
    re.IGNORECASE,
)
_PERIOD_PATTERN = re.compile(r"\(([^()]*(?:TCN|\d{3,4})[^()]*)\)")
_PART_PATTERN = re.compile(r"Phần\s+(\d+)", re.IGNORECASE)


class TocVolumeEntry(StrictModel):
    """One source-backed volume entry read from the table of contents."""

    entry_id: str = Field(min_length=1)
    series: str = Field(min_length=1)
    volume_number: int = Field(ge=1)
    description: str = Field(min_length=1)
    period_text: str | None = None
    part_numbers: list[int] = Field(default_factory=list)
    source_pages: list[int] = Field(min_length=1)
    evidence_span_ids: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_entry(self) -> TocVolumeEntry:
        """Require stable identity and ordered source references."""

        expected = ids.deterministic_id(
            "toc-volume",
            [self.series, self.volume_number, self.description],
        )
        if self.entry_id != expected:
            raise ValueError(f"non-deterministic entry_id; expected {expected}")
        if self.source_pages != sorted(set(self.source_pages)):
            raise ValueError("source_pages must be unique and ordered")
        if len(self.evidence_span_ids) != len(set(self.evidence_span_ids)):
            raise ValueError("evidence_span_ids must be unique")
        return self


class TocHierarchy(StrictModel):
    """A non-canonical structural prototype derived only from TOC evidence."""

    schema_version: Literal["0.1-prototype"] = TOC_SCHEMA_VERSION
    status: Literal["PROTOTYPE"] = "PROTOTYPE"
    hierarchy_id: str = Field(min_length=1)
    document_id: str = Field(min_length=1)
    document_version_id: str = Field(min_length=1)
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    book_title: str = "Đại Việt Sử Ký Toàn Thư"
    toc_physical_pages: list[int] = Field(min_length=1)
    source_packet_hashes: list[str] = Field(min_length=1)
    volumes: list[TocVolumeEntry] = Field(min_length=1)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_hierarchy(self) -> TocHierarchy:
        """Reject duplicate volumes and non-deterministic hierarchy identity."""

        keys = [(entry.series, entry.volume_number) for entry in self.volumes]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate series/volume entry")
        expected = ids.deterministic_id(
            "toc-hierarchy",
            [self.document_version_id, [entry.entry_id for entry in self.volumes]],
        )
        if self.hierarchy_id != expected:
            raise ValueError(f"non-deterministic hierarchy_id; expected {expected}")
        return self


def extract_toc_hierarchy(
    packets: Sequence[BatchPacket],
    *,
    start_page: int,
    end_page: int,
) -> TocHierarchy:
    """Build a conservative TOC hierarchy from already-prepared packets.

    Args:
        packets: Validated batch packets containing the requested physical pages.
        start_page: First physical TOC page, inclusive.
        end_page: Last physical TOC page, inclusive.

    Returns:
        A strict prototype hierarchy retaining page and SourceSpan references.

    Raises:
        ValueError: If provenance conflicts, pages are absent, or no entries exist.
    """

    if not packets:
        raise ValueError("at least one packet is required")
    if end_page < start_page:
        raise ValueError("end_page must be >= start_page")

    first = packets[0]
    pages: dict[int, PagePayload] = {}
    packet_hashes: list[str] = []
    for packet in packets:
        if (
            packet.document_id != first.document_id
            or packet.document_version_id != first.document_version_id
            or packet.source_sha256 != first.source_sha256
        ):
            raise ValueError("packet provenance mismatch")
        if packet.content_hash not in packet_hashes:
            packet_hashes.append(packet.content_hash)
        for page in [*packet.context_before, *packet.target_pages, *packet.context_after]:
            if not start_page <= page.page_number <= end_page:
                continue
            existing = pages.get(page.page_number)
            if existing is not None and existing != page:
                raise ValueError(f"conflicting payload for physical page {page.page_number}")
            pages[page.page_number] = page

    wanted = list(range(start_page, end_page + 1))
    missing = [page_number for page_number in wanted if page_number not in pages]
    if missing:
        raise ValueError(f"missing TOC physical pages: {missing}")

    ordered_pages = [pages[page_number] for page_number in wanted]
    combined, bounds = _combine_pages(ordered_pages)
    matches = list(_ENTRY_PATTERN.finditer(combined))
    if not matches:
        raise ValueError("no deterministic DVSK volume entries found")

    entries: list[TocVolumeEntry] = []
    for index, match in enumerate(matches):
        block_end = matches[index + 1].start() if index + 1 < len(matches) else len(combined)
        description = _canonical_whitespace(combined[match.end() : block_end])
        if not description:
            raise ValueError(f"empty TOC description after entry {index + 1}")
        series = _canonical_whitespace(match.group(1)).title()
        volume_number = int(match.group(2))
        evidence_pages = _overlapping_pages(match.start(), block_end, bounds)
        evidence_ids = [
            span.span_id
            for page in ordered_pages
            if page.page_number in evidence_pages
            for span in page.source_spans
        ]
        periods = _PERIOD_PATTERN.findall(description)
        entry_id = ids.deterministic_id(
            "toc-volume", [series, volume_number, description]
        )
        entries.append(
            TocVolumeEntry(
                entry_id=entry_id,
                series=series,
                volume_number=volume_number,
                description=description,
                period_text=periods[-1].strip() if periods else None,
                part_numbers=sorted({int(value) for value in _PART_PATTERN.findall(description)}),
                source_pages=evidence_pages,
                evidence_span_ids=evidence_ids,
            )
        )

    hierarchy_id = ids.deterministic_id(
        "toc-hierarchy",
        [first.document_version_id, [entry.entry_id for entry in entries]],
    )
    return TocHierarchy(
        hierarchy_id=hierarchy_id,
        document_id=first.document_id,
        document_version_id=first.document_version_id,
        source_sha256=first.source_sha256,
        toc_physical_pages=wanted,
        source_packet_hashes=packet_hashes,
        volumes=entries,
        warnings=[
            "Prototype only; it is not a canonical hierarchy publication.",
            "Period text is preserved verbatim and is not normalized into historical years.",
            "Descriptions may contain ebook part labels and require review before graph export.",
        ],
    )


def _combine_pages(pages: Sequence[PagePayload]) -> tuple[str, list[tuple[int, int, int]]]:
    """Join page text while retaining combined character bounds."""

    parts: list[str] = []
    bounds: list[tuple[int, int, int]] = []
    cursor = 0
    for page in pages:
        if parts:
            parts.append("\n")
            cursor += 1
        start = cursor
        parts.append(page.raw_text)
        cursor += len(page.raw_text)
        bounds.append((page.page_number, start, cursor))
    return "".join(parts), bounds


def _overlapping_pages(
    start: int, end: int, bounds: Sequence[tuple[int, int, int]]
) -> list[int]:
    """Return physical pages overlapped by a combined-text interval."""

    return [page for page, page_start, page_end in bounds if start < page_end and end > page_start]


def _canonical_whitespace(value: str) -> str:
    """Collapse layout whitespace without changing source characters."""

    return " ".join(value.split())
