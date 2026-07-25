# Implementation Plan

> **Applicability note:** This is a universal delivery reference, not a mandate
> to build every phase in one project. Derive the project delivery plan from
> `../PROJECT_PROFILE.md`; do not start a phase for a capability marked
> `Deferred`, `Disabled` or `Pending decision`.

## 1. Mục tiêu kế hoạch

Xây dựng nền tảng Universal RAG & AI Knowledge Platform theo hướng production-grade, có thể dùng lại cho nhiều domain mà không phải viết lại ingestion, retrieval, security, evaluation và operations.

Kế hoạch dùng **vertical slice có kiểm soát**: hoàn thiện một luồng end-to-end nhỏ trước, sau đó mở rộng strategy, modality và scale. Không xây đồng thời mọi database/framework ngay từ đầu.

## 2. Nguyên tắc delivery

- Mỗi phase phải tạo ra capability chạy được, đo được và rollback được.
- Baseline đơn giản phải có trước optimization phức tạp.
- Evaluation dataset phải xuất hiện trước khi tuning retrieval.
- Security boundary và tenant model phải được định nghĩa trước khi ingest dữ liệu thật.
- Index versioning và atomic publish phải có trước production traffic.
- Agent loop, memory write và autonomous tool execution mặc định tắt cho đến khi có safety gate.

## 3. Workstreams

| Workstream | Kết quả chính |
|---|---|
| Product & requirements | Use case, persona, data source, SLA, quality target |
| Platform foundation | Repo, CI/CD, config, IAM, telemetry, base services |
| Ingestion | Connectors, parser, canonical document model, indexing |
| Retrieval | Lexical/vector baseline, router, fusion, rerank |
| Generation | Prompt registry, context builder, citation, verifier |
| Graph & tree | Hierarchical index, entity graph, graph traversal |
| Code intelligence | AST/symbol/call graph, code explore và impact |
| Agent & memory | Tool registry, bounded runtime, memory lifecycle |
| Security & governance | ACL, tenant isolation, audit, retention, redaction |
| Evaluation | Golden sets, offline eval, online feedback, release gates |
| Operations | SLO, dashboards, alerting, backup, DR, runbooks |

## 4. Phases

### Phase 0 — Discovery and constraints

**Outputs**

- Use-case inventory và priority matrix.
- Data inventory, classification, owner và residency.
- Current system/context diagram.
- Expected query classes và answer risk tiers.
- Baseline volume/latency/cost assumptions.
- Initial evaluation set tối thiểu 100–300 questions đại diện.

**Exit criteria**

- `REQUIREMENTS.md` được duyệt.
- Security owner xác nhận tenant/ACL model.
- Các unknown có owner và deadline.

### Phase 1 — Platform skeleton

**Scope**

- Monorepo/module boundaries.
- API shell, worker shell, typed config và dependency injection.
- PostgreSQL migrations, object store, queue và OpenTelemetry.
- Tenant/project/source CRUD.
- Job state machine và idempotency keys.
- CI: lint, typecheck, unit, integration, secret scan, SBOM.

**Exit criteria**

- Một request có trace xuyên API → queue → worker → database.
- Tenant isolation test chạy tự động.
- Deploy/rollback thành công trên dev/staging.

### Phase 2 — Text RAG baseline

**Scope**

- File/URL connector đầu tiên.
- Parse text, normalize, section hierarchy, chunk/segment.
- Lexical + dense indexes.
- Query normalization, hybrid retrieval, RRF/weighted fusion.
- Context builder có source ranges.
- Answer streaming và citations.
- Retrieval/generation evaluation baseline.

**Exit criteria**

- 100% câu trả lời factual có source reference hoặc từ chối.
- Không trả result ngoài ACL.
- Quality và latency đạt threshold baseline trong `EVALUATION_TESTING.md`.

### Phase 3 — Production hardening

**Scope**

- Index staging + atomic publish.
- Incremental ingestion, deduplication, delete propagation.
- Retry/dead-letter/replay.
- Rate limit, quotas, cache, provider fallback.
- Prompt injection classifier, content sanitization, secret/PII controls.
- Dashboards, SLO alerts, backup/restore drill.

**Exit criteria**

- Chaos/failure tests đạt yêu cầu.
- Restore test thành công.
- No critical/high security findings.

### Phase 4 — Hierarchical and multimodal retrieval

**Scope**

- PDF layout, OCR, image/table/equation extraction.
- Parent-child segments và document tree.
- Tree search strategy cho long-form documents.
- Multimodal embedding/caption policy.
- Modality-aware citation.

**Exit criteria**

- Table/image benchmark đạt target.
- Câu trả lời có thể trỏ đến page, region, table/cell hoặc figure.
- Parser fallback và quality score được ghi lại.

