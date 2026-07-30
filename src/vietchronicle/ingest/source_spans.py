"""Evidence-unit and page-layout contracts."""

from vietchronicle.batch.models import SourceSpan
from vietchronicle.ingest.contracts import (
    LocatedSourceSpan,
    LocatorQuality,
    TextBlock,
    WordBox,
)

__all__ = [
    "LocatedSourceSpan",
    "LocatorQuality",
    "SourceSpan",
    "TextBlock",
    "WordBox",
]
