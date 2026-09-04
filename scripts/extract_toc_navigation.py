"""Extract physical volume destinations from embedded PDF TOC links."""

from __future__ import annotations

import argparse
from pathlib import Path

from vietchronicle.batch.io import atomic_write_model, load_model
from vietchronicle.structure.pdf_navigation import extract_toc_navigation_map
from vietchronicle.structure.toc import TocHierarchy


def parse_args() -> argparse.Namespace:
    """Parse internal navigation-extraction arguments."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-pdf", type=Path, required=True)
    parser.add_argument("--hierarchy", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    """Validate source identity and write one deterministic navigation map."""

    args = parse_args()
    hierarchy = load_model(args.hierarchy, TocHierarchy)
    navigation = extract_toc_navigation_map(args.source_pdf, hierarchy)
    atomic_write_model(args.output, navigation)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
