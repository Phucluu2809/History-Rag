# API and Integration Contract

## 1. General conventions

- Base path: `/v1`.
- JSON UTF-8; timestamps RFC 3339 UTC.
- Resource IDs opaque UUID/ULID.
- Authentication: OIDC/OAuth2/JWT or service credentials.
- Tenant derived from verified identity plus route/resource; do not trust an arbitrary header alone.
- Mutations support `Idempotency-Key`.
- Every response includes `X-Request-Id`; traces include `trace_id` where allowed.
- Pagination: cursor-based.
- Long operations return job resource.
- Breaking changes require new API major version.

## 2. Standard error model

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Human-readable safe message",
    "request_id": "...",
    "details": [
      {"field": "query", "reason": "required"}
    ],
    "retryable": false
  }
}
```

Do not expose secrets, internal prompts, inaccessible resource existence or stack traces.

## 3. Project and source APIs

### `POST /v1/projects`

Creates project profile.

```json
{
  "name": "Engineering Knowledge",
  "slug": "engineering-knowledge",
  "profile": "code-intelligence",
  "risk_tier": "medium",
  "data_region": "ap-southeast"
}
```

### `POST /v1/projects/{project_id}/sources`

```json
{
  "connector_type": "repository",
  "name": "main-codebase",
  "configuration": {
    "repository_ref": "connector-secret-or-installation-ref",
    "branch_policy": ["main"],
    "include": ["**/*"],
    "exclude": ["vendor/**", "node_modules/**"]
  },
  "classification": "internal",
  "sync_mode": "event"
}
```

Secrets are references; API must not echo secret values.

### `POST /v1/sources/{source_id}:sync`

Returns `202 Accepted` + job.

```json
{
  "mode": "incremental",
  "force_reparse": false,
  "pipeline_profile": null
}
```

### `GET /v1/jobs/{job_id}`

```json
{
  "job_id": "...",
  "type": "source_sync",
  "state": "RUNNING",
  "progress": {"completed": 120, "total": 300},
  "stage": "ENRICHED",
  "started_at": "...",
  "errors": []
}
```

### `POST /v1/jobs/{job_id}:cancel`

Best-effort cancel with safe checkpoints.

## 4. Query APIs

### `POST /v1/query`

Non-streaming cited answer.

Request:

```json
{
  "project_id": "...",
  "query": "Which services call PaymentService.capture and what may break if its signature changes?",
  "corpus_ids": [],
  "filters": {},
  "answer_mode": "cited_answer",
  "options": {
    "conversation_id": null,
    "max_latency_ms": 10000,
    "debug": false
  }
}
```

Response:

```json
{
  "answer": "...",
  "citations": [
    {
      "citation_id": "S1",
      "evidence_id": "...",
      "source": {
        "title": "payment_service.py",
        "locator": {"line_start": 20, "line_end": 44},
        "uri": "rag://evidence/..."
      }
    }
  ],
  "status": "complete",
  "uncertainty": null,
  "trace_id": "...",
  "versions": {
    "retrieval_profile": "hybrid-code@2",
    "prompt": "cited-answer@5",
    "model": "provider/model@version",
    "index_manifest": "..."
  },
  "usage": {
    "latency_ms": 2430,
    "input_tokens": 5400,
    "output_tokens": 620
  }
}
```

### `POST /v1/query:stream`

SSE event types:

```text
request.accepted
retrieval.started
retrieval.completed
answer.delta
citation.added
verification.completed
answer.completed
error
```

`answer.completed` contains final canonical answer; clients must not treat deltas as verified final output.

### `POST /v1/retrieve`

Retrieval-only.

```json
{
  "project_id": "...",
  "query": "refund policy exceptions",
  "strategies": null,
  "top_k": 20,
  "filters": {},
  "include_debug": false
}
```

Response evidence includes snippets, source locators, strategy ranks/scores, active index versions and optional explanation.

### `GET /v1/evidence/{evidence_id}`

Returns only authorized exact source content/range and metadata. Supports content negotiation for extracted image/table.

### `GET /v1/traces/{trace_id}`

Privileged debug endpoint; redacts prompts/content based on role and retention.

## 5. Code APIs

### `POST /v1/code/explore`

```json
{
  "project_id": "...",
  "snapshot_ref": "main",
  "symbol": "PaymentService.capture",
  "include": ["definition", "callers", "callees", "tests", "routes"],
  "depth": 2
}
```

Returns resolved symbol(s), exact source block, graph relationships, paths, confidence and snapshot commit.

### `POST /v1/code/impact`

```json
{
  "project_id": "...",
  "snapshot_ref": "commit-sha",
  "targets": [
    {"symbol": "PaymentService.capture", "change_type": "signature"}
  ],
  "max_depth": 4
}
```

Response separates direct callers, transitive dependents, tests/routes and uncertain edges.

### `POST /v1/code/search`

Supports exact symbol, text, regex if authorized/sandboxed, and semantic query. Response pins snapshot and source ranges.

## 6. Graph APIs

### `POST /v1/graph/trace`

```json
{
  "project_id": "...",
  "from": {"entity": "Customer A"},
  "to": {"entity": "Contract Z"},
  "relationship_types": [],
  "max_depth": 4,
  "valid_at": "2026-07-17T00:00:00Z"
}
```

Returns paths, relation types, confidence and evidence for every edge.

## 7. Memory APIs

### `POST /v1/memory:recall`

Scoped recall with query, memory types, owner scopes and limit.

### `POST /v1/memory:propose`

Creates candidate pending policy/review; not guaranteed durable.

### `POST /v1/memory`

Restricted durable write. Requires consent/policy fields.

```json
{
  "project_id": "...",
  "owner_scope": {"type": "user", "id": "..."},
  "memory_type": "semantic",
  "content": "...",
  "provenance": {"type": "user_statement", "id": "..."},
  "consent_basis": "explicit",
  "ttl_at": null
}
```

### `DELETE /v1/memory/{memory_id}`

Returns deletion job/certificate reference.

## 8. Evaluation APIs

- `POST /v1/evaluation/datasets`
- `POST /v1/evaluation/runs`
- `GET /v1/evaluation/runs/{run_id}`
- `GET /v1/evaluation/runs/{run_id}/report`
- `POST /v1/feedback`

Evaluation runs capture full version matrix and must be reproducible within provider/model constraints.

## 9. Index lifecycle APIs

- `GET /v1/projects/{id}/indexes`
- `POST /v1/projects/{id}/indexes:build`
- `POST /v1/index-generations/{id}:validate`
- `POST /v1/index-generations/{id}:activate`
- `POST /v1/index-generations/{id}:rollback`
- `DELETE /v1/index-generations/{id}`

Activation/rollback are privileged, audited and idempotent.

## 10. Webhooks/events

Events:

- `source.sync.started/completed/failed`
- `document.version.created/deleted`
- `index.generation.ready/activated/failed`
- `evaluation.completed/gate_failed`
- `memory.deleted`
- `security.policy.changed`

Envelope:

```json
{
  "event_id": "...",
  "event_type": "index.generation.activated",
  "event_version": "1.0",
  "occurred_at": "...",
  "tenant_id": "...",
  "resource": {},
  "trace_id": "..."
}
```

Webhook signing, retries, deduplication and replay documented.

## 11. Idempotency

- Required for create/sync/index/action endpoints.
- Scope key by actor + endpoint + project.
- Same key + same request returns original result.
- Same key + different body returns conflict.
- Retain idempotency records for configured window.

## 12. Versioning and compatibility

- API major in path.
- JSON fields additive within major; clients ignore unknown fields.
- Tool schemas and event types semantically versioned.
- Prompt/model/index versions are response metadata, not public API versions.
- Deprecation has notice, telemetry and migration guide.

## 13. SDK requirements

SDK must provide:

- Typed request/response models.
- Retry only for safe/idempotent operations.
- SSE reconnection with event IDs.
- Pagination helpers.
- Trace/request ID exposure.
- No hidden cross-project defaults.
- Secure secret handling.

## 14. API security tests

- IDOR/cross-tenant resource IDs.
- Filter/ACL tampering.
- Oversized query/output schema.
- SSRF connector configs.
- Idempotency replay/conflict.
- SSE authorization after token expiry.
- Debug/trace data leakage.
- Tool argument injection.
