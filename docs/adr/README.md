# Architecture Decision Records

This directory contains project-level ADRs for VietChronicle. It is distinct
from the universal examples embedded in `specifications/` and in legacy design
documents.

## Status values

| Status | Meaning |
|---|---|
| `Proposed` | Documented option; not authorization to implement the decision. |
| `Accepted` | Approved project decision and part of the source-of-truth hierarchy. |
| `Superseded` | Replaced by a later ADR; retain for history. |
| `Rejected` | Considered and explicitly not selected. |

Only an `Accepted` ADR can resolve an architectural choice. A `Proposed` ADR
is useful for documenting open alternatives and risks, but feature code must
wait for the associated profile/owner decision.

## Index

| ADR | Status | Topic | Decision owner | Decision date | Evidence reference |
|---|---|---|---|---|---|
| [ADR-0001](ADR-0001-document-governance-and-project-profile.md) | Proposed | Documentation hierarchy and project-profile gate | Pending assignment | Pending owner decision | [`D0 decision record`](../D0_DECISION_RECORD.md) |

## Naming and update rule

Use `ADR-NNNN-short-topic.md`. An ADR records context, the decision, rejected
options, consequences, validation and rollback/forward-change considerations.
Update [`PROJECT_PROFILE.md`](../../PROJECT_PROFILE.md) whenever an accepted
ADR changes capability scope or an activation gate.
