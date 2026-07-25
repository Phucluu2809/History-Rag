# System Requirements Specification

## 1. Product objective

Cung cấp một nền tảng chung để các sản phẩm có thể biến dữ liệu riêng thành khả năng tìm kiếm, hỏi đáp có căn cứ, reasoning qua quan hệ, phân tích code và agent tools mà vẫn bảo đảm quyền truy cập, độ chính xác, khả năng truy vết và vận hành production.

## 2. Personas

- **End user:** tìm kiếm, hỏi đáp và khám phá knowledge.
- **Domain expert:** curate nguồn, ontology, feedback và evaluation set.
- **Application developer:** tích hợp API/SDK/MCP.
- **Platform engineer:** vận hành storage, queue, model và observability.
- **Security/compliance:** quản lý classification, access, retention và audit.
- **AI evaluator:** đánh giá retrieval, answer, citation, safety và regressions.
- **AI coding agent:** triển khai task theo tài liệu nguồn chuẩn.

## 3. Functional requirements

### 3.1 Tenancy, projects and access

- **FR-TEN-001:** Hệ thống phải hỗ trợ tenant, project/workspace, corpus và source.
- **FR-TEN-002:** Mọi resource phải có tenant ownership rõ ràng.
- **FR-TEN-003:** Hỗ trợ RBAC; ABAC và document/segment ACL phải có extension point.
- **FR-TEN-004:** Retrieval phải áp dụng authorization predicate trước hoặc trong quá trình truy xuất.
- **FR-TEN-005:** Hỗ trợ service account, end-user identity delegation và audit actor.
- **FR-TEN-006:** Quota theo tenant/project cho storage, ingestion, query, token và tool calls.

### 3.2 Source and ingestion

- **FR-ING-001:** Đăng ký nguồn file, object store, URL/site, repository, database và custom connector.
- **FR-ING-002:** Full, incremental, scheduled và event-triggered sync.
- **FR-ING-003:** Fingerprint nội dung; deduplicate exact và near-duplicate.
- **FR-ING-004:** Virus/malware scan, type validation, size/page/time limit trước parse.
- **FR-ING-005:** Parse text, hierarchy, layout, tables, images, equations, metadata và code.
- **FR-ING-006:** OCR fallback với confidence; lưu parser/OCR version.
- **FR-ING-007:** Giữ canonical source, page/region/line/byte range để citation.
- **FR-ING-008:** Hỗ trợ parent-child segments, document tree và summaries.
- **FR-ING-009:** Tạo lexical, dense, tree, graph và code indexes theo profile.
- **FR-ING-010:** Index build phải staging, validate và atomic publish.
- **FR-ING-011:** Delete/ACL/retention changes phải propagation đến mọi derived store.
- **FR-ING-012:** Job resumable, idempotent, retryable; có dead-letter và replay.
- **FR-ING-013:** Người vận hành xem được status, progress, errors, metrics và lineage.

### 3.3 Retrieval

- **FR-RET-001:** Query normalization, language detection và intent/query-class classification.
- **FR-RET-002:** Metadata/ACL filters không được model tự do sửa hoặc bỏ qua.
- **FR-RET-003:** Hỗ trợ lexical, dense, hierarchical/tree, graph, code, structured và tool retrieval.
- **FR-RET-004:** Router chọn strategy theo policy, confidence, latency và cost budget.
- **FR-RET-005:** Hỗ trợ query decomposition, expansion và multi-query có giới hạn.
- **FR-RET-006:** Parallel retrieval; fusion bằng RRF/weighted scoring; reranking tùy profile.
- **FR-RET-007:** Diversification, duplicate suppression và parent/neighbor expansion.
- **FR-RET-008:** Mọi result phải có provenance, score components, index version và ACL proof reference.
- **FR-RET-009:** Có debug trace chỉ dành cho role được phép.
- **FR-RET-010:** Hỗ trợ retrieval-only endpoint không gọi LLM.

### 3.4 Generation and answer verification

- **FR-GEN-001:** Context builder phải tuân token budget, source diversity và citation mapping.
- **FR-GEN-002:** Prompt và model được version hóa; structured output phải validate schema.
- **FR-GEN-003:** Answer phải phân biệt facts từ nguồn, inference và uncertainty.
- **FR-GEN-004:** Factual claim phải map được đến evidence khi answer mode yêu cầu citation.
- **FR-GEN-005:** Khi evidence không đủ hoặc xung đột, hệ thống phải từ chối/giới hạn kết luận.
- **FR-GEN-006:** Có verifier kiểm tra citation coverage, entailment, unsupported claims và policy.
- **FR-GEN-007:** Hỗ trợ streaming answer cùng incremental citation events.
- **FR-GEN-008:** Hỗ trợ answer formats: text, markdown, JSON schema và domain template.
- **FR-GEN-009:** Hỗ trợ conversation context nhưng không để lịch sử vượt quyền của query hiện tại.

