# MASTER_PLAN.md
## VietChronicle — Adaptive Historical RAG for Đại Việt Sử Ký Toàn Thư

**Version:** 3.0  
**Document type:** Implementation Master Plan  
**Architecture baseline:** `SYSTEM_DESIGN.md` Version 2.0  
**Primary objective:** Xây dựng hệ thống hỏi–đáp lịch sử có truy nguyên nguồn, hỗ trợ long-tail retrieval, exhaustive list queries, event deduplication, citation chính xác và safe abstention.  
**Core principle:** **Retrieve → Constrain → Verify → Abstain**

> **Profile applicability notice (2026-07-18):** This is a historical
> project roadmap. The accepted [`PROJECT_PROFILE.md`](PROJECT_PROFILE.md)
> determines which capabilities are actually in scope and may therefore change
> sequencing in this plan. It must not be used to activate a `Deferred`,
> `Disabled` or `Pending decision` capability. See
> [`docs/adr/ADR-0001-document-governance-and-project-profile.md`](docs/adr/ADR-0001-document-governance-and-project-profile.md).
>
> **Operational-plan notice:** The proposed
> [`docs/IMPLEMENTATION_PLAN_D0_R1.md`](docs/IMPLEMENTATION_PLAN_D0_R1.md)
> defines the narrow D0-to-R1 delivery sequence once its profile and ADR gates
> are accepted. This legacy roadmap remains a domain reference and does not
> activate additional capabilities. Where this legacy document conflicts with
> the accepted profile, accepted ADRs or the current D0-to-R1 plan, those
> documents govern.

---

# 0. Quy tắc nguồn chuẩn

Tài liệu này quản lý:

```text
roadmap
phase
milestone
deliverable
task order
acceptance gate
risk
release criteria
```

Trong phạm vi D0-to-R1, danh sách ưu tiên ở
`docs/IMPLEMENTATION_PLAN_D0_R1.md` và `PROJECT_PROFILE.md` được áp dụng trước.
Phần còn lại của tài liệu legacy này chỉ là design reference. Theo đó,
`SYSTEM_DESIGN.md` là design reference cho:

```text
system architecture
component boundaries
repository structure
data zones
runtime flows
API contracts
deployment architecture
architecture decisions
```

Khi có khác biệt giữa hai tài liệu, `PROJECT_PROFILE.md`, ADR `Accepted` và
kế hoạch D0-to-R1 hiện hành được ưu tiên. Nếu các tài liệu đó không quyết định
điểm đang xét, có thể tham khảo `SYSTEM_DESIGN.md` như một domain reference;
nó không tự kích hoạt capability hoặc áp đặt kiến trúc ngoài profile.

Tài liệu này phải tuân thủ các quy ước đã chốt trong `SYSTEM_DESIGN.md`:

```text
Repository:
src/vietchronicle/
├── core/
├── ingest/
├── knowledge/
├── indexing/
├── retrieval/
├── answering/
├── workflows/
└── interfaces/

Data:
data/raw/
data/interim/
data/knowledge/
data/indexes/
data/review/
data/manifests/

Runtime prompts:
prompts/

Coding-agent instructions:
.claude/skills/

Evaluation:
evals/
```

Không được tự tạo lại các kiến trúc cũ sau:

```text
data/bronze/
data/silver/
data/gold/
data/serving/

src/ingestion/
src/preprocessing/
src/canonicalization/
src/generation/
src/verification/

skills/ dùng chung cho cả runtime prompt và coding agent
```

---

# 1. Tóm tắt kế hoạch

VietChronicle được triển khai theo hướng **pilot-first, deterministic-first và evaluation-driven**.

Thứ tự tổng thể:

```text
Repository foundation
→ Native PDF ingestion
→ Source reconstruction
→ Historical knowledge extraction
→ Event canonicalization
→ Multi-index build
→ Deterministic retrieval baseline
→ Exhaustive list-query pipeline
→ Grounded answering and verification
→ API, UI and evidence highlighting
→ Evaluation and hardening
→ Optional LangGraph orchestration
```

Ba lớp dữ liệu trung tâm:

```text
SourceSpan
→ EventMention
→ CanonicalEvent
```

Hai luồng online trung tâm:

```text
single_answer
→ selected retrieval
→ Sufficiency Checker
→ EvidenceBundle
→ verified answer
```

```text
list_query
→ retrieve-all
→ candidate consolidation
→ Coverage Checker
→ evidence per CanonicalEvent
→ verified exhaustive answer
```

## 1.1 Chiến lược phát hành

Hệ thống được chia thành ba mốc:

### Milestone A — Corpus Grounding

```text
PDF
→ SourceSpan
→ hierarchy
→ footnotes
→ exact page and bbox citation
```

### Milestone B — Historical Retrieval

```text
entities
→ temporal records
→ EventMentions
→ CanonicalEvents
→ BM25 + LanceDB + SQLite
→ deterministic query pipelines
```

### Milestone C — Verified Product

```text
EvidenceBundle
→ claim generation
→ claim verification
→ highlighting
→ API/UI
→ benchmark
→ controlled orchestration
```

---

# 2. Mục tiêu và tiêu chí thành công

## 2.1 Mục tiêu sản phẩm

Hệ thống phải:

1. Trả lời dựa trên corpus đã lập chỉ mục.
2. Truy xuất được thực thể hiếm mà không phụ thuộc riêng vào dense retrieval.
3. Phân biệt chính văn, lời sử thần, lời dẫn, chú thích và nội dung biên tập.
4. Phân biệt một lần nhắc sự kiện với một sự kiện lịch sử duy nhất.
5. Hỗ trợ câu hỏi:
   - factual;
   - temporal;
   - causal;
   - entity relation;
   - historian commentary;
   - list query;
   - aggregation;
   - comparison;
   - timeline;
   - unanswerable.
6. Dẫn mỗi factual claim về `SourceSpan`.
7. Mở đúng trang PDF và highlight đúng đoạn bằng chứng.
8. Báo cáo độ đầy đủ của list query trong phạm vi corpus.
9. Repair claim sai một phần thay vì luôn xóa toàn bộ đáp án.
10. Abstain khi core answer không được hỗ trợ.

## 2.2 Tiêu chí kỹ thuật cấp hệ thống

MVP được chấp nhận khi:

```text
100% factual claims có SourceSpan citation
mọi CanonicalEvent có ít nhất một EventMention
mọi primary EventMention có SourceSpan
list query không dừng ở top-k
index có thể rebuild từ data/knowledge
raw corpus không bị sửa
mỗi pipeline run có manifest
benchmark có thể chạy lại
```

## 2.3 Non-goals của MVP

Không triển khai trong MVP:

