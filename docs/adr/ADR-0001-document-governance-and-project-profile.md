# ADR-0001: Documentation governance and project-profile gate

| Field | Value |
|---|---|
| Status | **Proposed** |
| Date | 2026-07-18 |
| Decision owner | Pending assignment |
| Decision date | Pending owner decision |
| Evidence reference | [`D0 decision record`](../D0_DECISION_RECORD.md) -- pending owner approval |
| Supersedes | None |
| Related profile | [`PROJECT_PROFILE.md`](../../PROJECT_PROFILE.md) |

## Context

`specifications/` is a universal RAG/AI knowledge-platform blueprint. The
repository also contains historical VietChronicle design and roadmap documents,
while the implementation is still largely a scaffold. Treating every blueprint
capability as mandatory would over-scope the project. Treating the legacy
documents or existing code as an implicit scope decision would make unresolved
choices (tenant/ACL, model provider, parser strategy and interface) invisible.

Some older documentation paths are intentionally being retired from the
working tree. This ADR must not restore, move or silently treat those files as
authoritative.

## Proposed decision

Use a root-level `PROJECT_PROFILE.md` as the binding scope selector for
VietChronicle. It chooses applicable blueprint requirements and controls
capability activation. The proposed project reading and conflict order is:

1. Approved legal, license, security and data-handling constraints.
2. An accepted `PROJECT_PROFILE.md`.
3. Applicable blueprint requirements and acceptance criteria.
4. Accepted ADRs in this directory.
5. The current D0-to-R1 implementation plan for the selected delivery slice.
   While it remains proposed, it governs documentation/review only as stated
   in the plan itself.
6. Applicable project-specific design/data/API documents.
7. Project roadmap, agent guidance, prompts, configuration and code.

While the profile is `Draft`, **no product-feature implementation is
authorized, including for a capability row labelled `Enabled`**. Documentation,
safe investigation, non-destructive foundation assessment and preparation of a
proposed ADR remain allowed.

An ADR is required before a significant architecture, storage, parser/provider,
tenancy or persistent-data-model decision is implemented. Routine tests, bug
fixes and documentation edits that remain within an accepted contract do not
need a new ADR.

The historical system design and master plan remain valuable domain references,
but rank below the current D0-to-R1 plan and cannot activate a capability that
the accepted profile has not selected.

## Consequences

### Positive

- Prevents accidental implementation of the entire generic platform.
- Makes project-specific scope, risk and acceptance gates reviewable.
- Preserves legacy historical design intent without granting it unintended
  precedence.
- Gives agents a deterministic stop condition when a product choice is absent.

### Costs and risks

- A profile and ADR approval step precedes feature coding.
- A capability expansion requires profile/traceability updates.
- Existing embedded legacy ADRs are references only until represented here with
  an explicit project status.

## Alternatives considered

1. **Implement the universal blueprint directly.** Rejected: it ignores the
   declared profile mechanism and over-builds the historical project.
2. **Let the legacy system design always override the blueprint.** Rejected:
   it does not resolve unapproved current product/security choices.
3. **Use code as the effective scope.** Rejected: the repository is scaffolded
   and current code contains conflicting parser assumptions.

## Validation and next action

Acceptance requires a project owner to complete the linked
[`D0 decision record`](../D0_DECISION_RECORD.md), set the profile status to
`Accepted` and resolve decisions that block the first implementation gate. At
that point, update this ADR to `Accepted` or replace it with an accepted
governance ADR, recording decision owner, date and stable evidence reference.
