"""Export the TOC structural hierarchy as a rebuildable Neo4j import bundle."""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from collections.abc import Iterable, Sequence
from pathlib import Path

from pydantic import Field

from vietchronicle.batch import ids
from vietchronicle.batch.io import atomic_write_bytes, atomic_write_model, sha256_file
from vietchronicle.batch.models import BatchPacket, PagePayload, SourceSpan, StrictModel
from vietchronicle.structure.pdf_navigation import (
    TocNavigationMap,
    TocSectionDestination,
    TocVolumeDestination,
)
from vietchronicle.structure.toc import TocHierarchy

GRAPH_SCHEMA_VERSION = "0.1-prototype"


class GraphProjectionManifest(StrictModel):
    """Content manifest for a deterministic, non-canonical Neo4j bundle."""

    schema_version: str = GRAPH_SCHEMA_VERSION
    status: str = "PROTOTYPE"
    projection_id: str = Field(min_length=1)
    hierarchy_id: str = Field(min_length=1)
    navigation_map_id: str | None = None
    document_id: str = Field(min_length=1)
    document_version_id: str = Field(min_length=1)
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    node_counts: dict[str, int]
    relationship_counts: dict[str, int]
    files: dict[str, str]
    warnings: list[str]


def export_toc_neo4j_bundle(
    hierarchy: TocHierarchy,
    packets: Sequence[BatchPacket],
    output_dir: Path,
    navigation: TocNavigationMap | None = None,
) -> GraphProjectionManifest:
    """Write deterministic CSV and Cypher files for the structural TOC graph."""

    pages, spans = _collect_evidence(hierarchy, packets)
    destination_by_entry = _destination_index(hierarchy, navigation)
    book_id = ids.deterministic_id("graph-book", hierarchy.document_version_id)
    view_kind = "NAVIGATION_TOC" if navigation is not None else "PRINTED_TOC"
    view_id = ids.deterministic_id(
        "graph-structural-view",
        [hierarchy.document_version_id, hierarchy.hierarchy_id, view_kind],
    )
    series_ids: dict[str, str] = {}
    for entry in hierarchy.volumes:
        series_ids.setdefault(
            entry.series,
            ids.deterministic_id(
                "graph-series", [view_id, entry.series]
            ),
        )
    sections = navigation.sections if navigation is not None else []

    csv_files: dict[str, tuple[list[str], Iterable[Iterable[object]]]] = {
        "books.csv": (
            ["id", "title", "document_id", "document_version_id", "source_sha256"],
            [[book_id, hierarchy.book_title, hierarchy.document_id, hierarchy.document_version_id, hierarchy.source_sha256]],
        ),
        "structural_views.csv": (
            ["id", "name", "kind", "hierarchy_id", "navigation_map_id"],
            [[
                view_id,
                "Ebook navigation TOC" if navigation is not None else "Printed TOC",
                view_kind,
                hierarchy.hierarchy_id,
                navigation.navigation_map_id if navigation is not None else "",
            ]],
        ),
        "series.csv": (
            ["id", "name", "view_id"],
            [[series_id, name, view_id] for name, series_id in series_ids.items()],
        ),
        "volumes.csv": (
            [
                "id",
                "series",
                "number",
                "description",
                "period_text",
                "source_pages",
                "page_start",
                "page_end",
                "destination_pages",
            ],
            [
                [
                    entry.entry_id,
                    entry.series,
                    entry.volume_number,
                    entry.description,
                    entry.period_text or "",
                    "|".join(str(page) for page in entry.source_pages),
                    destination_by_entry[entry.entry_id].page_start
                    if entry.entry_id in destination_by_entry
                    else "",
                    (
                        destination_by_entry[entry.entry_id].page_end
                        if destination_by_entry[entry.entry_id].page_end is not None
                        else ""
                    )
                    if entry.entry_id in destination_by_entry else "",
                    "|".join(
                        str(page)
                        for page in destination_by_entry[entry.entry_id].destination_pages
                    )
                    if entry.entry_id in destination_by_entry
                    else "",
                ]
                for entry in hierarchy.volumes
            ],
        ),
        "sections.csv": (
            ["id", "volume_id", "kind", "number", "title", "page_start", "page_end"],
            [
                [
                    section.section_id,
                    section.entry_id,
                    section.kind,
                    section.number,
                    section.title,
                    section.page_start,
                    section.page_end if section.page_end is not None else "",
                ]
                for section in sections
            ],
        ),
        "pages.csv": (
            ["id", "physical_page"],
            [[pages[number].page_id, number] for number in sorted(pages)],
        ),
        "source_spans.csv": (
            ["id", "physical_page", "start_char", "end_char", "raw_text"],
            [
                [span.span_id, span.page_number, span.start_char, span.end_char, span.raw_text]
                for span in sorted(spans.values(), key=lambda value: (value.page_number, value.start_char))
            ],
        ),
        "has_view.csv": (
            ["from_id", "to_id"],
            [[book_id, view_id]],
        ),
        "has_series.csv": (
            ["from_id", "to_id"],
            [[view_id, series_id] for series_id in series_ids.values()],
        ),
        "has_volume.csv": (
            ["from_id", "to_id"],
            [[series_ids[entry.series], entry.entry_id] for entry in hierarchy.volumes],
        ),
        "has_page.csv": (
            ["from_id", "to_id"],
            [[book_id, pages[number].page_id] for number in sorted(pages)],
        ),
        "span_on_page.csv": (
            ["from_id", "to_id"],
            [[span.span_id, pages[span.page_number].page_id] for span in spans.values()],
        ),
        "volume_supported_by.csv": (
            ["from_id", "to_id"],
            [
                [entry.entry_id, span_id]
                for entry in hierarchy.volumes
                for span_id in entry.evidence_span_ids
            ],
        ),
        "next_volume.csv": (
            ["from_id", "to_id"],
            _next_volume_rows(hierarchy),
        ),
        "has_section.csv": (
            ["from_id", "to_id"],
            [[section.entry_id, section.section_id] for section in sections],
        ),
        "next_section.csv": (
            ["from_id", "to_id"],
            _next_section_rows(sections),
        ),
        "section_supported_by.csv": (
            ["from_id", "to_id"],
            [
                [section.section_id, span_id]
                for section in sections
                for span_id in section.evidence_span_ids
            ],
        ),
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    file_hashes: dict[str, str] = {}
    for name, (headers, rows) in csv_files.items():
        path = output_dir / name
        atomic_write_bytes(path, _csv_bytes(headers, rows))
        file_hashes[name] = sha256_file(path)

    cypher_path = output_dir / "import.cypher"
    atomic_write_bytes(cypher_path, _IMPORT_CYPHER.encode("utf-8"))
    file_hashes[cypher_path.name] = sha256_file(cypher_path)

    node_counts = {
        "Book": 1,
        "StructuralView": 1,
        "Series": len(series_ids),
        "Volume": len(hierarchy.volumes),
        "Section": len(sections),
        "Page": len(pages),
        "SourceSpan": len(spans),
    }
    relationship_counts = {
        "HAS_VIEW": 1,
        "HAS_SERIES": len(series_ids),
        "HAS_VOLUME": len(hierarchy.volumes),
        "HAS_SECTION": len(sections),
        "HAS_PAGE": len(pages),
        "ON_PAGE": len(spans),
        "SUPPORTED_BY": (
            sum(len(entry.evidence_span_ids) for entry in hierarchy.volumes)
            + sum(len(section.evidence_span_ids) for section in sections)
        ),
        "NEXT_VOLUME": len(_next_volume_rows(hierarchy)),
        "NEXT_SECTION": len(_next_section_rows(sections)),
    }
    projection_id = ids.deterministic_id(
        "neo4j-projection",
        [hierarchy.hierarchy_id, node_counts, relationship_counts, file_hashes],
    )
    manifest = GraphProjectionManifest(
        projection_id=projection_id,
        hierarchy_id=hierarchy.hierarchy_id,
        navigation_map_id=navigation.navigation_map_id if navigation else None,
        document_id=hierarchy.document_id,
        document_version_id=hierarchy.document_version_id,
        source_sha256=hierarchy.source_sha256,
        node_counts=node_counts,
        relationship_counts=relationship_counts,
        files=file_hashes,
        warnings=[
            "Derived projection only; SQLite and validated JSON remain authoritative.",
            "Copy this directory into Neo4j's import directory before running import.cypher.",
            "This bundle contains structural TOC nodes only, not canonical events.",
        ],
    )
    atomic_write_model(output_dir / "manifest.json", manifest)
    return manifest


def _destination_index(
    hierarchy: TocHierarchy, navigation: TocNavigationMap | None
) -> dict[str, TocVolumeDestination]:
    """Validate and index optional PDF navigation destinations."""

    if navigation is None:
        return {}
    if (
        navigation.hierarchy_id != hierarchy.hierarchy_id
        or navigation.document_version_id != hierarchy.document_version_id
        or navigation.source_sha256 != hierarchy.source_sha256
    ):
        raise ValueError("navigation map provenance differs from TOC hierarchy")
    return {destination.entry_id: destination for destination in navigation.destinations}


def _collect_evidence(
    hierarchy: TocHierarchy, packets: Sequence[BatchPacket]
) -> tuple[dict[int, PagePayload], dict[str, SourceSpan]]:
    """Resolve hierarchy evidence IDs against same-source packet pages."""

    pages: dict[int, PagePayload] = {}
    spans: dict[str, SourceSpan] = {}
    for packet in packets:
        if (
            packet.document_id != hierarchy.document_id
            or packet.document_version_id != hierarchy.document_version_id
            or packet.source_sha256 != hierarchy.source_sha256
        ):
            raise ValueError("packet provenance differs from TOC hierarchy")
        for page in [*packet.context_before, *packet.target_pages, *packet.context_after]:
            if page.page_number not in hierarchy.toc_physical_pages:
                continue
            existing = pages.get(page.page_number)
            if existing is not None and existing != page:
                raise ValueError(f"conflicting payload for physical page {page.page_number}")
            pages[page.page_number] = page
            for span in page.source_spans:
                spans[span.span_id] = span

    missing_pages = sorted(set(hierarchy.toc_physical_pages) - set(pages))
    if missing_pages:
        raise ValueError(f"missing hierarchy source pages: {missing_pages}")
    required_spans = {
        span_id for entry in hierarchy.volumes for span_id in entry.evidence_span_ids
    }
    missing_spans = sorted(required_spans - set(spans))
    if missing_spans:
        raise ValueError(f"missing hierarchy evidence spans: {missing_spans}")
    return pages, {span_id: spans[span_id] for span_id in sorted(required_spans)}


def _next_volume_rows(hierarchy: TocHierarchy) -> list[list[str]]:
    """Build within-series volume ordering edges."""

    grouped: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for entry in hierarchy.volumes:
        grouped[entry.series].append((entry.volume_number, entry.entry_id))
    rows: list[list[str]] = []
    for entries in grouped.values():
        ordered = sorted(entries)
        rows.extend([[left[1], right[1]] for left, right in zip(ordered, ordered[1:])])
    return rows


def _next_section_rows(
    sections: Sequence[TocSectionDestination],
) -> list[list[str]]:
    """Build within-volume ordering edges for explicit ebook parts."""

    grouped: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for section in sections:
        grouped[section.entry_id].append((section.number, section.section_id))
    rows: list[list[str]] = []
    for entries in grouped.values():
        ordered = sorted(entries)
        rows.extend([[left[1], right[1]] for left, right in zip(ordered, ordered[1:])])
    return rows


def _csv_bytes(headers: list[str], rows: Iterable[Iterable[object]]) -> bytes:
    """Serialize stable UTF-8 CSV accepted by Neo4j LOAD CSV."""

    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(headers)
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


_IMPORT_CYPHER = """// Run with: cypher-shell -f import.cypher
CREATE CONSTRAINT book_id IF NOT EXISTS FOR (n:Book) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT structural_view_id IF NOT EXISTS FOR (n:StructuralView) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT series_id IF NOT EXISTS FOR (n:Series) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT volume_id IF NOT EXISTS FOR (n:Volume) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT section_id IF NOT EXISTS FOR (n:Section) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT page_id IF NOT EXISTS FOR (n:Page) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT source_span_id IF NOT EXISTS FOR (n:SourceSpan) REQUIRE n.id IS UNIQUE;

LOAD CSV WITH HEADERS FROM 'file:///books.csv' AS row
MERGE (n:Book {id: row.id}) SET n.title=row.title, n.document_id=row.document_id,
 n.document_version_id=row.document_version_id, n.source_sha256=row.source_sha256;
LOAD CSV WITH HEADERS FROM 'file:///structural_views.csv' AS row
MERGE (n:StructuralView {id: row.id}) SET n.name=row.name, n.kind=row.kind,
 n.hierarchy_id=row.hierarchy_id,
 n.navigation_map_id=CASE row.navigation_map_id WHEN '' THEN null ELSE row.navigation_map_id END;
LOAD CSV WITH HEADERS FROM 'file:///series.csv' AS row
MERGE (n:Series {id: row.id}) SET n.name=row.name, n.view_id=row.view_id;
LOAD CSV WITH HEADERS FROM 'file:///volumes.csv' AS row
MERGE (n:Volume {id: row.id}) SET n.series=row.series, n.number=toInteger(row.number),
 n.description=row.description, n.period_text=CASE row.period_text WHEN '' THEN null ELSE row.period_text END,
 n.source_pages=split(row.source_pages, '|'),
 n.page_start=CASE row.page_start WHEN '' THEN null ELSE toInteger(row.page_start) END,
 n.page_end=CASE row.page_end WHEN '' THEN null ELSE toInteger(row.page_end) END,
 n.destination_pages=CASE row.destination_pages WHEN '' THEN [] ELSE [value IN split(row.destination_pages, '|') | toInteger(value)] END;
LOAD CSV WITH HEADERS FROM 'file:///sections.csv' AS row
MERGE (n:Section {id: row.id}) SET n.volume_id=row.volume_id, n.kind=row.kind,
 n.number=toInteger(row.number), n.title=row.title, n.page_start=toInteger(row.page_start),
 n.page_end=CASE row.page_end WHEN '' THEN null ELSE toInteger(row.page_end) END;
LOAD CSV WITH HEADERS FROM 'file:///pages.csv' AS row
MERGE (n:Page {id: row.id}) SET n.physical_page=toInteger(row.physical_page);
LOAD CSV WITH HEADERS FROM 'file:///source_spans.csv' AS row
MERGE (n:SourceSpan {id: row.id}) SET n.physical_page=toInteger(row.physical_page),
 n.start_char=toInteger(row.start_char), n.end_char=toInteger(row.end_char), n.raw_text=row.raw_text;

LOAD CSV WITH HEADERS FROM 'file:///has_view.csv' AS row
MATCH (a:Book {id:row.from_id}), (b:StructuralView {id:row.to_id}) MERGE (a)-[:HAS_VIEW]->(b);
LOAD CSV WITH HEADERS FROM 'file:///has_series.csv' AS row
MATCH (a:StructuralView {id:row.from_id}), (b:Series {id:row.to_id}) MERGE (a)-[:HAS_SERIES]->(b);
LOAD CSV WITH HEADERS FROM 'file:///has_volume.csv' AS row
MATCH (a:Series {id:row.from_id}), (b:Volume {id:row.to_id}) MERGE (a)-[:HAS_VOLUME]->(b);
LOAD CSV WITH HEADERS FROM 'file:///has_page.csv' AS row
MATCH (a:Book {id:row.from_id}), (b:Page {id:row.to_id}) MERGE (a)-[:HAS_PAGE]->(b);
LOAD CSV WITH HEADERS FROM 'file:///span_on_page.csv' AS row
MATCH (a:SourceSpan {id:row.from_id}), (b:Page {id:row.to_id}) MERGE (a)-[:ON_PAGE]->(b);
LOAD CSV WITH HEADERS FROM 'file:///volume_supported_by.csv' AS row
MATCH (a:Volume {id:row.from_id}), (b:SourceSpan {id:row.to_id}) MERGE (a)-[:SUPPORTED_BY]->(b);
LOAD CSV WITH HEADERS FROM 'file:///next_volume.csv' AS row
MATCH (a:Volume {id:row.from_id}), (b:Volume {id:row.to_id}) MERGE (a)-[:NEXT_VOLUME]->(b);
LOAD CSV WITH HEADERS FROM 'file:///has_section.csv' AS row
MATCH (a:Volume {id:row.from_id}), (b:Section {id:row.to_id}) MERGE (a)-[:HAS_SECTION]->(b);
LOAD CSV WITH HEADERS FROM 'file:///next_section.csv' AS row
MATCH (a:Section {id:row.from_id}), (b:Section {id:row.to_id}) MERGE (a)-[:NEXT_SECTION]->(b);
LOAD CSV WITH HEADERS FROM 'file:///section_supported_by.csv' AS row
MATCH (a:Section {id:row.from_id}), (b:SourceSpan {id:row.to_id}) MERGE (a)-[:SUPPORTED_BY]->(b);
"""
