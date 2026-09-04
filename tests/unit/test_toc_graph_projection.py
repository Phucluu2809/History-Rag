"""Tests for the rebuildable Neo4j TOC projection."""

from __future__ import annotations

import csv
from pathlib import Path

from tests.unit.batch_factories import initialize_fake_workflow, prepare_workflow
from vietchronicle.batch import ids
from vietchronicle.graph.toc_projection import export_toc_neo4j_bundle
from vietchronicle.structure.pdf_navigation import (
    TocNavigationMap,
    TocSectionDestination,
    TocVolumeDestination,
)
from vietchronicle.structure.toc import extract_toc_hierarchy


def _rows(path: Path) -> list[dict[str, str]]:
    """Read a generated UTF-8 CSV fixture."""

    with path.open("r", encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def test_export_toc_neo4j_bundle_is_deterministic_and_linked(tmp_path: Path) -> None:
    """Create source-backed graph nodes and idempotent relationship inputs."""

    fixture = initialize_fake_workflow(
        tmp_path / "workflow", start_page=1, end_page=2, batch_size=2
    )
    fixture.reader._page_text.update(
        {
            1: "DVSK Ngoại Kỷ Toàn Thư 1: Hồng Bàng",
            2: "DVSK Ngoại Kỷ Toàn Thư 2: Nhà Triệu (207 - 110 TCN)",
            3: "context",
        }
    )
    prepared = prepare_workflow(fixture)
    hierarchy = extract_toc_hierarchy(
        [prepared.packet], start_page=1, end_page=2
    )
    output = tmp_path / "graph"

    first = export_toc_neo4j_bundle(hierarchy, [prepared.packet], output)
    second = export_toc_neo4j_bundle(hierarchy, [prepared.packet], output)

    assert first == second
    assert first.node_counts == {
        "Book": 1,
        "StructuralView": 1,
        "Series": 1,
        "Volume": 2,
        "Section": 0,
        "Page": 2,
        "SourceSpan": 2,
    }
    assert first.relationship_counts["SUPPORTED_BY"] == 2
    assert len(_rows(output / "has_volume.csv")) == 2
    assert len(_rows(output / "next_volume.csv")) == 1
    assert "CREATE CONSTRAINT" in (output / "import.cypher").read_text("utf-8")


def test_export_toc_sections_under_navigation_view(tmp_path: Path) -> None:
    """Place explicit ebook parts below a view-specific volume."""

    fixture = initialize_fake_workflow(
        tmp_path / "workflow", start_page=1, end_page=1, batch_size=1
    )
    fixture.reader._page_text.update(
        {
            1: "DVSK Bản Kỷ Toàn Thư 5: Nhà Trần ... Phần 1 ... Phần 2",
            2: "context",
        }
    )
    prepared = prepare_workflow(fixture)
    hierarchy = extract_toc_hierarchy(
        [prepared.packet], start_page=1, end_page=1
    )
    entry = hierarchy.volumes[0]
    volume = TocVolumeDestination(
        entry_id=entry.entry_id,
        toc_link_page=1,
        destination_pages=[477, 534],
        page_start=477,
        page_end=602,
    )
    sections = [
        TocSectionDestination(
            section_id=ids.deterministic_id(
                "toc-section", [entry.entry_id, "EBOOK_PART", number, start, end]
            ),
            entry_id=entry.entry_id,
            number=number,
            title=f"Phần {number}",
            page_start=start,
            page_end=end,
            evidence_span_ids=entry.evidence_span_ids,
        )
        for number, start, end in [(1, 477, 533), (2, 534, 602)]
    ]
    navigation = TocNavigationMap(
        navigation_map_id=ids.deterministic_id(
            "toc-navigation",
            [
                hierarchy.hierarchy_id,
                [volume.model_dump(mode="json")],
                [section.model_dump(mode="json") for section in sections],
            ],
        ),
        hierarchy_id=hierarchy.hierarchy_id,
        document_id=hierarchy.document_id,
        document_version_id=hierarchy.document_version_id,
        source_sha256=hierarchy.source_sha256,
        source_page_count=700,
        toc_physical_pages=[1],
        destinations=[volume],
        sections=sections,
    )

    manifest = export_toc_neo4j_bundle(
        hierarchy,
        [prepared.packet],
        tmp_path / "graph",
        navigation,
    )

    assert manifest.node_counts["StructuralView"] == 1
    assert manifest.node_counts["Section"] == 2
    assert manifest.relationship_counts["HAS_SECTION"] == 2
    assert manifest.relationship_counts["NEXT_SECTION"] == 1
    assert len(_rows(tmp_path / "graph" / "has_view.csv")) == 1