- fine-tuning;
- multi-agent autonomous planning;
- semantic memory từ user sessions;
- MCP bắt buộc;
- OCR Hán–Nôm toàn corpus;
- visual RAG toàn tài liệu;
- Neo4j;
- distributed workers;
- OpenSearch;
- zero-hallucination guarantee.

---

# 3. Phạm vi repository

Cấu trúc repository phải giữ đúng như `SYSTEM_DESIGN.md`.

```text
vietchronicle/
├── src/vietchronicle/
│   ├── core/
│   ├── ingest/
│   ├── knowledge/
│   ├── indexing/
│   ├── retrieval/
│   ├── answering/
│   ├── workflows/
│   └── interfaces/
├── apps/
│   ├── api/
│   └── web/
├── data/
│   ├── raw/
│   ├── interim/
│   ├── knowledge/
│   ├── indexes/
│   ├── review/
│   └── manifests/
├── prompts/
├── configs/
├── evals/
├── tests/
├── scripts/
├── docs/
├── .github/workflows/
├── .claude/skills/
├── CLAUDE.md
├── README.md
├── pyproject.toml
├── uv.lock
├── .env.example
├── .gitignore
├── Dockerfile
└── docker-compose.yml
```

## 3.1 Nguyên tắc tạo thư mục

Không tạo toàn bộ cây rỗng từ ngày đầu.

Chỉ tạo module khi phase tương ứng bắt đầu. Các module đầu tiên:

```text
src/vietchronicle/core/
src/vietchronicle/ingest/
src/vietchronicle/knowledge/
src/vietchronicle/indexing/
tests/
configs/
scripts/
data/raw/
data/interim/
data/knowledge/
data/indexes/
data/review/
data/manifests/
```

Các phần được tạo sau baseline:

```text
src/vietchronicle/answering/
src/vietchronicle/workflows/langgraph.py
apps/web/
.claude/skills/
```

## 3.2 Quy tắc package

- Logic chính nằm trong `src/vietchronicle/`.
- `scripts/` chỉ gọi service hoặc workflow.
- API/UI không chứa retrieval hoặc extraction logic.
- Runtime prompts nằm trong `prompts/`.
- Coding-agent guidance nằm trong `.claude/skills/`.
- Không đặt module Python bắt đầu bằng số.
- Khi một file vượt quá khoảng 400–600 dòng hoặc có nhiều trách nhiệm rõ ràng mới tách tiếp.

---

# 4. Kiến trúc dữ liệu triển khai

## 4.1 `data/raw`

Nguồn bất biến:

```text
data/raw/
├── documents/
│   └── Dai-viet-su-ki-toan-thu.pdf
└── manifest.json
```

`manifest.json` tối thiểu:

```json
{
  "document_id": "dvsktt",
  "title": "Đại Việt Sử Ký Toàn Thư",
  "file_name": "Dai-viet-su-ki-toan-thu.pdf",
  "sha256": "...",
  "page_count": 2546,
  "edition": "...",
  "created_at": "...",
  "schema_version": "1.0"
}
```

## 4.2 `data/interim`

Dữ liệu nguồn có cấu trúc và các bước trung gian:

```text
data/interim/
├── pages/
├── words/
├── links/
├── paragraphs/
├── source_spans/
└── normalization_logs/
```

Các dữ liệu chính:

```text
Page
WordBox
PDF link
bookmark
paragraph
SourceSpan
normalization log
```

## 4.3 `data/knowledge`

Nguồn sự thật lịch sử đã chuẩn hóa:

```text
data/knowledge/
├── hierarchy/
├── entities/
├── temporal/
├── event_mentions/
├── canonical_events/
├── facts/
├── relations/
└── manifests/
```

Các record chính:

```text
HierarchyNode
Entity
EntityAlias
EntityMention
TemporalRecord
EventMention
CanonicalEvent
FactUnit
Relation
NodeManifest
```

## 4.4 `data/indexes`

Serving artifacts có thể rebuild:

```text
data/indexes/
├── bm25/
├── lancedb/
├── history.sqlite
└── index_manifest.json
```

## 4.5 `data/review`

Queue cần human review:

```text
unresolved_entities.jsonl
ambiguous_dates.jsonl
ambiguous_events.jsonl
unsupported_manifests.jsonl
```

## 4.6 `data/manifests`

Mỗi pipeline run phải lưu:

```text
input hashes
output paths
record counts
schema version
prompt versions
model versions
pipeline commit
started_at
completed_at
status
errors
```

---

# 5. Các invariant không được phá vỡ

## 5.1 Provenance invariant

Không cho phép record sau tồn tại mà không có provenance:

```text
FactUnit
EventMention
CanonicalEvent
NodeManifest
GeneratedClaim
```

Chuỗi truy nguyên:

```text
GeneratedClaim
→ EvidenceBundle
→ FactUnit / CanonicalEvent
→ SourceSpan
→ WordBox
→ PDF page
```

## 5.2 Source text invariant

Luôn giữ:

```text
raw_text
normalized_text
search_text
normalization_log
```

Không ghi đè `raw_text`.

## 5.3 Canonicalization invariant

- Offline canonicalization tạo `CanonicalEvent`.
- Online pipeline không sửa `data/knowledge`.
- Node “Event Canonicalization” trong online flow chỉ:
  - phân loại candidate;
  - map EventMention về CanonicalEvent đã có;
  - gom duplicate `event_id`;
  - tạo unresolved candidate report khi không map được.

## 5.4 Citation invariant

Citation cuối cùng chỉ trỏ tới `SourceSpan`, không trỏ trực tiếp tới:

```text
NodeManifest
embedding chunk
LLM summary
CanonicalEvent summary
```

## 5.5 Rebuild invariant

Toàn bộ:

```text
BM25
LanceDB
history.sqlite
```

phải rebuild được từ:

```text
data/interim
data/knowledge
configs
manifests
```

---

# 6. Workstreams

Dự án có sáu workstream chính.

## WS1 — Document Intelligence

```text
PDF audit
native extraction
fallback parsing
normalization
paragraph reconstruction
hierarchy
footnotes
SourceSpan
```

## WS2 — Historical Knowledge

```text
entity extraction
entity resolution
temporal normalization
EventMention
FactUnit
Relation
CanonicalEvent
NodeManifest
```

## WS3 — Multi-Index Retrieval

```text
BM25
dense vectors
SQLite catalog
Mention Index
Temporal/Event queries
RRF
reranker
```

## WS4 — Grounded Answering

```text
EvidenceBundle
claim generation
citation mapping
claim verification
repair
abstention
highlighting
```

## WS5 — Product Interface

```text
FastAPI
Streamlit
query response contract
event/evidence endpoints
PDF rendering
```

## WS6 — Evaluation and Operations

