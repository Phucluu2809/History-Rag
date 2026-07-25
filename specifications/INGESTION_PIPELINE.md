# Ingestion Pipeline Specification

## 1. Objective

Biến nguồn không đồng nhất thành canonical, secure, versioned và retrieval-ready knowledge mà vẫn bảo toàn cấu trúc, provenance, ACL và khả năng rollback.

## 2. Durable state machine

```text
DISCOVERED
 → ACQUIRED
 → SCANNED
 → PARSED
 → NORMALIZED
 → SEGMENTED
 → ENRICHED
 → INDEX_STAGED
 → VALIDATED
 → PUBLISHED

Any stage → RETRY_WAIT → same stage
Any stage → QUARANTINED / FAILED / CANCELLED
Published old version → SUPERSEDED → RETENTION → PURGED
```

Mỗi transition là idempotent, có checkpoint và event. Stage output là immutable artifact ref.

## 3. Stage details

### 3.1 Discover

Inputs: connector configuration, cursor, schedule/event.

Responsibilities:

- Liệt kê source items và external version/etag/commit.
- Normalize external key.
- Apply include/exclude/ignore patterns.
- Detect creates, updates, deletes và ACL-only changes.
- Emit idempotency key: tenant + source + item key + external version + pipeline version.

### 3.2 Acquire

- Download/read qua sandboxed connector.
- SSRF protection, DNS/IP allow/deny, redirect và size/time limits.
- Store immutable raw bytes trong object store.
- Compute hash, MIME sniffing và metadata.
- Không truyền credentials nguồn vào parser.

### 3.3 Scan and classify

- Malware/virus scan.
- Archive depth/ratio/bomb limits.
- Secret/PII classification theo policy.
- Unsupported/encrypted/corrupt file handling.
- Assign security label và ACL trước mọi derived artifact.

### 3.4 Parse

Parser selection dựa trên MIME, signature, language, profile và capability.

Output tối thiểu:

- Text blocks theo reading order.
- Heading/section/list hierarchy.
- Page, line, bounding box hoặc byte ranges.
- Tables/cells, figures/images, equations.
- Links, footnotes, metadata.
- Parser quality/confidence/warnings.

Fallback chain ví dụ:

```text
native parser → layout parser → OCR → text extraction fallback → quarantine
```

Không silently OCR toàn bộ tài liệu khi native text tốt; điều này làm tăng cost và có thể giảm quality.

### 3.5 Canonicalize

- Unicode normalization, line ending và whitespace policy.
- Preserve original text/ref; normalized text là derivative.
- Language detection per document/section.
- Boilerplate/header/footer detection có evidence.
- Stable document tree và source order.
- Domain-specific cleanup là plugin, không hard-code vào core.
- Multilingual normalization không được làm mất dấu/ký tự có nghĩa.

### 3.6 Segment

Segmentation strategy registry:

- Structure-aware sections.
- Parent-child segments.
- Token-window with overlap fallback.
- Semantic boundaries.
- Table/image/equation/code atomic units.
- Code symbol-level segmentation.

Mỗi project chọn strategy qua profile. Segment phải:

- Không vượt hard token limit.
- Có parent, neighbors và source locator.
- Gắn heading/context metadata.
- Tránh overlap quá mức gây duplicate retrieval.
- Ghi algorithm/version/parameters.

### 3.7 Hierarchical tree construction

- Tận dụng document headings/layout trước khi dùng LLM.
- Tạo summaries từ bottom-up nếu được bật.
- Summary phải link đến child nodes và model/prompt version.
- Tree node có subtree stats để route/prune.
- Không thay source evidence bằng summary; summary chỉ hỗ trợ navigation.

### 3.8 Multimodal enrichment

- OCR text, image caption, chart/table interpretation, equation serialization.
- Enrichment model lựa chọn theo data classification.
- Raw asset luôn lưu độc lập.
- Generated caption/summary được label `derived`, không coi là nguồn gốc.
- Có quality threshold và human-review queue cho high-risk corpus.

### 3.9 Metadata and entity enrichment

- Keywords, taxonomy tags, entities, relations, dates, jurisdictions, product/project IDs.
- Deterministic extractors ưu tiên cho IDs, dates, code và structured fields.
- LLM extraction phải structured output + schema validation.
- Entity linking có confidence và ambiguity candidates.

### 3.10 Embedding

- Batch theo model/provider limits.
- Redact/prohibit external provider theo classification.
- Cache theo content hash + preprocessing/model version.
- Verify dimension và normalization.
- Store usage/cost; partial failure resumable.

### 3.11 Lexical indexing

- Language-aware analyzers.
- Fields: title, heading, body, identifiers, aliases, metadata.
- Exact/keyword fields cho IDs, code symbols và error strings.
- Index ACL/security filter fields.

### 3.12 Graph extraction

Knowledge documents:

- Entity/relation extraction.
- Source-explicit facts vs inferred facts.
- Temporal validity và contradiction sets.
- Provenance link cho every edge.

Code:

