# VietChronicle — D0 to R1 Implementation Plan

| Field | Value |
|---|---|
| Status | **Proposed — review and owner approval required** |
| Scope | One local historical PDF → provenance-bearing pilot artifacts → internal lexical baseline |
| Governing profile | [`PROJECT_PROFILE.md`](../PROJECT_PROFILE.md), currently `Draft` |
| Governing ADR | [`ADR-0001`](adr/ADR-0001-document-governance-and-project-profile.md), currently `Proposed` |
| Code authorization now | Documentation, investigation and read-only audit only |
| Does this document authorize code? | **No.** The profile and required ADRs must be accepted first. |

## 1. Purpose, authority and document order

This is the proposed operational plan for the first VietChronicle delivery
slice. It converts the selected project facets into gates that can be reviewed,
implemented and tested without accidentally activating the whole generic RAG
platform.

It does not override the project profile, an accepted ADR, legal constraints or
the selected requirement facets. Resolve conflicts in this order:

1. Approved legal, license, security and data-handling constraints.
2. An accepted [`PROJECT_PROFILE.md`](../PROJECT_PROFILE.md).
3. Applicable clauses in [`specifications/`](../specifications/README.md).
4. Accepted ADRs in [`docs/adr/`](adr/README.md).
5. This implementation plan.
6. The legacy [system design](../SYSTEM_DESIGN_Adaptive_Historical_RAG_v2.md)
   and [master plan](../MASTER_PLAN_Adaptive_Historical_RAG_aligned_v3.md).

Until D0 is accepted, this document is a reviewable proposal only. It must not
be used to set an owner, accept an ADR, declare a corpus licensed, enable a
pending capability or start product-feature code.

## 2. First-slice boundary

After the relevant gates pass, the intended slice is limited to:

- one approved local PDF and its immutable source identity;
- native PDF text and word-level geometry on a fixed pilot page set;
- provenance-bearing `Page`, `WordBox` and `SourceSpan` artifacts;
- deterministic local artifact validation and pilot evaluation; and
- an offline/internal BM25-style lexical baseline over published evidence
  spans.

The following remain out of scope through R1 unless the profile is updated
first:

- OCR/MinerU execution, full-corpus extraction, table/image/code extraction;
- semantic paragraph, hierarchy or footnote reconstruction;
- dense/vector retrieval, reranking, graph retrieval, entity/event extraction;
- LLM generation, verification, agents, memory, MCP or external providers;
- CLI, API, UI, public endpoint, multi-user access, RBAC or ACL claims; and
- deployment, distributed workers and production release automation.

### 2.1 Evidence-block boundary

G1 may create **page-local parser-emitted layout-block evidence spans**. This
is not semantic paragraph reconstruction: it must not merge, infer, repair or
label paragraphs, hierarchy or footnotes. If semantic paragraph reconstruction
is desired later, the owner must activate the relevant profile facet before
implementation.

### 2.2 Interface boundary

G1 and R1 expose Python library functions and tests only. They do not add a
CLI, HTTP endpoint, web page, renderer or user-facing query interface. D0 must
clarify that `PR-RET-001` authorizes this internal library/evaluation runner and
that the first-interface decision applies before a CLI, API, UI or public
endpoint. `PR-RET-003` remains pending through R1.

### 2.3 Artifact-publication boundary

The local run marker described below is a deterministic artifact-set completion
marker under `PR-MNT-001`. It is not a generic ingestion service, deployment
publisher, replay platform or public index lifecycle. If the owner wants any of
those capabilities, the profile must select an additional explicit facet.

## 3. Gate map

