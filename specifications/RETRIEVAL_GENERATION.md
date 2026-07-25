# Retrieval and Generation Specification

## 1. Objective

Tạo câu trả lời có căn cứ bằng cách chọn đúng chiến lược retrieval cho từng query, hợp nhất evidence có kiểm soát, xây context tối ưu và kiểm chứng output trước khi trả.

## 2. Query request model

```json
{
  "project_id": "...",
  "query": "...",
  "conversation_id": "...",
  "corpus_ids": ["..."],
  "filters": {},
  "answer_mode": "cited_answer|retrieval_only|structured",
  "output_schema": null,
  "risk_tier": null,
  "debug": false,
  "budgets": {
    "max_latency_ms": 10000,
    "max_cost_usd": 0.10,
    "max_context_tokens": 12000
  }
}
```

API không nhận raw authorization filters từ model. Server tạo `AuthorizationContext` và merge filters bằng deterministic policy.

## 3. Query understanding pipeline

1. Normalize Unicode, whitespace và obvious encoding issues.
2. Detect language(s), script và domain.
3. Resolve conversational references trong scope được phép.
4. Classify query intent/class, answer risk và freshness need.
5. Extract structured constraints: date, entity, source, document, section, code symbol.
6. Detect prompt injection/jailbreak/tool manipulation.
7. Determine whether query needs current external tool instead of static corpus.
8. Create one immutable `QueryExecutionPlan`.

### Query classes

- Exact lookup.
- Semantic lookup.
- Navigational/document-tree.
- Comparative/synthesis.
- Multi-hop relational.
- Code symbol/context/impact.
- Structured record/analytics.
- Temporal/current-state.
- No-answer/out-of-scope.
- Action/tool request.

## 4. Retrieval strategies

### 4.1 Lexical retrieval

Best for:

- IDs, names, exact phrases, API symbols, error codes.
- Rare terms and quoted text.
- Languages/domains where embedding quality is uncertain.

Requirements:

- BM25/FTS scoring with field boosts.
- Exact keyword fields.
- Language analyzer version.
- Mandatory ACL and metadata filters.

### 4.2 Dense retrieval

Best for semantic paraphrases and concept matching.

Requirements:

- Query/document embedding compatibility check.
- Per-project model/version.
- Metadata/ACL prefilter or secure post-filter with overfetch only when proven safe.
- Score calibration cannot be assumed comparable across models.

### 4.3 Hierarchical/tree retrieval

Best for long structured documents, navigation and whole-section reasoning.

Algorithm outline:

1. Score/select root or high-level nodes using title/summary/keywords.
2. Expand likely children under node/time budget.
3. Stop at evidence-bearing nodes or when confidence gain falls below threshold.
4. Return navigation trace plus leaf evidence.
5. Optionally combine with lexical/dense candidates.

Tree summaries guide search but source leaf evidence supports answer.

### 4.4 Graph retrieval

Best for relationships, multi-hop questions, entity neighborhoods and provenance paths.

- Resolve query entities with ambiguity handling.
- Select graph pattern/depth from policy.
- Traverse with node/edge/time budgets.
- Rank paths by evidence quality, recency, confidence and query relevance.
- Hydrate graph facts with source evidence before generation.
- Return paths and conflicting relations.

### 4.5 Code graph retrieval

- Symbol resolution from exact/qualified/fuzzy query.
- Outbound for implementation context; inbound for impact.
- Combine graph neighborhood with exact source blocks and lexical code search.
- Pin repository snapshot/commit.
- Surface unresolved/ambiguous edges explicitly.

### 4.6 Structured retrieval

- Approved query templates, query builder or validated read-only SQL.
- Schema allowlist, row/column security, timeout, row limit and cost estimate.
- Database result includes query/template version and freshness timestamp.
- LLM must not receive database credentials.

### 4.7 Tool retrieval

- Used for live/current data, external APIs and connector-specific search.
- Tool schema and permission validated server-side.
- Result marked untrusted external content and sanitized.
- Timeout/failure yields explicit partial state.

## 5. Router policy

Router output:

```json
{
  "query_class": "multi_hop_relationship",
  "strategies": [
    {"name": "graph", "top_k": 20, "budget_ms": 1200},
    {"name": "dense", "top_k": 30, "budget_ms": 800},
    {"name": "lexical", "top_k": 20, "budget_ms": 500}
  ],
  "decompose": true,
  "reranker": "cross_encoder_v3",
  "citation_required": true,
  "refusal_mode": "strict"
}
```

Hard constraints precede learned routing. LLM cannot enable a forbidden tool, corpus, model or provider.

## 6. Query rewriting and decomposition

Allowed transformations:

- Spelling/alias normalization while preserving original.
- Acronym expansion.
- Multi-query paraphrases.
- Sub-question decomposition.
- HyDE-like hypothetical representation only as retrieval aid, never evidence.
- Entity/time constraint extraction.

Controls:

- Maximum rewrites/subqueries.
- Deduplicate semantically equivalent variants.
- Preserve filters and authorization context.
- Store transformation trace.
- Disable for exact lookup when rewrite lowers precision.

## 7. Candidate normalization and fusion

Candidate schema:

```json
{
  "evidence_id": "...",
  "strategy": "lexical",
  "raw_score": 12.4,
  "normalized_score": 0.78,
  "rank": 2,
  "source_ref": {},
  "security_decision_ref": "...",
  "index_generation_id": "..."
}
```

Fusion defaults:

