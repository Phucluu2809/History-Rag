"""Stage one strict direct-Codex draft without an external model API."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from vietchronicle.batch.direct import load_direct_draft, stage_direct_output  # noqa: E402
from vietchronicle.batch.io import load_model, sha256_file  # noqa: E402
from vietchronicle.batch.models import BatchPacket  # noqa: E402
from vietchronicle.batch.paths import WorkflowPaths  # noqa: E402
from vietchronicle.batch.state import BatchStatus, PipelineState  # noqa: E402


def parse_args() -> argparse.Namespace:
    """Parse one state-selected staging operation."""

    parser = argparse.ArgumentParser(
        description=(
            "Compile an exact-quote JSON draft into the state-selected "
            "batch_NNNN_NNNN.tmp.json candidate. No API or state transition occurs."
        )
    )
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--batch-id", required=True)
    parser.add_argument("--draft", type=Path, required=True)
    parser.add_argument("--root", type=Path, default=ROOT)
    return parser.parse_args()


def main() -> int:
    """Verify the authoritative claim and atomically stage its candidate."""

    args = parse_args()
    paths = WorkflowPaths(args.root.resolve())
    state = PipelineState(paths.database)
    batch = state.get_batch(args.run_id, args.batch_id)
    if BatchStatus(batch["status"]) != BatchStatus.PROCESSING:
        raise ValueError(
            "direct staging requires an already prepared PROCESSING batch; "
            f"found {batch['status']}"
        )
    packet_path = state.expected_packet_path(args.run_id, args.batch_id)
    if (
        batch["packet_path"] is None
        or Path(str(batch["packet_path"])).resolve() != packet_path
        or batch["packet_sha256"] is None
        or sha256_file(packet_path) != batch["packet_sha256"]
    ):
        raise ValueError("registered packet path or hash differs from SQLite")
    packet = load_model(packet_path, BatchPacket)
    if (
        packet.run_id != args.run_id
        or packet.batch_id != args.batch_id
        or packet.claim_worker_id != batch["claimed_by"]
        or packet.claim_token != batch["claim_token"]
        or packet.claim_attempt != batch["attempt_count"]
    ):
        raise ValueError("packet claim binding differs from authoritative SQLite state")

    draft = load_direct_draft(args.draft.resolve())
    destination = state.expected_temporary_output_path(
        args.run_id,
        args.batch_id,
    )
    output = stage_direct_output(packet, draft, destination)
    sys.stdout.write(
        "STAGED: strict direct-Codex candidate written; SQLite unchanged"
        f"\noutput={destination}"
        f"\nfacts={len(output.facts)}"
        f"\nreview_required={str(output.review_required).lower()}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