| Gate | Objective | Code allowed after the gate? | Required evidence to pass |
|---|---|---:|---|
| D0 | Establish project authority and exact first-slice scope. | Yes, for approved F0 scope. | Accepted profile, ADR-0001, owner decisions recorded. |
| F0-0 | Freeze source identity and document-version policy. | Yes, for approved F0 scope. | Accepted source-identity ADR. |
| F0-1 | Make the local environment reproducible and testable. | Yes. | Clean locked install and baseline tests pass. |
| F0-2 | Register the one immutable source. | Yes. | Canonical source manifest validates against source bytes. |
| F0-3 | Select the parser from a measured audit. | Yes, for approved G1 scope. | Audit report and accepted parser ADR. |
| C0 | Freeze fixture, artifact/schema contract, safety controls and acceptance criteria. | Yes, for approved G1 scope. | Accepted artifact ADR and approved fixture/threshold record. |
| G1 | Produce and validate pilot evidence artifacts. | Yes, for approved R1 scope. | Published complete artifact set and G1 report. |
| R1-0 | Choose lexical implementation and evaluation contract. | Yes, for R1 only. | Owner/reviewer-approved tokenizer, index, fixture and targets. |
| R1 | Build and evaluate the internal lexical baseline. | No automatic expansion. | Published index metadata and R1 evaluation report. |
| G2 | Full-corpus native extraction, if later wanted. | Only after a new gate. | Profile confirmation, quality evidence, rebuild and rollback plan. |

No gate is passed merely because a document exists. Its required evidence must
be recorded, reviewed and attributable to the appropriate owner.

## 4. D0 — Governance and approval

### D0.1 Documentation-only corrections

Before any status becomes `Accepted`, make the following consistency fixes.
They are documentation work; they do not authorize product code.

1. In ADR-0001, state that a `Draft` profile authorizes no product-feature code
   regardless of individual capability status.
2. In ADR-0001, state that ADRs are required for significant architecture,
   storage, provider, tenancy or persistent-data-model decisions—not routine
   tests, bug fixes or documentation edits.
3. In the profile, remove unselected `FR-EVA-003` from `PR-EVA-001` and
   unselected `NFR-EXP-001` from `PR-MNT-001`.
4. Clarify the deliberate `FR-GRA-005` deferred tree facet so it does not
   contradict the generic graph exclusion.
5. State in the README that F0 precedes G1.
6. Resolve the R1-interface wording described in section 2.2.
7. Add the exact active facets required by this plan: parser-emitted,
   page-local layout-block `SourceSpan` segmentation only (not semantic
   paragraph reconstruction), and local single-writer staging, validation and
   completion marking for deterministic artifacts. Do not leave either as an
   optional interpretation after the profile is accepted.
8. Add planned F0 traceability rows before the first F0 product implementation
   task. Later gates extend those rows with actual code, tests and reports.

### D0.2 Owner decision record

The project owner records the following values in the profile or a linked
decision record. Every approval records the role, a named/stable identity, date
and evidence reference. A single named person may hold several roles, but the
roles must be explicit.

| Decision | Required record | Approver |
|---|---|---|
| Scope/product owner | Name or stable alias and decision date. | Project sponsor/owner |
| Reviewer/evaluation owner | Name or stable alias; may be the owner for a solo project. | Scope owner |
| Corpus key | Stable local corpus label, e.g. `dai-viet-su-ki-toan-thu`. | Data owner |
| Edition and rights | Edition/publisher/source details and evidence supporting permitted use. Do not treat an unsupported assertion as rights clearance. | Data owner / authorized reviewer |
| Canonical source | Relative path, canonical filename, full SHA-256, byte size and PDF page count measured from the actual file. | Data owner |
| Data classification | Classification and rule that no corpus content leaves the local machine/provider boundary in D0–R1. | Security/data owner |
| Access boundary | Trusted local single operator, no network exposure, no multi-user service and no authentication claim. This does not decide future tenancy. | Scope + security owner |
| Release scope | Local development only; no public endpoint or production release. | Scope owner |
| Additional sources | Explicitly allowed or disallowed for the first slice. | Scope owner |
| Source/distribution and retention policy | Whether the raw PDF, source manifest, snapshots, generated artifacts and failed attempts may be committed, retained or redistributed; include a retention window. | Data + scope owner |

Hashing and measuring the existing local PDF are read-only audit tasks. An
agent may report results, but only the named data owner may designate a checksum
as canonical.

### D0.3 Acceptance action

Only after D0.1 and D0.2 are complete:

1. Set the profile status to `Accepted`, fill its owner and update its current
   authorized milestone.
2. Set ADR-0001 and the ADR index entry to `Accepted`, recording decision owner
   and date.
