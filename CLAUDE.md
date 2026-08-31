# VietChronicle — Agent Instructions

## Scope and documentation gate

`specifications/` is a universal reference architecture, not an instruction to
implement every RAG/AI platform capability in this repository. Before changing
product code, configuration behavior, schemas or data behavior, an AI agent
must read in this order:

1. `specifications/README.md` — document class and applicability rule.
2. `PROJECT_PROFILE.md` — capability status and applicable requirement IDs.
3. The relevant blueprint requirements, architecture, security and evaluation
   documents selected by the profile.
4. Accepted ADRs in `docs/adr/`.
5. [`docs/IMPLEMENTATION_PLAN_D0_R1.md`](docs/IMPLEMENTATION_PLAN_D0_R1.md)
   for the active D0-to-R1 delivery sequence, when its gates apply.
6. Relevant historical design/roadmap documents and affected code/tests.

If `PROJECT_PROFILE.md` is missing, in `Draft`, or contains a `Pending decision`
that affects the task, do not infer a product choice or implement that
feature. Limit work to documentation, safe investigation or a proposed ADR,
then ask the project owner to decide.

A repository-operator task may record a narrower, local data-processing work
order in both `PROJECT_PROFILE.md` and `AGENTS.md`. Such a work order overrides
the Draft gate only for the exact source/artifact operations it names. It does
not resolve owner-controlled legal metadata or authorize adjacent retrieval,
model-provider, generation, interface, deployment, or publication choices.

## Source-of-truth order

For VietChronicle, use this order when documents conflict:

1. Approved legal, license, security and data-handling constraints.
2. An accepted `PROJECT_PROFILE.md`.
3. Applicable requirement and acceptance-criterion clauses in `specifications/`.
4. Accepted ADRs in `docs/adr/`.
5. The current D0-to-R1 implementation plan for the selected delivery slice.
   While it is proposed, it governs documentation/review only as stated in the
   plan itself; it does not authorize product code.
6. Applicable project-specific architecture/data/API design.
7. Legacy roadmap documents, agent guidance, prompts, configuration and
   implementation code.

The historical system design and master plan are domain references ranked below
the current D0-to-R1 plan; they do not implicitly enable a capability that the
profile marks `Deferred`, `Disabled` or `Pending decision`.

If code conflicts with an applicable document, stop, explain the conflict and
propose a documentation update or ADR before changing architecture. Never
restore or overwrite unrelated user changes merely to make documentation paths
match.

## Workspace Rules

This workspace documents and builds the approved VietChronicle project profile
for the Dai Viet Su Ky Toan Thu domain. Code must be production-ready,
deterministic, typed and auditable.

## Python Standards

- Use Python 3.11+ only, matching `pyproject.toml`.
- Use strict type hints for every function, method, class attribute, return
  value and public variable.
- Prefer explicit concrete types over broad types.
- Use `from __future__ import annotations` when it improves forward references.
- Avoid `Any` unless representing intentionally unstructured JSON-like data.
- Do not use `pass` as a placeholder in committed code.
- Do not leave TODO placeholders without an issue/reference.

## Documentation

- Use Google-style docstrings for all public modules, classes, functions and
  methods.
- Docstrings must include `Args`, `Returns`, `Raises` and examples where useful.
- Keep comments focused on intent, invariants and non-obvious decisions.

## Paths & I/O

- Use `pathlib.Path` for all filesystem paths.
- Do not pass paths as raw strings across application boundaries.
- No hardcoded absolute paths.
- Use centralized configuration from `vietchronicle.core.config.settings` for
  project directories.
- Ensure parent directories exist before writing files.
- Use UTF-8 for all text I/O.
- Use JSONL for streaming pipeline artifacts when possible.

## Logging

- Use `loguru` for logging.
- Do not use `print` for application output, diagnostics or debugging.
- Bind module context when creating loggers.
- Log structured, actionable messages with relevant IDs and paths.
- Do not log secrets, API keys, credentials or full raw source texts
  unnecessarily.

## Configuration

- Use `pydantic-settings` `BaseSettings` for environment-backed configuration.
- Read local overrides from `.env`.
- Do not hardcode API keys, model names or environment-specific paths.
- Keep a single global settings object in `vietchronicle.core.config`.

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
- Separate schemas, configuration, I/O utilities, parsing, extraction, indexing
  and retrieval logic.
- Avoid circular imports.
- Prefer pure functions for deterministic transformations.

## Security

- Never commit secrets or generated credentials.
- Never log API keys or `.env` contents.
- Validate external inputs before parsing or execution.
- Avoid shell execution unless necessary and isolated.

## Testing & Quality

- Add tests for schemas, I/O utilities, parsing boundaries and failure modes.
- Use temporary directories for filesystem tests.
- Keep tests deterministic and independent of network access unless marked
  integration.
- Run syntax/type checks before finalizing changes.
