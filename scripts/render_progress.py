"""Regenerate PROGRESS.md from persistent batch workflow state."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = REPOSITORY_ROOT / "src"
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from vietchronicle.batch.paths import WorkflowPaths  # noqa: E402
from vietchronicle.batch.progress import render_progress  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse the internal progress-renderer command line."""

    parser = argparse.ArgumentParser(
        description=(
            "Atomically regenerate PROGRESS.md from SQLite and the validated "
            "current-context projection."
        )
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=REPOSITORY_ROOT,
        help="repository root (default: root containing this script)",
    )
    parser.add_argument(
        "--run-id",
        default=None,
        help="run to render (default: most recently updated run)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Render the dashboard for one persistent pipeline run."""

    args = parse_args(argv)
    paths = WorkflowPaths(args.root.resolve())
    rendered_path = render_progress(paths, run_id=args.run_id)
    print(rendered_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
