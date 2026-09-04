"""Tests for embedded PDF TOC destination mapping."""

from __future__ import annotations

from tests.unit.batch_factories import initialize_fake_workflow, prepare_workflow
from vietchronicle.structure.pdf_navigation import (
    _derive_sections,
    _map_trailing_groups,
    _section_alignment_warnings,
)
from vietchronicle.structure.toc import extract_toc_hierarchy


def test_map_trailing_link_groups_to_volume_ranges(tmp_path) -> None:
    """Ignore preceding document links and retain same-line part destinations."""

    fixture = initialize_fake_workflow(
        tmp_path, start_page=1, end_page=2, batch_size=2
    )
    fixture.reader._page_text.update(
        {
            1: "DVSK Ngoại Kỷ Toàn Thư 1: Hồng Bàng",
            2: "DVSK Ngoại Kỷ Toàn Thư 2: Nhà Triệu",
            3: "context",
        }
    )
    prepared = prepare_workflow(fixture)
    hierarchy = extract_toc_hierarchy(
        [prepared.packet], start_page=1, end_page=2
    )

    mapped = _map_trailing_groups(
        hierarchy,
        [(1, [10]), (1, [25]), (2, [45, 50])],
    )

    assert mapped[0].page_start == 25
    assert mapped[0].page_end == 44
    assert mapped[1].destination_pages == [45, 50]
    assert mapped[1].page_end is None


def test_derive_sections_uses_matching_part_labels_and_destinations(tmp_path) -> None:
    """Turn explicit TOC part links into precise structural section ranges."""

    fixture = initialize_fake_workflow(
        tmp_path, start_page=1, end_page=1, batch_size=1
    )
    fixture.reader._page_text.update(
        {
            1: (
                "DVSK Bản Kỷ Toàn Thư 5: Nhà Trần (1225 - 1293) "
                "... Phần 1 ... Phần 2"
            ),
            2: "context",
        }
    )
    prepared = prepare_workflow(fixture)
    hierarchy = extract_toc_hierarchy(
        [prepared.packet], start_page=1, end_page=1
    )
    destinations = _map_trailing_groups(hierarchy, [(1, [477, 534])])

    sections = _derive_sections(hierarchy, destinations)

    assert [section.title for section in sections] == ["Phần 1", "Phần 2"]
    assert [(section.page_start, section.page_end) for section in sections] == [
        (477, 533),
        (534, None),
    ]


def test_derive_sections_skips_unmatched_part_links(tmp_path) -> None:
    """Do not invent section boundaries when an explicit part link is absent."""

    fixture = initialize_fake_workflow(
        tmp_path, start_page=1, end_page=1, batch_size=1
    )
    fixture.reader._page_text.update(
        {
            1: "DVSK Bản Kỷ Thực Lục 13: Nhà Hậu Lê ... Phần 1 ... Phần 2",
            2: "context",
        }
    )
    prepared = prepare_workflow(fixture)
    hierarchy = extract_toc_hierarchy(
        [prepared.packet], start_page=1, end_page=1
    )
    destinations = _map_trailing_groups(hierarchy, [(1, [1407])])

    assert _derive_sections(hierarchy, destinations) == []
    assert _section_alignment_warnings(hierarchy, destinations)
