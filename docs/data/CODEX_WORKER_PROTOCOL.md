# Codex Persistent Batch Worker Protocol

## 1. Purpose and scope

This protocol defines a restart-safe, auditable workflow for processing *Dai
Viet Su Ky Toan Thu* in deterministic five-target-page batches. It describes
the contract between a Codex worker, batch artifacts, and the SQLite state
machine.

This is a local data-processing protocol only. It does not implement or enable
retrieval, embeddings, GraphRAG, answer generation, external model calls, a
public API, or a public UI. The 2026-07-31 operator work order authorizes a
separate full-corpus work-in-progress run over physical PDF pages 1--2546,
performed directly by Codex with no corpus egress. The completed 26--30 pilot
remains a separate immutable regression run and is not the full-run checkpoint.

## 2. State and artifact authority

The following order is authoritative:

1. `data/state/pipeline_state.sqlite` -- authoritative status, claims,
   provenance, artifacts, snapshots, issues, review items, and checkpoints.
2. `data/state/current_context.json` -- compact projection needed to continue
   the next eligible batch.
3. `PROGRESS.md` -- generated, human-readable dashboard only.

The raw PDF and `data/raw/manifest.json` describe the immutable input. Derived
artifacts belong under `data/interim/`, `data/knowledge/`, `data/state/`, or
`data/review/`; no derived artifact may be written under `data/raw/`.

Never infer state from file presence alone. In particular, neither an official
JSON output nor `PROGRESS.md` proves completion without the matching committed
SQLite artifact, context snapshot, and checkpoint.

### Operational state is not a product memory interface

`current_context.json`, `context_snapshots`, and `checkpoints` are private to
the deterministic ingestion workflow. They are not a public AgentState or
memory API, are not conversational memory, do not store model reasoning, and
do not activate an agent, MCP, LangGraph, or `FR-AGT-*`/`FR-MEM-*` capability.

The scripts in this workflow are internal maintenance CLIs. Their presence
does not choose or expose VietChronicle's future public CLI/API/UI. No network
or external LLM call is permitted by this protocol.

## 3. Batch identity and page roles

Page numbers are physical-PDF, one-based and inclusive. A normal batch has
exactly five target pages, up to one preceding context page, and up to one
following context page when those pages exist in the source. Since the source
has 2,546 pages, the final batch is the terminal short batch
`batch-dvsktt-2546-2546`; short batches are forbidden anywhere except source
EOF.

The retained pilot is:

| Role | Pages |
|---|---:|
| `context_before` | 25 |
| `target_pages` | 26, 27, 28, 29, 30 |
| `context_after` | 31 |

The deterministic logical ID is `batch-dvsktt-0026-0030`. The packet path is
`data/interim/batches/batch_0026_0030.json`. The staged and official output
paths are respectively:

- `data/knowledge/batches/batch_0026_0030.tmp.json`
- `data/knowledge/batches/batch_0026_0030.json`

Those paths are the legacy namespace retained for the first/registered pilot
owner. If another run overlaps the same page range, SQLite selects isolated
paths below `data/interim/{pages,batches}/runs/<run_id>/` and
`data/knowledge/batches/runs/<run_id>/`. A worker must use the state selector;
it must never infer or overwrite an artifact path merely from page numbers.

Creation time, worker identity, retry number, and claim time must not affect a
batch ID or a knowledge-record ID.

The full run uses an independent `run_id`, initial checkpoint 0, and initial
context with `next_page=1`. It schedules 510 batches: 509 complete five-page
windows and the terminal page 2546. Reaching pages 26--30 in that run does not
reuse the pilot claim, packet, output, context, or checkpoint. Canonical record
IDs may recur across independent runs only when their complete typed payload
and immutable provenance are byte-equivalent; SQLite stores run membership
separately.

## 4. Preconditions

Before starting an iteration, verify all of the following without mutating
state:

- `AGENTS.md` and this protocol have been read.
- The raw PDF exists at the canonical path and its SHA-256 matches the
  registered `document_version_id` and run.
- The requested pages are within the PDF page count.
- SQLite is readable and its schema/version is supported.
- `current_context.json` validates and agrees with the latest committed SQLite
  snapshot. If it disagrees, SQLite wins and the projection must be regenerated
  before claiming work.
