# SYSTEM_DESIGN.md
## VietChronicle — Adaptive Historical RAG for Đại Việt Sử Ký Toàn Thư

**Version:** 2.0  
**Document type:** System Architecture & Detailed System Design  
**Scope:** Offline document intelligence, multi-index retrieval, grounded answering, verification, evaluation, deployment  
**Core principle:** **Retrieve → Constrain → Verify → Abstain**

> **Profile applicability notice (2026-07-18):** This is a historical,
> project-specific design reference. Read it with
> [`PROJECT_PROFILE.md`](PROJECT_PROFILE.md): the accepted profile selects
> which capabilities and requirements are active. This document does not by
> itself enable `Deferred`, `Disabled` or `Pending decision` capabilities. See
> [`docs/adr/ADR-0001-document-governance-and-project-profile.md`](docs/adr/ADR-0001-document-governance-and-project-profile.md).
> When it conflicts with the accepted profile, accepted ADRs or the current
> D0-to-R1 implementation plan, those documents govern; this design remains a
> historical/domain reference for the selected scope.

---

# 1. Mục tiêu hệ thống

VietChronicle là hệ thống hỏi–đáp lịch sử dựa trên bộ *Đại Việt Sử Ký Toàn Thư*. Hệ thống không hoạt động như một chatbot hỏi–đáp từ các chunk phẳng, mà tổ chức tài liệu thành cấu trúc lịch sử có phân cấp, nhiều chỉ mục và provenance đến nguyên văn.

Hệ thống phải:

1. Trả lời câu hỏi lịch sử dựa trên đúng nội dung corpus.
2. Tìm được nhân vật, địa danh và sự kiện ít nổi tiếng.
3. Xử lý câu hỏi một đáp án, danh sách, đếm, so sánh và timeline.
4. Không đếm nhiều đoạn nhắc lại thành nhiều sự kiện khác nhau.
5. Dẫn nguồn đến đúng trang và đúng đoạn nguyên văn.
6. Hiển thị bằng chứng trực tiếp trên PDF.
7. Từ chối hoặc giới hạn câu trả lời khi chứng cứ không đủ.
8. Đo được retrieval, coverage, canonicalization, citation và faithfulness.

## 1.1 Ngoài phạm vi MVP

MVP chưa bao gồm:

- fine-tune LLM;
- multi-agent tự trị;
- memory dài hạn làm nguồn sự thật;
- MCP bắt buộc;
- OCR Hán–Nôm toàn bộ corpus;
- visual retrieval toàn tài liệu;
- Neo4j hoặc distributed infrastructure;
- tuyên bố “zero hallucination”.

Thuật ngữ phù hợp hơn:

> **Citation-grounded historical RAG with hallucination mitigation**

---

# 2. Nguyên tắc kiến trúc

## 2.1 Source-first provenance

Mọi claim phải truy ngược được:

```text
Claim
→ EvidenceBundle
→ SourceSpan
→ WordBox
→ PDF page
→ Original PDF
```

`NodeManifest`, summary hoặc output do LLM tạo không được dùng làm bằng chứng cuối cùng.

## 2.2 Ba tầng biểu diễn lịch sử

```text
SourceSpan
→ EventMention
→ CanonicalEvent
```

- **SourceSpan:** đoạn nguyên văn có trang, marker và tọa độ.
- **EventMention:** một lần tài liệu nhắc đến sự kiện.
- **CanonicalEvent:** một sự kiện lịch sử duy nhất sau khi gom các mention trùng nhau.

## 2.3 Hai checker độc lập

```text
Sufficiency Checker
→ Có đủ bằng chứng để trả lời không?

Coverage Checker
→ Với truy vấn danh sách, đã tìm đủ trong corpus chưa?
```

Faithfulness không thay thế Coverage.

## 2.4 Query-adaptive retrieval

Không phải câu hỏi nào cũng gọi tất cả index. Query Planner tạo `RetrievalPlan` và chỉ định index phù hợp.

## 2.5 Capability-based package structure

Source code được chia theo năng lực hệ thống:

```text
ingest
knowledge
indexing
retrieval
answering
workflows
```

Không chia package theo tên bước `01`, `02`, `03`.

---

# 3. System Context

```mermaid
flowchart LR
    U[User] --> UI[Web UI / API Client]
    UI --> API[FastAPI Application]

    API --> SERVICE[Query Service]
    SERVICE --> RET[Retrieval System]
    SERVICE --> ANS[Answering System]
    SERVICE --> RENDER[Evidence Renderer]

    RET --> BM25[BM25 Index]
    RET --> VECTOR[Dense Vector Index]
    RET --> CATALOG[Historical Catalog DB]

    ANS --> LLM[LLM Provider]
    RENDER --> PDF[Original PDF]

    PDF --> OFFLINE[Offline Knowledge Pipeline]
    OFFLINE --> DATA[Historical Knowledge Dataset]
    DATA --> BM25
    DATA --> VECTOR
    DATA --> CATALOG
```

