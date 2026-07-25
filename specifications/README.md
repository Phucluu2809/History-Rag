# Universal RAG & AI Knowledge Platform Blueprint

**Phiên bản:** 1.0  
**Ngày:** 2026-07-17  
**Mục tiêu:** Bộ tài liệu nguồn chuẩn để con người hoặc AI coding agent có thể thiết kế, xây dựng, kiểm thử, triển khai và vận hành một nền tảng RAG/Agent/Knowledge Intelligence dùng lại cho nhiều dự án.

## 0. Loại tài liệu và quy tắc áp dụng

Đây là một **reference architecture blueprint**: tập hợp pattern, contract và
acceptance gate cho nhiều loại nền tảng RAG/AI knowledge. Nó **không** là đặc
tả triển khai mặc định cho mọi repository dùng nó.

Mỗi dự án phải có một `PROJECT_PROFILE.md` ở repository root trước khi bắt đầu
code sản phẩm. Profile chọn rõ requirement/capability nào là `Enabled`,
`Deferred`, `Disabled` hoặc `Pending decision`, tối thiểu cho các nhóm sau:

- nguồn dữ liệu và connector;
- taxonomy/ontology và representation dữ liệu;
- retrieval, prompt/model và policy trả lời;
- tenancy, ACL, data classification và residency;
- evaluation/quality gate;
- API, UI và deployment target.

Quy tắc cho AI/coder:

1. Đọc README này, rồi đọc `../PROJECT_PROFILE.md`.
2. Chỉ đọc và triển khai requirement được profile đánh dấu là áp dụng cho task.
3. Không tự động bật toàn bộ ingestion, graph, code intelligence, agent,
   memory, multi-tenant hay production operations.
4. Nếu profile chưa tồn tại, đang ở trạng thái `Draft`, hoặc còn quyết định
   `Pending decision` ảnh hưởng task, chỉ làm công việc tài liệu/an toàn hoặc yêu cầu
   chủ dự án chốt quyết định.

## 1. Phạm vi

Blueprint này bao quát các bài toán:

- RAG cho tài liệu văn bản, PDF, Office, HTML, hình ảnh, bảng biểu, công thức và nội dung đa phương thức.
- Hybrid retrieval: lexical, vector, hierarchical/tree, graph, metadata, SQL và tool retrieval.
- Agentic RAG có router, planner, verifier và giới hạn vòng lặp.
- Knowledge graph, GraphRAG và relationship tracing.
- Code intelligence: AST, symbol graph, call graph, dependency graph, impact analysis và codebase memory.
- Long-term memory cho agent với consent, provenance, TTL và quyền xóa.
- Multi-tenant, ACL-aware retrieval, audit, observability, evaluation và production operations.
- Chạy cloud, self-hosted hoặc local-first bằng cùng một tập hợp interface.

Blueprint **không** khóa vào một model, vector database, graph database, framework agent hoặc nhà cung cấp cloud cụ thể.

## 2. Tư tưởng thiết kế cốt lõi

Hệ thống được thiết kế như một **retrieval strategy platform**, không phải một pipeline “chunk → embedding → vector search” cố định. Mỗi truy vấn được phân loại rồi định tuyến đến một hoặc nhiều chiến lược truy xuất phù hợp:

1. **Lexical retrieval** cho mã định danh, thuật ngữ hiếm và exact match.
2. **Dense retrieval** cho truy vấn ngữ nghĩa.
3. **Hierarchical/tree retrieval** cho tài liệu dài có cấu trúc.
4. **Graph retrieval** cho quan hệ nhiều bước, thực thể và provenance.
5. **Code graph retrieval** cho symbol, call flow, dependency và blast radius.
6. **Structured retrieval** cho SQL, metadata filters và business records.
7. **Tool retrieval** cho dữ liệu sống từ API hoặc connector.

Kết quả được hợp nhất, rerank, xây context có trích dẫn, sinh câu trả lời, kiểm chứng claim và trả về cùng trace.

## 3. Bộ file nguồn chuẩn