- Tree-sitter AST hoặc compiler/LSP adapter.
- Symbols/imports/calls/inheritance/routes/config/test relations.
- Multi-pass: parse local → resolve imports/types → connect cross-file edges → reconcile.
- Exact source span và resolution status.

### 3.13 Stage indexes

Build each family under a new generation ID. Không ghi đè active index.

- Lexical generation.
- Vector generation.
- Tree generation.
- Graph/code generation.
- Manifest chứa source snapshot, counts, versions, checksums.

### 3.14 Validate

Validation classes:

- **Structural:** no orphan nodes/evidence, valid ranges, schema compatibility.
- **Security:** every record has tenant/ACL; leakage probes.
- **Completeness:** expected item/document/segment counts.
- **Quality:** parser/OCR thresholds, sample review, table/code fixtures.
- **Retrieval smoke:** known queries return expected evidence.
- **Graph:** every edge provenance, no impossible cross-tenant refs.
- **Cost/size:** anomaly detection.

### 3.15 Publish

- Transactionally update active manifest/aliases.
- Emit `IndexGenerationActivated` event.
- Warm caches if needed.
- Keep previous generation for rollback window.
- Query already running remains pinned to old manifest.

## 4. Incremental update algorithm

```text
1. Compare connector cursor and source inventory.
2. For each item, compare external version + content hash + ACL version.
3. Unchanged content + unchanged ACL: no-op.
4. Unchanged content + changed ACL: update security projection and invalidate caches.
5. Changed content: create immutable document version and rebuild affected artifacts.
6. Deleted item: apply deny/tombstone immediately; remove derivatives in new generation.
7. Reconcile shared entities/graph/code edges.
8. Validate and atomically activate.
```

For code repositories, changed-file indexing phải tính các file phụ thuộc cần re-resolution, không chỉ parse file thay đổi.

## 5. Idempotency and retry

- Idempotency key ở job, item và stage level.
- External calls có request hash và dedup record.
- Retry chỉ cho lỗi transient; parse/schema/security errors không retry vô hạn.
- Exponential backoff + jitter.
- Maximum attempts và dead-letter reason taxonomy.
- Replay tạo execution mới nhưng reference original failure.

## 6. Deletion and revocation

Priority order:

1. Add deny/tombstone overlay để query không thấy ngay.
2. Invalidate result/context/answer caches.
3. Update active security projection/index filters.
4. Build/publish index generation không còn artifact.
5. Delete base/derived objects theo retention.
6. Record deletion certificate/audit.

## 7. Connector contract

```python
class ConnectorPort(Protocol):
    async def discover(self, cursor, limits) -> DiscoveryBatch: ...
    async def fetch(self, item_ref, byte_range=None) -> ContentStream: ...
    async def get_acl(self, item_ref) -> SourceACL: ...
    async def checkpoint(self, cursor) -> None: ...
```

Connector manifest:

```yaml
name: github_repository
version: 1.0.0
capabilities: [incremental, delete_events, acl, content_hash]
content_types: [text, code]
network_policy: allowlisted
secret_scopes: [repo:read]
max_item_bytes: 52428800
```

## 8. Parser contract

```python
class ParserPort(Protocol):
    def supports(self, media_type: str) -> SupportScore: ...
    async def parse(self, raw_ref, policy) -> ParsedArtifact: ...
```

Parser output phải deterministic nhất có thể và chứa warnings/quality. LLM parser là adapter riêng, không che giấu external calls.

## 9. Backpressure and resource governance

- Queue partition theo tenant/priority/job type.
- Per-tenant concurrency và token budget.
- Large document limits; split work by pages/files.
- GPU/OCR/model pools riêng.
- Query plane được ưu tiên trước batch ingestion.
- Circuit breaker khi downstream index/provider unhealthy.

## 10. Pipeline observability

Mỗi stage ghi:

- `job_id`, `item_id`, `stage`, `attempt`, `trace_id`.
- Input/output artifact hashes.
- Latency, bytes/pages/tokens, external calls và cost.
- Quality score/warnings.
- Error class, retryability và diagnostics ref.

Metrics tối thiểu:

- Ingestion lag/freshness.
- Throughput items/pages/MB per minute.
- Stage failure/retry/quarantine rate.
- Parser quality distribution.
- Index publish duration và rollback count.
- Delete propagation latency.

## 11. Test fixtures

Bắt buộc có corpus fixture:

- Born-digital PDF nhiều heading.
- Scanned PDF/OCR thấp và cao.
- Table merged cells, chart, image, equation.
- DOCX/PPTX/HTML/Markdown.
- Unicode/multilingual, bao gồm ngôn ngữ có dấu.
- Duplicate/near-duplicate.
- Malicious archive, oversized file, encrypted file.
- ACL variations và revocation.
- Multi-language code repository, unresolved imports, generated files.

## 12. Acceptance gates

- Không publish index có record thiếu tenant/ACL/provenance.
- Parser regression fixture không vượt threshold.
- Known-answer retrieval smoke pass.
- Delete propagation và rollback test pass.
- Stage retry không tạo duplicate records.
- Active generation luôn consistent và query-pinnable.