---

# 4. High-Level Architecture

```mermaid
flowchart TB
    subgraph Offline["Offline Knowledge Pipeline"]
        A1[PDF Audit]
        A2[Native Extraction / Fallback]
        A3[Normalization and Paragraph Reconstruction]
        A4[Hierarchy and Footnote Resolution]
        A5[SourceSpan Construction]
        A6[Entity and Temporal Extraction]
        A7[EventMention and Fact Extraction]
        A8[Event Canonicalization]
        A9[Node Manifest Generation]
        A10[Multi-Index Build]

        A1 --> A2 --> A3 --> A4 --> A5
        A5 --> A6 --> A7 --> A8 --> A9 --> A10
    end

    subgraph Data["Data and Index Layer"]
        RAW[(raw)]
        INTERIM[(interim)]
        KNOWLEDGE[(knowledge)]
        BM[(BM25)]
        VD[(LanceDB / FAISS)]
        SQL[(SQLite / PostgreSQL)]
    end

    subgraph Online["Online Query Pipeline"]
        QP[Query Planner]
        RES[Entity and Time Resolver]
        PROBE[Selected Multi-Index Retrieval]
        VALID[Candidate Validation]
        FUSE[RRF and Reranker]
        MODE{Query Mode}
        SUF[Sufficiency Checker]
        CAN[Event Canonicalization]
        COV[Coverage Checker]
        EVID[EvidenceBundle]
        GEN[Claim-level Generator]
        VERIFY[Claim Verifier]
        OUT[Answer / Repair / Abstain]
    end

    RAW --> A1
    A2 --> INTERIM
    A8 --> KNOWLEDGE
    A10 --> BM
    A10 --> VD
    A10 --> SQL

    QP --> RES --> PROBE --> VALID --> FUSE --> MODE
    MODE -->|single_answer| SUF
    MODE -->|list_query| CAN --> COV
    SUF --> EVID
    COV --> EVID
    EVID --> GEN --> VERIFY --> OUT

    PROBE --> BM
    PROBE --> VD
    PROBE --> SQL
```

---

# 5. Repository Architecture

Cấu trúc repository được tổ chức theo package Python chuẩn `src/`, tách domain logic khỏi API, UI, dữ liệu, prompt và evaluation.

```text
vietchronicle/
│
├── src/
│   └── vietchronicle/
│       ├── core/
│       │   ├── __init__.py
│       │   ├── config.py
│       │   ├── models.py
│       │   ├── enums.py
│       │   ├── ids.py
│       │   ├── errors.py
│       │   └── logging.py
│       │
│       ├── ingest/
│       │   ├── __init__.py
│       │   ├── pdf.py
│       │   ├── fallback.py
│       │   ├── normalize.py
│       │   ├── hierarchy.py
│       │   ├── footnotes.py
│       │   └── source_spans.py
│       │
│       ├── knowledge/
│       │   ├── __init__.py
│       │   ├── entities.py
│       │   ├── temporal.py
│       │   ├── event_mentions.py
│       │   ├── canonical_events.py
│       │   ├── facts.py
│       │   ├── relations.py
│       │   └── manifests.py
│       │
│       ├── indexing/
│       │   ├── __init__.py
│       │   ├── bm25.py
│       │   ├── vectors.py
│       │   ├── catalog.py
│       │   ├── mentions.py
│       │   └── builder.py
│       │
│       ├── retrieval/
│       │   ├── __init__.py
│       │   ├── planner.py
│       │   ├── retrievers.py
│       │   ├── validation.py
│       │   ├── fusion.py
│       │   ├── reranking.py
│       │   ├── sufficiency.py
│       │   ├── coverage.py
│       │   └── pipelines.py
│       │
│       ├── answering/
│       │   ├── __init__.py
│       │   ├── evidence.py
│       │   ├── generation.py
│       │   ├── verification.py
│       │   ├── citations.py
│       │   ├── highlighting.py
│       │   └── abstention.py
│       │
│       ├── workflows/
│       │   ├── __init__.py
│       │   ├── offline.py
│       │   ├── online.py
│       │   └── langgraph.py
│       │
│       └── interfaces/
│           ├── __init__.py
│           ├── cli.py
│           └── service.py
│
├── apps/
│   ├── api/
│   │   ├── main.py
│   │   ├── routes.py
│   │   └── schemas.py
│   └── web/
│       └── app.py
│
├── data/
│   ├── raw/
│   │   ├── documents/
│   │   └── manifest.json
│   ├── interim/
│   │   ├── pages/
│   │   ├── words/
│   │   ├── links/
│   │   ├── paragraphs/
│   │   └── source_spans/
│   ├── knowledge/
│   │   ├── hierarchy/
│   │   ├── entities/
│   │   ├── temporal/
│   │   ├── event_mentions/
│   │   ├── canonical_events/
│   │   ├── facts/
│   │   └── manifests/
│   ├── indexes/
│   │   ├── bm25/
│   │   ├── lancedb/
│   │   └── history.sqlite
│   ├── review/
│   │   ├── unresolved_entities.jsonl
│   │   ├── ambiguous_dates.jsonl
│   │   └── ambiguous_events.jsonl
│   └── manifests/
│
├── prompts/
│   ├── entity_extraction/
│   │   └── v1.md
│   ├── event_extraction/
│   │   └── v1.md
│   ├── event_canonicalization/
│   │   └── v1.md
│   ├── query_planning/
│   │   └── v1.md
│   ├── answer_generation/
│   │   └── v1.md
│   └── claim_verification/
│       └── v1.md
│
├── configs/
│   ├── default.yaml
│   ├── ingestion.yaml
│   ├── extraction.yaml
│   ├── retrieval.yaml
│   └── evaluation.yaml
│
├── evals/
│   ├── datasets/
│   ├── metrics/
│   └── run.py
│
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── regression/
│   └── fixtures/
│
├── scripts/
│   ├── ingest.py
│   ├── build_knowledge.py
│   ├── build_indexes.py
│   ├── evaluate.py
│   └── serve.py
│
├── docs/
│   ├── SYSTEM_DESIGN.md
│   ├── DATA_MODEL.md
│   ├── RETRIEVAL_DESIGN.md
│   ├── EVALUATION.md
│   └── adr/
│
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

## 5.1 Quy tắc trách nhiệm

- `src/vietchronicle/`: domain và application logic.
- `apps/`: lớp giao tiếp triển khai.
- `scripts/`: wrapper mỏng, không chứa business logic.
- `prompts/`: prompt được ứng dụng gọi lúc runtime.
- `.claude/skills/`: hướng dẫn dành cho coding agent.
- `data/`: dữ liệu và index, không trộn với code.
- `evals/`: dataset và metric đánh giá.
- `docs/`: kiến trúc và ADR.

## 5.2 Những module chưa cần tạo ngay

Chỉ tạo `workflows/langgraph.py`, `.claude/skills/`, UI và extension khi bắt đầu triển khai tương ứng. Không tạo cây thư mục rỗng quá sớm.

---

# 6. Data Architecture

```mermaid
flowchart LR
    RAW[raw<br/>Original documents] --> INTERIM[interim<br/>Pages, words, links, SourceSpans]
    INTERIM --> KNOWLEDGE[knowledge<br/>Hierarchy, entities, events, facts]
    KNOWLEDGE --> INDEXES[indexes<br/>BM25, LanceDB, SQLite]
    KNOWLEDGE --> EVAL[evaluation datasets]