```text
gold datasets
metrics
regression suite
observability
CI
data quality reports
ablation
release validation
```

---

# 7. Phase 0 — Foundation và Repository Bootstrap

## 7.1 Mục tiêu

Tạo nền tảng có thể mở rộng nhưng không over-engineer.

## 7.2 Module

```text
src/vietchronicle/core/
├── __init__.py
├── config.py
├── models.py
├── enums.py
├── ids.py
├── errors.py
└── logging.py

src/vietchronicle/interfaces/
├── __init__.py
└── cli.py
```

## 7.3 Công việc

1. Khởi tạo `pyproject.toml`.
2. Khóa dependency bằng `uv.lock`.
3. Cấu hình:
   - Python version;
   - Ruff;
   - MyPy hoặc Pyright;
   - Pytest;
   - coverage;
   - pre-commit nếu cần.
4. Tạo `Pydantic Settings` cho:
   - đường dẫn dữ liệu;
   - model provider;
   - embedding model;
   - retrieval config;
   - logging.
5. Tạo deterministic ID utilities.
6. Tạo base models:
   - document metadata;
   - page metadata;
   - pipeline manifest;
   - model/prompt version metadata.
7. Tạo CLI skeleton.
8. Tạo CI cho lint và unit tests.
9. Viết `.gitignore` để loại:
   - PDF;
   - Parquet;
   - LanceDB;
   - SQLite runtime DB;
   - caches;
   - API keys.

## 7.4 Deliverables

```text
pyproject.toml
uv.lock
.env.example
.gitignore
src/vietchronicle/core/*
src/vietchronicle/interfaces/cli.py
configs/default.yaml
tests/unit/test_config.py
tests/unit/test_ids.py
.github/workflows/tests.yml
.github/workflows/lint.yml
```

## 7.5 Exit gate

- `uv sync` chạy thành công.
- Import `vietchronicle` thành công.
- Config validation pass.
- Deterministic ID test pass.
- Unit tests pass.
- CI xanh.
- Không có dữ liệu lớn bị Git track.

---

# 8. Phase 1 — Corpus Audit và Native Extraction

## 8.1 Mục tiêu

Trích xuất PDF mà vẫn giữ page provenance, coordinates, links và bookmarks.

## 8.2 Module

```text
src/vietchronicle/ingest/
├── __init__.py
├── pdf.py
└── fallback.py

scripts/ingest.py
configs/ingestion.yaml
```

## 8.3 Pipeline

```text
PDF
→ audit
→ page classification
→ native extraction
→ fallback only where needed
→ pages / words / links
→ extraction report
```

## 8.4 Công việc

1. Đọc document metadata và page count.
2. Phân loại trang:
   - digital text;
   - image scan;
   - mixed;
   - front matter;
   - index;
   - unknown.
3. Trích:
   - text blocks;
   - lines;
   - words;
   - bounding boxes;
   - images;
   - PDF links;
   - bookmarks.
4. Đánh giá reliability của native text.
5. Chỉ gọi PyMuPDF4LLM/MinerU/OCR cho trang lỗi.
6. Gắn extraction backend và extraction status cho từng trang.
7. Lưu lỗi theo page, không fail toàn pipeline.
8. Sinh extraction manifest.

## 8.5 Data output

```text
data/interim/pages/
data/interim/words/
data/interim/links/
data/manifests/ingestion_run_*.json
```

## 8.6 Validation

- Page count khớp PDF.
- Tất cả trang có status.
- Trang digital-text có WordBox.
- Link nội bộ được lưu với source/destination.
- Bookmark được parse.
- Không mất mapping giữa PDF page và output page.
- Random sample được đối chiếu trực quan.

## 8.7 Pilot gate

Chạy trước trên:

```text
100–200 trang đại diện
```

Mẫu phải gồm:

- front matter;
- trang chính văn;
- lời sử thần;
- chú thích;
- heading;
- trang có lỗi spacing;
- trang scan/hình nếu có.

## 8.8 Exit gate

- ≥99% trang pilot có trạng thái rõ.
- ≥98% digital-text pilot pages có usable text.
- Word coordinates khớp khi render thử.
- PDF links có thể trace.
- Không chạy OCR toàn corpus.
- Báo cáo lỗi có thể tái hiện.

---

# 9. Phase 2 — Source Reconstruction

## 9.1 Mục tiêu

Chuyển dữ liệu extraction thành đoạn nguyên văn có cấu trúc và citation chính xác.

## 9.2 Module

```text
src/vietchronicle/ingest/
├── normalize.py
├── hierarchy.py
├── footnotes.py
└── source_spans.py
```

## 9.3 Normalization

Thực hiện:

```text
NFC normalization
zero-width cleanup
controlled whitespace repair
letter-spacing repair
header/footer detection
paragraph reconstruction
folio marker detection
```

Không thực hiện:

```text
destructive NFKC toàn corpus
aggressive spelling correction
automatic proper-name replacement
global MinHash deletion
```

## 9.4 Hierarchy reconstruction

Cấu trúc:

```text
Document
→ Part
→ Volume
→ Chronicle
→ Dynasty
→ Ruler
→ Regnal Year
→ Section
```

Tín hiệu:

```text
bookmarks
font/layout
heading vocabulary
document order
regex
state machine
manual overrides
```

## 9.5 Footnote resolution

Xử lý:

```text
marker detection
PDF internal links
destination mapping
note text extraction
source/destination bbox
note type
```

## 9.6 SourceSpan construction

`SourceSpan` phải có:

```text
span_id
document_id
page_start
page_end
folio_start
folio_end
raw_text
normalized_text
search_text
word_ids
source_type
speaker
hierarchy_node_id
extraction backend
```

## 9.7 Source type classification

```text
historical_narrative
historian_commentary
direct_quote
editorial_annotation
footnote
front_matter
index_entry
```

## 9.8 Data output

```text
data/interim/paragraphs/
data/interim/source_spans/
data/interim/normalization_logs/
data/knowledge/hierarchy/
data/manifests/source_reconstruction_run_*.json
```

## 9.9 Exit gate

- Raw text không bị ghi đè.
- Marker trang/folio được bảo toàn.
- SourceSpan trace về WordBox.
- SourceSpan render và highlight đúng.
- Hierarchy không overlap sai.
- Footnote mapping được đo trên labeled sample.
- Paragraph Boundary F1 đạt ngưỡng pilot.
- Precision sửa spacing được ưu tiên hơn recall.

---

# 10. Phase 3 — Entity, Temporal và EventMention Extraction

## 10.1 Mục tiêu

Tạo knowledge records có provenance, không tạo fact ngoài nguồn.

## 10.2 Module

