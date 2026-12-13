#!/usr/bin/env python3
"""Install/sync the planscope skill into tool-specific skill directories.

The canonical skill source lives at:

    .agents/skills/planscope/      (this repo)

Codex CLI, opencode and Kimi Code discover .agents/skills/ directly.
Oh My Pi can also read it, but prefers its native .omp/skills/ directory.
Claude Code requires .claude/skills/.

Usage:
    python install.py --project [PATH]       # all three project directories
    python install.py --project-omp [PATH]   # only PATH/.omp/skills/
    python install.py --global-omp [DIR]     # skills/ under the OMP agent directory
    python install.py --global               # ~/.claude/skills/
    python install.py --global-agents        # ~/.agents/skills/
    python install.py --build-plugin         # generate the Claude plugin payload
    python install.py --check-plugin         # verify the generated payload

Use --link for a live junction/symlink instead of a copy, or --check to
report drift without changing the destination. The installer skips the
canonical source rather than overwriting itself.

plugins/planscope/ is a GENERATED artifact: --build-plugin copies the
canonical skill tree into plugins/planscope/skills/planscope/, and
--check-plugin fails with PLUGIN DRIFTED if the two ever diverge.
The plugin-level manifest at plugins/planscope/.claude-plugin/plugin.json
is the only hand-maintained file inside plugins/planscope/.
"""

from __future__ import annotations

import argparse
import filecmp
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
SOURCE = REPO_ROOT / ".agents" / "skills" / "planscope"
SKILL_NAME = "planscope"
# Claude plugin / marketplace distribution package (v1.1.1). The skill
# payload below is generated from SOURCE; only .claude-plugin/plugin.json
# inside PLUGIN_ROOT is hand-maintained.
PLUGIN_ROOT = REPO_ROOT / "plugins" / SKILL_NAME
PLUGIN_SKILL = PLUGIN_ROOT / "skills" / SKILL_NAME


def fail(msg: str) -> "SystemExit":
    print(f"error: {msg}", file=sys.stderr)
    return SystemExit(2)


def require_source() -> Path:
    if not (SOURCE / "SKILL.md").is_file():
        raise fail(f"canonical skill not found at {SOURCE}")
    return SOURCE


def remove_existing(dest: Path) -> None:
    if dest.is_symlink():
        dest.unlink()
    elif _is_junction(dest):
        os.rmdir(dest)  # removes the junction only, never the target
    elif dest.is_dir():
        shutil.rmtree(dest)
    elif dest.exists():
        dest.unlink()


def _is_junction(path: Path) -> bool:
    # On Windows a directory junction is a reparse point that os.path.islink
    # does not detect; unlink() removes the junction without touching the target.
    if os.name != "nt" or not path.exists():
        return False
    attrs = getattr(path.stat(), "st_file_attributes", 0)
    return bool(attrs & 0x400)  # FILE_ATTRIBUTE_REPARSE_POINT


def link_dir(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    remove_existing(dest)
    if os.name == "nt":
        # Directory junction needs no admin rights, unlike symlinks.
        result = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(dest), str(src)],
            capture_output=True, text=True,
        )
        if result.returncode != 0:
            raise fail(f"mklink /J failed: {result.stdout.strip()} {result.stderr.strip()}")
    else:
        os.symlink(src, dest, target_is_directory=True)


