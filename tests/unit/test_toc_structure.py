"""Tests for deterministic TOC hierarchy extraction."""

from __future__ import annotations

import pytest

from tests.unit.batch_factories import initialize_fake_workflow, prepare_workflow
from vietchronicle.structure.toc import extract_toc_hierarchy


def test_extract_toc_hierarchy_is_deterministic_and_source_backed(tmp_path) -> None:
    """Extract volume entries without interpreting their historical period text."""

    fixture = initialize_fake_workflow(
        tmp_path,
        start_page=1,
        end_page=2,
        batch_size=2,
    )
    fixture.reader._page_text.update(
        {
            1: "DVSK Ngoại Kỷ Toàn Thư 1: Hồng Bàng, An Dương Vương",
            2: (
                "DVSK Ngoại Kỷ Toàn Thư 2: Kỷ Nhà Triệu (207 - 110 TCN)\n"
                "DVSK Bản Kỷ Toàn Thư 1: Nhà Đinh. Nhà Tiền Lê (968 - 1009)"
            ),
            3: "context",
        }
    )
    prepared = prepare_workflow(fixture)

    hierarchy = extract_toc_hierarchy(
        [prepared.packet], start_page=1, end_page=2
    )
    repeated = extract_toc_hierarchy(
        [prepared.packet], start_page=1, end_page=2
    )

    assert hierarchy == repeated
    assert len(hierarchy.volumes) == 3
    assert hierarchy.volumes[1].period_text == "207 - 110 TCN"
    assert hierarchy.volumes[1].source_pages == [2]
    assert hierarchy.volumes[1].evidence_span_ids
    assert hierarchy.status == "PROTOTYPE"


def test_extract_toc_hierarchy_rejects_conflicting_duplicate_page(tmp_path) -> None:
    """Do not combine different payloads claiming the same physical page."""

    fixture = initialize_fake_workflow(
        tmp_path,
        start_page=1,
        end_page=1,
        batch_size=1,
    )
    fixture.reader._page_text.update(
        {1: "DVSK Ngoại Kỷ Toàn Thư 1: Hồng Bàng", 2: "context"}
    )
    prepared = prepare_workflow(fixture)
    altered_page = prepared.packet.target_pages[0].model_copy(
        update={"raw_text": "changed"}
    )
    altered_packet = prepared.packet.model_copy(update={"target_pages": [altered_page]})

    with pytest.raises(ValueError):
        extract_toc_hierarchy(
            [prepared.packet, altered_packet],
            start_page=1,
            end_page=1,
        )
