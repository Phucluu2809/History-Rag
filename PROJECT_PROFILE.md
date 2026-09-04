# VietChronicle Project Profile

| Field | Value |
|---|---|
| Profile ID | `vietchronicle-historical` |
| Status | **Draft for product features; local full-corpus data work order active** |
| Project | VietChronicle |
| Last reviewed | 2026-07-18 |
| Scope owner | **Pending assignment** |
| Blueprint | [`specifications/README.md`](specifications/README.md), version 1.0 |
| Current authorized milestone | Local, no-egress source/knowledge extraction WIP for PDF pages 1–2546 under the 2026-07-31 repository-operator directive, plus a rebuildable local TOC structural Neo4j projection under the 2026-09-03 follow-up; canonical publication and other product features remain unapproved |
| D0 decision record | [`docs/D0_DECISION_RECORD.md`](docs/D0_DECISION_RECORD.md), currently `Proposed` |

## 1. Purpose and applicability rule

VietChronicle is proposed as a citation-grounded historical RAG project for
the *Đại Việt Sử Ký Toàn Thư* corpus. It uses `specifications/` as a reference
architecture, not as an instruction to build every platform capability.

Only a capability and its linked FR/NFRs marked **Enabled** in this profile
become implementation scope after this profile is accepted. The statuses mean:

| Status | Meaning |
|---|---|
| `Enabled` | In scope after profile approval; implementation still needs a task and acceptance criteria. |
| `Deferred` | May be reconsidered at a named gate; do not implement or expose an interface yet. |
| `Disabled` | Not part of this profile/release boundary. |
| `Pending decision` | A product, security or architecture choice is missing; only documentation or safe research is allowed. |

Because this profile is currently **Draft**, rows marked `Enabled` do not by
themselves authorize product-feature implementation. The repository operator's
2026-07-31 task is a narrow exception for local data processing only: Codex may
produce restart-safe source and knowledge WIP artifacts for the immutable PDF
without an external API or corpus egress. This exception does not approve a
canonical release, retrieval, embeddings, GraphRAG, generation, an API, a UI,
or unresolved owner-controlled manifest fields.

### Requirement-facet rule

A reference to a universal FR/NFR ID in this profile is **not** a selection of
the whole requirement. The project requirement table below names the exact
facet that applies and the facets explicitly not selected. Anything not written
as an exact active facet remains `Deferred`, `Disabled` or `Pending decision`.
If a reference requirement cannot be safely split into an explicit facet, it
must remain `Pending decision` until a project-level acceptance criterion is
approved.

## 2. Known facts and proposed boundary

### Known facts

- The repository contains one local PDF at
  `data/raw/documents/Dai-viet-su-ki-toan-thu.pdf`.
- `data/raw/manifest.json` has not yet declared a canonical corpus contract.
- The historical design documents describe a source-first, citation-grounded
  RAG with the chain `SourceSpan → EventMention → CanonicalEvent`.
- No tenant/authentication model, approved model provider, deployment target
  or product interface has been accepted.

### Proposed product boundary

The proposed first product slice is a **local, text-first historical corpus
grounding and retrieval baseline**. It starts with immutable PDF provenance,
page/word coordinates, `SourceSpan` and an eventual lexical retrieval baseline.
Hierarchy is a deferred expansion, not an active authorization. The proposal
does not assume an external LLM, a hosted service or a multi-user deployment.

This is deliberately narrower than a generic RAG platform and narrower than
the full historical roadmap. It can expand only through a profile update and,
when architectural, an accepted ADR.

## 3. Capability activation matrix

