# Planscope

**Scoped Planning with Files** — a lightweight, file-based planning skill for
AI coding agents working on long-running software projects.

> Persistent memory. Small working context.

Planscope keeps project context in layered Markdown files under `.planning/`
and routes each task to only the context it actually needs — instead of
loading the entire planning history into the agent's context window.

```
Persistent Knowledge → Scoped Storage → Context Routing → Small Working Set → Agent
```

See [docs/design.md](docs/design.md) for the full design rationale and
[docs/compatibility.md](docs/compatibility.md) for the host
compatibility matrix. Release-specific development plans and
specifications live in the untracked local `dev/` directory
(`dev/v<version>-<topic>.md`).

## Portable entry and recovery

From the target root use `pwsh -File <skill>/scripts/planscope.ps1 brief` or
`sh <skill>/scripts/planscope brief`. Set PLANSCOPE_PYTHON to an interpreter path.
Windows x64 without Python: run the PowerShell launcher with `setup` once
(network required). It verifies the pinned package and caches Python under
LocalAppData/Planscope. Ordinary commands do not download anything.

Pass UTF-8 JSON to `open --task example --from-stdin`:

    {"objective":"Ship","criteria":["Public digest matches"],"phases":[{"title":"Publish","tasks":["Build","Upload"]}]}

Use `start T-001`, `done T-001`, `block T-002 --reason "Upload interrupted"`,
`next "Check remote draft"` or `checkpoint --done "Built" --pending "Upload" --next "Inspect remote"`.
Progress syncs INDEX, never approves closeout. Use `doctor --strict` for
consistency, not proof of delivery. Read `brief --json` or `tasks --json`
for host integration. Inspect archives on demand with `archive list`,
`archive show NAME` or `archive search TERM`. See [workflow review](docs/workflow-review.md).

## Authority boundary

Planscope is not your project's documentation system. `.planning/`
owns execution context and non-recoverable working knowledge; durable
project truth (specifications, architecture, contracts, runbooks,
release evidence) stays in the repository's authoritative artifacts.
Closing a release promotes durable findings to those destinations, and
`plan close` refuses to archive until the PLAN closeout checklist
confirms that reconciliation happened.

## Repository layout

```
.agents/skills/planscope/     canonical skill source (single source of truth)
├── SKILL.md                  compact core skill (<=260 lines), portable across hosts
├── references/               on-demand lifecycle & governance reference (progressive disclosure)
├── templates/                INDEX / PROJECT / ROADMAP / PLAN / KNOWLEDGE / LOG / SUMMARY
└── scripts/plan.py           helper CLI (Python 3, standard library only)

plugins/planscope/            generated Claude plugin package (marketplace distribution)
├── .claude-plugin/plugin.json    plugin manifest (hand-maintained)
└── skills/planscope/         skill payload, byte-identical to the canonical source

.claude-plugin/marketplace.json   Claude Code plugin marketplace manifest
install.py                    syncs the skill into tool-specific directories
tests/                        pytest suite, including cross-host compatibility checks
docs/                         product documentation (design, specs, compatibility)
.planning/                    active planning state (dogfooded with Planscope)
```

Ownership is explicit:

- `.agents/skills/planscope/` — canonical source. Edit here only.
- `plugins/planscope/skills/planscope/` — **generated** by
  `python install.py --build-plugin`; never edit by hand.
- `plugins/planscope/.claude-plugin/plugin.json` — the only hand-maintained
  file inside the plugin package.
- `.claude-plugin/marketplace.json` — marketplace index, points at
  `./plugins/planscope`.

`docs/` holds product documentation; `.planning/` holds active planning
state. Keep the two distinct — documentation is not execution context.

## Supported tools

One skill source, five agents:

| Tool | Project-level discovery |
|---|---|
| Claude Code | `.claude/skills/planscope/` (via `install.py`) |
| Codex CLI | `.agents/skills/planscope/` (native) |
| opencode | `.agents/skills/planscope/` (native) |
| Kimi Code | `.agents/skills/planscope/` (native) |
| Oh My Pi (OMP) | `.omp/skills/planscope/` (native); also reads `.agents/skills/` |

## Install

Clone this repository, then:

```bash
# into the current project for ALL supported tools:
# .agents/skills/ + .claude/skills/ + .omp/skills/
python install.py --project .

# live development: junction/symlink instead of copy
python install.py --project . --link

# global, for every project (Claude Code)
python install.py --global

# global, shared .agents directory (Codex / opencode / Kimi Code)
python install.py --global-agents

# verify what is installed where
python install.py --check --project . --global --global-agents

# regenerate the Claude plugin package from the canonical source
python install.py --build-plugin

# fail with PLUGIN DRIFTED if the plugin payload diverges from the canonical source
python install.py --check-plugin
```

