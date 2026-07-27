"""Bounded internal prepare-only or validate-and-commit orchestrator CLI."""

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


def parse_args() -> argparse.Namespace:
    """Parse finite loop arguments."""

    parser = argparse.ArgumentParser(
        description="Run one bounded persistent batch-workflow iteration."
    )
    parser.add_argument(
        "--mode",
        choices=[mode.value for mode in OrchestratorMode],
        default=OrchestratorMode.PREPARE_ONLY.value,
    )
    parser.add_argument("--start-page", type=int, required=True)
    parser.add_argument("--end-page", type=int, required=True)
    parser.add_argument("--batch-size", type=int, default=5)
    parser.add_argument("--max-batches", type=int, default=1)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--stop-on-review", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--worker-id", default="codex-worker")
    parser.add_argument("--context-before", type=int, default=1)
    parser.add_argument("--context-after", type=int, default=1)
    parser.add_argument("--root", type=Path, default=ROOT)
    return parser.parse_args()


def main() -> int:
    """Execute a finite orchestration action and report its durable outcome."""

    args = parse_args()
    options = LoopOptions(
        start_page=args.start_page,
        end_page=args.end_page,
        batch_size=args.batch_size,
        max_batches=args.max_batches,
        resume=args.resume,
        stop_on_review=args.stop_on_review,
        dry_run=args.dry_run,
        worker_id=args.worker_id,
        context_before=args.context_before,
        context_after=args.context_after,
    )
    result = run_orchestrator(
        WorkflowPaths(args.root.resolve()),
        OrchestratorMode(args.mode),
        options,
    )
    sys.stdout.write(
        f"{result.status}: {result.message}"
        + (f"\npacket={result.packet_path}" if result.packet_path else "")
        + (f"\noutput={result.output_path}" if result.output_path else "")
        + f"\ncheckpoint_advanced={str(result.checkpoint_advanced).lower()}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
