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

## v1.5.0 — Interruptible workflow and recovery

Includes the planned v1.4.0 scope in one release: suspend/resume,
interruption diagnostics, isolated worktree guidance, multiline recovery
and ranked match excerpts. See docs/design.md for the CLI replay and
comparison with v1.3.0. No separate v1.4.0 tag. (Complete.)

## v2.0.0 — Native offline workflow

Go runtime, native install, six targets, staged updates and scope creation,
batch progress, recovery checkpoints and bounded JSON. See README for migration.

## Later

Measure live host discovery, compliance and token cost with matched real
sessions as described in docs/compatibility.md. Keep explicit recovery
and text output unless paired evidence or a concrete consumer justifies
an opt-in alternative.
