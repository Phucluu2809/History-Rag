# Architecture Specification

## 1. Architectural style

Nền tảng dùng **modular monolith first, service-ready boundaries**:

- Bắt đầu với deployable units tối thiểu: `api-query`, `worker-ingestion`, `worker-evaluation` và dependencies.
- Domain modules giao tiếp qua typed application ports và event contracts.
- Chỉ tách microservice khi có bằng chứng về scale, isolation, ownership hoặc release cadence.
- Core business logic độc lập framework/provider/database.

Kiến trúc chia thành:

1. **Control plane:** tenant, project, source, configuration, index lifecycle, policies, jobs, experiments.
2. **Ingestion data plane:** acquire → parse → normalize → enrich → index → validate → publish.
3. **Query data plane:** authorize → understand → route → retrieve → fuse/rerank → build context → generate → verify.
4. **Knowledge stores:** canonical objects, metadata, lexical, vector, tree, graph, code graph, memory, cache.
5. **Experience/integration plane:** REST, SSE/WebSocket, SDK, MCP, admin UI và event/webhook.

## 2. Context diagram

```mermaid
flowchart LR
  U[End Users / Applications] --> G[API Gateway]
  D[Domain Experts / Admins] --> G
  A[AI Agents / IDE / MCP Clients] --> M[MCP Facade]
  M --> G

  G --> Q[Query Orchestrator]
  G --> C[Control Plane]
  C --> J[Job Queue / Event Bus]
  J --> I[Ingestion Workers]
  J --> E[Evaluation Workers]

  I --> S[(Knowledge Stores)]
  Q --> S
  Q --> P[Model & Tool Providers]
  E --> S
  E --> P

  X[External Sources] --> I
  O[Observability / Audit] --- G
  O --- Q
  O --- I
  O --- E
```

## 3. Logical component model

```mermaid
flowchart TB
  subgraph Interface
    REST[REST/Streaming API]
    SDK[SDK]
    MCP[MCP Facade]
    ADMIN[Admin Console]
  end

  subgraph ControlPlane
    TEN[Tenant & Identity]
    CFG[Project/Profile Config]
    SRC[Source Registry]
    IDX[Index Lifecycle]
    JOB[Job Orchestrator]
    EXP[Experiment Registry]
    POL[Policy Engine]
  end

  subgraph IngestionPlane
    CON[Connector Runtime]
    PAR[Parser/OCR]
    CAN[Canonicalizer]
    SEG[Hierarchy & Segmenter]
    ENR[Enrichment]
    EMB[Embedding]
    GRA[Graph/Code Extractor]
    PUB[Validator & Publisher]
  end

  subgraph QueryPlane
    AUTH[Authorization Filter]
    UND[Query Understanding]
    ROUTE[Retrieval Router]
    RET[Retriever Strategies]
    FUSE[Fusion/Rerank]
    CTX[Context Builder]
    GEN[Generator]
    VER[Claim/Citation Verifier]
  end

  subgraph AgentPlane
    ART[Bounded Agent Runtime]
    TOOL[Tool Registry]
    MEM[Memory Service]
  end

  subgraph Storage
    PG[(PostgreSQL Metadata)]
    OBJ[(Object Store)]
    LEX[(Lexical Index)]
    VEC[(Vector Index)]
    TREE[(Tree Index)]
    GRAPH[(Knowledge/Code Graph)]
    CACHE[(Cache)]
  end

  Interface --> ControlPlane
  Interface --> QueryPlane
  MCP --> AgentPlane
  JOB --> IngestionPlane
  IngestionPlane --> Storage
  QueryPlane --> Storage
  QueryPlane --> AgentPlane
  AgentPlane --> Storage
```

## 4. Repository tree