| Capability | Status | Rationale and activation gate |
|---|---|---|
| Local PDF source registration, checksum and immutable raw artifact | `Enabled` | Required for corpus provenance; define the canonical manifest before parsing. |
| Native PDF extraction, page coordinates and `WordBox` | `Enabled` | Required for auditable page/span citations; validate on a representative pilot first. |
| `SourceSpan`, raw/normalized/search text and lineage | `Enabled` | Core citation invariant. The first slice permits only page-local, parser-emitted layout-block spans; it does not reconstruct semantic paragraphs, hierarchy or footnotes. |
| Paragraph, hierarchy and footnote reconstruction | `Deferred` | Activate only after extraction quality is measured. |
| Lexical/BM25 retrieval-only baseline | `Enabled` | First query slice after corpus-grounding artifacts and evaluation fixtures exist. |
| Dense/vector retrieval and reranking | `Pending decision` | Requires an embedding/provider, vector-store and evaluation decision. |
| Source-grounded EntityMention, TemporalExpression and EventMention WIP | `Enabled` | Authorized only as evidence-bearing local extraction records in the 2026-07-31 full-corpus work order. Canonical entity resolution, TemporalRecord publication and CanonicalEvent aggregation remain pending. |
| Structural heading/context carry | `Enabled` | Preserve evidence-backed section/volume/chronicle/dynasty/ruler context during extraction. Canonical hierarchy publication and tree retrieval remain deferred. |
| Historical hierarchical retrieval | `Deferred` | Depends on hierarchy quality gate. |
| Local TOC structural Neo4j projection | `Enabled` by narrow operator directive | Rebuildable local projection of source-backed Book/Series/Volume/Page/SourceSpan structure only; SQLite and validated JSON remain authoritative. |
| Generic graph retrieval and GraphRAG | `Disabled` | The local structural projection is not authorization for semantic graph inference, retrieval or GraphRAG. |
| OCR Hán–Nôm or full-corpus OCR | `Deferred` | Page-quality fallback only; never enable corpus-wide OCR by assumption. |
| Visual retrieval over the entire corpus | `Disabled` | Separate from later PDF evidence highlighting. |
| LLM answer generation, claim verification and abstention | `Deferred` | Activate only after retrieval-only evidence/citation evaluation passes and provider policy is approved. |
| Exhaustive list-query Coverage Checker | `Pending decision` | Requires explicit commitment that completeness is an MVP promise. |
| CLI | `Pending decision` | Decide the first **public** interface (CLI, API or UI) before adding one. This decision does not block the internal Python library/evaluation runner selected by `PR-RET-001`. |
| FastAPI and web UI | `Pending decision` | Not required for corpus-grounding or the internal retrieval-only pilot; no endpoint is authorized before its interface decision. |
| Multi-tenant, RBAC and document ACL | `Pending decision` | Do not infer single-tenant or multi-tenant semantics from the current corpus. |
| Code intelligence | `Disabled` | Outside historical-RAG product scope. |
| Agents, LangGraph, MCP and durable memory | `Disabled` | No approved use case; keep deterministic workflows first. |
| Distributed workers, queue and cloud scale-out | `Disabled` | Reconsider only after an approved scale/SLO requirement. |
| Evaluation, regression fixtures and provenance checks | `Enabled` | Begin with deterministic pilot fixtures and evidence checks. |

## 4. Project requirements and blueprint facets

The following project requirements are proposed for the current target scope.
They are a facet map, not a blanket selection of a named blueprint family.

| Project requirement | Status | Blueprint reference | Exact active facet | Explicitly not selected now |
|---|---|---|---|---|
| `PR-ING-001` Corpus identity | `Enabled` | `FR-ING-003` | Record a SHA-256 fingerprint and canonical manifest for the local PDF. | Exact/near deduplication, scheduled/incremental sync and additional connectors. |
| `PR-ING-002` Native extraction | `Enabled` | `FR-ING-005` | Extract native PDF text, page/word geometry, and page-local parser-emitted layout blocks for `SourceSpan` segmentation only. | OCR, images, tables, equations, code, semantic paragraph reconstruction, hierarchy, footnotes and other modalities. |
| `PR-ING-003` Source locator | `Enabled` | `FR-ING-007` | Retain document version, page and coordinates when available for final citation. | Locator forms not emitted by the chosen parser. |
| `PR-MNT-001` Deterministic artifacts | `Enabled` | `NFR-MNT-003`, `NFR-MNT-004`, `NFR-EXP-002` | Typed/versioned local artifacts, deterministic checks and reconstructable provenance lineage; a local single-writer staging, validation and completion marker for one deterministic artifact set. | `NFR-EXP-001` answer traces, distributed observability, production tracing infrastructure, provider-specific contracts and a general publishing service. |
| `PR-RET-001` Internal lexical baseline | `Enabled` | `FR-RET-001`, `FR-RET-003`, local provenance/index-metadata facet of `FR-RET-008` | A local/internal Python library and evaluation-runner lexical evidence lookup. It applies only deterministic Unicode/casefold/canonical-whitespace query normalization matching `search_text`, and returns span/document/page provenance, rank/score and pinned local-index metadata; it exposes no CLI, API, UI or public endpoint. | Language detection, intent/query classification, routing, ACL proof/authentication, dense/tree/graph/code/SQL/tool retrieval, fusion, reranking and all public interfaces. |
| `PR-EVA-001` Pilot evaluation | `Enabled` | `FR-EVA-001..002` | A small versioned pilot fixture, deterministic baseline report and gate for expanding scope. | `FR-EVA-003` automated experiment/release gate, online feedback, production release automation and platform-wide slices. |
| `PR-SEC-001` Local ingestion safety | `Enabled` | Local facets of `NFR-SEC-003`, `NFR-SEC-004` | Validate local PDF path/type/size bounds and block corpus egress to unapproved providers. | Tenant isolation, remote connector/SSRF controls and provider routing before a provider is approved. |
| `PR-TREE-001` Hierarchy | `Deferred` | `FR-ING-008`, `FR-GRA-005` | Parent/child source hierarchy after extraction quality has a defined gate. `FR-GRA-005` is a hierarchy-only exception and does not enable generic graph retrieval, GraphRAG, graph stores or entity/relation extraction. | Tree retrieval before that gate passes; generic graph capabilities remain disabled. |
| `PR-RET-002` Authorization-aware results | `Pending decision` | `FR-RET-008` | Requires an approved user/tenant/ACL model and an authorization proof contract. | Any ACL-proof claim in the local baseline. |
| `PR-RET-003` Retrieval-only endpoint | `Pending decision` | `FR-RET-010` | Requires a decision on CLI/API/UI and its public contract. | A public retrieval endpoint. |