3. Create the planned traceability baseline for F0-0, F0-1 and F0-2 using the
   exact profile facets; G1 evidence is added later at C0.
4. Commit or otherwise pin the accepted profile/ADR/traceability revision so later gate
   evidence can cite a stable decision state.

If any D0 value is unknown, keep the affected work blocked rather than
substituting an agent assumption.

## 5. F0 — Reproducible foundation and source registration

### F0-0 Source identity contract

This decision occurs **before** the canonical source manifest is written.
Record it in a proposed ADR, accept it, then implement it. ADR-0003 freezes
only source identity and the manifest contract; it does not freeze WordBox or
SourceSpan locators before C0 defines their extraction mapping.

The recommended v1 policy is:

```text
corpus_key  = owner-approved logical corpus label
document_id = H("doc-v1", corpus_key, source_sha256)
```

- `document_id` means an immutable source version. A future multi-edition
  feature may introduce a separate logical-work identifier through a profile
  update.
- `H` is SHA-256 over a canonical JSON value encoded as UTF-8 after NFC string
  normalization, with explicit key ordering, separators and namespace. The
  persistent `document_id` stores at least a 128-bit digest and an
  `id_algorithm_version` prefix.
- The existing filename-plus-checksum helper is migrated or explicitly barred
  from creating G1 persistent IDs. Exact fixture IDs must prove the new policy
  is stable across supported local environments.
- The source manifest has its own typed `SourceManifest` schema. Do not claim
  that the current `Document` model is the same contract unless its fields and
  serialization are deliberately aligned.
- Collision detection remains mandatory even with a 128-bit digest.

Page, WordBox and SourceSpan locator/ID formulas are accepted later in
ADR-0004, after C0 defines the native block/line/word mapping. This prevents
freezing IDs before the values that make them meaningful have a contract.

This policy is ADR-0003, “Source identity and document-version contract.”

### F0-1 Reproducible local environment

Use one dependency source of truth: `pyproject.toml` plus committed `uv.lock`.
`requirements.txt` is removed or generated for compatibility only; it is not a
second editable source.

The planned baseline includes:

- Python 3.11 as the locked interpreter target;
- direct runtime dependencies for Pydantic, Pydantic Settings, Loguru and
  PyMuPDF;
- a declared build system with explicit `src/vietchronicle` package discovery;
- a `dependency-groups.dev` group for pytest and other local test tooling;
- `uv lock`, then `uv sync --locked` under an approved package-bootstrap
  policy, followed by `uv run pytest`; and
- no MinerU, OCR engine, vector database, LLM SDK or provider dependency.

`PyMuPDF` is an **audit candidate** at this point, not an accepted primary
parser until F0-3 completes.

Add only local configuration needed for this slice: a workspace-root-resolved
raw-source root, runs root, maximum input size, maximum page count and log
level. Every safety check resolves from that canonical workspace root rather
than depending on the current working directory. Do not add provider keys or
model configuration to the F0 template while those capabilities are deferred.

The legacy `core.utils` compatibility adapter may be restored only so importing
the isolated `fallback.py` does not fail. New G1 code imports the approved
logging and I/O modules directly; it does not inherit MinerU behavior.

F0-1 separates dependency bootstrap from runtime behavior: a clean locked
environment must install reproducibly from the approved registry/cache policy,
then the package and baseline tests must run without application network access
or external providers.

### F0-2 Canonical source manifest

Create an identity-only manifest after F0-0. It contains no parser version,
run timestamp, parse status or mutable “latest” pointer.

```json
{
  "source_manifest_schema_version": "1.0",
  "corpus_key": "<owner-approved>",
  "documents": [
    {
      "document_id": "<doc-v1 persistent ID>",
      "canonical_path": "data/raw/documents/Dai-viet-su-ki-toan-thu.pdf",
      "filename": "Dai-viet-su-ki-toan-thu.pdf",
      "source_sha256": "<full owner-approved SHA-256>",
      "size_bytes": 0,
      "page_count": 0,
      "edition": "<approved value>",
      "rights_evidence": "<approved record reference>",
      "classification": "<approved value>"
    }
  ]
}
```