```text
universal-rag-platform/
├── README.md
├── PLAN.md
├── REQUIREMENTS.md
├── ARCHITECTURE.md
├── DATA_MODEL.md
├── INGESTION_PIPELINE.md
├── RETRIEVAL_GENERATION.md
├── AGENT_MEMORY_MCP.md
├── API_SPEC.md
├── PROMPT_MODEL_POLICY.md
├── SECURITY_PRIVACY_GOVERNANCE.md
├── EVALUATION_TESTING.md
├── OBSERVABILITY_SRE.md
├── DEPLOYMENT_RUNBOOK.md
├── CONFIGURATION.md
├── ADR.md
├── AGENTS.md
├── TRACEABILITY_MATRIX.md
├── pyproject.toml / package.json / go.mod
├── Makefile
├── docker-compose.yml
├── .env.example
├── .github/
│   └── workflows/
│       ├── ci.yml
│       ├── security.yml
│       ├── evaluation.yml
│       └── release.yml
├── apps/
│   ├── api/
│   │   ├── main.*
│   │   ├── routes/
│   │   ├── middleware/
│   │   └── dependencies/
│   ├── ingestion_worker/
│   ├── evaluation_worker/
│   ├── mcp_server/
│   └── admin_ui/
├── packages/
│   ├── domain/
│   │   ├── tenants/
│   │   ├── sources/
│   │   ├── documents/
│   │   ├── knowledge/
│   │   ├── queries/
│   │   ├── agents/
│   │   ├── memory/
│   │   ├── evaluation/
│   │   └── shared/
│   ├── application/
│   │   ├── commands/
│   │   ├── queries/
│   │   ├── workflows/
│   │   ├── policies/
│   │   └── ports/
│   ├── ingestion/
│   │   ├── connectors/
│   │   ├── parsers/
│   │   ├── ocr/
│   │   ├── canonicalization/
│   │   ├── segmentation/
│   │   ├── enrichment/
│   │   ├── graph_extraction/
│   │   └── publishing/
│   ├── retrieval/
│   │   ├── router/
│   │   ├── lexical/
│   │   ├── dense/
│   │   ├── tree/
│   │   ├── graph/
│   │   ├── code/
│   │   ├── structured/
│   │   ├── fusion/
│   │   └── reranking/
│   ├── generation/
│   │   ├── context_builder/
│   │   ├── prompts/
│   │   ├── model_router/
│   │   ├── structured_output/
│   │   └── verification/
│   ├── agents/
│   │   ├── runtime/
│   │   ├── tools/
│   │   ├── approvals/
│   │   └── mcp/
│   ├── memory/
│   │   ├── write_policy/
│   │   ├── consolidation/
│   │   ├── recall/
│   │   └── forgetting/
│   ├── evaluation/
│   │   ├── datasets/
│   │   ├── runners/
│   │   ├── metrics/
│   │   ├── judges/
│   │   └── reports/
│   ├── infrastructure/
│   │   ├── persistence/
│   │   ├── object_store/
│   │   ├── queues/
│   │   ├── providers/
│   │   ├── telemetry/
│   │   ├── security/
│   │   └── cache/
│   └── contracts/
│       ├── api/
│       ├── events/
│       ├── tools/
│       └── schemas/
├── profiles/
│   ├── default/
│   ├── multimodal-docs/
│   ├── regulated-knowledge/
│   ├── code-intelligence/
│   └── local-first/
├── migrations/
│   ├── metadata/
│   ├── graph/
│   └── indexes/
├── prompts/
│   ├── registry.yaml
│   └── templates/
├── evals/
│   ├── datasets/
│   ├── baselines/
│   ├── configs/
│   └── reports/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── contract/
│   ├── e2e/
│   ├── security/
│   ├── performance/
│   ├── chaos/
│   └── fixtures/
├── infra/
│   ├── docker/
│   ├── kubernetes/
│   ├── terraform/
│   └── monitoring/
├── scripts/
│   ├── dev/
│   ├── migrations/
│   ├── indexing/
│   ├── evaluation/
│   └── operations/
└── docs/
    ├── adr/
    ├── runbooks/
    ├── api/
    └── diagrams/
```

## 5. Component responsibilities

### API gateway/interface

- Authentication, tenant resolution, request validation, rate limit và trace initiation.
- Không chứa retrieval logic hoặc direct database orchestration.
- Streaming event envelope ổn định dù model/provider thay đổi.

### Control plane

- Quản lý configuration và lifecycle, không xử lý token-heavy query path.
- Index manifest là nguồn chuẩn về generation nào đang active.
- Policy engine tạo immutable execution policy cho mỗi request/job.

### Ingestion orchestrator

