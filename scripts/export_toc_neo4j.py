"""Export a validated TOC prototype into a local Neo4j import bundle."""

from __future__ import annotations

import argparse
from pathlib import Path

from vietchronicle.batch.io import load_model
from vietchronicle.batch.models import BatchPacket
from vietchronicle.graph.toc_projection import export_toc_neo4j_bundle
from vietchronicle.structure.pdf_navigation import TocNavigationMap
from vietchronicle.structure.toc import TocHierarchy


def parse_args() -> argparse.Namespace:
    """Parse internal exporter arguments."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hierarchy", type=Path, required=True)
    parser.add_argument("--packet", action="append", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--navigation-map", type=Path)
    return parser.parse_args()


def main() -> int:
    """Load validated source artifacts and produce one graph projection."""

    args = parse_args()
    hierarchy = load_model(args.hierarchy, TocHierarchy)
    packets = [load_model(path, BatchPacket) for path in args.packet]
    navigation = (
        load_model(args.navigation_map, TocNavigationMap)
        if args.navigation_map is not None
        else None
    )
    export_toc_neo4j_bundle(hierarchy, packets, args.output_dir, navigation)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