`FR-COD-*`, `FR-AGT-*`, `FR-MEM-*`, every generic `FR-GRA-*` facet other than
the deferred hierarchy-only `FR-GRA-005`, and the platform-scale operations
families are not selected for this profile. `FR-GEN-*`, dense
retrieval and tenancy/ACL requirements become applicable only through an
accepted profile update.

## 5. Project invariants

These invariants are proposed regardless of retrieval/model choices:

1. The raw PDF is immutable; derived artifacts and model output never overwrite it.
2. A final citation resolves to a versioned `SourceSpan`, then to a document and
   page (and coordinates when available), not to a summary or embedding chunk.
3. Raw text, normalized text and search text remain distinct and transformations
   retain lineage/version information.
4. A derived index is rebuildable from canonical derived artifacts and manifests.
5. If answer generation is later enabled, every factual claim must have evidence
   or be narrowed/omitted; an unsupported core answer must abstain.
6. If exhaustive list queries are later enabled, top-k ranking alone must never
   be treated as proof of completeness.
7. No agent, memory or MCP capability is added incidentally through a framework
   dependency or convenience abstraction.

## 6. Acceptance gates and delivery order

| Gate | Required outcome before the next gate |
|---|---|
| D0 — Profile acceptance | Owner, corpus contract, data classification, user/access boundary and current release scope are approved; pending decisions that block the next task are resolved. |
| F0 — Foundation | Reproducible environment, dependency/lock policy, a usable corpus manifest, test harness and accepted parser policy are established. G1 parser/product code is not authorized by F0 alone. |
| C0 — Pilot contract | The exact pilot page set, fixture, measurable thresholds/failure route, artifact/coordinate/safety/publication contract and ADR-0004 are accepted before G1 parser implementation. |
| G1 — Corpus grounding pilot | After C0, produce fixed-pilot page/source artifacts with checksum, parser metadata and provenance checks. |
| R1 — Internal retrieval baseline | Lexical retrieval returns provenance-bearing evidence and passes a small deterministic evaluation set; it is not a public endpoint. |
| R2+ — Expansion | Activate dense retrieval, historical knowledge, list coverage, generation or interfaces only after their profile row and gate are approved. |

## 7. Decisions that remain pending

| Decision | Why it blocks implementation | Required before |
|---|---|---|
| Corpus contract: edition, rights, canonical filename/checksum and whether more sources are allowed | Defines manifest, retention and evaluation scope. | F0 |
| Data classification/residency and approved model-provider policy | Prevents unauthorized corpus egress. | Any external model/provider call |
| User/tenant/ACL boundary | Determines authorization design and API exposure. | Any multi-user/networked interface |
| Parser policy: native PyMuPDF-first vs MinerU/OCR-first, and fallback quality threshold | Legacy design and current parser disagree; code is not a decision record. | G1 |
| First public interface: CLI, API or UI | Determines public contract and security/operations scope. It does not block the internal Python library/evaluation runner under `PR-RET-001`. | Any CLI, API, UI or public endpoint |
| Dense retrieval/model/vector-store decision | Determines retrieval dependencies and evaluation slices. | R2 |
| Whether list/count/timeline completeness is MVP | Activates event canonicalization and Coverage Checker. | Historical knowledge work |
| Pilot fixture and quality targets: sample/range, page/source tolerance, citation/page accuracy, latency and cost | Converts G1/R1 into measurable acceptance criteria. | G1 |

## 8. Change control

- Change this profile before changing product scope or enabling a deferred
  capability.
- Add an ADR under [`docs/adr/`](docs/adr/) for a significant architecture
  choice, including parser policy, provider/data routing, tenancy or storage.
- Update the applicable rows in
  [`specifications/TRACEABILITY_MATRIX.md`](specifications/TRACEABILITY_MATRIX.md)
  before the first implementation task for that gate; the D0/F0 planned
  baseline is already recorded there as a proposal and must be replaced with
  concrete evidence as work proceeds.
- Do not treat legacy design/roadmap text or existing code as implicit approval
  for a capability that this profile marks `Pending decision`, `Deferred` or
  `Disabled`.