```text
src/vietchronicle/knowledge/
├── __init__.py
├── entities.py
├── temporal.py
├── event_mentions.py
├── facts.py
└── relations.py

prompts/
├── entity_extraction/v1.md
└── event_extraction/v1.md
```

## 10.3 Entity pipeline

```text
SourceSpan
→ entity mention extraction
→ alias lookup
→ contextual resolution
→ Entity / EntityAlias / EntityMention
```

Entity types:

```text
person
place
dynasty
state
reign_title
official_title
organization
work
event
```

Resolution signals:

```text
surface form
title
dynasty
ruler context
time
neighboring entities
hierarchy branch
```

Không merge entity chỉ bằng string similarity.

## 10.4 Temporal pipeline

Ưu tiên:

```text
explicit CE year
→ reign title + regnal year
→ ruler/dynasty context
→ document order
→ Can Chi consistency check
```

Temporal record phải có:

```text
year_ce
year range
year_canchi
reign_title
regnal_year
season
lunar_month
lunar_day
certainty
candidate_years
derivation_notes
SourceSpan
```

Can Chi không được đổi thành một năm duy nhất khi thiếu ngữ cảnh.

## 10.5 EventMention pipeline

Mỗi EventMention lưu:

```text
mention text
event type
participants
places
temporal records
dynasty
ruler
mention role
SourceSpans
extraction confidence
```

`mention_role`:

```text
primary_account
historian_commentary
later_reference
editorial_note
index_reference
```

## 10.6 FactUnit và relation

FactUnit là claim nguyên tử:

```text
subject
predicate
object
time
event
source spans
support status
```

Relation chỉ được tạo khi:

- được nói rõ trong nguồn; hoặc
- được gắn `inferred` và có derivation note.

## 10.7 Data output

```text
data/knowledge/entities/
data/knowledge/temporal/
data/knowledge/event_mentions/
data/knowledge/facts/
data/knowledge/relations/
data/review/unresolved_entities.jsonl
data/review/ambiguous_dates.jsonl
```

## 10.8 Exit gate

- Entity extraction F1 được đo.
- Entity resolution accuracy được đo.
- Temporal exact match được đo.
- Event segmentation F1 được đo.
- 100% output record có SourceSpan.
- Invalid structured output gần 0 sau bounded retry.
- Không có fact từ ngoài input evidence.

---

# 11. Phase 4 — Event Canonicalization và Node Manifests

## 11.1 Mục tiêu

Gom nhiều lần nhắc thành một sự kiện duy nhất, đồng thời tạo summary chỉ để routing.

## 11.2 Module

```text
src/vietchronicle/knowledge/
├── canonical_events.py
└── manifests.py

prompts/
└── event_canonicalization/v1.md
```

## 11.3 Candidate blocking

Chỉ so sánh EventMentions có ít nhất một tín hiệu:

```text
time compatibility
place overlap
participant overlap
event type
dynasty/ruler
event alias
hierarchy proximity
```

## 11.4 Canonicalization features

```text
temporal compatibility
participant overlap
place overlap
action similarity
event-type match
dynasty/ruler consistency
primary-vs-commentary role
```

## 11.5 Non-merge rules

Không merge khi:

- cùng địa danh nhưng khác năm;
- cùng năm nhưng khác chiến dịch;
- participants/actions mâu thuẫn;
- một record chỉ là bình luận chung;
- temporal evidence chưa giải quyết;
- nguồn không đủ để khẳng định cùng sự kiện.

## 11.6 Review policy

```text
high confidence
→ automatic merge

low confidence
→ keep separate

ambiguous
→ data/review/ambiguous_events.jsonl
```

## 11.7 NodeManifest

NodeManifest:

- chỉ tóm tắt SourceSpans thuộc hierarchy node;
- có source span IDs;
- có prompt/model version;
- có entity và year range;
- chỉ dùng để routing;
- không được citation như nguồn cuối.

## 11.8 Data output

```text
data/knowledge/canonical_events/
data/knowledge/manifests/
data/review/ambiguous_events.jsonl
```

## 11.9 Exit gate

- Pairwise canonicalization precision/recall/F1 được đo.
- Wrong-merge rate đạt ngưỡng chấp nhận.
- Duplicate event rate giảm so với no-canonicalization baseline.
- Mỗi CanonicalEvent có primary EventMention.
- Mỗi CanonicalEvent có SourceSpan.
- Manifest support validator pass.

---

# 12. Phase 5 — Multi-Index Build

## 12.1 Mục tiêu

Xây serving layer có thể rebuild từ `data/knowledge`.

## 12.2 Module

```text
src/vietchronicle/indexing/
├── __init__.py
├── bm25.py
├── vectors.py
├── catalog.py
├── mentions.py
└── builder.py

scripts/build_indexes.py
```

## 12.3 BM25 collections

Tối thiểu:

```text
source_spans
event_mentions
canonical_events
historian_commentary
footnotes
node_manifests
```

Benchmark:

```text
word tokens
character n-grams
hybrid word + character
```

## 12.4 Dense collections

```text
SourceSpan vectors
EventMention vectors
CanonicalEvent vectors
NodeManifest vectors
```

Embedding model được chọn qua benchmark, không chọn chỉ theo popularity.

## 12.5 SQLite historical catalog

Các bảng logic:

```text
documents
pages
word_boxes
hierarchy_nodes
source_spans
footnotes

entities
entity_aliases
entity_mentions

temporal_records
event_mentions
canonical_events
event_mention_links
event_entities

fact_units
relations
```

## 12.6 Mention Index

```text
normalized alias
→ Entity
→ EntityMention
→ EventMention
→ CanonicalEvent
→ SourceSpan
```

## 12.7 Index manifest

Lưu:

```text
source dataset hash
record counts
embedding model
tokenizer
BM25 config
schema version
build commit
created_at
```

## 12.8 Data output

```text
data/indexes/bm25/
data/indexes/lancedb/
data/indexes/history.sqlite
data/indexes/index_manifest.json
```

## 12.9 Exit gate

- Index count khớp knowledge manifest.
- Random candidate trace được về SourceSpan.
- Rebuild tạo cùng record IDs.
- Alias exact lookup hoạt động.
- Exact year/range query hoạt động.
- BM25 và dense baseline có metric riêng.
- Không có index artifact trở thành source of truth.

---

# 13. Phase 6 — Deterministic Retrieval Baseline

## 13.1 Mục tiêu

Xây retrieval baseline ổn định trước LangGraph.

## 13.2 Module

```text
src/vietchronicle/retrieval/
├── __init__.py
├── planner.py
├── retrievers.py
├── validation.py
├── fusion.py
├── reranking.py
├── sufficiency.py
└── pipelines.py

prompts/
└── query_planning/v1.md
```

## 13.3 Query modes

```text
single_answer
list_query
aggregation
comparison
timeline
source_commentary
unanswerable
```

