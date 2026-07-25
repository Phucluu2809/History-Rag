# Canonical Data Model

## 1. Design goals

- Một canonical model chung cho tài liệu, multimodal content, graph, code và memory.
- Mọi derived artifact có provenance, version và lineage.
- Stable identifiers không phụ thuộc database cụ thể.
- Security labels và ACL theo resource từ đầu, không bổ sung muộn.
- Cho phép temporal knowledge, contradiction và delete propagation.

## 2. Identity hierarchy

```text
Tenant
└── Project / Workspace
    ├── Corpus
    │   ├── Source
    │   │   └── SourceItem
    │   │       └── DocumentVersion
    │   │           ├── DocumentNode (tree)
    │   │           ├── Segment / Evidence
    │   │           ├── MediaAsset / Table / Equation
    │   │           └── ExtractedEntity / Relation
    │   └── IndexGeneration
    ├── Prompt/Model/Retrieval Profile
    ├── Conversation / QueryExecution
    ├── MemoryRecord
    └── EvaluationDataset / Experiment
```

## 3. Identifier conventions

- UUIDv7/ULID cho entity mutable/orderable.
- Content-addressed hash cho immutable raw/parsed artifact.
- Stable source logical key + version ID cho source updates.
- `evidence_id` phải ổn định trong cùng document version; có thể thay khi segmentation algorithm version đổi.
- ID luôn scope bằng tenant; API không chấp nhận ID mà không authorize ownership.

## 4. Core entities

### Tenant

| Field | Type | Notes |
|---|---|---|
| `tenant_id` | UUID | Primary scope |
| `name` | string | Display name |
| `status` | enum | active/suspended/deleting |
| `data_region` | string | Residency |
| `policy_profile_id` | UUID | Default policy |
| `created_at` | timestamp | Audit |

### Project

| Field | Type | Notes |
|---|---|---|
| `project_id` | UUID | Scope |
| `tenant_id` | UUID | FK/security partition |
| `slug` | string | Unique within tenant |
| `profile_id` | UUID | Project profile |
| `default_corpus_ids` | array/ref | Query defaults |
| `risk_tier` | enum | Default risk |
| `status` | enum | lifecycle |

### Source

| Field | Type | Notes |
|---|---|---|
| `source_id` | UUID | Connector instance |
| `connector_type` | string | file/web/repo/db/custom |
| `config_ref` | encrypted ref | No plaintext secret |
| `sync_mode` | enum | full/incremental/event |
| `classification` | enum | public/internal/confidential/restricted |
| `acl_template_id` | UUID | Inherited permissions |
| `cursor` | JSON | Incremental checkpoint |
| `status` | enum | active/paused/error |

### SourceItem

Logical item from a source, e.g. file path, URL, database record or repository snapshot.

```json
{
  "source_item_id": "...",
  "source_id": "...",
  "external_key": "docs/policy.pdf",
  "external_version": "etag-or-commit",
  "content_hash": "sha256:...",
  "mime_type": "application/pdf",
  "size_bytes": 12345,
  "modified_at_source": "...",
  "raw_object_ref": "s3://...",
  "classification": "internal",
  "acl_set_id": "...",
  "lifecycle_state": "active"
}
```

### DocumentVersion

- `document_id`: logical document across updates.
- `document_version_id`: immutable parsed generation for one source item version.
- `parser_name`, `parser_version`, `ocr_version`.
- `language`, `title`, `authors`, `created_at_source`, `valid_from`, `valid_to`.
- `raw_hash`, `parsed_hash`, `canonical_schema_version`.
- `quality_score`, `quality_flags`.
- `security_label`, `acl_set_id`.
- `supersedes_version_id`.

### DocumentNode

Represents hierarchical structure.