### 3.5 Graph and hierarchical knowledge

- **FR-GRA-001:** Entity/relation/node/edge có stable ID, type, temporal fields và provenance.
- **FR-GRA-002:** Ontology/schema có version; validation trước publish.
- **FR-GRA-003:** Graph traversal có depth/node/time/token budget.
- **FR-GRA-004:** Trả path/evidence explanation cho graph-derived answer.
- **FR-GRA-005:** Tree index giữ hierarchy và cho phép drill-down từ summary đến source section.
- **FR-GRA-006:** Graph/tree là strategy tùy chọn; không bắt buộc cho mọi project.

### 3.6 Code intelligence

- **FR-COD-001:** Index repository theo commit/snapshot và branch policy.
- **FR-COD-002:** Parse AST/symbol/import/call/inheritance/route/config relationships bằng deterministic parser khi có thể.
- **FR-COD-003:** Lưu exact file path và source range cho symbol/edge.
- **FR-COD-004:** Phân biệt outbound context với inbound impact/blast radius.
- **FR-COD-005:** Resolution ambiguity phải trả confidence/candidates, không tạo edge chắc chắn giả.
- **FR-COD-006:** Incremental reindex changed files và reconcile cross-file edges.
- **FR-COD-007:** API/tool cho search, explore, callers/callees, dependencies, impact và source retrieval.
- **FR-COD-008:** Không thực thi code repository theo mặc định.

### 3.7 Agents, tools and MCP

- **FR-AGT-001:** Tool registry dùng typed JSON Schema, permissions, timeout, retry và cost class.
- **FR-AGT-002:** Runtime có maximum steps, wall time, token, money và parallelism.
- **FR-AGT-003:** Read-only tools mặc định; write/destructive tools cần explicit policy/approval.
- **FR-AGT-004:** Tool result bị coi là untrusted input và phải sanitize/label provenance.
- **FR-AGT-005:** Planner, executor và verifier có thể tách; không bắt buộc multi-agent.
- **FR-AGT-006:** MCP là facade mỏng trên service contract; không chứa core business logic.
- **FR-AGT-007:** Mọi tool call có audit actor, arguments hash, result status và trace.

### 3.8 Memory

- **FR-MEM-001:** Hỗ trợ working, session, episodic, semantic và procedural memory.
- **FR-MEM-002:** Memory write phải có policy, provenance, confidence, owner, scope và TTL.
- **FR-MEM-003:** Sensitive memory cần consent hoặc business/legal basis được cấu hình.
- **FR-MEM-004:** Recall áp dụng tenant/user/project scope và ACL.
- **FR-MEM-005:** Forget/delete phải propagation đến indexes, graph, cache và backups theo policy.
- **FR-MEM-006:** Phát hiện duplicate, contradiction và poisoning; trust tier ảnh hưởng recall score.
- **FR-MEM-007:** User/admin xem, sửa hoặc xóa memory khi policy cho phép.

### 3.9 Evaluation and feedback

- **FR-EVA-001:** Quản lý dataset, case, expected evidence, expected answer behavior và slice tags.
- **FR-EVA-002:** Đánh giá retrieval, generation, citation, routing, safety, latency và cost độc lập.
- **FR-EVA-003:** So sánh experiment với baseline và release gate tự động.
- **FR-EVA-004:** Feedback thumbs, correction, missing source và unsafe answer phải lưu với trace.
- **FR-EVA-005:** Không tự động biến feedback thành knowledge/memory production mà không validate.

### 3.10 Administration and operations

- **FR-OPS-001:** Health/readiness/liveness; component dependency status.
- **FR-OPS-002:** Dashboard query/ingestion/index/model/provider quality và cost.
- **FR-OPS-003:** Pause/resume/cancel/retry/replay jobs.
- **FR-OPS-004:** Index/version promote, rollback, archive và delete.
- **FR-OPS-005:** Audit export và incident evidence preservation.
- **FR-OPS-006:** Backup/restore và disaster recovery procedures.

## 4. Non-functional requirements

### 4.1 Availability and reliability