## 13.4 Query Planner

Planner chỉ tạo `RetrievalPlan`.

Plan gồm:

```text
query mode
query type
entity candidates
resolved entity IDs
year filters
dynasty/ruler filters
event types
source types
selected retrievers
hard filters
checker requirements
```

Planner không tạo đáp án.

## 13.5 Retriever adapters

```text
BM25
dense
Mention Index
Temporal/Event catalog
Footnote
Hierarchy
Commentary
```

Không gọi mọi retriever cho mọi query.

## 13.6 Candidate validation

Kiểm tra:

```text
entity
time
dynasty/ruler
event type
source type
provenance
```

## 13.7 Fusion và reranking

```text
hard filters
→ candidate generation
→ validation
→ RRF
→ cross-encoder reranking
```

RRF gộp rank, không gộp raw BM25 và cosine.

## 13.8 Sufficiency Checker

Không dùng universal cosine threshold.

Tín hiệu:

```text
reranker score
entity coverage
temporal consistency
lexical support
semantic relevance
source authority
citation availability
evidence agreement
```

## 13.9 Single-answer pipeline

```text
Query
→ RetrievalPlan
→ selected retrievers
→ validation
→ RRF
→ reranking
→ Sufficiency Checker
→ EvidenceBundle candidate
```

## 13.10 Exit gate

- Retrieval benchmark có BM25-only, dense-only và hybrid.
- Long-tail entity recall được đo.
- Exact year query được đo.
- Sufficiency report có supported/missing/conflict aspects.
- Pipeline chạy không cần LangGraph.
- Latency và candidate count được log.

---

# 14. Phase 7 — Exhaustive List Queries và Coverage

## 14.1 Mục tiêu

Xử lý truy vấn “liệt kê tất cả” mà không phụ thuộc top-k.

## 14.2 Module

```text
src/vietchronicle/retrieval/
├── coverage.py
└── pipelines.py
```

## 14.3 List-query pipeline

```text
Query
→ entity/alias resolution
→ full lexical occurrence scan
→ Mention Index lookup
→ Temporal/Event lookup
→ multi-branch retrieval
→ semantic expansion
→ occurrence classification
→ Canonical Event Resolution
→ Coverage Checker
→ evidence per CanonicalEvent
```

## 14.4 Canonical Event Resolution online

Node online không tạo hoặc sửa CanonicalEvent.

Nó chỉ:

```text
map EventMention candidates to existing event_id
deduplicate by event_id
group unresolved candidates
preserve primary and supporting SourceSpans
```

## 14.5 Occurrence classification

```text
primary_event_account
historical_reference
historian_commentary
place_only
footnote
index_entry
unrelated
```

## 14.6 Coverage Checker

Input:

```text
known aliases
aliases searched
exact occurrences
classified occurrences
searched hierarchy branches
temporal clusters
canonical event set
unresolved candidates
retrieval-round delta
```

Status:

```text
complete_for_indexed_corpus
likely_complete
incomplete
ambiguous
```

Điều kiện `complete_for_indexed_corpus`:

1. Search tất cả alias đã biết.
2. Phân loại mọi exact occurrence.
3. Kiểm tra mọi event link từ Mention Index.
4. Không còn hierarchy branch chứa entity chưa mở.
5. Kiểm tra các temporal cluster.
6. Vòng expansion cuối không sinh event mới.
7. Mỗi event có primary evidence.
8. Unresolved candidate bằng 0 hoặc được báo cáo minh bạch.

## 14.7 Exit gate

- Event-level precision/recall được đo.
- Set F1 được đo.
- Duplicate rate được đo.
- Missing-event rate được đo.
- Câu trả lời không tuyên bố “toàn bộ lịch sử”.
- Coverage report ghi rõ phạm vi corpus.
- Regression query Bạch Đằng pass theo gold set.

---

# 15. Phase 8 — Evidence, Answering và Verification

## 15.1 Mục tiêu

Sinh đáp án có citation và loại claim không được hỗ trợ.

## 15.2 Module

```text
src/vietchronicle/answering/
├── __init__.py
├── evidence.py
├── generation.py
├── verification.py
├── citations.py
├── highlighting.py
└── abstention.py

prompts/
├── answer_generation/v1.md
└── claim_verification/v1.md
```

## 15.3 EvidenceBundle

Được tạo theo từng query:

```text
query ID
query mode
SourceSpan IDs
FactUnit IDs
CanonicalEvent IDs
sufficiency report
coverage report
limitations
```

Không lưu Answer Unit tĩnh cho mọi câu hỏi.

## 15.4 Evidence selection

### Single answer

Chọn evidence đủ các aspect user hỏi.

### List query

```text
mỗi CanonicalEvent
→ 1 primary SourceSpan
→ 0–2 supporting SourceSpans
```

Không để một event nổi tiếng chiếm toàn bộ context.

## 15.5 Generation contract

Generator:

- chỉ nhận EvidenceBundle;
- sinh atomic claims;
- gắn SourceSpan IDs cho từng factual claim;
- phân biệt narrative/commentary/footnote;
- không lấp chỗ trống bằng kiến thức mô hình;
- nêu conflict nếu nguồn mâu thuẫn.

## 15.6 Claim verification

Status:

```text
SUPPORTED
PARTIALLY_SUPPORTED
CONTRADICTED
NOT_FOUND
```

Action:

```text
SUPPORTED
→ giữ

PARTIALLY_SUPPORTED
→ thu hẹp claim

CONTRADICTED
→ loại hoặc nêu conflict

NOT_FOUND
→ loại
```

Chỉ abstain toàn bộ khi core answer không còn được hỗ trợ.

## 15.7 Citation completeness

```text
factual claims with SourceSpan citation
/
all factual claims
```

Release gate: `100%`.

## 15.8 Exit gate

- Claim-level faithfulness được đo.
- Citation page accuracy được đo.
- Citation span precision được đo.
- Unsupported details bị loại.
- Repair loop tối đa một lần.
- Core evidence thiếu thì abstain.
- NodeManifest không xuất hiện như final citation.

---

# 16. Phase 9 — API, UI và Evidence Highlighting

## 16.1 Mục tiêu

Đưa deterministic pipeline thành sản phẩm demo có thể kiểm tra bằng chứng.

## 16.2 Module

```text
src/vietchronicle/interfaces/
├── service.py
└── cli.py

apps/api/
├── main.py
├── routes.py
└── schemas.py

apps/web/
└── app.py
```

## 16.3 API

### `POST /query`

Trả:

```text
query_id
query_mode
answer
claims
events
citations
coverage_report
sufficiency_report
abstained
limitations
```

### `GET /events/{event_id}`

Trả:

