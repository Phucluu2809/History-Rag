"""Migrate the one completed pilot packet/output pair to the current schema."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = REPOSITORY_ROOT / "src"
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from vietchronicle.batch.migration import migrate_completed_claim_artifacts
from vietchronicle.batch.paths import WorkflowPaths


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Idempotently migrate the completed 26-30 pilot artifacts."
    )
    parser.add_argument("--root", type=Path, default=REPOSITORY_ROOT)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--batch-id", default="batch-dvsktt-0026-0030")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    result = migrate_completed_claim_artifacts(
        WorkflowPaths(args.root.resolve()),
        run_id=args.run_id,
        batch_id=args.batch_id,
    )
    print(json.dumps(asdict(result), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
