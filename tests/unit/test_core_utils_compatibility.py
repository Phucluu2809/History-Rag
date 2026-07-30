"""Narrow coverage for the deferred fallback parser compatibility adapter."""

from __future__ import annotations

from pathlib import Path

from vietchronicle.core.utils import ensure_dirs, read_jsonl, setup_logger, write_jsonl


def test_legacy_utils_round_trip_without_external_parser(tmp_path: Path) -> None:
    """Compatibility I/O remains local, atomic, and independent of MinerU."""

    nested = tmp_path / "derived" / "records"
    ensure_dirs(nested)
    destination = nested / "records.jsonl"
    expected = [{"id": "one", "text": "Đại Việt"}, {"id": "two"}]

    write_jsonl(destination, expected)

    assert read_jsonl(destination) == expected
    assert setup_logger("compatibility-test") is not None