- Dùng durable state machine.
- Mỗi stage đọc artifact version trước, tạo artifact version sau.
- Ghi checkpoint và lineage; không dùng hidden in-memory state.

### Query orchestrator

- Tạo `QueryExecutionPlan` từ request, authorization context và project profile.
- Chạy strategy song song trong budget.
- Không cho LLM trực tiếp truy cập raw stores; mọi retrieval qua typed ports.

### Retriever plugins

Contract tối thiểu:

```python
class RetrieverPort(Protocol):
    name: str
    capabilities: set[str]

    async def retrieve(
        self,
        query: RetrievalQuery,
        policy: RetrievalPolicy,
        authz: AuthorizationContext,
    ) -> RetrievalResult: ...
```

Mỗi result phải có `evidence_id`, `source_ref`, `content_ref`, score components, provenance, ACL decision và index version.

### Model gateway

- Provider abstraction, routing, timeout, retry, fallback, budget, redaction và usage accounting.
- Model không nhận credentials hoặc quyền tool trực tiếp.

### Policy engine

Tổng hợp:

- Identity/tenant/project permissions.
- Data classification/provider restrictions.
- Query risk tier.
- Allowed retrieval strategies/tools/models.
- Token/time/cost budgets.
- Citation/refusal/approval requirements.

## 6. End-to-end ingestion flow

```mermaid
sequenceDiagram
  participant C as Connector
  participant O as Orchestrator
  participant P as Parser/OCR
  participant N as Normalizer
  participant X as Enricher/Indexer
  participant V as Validator
  participant M as Index Manifest

  C->>O: Source item + fingerprint
  O->>O: dedup, auth, classification, job checkpoint
  O->>P: immutable raw object reference
  P-->>O: parsed artifact + quality/provenance
  O->>N: canonicalize and build hierarchy
  N-->>O: document/tree/segments
  par index families
    O->>X: lexical/dense
    O->>X: tree summaries
    O->>X: entity/knowledge graph
    O->>X: code graph
  end
  X-->>O: staged index generation
  O->>V: completeness, ACL, provenance, quality checks
  alt valid
    V->>M: atomic activate generation
  else invalid
    V-->>O: quarantine/fail with diagnostics
  end
```

## 7. End-to-end query flow

```mermaid
sequenceDiagram
  participant U as User/App
  participant A as API/Auth
  participant Q as Query Orchestrator
  participant R as Retrieval Router
  participant S as Strategy Stores
  participant G as Generator
  participant V as Verifier

  U->>A: query + project + options
  A->>A: authenticate, tenant, policy, trace
  A->>Q: authorized request
  Q->>R: classify + execution budget
  par selected strategies
    R->>S: lexical/vector
    R->>S: tree/graph/code
    R->>S: structured/tool
  end
  S-->>Q: evidence candidates + provenance
  Q->>Q: fuse, rerank, diversify, expand
  Q->>G: bounded context + citation map
  G-->>Q: answer draft + claim/evidence links
  Q->>V: verify support, policy, citations
  alt pass
    V-->>U: answer + citations + trace metadata
  else insufficient/unsafe
    V-->>U: constrained answer/refusal + reason code
  end
```

## 8. Retrieval router design

Router có hai tầng:

1. **Deterministic policy layer:** hard rules theo project profile, query type, language, risk, modality, corpus size và permissions.
2. **Learned/LLM classifier optional:** đề xuất strategy/query decomposition trong phạm vi hard rules.

Ví dụ route:

| Query class | Strategy mặc định |
|---|---|
| Exact ID, API name, error string | Lexical + code/metadata |
| Semantic FAQ | Dense + lexical + rerank |
| “Theo mục/chương nào?” | Tree + lexical |
| Multi-hop relationship | Graph + dense evidence |
| “Ai gọi hàm này?” | Code graph inbound |
| “Hàm này phụ thuộc gì?” | Code graph outbound |
| Current structured record | SQL/tool, không dùng stale document index |
| Broad comparative synthesis | Multi-query hybrid + diversity |

## 9. Storage architecture

### Canonical source-of-truth

- PostgreSQL: tenant/project/source/document metadata, ACL, versions, jobs, manifests, prompts, experiments, audit references.
- Object store: immutable raw files, parsed artifacts, extracted media, snapshots và large evaluation outputs.

