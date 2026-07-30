# VietChronicle Repository Agent Instructions

## Instruction precedence and required reading

Follow the user's current task first, then the repository governance described
in `CLAUDE.md`, `PROJECT_PROFILE.md`, applicable accepted ADRs, and the relevant
design documents. Read `docs/data/CODEX_WORKER_PROTOCOL.md` before operating the
persistent batch workflow.

These instructions authorize only the bounded, local data-processing workflow
requested for *Dai Viet Su Ky Toan Thu*. They do not authorize retrieval,
embeddings, GraphRAG, answer generation, an API, a UI, or full-corpus
processing.

## Immutable source and artifact boundaries

- Treat `data/raw/documents/Dai-viet-su-ki-toan-thu.pdf` as immutable.
- Never put derived output in `data/raw/` and never modify the source PDF.
- Use one packet and one output per batch. Do not consolidate results into a
  single `data.json`.
- Treat artifact paths returned by the SQLite state selector as authoritative.
  The first owner may use the legacy `batch_NNNN_NNNN.json` path; an overlapping
  run uses `runs/<run_id>/...` so it cannot overwrite another run's packet,
  page, staged output, or official output.
- For target pages 26--30, use page 25 only as `context_before` and page 31
  only as `context_after`.
- Do not delete files or directories as part of batch processing.
- Do not use an LLM API, network service, retrieval system, embedding model,
  graph system, or agent framework in this workflow.

## State authority

The workflow uses two operational persistence layers:

1. `data/state/pipeline_state.sqlite` is the authoritative machine-readable
   state.
2. `data/state/current_context.json` is a compact, Pydantic-validated projection
   for the next batch.

`PROGRESS.md` is a generated human dashboard. Never edit it directly and never
use it to claim a batch, decide a status, or advance a checkpoint. Regenerate it
from SQLite and `current_context.json` after every completed, review-required,
or failed batch operation.

Persist only operational facts needed to continue: the current structural
location, active entities, open spans, auditable normalization decisions,
review notes, the last completed page, and last generated IDs. Never persist
private chain-of-thought, hidden reasoning, conversation history, or unbounded
source summaries.

## Mandatory worker iteration

One logical worker iteration owns exactly one batch and performs these steps in
this order:

1. Read this `AGENTS.md`.
2. Read `data/state/current_context.json`.
3. Read the authoritative SQLite state.
4. Atomically claim exactly one `PENDING` batch.
5. Read that batch's packet.
6. Read all `context_before` pages.
7. Read exactly the five target pages, in page order.
8. Read all `context_after` pages.
9. Extract records according to the packet schema and rules.
10. Write the candidate output to the state-selected sibling
    `batch_NNNN_NNNN.tmp.json` path (legacy or run-scoped).
11. Validate the candidate with the Pydantic V2 output model.
12. Validate every evidence `SourceSpan` against packet text and provenance.
13. Validate target-page ownership.
14. Validate deterministic ID uniqueness.
15. Validate preservation or resolution of every open span.
16. Atomically replace the official batch output with the validated temporary
    file.
17. Save the compact, validated context snapshot using a temporary file and
    atomic replace.
18. In a SQLite transaction, register the artifact and context snapshot, apply
    open-span/review state, advance the checkpoint, and mark the batch complete.
19. Render `PROGRESS.md` from state.
20. Stop the successful iteration. Do not start the next batch implicitly.

The `prepare-only` and `validate-and-commit` commands may pause and resume one
logical iteration. They must preserve the original claim; resumption is not a
second claim and must verify the same run, batch, worker/claim token, source
hash, and packet hash.

Resolving `REVIEW_REQUIRED` is a distinct operator action. It must persist a
non-empty reviewer and resolution note through the state API; it never marks
the batch complete. The batch must then be explicitly requeued, claimed with a
new claim-bound packet, and validated again before finalization.

If validation fails, do not perform step 16 and do not advance the checkpoint.
Record a validation issue and transition through the state-machine API to
`REVIEW_REQUIRED`, `FAILED_RETRYABLE`, or `FAILED_TERMINAL` as appropriate,
then render progress. Never skip a failed batch.

## Ownership and extraction invariants

The stable ownership rule is `ending_evidence_page`: a fact belongs to the
batch whose target range contains the page of its last evidence span.

- A context-only fact is never emitted by the current batch.
- A fact that begins in `context_before` and ends in a target page may be
  emitted, with evidence from both page roles.
- Content that begins in a target page and continues into `context_after`
  remains an `OpenSpan`; do not emit an incomplete `FactUnit`.
- The later batch resolves that span and owns the fact only when the ending
  evidence page is one of its target pages. Resolution must name the completing
  `FactUnit` IDs and preserve the incoming evidence prefix.
- Context pages must not create duplicate facts, mentions, events, or temporal
  records.

Every knowledge record must retain immutable document/version/source-hash and
extractor provenance plus verifiable `SourceSpan` evidence. IDs must be
deterministic and independent of retry count or wall-clock time. Preserve raw
evidence exactly; a `canonical_claim` is a derived proposition, never a
replacement for raw text. Do not silently repair names, dates, places, joined
words, variants, notes, or source content.

Zero facts is a valid batch result. When evidence is ambiguous, lower
confidence, mark the record `REVIEW_REQUIRED`, and create a review item rather
than guessing. A review-required batch is not complete and cannot advance the
checkpoint.

## Transaction, crash, and retry rules

- Claim with a SQLite write transaction so only one worker succeeds.
- Never claim a `COMPLETED` batch.
- Never mark `COMPLETED` before `VALIDATED`.
- Never advance a checkpoint before the official output has been atomically
  written.
- A source SHA-256 mismatch must reject the operation or begin an explicitly
  separate run/document version; never reuse the old checkpoint silently.
- The next batch is ineligible until the preceding committed context snapshot
  exists in SQLite.
- Use deterministic IDs, unique constraints, and idempotent artifact
  registration so retries cannot create duplicates.
- On resume, SQLite wins over `current_context.json` and `PROGRESS.md`. Reconcile
  an orphan official output only after validating its exact path, provenance,
  packet/content hash, and deterministic IDs. Re-render a missing/stale
  projection or dashboard from committed state.
- Treat `current_context.json` as a mutable projection of the latest SQLite
  context snapshot, not as an immutable historical artifact. Completed-artifact
  migrations must be journaled in SQLite with exact old/new hashes before the
  first file replacement; never bless an unjournaled hash mismatch.

## Operational interface boundary

The Python scripts for preparing, validating, committing, resuming, and
rendering batches are internal maintenance CLIs for this bounded data workflow.
They are not a public VietChronicle CLI/API/UI contract.

Likewise, SQLite checkpoints and `current_context.json` are internal pipeline
state, not a public agent-memory API, conversational memory, LangGraph durable
memory, MCP resource, or activation of `FR-AGT-*`/`FR-MEM-*`. A "Codex worker"
here means a constrained processor following this file, not a product agent
capability.

## Pilot and test limits

The only data pilot in this milestone is target pages 26--30 with context pages
25 and 31. Pages 1, 3, and 5 may be checked independently for extraction
diagnostics, but are not additional knowledge batches. Stop after the pilot;
do not process the next batch.

Tests must use temporary directories, must not write to real `data/`, and must
not require the network.
