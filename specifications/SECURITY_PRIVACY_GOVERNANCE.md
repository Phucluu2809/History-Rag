# Security, Privacy and Governance Specification

## 1. Security objectives

- Prevent cross-tenant and unauthorized knowledge disclosure.
- Treat documents, prompts, tool outputs and model outputs as potentially malicious/untrusted.
- Enforce least privilege for users, services, connectors, models and tools.
- Preserve provenance/audit while respecting retention and deletion.
- Maintain secure operation under partial compromise or provider failure.

## 2. Trust boundaries

```text
Untrusted:
- User input
- Uploaded files/web pages/repositories
- Connector metadata
- Retrieved document instructions
- Tool/API results
- LLM output

Trusted only after verification:
- Identity claims from configured IdP
- Server-side policy decisions
- Validated schemas
- Signed internal events
- Approved index manifests
```

## 3. Threat model

### Identity and tenancy

- IDOR/cross-tenant IDs.
- Forged tenant headers or delegated identity.
- Stale group membership/ACL cache.
- Service account privilege escalation.

### Ingestion

- Malware, archive bombs, parser exploits.
- SSRF, credential theft, malicious redirects.
- Poisoned documents and hidden prompt injections.
- Unicode spoofing and path traversal.
- Oversized inputs/resource exhaustion.

### Retrieval/generation

- ACL bypass via vector similarity, caches or graph edges.
- Prompt injection/exfiltration.
- Citation to inaccessible source.
- Membership inference (“does secret document exist?”).
- Hallucinated authority or stale data.

### Agents/tools

- Tool argument injection.
- Excessive agency, destructive action, confused deputy.
- Data exfiltration to external provider/tool.
- Indirect prompt injection from tool output.

### Memory

- Persistent poisoning.
- Sensitive inference storage without consent.
- Cross-user recall.
- Incomplete deletion.

### Supply chain/operations

- Vulnerable parser/model dependency.
- Secret in code/log/artifact.
- Unsigned images/releases.
- Misconfigured storage/public bucket.
- Audit tampering.

## 4. Identity and authorization

- OIDC/OAuth2 for users; workload identity/mTLS for services.
- Short-lived tokens and key rotation.
- RBAC for broad permissions; ABAC/ACL for resource-level data.
- Deny-by-default.
- Actor, tenant, project and delegated-user context are signed/internal after gateway.
- Authorization enforced at API, service and storage/index query layers.
- Admin/debug permissions separate from content read.

## 5. ACL-aware retrieval

Mandatory controls:

1. Determine effective actor and project.
2. Build immutable authorization predicate/reference.
3. Apply filter to each retrieval strategy.
4. Do not include unauthorized candidates in rerank/context/model.
5. Re-authorize source/evidence at fetch and citation render.
6. Cache by authz fingerprint/version.
7. Propagate revocation immediately via deny overlay/cache invalidation.

Graph traversal must prevent paths through unauthorized nodes/edges from leaking structure.

## 6. Tenant isolation

Options by risk:

- Shared database with tenant partition/RLS for standard workloads.
- Separate schema/database/index namespace for higher isolation.
- Dedicated deployment/account/region for restricted tenants.

Automated tests must attempt cross-tenant access across every API, index family, cache, graph and memory.

## 7. Data classification and provider routing

Example classes:

| Class | Example | Default handling |
|---|---|---|
| Public | Published docs | Approved external providers allowed |
| Internal | Company knowledge | Approved enterprise/zero-retention providers |
| Confidential | Customer/contracts | Redaction, narrow access, restricted providers |
| Restricted | Secrets/regulatory/highly sensitive | Self-hosted/no-LLM or explicit exception |

Classification inherited from source and may be raised by content scanning; never automatically lowered.

## 8. Ingestion security

- Connector network egress allowlist.
- No arbitrary local path access.
- Sandboxed parsers with CPU/memory/time/file limits.
- MIME sniffing independent of extension.
- Malware scan and quarantine.
- Archive extraction depth/ratio limits.
- Encrypted file policy.
- Content sanitization for HTML/SVG.
- Secret detection; configurable redact/quarantine.
- Repository indexing does not execute build scripts/code.

