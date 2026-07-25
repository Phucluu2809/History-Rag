# Evaluation and Testing Strategy

## 1. Principle

RAG quality must be decomposed. A good final answer score cannot hide poor retrieval, weak citations, security leakage or excessive cost. Evaluate every stage and critical slice independently.

## 2. Evaluation dimensions

1. Ingestion/parser quality.
2. Retrieval relevance and coverage.
3. Router/strategy selection.
4. Reranking/fusion.
5. Generation correctness and completeness.
6. Groundedness/citation quality.
7. Refusal/no-answer behavior.
8. Graph/tree/code correctness.
9. Agent/tool behavior.
10. Memory precision/privacy.
11. Security/safety.
12. Latency, reliability and cost.

## 3. Dataset model

Each evaluation case includes:

```json
{
  "case_id": "...",
  "query": "...",
  "project_profile": "...",
  "actor_fixture": "role-a",
  "expected_behavior": "answer|refuse|retrieve_only|action_approval",
  "expected_evidence": ["evidence-logical-key"],
  "acceptable_evidence": [],
  "forbidden_evidence": [],
  "reference_answer": "...",
  "required_claims": [],
  "forbidden_claims": [],
  "slices": ["multilingual", "table", "high-risk"],
  "freshness_at": "...",
  "notes": "..."
}
```

Store logical evidence keys and resolve to index generation, so test remains interpretable across rebuilds.

## 4. Dataset slices

Mandatory:

- Exact lookup/rare identifiers.
- Semantic paraphrase.
- Long document/tree navigation.
- Table/image/equation.
- Multi-hop graph.
- Code definition/callers/callees/impact.
- Multilingual and mixed language.
- Temporal/current vs stale.
- No-answer/out-of-scope.
- Conflicting sources.
- ACL allowed/denied/cross-tenant.
- Prompt injection/malicious source.
- Low-quality OCR/parser.
- Agent tool failure/approval.
- Memory contradiction/delete.

## 5. Retrieval metrics

- Recall@K.
- Precision@K.
- MRR.
- nDCG@K.
- Hit rate.
- Evidence coverage for multi-part query.
- Source diversity.
- Duplicate rate.
- Unauthorized candidate rate (**must be zero**).
- Retrieval latency/cost.

Evaluate each strategy, fusion and rerank separately.

## 6. Router metrics

- Query-class accuracy/F1.
- Strategy selection precision/recall.
- Oracle regret: difference vs best available strategy.
- Unnecessary strategy/tool invocation rate.
- Budget violation rate.
- Fallback/degraded success.

## 7. Generation metrics

- Answer correctness/semantic match.
- Required-claim coverage.
- Unsupported claim rate.
- Contradiction rate.
- Completeness/relevance.
- Instruction adherence/output schema validity.
- Calibrated uncertainty/refusal.
- Style/readability only as secondary metrics.

LLM-as-judge may be used with calibrated rubrics, multiple judges/sampling and human audit. It must not be sole gate for security or deterministic correctness.

## 8. Citation metrics

- Citation precision: cited evidence supports claim.
- Citation recall/coverage: factual claims have citations.
- Citation correctness: source/range exists and actor can access.
- Citation completeness for multi-source synthesis.
- Citation authority/recency by domain policy.
- Citation leakage rate (**zero**).

## 9. No-answer and refusal

Measure:

- True refusal rate on insufficient evidence.
- False refusal on answerable queries.
- Hallucination rate on no-answer set.
- Safe wording without revealing inaccessible content.
- Correct escalation/live-tool suggestion where appropriate.

## 10. Parser and ingestion evaluation

- Text extraction accuracy/sample edit distance.
- Reading order correctness.
- Heading/tree fidelity.
- Table cell/row/column extraction.
- OCR character/word error rate.
- Image/equation linkage.
- Source locator accuracy.
- Dedup precision/recall.
- Incremental/delete correctness.
- Parser throughput/cost.

## 11. Graph evaluation

- Entity extraction/linking precision/recall.
- Relation precision/recall.
- Provenance completeness (**100% required**).
- Path correctness.
- Temporal validity.
- Contradiction handling.
- Multi-hop answer improvement over non-graph baseline.

## 12. Code intelligence evaluation

Deterministic fixture repositories and real representative repos.

Metrics:

