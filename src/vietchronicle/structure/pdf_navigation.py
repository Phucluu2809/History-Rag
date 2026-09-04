"""Read deterministic volume destinations from the PDF table-of-contents links."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from PyPDF2 import PdfReader

from vietchronicle.batch import ids
from vietchronicle.batch.io import sha256_file
from vietchronicle.batch.models import StrictModel
from vietchronicle.structure.toc import TocHierarchy


class TocVolumeDestination(StrictModel):
    """Physical PDF range derived from one TOC link group."""

    entry_id: str = Field(min_length=1)
    toc_link_page: int = Field(ge=1)
    destination_pages: list[int] = Field(min_length=1)
    page_start: int = Field(ge=1)
    page_end: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def validate_range(self) -> TocVolumeDestination:
        """Require ordered destinations and a non-reversed range."""

        if self.destination_pages != sorted(set(self.destination_pages)):
            raise ValueError("destination_pages must be unique and ordered")
        if self.page_start != self.destination_pages[0]:
            raise ValueError("page_start must equal the first destination")
        if self.page_end is not None and self.page_end < self.page_start:
            raise ValueError("page_end must not precede page_start")
        return self


class TocSectionDestination(StrictModel):
    """One ebook part whose exact physical range comes from TOC links."""

    section_id: str = Field(min_length=1)
    entry_id: str = Field(min_length=1)
    kind: Literal["EBOOK_PART"] = "EBOOK_PART"
    number: int = Field(ge=1)
    title: str = Field(min_length=1)
    page_start: int = Field(ge=1)
    page_end: int | None = Field(default=None, ge=1)
    evidence_span_ids: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_section(self) -> TocSectionDestination:
        """Require deterministic identity and a valid physical range."""

        expected = ids.deterministic_id(
            "toc-section",
            [self.entry_id, self.kind, self.number, self.page_start, self.page_end],
        )
        if self.section_id != expected:
            raise ValueError(f"non-deterministic section_id; expected {expected}")
        if self.title != f"Phần {self.number}":
            raise ValueError("ebook-part title must match its part number")
        if self.page_end is not None and self.page_end < self.page_start:
            raise ValueError("section page_end must not precede page_start")
        if len(self.evidence_span_ids) != len(set(self.evidence_span_ids)):
            raise ValueError("section evidence_span_ids must be unique")
        return self


class TocNavigationMap(StrictModel):
    """Source-hash-bound physical page destinations for TOC volume entries."""

    schema_version: Literal["0.1-prototype"] = "0.1-prototype"
    status: Literal["PROTOTYPE"] = "PROTOTYPE"
    navigation_map_id: str = Field(min_length=1)
    hierarchy_id: str = Field(min_length=1)
    document_id: str = Field(min_length=1)
    document_version_id: str = Field(min_length=1)
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_page_count: int = Field(ge=1)
    toc_physical_pages: list[int] = Field(min_length=1)
    destinations: list[TocVolumeDestination] = Field(min_length=1)
    sections: list[TocSectionDestination] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_identity(self) -> TocNavigationMap:
        """Validate deterministic identity and one mapping per entry."""

        entry_ids = [destination.entry_id for destination in self.destinations]
        if len(entry_ids) != len(set(entry_ids)):
            raise ValueError("duplicate navigation entry mapping")
        section_ids = [section.section_id for section in self.sections]
        if len(section_ids) != len(set(section_ids)):
            raise ValueError("duplicate navigation section")
        unknown_entries = sorted(
            {section.entry_id for section in self.sections} - set(entry_ids)
        )
        if unknown_entries:
            raise ValueError(f"sections reference unknown entries: {unknown_entries}")
        expected = ids.deterministic_id(
            "toc-navigation",
            [
                self.hierarchy_id,
                [destination.model_dump(mode="json") for destination in self.destinations],
                [section.model_dump(mode="json") for section in self.sections],
            ],
        )
        if self.navigation_map_id != expected:
            raise ValueError(
                f"non-deterministic navigation_map_id; expected {expected}"
            )
        return self


def extract_toc_navigation_map(
    source_pdf: Path, hierarchy: TocHierarchy
) -> TocNavigationMap:
    """Map TOC entries to physical page destinations from embedded PDF links."""

    if sha256_file(source_pdf) != hierarchy.source_sha256:
        raise ValueError("PDF hash differs from hierarchy source_sha256")
    reader = PdfReader(source_pdf)
    groups = _read_link_groups(reader, hierarchy.toc_physical_pages)
    destinations = _map_trailing_groups(hierarchy, groups)
    sections = _derive_sections(hierarchy, destinations)
    section_warnings = _section_alignment_warnings(hierarchy, destinations)
    navigation_map_id = ids.deterministic_id(
        "toc-navigation",
        [
            hierarchy.hierarchy_id,
            [item.model_dump(mode="json") for item in destinations],
            [item.model_dump(mode="json") for item in sections],
        ],
    )
    return TocNavigationMap(
        navigation_map_id=navigation_map_id,
        hierarchy_id=hierarchy.hierarchy_id,
        document_id=hierarchy.document_id,
        document_version_id=hierarchy.document_version_id,
        source_sha256=hierarchy.source_sha256,
        source_page_count=len(reader.pages),
        toc_physical_pages=hierarchy.toc_physical_pages,
        destinations=destinations,
        sections=sections,
        warnings=[
            "Ranges come from ebook navigation links, not inferred printed page numbers.",
            "The final volume page_end remains unknown until a later structural boundary is reviewed.",
            "Navigation TOC and scholarly 1697 structure are separate views and must not be silently merged.",
            *section_warnings,
        ],
    )


def _read_link_groups(
    reader: PdfReader, toc_pages: list[int]
) -> list[tuple[int, list[int]]]:
    """Return top-to-bottom link groups, combining same-line part links."""

    groups: list[tuple[int, list[int]]] = []
    for page_number in toc_pages:
        page = reader.pages[page_number - 1]
        line_targets: dict[float, list[int]] = {}
        for reference in page.get("/Annots") or []:
            annotation = reference.get_object()
            if annotation.get("/Subtype") != "/Link":
                continue
            destination = annotation.get("/Dest") or (
                annotation.get("/A") or {}
            ).get("/D")
            if not destination or not isinstance(destination, list):
                continue
            target = reader._get_page_number_by_indirect(destination[0]) + 1
            rectangle = annotation.get("/Rect")
            if rectangle is None:
                raise ValueError("TOC link annotation has no rectangle")
            baseline = round(float(rectangle[1]), 3)
            line_targets.setdefault(baseline, []).append(target)
        for baseline in sorted(line_targets, reverse=True):
            groups.append((page_number, sorted(set(line_targets[baseline]))))
    return groups


def _map_trailing_groups(
    hierarchy: TocHierarchy,
    groups: list[tuple[int, list[int]]],
) -> list[TocVolumeDestination]:
    """Match the final ordered TOC link groups to ordered volume entries."""

    if len(groups) < len(hierarchy.volumes):
        raise ValueError("fewer PDF link groups than TOC volume entries")
    volume_groups = groups[-len(hierarchy.volumes) :]
    starts = [targets[0] for _, targets in volume_groups]
    if starts != sorted(starts) or len(starts) != len(set(starts)):
        raise ValueError("volume link destinations are not strictly increasing")

    destinations: list[TocVolumeDestination] = []
    for index, (entry, (toc_page, targets)) in enumerate(
        zip(hierarchy.volumes, volume_groups)
    ):
        next_start = starts[index + 1] if index + 1 < len(starts) else None
        destinations.append(
            TocVolumeDestination(
                entry_id=entry.entry_id,
                toc_link_page=toc_page,
                destination_pages=targets,
                page_start=targets[0],
                page_end=next_start - 1 if next_start is not None else None,
            )
        )
    return destinations


def _derive_sections(
    hierarchy: TocHierarchy,
    destinations: list[TocVolumeDestination],
) -> list[TocSectionDestination]:
    """Create exact ebook-part ranges only where TOC labels and links agree."""

    destination_by_entry = {item.entry_id: item for item in destinations}
    sections: list[TocSectionDestination] = []
    for entry in hierarchy.volumes:
        destination = destination_by_entry[entry.entry_id]
        if not entry.part_numbers and len(destination.destination_pages) == 1:
            continue
        if len(entry.part_numbers) != len(destination.destination_pages):
            continue
        for index, (number, page_start) in enumerate(
            zip(entry.part_numbers, destination.destination_pages)
        ):
            next_start = (
                destination.destination_pages[index + 1]
                if index + 1 < len(destination.destination_pages)
                else None
            )
            page_end = next_start - 1 if next_start is not None else destination.page_end
            section_id = ids.deterministic_id(
                "toc-section",
                [entry.entry_id, "EBOOK_PART", number, page_start, page_end],
            )
            sections.append(
                TocSectionDestination(
                    section_id=section_id,
                    entry_id=entry.entry_id,
                    number=number,
                    title=f"Phần {number}",
                    page_start=page_start,
                    page_end=page_end,
                    evidence_span_ids=entry.evidence_span_ids,
                )
            )
    return sections


def _section_alignment_warnings(
    hierarchy: TocHierarchy,
    destinations: list[TocVolumeDestination],
) -> list[str]:
    """Report part labels that cannot safely become physical ranges."""

    destination_by_entry = {item.entry_id: item for item in destinations}
    warnings: list[str] = []
    for entry in hierarchy.volumes:
        destination = destination_by_entry[entry.entry_id]
        if entry.part_numbers and len(entry.part_numbers) != len(
            destination.destination_pages
        ):
            warnings.append(
                "Skipped ebook-part sections for "
                f"{entry.entry_id}: {len(entry.part_numbers)} labels but "
                f"{len(destination.destination_pages)} destination links."
            )
    return warnings
