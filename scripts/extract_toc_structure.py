"""Create a bounded TOC hierarchy prototype from registered batch packets."""

from __future__ import annotations

import argparse
from pathlib import Path

from vietchronicle.batch.io import atomic_write_model, load_model
from vietchronicle.batch.models import BatchPacket
from vietchronicle.structure.toc import extract_toc_hierarchy


def parse_args() -> argparse.Namespace:
    """Parse the internal maintenance command arguments."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet", action="append", type=Path, required=True)
    parser.add_argument("--start-page", type=int, required=True)
    parser.add_argument("--end-page", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    """Validate packets, extract their TOC hierarchy, and write one prototype."""

    args = parse_args()
    packets = [load_model(path, BatchPacket) for path in args.packet]
    hierarchy = extract_toc_hierarchy(
        packets,
        start_page=args.start_page,
        end_page=args.end_page,
    )
    atomic_write_model(args.output, hierarchy)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