- The previous completed batch has a committed context snapshot.
- The requested operation stays within explicit `start-page`, `end-page`,
  `batch-size`, and `max-batches` bounds.

A source-hash mismatch is never a warning-only condition. Reject it, or create
a deliberately separate document version/run while preserving the old run.

## 5. Mandatory logical worker iteration

One logical iteration owns exactly one batch. Perform these steps in the exact
order shown:

1. **Read `AGENTS.md`.** Apply its repository, immutability, and scope rules.
2. **Read `current_context.json`.** Treat it as a compact projection, not the
   authority for completion.
3. **Read SQLite state.** Check the run, source identity, prior snapshot,
   checkpoint, batch status, unresolved spans, and active review items.
4. **Claim one `PENDING` batch.** Use an atomic SQLite transaction and obtain a
   durable worker/claim token. Claim no second batch.
5. **Read the claimed batch packet.** Validate its schema, batch ID, content
   hash, source provenance, exact page roles, and embedded context snapshot.
6. **Read `context_before`.** Use it only to understand or complete a boundary;
   do not emit records owned by an earlier batch.
7. **Read the target pages.** Read five pages in ascending order, except for
   the one-page terminal source batch, and retain page-local evidence
   coordinates.
8. **Read `context_after`.** Use it to detect continuation; it cannot transfer
   ownership into the current batch.
9. **Extract typed output.** Follow Section 8, carry structural state and active
   entities, preserve/resolve open spans, and allow a zero-fact output.
10. **Write the staged output.** Write only the state-selected sibling
    `batch_NNNN_NNNN.tmp.json` (legacy or run-scoped); flush and close it before
    validation. Do not overwrite the official output at this step.
11. **Validate the Pydantic schema.** Parse with the Pydantic V2 `BatchOutput`
    contract with `extra="forbid"`; validate all nested records and provenance.
12. **Validate evidence.** Resolve evidence either to an exact packet/context
    `SourceSpan` or to a positive-length, deterministic subspan whose offsets and
    raw/normalized text exactly slice a packet page. Reject altered payloads,
    source/document mismatches, and evidence outside packet page text.
13. **Validate ownership.** Apply the `ending_evidence_page` rule in Section 7;
    reject every context-only or wrong-batch record.
14. **Validate ID uniqueness.** Recompute every deterministic ID, detect
    duplicates within the output and committed state, and ensure an identical
    retry maps to the identical record.
15. **Validate open spans.** Account for every incoming open span as still open
    or explicitly resolved; validate every new continuation and its evidence.
16. **Atomically finalize output.** Only after steps 11--15 succeed, atomically
    replace the official output with the staged file on the same filesystem.
17. **Save context.** Build a bounded `ProcessingContext`, write
    `current_context.json.tmp`, validate it with Pydantic, then atomically replace
    `current_context.json`. Retain its canonical payload/hash for the SQLite
    transaction.
18. **Commit authoritative state.** In one SQLite transaction, recheck the
    claim and source hash, register the finalized artifact, persist the context
    snapshot and open-span/review changes, advance the checkpoint, and transition
    `VALIDATED` to `COMPLETED`. Roll back the whole transaction on any error.
19. **Render progress.** Generate `PROGRESS.md` from committed SQLite plus the
    validated context projection. Also render after a recorded failure or
    review-required result.
20. **Stop the iteration.** Return success for this one batch. A finite outer
    Codex session may begin the next iteration only after re-reading
    `AGENTS.md`, the current projection, and SQLite. It must stop immediately
    on review or failure and never hold two claims.

Steps 1--20 form one logical iteration even if it crosses process boundaries.
In `prepare-only` mode, the orchestrator claims/prepares the batch and pauses
for a Codex-produced staged output. `validate-and-commit` resumes the same
logical iteration and claim; it must not claim the batch again. Resume must
verify the run ID, batch ID, claim token, source hash, and packet content hash.

No worker may manually update rows or files to simulate a successful step.
State changes go through the state-machine implementation.

## 6. State machine

The allowed status vocabulary is:

- `PENDING`
- `CLAIMED`
- `PROCESSING`
- `EXTRACTED`
- `VALIDATED`
- `COMPLETED`
- `REVIEW_REQUIRED`
- `FAILED_RETRYABLE`
- `FAILED_TERMINAL`

The normal path is:

```text
PENDING -> CLAIMED -> PROCESSING -> EXTRACTED -> VALIDATED -> COMPLETED
```

Operational failures may move an active, non-completed batch to
`FAILED_RETRYABLE` or `FAILED_TERMINAL`. A retryable batch must be explicitly
requeued to `PENDING` in a transaction before it can be claimed again. It is
never skipped to reach a later batch.

Blocking ambiguity or an unresolved review item moves the batch to
`REVIEW_REQUIRED`. It remains non-complete and does not advance the checkpoint.
After an auditable review resolution, it is requeued or revalidated through a
defined state-machine transition; editing the dashboard cannot resolve it.
The resolution operation requires both `reviewer` and `resolution_note`, is
idempotent only for the identical metadata, and still leaves the batch in
`REVIEW_REQUIRED` until explicit resume and full revalidation.

Enforce these invariants:

1. A claim transaction allows exactly one worker to change a `PENDING` row to
   `CLAIMED`.
2. `COMPLETED` is never claimable.
3. `COMPLETED` requires the immediately prior `VALIDATED` state and a registered
   official artifact.
4. A checkpoint never advances before atomic output finalization.
5. Unique deterministic keys prevent duplicate batches, artifacts, facts,
   issues, review items, snapshots, and checkpoints on rerun.
6. A provenance mismatch cannot reuse a run or checkpoint.
7. Retryable failures retain enough bounded error data to retry safely.
8. `REVIEW_REQUIRED` is not treated as completed.
9. The next batch is not eligible until the prior context snapshot is committed.
10. `PROGRESS.md` never participates in a transition or checkpoint decision.

## 7. Deterministic ownership and boundary handling

The sole ownership rule is `ending_evidence_page`:

> A record belongs to the batch whose target range contains the page number of
> its final SourceSpan in canonical locator order.

Consequences:

- Evidence wholly within `context_before` belongs to the preceding batch and
  cannot produce a new fact or mention here.
- A fact beginning in `context_before` and ending on a target page belongs to
  the current batch. It may include both context and target evidence.
- A fact beginning on a target page but continuing onto `context_after` does
  not belong to the current batch yet. Create or extend an `OpenSpan` and emit
  no incomplete `FactUnit`.
- When that carried span ends on a target page of a later batch, the later
  batch may resolve it, include all required evidence, emit the fact, and map
  the OpenSpan ID to the completing deterministic FactUnit ID(s). Disappearance
  from `open_spans` alone is never resolution.
- A fact wholly within `context_after` belongs to a later batch and cannot be
  emitted here.
- Context pages cannot independently create duplicate facts, entity mentions,
  temporal expressions, event mentions, or place references.

Canonical evidence order is `(page_number, start_char, end_char, span_id)`.
Fact identity is computed deterministically from the document version,
canonical ordered evidence span IDs, and the canonical claim; it does not
include the batch, worker, retry, or timestamp. Other record IDs likewise use
stable provenance/content inputs. This makes a retry identical while the
ownership rule prevents context overlap from creating a second record.

## 8. Extraction contract

A `FactUnit` is one independently verifiable historical proposition. Do not
equate a sentence with a fact: one sentence may contain multiple facts, and one
fact may require several source spans.

Each fact carries at least:

- a deterministic `fact_id`;
- a derived `canonical_claim`;
- ordered `evidence_span_ids` and embedded page-local `SourceSpan` evidence;
- a `hierarchy_node_id` or explicit hierarchy context;
- referenced temporal, entity, and place mention IDs;
- evidence-supported topic labels, if any;
- confidence and review status;
- extraction method/name and version;
- schema, document, document-version, and source-SHA provenance.

The canonical claim is not raw evidence. The exact evidence remains in
`SourceSpan.raw_text`, with normalized text kept separately. Do not silently
repair or guess a name, date, place, joined word, source reading, variant,
footnote, or editorial content.

Classify source material at least as:

