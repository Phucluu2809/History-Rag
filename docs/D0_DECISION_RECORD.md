# D0 Decision Record â€” VietChronicle

| Field | Value |
|---|---|
| Status | **Proposed â€” incomplete values do not authorize product code** |
| Governing profile | [`PROJECT_PROFILE.md`](../PROJECT_PROFILE.md) |
| Governing plan | [`IMPLEMENTATION_PLAN_D0_R1.md`](IMPLEMENTATION_PLAN_D0_R1.md), section 4 |
| Record date | 2026-07-18 (document preparation date; not an approval date) |
| Decision date | Per decision; all pending owner input |
| Scope owner | See role register; pending assignment |
| Reviewer/evaluation owner | See role register; pending assignment |

## Purpose

This record captures the human decisions required by D0. It is a template and
does not approve the corpus, activate a capability, or promote an ADR/profile
status by itself. Every completed decision needs a stable approver identity,
date and evidence reference.

## Role register

One person may hold several roles, but a stable identity, assignment date and
evidence reference must be recorded before D0 is accepted.

| Role | Stable identity | Assignment date | Evidence reference |
|---|---|---|---|
| Project sponsor/owner | Pending owner input | Pending | Pending |
| Scope/product owner | Pending owner input | Pending | Pending |
| Reviewer/evaluation owner | Pending owner input | Pending | Pending |
| Data owner | Pending owner input | Pending | Pending |
| Security/data owner | Pending owner input | Pending | Pending |
| Authorized rights reviewer, if distinct | Pending owner input | Pending | Pending |

## Required owner decisions

Every row below remains `Pending owner decision` until its required approver
has filled a stable identity, decision date and evidence reference. An observed
technical value is not an approval.

| Decision | Status | Observed/proposed value - not approval | Required approver role | Approver identity | Decision date | Evidence reference |
|---|---|---|---|---|---|---|
| Scope/product owner | Pending owner decision | Pending | Project sponsor/owner | Pending | Pending | Role-assignment record pending |
| Reviewer/evaluation owner | Pending owner decision | Pending | Scope/product owner | Pending | Pending | Role-assignment record pending |
| Corpus key | Pending owner decision | Pending stable local corpus label | Data owner | Pending | Pending | Corpus-decision record pending |
| Canonical source bundle | Pending owner decision | Path `data/raw/documents/Dai-viet-su-ki-toan-thu.pdf`; filename `Dai-viet-su-ki-toan-thu.pdf`; SHA-256 `46EB5712A40AB0A0A8D1801486FAEF987DB8A7D366320BA0C22BB5EBE286C4E2`; `7,101,379` bytes; `2,546` pages. All values are observations only; see `OBS-PDF-001`. | Data owner | Pending | Pending | `OBS-PDF-001` plus signed source/edition approval pending |
| Edition, publisher and source details | Pending owner decision | Pending | Data owner / authorized rights reviewer | Pending | Pending | Rights/edition evidence pending |
| Permission to use, retain and redistribute the corpus | Pending owner decision | Pending | Data owner / authorized rights reviewer | Pending | Pending | Rights/permission evidence pending |
| Data classification and D0-R1 no-egress rule | Pending owner decision | Proposed rule: no corpus content leaves the approved local machine/provider boundary throughout D0-R1. | Security/data owner | Pending | Pending | Classification/security decision pending |
| Access boundary | Pending owner decision | Proposed: trusted local single operator; no network exposure, multi-user service or authentication claim. | Scope/product owner + security/data owner | Pending | Pending | Access-boundary decision pending |
| Release scope | Pending owner decision | Proposed: local development only; no production release or public endpoint. | Scope/product owner | Pending | Pending | Release-scope decision pending |
| Additional sources in first slice | Pending owner decision | Pending: explicitly allow or disallow. | Scope/product owner | Pending | Pending | Scope decision pending |
| Raw-PDF retention/distribution | Pending owner decision | Pending: commit/ignore rule, retention window and redistribution rule. | Data owner + scope/product owner | Pending | Pending | Retention decision pending |
| Source-manifest retention/distribution | Pending owner decision | Pending: commit/ignore rule, retention window and redistribution rule. | Data owner + scope/product owner | Pending | Pending | Retention decision pending |
| Content-addressed source-snapshot retention/distribution | Pending owner decision | Pending: commit/ignore rule, retention window and redistribution rule. | Data owner + scope/product owner | Pending | Pending | Retention decision pending |
| Generated artifacts/reports retention/distribution | Pending owner decision | Pending: commit/ignore rule, retention window and redistribution rule. | Data owner + scope/product owner | Pending | Pending | Retention decision pending |
| Failed-attempt retention/distribution | Pending owner decision | Pending: diagnostic retention window, commit/ignore rule and redistribution rule. | Data owner + scope/product owner | Pending | Pending | Retention decision pending |
| Rebuildable R1-index retention/distribution | Pending owner decision | Pending: commit/ignore rule, retention window and redistribution rule. | Data owner + scope/product owner | Pending | Pending | Retention decision pending |
| R1 interface wording | Pending owner decision | Proposed: internal Python library/evaluation runner only; public CLI/API/UI remains a separate pending decision. | Scope/product owner | Pending | Pending | Scope decision pending |

## Read-only source-observation evidence

### `OBS-PDF-001`

- Measured on 2026-07-18 with PowerShell SHA-256/byte inspection and PyPDF2
  3.0.1; this is an observation only, not a source, edition or rights approval.
- PDF header observed: `%PDF-1.4`; the file is a regular, non-symlink file,
  reports `2,546` pages and is not encrypted according to PyPDF2 3.0.1.
- Independent PDF-structure checks found a `%%EOF` trailer, a page-tree count
  of `2,546` and `2,546` page leaves; the SHA-256 remained unchanged after
  read-only inspection.
- The file is not filesystem read-only. Raw-source immutability is therefore a
  required D0-R1 policy/control, not a technical protection already proved by
  this observation.
- PDF metadata observed: title `Đại Việt Sử Ký Toàn Thư`; producer
  `calibre 2.54.0`. This metadata is **not** edition, provenance or rights
  evidence.
- The raw PDF is currently Git-tracked and not ignored. Its permission to be
  committed, retained or redistributed remains an owner decision.

## D0 acceptance checklist

- [ ] Every required decision above has an approver identity, date and evidence reference.
- [ ] `PROJECT_PROFILE.md` has been updated with the accepted owner values and
      status `Accepted`.
- [ ] ADR-0001 and its index entry have been changed to `Accepted` with the
      same stable decision reference.
- [ ] The D0/F0 traceability baseline has been reviewed and pinned with the
      accepted governance revision.
- [ ] The accepted revision has been committed or otherwise immutably pinned.

Until all boxes are checked, D0 remains open and only documentation,
investigation and non-destructive assessment are allowed.