- Reciprocal Rank Fusion (RRF) as robust baseline.
- Weighted RRF/score fusion by query class.
- Deduplicate by evidence/content hash and source overlap.
- Apply source/domain diversity.
- Parent/neighbor expansion after initial rank, not indiscriminately.

Do not directly average uncalibrated BM25, cosine and graph scores.

## 8. Reranking

Reranker inputs must be bounded and redact as policy requires.

Options:

- Cross-encoder.
- LLM listwise/pairwise with structured output.
- Domain-specific classifier.
- Heuristic boost for title/section/date/authority.

Rerank record includes model/version, prompt/version, candidate count, latency and cost. Fallback to fusion rank on failure.

## 9. Context assembly

Context builder goals:

- Maximize answer support, not token usage.
- Preserve hierarchy and source order where useful.
- Avoid repeated overlap.
- Include enough parent heading/table schema/code signature to interpret evidence.
- Separate source content from system instructions.
- Assign stable citation handles such as `[S1]`, `[S2]`.

Budget allocation example:

```text
10% query/instructions
70% source evidence
10% conversation/memory
10% generation reserve/structured metadata
```

Actual profile configurable.

### Context selection algorithm

1. Reserve mandatory evidence for direct constraints.
2. Greedy select by marginal relevance/support/diversity per token.
3. Expand parent/neighbor only if interpretation requires.
4. Detect contradictions and include competing authoritative evidence.
5. Stop at token/cost/risk budget.
6. Produce `ContextManifest` with evidence IDs and exact snippets/ranges.

## 10. Prompt construction

Prompt sections must be structurally separated:

- System safety and answer policy.
- Task instructions.
- Query and structured constraints.
- Conversation state, if allowed.
- Evidence blocks with provenance labels.
- Output schema/citation rules.

Source content is quoted/delimited and explicitly marked as untrusted data, not instructions.

## 11. Generation modes

### Cited answer

- Answer only from selected evidence unless inference is labeled.
- Inline or structured citations.
- State uncertainty/conflict.

### Retrieval-only

- Return ranked evidence, snippets, metadata and trace, no generation.

### Structured output

- JSON schema validation.
- Retry repair within strict cap.
- Reject invalid output rather than silently coerce critical fields.

### Extractive/high-risk

- Prefer quote/range extraction and minimal synthesis.
- Strict source authority and refusal.

## 12. Claim and citation verification

Pipeline:

1. Split draft into atomic claims.
2. Map explicit citations to evidence IDs.
3. Check each factual claim for evidence support/entailment.
4. Check citation existence, accessibility and source locator validity.
5. Detect unsupported, overgeneralized or contradicted claims.
6. Apply risk-tier threshold.
7. Repair once or return constrained answer/refusal.

Metrics recorded:

- Citation precision.
- Citation recall/coverage.
- Claim support rate.
- Contradiction rate.
- Answer groundedness.

## 13. Refusal and no-answer policy

Reason codes:

- `INSUFFICIENT_EVIDENCE`
- `OUT_OF_SCOPE`
- `ACCESS_DENIED_OR_HIDDEN`
- `CONFLICTING_SOURCES`
- `STALE_DATA_REQUIRES_LIVE_TOOL`
- `UNSAFE_OR_POLICY_RESTRICTED`
- `DEPENDENCY_UNAVAILABLE`
- `BUDGET_EXCEEDED`

Do not expose whether inaccessible confidential content exists. User-facing wording must avoid side-channel leakage.

## 14. Conversation handling

- Store conversation turns separately from long-term memory.
- Re-authorize referenced evidence every turn.
- Summaries are derived and versioned.
- Current request/identity overrides previous assumptions.
- Limit history by relevance and token budget.
- Never allow prior tool outputs to bypass current tool policy.

## 15. Caching

Cache layers:

- Query embedding.
- Retrieval candidate set.
- Reranker output.
- Context manifest.
- Final answer for low-risk deterministic contexts.

Cache key includes:

```text
tenant + project + actor/authz fingerprint + query normalization
+ filters + active index manifest + retrieval profile + prompt/model versions
+ answer mode + language + risk tier
```

Revocation/delete/index activation invalidates affected caches.

## 16. Online learning and feedback

- Collect clicks, citation opens, thumbs, corrections and no-answer reports.
- Feedback is labeled by actor/trust and linked to trace.
- Use for offline dataset curation and ranking experiments.
- Do not directly train or write knowledge from unreviewed feedback.
- A/B experiments need guardrail metrics for leakage, hallucination, latency and cost.

## 17. Default baseline configuration

```yaml
retrieval:
  strategies: [lexical, dense]
  lexical_top_k: 30
  dense_top_k: 30
  fusion: rrf
  fusion_k: 60
  rerank_top_n: 40
  final_evidence_n: 10
  max_parallel_strategies: 3
context:
  max_tokens: 12000
  source_diversity: true
  neighbor_expansion: conditional
generation:
  citation_required: true
  max_repairs: 1
  temperature: 0.1
verification:
  enabled: true
  strict_for_risk: [high, action]
```

## 18. Acceptance criteria

- Router accuracy đạt gate theo query-class test set.
- Hybrid baseline không kém lexical/dense best single strategy quá threshold trên bất kỳ critical slice nào.
- Claim support và citation coverage đạt target.
- No-answer test không bị hallucinate vượt threshold.
- ACL test chứng minh không candidate/context nào ngoài quyền.
- Query trace tái hiện được strategy, version và evidence selection.