- chronicle narrative;
- historian commentary;
- editorial note;
- footnote;
- heading;
- ruler biography; or
- temporal heading.

If a value is uncertain, use lower confidence, set `REVIEW_REQUIRED`, and
create an evidence-bearing review item. Never invent a value to satisfy the
schema. An output with zero facts is valid when the pages contain no complete,
owned proposition; it still must have valid envelope provenance, hierarchy
state, context, and open-span accounting.

## 9. Context projection and open spans

`current_context.json` contains only what the next batch needs:

```json
{
  "schema_version": "1.0",
  "document_id": "...",
  "document_version_id": "...",
  "source_sha256": "...",
  "current_section": null,
  "current_volume": null,
  "current_chronicle": null,
  "current_dynasty": null,
  "current_ruler": null,
  "current_regnal_era": null,
  "last_completed_page": 0,
  "next_page": 1,
  "last_fact_id": null,
  "active_entities": [],
  "open_spans": [],
  "normalization_decisions": [],
  "review_notes": [],
  "updated_at": "..."
}
```

The concrete Pydantic model may include deterministic envelope fields such as
`context_id`, extractor metadata, and embedded evidence, but it must forbid
unknown fields and retain all fields above.

Keep list sizes bounded. Retain active, unresolved information; supersede stale
entries instead of appending an unlimited history. Store history in SQLite
snapshots, issues, and review rows. Do not store private model reasoning.

Every incoming open span must have exactly one outcome in a candidate output:

- it remains `OPEN`, with updated bounded evidence/last-seen information; or
- it is `RESOLVED`, names the resolving batch, and is removed from the next
  compact context after its resolution is committed.

New unfinished target content becomes a deterministic open span with source
evidence, origin batch, start/last-seen pages, continuation page, and content
type. A crash, retry, zero-fact result, or review-required result must not lose
it.

## 10. Validation and review behavior

Validation covers four independent dimensions:

1. **Schema:** Pydantic V2, `extra="forbid"`, types, enums, bounds, and required
   provenance.
2. **Evidence:** exact packet/context span identity or a verified precise packet-
   page subspan, positive length, page-local offsets, exact raw/normalized text,
   canonical evidence order, and source/document/extractor provenance.
3. **Ownership and identity:** ending-page ownership, deterministic IDs,
   internal references, and uniqueness against the output and committed state.
4. **Continuation:** all incoming, new, and resolved open spans are accounted
   for consistently in output, next context, and SQLite.

An invalid output remains non-authoritative. Do not rename it to the official
path, save a success context, register it as completed, or advance the
checkpoint. Persist bounded `ValidationIssue` and `ReviewItem` records through
the state machine and append generated JSONL views under `data/review/` where
the implementation provides them.

A batch with a blocking review item or review-required fact cannot become
`COMPLETED`, even when its JSON is schema-valid. `--stop-on-review` stops the
bounded loop after recording/rendering that status; it does not reinterpret
review as success.

## 11. Atomic finalization and crash recovery

Output and context use same-directory temporary files so atomic replace does
not cross filesystems. Flush and close a temporary file before parsing it back
for validation and replacement.

`current_context.json` is a mutable projection of the latest committed
`context_snapshots` row, not an immutable per-batch artifact. Historical
snapshots remain in SQLite; initialization may reconstruct a stale or ahead-of-
checkpoint projection from that authoritative payload.

Completed-artifact schema migration first records a `PREPARED` SQLite journal
row containing the exact old/new packet and output hashes. Re-entry accepts only
the ordered old/old, new/old, or new/new hash pairs, then marks the journal
`COMPLETED` in the same transaction that updates artifact metadata. A different
hash is tampering, not a recoverable migration window.

The filesystem and SQLite cannot share one native transaction, so recovery is
defined explicitly:

| Crash point | Authoritative interpretation and recovery |
|---|---|
| Before step 16 | The `.tmp.json` file is only a candidate. Revalidate or replace it; checkpoint is unchanged. |
| After step 16, before step 17 | SQLite still says incomplete. Resume may adopt the official output only after exact provenance, packet/content hash, ownership, IDs, and claim checks; otherwise require review/failure. |
| After step 17, before step 18 | SQLite still wins. Treat the context file as an ahead-of-checkpoint projection, reconstruct it from the last committed snapshot, then safely resume/adopt the validated output. |
| During step 18 | SQLite rollback leaves no partial artifact/snapshot/checkpoint transition. Resume follows the rows that actually committed. |
| After step 18, before step 19 | The batch is complete. Re-render `current_context.json` if needed and render `PROGRESS.md`; never redo knowledge extraction. |

