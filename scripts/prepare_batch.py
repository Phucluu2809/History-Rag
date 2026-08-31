"""Internal CLI for claiming and preparing one bounded batch packet."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from vietchronicle.batch.orchestrator import (  # noqa: E402
    LoopOptions,
    OrchestratorMode,
    run_orchestrator,
)
from vietchronicle.batch.paths import WorkflowPaths  # noqa: E402
from vietchronicle.batch.preparation import inspect_pages, initialize_workflow  # noqa: E402


def parse_args() -> argparse.Namespace:
    """Parse bounded internal preparation arguments."""

    parser = argparse.ArgumentParser(
        description=(
            "Claim and prepare one offline VietChronicle batch "
            "(normally five pages; 1-4 only for the terminal source batch)."
        )
    )
    parser.add_argument("--start-page", type=int, required=True)
    parser.add_argument("--page-count", type=int, default=5)
    parser.add_argument("--context-before", type=int, default=1)
    parser.add_argument("--context-after", type=int, default=1)
    parser.add_argument("--worker-id", default="codex-worker")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--inspect-page", type=int, action="append", default=[])
    parser.add_argument("--root", type=Path, default=ROOT)
    return parser.parse_args()


def main() -> int:
    """Prepare one packet and optionally persist independent page diagnostics."""

    args = parse_args()
    if not 1 <= args.page_count <= 5:
        raise ValueError("--page-count must be between 1 and 5")
    end_page = args.start_page + args.page_count - 1
    paths = WorkflowPaths(args.root.resolve())
    options = LoopOptions(
        start_page=args.start_page,
        end_page=end_page,
        batch_size=5,
        max_batches=1,
        resume=args.resume,
        dry_run=args.dry_run,
        worker_id=args.worker_id,
        context_before=args.context_before,
        context_after=args.context_after,
    )
    result = run_orchestrator(paths, OrchestratorMode.PREPARE_ONLY, options)
    if args.inspect_page and not args.dry_run:
        state, metadata, reader = initialize_workflow(
            paths,
            start_page=args.start_page,
            end_page=end_page,
            batch_size=5,
        )
        inspect_pages(paths, state, metadata, reader, args.inspect_page)
    sys.stdout.write(
        f"{result.status}: {result.message}"
        + (f"\npacket={result.packet_path}" if result.packet_path else "")
        + "\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