```text
CanonicalEvent
EventMentions
entities
temporal records
SourceSpans
```

### `GET /evidence/{span_id}`

Trả:

```text
raw text
normalized text
page
folio
word boxes
source type
```

### `GET /pages/{page}/render`

Render trang gốc.

### `POST /pages/{page}/highlight`

Request:

```json
{
  "span_ids": ["span_001", "span_002"],
  "format": "png"
}
```

## 16.4 Highlighting

```text
SourceSpan
→ word IDs
→ WordBox
→ merged rectangles
→ PDF annotation / image overlay
```

## 16.5 UI tối thiểu

UI hiển thị:

```text
query
answer
claim-level citations
coverage/sufficiency status
event cards
original page
highlighted evidence
raw/normalized text
source type
footnotes
```

## 16.6 Exit gate

- API response schema ổn định.
- Invalid page/span ID bị từ chối.
- Highlight đúng đoạn.
- User có thể từ answer mở evidence.
- Abstention hiển thị rõ.
- UI không che giấu coverage limitation.

---

# 17. Phase 10 — Evaluation, Ablation và Hardening

## 17.1 Mục tiêu

Chứng minh từng thành phần có giá trị bằng metric.

## 17.2 Evaluation structure

```text
evals/
├── datasets/
│   ├── qa.jsonl
│   ├── retrieval.jsonl
│   ├── list_queries.jsonl
│   ├── canonicalization.jsonl
│   └── citations.jsonl
├── metrics/
│   ├── retrieval.py
│   ├── coverage.py
│   ├── canonicalization.py
│   ├── citations.py
│   ├── faithfulness.py
│   └── abstention.py
└── run.py
```

## 17.3 Golden set

Mục tiêu ban đầu: 200 câu.

| Nhóm | Số câu |
|---|---:|
| Factual | 35 |
| Temporal | 25 |
| Long-tail entity | 25 |
| Entity relation | 20 |
| Historian commentary | 15 |
| Footnote-dependent | 15 |
| List query | 25 |
| Comparison/timeline | 20 |
| Unanswerable | 20 |

## 17.4 Metrics

### Parsing

```text
page coverage
character preservation
paragraph boundary F1
heading detection F1
footnote link accuracy
source-type classification F1
```

### Extraction

```text
entity precision/recall/F1
entity resolution accuracy
temporal exact match
event segmentation F1
relation precision/recall/F1
source attribution accuracy
```

### Canonicalization

```text
pairwise precision/recall/F1
B-Cubed F1
wrong-merge rate
missing-merge rate
duplicate event rate
```

### Retrieval

```text
Recall@1/5/10
MRR
nDCG@10
SourceSpan retrieval accuracy
```

### List query

```text
event-level precision
event-level recall
set F1
missing-event rate
duplicate rate
chronological-order accuracy
coverage calibration
```

### Answer and citation

```text
claim correctness
claim faithfulness
citation completeness
citation page accuracy
citation span precision
answer relevance
```

### Abstention

```text
abstention precision
abstention recall
false-answer rate
false-abstention rate
```

## 17.5 Ablation

Tối thiểu:

```text
A1  BM25 only
A2  Dense only
A3  BM25 + Dense
A4  Hybrid + validation
A5  Hybrid + Mention Index
A6  Hybrid + Temporal/Event catalog
A7  Hybrid + reranker
A8  Fixed-size chunks
A9  SourceSpan/EventMention retrieval
A10 List query without Coverage Checker
A11 List query with Coverage Checker
A12 Without event canonicalization
A13 With event canonicalization
A14 Without footnotes
A15 With footnote-aware retrieval
A16 Without claim verification
A17 With claim verification
```

## 17.6 Exit gate

- Evaluation chạy bằng một command.
- Gold evidence do human label.
- LLM-as-a-judge chỉ là metric phụ.
- Mỗi regression failure có query ID.
- Ablation report giải thích contribution.
- Release không dựa vào vài demo đẹp.

---

# 18. Phase 11 — LangGraph Orchestration có kiểm soát

## 18.1 Điều kiện bắt đầu

Chỉ bắt đầu khi:

```text
deterministic retrieval baseline ổn định
single-answer benchmark có kết quả
list-query benchmark có kết quả
failure modes được thống kê
retry actions có use case cụ thể
```

## 18.2 Module

```text
src/vietchronicle/workflows/
├── __init__.py
├── offline.py
├── online.py
└── langgraph.py
```

## 18.3 State

```text
query_id
user_query
RetrievalPlan
resolved entities
retrieval round
candidates
validated candidates
canonical event IDs
sufficiency report
coverage report
EvidenceBundle
generated answer
claim results
error logs
final status
```

## 18.4 Nodes

```text
plan_query
resolve_entities
retrieve_candidates
validate_candidates
fuse_and_rerank
check_sufficiency
resolve_canonical_events
check_coverage
expand_search
rewrite_query
build_evidence
generate_answer
verify_claims
repair_answer
abstain
finalize
```

## 18.5 Retry policy

```text
query rewrite: tối đa 2
alias expansion: tối đa 2
retrieval rounds: tối đa 3
answer repair: tối đa 1
```

Mỗi retry phải ghi:

```text
reason
action
query delta
alias delta
candidate delta
event delta
```

## 18.6 Success gate

LangGraph chỉ được giữ nếu:

- tăng metric có ý nghĩa; hoặc
- giảm false answer; hoặc
- cải thiện list-query recall; hoặc
- cải thiện maintainability/traceability mà không tăng latency quá mức.

Nếu không cải thiện, giữ deterministic workflow.

---

# 19. Lịch triển khai tham chiếu

Lịch này là tham chiếu. Acceptance gate quan trọng hơn ngày cố định.

## Tuần 1 — Foundation

```text
repository bootstrap
core config/models/IDs
CI
raw manifest
pilot fixture
```

## Tuần 2 — Native Extraction

```text
PDF audit
page classification
WordBox
links/bookmarks
fallback routing
```

## Tuần 3 — Source Reconstruction

```text
normalization
paragraphs
hierarchy
footnotes
SourceSpan
highlight prototype
```

## Tuần 4 — Historical Knowledge I

```text
entities
aliases
entity resolution
temporal records
```

## Tuần 5 — Historical Knowledge II

```text
EventMention
FactUnit
relations
CanonicalEvent
NodeManifest
```

## Tuần 6 — Multi-Index

```text
BM25
LanceDB
SQLite catalog
Mention Index
index manifests
```

## Tuần 7 — Retrieval Baseline

```text
Query Planner
retriever adapters
validation
RRF
reranker
Sufficiency Checker
```

## Tuần 8 — List Query

```text
full occurrence scan
candidate classification
canonical event resolution
Coverage Checker
```

## Tuần 9 — Answering Product