- **NFR-REL-001:** Query API target availability mặc định 99.9%/tháng; project có thể cấu hình cao hơn.
- **NFR-REL-002:** Ingestion là at-least-once nhưng side effects phải idempotent.
- **NFR-REL-003:** Không trả mixed index generation trong một query.
- **NFR-REL-004:** Provider failure phải có timeout, circuit breaker và fallback/degraded mode.

### 4.2 Performance

- **NFR-PER-001:** Retrieval-only p95 ≤ 1.5 s ở standard profile cho corpus mục tiêu.
- **NFR-PER-002:** Time-to-first-token p95 ≤ 3 s khi provider đáp ứng bình thường.
- **NFR-PER-003:** Streaming answer end-to-end p95 được đặt theo model/use case; phải đo theo slice.
- **NFR-PER-004:** Index freshness mục tiêu: event source ≤ 5 phút; batch source theo schedule/SLA.
- **NFR-PER-005:** Code incremental update mục tiêu ≤ 60 s cho change set nhỏ trong local profile.

Các giá trị trên là default design targets, không phải cam kết cho mọi deployment; project phải benchmark và phê duyệt.

### 4.3 Scalability

- **NFR-SCA-001:** Scale query và ingestion độc lập.
- **NFR-SCA-002:** Partition theo tenant/project/corpus và index version.
- **NFR-SCA-003:** Backpressure khi queue/provider/storage quá tải.
- **NFR-SCA-004:** Không giữ state bắt buộc trong API process.

### 4.4 Security and privacy

- **NFR-SEC-001:** Encryption in transit/at rest; secrets qua secret manager.
- **NFR-SEC-002:** Zero cross-tenant access trong automated tests và production controls.
- **NFR-SEC-003:** Prompt injection, malicious document, SSRF, path traversal, archive bomb và unsafe tool use phải có controls.
- **NFR-SEC-004:** PII/secret redaction theo policy; provider routing theo data classification.
- **NFR-SEC-005:** Audit logs tamper-evident theo retention policy.

### 4.5 Maintainability and portability

- **NFR-MNT-001:** Ports/adapters cho model, embedding, storage, parser, retriever, reranker, tool.
- **NFR-MNT-002:** Core domain không import SDK cụ thể của provider.
- **NFR-MNT-003:** Typed contracts, schema migrations và semantic versioning.
- **NFR-MNT-004:** Local deterministic test không cần external LLM.
- **NFR-MNT-005:** Project customization qua config/plugin, không sửa core.

### 4.6 Explainability and traceability

- **NFR-EXP-001:** Mỗi answer có trace ID, prompt/model/index versions và evidence list.
- **NFR-EXP-002:** Mỗi indexed artifact truy ngược được source, parser, transform và job.
- **NFR-EXP-003:** Mọi graph edge/memory có provenance và confidence.

### 4.7 Cost control

- **NFR-CST-001:** Token/tool/storage/compute cost được đo theo tenant/project/query/job.
- **NFR-CST-002:** Budget enforcement trước expensive model/tool call.
- **NFR-CST-003:** Cache không được phá ACL, freshness hoặc privacy.

## 5. Query risk tiers

| Tier | Ví dụ | Behavior bắt buộc |
|---|---|---|
| Low | Knowledge discovery nội bộ | Citation theo cấu hình, lightweight verifier |
| Medium | Hướng dẫn vận hành/quy trình | Citation bắt buộc, contradiction check |
| High | Pháp lý, tài chính, y tế, safety-critical | Authoritative sources, strict refusal, human review policy |
| Action | Gọi tool làm thay đổi hệ thống | Approval/policy, idempotency, audit, rollback |

## 6. Acceptance criteria cấp nền tảng

- Có thể onboard hai project khác domain bằng project profile, không fork core.
- Cùng query contract có thể chạy lexical-only, hybrid, tree, graph hoặc code profile.
- Tất cả result bị giới hạn bởi tenant và ACL.
- Mọi answer có thể truy ngược đến source/version hoặc trả trạng thái thiếu bằng chứng.
- Xóa document/user memory được propagation và chứng minh qua audit/test.
- Thay model/provider không làm thay đổi public API.
- Regression về quality, security, latency hoặc cost bị chặn trước production.

## 7. Out of scope mặc định

- Huấn luyện foundation model từ đầu.
- Autonomous write/action không có approval policy.
- Web crawling không giới hạn hoặc vượt robots/legal policy.
- Thực thi code chưa tin cậy trong ingestion/query process.
- Dùng LLM để thay thế authorization checks hoặc deterministic validations.
