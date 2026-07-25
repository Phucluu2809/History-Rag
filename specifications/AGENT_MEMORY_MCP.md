# Agent Runtime, Memory and MCP Specification

## 1. Architectural stance

Agent là một orchestration mode có giới hạn trên nền retrieval/tool services, không phải một hệ thống quyền lực riêng. Multi-agent chỉ dùng khi task có boundary/ownership rõ ràng; một bounded orchestrator thường dễ kiểm soát hơn.

MCP là interface integration mỏng. Business logic, authorization, budgets, audit và validation vẫn nằm trong platform services.

## 2. Agent execution model

```mermaid
flowchart LR
  R[User Request] --> P[Policy + Task Classifier]
  P --> PL[Planner]
  PL --> EX[Executor]
  EX --> T[Typed Tools]
  T --> EX
  EX --> V[Verifier]
  V -->|complete| A[Answer/Action Result]
  V -->|revise within budget| PL
  V -->|unsafe/insufficient| F[Refusal / Human Approval]
```

### State

```json
{
  "run_id": "...",
  "objective": "...",
  "actor": {},
  "policy_snapshot_id": "...",
  "plan": [],
  "steps_used": 2,
  "budgets": {
    "max_steps": 8,
    "deadline_ms": 30000,
    "max_tokens": 30000,
    "max_cost_usd": 0.50,
    "max_parallel_tools": 3
  },
  "artifacts": [],
  "tool_results": [],
  "approval_state": "not_required"
}
```

## 3. Hard runtime limits

- Maximum steps/iterations.
- Absolute deadline và per-tool timeout.
- Token/cost/tool-call budgets.
- Parallelism cap.
- Recursion/sub-agent depth cap.
- Tool allowlist per actor/project/task.
- Maximum result size và sanitization.
- Circuit breaker and cancel propagation.

High-risk/action task fail closed when verifier/approval unavailable.

## 4. Planner requirements

- Output structured plan schema.
- Each step states purpose, tool, required inputs, expected output and stop condition.
- Cannot invent tool names or modify policy.
- Must reuse existing evidence/results before repeat calls.
- Plans are advisory; executor revalidates every step.

## 5. Tool registry

Tool definition:

```json
{
  "name": "knowledge_search",
  "version": "1.0.0",
  "description": "Search authorized project knowledge",
  "input_schema": {},
  "output_schema": {},
  "effect": "read",
  "risk": "low",
  "required_permissions": ["knowledge:read"],
  "timeout_ms": 5000,
  "max_result_bytes": 200000,
  "idempotent": true,
  "audit": true
}
```

Effect classes:

- `read`: no external mutation.
- `write`: reversible mutation.
- `destructive`: delete/irreversible/high impact.
- `external_communication`: send email/message/publish.
- `financial_or_privileged`: special approval.

Executor validates schema, permission, budget, approval and idempotency before invocation.

## 6. Recommended platform tools

### Knowledge

- `knowledge_search`: retrieve evidence only.
- `knowledge_answer`: cited answer through query pipeline.
- `get_source`: fetch exact authorized source range.
- `trace_relationship`: graph path + provenance.
- `list_sources`: authorized source inventory.
- `ingestion_status`: read job/index status.

### Code intelligence

- `code_explore`: aggregate symbol definition, source, callers, callees, imports, tests and related symbols.
- `code_search`: exact/semantic symbol/text search.
- `code_impact`: inbound blast radius with paths/confidence.
- `get_code_source`: exact source block at pinned snapshot.

Expose `code_explore` as default high-leverage tool để giảm tool-selection overhead; giữ specialized tools cho clients cần control.

### Memory

- `memory_recall`: scoped authorized recall.
- `memory_propose`: propose memory candidate, no immediate durable write.
- `memory_write`: disabled by default; policy/consent required.
- `memory_forget`: delete/supersede authorized memory.
- `memory_list`: user/admin transparency.

### Evaluation/admin

- `submit_feedback`.
- `run_evaluation` restricted.
- `get_trace` restricted.

## 7. Tool result handling

Tool outputs:

- Are untrusted data.
- Carry provenance, freshness, classification and truncation indicators.
- Cannot inject new system instructions.
- Are size-limited and optionally summarized, retaining raw artifact ref.
- Must distinguish success, partial, empty, denied, timeout and error.

## 8. Human approval

Approval request contains:

- Intended action and target.
- Exact parameters or diff.
- Side effects and reversibility.
- Data leaving the system/provider.
- Estimated cost.
- Expiration and idempotency key.

After approval, executor revalidates current state; stale approval cannot authorize changed parameters.

## 9. Memory taxonomy

### Working memory

Ephemeral state inside a run. Never persisted beyond run unless explicitly promoted.

### Session memory

Conversation-scoped context with short TTL.

### Episodic memory

Events/interactions: what happened, when, outcome, provenance.

### Semantic memory

Durable facts/preferences/domain knowledge. Requires higher confidence/consent and contradiction management.

### Procedural memory

Approved workflow or tool-use pattern. Versioned and reviewed; not arbitrary hidden prompt adaptation.

## 10. Memory write workflow

```mermaid
flowchart LR
  I[Candidate Information] --> C[Classify: type/sensitivity/scope]
  C --> P[Policy + Consent Check]
  P --> D[Deduplicate / Contradiction Check]
  D --> V[Validate Provenance / Confidence]
  V -->|approved| W[Write Base Memory]
  W --> X[Index / Graph Derivatives]
  P -->|not allowed| N[Do Not Persist]
  D -->|conflict| R[Disputed / Review]
```

### Write rules

- Default deny for inferred sensitive personal data.
- User-stated fact != universally verified fact; trust tier reflects this.
- Do not persist secrets, credentials, access tokens or transient one-time values.
- Store minimum necessary content.
- TTL by memory type.
- Repeated mention is not automatic consent.
- Project/team memory requires ownership and ACL.

## 11. Memory recall scoring

```text
score = relevance
      × scope_match
      × trust_weight
      × freshness_decay
      × validity
      × access_allowed
      × contradiction_penalty
```

Recall result includes provenance and trust tier. Low-confidence/inferred memory must be framed as tentative.

## 12. Contradiction and consolidation

- Detect exact/semantic duplicates.
- Keep temporal versions when both can be true at different times.
- Mark disputed facts; do not overwrite silently.
- Consolidation creates a new derived summary linked to originals.
- Human/user correction supersedes but preserves audit history where policy allows.

## 13. Forgetting and deletion

`memory_forget` performs:

1. Authorize owner/admin/legal action.
2. Tombstone base memory immediately.
3. Remove from recall candidates/cache.
4. Delete vector/graph/summary derivatives.
5. Propagate to backups per retention schedule.
6. Emit deletion audit/certificate.

## 14. Memory poisoning defenses

- Trust tiers and source allowlist.
- Prompt-injection scan before promotion.
- No durable write directly from tool/web content without validation.
- Rate limits and anomaly detection.
- Contradiction checks against trusted source.
- Separate untrusted observations from verified facts.
- Provenance always visible to verifier.

## 15. MCP server design

### Principles

- Stateless protocol adapter where possible.
- Uses the same service/API contracts as REST.
- Resolves client identity to platform actor; never trusts caller-supplied tenant alone.
- Advertises only tools/resources permitted for the actor/project.
- Validates inputs and budgets before forwarding.
- Emits trace/audit IDs.

### Suggested MCP surface

```text
Tools:
  knowledge_search
  knowledge_answer
  get_source
  trace_relationship
  code_explore
  code_impact
  memory_recall
  memory_propose
  submit_feedback

Resources:
  rag://projects/{project_id}/sources/{source_id}
  rag://evidence/{evidence_id}
  rag://code/{snapshot_id}/symbols/{symbol_id}
  rag://traces/{trace_id}           # privileged

Prompts (optional):
  project_research
  code_change_analysis
  cited_summary
```

Avoid dozens of micro-tools with overlapping descriptions; they increase agent selection errors.

## 16. Agent evaluation

Metrics:

- Task success and correctness.
- Tool selection precision/recall.
- Unnecessary tool calls.
- Step count, latency, cost.
- Policy violation attempts blocked.
- Approval correctness.
- Evidence/citation support.
- Memory write precision and deletion correctness.
- Recovery from tool failure.

Tests include malicious tool output, hidden prompt injection, stale approval, cross-tenant tool arguments, recursive planning and budget exhaustion.

## 17. Acceptance criteria

- Every tool call is authorized, typed, budgeted and audited.
- Agent cannot bypass query ACL or provider data policy.
- Write/destructive/external actions require configured approval.
- No unbounded agent loop.
- Durable memory is transparent, scoped, versioned and forgettable.
- MCP and REST produce equivalent policy decisions for equivalent actors.
