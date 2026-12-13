# Product Roadmap

## v1.0

Core skill: SKILL.md, templates, helper CLI, four-tool compatibility,
install script, test suite. (Complete.)

## v1.1

Public GitHub release and verified four-tool install. (Complete —
v1.0 published; marketplace manifest done via v1.1.0 T-302; remaining
three-tool verification moved to Later.)

## v1.1.0

Lifecycle/context/distribution hardening: coherent release activation
and clearing, single-active-release invariant, strict phase statuses,
`plan sync`, expanded doctor, collision-safe LOG rotation, unified
project install, patch versions. (Complete — tagged v1.1.0.)

## v1.1.1

Distribution and validation patch: proper Claude plugin root with
manifest, mechanically generated plugin payload from the canonical
skill, distribution drift detection, close gates for missing PLAN.md
and zero-phase plans, full PLAN -> INDEX projection drift detection.
(Complete — tagged v1.1.1.)

## v1.1.2

Governance boundary hardening: Project Authority Boundary and
Recoverability Rule as core invariants, routing-first PROJECT.md with
Authority Map, destination-classified semantic close, PLAN closeout
checklist enforced by `plan close`, structural closeout validation in
`plan doctor`. (Complete — tagged v1.1.2.)

## v1.2.0

Context ergonomics & lightweight scope: single-shot bounded recovery
(`plan brief [--git]`), targeted knowledge search (`plan query`),
`SKILL.md` slimmed to 148 lines via on-demand `references/lifecycle.md`,
zero-conflict local mode (`init --local`), task-scoped lifecycle
(`open --task <slug>` + `close --discard`), compact `Recent Errors`
(3-strike anti-loop), untrusted external content isolation, and explicit
zero-hook core policy. (Complete.)

## v1.3.0

Bounded recovery and ranked, paginated query, read-only drift warnings,
local Git advice and progress-based retry guidance. (Complete.)

## Later

Evaluate after v1.2.0 daily use (especially in `TrainingFeedback` and
other `AGENTS.md`-governed repos): whether optional, opt-in, pure-Python,
non-blocking boundary hooks (`SessionStart` / `PreCompact` calling
`plan brief` only — never `PreToolUse` or blocking `Stop`) add net value;
fresh-install verification in Codex CLI, opencode and Kimi Code.