### Oh My Pi only

Choose one install from the Planscope checkout:

```bash
python install.py --project-omp /path/to/project  # only this project
python install.py --global-omp                    # default ~/.omp/agent
python install.py --global-omp "$(omp config path)"  # active profile or custom agent dir
```

Add `--check` to the same command to check for drift, or `--link` for live
updates from this checkout. In the target project, run `omp skill list --json`
to check which `planscope` was found. Start an OMP session and invoke:

```text
/skill:planscope Resume the current task using brief --git.
```

OMP can read `skill://planscope` and its bundled files on demand. For manual
CLI use, run Python **from the project root**, passing the installed helper
path, e.g. `python .omp/skills/planscope/scripts/plan.py brief --git` for a
project install. A global install shares the skill, not `.planning/` state.

## Distribution paths

Four surfaces, one canonical skill:

| Surface | Mechanism | Audience |
|---|---|---|
| `.agents/skills/planscope/` | `install.py --project` (copy) | Codex CLI / opencode / Kimi Code (native) |
| `.claude/skills/planscope/` | `install.py --project` (mirror) | Claude Code (direct skill install) |
| `.omp/skills/planscope/` | `install.py --project` or `--project-omp` | Oh My Pi (native) |
| `plugins/planscope/` | `install.py --build-plugin` + marketplace | Claude Code (plugin / marketplace install) |

The plugin package is how this repository is consumed through the
Claude Code plugin marketplace: `.claude-plugin/marketplace.json` points
at `./plugins/planscope`, whose `skills/planscope/` payload is
mechanically generated from the canonical source. `install.py
--check-plugin` enforces the canonical-source invariant (payload must be
byte-identical) and is part of the release gate.

When run inside the Planscope repository itself, the installer skips
the canonical source at `.agents/skills/planscope` instead of
overwriting it.

## Use

Skip planning for trivial edits. In initialized projects start with `brief`
(`brief --git` after a break). It prioritizes the current task, next action
and blockers within 65 lines and 4000 characters. Warnings suggest repairs;
`brief`, `query`, `status` and `doctor` never edit planning files.

`query` ranks exact IDs above titles and body matches. Use `--scope all`
for active and project knowledge, never suspended scopes or archives. Default: up to
5 hits, 1200 characters per section, 6000 total. For late matches the
excerpt keeps the heading and jumps to the hit. `...` marks clipped text;
inspect the named source for details. Repeat with the suggested `--offset`
to see further hits, or reduce page size with `--limit`.

The helper CLI handles the mechanical operations:

```bash
python .agents/skills/planscope/scripts/plan.py init                    # create .planning/ (full mode)
python .agents/skills/planscope/scripts/plan.py init --local            # local-only mode (for AGENTS.md repos)
python .agents/skills/planscope/scripts/plan.py open v0.1               # start a SemVer release
python .agents/skills/planscope/scripts/plan.py open --task fix-ipc     # start a lightweight task scope
python .agents/skills/planscope/scripts/plan.py brief --git             # bounded recovery packet (<=65 lines)
python .agents/skills/planscope/scripts/plan.py query F-001             # search KNOWLEDGE/PROJECT without full read
python .agents/skills/planscope/scripts/plan.py status                  # active scope + file budgets
python .agents/skills/planscope/scripts/plan.py sync                    # mirror PLAN state into INDEX
python .agents/skills/planscope/scripts/plan.py compact                 # hygiene checks + LOG rotation
python .agents/skills/planscope/scripts/plan.py close v0.1              # archive finished release + clear
python .agents/skills/planscope/scripts/plan.py close fix-ipc --discard # clean local task removal
python .agents/skills/planscope/scripts/plan.py doctor                  # validate invariants
```

### Interrupt a release for a hotfix

Leave a concrete Next Action in the current PLAN and run `sync`. For
example, while working on `v2.0` (here `plan.py` denotes the helper above):

```bash
python plan.py suspend
python plan.py open --task hotfix-login
# Complete and verify the task, then finish its PLAN closeout checklist.
python plan.py close hotfix-login
python plan.py status --suspended
python plan.py resume v2.0
python plan.py brief --git
```

Suspending moves the entire planning scope, **not uncommitted code**.
Only one writer should use a planning root. For parallel changes, choose
separate Git worktrees and keep `.planning/` independent in each. Planscope
never stashes, commits or switches branches. See the [lifecycle reference](.agents/skills/planscope/references/lifecycle.md#interruptions-and-parallel-work)
for recovery after an interrupted move.

## Develop

```bash
python -m pytest tests/
```

`tests/test_compat.py` checks shared SKILL.md naming, description-length
and portability rules. `tests/test_installed_recovery.py` exercises the
helper from each project installation path.

## License

MIT — see [LICENSE](LICENSE).
