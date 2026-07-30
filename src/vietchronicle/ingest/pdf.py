"""Canonical PDF source-record contracts.

Extraction execution remains deliberately separate from these data models.
"""

from vietchronicle.ingest.contracts import (
    BBox,
    CoordinateSpace,
    LocatedSourceSpan,
    LocatorQuality,
    PageArtifact,
    PageGeometry,
    SourceManifest,
    SourceManifestDocument,
    SourceRecordStatus,
    TextBlock,
    WordBox,
)

__all__ = [
    "BBox",
    "CoordinateSpace",
    "LocatedSourceSpan",
    "LocatorQuality",
    "PageArtifact",
    "PageGeometry",
    "SourceManifest",
    "SourceManifestDocument",
    "SourceRecordStatus",
    "TextBlock",
    "WordBox",
]