| Field | Description |
|---|---|
| `node_id` | Stable within document version |
| `parent_node_id` | Tree parent |
| `node_type` | document/chapter/section/paragraph/list/table/figure/code/etc. |
| `path` | Materialized path or ltree |
| `ordinal` | Source order |
| `heading` | Optional title |
| `text_ref` | Canonical content/object ref |
| `summary_ref` | Optional generated summary |
| `page_start/end` | Page provenance |
| `bbox` | Optional page region |
| `token_count` | Budgeting |
| `acl_set_id` | Inherited/overridden ACL |

### Segment / Evidence

`Evidence` là đơn vị retrieval và citation; không nhất thiết bằng “chunk”.

```json
{
  "evidence_id": "...",
  "document_version_id": "...",
  "node_id": "...",
  "evidence_type": "text|table|image|equation|code|graph_fact",
  "content_ref": "...",
  "display_text": "...",
  "ordinal": 42,
  "parent_evidence_id": null,
  "neighbor_ids": ["..."],
  "source_locator": {
    "page": 7,
    "line_start": 120,
    "line_end": 143,
    "bbox": [0.1, 0.2, 0.8, 0.5],
    "byte_start": null,
    "byte_end": null
  },
  "content_hash": "...",
  "segmenter_version": "...",
  "security_label": "internal",
  "acl_set_id": "..."
}
```

### MediaAsset

- Original/extracted image, audio, video frame, table render hoặc equation render.
- `asset_id`, `document_version_id`, `node_id`, `mime_type`, dimensions, object ref.
- OCR/caption/transcript refs với model/version/confidence.
- Source locator và checksum.

### Table model

- `table_id`, caption, page/bbox.
- Structured rows/cells; merged-cell metadata.
- Cell-level source locator khi parser hỗ trợ.
- Rendered image ref và text serialization.
- Table summary là derived artifact, không thay raw cells.

## 5. Index entities

### IndexGeneration

```json
{
  "index_generation_id": "...",
  "tenant_id": "...",
  "project_id": "...",
  "corpus_id": "...",
  "index_family": "lexical|vector|tree|graph|code",
  "schema_version": "1.0",
  "algorithm_version": "...",
  "embedding_model_version": "...",
  "source_snapshot_id": "...",
  "state": "ACTIVE",
  "built_at": "...",
  "validated_at": "...",
  "manifest_hash": "...",
  "counts": {},
  "quality_report_ref": "..."
}
```

### IndexManifest

Maps project/corpus + family to active generation. Query pin toàn bộ manifest snapshot tại request start.

### EmbeddingRecord

- `evidence_id`, model/version, dimension, vector ref, normalized flag.
- Không dùng lại vector khi content hash hoặc preprocessing/model version đổi.

### LexicalRecord

- `evidence_id`, language analyzer/version, searchable fields và term metadata.

### TreeIndexRecord

- `node_id`, parent, path, summary, keywords, child refs, subtree statistics.
- Tree search trace lưu nodes considered/selected và reason/score.

## 6. Knowledge graph

### Entity

- `entity_id`, canonical name, aliases, entity type, tenant/project scope.
- `valid_from/to`, status, confidence.
- Evidence links; merge/split history.

### Relation

- `relation_id`, subject, predicate, object hoặc literal.
- `directed`, `valid_from/to`, confidence, extraction method/version.
- One or more `RelationEvidence` records.
- Contradiction set/status optional.

### RelationEvidence

- `relation_id`, `evidence_id`, exact quote/span ref where allowed.
- Extractor/model/version, confidence, reviewer status.

**Rule:** Không có relation production nào thiếu provenance. LLM-inferred relation phải được label khác deterministic/source-explicit relation.

## 7. Code intelligence model

### RepositorySnapshot

- `repository_id`, `commit_sha`, branch/ref, remote fingerprint.
- Language inventory, parser versions, indexed paths và ignore policy.

### CodeFile

- Path, language, content hash, snapshot, module/package, source object ref.

### Symbol

