"""Resolve one blocking review item with auditable reviewer metadata."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = REPOSITORY_ROOT / "src"
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from vietchronicle.batch.paths import WorkflowPaths
from vietchronicle.batch.progress import render_progress
from vietchronicle.batch.review import render_manual_review_queue
from vietchronicle.batch.state import PipelineState


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Resolve one SQLite review item; this does not complete its batch."
    )
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--review-item-id", required=True)
    parser.add_argument("--reviewer", required=True)
    parser.add_argument("--resolution-note", required=True)
    parser.add_argument("--root", type=Path, default=REPOSITORY_ROOT)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    paths = WorkflowPaths(args.root.resolve())
    state = PipelineState(paths.database)
    state.initialize()
    changed = state.resolve_review_item(
        args.run_id,
        args.review_item_id,
        reviewer=args.reviewer,
        resolution_note=args.resolution_note,
    )
    render_manual_review_queue(paths, state, run_id=args.run_id)
    render_progress(paths, run_id=args.run_id)
    print("RESOLVED" if changed else "ALREADY_RESOLVED")
    print("batch remains REVIEW_REQUIRED until explicit resume and revalidation")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
