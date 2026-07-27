"""Authoritative review resolution and generated queue projection helpers."""

from __future__ import annotations

import json

from vietchronicle.batch.io import atomic_write_bytes
from vietchronicle.batch.paths import WorkflowPaths
from vietchronicle.batch.state import PipelineState


def render_manual_review_queue(
    paths: WorkflowPaths,
    state: PipelineState,
    *,
    run_id: str,
) -> None:
    """Atomically render unresolved review items from SQLite into JSONL."""

    with state.read_connection() as connection:
        rows = connection.execute(
            """
            SELECT payload_json FROM review_items
            WHERE run_id = ? AND resolved = 0
            ORDER BY created_at, review_item_id
            """,
            (run_id,),
        ).fetchall()
    content = "".join(
        json.dumps(
            json.loads(row["payload_json"]),
            ensure_ascii=False,
            sort_keys=True,
            allow_nan=False,
        )
        + "\n"
        for row in rows
    ).encode("utf-8")
    atomic_write_bytes(paths.manual_review_queue, content)

