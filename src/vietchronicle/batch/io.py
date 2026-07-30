"""Crash-aware UTF-8 JSON and file hashing primitives."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, JsonValue

ModelT = TypeVar("ModelT", bound=BaseModel)


class ArtifactCollisionError(RuntimeError):
    """Raised when an existing deterministic artifact has different content."""


def sha256_file(path: Path) -> str:
    """Return the lowercase SHA-256 digest of a file without loading it whole."""

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical_json_bytes(value: JsonValue) -> bytes:
    """Serialize JSON deterministically for persisted workflow artifacts."""

    return (
        json.dumps(
            value,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8")


def atomic_write_bytes(path: Path, content: bytes) -> None:
    """Write bytes to a sibling temporary file, fsync, then atomically replace."""

    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
    except Exception:
        if temporary_path.exists():
            temporary_path.unlink()
        raise


def atomic_write_json(path: Path, value: JsonValue) -> None:
    """Atomically write deterministic UTF-8 JSON."""

    atomic_write_bytes(path, canonical_json_bytes(value))


def atomic_write_model(path: Path, model: BaseModel) -> None:
    """Atomically serialize a Pydantic model in JSON mode."""

    atomic_write_json(path, model.model_dump(mode="json"))


def load_json(path: Path) -> JsonValue:
    """Read one UTF-8 JSON artifact."""

    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def load_model(path: Path, model_type: type[ModelT]) -> ModelT:
    """Read and validate a Pydantic model from disk."""

    return model_type.model_validate(load_json(path))


def finalize_staged_json(
    temporary_path: Path,
    final_path: Path,
    model_type: type[ModelT],
    *,
    replace_uncommitted: bool = False,
) -> tuple[ModelT, str, bool]:
    """Validate and atomically publish a staged JSON artifact.

    Returns the validated model, its SHA-256 digest, and whether a new rename
    occurred. An identical final artifact is an idempotent no-op. A differing
    final artifact is a deterministic-ID collision unless the authoritative
    state has established that it is an uncommitted crash orphan and the caller
    explicitly sets ``replace_uncommitted``.
    """

    if temporary_path.resolve() == final_path.resolve():
        raise ValueError("temporary and final artifact paths must differ")
    model = load_model(temporary_path, model_type)
    atomic_write_model(temporary_path, model)
    temporary_hash = sha256_file(temporary_path)
    final_path.parent.mkdir(parents=True, exist_ok=True)
    if final_path.exists():
        final_hash = sha256_file(final_path)
        if final_hash != temporary_hash:
            if replace_uncommitted:
                os.replace(temporary_path, final_path)
                return model, temporary_hash, True
            raise ArtifactCollisionError(
                f"existing artifact differs from staged content: {final_path}"
            )
        temporary_path.unlink()
        return model, final_hash, False
    os.replace(temporary_path, final_path)
    return model, temporary_hash, True


def append_jsonl_idempotent(
    path: Path,
    records: list[dict[str, JsonValue]],
    id_key: str,
    *,
    keep_existing_on_id_conflict: bool = False,
) -> None:
    """Append unique JSONL records by deterministic ID using atomic rewrite.

    Strict payload equality remains the default. Generated diagnostic views may
    opt into first-record retention because SQLite is authoritative and a retry
    can reproduce the same semantic issue ID with a different observation time
    or claim-bound packet hash. In that mode the existing JSONL projection is
    retained instead of turning an otherwise retryable failure into an artifact
    collision.
    """

    existing: list[dict[str, JsonValue]] = []
    known_ids: set[JsonValue] = set()
    if path.exists():
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                record = json.loads(line)
                if not isinstance(record, dict):
                    raise ValueError(f"non-object JSONL record in {path}")
                record_id = record.get(id_key)
                if not isinstance(record_id, str) or not record_id:
                    raise ValueError(f"invalid {id_key} in {path}")
                existing.append(record)
                known_ids.add(record_id)
    for record in records:
        record_id = record.get(id_key)
        if not isinstance(record_id, str) or not record_id:
            raise ValueError(f"new JSONL record lacks string {id_key}")
        if record_id not in known_ids:
            existing.append(record)
            known_ids.add(record_id)
        else:
            existing_record = next(item for item in existing if item[id_key] == record_id)
            if existing_record != record and not keep_existing_on_id_conflict:
                raise ArtifactCollisionError(
                    f"JSONL ID collision for {record_id} in {path}"
                )
    content = "".join(
        json.dumps(record, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n"
        for record in existing
    ).encode("utf-8")
    atomic_write_bytes(path, content)