The displayed zeroes are schema placeholders only; the committed manifest uses
measured numeric values. Validation must recompute the hash and compare it to
the canonical source before G1 reads the PDF. Schema tests must prove both
serialization/deserialization compatibility and the explicit relationship (or
intentional non-relationship) between `SourceManifest` and `Document`.

### F0-3 Parser audit and ADR-0002

Run a read-only audit on a fixed 5–8-page sample selected from the source after
its page count is known. Before ADR-0002 can rely on it, the named
owner/reviewer approves the audit sample, anchor rubric and quality taxonomy.
Record actual pages, tool version, extraction flags, and the following measures:

| Measure | Required treatment |
|---|---|
| Native extracted characters | Distinguish expected blank/short pages from extraction failure. |
| Replacement/control glyph rate | Measure and classify; do not invent OCR confidence. |
| Word-box validity | Check finite values and coordinate ordering only. Page-bound acceptance waits for the C0 coordinate contract. |
| Manual anchors | Compare approved substrings and locations on the audit pages. |
| Scanned, encrypted or malformed pages | Record an explicit status and reason. |

Define a complete taxonomy before accepting the parser policy:
`SUCCESS`, `EXPECTED_BLANK`, `DEGRADED`, `NEEDS_FALLBACK` and `FAILED`. It must
define every threshold boundary, including zero-word pages. G1 never executes
the fallback: `NEEDS_FALLBACK` means quarantine and report only.

ADR-0002, “Native parser policy,” is accepted only if the audit supports the
chosen native parser. It records the fixed extraction flags, reading-order
policy, quarantine behavior and the fact that OCR remains deferred. Update the
profile reference to resolve the parser-policy decision before G1.

F0-3 is not the persistent coordinate contract: it may record the candidate
coordinate convention used by the audit, but exact locator bounds and
page-bound validation are accepted later in ADR-0004/C0.

## 6. C0 — Approve pilot contract before parser implementation

All C0 decisions are documentation/ADR work first. The order is:

```text
contract draft → ADR-0004 Proposed → owner/reviewer acceptance
→ schema/code/test implementation → G1
```

ADR-0004 is “Ingestion artifact and coordinate contract.” It must be accepted
before changing persistent `Page`, `WordBox`, `SourceSpan`, ID or artifact
schemas. It records schema-version, migration and read-compatibility policy,
including serialization/deserialization tests for any new status enum or field.

### C0-1 Fixed fixture and measurable gates

Commit or pin the following before writing G1 parser code:

- the exact **set** of one-based pilot page numbers, not just an approximate
  range;
- expected pilot page count and a manual-audit subset;
- expected text anchors, expected blank pages and expected word-count ranges;
- a synthetic fixture with independently recorded expected coordinate and
  transform values (not values recomputed by the implementation under test);
- an approved locator/citation audit protocol;
- a numerical failure budget, latency limit and local cost/resource limit; and
- an explicit failure route: diagnostics may remain unpublished, but a failed
  gate never produces a complete artifact set.

The owner/reviewer fills numerical values. Blank targets mean G1 is not ready
to start. At minimum, the contract must require:

| Check | Gate behavior |
|---|---|
| Exact selected page set and no duplicate pages | Fail G1 if unequal. |
| Manual text/location anchors | Fail G1 if an approved anchor fails. |
| Duplicate persistent IDs | Fail G1. |
| Dangling evidence locator | Fail G1 for a geometry-eligible span. |
| Valid WordBox ratio | Compare to the owner-approved threshold; fail below it. |
| Raw-source hash | Fail if the parsed snapshot differs from the manifest. |
| Citation/location audit | Fail below the owner-approved accuracy target. |

### C0-2 Text, locator and coordinate contract

The pilot uses a single explicitly configured PyMuPDF text extraction context
per page. The contract fixes text flags, block ordering and how `dict`/
`words` output maps to native `(block_no, line_no, word_no)` values. Do not
derive a span from one unversioned text order and its word IDs from another.

ADR-0004 also freezes the locator IDs only after this mapping is defined:

```text
page_id = H("page-v1", document_id, 1-based_page_number)
word_id = H("word-v1", page_id, block_no, line_no, word_no, text)
span_id = H("span-v1", document_id, page_number, block_no, local_span_no,
             first_word_id, last_word_id, raw_text, segmenter_contract_id)
```

