"""Legacy I/O compatibility used only by the isolated fallback parser.

New data-workflow code imports its transaction and atomic-I/O primitives from
``vietchronicle.batch``. This module exists solely so importing the deferred
MinerU adapter does not fail; it does not select or execute a parser backend.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from vietchronicle.core.logging import get_logger


def ensure_dirs(*paths: Path) -> None:
    """Create each explicitly supplied directory and its parents."""

    for path in paths:
        path.mkdir(parents=True, exist_ok=True)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Read UTF-8 JSONL objects, rejecting malformed record shapes."""

    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            record = json.loads(line)
            if not isinstance(record, dict):
                raise ValueError(
                    f"JSONL line {line_number} in {path} is not an object"
                )
            records.append(record)
    return records


def write_jsonl(path: Path, records: Iterable[dict[str, Any]]) -> None:
    """Atomically replace a UTF-8 JSONL file with validated JSON objects."""

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            newline="\n",
            dir=path.parent,
            delete=False,
        ) as handle:
            temporary_path = Path(handle.name)
            for record in records:
                if not isinstance(record, dict):
                    raise TypeError("JSONL records must be dictionaries")
                handle.write(
                    json.dumps(
                        record,
                        ensure_ascii=False,
                        sort_keys=True,
                        allow_nan=False,
                    )
                    + "\n"
                )
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
    except Exception:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()
        raise


def setup_logger(name: str) -> Any:
    """Return the repository logger expected by the legacy fallback module."""

    return get_logger(name)
