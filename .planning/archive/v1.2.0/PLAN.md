# Release v1.2.0

## Objective

Context ergonomics and lightweight scope: cut upfront SKILL.md and
session-recovery token cost, add zero-conflict local/task modes for
AGENTS.md-governed repos, and adopt high-value failure-loop resistance
without intrusive hooks, per local
`dev/v1.2.0-context-ergonomics-and-lightweight-scope.md`.

## Acceptance Criteria

- `plan.py brief [--git]` emits a bounded (<=65-line) recovery packet
  collapsing completed phases and omitting archive/full KNOWLEDGE
- `plan.py query <term>` retrieves matching KNOWLEDGE/PROJECT sections
  without full-file reads
- `SKILL.md` is slimmed to <=260 lines with verbose lifecycle detail
  moved to on-demand `references/lifecycle.md`, passing `test_compat.py`
- `plan.py init --local` works cleanly with `plan.py doctor` (0/0)
  without requiring `PROJECT.md` or `ROADMAP.md`
- `plan.py open --task <slug>` and `plan.py close <slug> [--discard]`
  support non-versioned multi-session work under single-active-scope
- `PLAN.md` template supports optional `## Recent Errors` (surfaced in
  `brief`); `SKILL.md` enforces 3-strike mutation and untrusted-content
  isolation; core stays 100% hook-free across all 4 tools
- Full v1.1.2 release workflow remains backward-compatible; pytest
  green and Claude plugin payload rebuilt and in sync

## Status

complete

## Current

Phase:
P4

Task:
T-011

## Phases

### P1 Context Retrieval & Token Compression

Status:
complete

Tasks:

- [x] T-001 Add `plan.py brief [--git]` bounded single-shot recovery packet
- [x] T-002 Add `plan.py query <term> [--scope active|project]` targeted search
- [x] T-003 Slim `SKILL.md` to <=260 lines (148 lines); move deep lifecycle guide to `references/lifecycle.md`

### P2 Lightweight Local & Task-Scoped Mode

Status:
complete

Tasks:

- [x] T-004 Add `plan.py init --local` and local-mode detection in `plan.py doctor`
- [x] T-005 Add `plan.py open --task <slug>` and lightweight `plan.py close <slug> [--discard]`

### P3 Failure-Loop Resistance & Trust Boundary

Status:
complete

Tasks:

- [x] T-006 Add optional `## Recent Errors` to PLAN template + `brief` output + 3-strike rule in SKILL.md
- [x] T-007 Add Untrusted External Content rule to SKILL.md
- [x] T-008 Document zero-hook core & optional boundary-hook gate in `docs/design.md` and `docs/compatibility.md`

### P4 Verification, Plugin Sync & Dogfood Closeout

Status:
complete

Tasks:

- [x] T-009 Add pytest suite (`tests/test_v120.py`, compat/plugin guards) — 99 passed
- [x] T-010 Bump plugin manifest to 1.2.0, rebuild/check plugin payload (`PLUGIN IN SYNC`), update README and compatibility docs
- [x] T-011 Dogfood `brief`/`query`/`doctor` on Planscope and execute semantic + mechanical close

## Recent Errors

None.

## Blockers

None.

## Next Action

T-011 run mechanical `plan.py close v1.2.0`.

## Closeout

- [x] Acceptance criteria verified
- [x] Durable findings classified
- [x] Durable project rules promoted to authoritative repository sources where applicable
- [x] Release evidence written to its durable destination where applicable
- [x] Superseded planning copies removed or compressed
- [x] PROJECT.md contains no avoidable duplicate of an authoritative project rule
- [x] ROADMAP.md updated
- [x] SUMMARY.md created