def copy_dir(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    remove_existing(dest)
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def trees_equal(a: Path, b: Path) -> bool:
    if not b.is_dir():
        return False
    cmp = filecmp.dircmp(a, b, ignore=["__pycache__"])
    if cmp.left_only or cmp.right_only or cmp.diff_files or cmp.funny_files:
        return False
    return all(trees_equal(Path(a, d), Path(b, d)) for d in cmp.common_dirs)


def install(dest: Path, link: bool, check: bool) -> int:
    src = require_source()
    # Canonical source protection: never overwrite the skill's own home.
    # This also covers a junction/symlink at dest that already points at
    # the canonical source (Path.resolve follows links on all platforms).
    if dest.resolve() == SOURCE.resolve():
        print(f"SKIP    {dest} (canonical source already present)")
        return 0
    if check:
        if not dest.exists():
            print(f"MISSING   {dest}")
            return 1
        if dest.is_symlink() or _is_junction(dest):
            print(f"LINKED    {dest} -> {src}")
            return 0
        if trees_equal(src, dest):
            print(f"IN SYNC   {dest}")
            return 0
        print(f"DRIFTED   {dest} (differs from {src})")
        return 1

    if link:
        link_dir(src, dest)
        print(f"linked    {dest} -> {src}")
    else:
        copy_dir(src, dest)
        print(f"copied    {src} -> {dest}")
    return 0


def build_plugin(check: bool) -> int:
    """T-113/T-115: generate or verify the Claude plugin skill payload.

    The payload at plugins/planscope/skills/planscope/ must stay
    byte-equivalent to the canonical source; the plugin manifest next
    to it is not part of the comparison.
    """
    src = require_source()
    if check:
        if trees_equal(src, PLUGIN_SKILL):
            print(f"PLUGIN IN SYNC   {PLUGIN_SKILL}")
            return 0
        state = "missing" if not PLUGIN_SKILL.is_dir() else "differs from"
        print(f"PLUGIN DRIFTED   {PLUGIN_SKILL} {state} {src}")
        return 1

    PLUGIN_ROOT.mkdir(parents=True, exist_ok=True)
    copy_dir(src, PLUGIN_SKILL)
    print(f"built     {src} -> {PLUGIN_SKILL}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Install the planscope skill.")
    targets = parser.add_argument_group("targets (at least one required)")
    projects = targets.add_mutually_exclusive_group()
    projects.add_argument("--project", nargs="?", const=".", metavar="PATH",
                          help="project root (default: cwd) -> .agents, .claude and .omp skills")
    projects.add_argument("--project-omp", nargs="?", const=".", metavar="PATH",
                          help="Oh My Pi only: project root (default: cwd) -> .omp/skills/")
    targets.add_argument("--global-omp", nargs="?", type=Path, metavar="AGENT_DIR",
                         const=Path("~/.omp/agent"),
                         help="Oh My Pi agent directory (default: ~/.omp/agent) -> skills/")
    targets.add_argument("--global", dest="global_claude", action="store_true",
                         help="-> ~/.claude/skills/")
    targets.add_argument("--global-agents", action="store_true",
                         help="-> ~/.agents/skills/ (Codex/opencode/Kimi global)")
    parser.add_argument("--link", action="store_true",
                        help="junction/symlink instead of copy (live development)")
    parser.add_argument("--check", action="store_true",
                        help="report drift without changing anything")
    parser.add_argument("--build-plugin", action="store_true",
                        help="generate plugins/planscope/ skill payload from the canonical source")
    parser.add_argument("--check-plugin", action="store_true",
                        help="verify the plugin skill payload matches the canonical source")
    args = parser.parse_args(argv)

    rc = 0
    if args.build_plugin:
        rc |= build_plugin(check=False)
    if args.check_plugin:
        rc |= build_plugin(check=True)

    dests = []
    if args.project is not None or args.project_omp is not None:
        project = Path(args.project if args.project is not None else args.project_omp).resolve()
        if args.project is not None:
            dests.append(project / ".agents" / "skills" / SKILL_NAME)
            dests.append(project / ".claude" / "skills" / SKILL_NAME)
        dests.append(project / ".omp" / "skills" / SKILL_NAME)
    if args.global_omp is not None:
        dests.append(args.global_omp.expanduser().resolve() / "skills" / SKILL_NAME)
    if args.global_claude:
        dests.append(Path.home() / ".claude" / "skills" / SKILL_NAME)
    if args.global_agents:
        dests.append(Path.home() / ".agents" / "skills" / SKILL_NAME)

    if not dests and not (args.build_plugin or args.check_plugin):
        parser.error("choose an installation target or plugin action (see --help)")
    for dest in dests:
        rc |= install(dest, link=args.link, check=args.check)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