### Phase 5 — Knowledge graph and GraphRAG

**Scope**

- Entity/relation extraction có provenance.
- Ontology/schema registry.
- Graph traversal, neighborhood expansion, path explanation.
- Graph + lexical/vector fusion.
- Contradiction và temporal validity metadata.

**Exit criteria**

- Mỗi edge có evidence.
- Graph queries không vượt budget.
- Multi-hop benchmark tốt hơn baseline theo gate đã định.

### Phase 6 — Code intelligence profile

**Scope**

- Repository connector và commit-aware snapshot.
- Tree-sitter AST, symbol/import/call/dependency extraction.
- Exact source ranges và resolution confidence.
- `code_explore`, `code_search`, `code_impact` tools.
- Incremental watcher và changed-file reconciliation.

**Exit criteria**

- Deterministic symbol/call tests đạt target.
- Inbound blast radius và outbound context phân biệt rõ.
- Không bịa symbol/edge khi resolution không chắc chắn.

### Phase 7 — Agent and long-term memory

**Scope**

- Tool registry với JSON Schema và policy.
- Bounded planner/executor/verifier.
- Session, episodic, semantic và procedural memory.
- Consent, TTL, provenance, dedup, forget và poisoning defense.
- MCP facade mỏng.

**Exit criteria**

- Tool permissions được enforce server-side.
- Memory deletion propagation được kiểm thử.
- Agent loop có max step/time/cost và không vượt policy.

### Phase 8 — Scale and productization

**Scope**

- Tenant quotas và chargeback.
- Autoscaling, partitioning, hot/cold tiers.
- Plugin SDK cho connector/parser/retriever/reranker/model/tool.
- Project profile templates.
- Admin console, feedback triage và experiment management.

**Exit criteria**

- Load/soak tests đạt SLO.
- Một dự án mới có thể onboard bằng config/plugin, không fork core.
- Operational cost được đo theo tenant/project/query.

## 5. Dependency graph

```text
Requirements + Security Model
          │
          ├──> Platform Foundation ──> Observability/CI/CD
          │              │
          │              ├──> Ingestion Baseline ──> Index Lifecycle
          │              │             │
          │              │             └──> Multimodal / Tree / Graph / Code
          │              │
          │              └──> Query Baseline ──> Router/Fusion/Rerank
          │                            │
Evaluation Dataset ────────────────────┴──> Release Gates
                                                       │
Tool/Permission Model ────────────────────────────────> Agent + Memory + MCP
```

## 6. Milestone artifacts

Mỗi milestone phải bàn giao:

- ADR mới hoặc cập nhật.
- Schema/API version.
- Threat-model delta.
- Test/evaluation report.
- Performance/cost report.
- Migration và rollback instructions.
- Dashboard/runbook delta.
- Traceability matrix được cập nhật.

## 7. Risk register ban đầu

| Risk | Tác động | Mitigation |
|---|---|---|
| Chọn technology trước use case | Over-engineering, lock-in | Ports/adapters, baseline nhỏ, ADR |
| Chunking phá cấu trúc | Retrieval thiếu ngữ cảnh | Parent-child, tree index, source ranges |
| ACL lọc sau retrieval | Data leakage | Security predicates tại source/index/query |
| Agent tự chạy không giới hạn | Cost/safety incident | Bounded loop, tool allowlist, approval gates |
| Graph edge hallucination | Sai reasoning | Deterministic extraction khi có thể, provenance/confidence |
| Index update không nguyên tử | Mixed-version answers | Staging, validation, alias switch |
| Memory poisoning | Persistent misinformation | Trust tiers, provenance, confirmation, TTL |
| Evaluation quá “happy path” | Production quality thấp | Adversarial, no-answer, temporal, ACL, multilingual sets |
| Provider outage/cost spike | Availability/budget | Model router, fallback, circuit breaker, budgets |
| Parser drift | Silent quality regression | Parser versioning, fixtures, sampled review |

## 8. Planning template cho từng epic

```yaml
epic_id: EPIC-XXX
objective: ""
requirements: [FR-XXX, NFR-XXX]
architecture_components: []
data_classification: internal
interfaces_changed: []
migrations: []
feature_flags: []
acceptance_tests: []
evaluation_slices: []
security_review: required
observability: []
rollout:
  strategy: canary
  rollback: ""
owners: []
```

## 9. Release policy

- Không release capability RAG mới nếu chưa có golden-set slice tương ứng.
- Không thay embedding/chunking/reranker/prompt mà không tạo index/prompt version mới.
- Không migration phá vỡ backward compatibility trong cùng major version.
- Mọi release production phải canary, có automated rollback signal và human owner.
