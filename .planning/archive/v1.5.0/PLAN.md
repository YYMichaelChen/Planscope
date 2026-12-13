# Release v1.5.0

## Objective

Ship interruptible scopes and measured recovery improvements together in v1.5.0.

## Acceptance Criteria

- Safe, isolated pause/hotfix/return with rollback and diagnosis across modes.
- Compare bounded recovery and retrieval to v1.3.0; distinguish CLI from host evidence.
- Verify generated distribution, scope lifecycle and release metadata.

## Status

complete

## Current

Phase:
P2

Task:
T-004

## Phases

### P1 Interruptible workflow

Status:
complete

T-001 / T-002: interruptible scope lifecycle and isolation cases implemented.

### P2 Recovery and release

Status:
complete

Tasks:

- [x] T-003 Compare recovery and retrieval; fix demonstrated gaps.
- [x] T-004 Verify package and record acceptance evidence.

## Recent Errors

None.

## Blockers

None.

## Next Action

Archive the verified v1.5.0 release. See SUMMARY.md for host measurement limits.

## Closeout

- [x] Acceptance criteria verified
- [x] Durable findings classified
- [x] Durable project rules promoted to authoritative repository sources where applicable
- [x] Release evidence written to its durable destination where applicable
- [x] Superseded planning copies removed or compressed
- [x] PROJECT.md contains no avoidable duplicate of an authoritative project rule
- [x] ROADMAP.md updated
- [x] SUMMARY.md created