```text
EvidenceBundle
generation
verification
citations
FastAPI
Streamlit
highlighting
```

## Tuần 10 — Evaluation and Hardening

```text
gold set
regression
ablation
observability
documentation
demo
```

## Sau MVP — Controlled LangGraph

```text
retry graph
query rewrite
alias expansion
repair loop
agent trace
```

---

# 20. Command-line contract

Các script chỉ là wrapper mỏng.

```bash
uv run python scripts/ingest.py \
  --document data/raw/documents/Dai-viet-su-ki-toan-thu.pdf

uv run python scripts/build_knowledge.py \
  --document-id dvsktt

uv run python scripts/build_indexes.py \
  --document-id dvsktt

uv run python scripts/evaluate.py \
  --config configs/evaluation.yaml

uv run python scripts/serve.py
```

Mỗi command phải hỗ trợ:

```text
--config
--resume
--force
--limit
--page-range
--run-id
--dry-run
```

Không bắt buộc mọi flag áp dụng cho mọi script, nhưng behavior phải nhất quán.

---

# 21. Testing plan

## 21.1 Unit tests

Theo package:

```text
core
→ config, IDs, manifests

ingest
→ normalization, hierarchy, footnotes, SourceSpan

knowledge
→ aliases, temporal parsing, event similarity

indexing
→ record counts, lookup, rebuild

retrieval
→ planning, validation, fusion, coverage

answering
→ citations, claim statuses, abstention
```

## 21.2 Integration tests

```text
PDF page
→ SourceSpan

SourceSpan
→ Entity/Temporal/EventMention

EventMention
→ CanonicalEvent

knowledge dataset
→ indexes

query
→ EvidenceBundle

EvidenceBundle
→ verified answer

SourceSpan
→ highlighted PDF page
```

## 21.3 Regression set

Bắt buộc có:

```text
một câu factual nổi tiếng
một câu long-tail
một câu exact-year
một câu lời sử thần
một câu phụ thuộc footnote
một câu list query
một câu aggregation
một câu comparison/timeline
một câu không có trong corpus
```

---

# 22. Observability plan

## 22.1 Offline run logs

```text
run ID
document ID
page range
backend
record counts
failure count
retry count
duration
model cost
output manifest
```

## 22.2 Online query logs

```text
query ID
query mode
RetrievalPlan
selected retrievers
candidate counts
validation drops
RRF/reranker results
canonical event count
sufficiency/coverage status
claim failures
retry count
latency
token cost
final status
```

## 22.3 Dashboards/report

MVP có thể dùng report file:

```text
reports/data_quality.md
reports/retrieval_results.md
reports/canonicalization_results.md
reports/ablation_results.md
```

Không cần monitoring platform phức tạp trong MVP.

---

# 23. Risk register

| Rủi ro | Tác động | Biện pháp |
|---|---|---|
| Native text có lỗi spacing | Retrieval giảm | raw/normalized/search tách riêng, high-precision repair |
| Parser fallback làm mất tọa độ | Citation sai | page routing, backend metadata, bbox validation |
| Header/footer lọt vào corpus | Noise | layout frequency rules và source-type filters |
| Dedup xóa nhầm sự kiện | Missing evidence | chỉ exact hoặc near-exact có neighborhood constraint |
| Alias nhập nhằng | Sai entity | contextual resolution và review queue |
| Can Chi quy đổi sai | Sai năm | CE source first, context-aware derivation |
| Event merge sai | Đếm thiếu | non-merge rules, review ambiguity |
| Event không merge | Đếm trùng | duplicate metrics và cluster review |
| Manifest bịa | Routing sai | support validator, không citation manifest |
| Dense retrieval bỏ long-tail | Missing result | Mention Index + BM25 |
| List query dừng sớm | Thiếu danh sách | retrieve-all + Coverage Checker |
| Faithfulness checker bỏ lọt | Unsupported claim | claim-level citation, entity/time rules |
| Agent loop vô hạn | Latency/cost | bounded retries và candidate delta |
| User memory làm nhiễm source | Sai lịch sử | corpus-only factual truth |
| Repo bị chia vụn | Maintainability kém | capability packages và split-on-growth |
| Benchmark quá dễ | Metric ảo | long-tail, list, unanswerable, source-grounded gold |

---

# 24. Change management

## 24.1 Architecture change

Mọi thay đổi ảnh hưởng:

```text
data zones
package boundaries
core entities
online flow
API contract
deployment
```

phải:

1. cập nhật `SYSTEM_DESIGN.md`;
2. tạo hoặc cập nhật ADR;
3. cập nhật `MASTER_PLAN.md` nếu ảnh hưởng roadmap;
4. cập nhật regression tests.

## 24.2 Prompt change

Mỗi prompt version mới:

```text
prompts/<capability>/v2.md
```

Phải lưu:

```text
change reason
input/output schema
benchmark comparison
model compatibility
rollback version
```

## 24.3 Schema change

Schema change phải:

- tăng schema version;
- có migration hoặc rebuild plan;
- cập nhật manifest;
- cập nhật tests;
- ghi rõ backward compatibility.

---

# 25. Release milestones

## Release 0.1 — Grounded Corpus

Có:

```text
native extraction
SourceSpan
hierarchy
footnotes
page/bbox citation
```

Chưa có QA hoàn chỉnh.

## Release 0.2 — Retrieval Baseline

Có:

```text
entities
temporal
EventMention
CanonicalEvent
BM25
LanceDB
SQLite
single-answer retrieval
```

## Release 0.3 — Exhaustive Retrieval

Có:

```text
list-query pipeline
Coverage Checker
event deduplication
coverage report
```

## Release 0.4 — Verified QA

Có:

```text
EvidenceBundle
claim generation
claim verification
abstention
citation completeness
```

## Release 1.0 — Portfolio MVP

Có:

```text
FastAPI
Streamlit
PDF highlighting
200-question evaluation
ablation report
README
architecture docs
demo video
reproducible commands
```

## Release 1.1 — Controlled Agentic Workflow

Chỉ phát hành khi LangGraph chứng minh lợi ích.

---

# 26. Acceptance criteria theo milestone

## 26.1 Corpus Grounding

- Page mapping đúng.
- WordBox usable.
- SourceSpan highlight đúng.
- Raw text bất biến.
- Hierarchy và footnote có metric.

## 26.2 Knowledge Layer

- Entity/temporal/event records có provenance.
- CanonicalEvent không mất mentions.
- Review queue hoạt động.
- Manifest không chứa unsupported year/entity.

## 26.3 Retrieval

- Long-tail exact lookup pass.
- Hybrid retrieval vượt hoặc bổ sung được single retriever.
- Filters không làm mất gold evidence không hợp lý.
- List query có retrieve-all semantics.