```json
{
  "symbol_id": "...",
  "snapshot_id": "...",
  "file_id": "...",
  "kind": "function|class|method|module|route|variable|type",
  "qualified_name": "pkg.module.Class.method",
  "display_name": "method",
  "signature": "...",
  "start_line": 10,
  "end_line": 35,
  "start_byte": 120,
  "end_byte": 840,
  "visibility": "public",
  "parser_version": "..."
}
```

### CodeEdge

- `from_symbol_id`, `to_symbol_id` hoặc unresolved target.
- `edge_type`: calls/imports/extends/implements/reads/writes/routes_to/configures/tests.
- Exact source span creating the relationship.
- `resolution_status`: exact/probable/ambiguous/unresolved.
- `confidence`, candidates, resolver/version.

### Impact semantics

- **Outbound context:** những dependency/callee mà symbol sử dụng.
- **Inbound impact:** caller/dependent có thể bị ảnh hưởng nếu symbol đổi.
- Không gộp hai hướng thành một “related” score không giải thích được.

## 8. Query and answer records

### QueryExecution

- Request/trace ID, actor, tenant/project, query text hash/encrypted text policy.
- Conversation context refs.
- Policy/profile/prompt/model/index versions.
- Query class, route plan, budgets.
- Timing/cost/status và error code.

### RetrievalTrace

- Strategy invocations, rewritten queries, filters, candidates.
- Score components, fusion rank, rerank score, selected/dropped reason.
- Authorization decision reference.

### Answer

- Final content, output schema/version.
- Claims and `ClaimEvidenceLink`.
- Citations, verifier report, uncertainty/refusal reason.
- Usage/cost and feedback refs.

### ClaimEvidenceLink

- Claim span/ID → evidence IDs.
- Support type: direct/derived/conflicting/insufficient.
- Entailment score/evaluator version.

## 9. Memory model

### MemoryRecord

| Field | Purpose |
|---|---|
| `memory_id` | Stable ID |
| `memory_type` | session/episodic/semantic/procedural |
| `owner_scope` | tenant/project/user/agent |
| `content` / `content_ref` | Value |
| `provenance_type/id` | Source conversation/document/action |
| `trust_tier` | verified/user-stated/inferred/untrusted |
| `confidence` | Retrieval weighting |
| `consent_basis` | Explicit/configured/legal basis |
| `sensitivity` | Classification |
| `valid_from/to` | Temporal validity |
| `ttl_at` | Expiration |
| `status` | active/superseded/disputed/deleted |
| `acl_set_id` | Access |

Memory embeddings/graph relations are derived records tied to `memory_id`; deleting base memory invalidates all derivatives.

## 10. ACL model

- `Principal`: user, group, service account, role.
- `ACLSet`: allow/deny entries, conditions, version.
- `SecurityLabel`: classification, compartments, region/provider restrictions.
- Effective permission computed deterministically; deny overrides allow.
- Index entries include filterable security tokens or join keys.
- Authorization decision includes `acl_version` and actor claims hash.

## 11. Lineage model

Every artifact records:

```text
source item/version
  → raw object hash
  → parser + version
  → parsed artifact hash
  → normalizer/segmenter + version
  → evidence IDs
  → enrichment/embedding/extractor versions
  → index generation
  → query execution
  → answer claim/citation
```

## 12. Retention and deletion states

```text
ACTIVE → SUPERSEDED → RETENTION_HOLD / EXPIRED → DELETING → TOMBSTONED → PURGED
```

- Tombstone ngăn source cũ tái xuất hiện do delayed event.
- Legal hold chặn purge nhưng vẫn có thể chặn query visibility.
- Backup purge tuân documented retention window.

## 13. Database constraints

- Tenant ID non-null trên mọi partitioned business table.
- Unique logical key theo tenant/project.
- Foreign key hoặc application-enforced referential integrity có test.
- Immutable version rows không update content; tạo version mới.
- Audit timestamps và actor cho administrative mutations.
- JSON chỉ dùng cho extensibility; fields cần filter/join phải typed/indexed.
