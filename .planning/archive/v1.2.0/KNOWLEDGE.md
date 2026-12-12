# Release Knowledge

## F-001

Title:
Workspace repos already govern durable truth in AGENTS.md + tracked docs

Scope:
project

Related:
P2 / T-004 / T-005

Finding:
Post-v1.1.2 usage in `TrainingFeedback` (and `Exercises@home`, `stock-discipline-tracker`)
shows tracked `AGENTS.md` + `docs/development-plan.md` + `docs/history/` already own
durable rules and evidence, explicitly forbidding a second roadmap and gitignoring `.planning/`.

Source:
Workspace review across `E:/Github` (2026-12-12)

Promotion target:
docs/design.md (§51)

Status:
promoted

Impact:
Delivered via `init --local`, `open --task <slug>`, and `close --discard`.

## F-002

Title:
Single-shot mechanical handover snapshots outperform multi-file agent reads

Scope:
release

Related:
P1 / T-001 / T-002 / T-003

Finding:
A single bounded CLI snapshot (`plan.py brief`) plus targeted search (`plan.py query`)
and progressive disclosure (`SKILL.md` 148 lines + `references/lifecycle.md`) cuts
both upfront skill token cost and multi-file recovery reads.

Source:
`stock-discipline-tracker/SKILL.md` and `Planscope` v1.2.0 dogfooding

Promotion target:
docs/design.md (§51)

Status:
promoted

Impact:
Delivered via `plan.py brief`, `plan.py query`, and `SKILL.md` slimming.

## F-003

Title:
planning-with-files token wins vs. UX failure modes

Scope:
project

Related:
P1 / P3 / T-006 / T-007 / T-008

Finding:
Adopted fast bounded recovery (`brief`), 3-strike error memory (`Recent Errors`),
slug task isolation (`--task`), and untrusted external content separation; rejected
always-on `PreToolUse`/`UserPromptSubmit` hooks, blocking `Stop` hooks, 2-action
write churn, repo-root clutter, and SKILL bloat.

Source:
`Exercises@home/AGENTS.md` + `OthmanAdi/planning-with-files` v3 review (2026-12-12)

Promotion target:
docs/compatibility.md (Hook policy)

Status:
promoted

Impact:
Documented as Planscope's zero-hook core policy and v1.3+ evaluation gate.
