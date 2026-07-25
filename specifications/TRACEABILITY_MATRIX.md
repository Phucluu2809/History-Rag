# Requirements Traceability Matrix

This matrix is a universal starting template. A project must first select its
applicable rows in `../PROJECT_PROFILE.md`; rows for `Deferred` or `Disabled`
capabilities are not implementation debt for that project. Replace `TBD` with
concrete code paths, test IDs, dashboards and release evidence only as selected
capabilities progress.

## VietChronicle D0/F0 planned baseline

This is a **project-specific proposed overlay**, not a change to the universal
requirement set below. It records only the exact selected facets that will be
considered at F0. It does not authorize code while
[`PROJECT_PROFILE.md`](../PROJECT_PROFILE.md) remains `Draft`; replace
"planned" entries with actual evidence only after the applicable gate is
accepted.

| Exact selected facet | Architecture/design | Planned module | Planned verification | Planned gate evidence |
|---|---|---|---|---|
| `PR-ING-001` / `FR-ING-003` fingerprint-and-canonical-manifest facet only | ADR-0003 source identity/document-version contract | F0 source manifest and document-ID helper | Deterministic ID and source-hash validation | F0-0/F0-2 decision and manifest record |
| `PR-MNT-001` / `NFR-MNT-003`, `NFR-MNT-004`, `NFR-EXP-002` local typed/versioned lineage facet only | Versioned source-manifest contract; later local artifact contract | F0 schema/test harness only | Offline deterministic schema and provenance checks | F0-1 locked-test evidence |
| `PR-SEC-001` local path/type/size/no-egress facet only | Local-source safety boundary | F0 local configuration/safety contract | Configuration and no-egress boundary review | F0-1 configuration record |
| `PR-EVA-001` / `FR-EVA-001..002` versioned pilot and deterministic baseline facet only | Pilot-fixture/evaluation contract, deferred to C0 | F0 test harness preparation only | Offline baseline-test readiness | F0-1 test-harness evidence |

| Requirement(s) | Architecture/design | Planned module | Verification | Telemetry/operation |
|---|---|---|---|---|
| FR-TEN-001..006 | Control plane, ACL model | `domain/tenants`, `application/policies` | Tenant CRUD, RLS, cross-tenant security tests | Authz deny, quota, tenant usage dashboards |
| FR-ING-001..013 | Ingestion state machine, index lifecycle | `ingestion/*`, `application/workflows` | Parser fixtures, idempotency, retry, delete, publish E2E | Freshness, stage failure, queue, publish metrics |
| FR-RET-001..010 | Query router and strategy platform | `retrieval/*` | Retrieval eval, router test, ACL candidate test | Strategy latency/rank/count/debug trace |
| FR-GEN-001..009 | Context/generator/verifier | `generation/*` | Citation/claim/no-answer/schema tests | Model usage, claim support, refusal metrics |
| FR-GRA-001..006 | Tree/graph stores and retrieval | `retrieval/tree`, `retrieval/graph`, `ingestion/graph_extraction` | Entity/relation/path/tree benchmarks | Graph size, path latency, provenance completeness |
| FR-COD-001..008 | Snapshot AST/symbol graph | `retrieval/code`, code extractor adapter | Fixture repos, resolution/impact/incremental tests | Index lag, unresolved ratio, tool latency |
| FR-AGT-001..007 | Bounded agent + tool registry + MCP | `agents/*`, `apps/mcp_server` | Tool policy, injection, budget, approval tests | Steps/tool calls/approval/budget metrics |
| FR-MEM-001..007 | Memory service and lifecycle | `memory/*` | Scope/consent/TTL/contradiction/delete tests | Writes/rejects/recalls/deletes/poison alerts |
| FR-EVA-001..005 | Evaluation registry/runners | `evaluation/*` | Reproducibility, baseline/gate tests | Eval run/gate dashboards |
| FR-OPS-001..006 | Operations/control APIs | `apps/api`, `infrastructure/telemetry`, scripts | Health, backup/restore, rollback, chaos | SLO/alerts/runbooks |
| NFR-REL-* | Durable jobs, atomic generation, fallbacks | workflows, manifest, provider gateway | Failure/chaos/idempotency tests | Availability/error budget/breaker |
| NFR-PER-* | Parallel retrieval, streaming, incremental | query and ingestion planes | Load/soak/benchmark | p95/p99/TTFT/freshness |
| NFR-SCA-* | Stateless API, queue/partition/backpressure | deployment/infra | Scale and overload tests | capacity/queue age/autoscaling |
| NFR-SEC-* | Security specification | policy/security adapters | SAST, dependency, cross-tenant, injection, SSRF | security dashboard/audit/incidents |
| NFR-MNT-* | Ports/adapters, typed contracts | packages/domain/application/infrastructure | Architecture dependency/contract tests | build/deploy compatibility |
| NFR-EXP-* | Versioned lineage/traces | data model, telemetry | Trace reconstruction tests | trace/evidence/version queryability |
| NFR-CST-* | Budget/model gateway/cost attribution | provider gateway, policy | Budget/fallback/cache tests | cost/query/job/tenant alerts |

## Change checklist

For every PR/release:

```text
[ ] Requirement IDs linked
[ ] Architecture/ADR impact reviewed
[ ] Data/API/event/tool schema impact recorded
[ ] Security/privacy impact reviewed
[ ] Tests/evaluation cases linked
[ ] Telemetry/dashboard/alert linked
[ ] Migration/rollout/rollback linked
[ ] Documentation updated
[ ] Release evidence attached
```

## Coverage rules

- Every `MUST` requirement has at least one deterministic or evaluation test.
- Every SLO has an SLI, metric query, alert and runbook.
- Every public API/tool/event has contract test.
- Every security invariant has adversarial test.
- Every behavior-affecting version appears in query/job trace.
- Every production incident yields at least one new regression test or documented reason not to.