| File | Vai trò | Khi nào phải cập nhật | Có trong repo? |
|---|---|---|---|
| `PLAN.md` | Kế hoạch triển khai, milestone, dependency, Definition of Done | Khi scope, timeline hoặc sequencing đổi | Có |
| `REQUIREMENTS.md` | Yêu cầu chức năng, phi chức năng, acceptance criteria | Khi sản phẩm hoặc SLA đổi | Có |
| `ARCHITECTURE.md` | Kiến trúc tổng thể, cây thư mục, component, luồng và deployment | Khi boundary/component/technology đổi | Có |
| `DATA_MODEL.md` | Canonical schema, entity, index, versioning và lineage | Khi dữ liệu hoặc storage contract đổi | Có |
| `INGESTION_PIPELINE.md` | Quy trình nhận, parse, enrich, index và publish | Khi thêm source/parser/index | Có |
| `RETRIEVAL_GENERATION.md` | Query understanding, routing, fusion, generation, citation | Khi retrieval policy/model đổi | Có |
| `AGENT_MEMORY_MCP.md` | Agent runtime, memory, tools và MCP contract | Khi thêm agent/tool/memory behavior | Có |
| `API_SPEC.md` | REST/streaming/webhook contract, error model, idempotency | Khi public interface đổi | Có |
| `PROMPT_MODEL_POLICY.md` | Prompt registry, model routing, structured output, fallback | Khi prompt/model/provider đổi | Chưa — tạo khi profile bật capability |
| `SECURITY_PRIVACY_GOVERNANCE.md` | Threat model, ACL, tenant isolation, retention, audit | Khi risk/compliance/control đổi | Có |
| `EVALUATION_TESTING.md` | Dataset, metrics, test pyramid, release gates | Khi quality target hoặc evaluator đổi | Có |
| `OBSERVABILITY_SRE.md` | Telemetry, SLI/SLO, alert, capacity, incident | Khi vận hành hoặc SLO đổi | Chưa — tạo khi profile bật capability |
| `DEPLOYMENT_RUNBOOK.md` | Môi trường, migration, deploy, rollback, DR, operations | Khi topology/release procedure đổi | Chưa — tạo khi profile bật capability |
| `CONFIGURATION.md` | Typed config, profiles, feature flags, secrets | Khi thêm config hoặc default đổi | Chưa — tạo khi profile bật capability |
| `ADR.md` | Architectural Decision Records | Mỗi quyết định kiến trúc đáng kể | Chưa — project ADRs hiện ở `../docs/adr/` |
| `AGENTS.md` | Luật làm việc cho AI coding agent | Khi workflow/repository convention đổi | Có |
| `SOURCE_REVIEW.md` | Phân tích các repo tham khảo và cách hấp thụ pattern | Khi thêm/bỏ nguồn tham khảo | Có |
| `TRACEABILITY_MATRIX.md` | Mapping requirement → design → code → test → telemetry | Mỗi release | Có |

## 4. Thứ tự đọc bắt buộc

AI/coder phải đọc theo thứ tự:

1. `README.md` này — xác định document class và quy tắc áp dụng.
2. `../PROJECT_PROFILE.md` — xác định capability và requirement áp dụng.
3. `REQUIREMENTS.md`, `ARCHITECTURE.md`, `DATA_MODEL.md` trong phạm vi profile.
4. `SECURITY_PRIVACY_GOVERNANCE.md` và `EVALUATION_TESTING.md` cho dữ liệu/rủi
   ro được profile chọn.
5. File chuyên môn liên quan đến task và capability đang bật.
6. ADR được profile hoặc task tham chiếu.
7. `AGENTS.md`.
8. `PLAN.md` hoặc delivery plan cụ thể của dự án.

Không được bắt đầu code chỉ từ `PLAN.md`. `PLAN.md` mô tả trình tự công việc; `REQUIREMENTS.md` và `ARCHITECTURE.md` mới là nguồn quyết định hệ thống phải làm gì và được phép làm như thế nào.

Không phải mọi file chuyên môn đều cần đọc cho mọi task: profile quyết định
file nào áp dụng. Ví dụ một project text-only local không được coi là đã yêu
cầu code intelligence, memory hay multi-tenant chỉ vì blueprint có mô tả chúng.