These values use the same canonical UTF-8/NFC serialization and 128-bit
minimum digest policy as ADR-0003. `local_span_no` is local to the native page
block—not a global document ordinal—so a later full-corpus run does not renumber
pilot citations. A changed block/segmenter contract creates a new artifact
version or an explicit migration map.

`raw_text` is parser output without injected metadata. `normalized_text` and
`search_text` are pure, versioned transforms. For this slice,
`search_text` uses Unicode normalization, casefolding and canonical internal
whitespace while preserving Vietnamese diacritics.

The coordinate space is:

```text
pymupdf_unrotated_top_left_points
```

Persist page rotation, MediaBox, CropBox and CropBox position. ADR-0004 names
one exact `locator_bounds` rule in the stored unrotated coordinate space; it
must not use an ambiguous “MediaBox or CropBox” check. A `BBox` model validates
finite values and coordinate ordering; page-bound checks are cross-artifact
validation against that chosen rule. Rendering or highlighting is not
implemented in G1. A later visual feature transforms coordinates at render time
and needs its own profile gate.

The artifact schema includes at least:

| Artifact | Required data |
|---|---|
| `Page` | IDs, one-based page number, raw/normalized text, parser/version, status/reason, coordinate-space metadata and page boxes. |
| `WordBox` | IDs, page ID, native block/line/word locator, stable page-local ordinal, text and axis-aligned bbox. |
| `SourceSpan` | IDs, page-local layout-block locator, ordered word IDs, raw/normalized/search text, normalizer/segmenter versions and `locator_quality`. |
| `LexicalHit` (R1) | Non-null span ID, document/page locator, rank and finite score. |

`locator_quality` is one of `geometry`, `page_only` or `unavailable`. Only
`geometry` spans have non-empty, resolvable WordBox IDs and may enter the R1
evidence index. A page-only span may be retained for diagnosis, but cannot be
returned as a geometry citation.

### C0-3 Safe run and publication contract

Before parsing, validate a source path under the approved raw root: resolve it
without allowing symlink escape, require a regular PDF file and header, enforce
size/page bounds, safely reject malformed/encrypted input and make no network
or provider call.

Hash the approved source, copy it to a content-addressed local run snapshot,
validate the snapshot hash and parse the snapshot—not a mutable source path.
Verify the original raw PDF remains unchanged after the run.

Use a per-attempt run root with full, not truncated, fingerprints:

```text
data/runs/<document_id>/<full-source-sha256>/<full-config-hash>/attempt-<id>/
├── staging/
├── artifacts/                 # exists only after validation succeeds
└── artifact_set_manifest.json # exists only after publish succeeds
```

The canonical config fingerprint includes parser/version/flags, fixture hash,
normalizer version, segmenter version, ID algorithm version and artifact schema
version. It is calculated from canonical serialized configuration, not an
unstructured string. A single-writer lock has owner and stale-lock recovery
rules.

Separate deterministic provenance from per-attempt diagnostics:

- `canonical_provenance.json` contains source, parser, transform, schema and
  contract fingerprints but no timestamp or attempt ID;
- `attempt_metadata.json` contains attempt identity, timestamps and diagnostic
  runtime details; and
- idempotency compares canonical artifacts plus canonical provenance, never
  attempt timestamps or attempt IDs.

Publication sequence:

1. Write deterministic UTF-8 JSONL artifacts atomically into `staging/`.
2. Close, hash and validate every artifact plus all cross-artifact links.
3. Rename `staging/` to immutable `artifacts/` within the same filesystem.
4. Atomically write `artifact_set_manifest.json` last.

The completion manifest includes schema/ID/config versions, relative artifact
paths, hashes of pages, words, spans, canonical provenance **and** attempt
metadata, counts, exact page set, source hash, validation result and immutable
run/attempt identity. R1 pins the canonical artifact/config hashes, not a
timestamp. Downstream work reads only a run with this manifest. Failed attempts
retain diagnostics under retention policy but never get a completion manifest.
Do not use a Windows-dependent “latest” symlink; use an explicit JSON pointer
only if backward compatibility becomes necessary.

### C0-4 Complete G1 traceability before parser implementation