Artifact adoption is idempotent, not a shortcut around validation. The
official file must be at the deterministic path and byte/content-hash
equivalent to the candidate for that exact run and batch. Conflicting content
at the official path is a review/failure condition; never silently overwrite a
different committed artifact.

## 12. Orchestration modes and bounds

The bounded orchestrator supports two internal modes and never invokes a
model:

- `prepare-only`: select/claim one eligible batch, create its packet without an
  LLM or network call, and pause for a Codex-created staged output.
- `validate-and-commit`: resume that claim, validate the staged output, finalize
  it, persist context/state, and render progress.

It must also honor `--start-page`, `--end-page`, `--batch-size`,
`--max-batches`, `--resume`, `--stop-on-review`, and `--dry-run`. A dry run may
report intended operations but cannot claim, write, transition, or checkpoint.
Each CLI invocation performs at most one action for one batch. `max-batches`
remains a finite supervisor bound, not permission to claim multiple batches in
one worker iteration.

Representative internal commands are:

```powershell
python scripts/prepare_batch.py --start-page 26 --page-count 5 --context-before 1 --context-after 1
python scripts/run_batch_loop.py --start-page 26 --end-page 40 --batch-size 5 --max-batches 3 --resume --stop-on-review
python scripts/run_batch_loop.py --start-page 1 --end-page 2546 --batch-size 5 --max-batches 510 --resume --stop-on-review
python scripts/render_progress.py
python scripts/resolve_review_item.py --run-id RUN_ID --review-item-id REVIEW_ID --reviewer OPERATOR --resolution-note "auditable decision"
python scripts/migrate_pilot_artifacts.py --run-id RUN_ID
```

These are operator/developer entry points for the data pipeline, not a public
product CLI contract.

## 13. Progress rendering

Only `scripts/render_progress.py` writes `PROGRESS.md`. It reads SQLite and the
validated context projection and renders:

1. current state;
2. current structural context;
3. last completed page;
4. next pending batch;
5. completed batch count;
6. review-required batches;
7. failed batches;
8. open spans;
9. active entities;
10. recent batch history; and
11. validation summary.

Render after completion, a recorded failure, or a review-required stop. If the
renderer fails after a state transaction, leave authoritative state intact and
rerun the renderer; never roll back or fabricate progress by editing Markdown.

## 14. Pilot regression and full-run gates

The retained 26--30 pilot must continue to demonstrate all of the following:

- the packet contains target pages 26--30 and context pages 25 and 31;
- SQLite permits one claim and rejects a concurrent second claim;
- the initial and next `current_context.json` files validate;
- a sample `BatchOutput` validates without network access;
- final output appears only through atomic replacement after validation;
- checkpoint advances only after final output and context persistence;
- `PROGRESS.md` is generated from state;
- rerun/adoption creates no duplicate batch, artifact, fact, issue, or snapshot;
- context-only evidence creates no duplicate fact;
- an incomplete boundary remains as an open span;
- a simulated crash resumes from SQLite consistently; and
- pages 1, 3, and 5 were checked independently without becoming completed
  pilot knowledge batches.

Before and throughout the separate full run, additionally require:

- source SHA-256 and physical page count remain exactly registered;
- the first batch is pages 1--5 with no `context_before` and page 6 as
  non-owning `context_after`;
- image-only pages retain warnings and never cause invented text;
- the final batch is 2546--2546 with page 2545 as `context_before` and no
  `context_after`;
- the pilot and full run may share canonical IDs only for identical typed
  payloads while retaining separate run occurrences;
- an unreviewed outgoing OpenSpan at source EOF cannot advance the checkpoint;
- every iteration stops on review or failure; and
- no external API, network service, automatic model adapter, retrieval,
  embedding, GraphRAG, UI, or answer generation is used.