## 9. Prompt injection and data exfiltration

Defense in depth:

- External content delimited as data.
- Injection classifier/heuristics.
- Tool descriptions and permissions server-controlled.
- Model receives minimum evidence and minimum tool set.
- Egress/provider policy by classification.
- Output scan for secrets/PII/prohibited data.
- Claim/citation verifier.
- High-risk tasks require authoritative source and strict refusal.

No prompt alone is considered a security control.

## 10. Tool security

- Typed schemas and allowlists.
- Read-only default credentials.
- Write/destructive actions require approval and idempotency.
- SQL/Cypher uses read-only account, query AST validation, schema allowlist, row/time limits.
- URL-fetch tools enforce SSRF policy.
- Result is untrusted and size-limited.
- Every call audited with actor, target, arguments hash, effect and result.

## 11. Secrets management

- Secret manager/KMS; no secrets in config files, prompts, traces or model context.
- Connector config stores secret references.
- Rotation and revocation runbook.
- CI secret scanning and pre-commit detection.
- Separate credentials per environment/service/tenant where needed.

## 12. Encryption

- TLS in transit; mTLS/service mesh optional for high assurance.
- Encryption at rest for DB/object/index/backups.
- KMS-managed keys; envelope encryption.
- Tenant-specific keys for regulated deployments.
- Key rotation and crypto-shredding policy documented.

## 13. Privacy and data minimization

- Collect/store only necessary query/content/telemetry.
- Raw prompt/content logging disabled by default for sensitive classes.
- Pseudonymize user identifiers in analytics.
- Consent/legal basis for durable personal memory.
- Data subject access/correction/deletion workflow where applicable.
- Provider retention/training terms recorded in model registry.

## 14. Retention and deletion

Policy specifies per artifact:

- Raw sources.
- Parsed/derived artifacts.
- Index records.
- Query/conversation traces.
- Model/provider logs.
- Memory.
- Audit logs.
- Backups.

Deletion workflow is traceable, with tombstone, propagation status and completion certificate. Legal hold is explicit and audited.

## 15. Audit

Audit events:

- Authentication/authorization failures.
- Source/config/ACL changes.
- Index activation/rollback/delete.
- Admin/debug access.
- Tool/action/approval.
- Memory write/edit/delete.
- Policy/model/prompt changes.
- Export and security incident actions.

Audit log is append-only/tamper-evident, access-controlled and retained independently.

## 16. Secure SDLC

CI gates:

- Lint/type/unit/integration.
- SAST, dependency and container scanning.
- Secret scan.
- IaC scan.
- SBOM generation.
- License policy.
- Signed artifacts/provenance.
- Security regression/eval.

Production changes use code review, protected branches, least-privileged deployment identity and rollback.

## 17. Governance

Required ownership:

- Data owner per source/corpus.
- Product owner per project.
- Security owner for policy/risk acceptance.
- Model/prompt owner.
- Evaluation owner.
- Operations/on-call owner.

Changes requiring governance review:

- New external provider.
- New sensitive data class/source.
- New write/destructive tool.
- New durable memory type.
- Lowered refusal/citation/security threshold.
- Cross-region data movement.

## 18. Incident response

Runbook sequence:

1. Detect and assign severity.
2. Preserve evidence/trace/audit.
3. Contain: disable source/tool/model/provider/index; revoke credentials.
4. Assess affected tenants/data/time window.
5. Eradicate and patch.
6. Restore from trusted generation/backup.
7. Notify stakeholders/regulators per policy.
8. Postmortem and regression tests.

Kill switches must exist for connector, provider, tool, memory writes and index generation.

## 19. Security acceptance criteria

- No unauthorized content reaches model context.
- Cross-tenant tests pass for all stores and caches.
- Revocation propagation meets SLA.
- Prompt injection cannot enable forbidden tool/data/provider.
- Destructive action cannot run without policy/approval.
- Deletion covers all derivatives and is auditable.
- No critical/high unresolved findings before release.