D0 has already added the planned F0 traceability baseline. Before the first G1
parser implementation task, extend the planned rows in
[`specifications/TRACEABILITY_MATRIX.md`](../specifications/TRACEABILITY_MATRIX.md):

| Exact selected facet | Implementation evidence | Test evidence | Gate evidence |
|---|---|---|---|
| `PR-ING-001` / `FR-ING-003` fingerprint-and-canonical-manifest facet only | source manifest and document ID | manifest/hash validation | F0-2 record |
| `PR-ING-002` / `FR-ING-005` native-text-and-page-geometry facet only | native extraction | synthetic + pilot parser tests | G1 report |
| `PR-ING-003` / `FR-ING-007` document-version/page/coordinate locator facet only | locator/WordBox/span linkage | geometry/linkage tests | G1 report |
| `PR-MNT-001` / `NFR-MNT-003`, `NFR-MNT-004`, `NFR-EXP-002` local typed/versioned lineage facet only | versioned artifact set and deterministic IDs | rerun/corruption tests | completion manifest |
| `PR-SEC-001` local path/type/size/no-egress facet only | local path/type/size/snapshot controls | safety tests | G1 report |
| `PR-EVA-001` / `FR-EVA-001..002` versioned pilot and deterministic baseline facet only | fixed fixture and evaluation reports | fixture validation | G1/R1 reports |

## 7. G1 — Native PDF corpus-grounding pilot

G1 runs on the fixed pilot page set only. It does not invoke OCR, MinerU, a
remote service, a CLI, a public endpoint or full-corpus extraction.

### G1.1 Pipeline

```text
approved raw PDF
→ validated content-addressed snapshot
→ Page + WordBox extraction on exact pilot pages
→ pure text normalization
→ page-local layout-block SourceSpan construction
→ cross-artifact linkage, quality and fixture validation
→ immutable published artifact set + report
```

Native extraction records parser name/version, fixed flags, one-based source
page number and page coordinate metadata. It produces no `SourceSpan` from a
`FAILED` page. A non-geometry span is excluded from the R1 evidence index.

### G1.2 Required validation

Validate before publication:

- exact selected page set, uniqueness and expected page statuses;
- source snapshot hash against the canonical manifest;
- finite, ordered and bounds-valid WordBoxes in the stored coordinate space;
- unique persistent IDs and collision detection;
- `span → word → page → document → source manifest` linkage;
- no geometry span with empty or dangling WordBox references;
- fixed audit anchors and locator/citation audit target;
- quality-taxonomy thresholds, including expected blank and degraded pages;
- deterministic JSONL record order and canonical artifact hashes; and
- unchanged original raw PDF.

### G1.3 Required tests

Tests are offline and deterministic. They include:

- a committed/static synthetic PDF or pinned fixture generator with known text,
  independently recorded expected coordinate/transform vectors, CropBox offset
  and rotations 0/90/180/270 degrees;
- model, ID and normalization determinism tests;
- page/block/line/word-to-span mapping tests, including repeated text blocks;
- path traversal, symlink escape, non-PDF, malformed and encrypted-PDF tests;
- source/hash mismatch, changed configuration, corrupted artifact, failed
  publication and crash-after-rename-before-manifest tests;
- lock/concurrent-attempt and stale-lock recovery tests;
- full fixed-pilot integration, exact-set verification and rerun comparison;
- raw-source immutability test; and
- no-network/provider test boundary.

G1 passes only when the artifact-set manifest is published and the owner-
approved report shows every mandatory criterion passing. A diagnostic staging
directory is not a successful corpus artifact.

## 8. R1 — Internal lexical baseline

R1 begins only after G1 passes and the profile’s internal-library/interface
condition from section 2.2 is resolved.

### R1-0 Decision record

The owner/reviewer approves, before R1 code:

- tokenizer and version, tested with Vietnamese diacritics;
- BM25 library and version;
- query normalization matching the indexed `search_text` transform;
- index format, content-addressed storage and retention policy;
- hyperparameters and deterministic tie-break: `score desc`, then `span_id asc`;
- versioned evaluation fixture and exact metric targets; and
- expected retrieval behavior for empty, out-of-scope and negative queries.

