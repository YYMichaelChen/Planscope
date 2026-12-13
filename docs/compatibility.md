# Tool Compatibility Matrix

The canonical skill lives at `.agents/skills/planscope/SKILL.md`.
This document records the skill-loading rules of each supported tool and the
constraints the canonical source must satisfy. `tests/test_compat.py`
enforces the mechanical parts of this contract.

## Discovery paths

| Tool | Project-level | Global | Notes |
|---|---|---|---|
| Claude Code | `.claude/skills/<name>/SKILL.md` | `~/.claude/skills/<name>/SKILL.md` | Does **not** scan `.agents/skills/` — `install.py` mirrors the skill there |
| Codex CLI | `.agents/skills/<name>/SKILL.md` (scanned upward to repo root) | `~/.agents/skills/<name>/SKILL.md` | Symlinks supported; optional `agents/openai.yaml` for UI metadata |
| opencode | `.opencode/skills/`, `.claude/skills/`, `.agents/skills/` | `~/.config/opencode/skills/`, `~/.claude/skills/`, `~/.agents/skills/` | Walks up from cwd to git worktree root |
| Kimi Code | `.kimi-code/skills/`, `.agents/skills/` | `~/.kimi-code/skills/`, `~/.agents/skills/` | Priority: Project > User > Extra (`extra_skill_dirs`) > Built-in |
| Oh My Pi | `.omp/skills/` | `~/.omp/agent/skills/` | Native provider; shared `.agents/skills/` also supported |

`python install.py --project <path>` installs the shared `.agents/skills/`
copy and both `.claude/skills/` and `.omp/skills/` mirrors. `--check --project`
checks all three, so older installs need one update. The installer skips
its own canonical source in the Planscope checkout.

## Oh My Pi: native skills

`--project-omp [path]` installs only `.omp/skills/planscope/`. OMP scans
ancestor projects up to the repository or home boundary. `--global-omp`
targets `~/.omp/agent/skills/planscope/`; pass the **agent directory** from
`omp config path` (or `omp --profile work config path`) for a relocated or
named profile. Neither target edits OMP settings or installs an extension.

The native provider takes precedence over `.claude` and `.agents` copies.
Identical copies collapse; differing versions can appear under extra names.
Use `omp skill list --json` in the target project to inspect the selected
path. If absent, check `skills.enabled`, `skills.enablePiProject` or
`skills.enablePiUser` and any skill filters. See OMP's `omp://skills.md`
and `omp://config-usage.md` for discovery rules.

## Claude Code: two distribution paths

Both paths deliver the same canonical Planscope skill — they differ only
in packaging:

1. **Direct skill path** — `install.py` copies the canonical source to
   `.claude/skills/planscope/`. Claude Code discovers
   `.claude/skills/<name>/SKILL.md` directly.
2. **Plugin path** (v1.1.1) — `.claude-plugin/marketplace.json` points at
   `./plugins/planscope`, a conventional Claude plugin root containing
   `.claude-plugin/plugin.json` and `skills/planscope/SKILL.md`. The
   payload under `plugins/planscope/skills/planscope/` is generated from
   the canonical source by `install.py --build-plugin` and must stay
   byte-identical to it; `install.py --check-plugin` reports
   `PLUGIN IN SYNC` or `PLUGIN DRIFTED` and is part of the release gate.

The plugin path exists specifically for Claude marketplace/plugin
consumption; ordinary project installs continue to use the direct skill
path and are unchanged.

### Verified with (T-314)

As of v1.1.1, validated with the official Claude Code CLI (v2.1.283):

```
claude plugin validate ./plugins/planscope     # plugin manifest + components
claude plugin validate .                       # marketplace manifest
```

Both pass (`Validation passed`). Re-run these commands after changing
`plugin.json` or `marketplace.json`.

## Frontmatter rules

