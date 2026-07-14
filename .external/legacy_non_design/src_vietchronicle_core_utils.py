"""Core I/O and operational utilities for offline pipeline modules."""

from __future__ import annotations

import json
import time
from collections.abc import Generator, Iterable
from pathlib import Path
from types import TracebackType
from typing import Any

from loguru import logger


def read_jsonl(path: Path) -> Generator[dict[str, Any], None, None]:
    """Read JSON Lines records from a UTF-8 file.

    Args:
        path: Path to a JSONL file.

    Yields:
        Parsed JSON object for each non-empty line.

    Raises:
        TypeError: If path is not a pathlib.Path instance.
        FileNotFoundError: If path does not exist.
        ValueError: If a line is invalid JSON or not a JSON object.
    """
    if not isinstance(path, Path):
        raise TypeError("path must be a pathlib.Path instance")
    if not path.exists():
        raise FileNotFoundError(f"JSONL file not found: {path}")

    with path.open("r", encoding="utf-8") as file_obj:
        for line_number, line in enumerate(file_obj, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                record = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON at {path}:{line_number}: {exc.msg}") from exc
            if not isinstance(record, dict):
                raise ValueError(f"Expected JSON object at {path}:{line_number}")
            yield record


def write_jsonl(path: Path, records: Iterable[dict[str, Any]]) -> int:
    """Write records to a JSON Lines file, replacing existing content.

    Args:
        path: Output JSONL path.
        records: Iterable of dictionary records.

    Returns:
        Number of records written.

    Raises:
        TypeError: If path or any record has an invalid type.
    """
    if not isinstance(path, Path):
        raise TypeError("path must be a pathlib.Path instance")

    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding="utf-8", newline="\n") as file_obj:
        for record in records:
            if not isinstance(record, dict):
                raise TypeError("records must contain dictionaries")
            file_obj.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")))
            file_obj.write("\n")
            count += 1
    return count


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    """Append one record to a JSON Lines file.

    Args:
        path: Target JSONL path.
        record: Dictionary record to append.

    Raises:
        TypeError: If path or record has an invalid type.
    """
    if not isinstance(path, Path):
        raise TypeError("path must be a pathlib.Path instance")
    if not isinstance(record, dict):
        raise TypeError("record must be a dictionary")

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as file_obj:
        file_obj.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")))
        file_obj.write("\n")


def batch_iter(iterable: Iterable[Any], batch_size: int) -> Generator[list[Any], None, None]:
    """Yield fixed-size batches from an iterable.

    Args:
        iterable: Source iterable.
        batch_size: Maximum number of items per yielded batch.

    Yields:
        Lists containing up to batch_size items.

    Raises:
        ValueError: If batch_size is less than one.
    """
    if batch_size < 1:
        raise ValueError("batch_size must be >= 1")

    batch: list[Any] = []
    for item in iterable:
        batch.append(item)
        if len(batch) >= batch_size:
            yield batch
            batch = []
    if batch:
        yield batch


def setup_logger(module_name: str) -> Any:
    """Return a loguru logger bound to a module name.

    Args:
        module_name: Name of the calling module.

    Returns:
        Bound loguru logger instance.

    Raises:
        ValueError: If module_name is empty.
    """
    if not module_name.strip():
        raise ValueError("module_name must not be empty")
    return logger.bind(module=module_name)


def ensure_dirs(*paths: Path) -> None:
    """Create directories if they do not already exist.

    Args:
        *paths: Directory paths to create.

    Raises:
        TypeError: If any path is not a pathlib.Path instance.
    """
    for path in paths:
        if not isinstance(path, Path):
            raise TypeError("all paths must be pathlib.Path instances")
        path.mkdir(parents=True, exist_ok=True)


class Timer:
    """Context manager for measuring elapsed wall-clock time."""

    def __init__(self, name: str | None = None, log_on_exit: bool = False) -> None:
        """Initialize a timer.

        Args:
            name: Optional operation name used in logs.
            log_on_exit: Whether to log elapsed time on context exit.
        """
        self.name = name
        self.log_on_exit = log_on_exit
        self.start_time: float | None = None
        self.end_time: float | None = None
        self.elapsed: float = 0.0

    def __enter__(self) -> "Timer":
        """Start timing and return this timer."""
        self.start_time = time.perf_counter()
        self.end_time = None
        self.elapsed = 0.0
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool:
        """Stop timing and preserve raised exceptions.

        Args:
            exc_type: Exception type if raised inside context.
            exc_value: Exception value if raised inside context.
            traceback: Exception traceback if raised inside context.

        Returns:
            False so exceptions propagate normally.
        """
        del exc_type, exc_value, traceback
        self.end_time = time.perf_counter()
        self.elapsed = 0.0 if self.start_time is None else self.end_time - self.start_time
        if self.log_on_exit:
            operation = self.name or "operation"
            logger.info("{} completed in {:.4f}s", operation, self.elapsed)
        return False