## 5. Source-of-truth hierarchy

Khi tài liệu mâu thuẫn, áp dụng thứ tự ưu tiên:

1. Yêu cầu pháp lý, bảo mật và data handling đã phê duyệt.
2. `PROJECT_PROFILE.md` đã được chấp thuận, trong đó xác định requirement nào
   của blueprint áp dụng cho project.
3. `REQUIREMENTS.md` và acceptance criteria áp dụng.
4. ADR có trạng thái `Accepted` mới nhất.
5. `ARCHITECTURE.md`, `DATA_MODEL.md`, API contract áp dụng.
6. `PLAN.md` hoặc delivery plan cụ thể.
7. Comment, issue, prompt tạm thời và code chưa merge.

Bất kỳ sai khác giữa code và tài liệu phải được xử lý bằng một trong hai cách: sửa code hoặc cập nhật tài liệu và ADR. Không được để “tribal knowledge” ngoài repo.

## 6. Hồ sơ triển khai khuyến nghị

### Local profile

- Một API process, một worker process.
- PostgreSQL + pgvector hoặc SQLite cho metadata/local graph.
- Object storage local.
- FTS tích hợp.
- Model local hoặc API provider.

### Standard production profile

- API/query service tách ingestion workers.
- PostgreSQL source-of-truth.
- S3-compatible object store.
- Vector engine: pgvector hoặc Qdrant.
- Lexical engine: PostgreSQL FTS hoặc OpenSearch.
- Graph engine: PostgreSQL/Kuzu trước; Neo4j khi cần scale/query chuyên sâu.
- Redis cho cache, rate limit và ephemeral state.
- Queue/event bus cho job.
- OpenTelemetry cho traces, metrics và logs.

### Large-scale profile

- Independent control plane và data plane.
- Partition theo tenant/project/corpus.
- Dedicated retrieval services theo strategy.
- Event-driven indexing, index build staging và atomic alias switch.
- Multi-region object storage; active-passive hoặc active-active query plane tùy SLO.

## 7. Definition of Ready cho một task

Một task chỉ sẵn sàng triển khai khi có:

- Requirement ID và acceptance criteria.
- Tenant/data classification bị ảnh hưởng.
- Architectural component và interface liên quan.
- Migration/backward compatibility impact.
- Test plan và observability plan.
- Rollback strategy.
- Owner và reviewer.

## 8. Definition of Done cấp hệ thống

Một capability chỉ được coi là hoàn thành khi:

- Code, schema và tài liệu đồng bộ.
- Unit, integration, contract, security và evaluation tests đạt gate.
- Trả lời có citation/provenance khi policy yêu cầu.
- ACL được áp dụng trước hoặc trong retrieval, không lọc muộn sau generation.
- Telemetry có trace ID xuyên suốt.
- Failure mode, retry, timeout và idempotency đã kiểm thử.
- Migration có rollback hoặc forward-fix rõ ràng.
- Runbook và dashboard được cập nhật.

## 9. Quy tắc mở rộng sang dự án khác

Mỗi dự án mới chỉ nên tạo **project profile** gồm:

- Nguồn dữ liệu và connector.
- Taxonomy/ontology.
- Retrieval policy.
- Prompt/model policy.
- ACL/data residency.
- Evaluation dataset và quality gates.
- UI/API integration.

Không fork core platform trừ khi có ADR. Tất cả đặc thù dự án phải đi qua adapter, plugin, configuration hoặc extension point có version.

## 10. Tình trạng bộ tài liệu trong repository này

Blueprint liệt kê một số tài liệu chuyên môn chưa có trong repository hiện tại:

- `PROMPT_MODEL_POLICY.md`
- `OBSERVABILITY_SRE.md`
- `DEPLOYMENT_RUNBOOK.md`
- `CONFIGURATION.md`
- `ADR.md`

Không tạo chúng chỉ để đủ tên file. Khi một project profile bật capability mà
một tài liệu còn thiếu điều khiển, hãy tạo tài liệu đó trước khi code capability.
Nếu capability không áp dụng, profile phải ghi rõ là `Disabled` hoặc `Deferred`.