```

## 6.1 Data zones

### `data/raw`

Nguồn bất biến:

```text
PDF
source manifest
checksum
edition metadata
```

### `data/interim`

Kết quả trung gian có thể tái tạo:

```text
pages
blocks
words
links
paragraphs
SourceSpans
normalization logs
```

### `data/knowledge`

Dataset lịch sử chuẩn hóa:

```text
hierarchy
entities
aliases
temporal records
EventMentions
CanonicalEvents
FactUnits
relations
NodeManifests
```

### `data/indexes`

Serving layer có thể build lại:

```text
BM25 files
LanceDB tables
SQLite historical catalog
index manifest
```

## 6.2 Storage mapping

| Dữ liệu | Storage | Vai trò |
|---|---|---|
| PDF gốc | file storage | nguồn bất biến |
| Page, WordBox, SourceSpan | Parquet | structured source data |
| Entity, Event, Fact | Parquet | knowledge source of truth |
| Metadata, temporal, graph-like relations | SQLite | filter, join, exhaustive queries |
| Sparse index | BM25s | exact keyword, rare entity |
| Dense vectors | LanceDB / FAISS | semantic retrieval |
| Eval sets | JSONL / Parquet | reproducible evaluation |

---

# 7. Core Data Model

```mermaid
erDiagram
    DOCUMENT ||--o{ PAGE : contains
    PAGE ||--o{ WORD_BOX : contains
    DOCUMENT ||--o{ HIERARCHY_NODE : organizes
    HIERARCHY_NODE ||--o{ SOURCE_SPAN : contains

    SOURCE_SPAN ||--o{ ENTITY_MENTION : contains
    SOURCE_SPAN ||--o{ EVENT_MENTION : supports
    SOURCE_SPAN ||--o{ FOOTNOTE : links

    ENTITY ||--o{ ENTITY_ALIAS : has
    ENTITY ||--o{ ENTITY_MENTION : resolves

    EVENT_MENTION }o--|| CANONICAL_EVENT : maps_to
    CANONICAL_EVENT }o--o{ ENTITY : involves
    CANONICAL_EVENT ||--o{ TEMPORAL_RECORD : occurs_at

    FACT_UNIT }o--o{ SOURCE_SPAN : supported_by
    FACT_UNIT }o--o| CANONICAL_EVENT : describes
```

## 7.1 SourceSpan

Đơn vị citation chính thức:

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
```

## 7.2 EventMention

Một lần nguồn nhắc đến sự kiện:

```text
event_mention_id
source_span_ids
event_type
participant_entity_ids
place_entity_ids
temporal_record_ids
mention_role
canonical_event_id
```

`mention_role`:

```text
primary_account
historian_commentary
later_reference
editorial_note
index_reference
```

## 7.3 CanonicalEvent

Một sự kiện lịch sử duy nhất:

```text
event_id
title
event_type
year_start
year_end
dynasty_entity_id
ruler_entity_id
participant_entity_ids
place_entity_ids
primary_mention_id
mention_ids
source_span_ids
canonicalization_status
```

## 7.4 NodeManifest

Node Manifest dùng để routing:

```text
manifest_id
hierarchy_node_id
summary
entity_ids
year_range
event_types
source_span_ids
prompt_version
embedding_model
```

Không citation trực tiếp vào Node Manifest.

---

# 8. Offline Knowledge Pipeline

```mermaid
flowchart TD
    A[Load PDF] --> B[Audit and classify pages]
    B --> C{Reliable native text?}

    C -->|Yes| D[PyMuPDF native extraction]
    C -->|No| E[Fallback parser / OCR]

    D --> F[Extract text, blocks, words, coordinates, links]
    E --> F

    F --> G[Normalize while preserving raw text]
    G --> H[Reconstruct paragraphs]
    H --> I[Detect hierarchy]
    I --> J[Resolve footnotes]
    J --> K[Build SourceSpans]

    K --> L[Extract and resolve entities]
    L --> M[Extract temporal records]
    M --> N[Extract EventMentions and FactUnits]
    N --> O[Canonicalize events]
    O --> P[Build NodeManifests]
    P --> Q[Build BM25, dense and catalog indexes]
    Q --> R[Validate data quality]
```

## 8.1 Parser strategy

```text
Primary: PyMuPDF native extraction
Fallback: PyMuPDF4LLM / MinerU
OCR: only for pages without reliable text
```

## 8.2 Normalization strategy

Luôn giữ:

```text
raw_text
normalized_text
search_text
normalization_log
```

Không áp dụng NFKC phá hủy trên toàn corpus. Không xóa near-duplicate toàn cục bằng MinHash.

## 8.3 Deduplication

Chỉ loại:

- header/footer lặp;
- exact page duplicate;
- exact text duplicate do lỗi ebook;
- near-exact duplicate có điều kiện rất chặt.

Không loại các đoạn lịch sử chỉ vì cấu trúc câu giống nhau.

---

# 9. Event Canonicalization

## 9.1 Mục tiêu

Một sự kiện có thể xuất hiện dưới nhiều dạng:

- chính văn;
- lời sử thần;
- đoạn nhắc lại;
- chú thích;
- sách dẫn.

Các mention này phải giữ riêng để bảo toàn nguồn, nhưng chỉ nối tới một `CanonicalEvent`.

## 9.2 Flow

```mermaid
flowchart TD
    A[EventMentions] --> B[Candidate blocking]
    B --> C[Compare temporal compatibility]
    C --> D[Compare places]
    D --> E[Compare participants]
    E --> F[Compare event type and actions]
    F --> G{Same event?}

    G -->|High confidence| H[Merge into CanonicalEvent]
    G -->|Low confidence| I[Keep separate]
    G -->|Ambiguous| J[Human review queue]
```

## 9.3 Blocking signals

```text
time window
place overlap
participant overlap
event type
dynasty/ruler
event alias
```

## 9.4 Không merge khi

- cùng địa điểm nhưng khác năm;
- cùng năm nhưng khác bên tham gia hoặc hành động;
- chỉ là lời bình chung;
- có xung đột thời gian chưa giải quyết;
- nguồn không đủ để khẳng định là cùng một sự kiện.

---

# 10. Multi-Index Architecture

```mermaid
flowchart LR
    PLAN[RetrievalPlan] --> FILTER[Hard Filters]

    FILTER --> BM[BM25]
    FILTER --> DE[Dense Index]
    FILTER --> MI[Mention Index]
    FILTER --> TI[Temporal Index]
    FILTER --> EI[Event Index]
    FILTER --> FI[Footnote Index]
    FILTER --> HI[Hierarchy Index]

    BM --> VAL[Candidate Validation]
    DE --> VAL
    MI --> VAL
    TI --> VAL
    EI --> VAL
    FI --> VAL
    HI --> VAL

    VAL --> RRF[RRF]
    RRF --> RR[Cross-Encoder Reranker]
    RR --> OUT[Ranked Candidates]
```

## 10.1 Index roles

| Index | Vai trò |
|---|---|
| BM25 | tên riêng, cụm chính xác, năm, niên hiệu |
| Dense | tìm theo ý nghĩa và diễn đạt tương đương |
| Mention | alias → entity → mention → event |
| Temporal | năm, khoảng năm, vua, niên hiệu, Can Chi có ngữ cảnh |
| Event | CanonicalEvent và EventMention |
| Footnote | địa danh, chú giải, dị bản |
| Hierarchy | định tuyến part, volume, dynasty, ruler |

## 10.2 Query-specific index selection

| Query | Index ưu tiên |
|---|---|
| Nhân vật hiếm | Mention + BM25 |
| Năm chính xác | Temporal + BM25 |
| Nguyên nhân | Dense + reranker |
| Kế vị, quan hệ | Catalog/Event |
| Lời sử thần | Commentary collection |
| Địa danh hiện nay | Footnote |
| Liệt kê sự kiện | Mention + BM25 full scan + Event + Temporal |
| Tổng quan một triều | Hierarchy + source retrieval |

## 10.3 Fusion rule

RRF gộp thứ hạng, không gộp raw cosine và BM25 score.

```text
Hard filters
→ Candidate generation
→ Candidate validation
→ RRF
→ Reranking
```

---

# 11. Query Planning

```mermaid
flowchart TD
    Q[User Query] --> P[Query Planner]
    P --> M{Query Mode}

    M --> S[single_answer]
    M --> L[list_query]
    M --> A[aggregation]
    M --> C[comparison]
    M --> T[timeline]
    M --> H[source_commentary]
    M --> U[unanswerable]
```

## 11.1 RetrievalPlan

Planner tạo:

```text
query_mode
query_type
resolved_entity_ids
year filters
dynasty/ruler filters
event types
source types
retrievers
hard filters
require_sufficiency_check
require_coverage_check
```

Planner không sinh đáp án lịch sử.

---

# 12. Single-Answer Pipeline

```mermaid
sequenceDiagram
    actor U as User
    participant S as Query Service
    participant P as Planner
    participant R as Retrieval
    participant V as Validator
    participant F as Fusion/Reranker
    participant C as Sufficiency Checker
    participant E as Evidence Store
    participant G as Generator
    participant Q as Claim Verifier

    U->>S: Ask question
    S->>P: Build RetrievalPlan
    P->>R: Call selected retrievers
    R->>V: Candidates
    V->>F: Valid candidates
    F->>C: Ranked evidence

    alt Evidence sufficient
        C->>E: Load exact SourceSpans
        E->>G: EvidenceBundle
        G->>Q: Atomic claims + citations
        alt Core claims supported
            Q-->>S: Verified answer
        else Repairable
            Q->>G: Remove or narrow unsupported claims
            G-->>S: Repaired answer
        else Unsupported core answer
            Q-->>S: Abstain
        end
    else Evidence insufficient
        C-->>S: Rewrite query or abstain
    end

    S-->>U: Answer with citations
```

## 12.1 Sufficiency Checker

Không dùng threshold cosine cố định.

Tín hiệu:

```text
entity coverage
temporal consistency
lexical support
semantic relevance
reranker score
source type
citation availability
evidence agreement
```

---

# 13. Exhaustive List Query Pipeline

```mermaid
sequenceDiagram
    actor U as User
    participant P as Planner
    participant A as Alias Resolver
    participant M as Mention Index
    participant B as BM25
    participant T as Temporal/Event Catalog
    participant D as Dense Retriever
    participant C as Canonicalizer
    participant V as Coverage Checker
    participant G as Generator
    participant F as Claim Verifier

    U->>P: Liệt kê các trận Bạch Đằng
    P->>A: Resolve entity and aliases
    A-->>P: Canonical entity + aliases

    par Retrieve all candidates
        P->>M: Fetch all entity mentions
        P->>B: Full exact occurrence scan
        P->>T: Fetch related events and time clusters
        P->>D: Semantic expansion
    end

    M-->>C: Mention candidates
    B-->>C: Lexical candidates
    T-->>C: Event candidates
    D-->>C: Semantic candidates

    C->>C: Classify and merge duplicate mentions
    C->>V: Canonical events + retrieval report

    alt Coverage complete
        V->>G: Evidence per CanonicalEvent
        G->>F: Ordered claims + citations
        F-->>U: Verified exhaustive answer
    else More aliases or branches remain
        V->>P: Expand search
    else Coverage unresolved
        V-->>U: Partial answer with limitation
    end
```

## 13.1 List query không dùng top-k làm điểm dừng

Pipeline:

```text
Alias expansion
→ Full lexical occurrence scan
→ Mention and Event lookup
→ Multi-branch retrieval
→ Semantic expansion
→ Candidate classification
→ Event canonicalization
→ Coverage check
```

---

# 14. Coverage Checker

Coverage Checker trả lời:

> Hệ thống đã tìm đủ các sự kiện phù hợp trong corpus đã lập chỉ mục chưa?

## 14.1 Inputs

```text
known aliases
exact occurrence count
classified mentions
canonical events
searched hierarchy branches
temporal clusters
unresolved candidates
retrieval round delta
```

## 14.2 Điều kiện hoàn thành

`complete_for_indexed_corpus` chỉ khi:

1. đã search toàn bộ alias đã biết;
2. mọi exact occurrence đã được phân loại;
3. mọi event link từ Mention Index đã được kiểm tra;
4. không còn branch chứa entity chưa được mở;
5. đã kiểm tra các temporal cluster;
6. vòng semantic expansion cuối không sinh event mới;
7. mỗi CanonicalEvent có primary SourceSpan;
8. unresolved candidates bằng 0 hoặc được báo cáo rõ.

## 14.3 Output

```json
{
  "status": "complete_for_indexed_corpus",
  "aliases_checked": 4,
  "occurrences_checked": 27,
  "candidate_mentions": 11,
  "canonical_events": 3,
  "unresolved_mentions": 0
}
```

Trạng thái hợp lệ:

```text
complete_for_indexed_corpus
likely_complete
incomplete
ambiguous
```

---

# 15. Evidence and Answering

## 15.1 EvidenceBundle

`EvidenceBundle` được tạo động theo query, không lưu cố định như một Answer Unit chung.

```text
query_id
query_mode
SourceSpan IDs
FactUnit IDs
CanonicalEvent IDs
sufficiency report
coverage report
```

## 15.2 Evidence selection

### Single-answer

Chọn evidence mạnh và đủ các khía cạnh user hỏi.

### List query

Không chọn top-k toàn cục.

```text
Mỗi CanonicalEvent
→ 1 primary SourceSpan
→ 0–2 supporting SourceSpans
```

## 15.3 Claim generation

Generator chỉ nhận EvidenceBundle.

Mỗi factual claim phải có `SourceSpan IDs`.

## 15.4 Claim verification

```mermaid
flowchart TD
    E[EvidenceBundle] --> G[Generate atomic claims]
    G --> C[Attach SourceSpan IDs]
    C --> V[Verify each claim]
    V --> S{Status}

    S -->|SUPPORTED| KEEP[Keep]
    S -->|PARTIALLY_SUPPORTED| REWRITE[Rewrite narrower]
    S -->|CONTRADICTED| DROP[Drop or report conflict]
    S -->|NOT_FOUND| DROP

    KEEP --> CHECK[Citation completeness]
    REWRITE --> CHECK
    DROP --> CHECK

    CHECK --> CORE{Core answer supported?}
    CORE -->|Yes| ANSWER[Return answer]
    CORE -->|No| ABSTAIN[Abstain]
```

---

# 16. LangGraph Orchestration

LangGraph chỉ được thêm sau khi deterministic baseline hoạt động.

```mermaid
stateDiagram-v2
    [*] --> PlanQuery
    PlanQuery --> ResolveEntities
    ResolveEntities --> RetrieveCandidates
    RetrieveCandidates --> ValidateCandidates
    ValidateCandidates --> FuseAndRerank

    FuseAndRerank --> SelectMode

    state SelectMode <<choice>>
    SelectMode --> CheckSufficiency: single_answer
    SelectMode --> CanonicalizeEvents: list_query

    CanonicalizeEvents --> CheckCoverage
    CheckCoverage --> ExpandSearch: incomplete
    ExpandSearch --> RetrieveCandidates
    CheckCoverage --> BuildEvidence: complete

    CheckSufficiency --> RewriteQuery: insufficient and retry available
    RewriteQuery --> RetrieveCandidates
    CheckSufficiency --> BuildEvidence: sufficient
    CheckSufficiency --> Abstain: retry exhausted

    BuildEvidence --> GenerateAnswer
    GenerateAnswer --> VerifyClaims
    VerifyClaims --> RepairAnswer: repairable
    RepairAnswer --> VerifyClaims
    VerifyClaims --> Finalize: supported
    VerifyClaims --> Abstain: unsupported core answer

    Finalize --> [*]
    Abstain --> [*]
```

## 16.1 Retry policy

```text
query rewrite: tối đa 2
alias expansion: tối đa 2
retrieval rounds: tối đa 3
answer repair: tối đa 1
```

Mỗi vòng ghi:

```text
reason
new query
new aliases
candidate delta
canonical event delta
```

---

# 17. Component Responsibilities

## 17.1 `ingest`

```text
PDF audit
native extraction
fallback parsing
normalization
hierarchy reconstruction
footnote resolution
SourceSpan construction
```

## 17.2 `knowledge`

```text
entity extraction and resolution
temporal normalization
EventMention extraction
CanonicalEvent resolution
FactUnit and relation extraction
NodeManifest creation
```

## 17.3 `indexing`

```text
BM25 build
vector build
SQLite catalog
Mention Index
index manifests
rebuild and validation
```

## 17.4 `retrieval`

```text
Query Planner
retriever adapters
candidate validation
RRF
reranking
Sufficiency Checker
Coverage Checker
single/list/timeline/comparison pipelines
```

## 17.5 `answering`

```text
EvidenceBundle
evidence selection
claim generation
claim verification
citations
PDF highlighting
abstention
```

## 17.6 `workflows`

```text
offline use case orchestration
online use case orchestration
optional LangGraph state machine
```

Workflow không chứa business logic chi tiết.

---

# 18. Deployment Architecture

```mermaid
flowchart LR
    USER[Browser] --> WEB[Streamlit / React]
    WEB --> API[FastAPI]

    API --> SERVICE[Query Service]
    SERVICE --> SQLITE[(SQLite)]
    SERVICE --> BM25[(BM25 Files)]
    SERVICE --> LANCE[(LanceDB)]
    SERVICE --> LLM[LLM Provider]

    API --> RENDER[PDF Renderer]
    RENDER --> PDF[(Original PDF)]

    CLI[Offline Pipeline CLI] --> SQLITE
    CLI --> BM25
    CLI --> LANCE
    CLI --> PDF
```

## 18.1 MVP

```text
FastAPI
Streamlit
SQLite
BM25s
LanceDB
local PDF storage
external or local LLM
```

## 18.2 Scale-up path

```text
SQLite → PostgreSQL
BM25s → OpenSearch
local cache → Redis
local PDF → object storage
single API → horizontally scaled API
```

Chỉ scale sau benchmark và load test.

---

# 19. API Design

## POST `/query`

Request:

```json
{
  "query": "Liệt kê các trận Bạch Đằng trong tài liệu",
  "return_evidence": true
}
```

Response:

```json
{
  "query_id": "q_...",
  "query_mode": "list_query",
  "answer": "...",
  "events": [],
  "claims": [],
  "coverage_report": {},
  "citations": [],
  "abstained": false,
  "limitations": []
}
```

## GET `/events/{event_id}`

Trả:

```text
CanonicalEvent
EventMentions
entities
temporal records
SourceSpans
```

## GET `/evidence/{span_id}`

Trả:

```text
raw text
normalized text
page
folio
word boxes
source type
```

## GET `/pages/{page}/render`

Render trang PDF.

---

# 20. Evidence Highlighting

```text
SourceSpan
→ word_ids
→ WordBox coordinates
→ merge rectangles
→ PDF annotation / image overlay
```

UI hiển thị:

```text
answer
claims
citations
original page
highlighted evidence
raw text
normalized text
source type
footnotes
```

---

# 21. Failure Handling

```mermaid
flowchart TD
    ERR[Failure] --> TYPE{Failure type}

    TYPE -->|Parser failure| PF[Fallback parser]
    TYPE -->|Entity unresolved| ER[Alias expansion or ambiguity report]
    TYPE -->|Evidence insufficient| QR[Rewrite query]
    TYPE -->|Coverage incomplete| MR[Expand aliases and branches]
    TYPE -->|Event merge ambiguous| RV[Review queue]
    TYPE -->|Claim unsupported| RP[Repair or remove claim]
    TYPE -->|Core answer unsupported| AB[Abstain]
```

## 21.1 Abstention examples

```text
Không tìm thấy đoạn nào trong corpus đã lập chỉ mục xác nhận thông tin này.
```

```text
Hệ thống tìm thấy một phần danh sách nhưng chưa xác nhận được độ đầy đủ.
```

```text
Các đoạn nguồn không thống nhất về mốc thời gian nên hệ thống chưa đưa ra kết luận duy nhất.
```

---

# 22. Observability

Mỗi query ghi:

```text
query_id
query mode
retrieval plan
selected indexes
retrieval latency
candidate count
reranker results
canonical event count
coverage status
claim verification failures
retry count
final status
LLM cost
```

Metrics vận hành:

```text
p50/p95 latency
retrieval Recall@5
list-query event recall
duplicate event rate
citation completeness
claim faithfulness
abstention rate
retry rate
token cost
```

---

# 23. Security and Integrity

- Corpus gốc ở chế độ read-only.
- API key lấy từ environment variables.
- Output LLM không ghi đè dữ liệu nguồn.
- Mỗi dataset có checksum và schema version.
- Prompt version được lưu trong extraction metadata.
- User session không trở thành historical semantic memory.
- Evidence renderer chỉ nhận document/page/span ID hợp lệ.
- Derived data được lưu ngoài thư mục raw.

---

# 24. Testing Strategy

## 24.1 Unit tests

```text
normalization
hierarchy parsing
alias matching
temporal parsing
event similarity
citation mapping
coverage rules
```

## 24.2 Integration tests

```text
PDF → SourceSpan
SourceSpan → EventMention
EventMention → CanonicalEvent
query → verified answer
list query → complete event set
```

## 24.3 Regression tests

```text
Ai chỉ huy trận Bạch Đằng năm 938?
Liệt kê các trận Bạch Đằng trong corpus.
Ngô Sĩ Liên nhận xét gì về một vị vua?
Những sự kiện nào diễn ra trong một khoảng năm?
```

## 24.4 Data-quality tests

```text
mọi FactUnit có SourceSpan
mọi CanonicalEvent có EventMention
mọi primary EventMention có SourceSpan
không có page reference ngoài phạm vi
index count khớp manifest
```

---

# 25. Evaluation Design

## Retrieval

```text
Recall@1/5/10
MRR
nDCG@10
SourceSpan retrieval accuracy
```

## List queries

```text
event-level precision
event-level recall
set F1
missing-event rate
duplicate rate
chronological-order accuracy
```

## Canonicalization

```text
pairwise precision/recall/F1
B-Cubed F1
wrong-merge rate
missing-merge rate
```

## Answers and citations

```text
claim correctness
claim faithfulness
citation completeness
citation page accuracy
citation span precision
```

## Abstention

```text
abstention precision
abstention recall
false-answer rate
false-abstention rate
```

LLM-as-a-judge chỉ là metric phụ. Human-labeled gold evidence là chuẩn chính.

---

# 26. Architecture Decision Records

> **Legacy decision notice (2026-07-18):** The ADR-labelled sections below
> preserve the reasoning of this historical design document. They are not
> project-level `Accepted` ADRs until a decision is recorded with status under
> [`docs/adr/`](docs/adr/). The accepted project profile and accepted ADRs have
> higher precedence.

## ADR-001 — Native extraction first

**Decision:** PyMuPDF là parser chính.  
**Reason:** giữ text coordinates, links và page provenance.  
**Fallback:** MinerU/OCR cho trang không đáng tin cậy.

## ADR-002 — SourceSpan is the citation unit

**Decision:** citation chỉ trỏ đến SourceSpan.  
**Reason:** summary do AI tạo không phải nguồn sự thật.

## ADR-003 — Separate EventMention and CanonicalEvent

**Decision:** lưu lần nhắc và sự kiện chuẩn hóa thành hai lớp.  
**Reason:** chống đếm trùng và giữ toàn bộ provenance.

## ADR-004 — Retrieve-all for list queries

**Decision:** list query không dừng ở top-k.  
**Reason:** ranking không bảo đảm completeness.

## ADR-005 — Separate Coverage and Faithfulness

**Decision:** Coverage Checker và Claim Verifier độc lập.  
**Reason:** câu trả lời có thể đúng nhưng vẫn thiếu.

## ADR-006 — LangGraph after baseline

**Decision:** deterministic pipeline được xây trước.  
**Reason:** agent loop chỉ được thêm khi chứng minh cải thiện metric.

## ADR-007 — MCP and memory are not MVP requirements

**Decision:** dùng internal Python interfaces trong MVP.  
**Reason:** tránh thêm abstraction chưa có use case.

## ADR-008 — Capability-based repository structure

**Decision:** package chia theo capability thay vì phase.  
**Reason:** giảm coupling, dễ test và dễ mở rộng.

---

# 27. Implementation Boundary

`SYSTEM_DESIGN.md` mô tả kiến trúc và luồng hoạt động.

Các nội dung sau phải nằm ở tài liệu khác:

```text
MASTER_PLAN.md
→ roadmap, milestone, task order

DATA_MODEL.md
→ schema chi tiết và SQL tables

RETRIEVAL_DESIGN.md
→ scoring, RRF, reranker, thresholds

EVALUATION.md
→ golden set, metrics, ablation

CLAUDE.md
→ coding rules cho AI agent
```

---

# 28. Definition of Done

Thiết kế được triển khai thành công khi:

1. mọi factual claim truy được về SourceSpan;
2. long-tail lookup không phụ thuộc riêng dense retrieval;
3. list query không dùng top-k làm điểm dừng;
4. EventMentions được gom thành CanonicalEvents;
5. Coverage Checker báo cáo độ đầy đủ;
6. unsupported core answer bị abstain;
7. citation mở đúng trang và highlight đúng đoạn;
8. index có thể rebuild từ `data/knowledge`;
9. benchmark chạy reproducibly;
10. behavior được đánh giá bằng metrics.

---

# 29. Final End-to-End Flow

```mermaid
flowchart TD
    Q[User Query] --> P[Query Planner]
    P --> R[Entity and Time Resolution]
    R --> M{Query Mode}

    M -->|single_answer| SA[Selected top-k retrieval]
    M -->|list_query| LQ[Retrieve-all candidate search]

    SA --> V[Candidate validation]
    LQ --> V

    V --> F[RRF and reranking]
    F --> C[Event canonicalization]

    C --> CH{Checker}
    CH -->|single_answer| SUF[Sufficiency Checker]
    CH -->|list_query| COV[Coverage Checker]

    SUF --> E[EvidenceBundle]
    COV --> E

    E --> G[Claim-level generation]
    G --> VF[Claim verification]
    VF --> CC[Citation completeness]

    CC -->|Pass| A[Verified answer]
    CC -->|Repairable| G
    CC -->|Fail| AB[Abstain]
```

---

Tài liệu này là đặc tả kiến trúc và thiết kế hệ thống. Roadmap và thứ tự code được quản lý riêng trong `MASTER_PLAN.md`.