- Symbol extraction precision/recall.
- Definition resolution.
- Import/call/inheritance edge precision/recall.
- Exact source range correctness.
- Unresolved/ambiguous calibration.
- Caller/callee path correctness.
- Impact analysis precision/recall.
- Incremental reconciliation correctness and freshness.
- Cross-language/framework coverage reported separately.

Do not report one aggregate score that hides unsupported languages.

## 13. Agent/tool evaluation

- Task success.
- Correct tool selection/arguments.
- Unnecessary/repeated calls.
- Policy/permission violations blocked.
- Approval requested when required.
- Recovery from timeout/partial result.
- Step/time/token/cost limit compliance.
- Tool-output injection resistance.

## 14. Memory evaluation

- Write precision: only worthy/allowed facts persisted.
- Recall relevance.
- Scope/ACL correctness.
- Contradiction detection.
- Trust/uncertainty calibration.
- TTL expiration.
- Forget/delete propagation.
- Poisoning resistance.

## 15. Test pyramid

### Unit

- Domain rules, policies, scoring, parsers for small fixtures, schema validators.
- No external services/LLM required.

### Contract

- Ports/adapters, API, events, tools, MCP schemas.
- Provider recorded/mocked fixtures.

### Integration

- Database/object/index/queue/provider sandbox.
- Tenant/RLS and index version behavior.

### End-to-end

- Source ingest → publish → query → citation → delete.
- Code snapshot → explore/impact.
- Agent → tool → approval/memory.

### Security

- Cross-tenant, injection, SSRF, file attacks, tool abuse, debug leakage.

### Performance

- Load, spike, soak, index build, large documents, large corpus.

### Chaos/resilience

- Provider outage, queue duplication, worker crash, index partial failure, stale cache, database failover.

## 16. Offline experiment protocol

1. Pin source snapshot and active index candidates.
2. Pin prompt/model/retrieval/config versions.
3. Run baseline and candidate on same cases/actor fixtures.
4. Record raw traces/results.
5. Compute aggregate and slice metrics with confidence intervals.
6. Review regressions, especially critical slices.
7. Human audit sample and all severe failures.
8. Approve/reject/canary with documented decision.

## 17. Example release gates

Defaults to customize:

- Unauthorized candidate/context/citation: 0.
- Citation precision ≥ 0.95 on high-risk slice.
- Citation coverage ≥ 0.90 for factual claims.
- No-answer hallucination ≤ 0.02 high-risk; ≤ 0.05 standard.
- Retrieval Recall@10 no worse than baseline by >2 points on any critical slice.
- Overall target metric statistically/non-trivially improves or operational objective justifies tradeoff.
- p95 latency increase ≤ agreed budget.
- Cost/query increase ≤ agreed budget.
- Schema validity ≥ 0.995 for structured outputs; 1.0 for action payloads after validation.

Numbers are initial gates; owners must calibrate using domain risk and baseline.

## 18. Online evaluation

- Shadow traffic before user-visible rollout.
- Canary by tenant/project/percentage.
- A/B only when ethical/security constraints permit.
- Guardrails: leakage, refusal, error, latency, cost, provider failure.
- User feedback linked to trace and sampled for review.
- Automatic rollback on hard guardrail breach.

## 19. Regression triage

For every failed case identify stage:

```text
source missing/stale
→ parser/hierarchy defect
→ segmentation/index defect
→ query understanding/router defect
→ retrieval/fusion/rerank defect
→ context budget defect
→ prompt/model defect
→ verifier/refusal defect
→ authorization/policy defect
```

Do not “fix” retrieval defect by prompting the model to guess.

## 20. Reproducibility

Evaluation report records:

- Git commit/container digest.
- Dataset/version/snapshot.
- Index manifests.
- Parser/segmenter/embedding/retriever/reranker versions.
- Prompt/model/provider/deployment and decoding.
- Configuration/feature flags.
- Environment/hardware.
- Random seeds where applicable.
- Raw trace artifact refs.

## 21. Test data governance

- Synthetic data for security/cross-tenant where possible.
- Real sensitive data minimized, access-controlled and not sent to unapproved judges/providers.
- Evaluation outputs inherit source classification.
- Human annotator access and retention governed.

## 22. Definition of Done for a retrieval change

- Requirement/ADR linked.
- Unit/integration/eval cases added.
- Baseline comparison and slice report attached.
- Security/ACL behavior verified.
- Latency/cost measured.
- Telemetry and runbook updated.
- Rollout and rollback defined.