The evaluation fixture pins a published G1 artifact manifest/hash and contains
`dataset_id`, version, case ID, query, slice tags, expected geometry span IDs,
forbidden evidence where useful and expected no-evidence/empty-result behavior
for negative cases. It must not silently follow a “latest” artifact set.

### R1-1 Index and retriever

Build the lexical index only from `geometry` SourceSpans in one published G1
artifact set. Store it under a source-artifact and index-config fingerprint.
Use the same local staging → validate → immutable artifacts → completion
manifest pattern as G1: a retriever rejects an index with no complete index
manifest or one whose input artifact/config hashes do not match. Index metadata
contains:

- input artifact manifest and `source_spans.jsonl` hash;
- span count and exact span IDs;
- tokenizer/query-transform/library versions;
- BM25 hyperparameters;
- schema and ID algorithm versions; and
- build/run identity.

`LexicalHit` returns a non-null span ID, document ID, page locator, rank and
finite score. It is an internal Python result; it is not an API response or a
claim of ACL-aware/public retrieval.

### R1-2 Evaluation and acceptance

R1 reports Recall@K, MRR, Hit Rate, failed cases, per-slice results, input
artifact hash and index metadata. It tests deterministic ranking, stale-index
rejection, rebuild behavior, empty queries and negative queries. R1 passes only
when its approved targets are met; it does not enable answer generation or an
external interface.

## 9. G2 and later work

G2 is a separate future gate for full-corpus native extraction. It requires an
owner-approved profile confirmation, full-corpus quality thresholds, resource
budget, failure/quarantine policy, artifact/index rebuild evidence and a
rollback/retention plan. Passing G1 never authorizes G2 automatically.

Dense retrieval, semantic hierarchy, entities/events, generation, verification,
interfaces, tenancy, OCR and all disabled capabilities remain governed by their
own future profile updates and ADRs.

## 10. Repository and retention policy

Before generated data exists, define which artifacts are committed, retained or
ignored:

| Category | Default policy for this slice |
|---|---|
| Raw PDF + canonical source manifest | Retain and protect as source identity. |
| Test fixtures and evaluation datasets | Version and commit. |
| G1 run artifacts and reports | Retain under documented local policy; do not accidentally add every run to Git. |
| Failed attempts | Keep only for the approved diagnostic retention window. |
| R1 index outputs | Rebuildable; retain or ignore according to the documented local policy. |
| Secrets and `.env` | Never commit. |

## 11. Owner checklist

The following decisions are deliberately left to humans. An unchecked item is
not an implicit default.

- [ ] Name the scope owner and reviewer/evaluation owner.
- [ ] Approve edition, rights evidence, corpus key, canonical path and source
      checksum.
- [ ] Approve classification, local/no-egress boundary and local-release scope.
- [ ] Accept the profile and ADR-0001 at D0.
- [ ] Accept ADR-0003 source-identity/document-version policy before the source manifest.
- [ ] Accept ADR-0002 parser policy after its audit.
- [ ] Accept ADR-0004 artifact/coordinate contract before persistent schema
      implementation.
- [ ] Approve exact pilot page set, thresholds, latency/resource limits and
      failure budget.
- [ ] Resolve the internal-R1/public-interface wording in the profile.
- [ ] Approve R1 tokenizer, BM25 library, evaluation fixture and metric targets.
- [ ] Approve G2 separately if full-corpus work is proposed.

## 12. Independent-review checklist

Use this checklist when asking another reviewer or model to assess the plan:

1. Does any task activate a profile capability that is `Deferred`, `Disabled`
   or `Pending decision`?
2. Is every persistent schema/ID/parser decision accepted in an ADR before its
   implementation?
3. Can each gate be evaluated from pinned evidence, rather than a mutable
   “latest” artifact?
4. Are document identity, source version, locator IDs and artifact hashes
   sufficient to reconstruct a citation path?
5. Does a failed, partial or stale run remain impossible for R1 to consume?
6. Do the security controls match the local-only/no-egress claim without
   claiming unsupported tenant, provider or remote-connector controls?
7. Does R1 remain an internal lexical baseline with no interface, dense model,
   LLM or ACL claim?
