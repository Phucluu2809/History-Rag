# Instructions for AI Coding Agents

## 1. Mission

Implement and maintain this platform faithfully to the approved requirements, architecture, security controls and evaluation gates. Do not optimize for producing code quickly at the expense of correctness, traceability or operability.

## 1.1 Project-profile gate

This repository may use the blueprint for only a subset of its capabilities.
Before changing product code, read `README.md`, then
`../PROJECT_PROFILE.md`, and identify the capability status and applicable
requirement IDs.

- `Enabled`: implementation may proceed when the task has acceptance criteria.
- `Deferred` or `Disabled`: do not implement it unless the profile is changed.
- `Pending decision` or a profile with status `Draft`: do not infer a product
  decision. Limit work to documentation/safe investigation or ask the project
  owner.

The absence of a profile never authorizes implementing the whole blueprint.

## 2. Required reading order

Before changing code:

1. `README.md` — apply the blueprint's document-class and source-of-truth rules.
2. `../PROJECT_PROFILE.md` — verify scope and pending decisions.
3. `REQUIREMENTS.md` — find only the applicable requirement IDs.
4. `ARCHITECTURE.md` and relevant specialist spec.
5. `SECURITY_PRIVACY_GOVERNANCE.md` and `EVALUATION_TESTING.md` as applicable.
6. `ADR.md` when present and `../docs/adr/`.
7. `PLAN.md` or the project's delivery plan for sequencing.
8. Existing code/tests/contracts/migrations.

## 3. Source-of-truth rules

- Do not invent requirements absent from docs/task.
- Do not implement a requirement that the project profile marks `Deferred`,
  `Disabled` or `Pending decision`.
- Do not silently resolve a real architectural conflict; create/propose ADR.
- Security/legal constraints override convenience.
- Public contracts and accepted ADRs override implementation shortcuts.
- Existing code is not automatically correct when it conflicts with approved docs.

## 4. Task workflow

1. Restate task internally as requirement IDs and acceptance criteria.
2. Inspect affected modules, contracts, migrations, tests and telemetry.
3. Identify security/tenant/data impacts.
4. Produce smallest coherent design consistent with extension points.
5. Implement domain logic first, adapter second, interface last.
6. Add tests before/with behavior.
7. Run relevant unit/integration/contract/evaluation/security checks.
8. Update docs/ADR/config/runbook/traceability.
9. Report files changed, decisions, tests, risks and unresolved items.

## 5. Mandatory constraints

- Never bypass tenant/ACL checks, including in tests/debug tools.
- Never put secrets in code/config/logs/prompts/fixtures.
- Never send classified data to a provider not allowed by policy.
- Never let LLM output directly authorize action or execute arbitrary SQL/Cypher.
- Never create active index records in place; use generation lifecycle.
- Never create graph edge/memory without provenance.
- Never add unbounded agent loops/retries.
- Never make cache keys omit tenant/authz/index/config versions.
- Never execute untrusted repository/document code during ingestion.
- Never expose raw stack/prompt/inaccessible resource existence in public errors.

## 6. Module dependency rules

Allowed direction:

```text
interfaces/apps
  → application
    → domain

infrastructure/adapters
  → application ports + domain contracts
```

Domain must not import:

- Web frameworks.
- ORM/provider SDK.
- LangChain/LlamaIndex/agent framework.
- Database clients.
- Cloud vendor libraries.

Cross-module access uses public contracts/application services, not another module's tables.

## 7. Coding standards

- Strong typing and explicit schemas.
- Small pure functions for policies/scoring/transformations.
- Dependency injection through ports.
- Explicit timeouts, cancellation and bounded retries for I/O.
- Idempotency for mutations/jobs.
- Structured errors with stable codes.
- UTC timestamps and injectable clock.
- Deterministic IDs/hashes where specified.
- No silent catch-all; classify and preserve diagnostics safely.

## 8. Database and migration rules

- Tenant ID and indexes on scoped tables.
- Expand/contract backward-compatible migrations.
- No destructive migration in same release as dependent code switch.
- Immutable version records; new content creates new version.
- Backfill resumable/idempotent and observable.
- Include rollback/forward-fix strategy.

## 9. Retrieval implementation rules

Every retriever returns the common evidence/result contract:

- Evidence/source refs.
- Tenant/ACL decision reference.
- Index generation.
- Strategy/raw/normalized scores and rank.
- Provenance and source locator.
- Timing/status.

Do not average incomparable scores without documented calibration/fusion. Preserve original query and rewrite trace.

## 10. Model/prompt rules

- Use model gateway and prompt registry.
- Pin prompt/model policy versions.
- Validate structured output.
- Mark retrieved/tool content as untrusted.
- Add evaluation cases for behavior changes.
- Do not hard-code provider/model names in domain/application logic.

## 11. Tests required by change type

| Change | Minimum tests |
|---|---|
| Domain rule | Unit + property/edge cases |
| Adapter | Contract + integration |
| API/tool/event | Schema/contract + authz/error/idempotency |
| Ingestion/parser | Fixtures + lineage + retry/delete |
| Retrieval/rerank | Offline eval + ACL + latency |
| Prompt/model | Eval slices + injection + schema + cost |
| Graph/code | Deterministic fixtures + provenance + ambiguity |
| Memory | consent/scope/TTL/contradiction/delete |
| Deployment/migration | staging migration/rollback/health |

Do not replace deterministic assertions with LLM judge when exact correctness is testable.

## 12. Documentation updates

Update in same change when applicable:

- Requirement IDs/acceptance criteria.
- Architecture diagrams/tree/component contracts.
- Data schema/API/event/tool schema.
- Configuration/defaults.
- ADR.
- Security/threat model.
- Evaluation dataset/gates.
- Observability/dashboard/runbook.
- Traceability matrix.

## 13. Completion report template

```markdown
## Implemented
- Requirement IDs:
- Components/files:
- Behavior:

## Decisions
- ADRs used/added:
- Tradeoffs:

## Validation
- Tests run and results:
- Evaluation delta:
- Security checks:
- Performance/cost:

## Operations
- Migration/rollout/rollback:
- Telemetry/runbook:

## Remaining risks
- ...
```

## 14. Stop/escalate conditions

Do not guess when:

- Requested behavior conflicts with accepted security/ADR.
- Data model migration can cause loss and no rollback/backup exists.
- Authorization semantics are undefined.
- Provider/data residency legality is unknown.
- Destructive tool behavior lacks approval/idempotency.

In these cases, produce the safest partial implementation/design and a clearly scoped ADR/risk item; do not weaken controls.
