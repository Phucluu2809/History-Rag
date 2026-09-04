"""Deterministic structural extraction from the historical source."""

from vietchronicle.structure.toc import (
    TocHierarchy,
    TocVolumeEntry,
    extract_toc_hierarchy,
)
from vietchronicle.structure.pdf_navigation import (
    TocNavigationMap,
    TocVolumeDestination,
    extract_toc_navigation_map,
)

__all__ = [
    "TocHierarchy",
    "TocNavigationMap",
    "TocVolumeDestination",
    "TocVolumeEntry",
    "extract_toc_hierarchy",
    "extract_toc_navigation_map",
]
