# CLAUDE.md

## Workspace Rules

This workspace implements the Adaptive Hierarchical RAG System for the Dai Viet Su Ky Toan Thu project. Code must be production-ready, deterministic, typed, and auditable.

## Python Standards

- Use Python 3.10+ only.
- Use strict type hints for every function, method, class attribute, return value, and public variable.
- Prefer explicit concrete types over broad types.
- Use `from __future__ import annotations` when it improves forward references.
- Avoid `Any` unless representing intentionally unstructured JSON-like data.
- Do not use `pass` as a placeholder in committed code.
- Do not leave TODO placeholders without an issue/reference.

## Documentation

- Use Google-style docstrings for all public modules, classes, functions, and methods.
- Docstrings must include `Args`, `Returns`, `Raises`, and examples where useful.
- Keep comments focused on intent, invariants, and non-obvious decisions.

## Paths & I/O

- Use `pathlib.Path` for all filesystem paths.
- Do not pass paths as raw strings across application boundaries.
- No hardcoded absolute paths.
- Use centralized configuration from `src.config.settings` for project directories.
- Ensure parent directories exist before writing files.
- Use UTF-8 for all text I/O.
- Use JSONL for streaming pipeline artifacts when possible.

## Logging

- Use `loguru` for logging.
- Do not use `print` for application output, diagnostics, or debugging.
- Bind module context when creating loggers.
- Log structured, actionable messages with relevant IDs and paths.
- Do not log secrets, API keys, credentials, or full raw source texts unnecessarily.

## Configuration

- Use `pydantic-settings` `BaseSettings` for environment-backed configuration.
- Read local overrides from `.env`.
- Do not hardcode API keys, model names, or environment-specific paths.
- Keep a single global settings object in `src.config`.

## Data Validation

- Use Pydantic V2 for all structured data validation.
- All pipeline schemas must inherit from `pydantic.BaseModel`.
- Forbid unexpected fields unless there is a documented ingestion reason.
- Validate assignment for mutable schema instances when practical.
- Represent unknown optional values with `None`, not empty sentinel strings.

## Error Handling

- Raise specific exceptions with contextual messages.
- Preserve exception chains with `raise ... from exc`.
- Fail fast on malformed pipeline artifacts.
- Do not silently skip invalid records unless explicitly configured and logged.

## Code Organization

- Keep modules small and single-purpose.
- Separate schemas, configuration, I/O utilities, parsing, extraction, indexing, and retrieval logic.
- Avoid circular imports.
- Prefer pure functions for deterministic transformations.

## Security

- Never commit secrets or generated credentials.
- Never log API keys or `.env` contents.
- Validate external inputs before parsing or execution.
- Avoid shell execution unless necessary and isolated.

## Testing & Quality

- Add tests for schemas, I/O utilities, parsing boundaries, and failure modes.
- Use temporary directories for filesystem tests.
- Keep tests deterministic and independent of network access unless marked integration.
- Run syntax/type checks before finalizing changes.
