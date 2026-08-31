# VietChronicle Canonical Data Architecture

| Field | Value |
|---|---|
| Scope | Local, evidence-first historical data processing |
| Status | Data-contract baseline; full-corpus execution remains gated |
| Source | *Dai Viet Su Ky Toan Thu* immutable PDF version |
| Excludes | Embeddings, retrieval, GraphRAG, answers, API and UI |

## 1. Authority and separation of concerns

Three stores have different responsibilities and must not be conflated:

1. `data/state/pipeline_state.sqlite` is authoritative only for workflow state,
   claims, checkpoints, artifacts, reviews and crash recovery.
2. Per-batch and published canonical records under `data/interim/` and
   `data/knowledge/` are the historical data source for later rebuilds.
3. `data/indexes/` contains optional serving artifacts that may be deleted and
   rebuilt. No index is canonical historical truth.

`current_context.json` is a compact projection for the next batch and
`PROGRESS.md` is a generated dashboard. Neither is a historical knowledge
database.

## 2. Source-first record graph

```text
SourceManifest
└── DocumentVersion
    └── PageArtifact
        ├── PageGeometry
        ├── TextBlock
        │   └── WordBox
        └── LocatedSourceSpan
            ├── EntityMention
            ├── TemporalExpression
            ├── ClassifiedEventMention
            └── FactUnit

HierarchyNode
└── NodeManifest (derived routing metadata only)

EntityMention[]
└── EntityAlias[]
    └── Entity

TemporalExpression[]
└── TemporalRecord

ClassifiedEventMention[]
└── CanonicalEvent

FactUnit[] / CanonicalEvent[]
└── EvidenceRelation
```

There is no persisted `AnswerUnit`. A future query pipeline may build a dynamic
EvidenceBundle, but that object is outside this data-only contract.

## 3. Source layer

### SourceManifest

The source manifest contains only immutable source identity and reviewed
governance metadata. Parser versions, run timestamps and mutable latest
pointers do not belong in it. `ACCEPTED` requires edition, rights evidence,
classification and an approval reference. Unknown owner values remain absent
under `PROPOSED`; workers never invent them.

### PageArtifact, TextBlock and WordBox

- Page numbers are one-based.
- Coordinates are finite and stored in an explicit coordinate space.
- `TextBlock` is a native page-local layout block, not an inferred semantic
  paragraph and not a FactUnit.
- Word identity uses document version, native block/line/word locators, text
  and geometry.
- Raw text is immutable. Normalized and search text are separate transforms.
- Every normalization change has a versioned `NormalizationDecision`.

### LocatedSourceSpan

A SourceSpan is the final citation evidence unit. It retains exact raw text,
page-local character offsets and optional WordBox locators. Geometry-quality
spans require resolvable word IDs. Page-only evidence may be retained for
review but cannot claim geometry precision.

Fixed-word or fixed-token splitting is forbidden for FactUnits. Operational
five-page batches are processing windows, not semantic chunks.

## 4. Structural and historical knowledge layer

### HierarchyNode

Hierarchy uses typed nodes rather than a brittle integer level:

```text
document → part → volume → chronicle → dynasty → ruler
         → regnal_era → year → section
```

The structural node contains its source title and evidence. A NodeManifest is
separate derived routing metadata and is never accepted as final evidence.
Open nodes do not guess their ending page.

### FactUnit

A FactUnit is one independently verifiable proposition. It stores a derived
`canonical_claim` and links to one or more canonical ordered SourceSpans. It
does not own a second raw quote and does not contain an embedding vector.

One sentence may yield multiple FactUnits. One FactUnit may require multiple
sentences or pages. Content that is incomplete at a batch boundary remains an
OpenSpan until a later target page completes it.

### Entities and time

EntityMention preserves the literal source surface form. Canonical entity and
alias records link mentions without rewriting the source. A title, personal
name, temple name or reign title is not silently substituted for another.

TemporalExpression preserves literal time text. TemporalRecord may add a
conservative structured interpretation with exact, approximate, ambiguous or
unknown certainty. Ambiguous candidates require review and are never collapsed
to one guessed year.

### Events and relations

EventMention records one source occurrence and its narrative role. A
CanonicalEvent is a reviewed cluster of EventMentions, not a pre-generated
answer. Wrong-merge avoidance takes priority over aggressive grouping.

Relations require SourceSpan evidence. Inferred relations also require
auditable derivation notes and review state.

## 5. Common record invariants

Canonical records use Pydantic V2 with `extra="forbid"` and carry:

- `schema_version`;
- `document_id`, `document_version_id` and `source_sha256`;
- deterministic, content/provenance-derived IDs;
- extractor name and version;
- embedded or resolvable SourceSpan evidence where the record makes a
  historical/structural assertion;
- confidence plus validation/review disposition; and
- canonical ordered locators with duplicate rejection.

Unknown values remain `null`, candidates or review items. Zero facts is a valid
batch result. No field may be guessed merely to satisfy a schema.

## 6. Batch publication

One batch output remains self-contained and claim-bound:

```text
BatchOutput
├── run / claim / packet provenance
├── target page range
├── HierarchyState
├── FactUnit[]
├── EntityMention[]
├── TemporalExpression[]
├── EventMention[]
├── OpenSpan[] and explicit resolutions
├── ValidationIssue[] / ReviewItem[]
└── next ProcessingContext
```

Validation order is schema, exact evidence, target ownership, deterministic ID
uniqueness and OpenSpan accounting. The official output is written atomically
before SQLite advances the checkpoint. A completed canonical data release has
a content-addressed `DataReleaseManifest`; partial or failed staging does not.

## 7. Serving artifacts are out of scope

The following are not fields on canonical records and are not implemented in
this milestone:

- embedding vectors or embedding model configuration;
- BM25/vector/entity/temporal indexes;
- graph projections or GraphRAG;
- query planning, EvidenceBundle creation or reranking;
- generated answers, verification, API or UI.

Future serving artifacts must pin canonical record hashes and remain fully
rebuildable.

## 8. Full-corpus work-in-progress and publication gates

The 2026-07-31 repository-operator directive authorizes a local, no-egress
work-in-progress run over physical PDF pages 1--2546. It does not turn the
`PROPOSED` source manifest into an accepted corpus contract and does not
authorize a canonical data release.

Each real batch may proceed only while all executable gates hold:

1. state-machine security regressions pass;
2. immutable source SHA-256 and page count match the registered document;
3. native extraction flags remain fixed and image-only/native-text gaps are
   explicit warnings rather than invented text;
4. every emitted knowledge record uses a precise, typed, exactly sliceable
   SourceSpan;
5. retry, crash recovery, run isolation, terminal-short-batch, deterministic
   canonical-record reuse, and review-stop tests pass; and
6. direct Codex performs one finite iteration at a time without an external
   API or corpus egress.

Canonical publication remains blocked until the owner-controlled edition,
rights, classification, retention, parser/coordinate, and release-manifest
decisions are accepted. The WIP run must not fabricate those values or emit a
`DataReleaseManifest` while they remain pending.