## 26.4 Answering

- Mỗi factual claim có citation.
- Unsupported detail bị drop/repair.
- Core answer thiếu thì abstain.
- Coverage limitation hiển thị.

## 26.5 Product

- API contract ổn định.
- UI mở evidence.
- Page highlight đúng.
- Benchmark reproducible.
- Repo setup bằng README.

---

# 27. Thứ tự code chốt

```text
1.  src/vietchronicle/core/config.py
2.  src/vietchronicle/core/models.py
3.  src/vietchronicle/core/enums.py
4.  src/vietchronicle/core/ids.py
5.  src/vietchronicle/core/logging.py

6.  src/vietchronicle/ingest/pdf.py
7.  src/vietchronicle/ingest/fallback.py
8.  src/vietchronicle/ingest/normalize.py
9.  src/vietchronicle/ingest/hierarchy.py
10. src/vietchronicle/ingest/footnotes.py
11. src/vietchronicle/ingest/source_spans.py

12. src/vietchronicle/knowledge/entities.py
13. src/vietchronicle/knowledge/temporal.py
14. src/vietchronicle/knowledge/event_mentions.py
15. src/vietchronicle/knowledge/facts.py
16. src/vietchronicle/knowledge/relations.py
17. src/vietchronicle/knowledge/canonical_events.py
18. src/vietchronicle/knowledge/manifests.py

19. src/vietchronicle/indexing/catalog.py
20. src/vietchronicle/indexing/bm25.py
21. src/vietchronicle/indexing/vectors.py
22. src/vietchronicle/indexing/mentions.py
23. src/vietchronicle/indexing/builder.py

24. src/vietchronicle/retrieval/planner.py
25. src/vietchronicle/retrieval/retrievers.py
26. src/vietchronicle/retrieval/validation.py
27. src/vietchronicle/retrieval/fusion.py
28. src/vietchronicle/retrieval/reranking.py
29. src/vietchronicle/retrieval/sufficiency.py
30. src/vietchronicle/retrieval/coverage.py
31. src/vietchronicle/retrieval/pipelines.py

32. src/vietchronicle/answering/evidence.py
33. src/vietchronicle/answering/citations.py
34. src/vietchronicle/answering/generation.py
35. src/vietchronicle/answering/verification.py
36. src/vietchronicle/answering/abstention.py
37. src/vietchronicle/answering/highlighting.py

38. src/vietchronicle/interfaces/service.py
39. apps/api/main.py
40. apps/api/routes.py
41. apps/api/schemas.py
42. apps/web/app.py

43. evals/metrics/*
44. evals/run.py

45. src/vietchronicle/workflows/offline.py
46. src/vietchronicle/workflows/online.py
47. src/vietchronicle/workflows/langgraph.py
```

`workflows/langgraph.py` luôn là bước cuối, không phải bước đầu.

---

# 28. End-to-end validation scenario

## Query

```text
Liệt kê các trận Bạch Đằng trong tài liệu.
```

## Expected execution

```text
Query Planner
→ list_query

Entity resolution
→ canonical entity + aliases

Retrieve-all
→ Mention Index
→ BM25 exact scan
→ Temporal/Event catalog
→ dense expansion

Occurrence classification
→ event account
→ later reference
→ commentary
→ place-only
→ footnote

Canonical Event Resolution
→ map mentions to existing CanonicalEvents
→ deduplicate event IDs

Coverage Checker
→ verify aliases, occurrences, branches, clusters and unresolved candidates

EvidenceBundle
→ one primary SourceSpan per event

Generator
→ ordered event list

Verifier
→ claim-level support

UI
→ citations and highlighted pages
```

## Expected guarantees

```text
không lấy top-k làm điểm dừng
không đếm lời bình thành trận mới
không citation NodeManifest
không tuyên bố ngoài phạm vi corpus
không thêm commander/year nếu evidence không hỗ trợ
```

---

# 29. Definition of Done

Dự án hoàn thành ở mức Portfolio MVP khi:

1. Pipeline chạy từ PDF gốc đến index bằng command được tài liệu hóa.
2. SourceSpan có page và bbox chính xác.
3. Hierarchy và footnotes được dựng và đánh giá.
4. Entity, temporal, EventMention và CanonicalEvent có provenance.
5. BM25, LanceDB và SQLite rebuild được.
6. Long-tail query có dedicated benchmark.
7. List query dùng retrieve-all và Coverage Checker.
8. Mỗi factual claim có SourceSpan citation.
9. Unsupported core answer bị abstain.
10. UI mở và highlight đúng evidence.
11. Golden set 200 câu chạy reproducibly.
12. Có ablation chứng minh:
    - Mention Index;
    - Coverage Checker;
    - Event canonicalization;
    - footnote-aware retrieval;
    - claim verification.
13. README mô tả setup, commands, architecture và limitations.
14. `SYSTEM_DESIGN.md`, `MASTER_PLAN.md` và ADR không xung đột.
15. Không còn đường dẫn hoặc thuật ngữ kiến trúc cũ trong code/documentation.

---

# 30. Checklist trước khi bắt đầu code

```text
[ ] PROJECT_PROFILE.md đã được chấp thuận và chọn capability cho task
[ ] ADR `Accepted` liên quan đã được đọc
[ ] SYSTEM_DESIGN.md được dùng làm design reference trong phạm vi profile
[ ] Repository dùng src/vietchronicle
[ ] Data zones dùng raw/interim/knowledge/indexes
[ ] Runtime prompts dùng prompts/
[ ] Coding-agent rules dùng .claude/skills/
[ ] Raw PDF và generated indexes nằm trong .gitignore
[ ] Core models thống nhất tên hierarchy_node_id
[ ] Offline canonicalization và online resolution được phân biệt
[ ] Evaluation datasets nằm trong evals/datasets/
[ ] LangGraph không được triển khai trước deterministic baseline
[ ] MCP và long-term memory được để ngoài MVP
```

---

# 31. Kết luận

Master Plan này mô tả cách triển khai kiến trúc lịch sử trong phạm vi do
`PROJECT_PROFILE.md` và ADR `Accepted` lựa chọn.

Luồng xây dựng:

```text
Ground source
→ Structure corpus
→ Extract knowledge
→ Canonicalize events
→ Build indexes
→ Retrieve deterministically
→ Check sufficiency or coverage
→ Generate atomic claims
→ Verify and cite
→ Expose through API/UI
→ Evaluate
→ Add controlled orchestration only when justified
```

Ưu tiên cao nhất không phải làm hệ thống “agentic” càng sớm càng tốt, mà là bảo đảm:

```text
đúng nguồn
đúng cấu trúc
đúng sự kiện
tìm đủ
không đếm trùng
citation chính xác
biết từ chối
```
