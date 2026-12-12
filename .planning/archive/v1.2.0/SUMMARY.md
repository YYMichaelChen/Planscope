# Release v1.2.0 Summary

**Type:** Minor (context ergonomics & lightweight scope)
**Spec:** local `dev/v1.2.0-context-ergonomics-and-lightweight-scope.md`

## Objective

Reduce upfront `SKILL.md` and session-recovery token cost, add zero-conflict
local and task-scoped modes for `AGENTS.md`-governed repositories, and adopt
high-value failure-loop resistance without adding intrusive hooks.

## Delivered

### P1 — Context Retrieval & Token Compression

- Added `plan.py brief [--git]`: bounded (<=65-line) single-shot recovery
  packet that collapses completed phases and surfaces only active phase tasks,
  blockers, next action, active `Recent Errors`, critical constraints, and
  optional compact git status/log.
- Added `plan.py query <term> [--scope active|project|all]`: targeted section
  retrieval across active `KNOWLEDGE.md` and `PROJECT.md` without full reads.
- Slimmed `SKILL.md` from 426 lines to 148 lines (65% reduction), moving deep
  lifecycle/promotion walkthroughs to on-demand `references/lifecycle.md`.

### P2 — Lightweight Local & Task-Scoped Mode

- Added `plan.py init --local`: creates `INDEX.md` (marking `Project` and
  `Roadmap` as `[external]`), `releases/`, and `archive/` without forcing
  `PROJECT.md` or `ROADMAP.md`; `plan.py doctor` validates local mode cleanly
  and `_render_index` preserves `[external]` markers across open/close.
- Added `plan.py open --task <slug>` and `plan.py close <slug> [--discard]`:
  non-versioned multi-session task lifecycle with a 3-item task closeout
  checklist (no `SUMMARY.md` required), preserving single-active-scope
  enforcement and allowing clean local teardown via `--discard`.

### P3 — Failure-Loop Resistance & Trust Boundary

- Added optional `## Recent Errors` section to `templates/PLAN.md` (surfaced
  in `brief`) and the 3-Strike Error Rule in `SKILL.md`.
- Added explicit Untrusted External Content isolation rule in `SKILL.md`.
- Documented the zero-hook core policy and five hard gates for any future
  opt-in boundary-hook evaluation in `docs/design.md` (§51) and
  `docs/compatibility.md`.

### P4 — Verification & Distribution

- Added `tests/test_v120.py` + compactness/zero-hook/reference sync guards in
  `tests/test_compat.py` and `tests/test_plugin.py`; full suite: **99 passed**.
- Bumped `spwf/__init__.py` and `plugins/planscope/.claude-plugin/plugin.json`
  to `1.2.0`; rebuilt plugin payload (`PLUGIN IN SYNC`).

## Important Decisions

- Core remains 100% hook-free across Claude Code, Codex CLI, opencode, and
  Kimi Code; `plan.py brief [--git]` replaces always-on per-edit/per-turn
  re-injection hooks.
- Local mode uses plain Markdown `[external]` markers in `INDEX.md` — no
  `state.json` or hidden config files.

## Promoted Knowledge

- Local/task mode & single-shot snapshot rationale -> `docs/design.md` (§51)
- Progressive-disclosure layout & zero-hook policy -> `docs/compatibility.md`
- CLI usage & repo layout -> `README.md`

## Known Limitations

- `plan.py brief` and `plan.py query` rely on explicit agent invocation
  (no automatic `SessionStart`/`PreCompact` hook yet; deferred to Later).

## Follow-Up Candidates

- Observe real usage in `TrainingFeedback` (`init --local` + `open --task`)
  before deciding whether an optional, opt-in pure-Python `SessionStart` /
  `PreCompact` adapter is ever warranted.
