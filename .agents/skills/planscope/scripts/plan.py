#!/usr/bin/env python3
"""planscope helper CLI.

Usage:
    python plan.py <command> [args]

Commands:
    init [--local]           Create .planning/ (full or local-only mode)
    brief [--git]            Print a compact bounded working-context packet
    query <term>             Search KNOWLEDGE / PROJECT sections without full reads
    status [--suspended]     Show active work or list suspended scope names
    suspend                  Pause the current scope without closing it
    resume <scope>           Restore a suspended scope while idle
    open <version|--task S>  Start a release (vX.Y.Z) or task scope (--task slug)
    sync                     Project PLAN state into INDEX (mechanical)
    compact                  Mechanical hygiene: budgets, illegal files, LOG rotation
    close <scope>            Archive (or --discard for tasks) a finished scope
    doctor                   Validate planning structure (non-zero exit on failure)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from spwf import __version__, commands  # noqa: E402
from spwf.core import PlanError  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="plan",
        description="planscope — scoped planning with files",
    )
    parser.add_argument("--version", action="version", version=f"planscope {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="create .planning/ structure")
    p_init.add_argument("path", nargs="?", default=".", help="project root (default: cwd)")
    p_init.add_argument(
        "--local",
        action="store_true",
        help="local-only mode: skip PROJECT.md and ROADMAP.md (for AGENTS.md repos)",
    )
    p_init.set_defaults(func=commands.cmd_init)

    p_brief = sub.add_parser("brief", help="print compact working-context packet")
    p_brief.add_argument(
        "--git",
        action="store_true",
        help="include compact git status and recent commits",
    )
    p_brief.set_defaults(func=commands.cmd_brief)

    p_query = sub.add_parser("query", help="search KNOWLEDGE/PROJECT sections")
    p_query.add_argument("term", help="ID (F-001, D-001, T-001) or keyword")
    p_query.add_argument(
        "--scope",
        choices=("active", "project", "all"),
        default="active",
        help="where to search (default: active KNOWLEDGE.md)",
    )
    p_query.add_argument("--limit", type=int, default=5, help="maximum matches (default 5)")
    p_query.add_argument("--offset", type=int, default=0, help="number of ranked hits to skip")
    p_query.set_defaults(func=commands.cmd_query)

    p_status = sub.add_parser("status", help="show current planning status")
    p_status.add_argument("--suspended", action="store_true", help="list paused scope names only")
    p_status.set_defaults(func=commands.cmd_status)

    sub.add_parser("suspend", help="pause active work").set_defaults(func=commands.cmd_suspend)
    p_resume = sub.add_parser("resume", help="restore suspended work while idle")
    p_resume.add_argument("scope", help="release version or task slug")
    p_resume.set_defaults(func=commands.cmd_resume)

    p_open = sub.add_parser("open", help="open a new release or task scope")
    p_open.add_argument("version", nargs="?", help="release version, e.g. v0.8 or v1.1.0")
    p_open.add_argument(
        "--task",
        metavar="SLUG",
        help="open a lightweight non-versioned task scope (lowercase kebab-case)",
    )
    p_open.set_defaults(func=commands.cmd_open)

    p_sync = sub.add_parser("sync", help="project PLAN state into INDEX")
    p_sync.set_defaults(func=commands.cmd_sync)

    p_compact = sub.add_parser("compact", help="mechanical compaction checks")
    p_compact.set_defaults(func=commands.cmd_compact)

    p_close = sub.add_parser("close", help="close and archive (or discard) a scope")
    p_close.add_argument("version", help="release version (v0.8) or task slug")
    p_close.add_argument(
        "--force",
        action="store_true",
        help="close despite unfinished phases or incomplete closeout",
    )
    p_close.add_argument(
        "--discard",
        action="store_true",
        help="remove a finished task scope instead of archiving (tasks only)",
    )
    p_close.set_defaults(func=commands.cmd_close)

    p_doctor = sub.add_parser("doctor", help="validate planning structure")
    p_doctor.set_defaults(func=commands.cmd_doctor)

    p_open.add_argument('--from-stdin', action='store_true', help='read JSON objective, criteria and phases')
    for name in ('start', 'done', 'block'):
        cmd = sub.add_parser(name)
        cmd.add_argument('task')
        if name == 'block':
            cmd.add_argument('--reason', required=True)
    sub.add_parser('next').add_argument('next')
    checkpoint = sub.add_parser('checkpoint')
    for field in ('done', 'pending', 'next'):
        checkpoint.add_argument('--' + field, required=True)
    p_doctor.add_argument('--strict', action='store_true')
    p_brief.add_argument('--json', action='store_true')
    sub.add_parser('tasks').add_argument('--json', action='store_true')
    archive = sub.add_parser('archive').add_subparsers(dest='operation', required=True)
    archive.add_parser('list')
    for op in ('show', 'search'):
        archive.add_parser(op).add_argument('term')
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if getattr(args, 'from_stdin', False):
            from spwf import batch
            return batch.run(args)
        if args.command in ('start', 'done', 'block', 'next', 'checkpoint'):
            from spwf import progress
            args.action = args.command
            return progress.run(args)
        if getattr(args, 'strict', False):
            from spwf import strict
            args.action = args.command
            return strict.run(args)
        if args.command in ('tasks', 'archive') or getattr(args, 'json', False):
            from spwf import inspect_state
            args.action = args.command
            return inspect_state.run(args)
        return args.func(args)
    except (PlanError, OSError, UnicodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    raise SystemExit(main())