| Field | Claude Code | Codex CLI | opencode | Kimi Code | Oh My Pi (native) |
|---|---|---|---|---|---|
| `name` | required | required | required; must match directory name; regex `^[a-z0-9]+(-[a-z0-9]+)*$` | required (case-insensitive) | defaults to directory name; no path separators |
| `description` | required | required | required; ≤ 1024 chars | required | required |
| `license` | ignored | ignored | optional | ignored | metadata |
| `compatibility` | ignored | ignored | optional | ignored | metadata |
| `metadata` | ignored | ignored | optional (string map) | ignored | metadata |
| `allowed-tools` | optional | ignored | ignored | optional | metadata |
| `type` / `disableModelInvocation` / `arguments` | ignored | ignored | ignored | optional | `disableModelInvocation` hides from model catalog |

One superset frontmatter serves all supported hosts.

## Portability rules for the canonical source

1. `name: planscope` — lowercase-hyphen, matches the directory name.
2. `description` stays under 1024 characters (opencode hard limit).
3. No tool-specific placeholders in the body (`${KIMI_SKILL_DIR}`,
   `$ARGUMENTS`, ...). Scripts are referenced as
   `python <directory containing SKILL.md>/scripts/plan.py <command>`.
4. Scripts use Python 3 standard library only, invoked via `python`
   (not `./plan`), so they work on Windows and Unix alike.
5. Filenames are exact-case: `SKILL.md`, on-demand references in
   `references/`, templates in `templates/`, scripts in `scripts/`.
6. `SKILL.md` stays compact (<=260 lines) via progressive disclosure so
   upfront token load remains small across hosts; deep lifecycle
   walkthroughs live in `references/lifecycle.md`.

## v1.5.0 verification scope

At v1.5.0, `tests/test_installed_recovery.py` started with fresh project copies and
executed the helper from both then-supported paths through local initialization,
interruption, recovery and task close. This verifies the installed files,
not host discovery or model behavior. Claude Code, Codex CLI, opencode and
Kimi Code were unavailable on the release runner; no current host versions,
implicit triggers, token usage or end-to-end compliance were measured.

To compare hosts, pin the host, model, prompt and project snapshot. Start a
fresh session and repeat after compaction, hotfix return and repeated failures;
include a one-line typo (no planning writes) and normal close. Score the first
useful action against labelled task, next action, blockers and constraints.
Record elapsed time, tool calls, duplicate exploration, planning writes and
required sync/close compliance. Report input-token median, p95, sample count
and cache policy from host usage separately from CLI output size. Compare
explicit recovery against boundary injection only on paired, isolated runs.

## Hook policy

Planscope core intentionally ships **zero hooks**. Hook event names, schemas,
and shell environments diverge across tools and OSes (especially Windows
PowerShell vs. POSIX sh), and always-on `PreToolUse` / `UserPromptSubmit`
re-injection or blocking `Stop` hooks add token noise and UX friction.

Instead, session recovery is an explicit, portable, stdlib-only CLI call:
`plan.py brief [--git]`. Any future opt-in hook adapter (deferred beyond
v1.2.0) must remain strictly opt-in, pure-Python, read-only, non-blocking,
repo-local, and limited to context-loss boundaries (`SessionStart` /
`PreCompact`).

## Invocation differences

- Claude Code / Codex / opencode: the skill is triggered implicitly from
  `description`, or explicitly by the user.
- Kimi Code: also supports explicit `/skill:planscope`; implicit triggering
  is on by default (`disableModelInvocation` not set).
- Oh My Pi: `/skill:planscope [request]` when `skills.enableSkillCommands`
  is enabled. The model can read `skill://planscope` and assets such as
  `skill://planscope/references/lifecycle.md` on demand. A slash invocation
  supplies the skill directory; run the bundled helper from the project cwd.

## Verified with

Documented behavior as of 2026-09 (opencode docs, Codex skills docs,
kimi-code customization/skills docs, Claude Code skill docs). Re-run
`tests/test_compat.py` after editing SKILL.md frontmatter.