### Derived indexes

- Lexical: PostgreSQL FTS cho đơn giản; OpenSearch khi cần scale/features.
- Vector: pgvector cho consolidation; Qdrant/other adapter khi scale hoặc filtering needs.
- Tree: relational/document representation với parent/child/path và summary refs.
- Graph: PostgreSQL/Kuzu local/standard; Neo4j adapter cho graph-heavy workload.
- Code graph: SQLite/PostgreSQL graph tables cho local/standard, có FTS và source spans.
- Cache: Redis; key phải bao gồm tenant, authz fingerprint, project, query, active index versions và policy version.

### Consistency model

- Canonical metadata: strong transactional consistency.
- Derived indexes: eventual during build; atomic visibility at generation publish.
- Query pin active generation at start; không đổi giữa request.
- Delete/ACL revocation dùng high-priority propagation và deny overlay ngay lập tức nếu cần.

## 10. Index lifecycle

```text
DRAFT → BUILDING → VALIDATING → READY → ACTIVE → SUPERSEDED → ARCHIVED → DELETED
                       └──────────> FAILED / QUARANTINED
```

`ACTIVE` switch phải transactionally cập nhật manifest/alias. Một generation chỉ active khi:

- Document/segment counts khớp expectation.
- Không có orphan evidence hoặc ACL missing.
- Parser/index schema tương thích.
- Evaluation smoke tests đạt.
- Checksums và source snapshot được ghi.

## 11. Extension points

- `ConnectorPlugin`
- `ParserPlugin`
- `OCRPlugin`
- `SegmenterPlugin`
- `EnricherPlugin`
- `EmbeddingProvider`
- `RetrieverPlugin`
- `RerankerPlugin`
- `GraphExtractorPlugin`
- `ModelProvider`
- `ToolPlugin`
- `EvaluatorPlugin`
- `MemoryPolicyPlugin`

Plugin manifest phải khai báo version, capabilities, supported content types/languages, permissions, resource limits và compatibility.

## 12. Deployment topology

```mermaid
flowchart LR
  LB[Ingress / API Gateway] --> API1[API Query Pod]
  LB --> API2[API Query Pod]
  API1 --> PG[(PostgreSQL)]
  API2 --> PG
  API1 --> REDIS[(Redis)]
  API2 --> REDIS
  API1 --> IDX[(Lexical/Vector/Graph)]
  API2 --> IDX
  API1 --> MGW[Model Gateway]
  API2 --> MGW

  CP[Control API] --> PG
  CP --> Q[(Queue/Event Bus)]
  Q --> IW[Ingestion Workers]
  Q --> EW[Evaluation Workers]
  IW --> OBJ[(Object Storage)]
  IW --> IDX
  EW --> IDX
  EW --> MGW

  OTEL[OTel Collector] --- API1
  OTEL --- API2
  OTEL --- IW
  OTEL --- EW
```

## 13. Failure and degradation strategy

- Vector unavailable: lexical/tree fallback nếu policy cho phép.
- Reranker unavailable: fusion score fallback và đánh dấu degraded.
- Graph unavailable: trả evidence trực tiếp; không suy luận path.
- Model provider unavailable: fallback model hoặc retrieval-only response.
- Parser quality thấp: quarantine hoặc publish text-only theo project policy.
- Queue backlog: throttle ingestion, bảo vệ query plane.
- External tool unavailable: trả partial answer với tool failure state; không giả dữ liệu.
- Verifier timeout: high-risk query fail closed; low-risk có thể trả draft được label theo policy.

## 14. Anti-patterns bị cấm

- Một “god service” vừa parse, retrieve, prompt, tool-call và ghi memory.
- LLM tự tạo SQL/Cypher rồi chạy với quyền write hoặc không có validator.
- ACL filtering sau khi đã đưa content vào LLM.
- Update index in-place làm mixed versions.
- Graph edge không có provenance.
- Memory write mặc định từ mọi conversation turn.
- Agent loop không giới hạn steps/time/cost.
- Cache key không có tenant/authz/index version.
- Core domain phụ thuộc trực tiếp SDK LangChain/LlamaIndex/provider.
