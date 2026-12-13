"""Tests for Planscope v1.2.0: brief, query, local mode, task scope, Recent Errors."""

import subprocess

from conftest import init_project, run_plan


def _init_local(tmp_path):
    res = run_plan("init", "--local", cwd=tmp_path)
    assert res.returncode == 0, res.stderr
    return tmp_path / ".planning"


def _complete_task_plan(task_dir):
    plan = task_dir / "PLAN.md"
    text = plan.read_text(encoding="utf-8")
    text = text.replace("## Status\n\nin_progress", "## Status\n\ncomplete")
    text = text.replace("Status:\nin_progress", "Status:\ncomplete")
    text = text.replace("- [ ]", "- [x]")
    plan.write_text(text, encoding="utf-8")
    return plan


# ---- brief --------------------------------------------------------------------


def test_brief_idle_full_mode(tmp_path):
    init_project(tmp_path)
    res = run_plan("brief", cwd=tmp_path)
    assert res.returncode == 0, res.stderr
    assert "Scope: none (mode: full)" in res.stdout
    assert "Next Action:" in res.stdout


def test_brief_collapses_completed_phases_and_surfaces_recent_errors(tmp_path):
    planning = init_project(tmp_path)
    run_plan("open", "v0.5.0", cwd=tmp_path)
    plan_path = planning / "releases" / "v0.5.0" / "PLAN.md"
    plan_path.write_text(
        "# Release v0.5.0\n\n"
        "## Objective\n\nShip compact recovery.\n\n"
        "## Acceptance Criteria\n\n- Works.\n\n"
        "## Status\n\nin_progress\n\n"
        "## Current\n\nPhase:\nPH2\n\nTask:\nT-003\n\n"
        "## Phases\n\n"
        "### PH1 Setup\n\nStatus:\ncomplete\n\nTasks:\n\n"
        "- [x] T-001 hidden completed task\n"
        "- [x] T-002 another hidden task\n\n"
        "### PH2 Implementation\n\nStatus:\nin_progress\n\nTasks:\n\n"
        "- [ ] T-003 visible active task\n\n"
        "## Recent Errors\n\n"
        "- [attempt 1/3] ImportError on Windows -> use stdlib pathlib\n\n"
        "## Blockers\n\nNone.\n\n"
        "## Next Action\n\nT-003 finish CLI command\n\n"
        "## Closeout\n\n"
        "- [ ] Acceptance criteria verified\n",
        encoding="utf-8",
    )
    run_plan("sync", cwd=tmp_path)

    res = run_plan("brief", cwd=tmp_path)
    assert res.returncode == 0, res.stderr
    out = res.stdout
    assert "Scope: release v0.5.0 (mode: full, status: in_progress)" in out
    assert "Completed phases: PH1" in out
    assert "T-003 visible active task" in out
    assert "T-001 hidden completed task" not in out
    assert "Recent Errors:" in out
    assert "attempt 1/3" in out
    assert len(out.splitlines()) <= 65


def test_brief_respects_line_cap_with_many_tasks(tmp_path):
    planning = init_project(tmp_path)
    run_plan("open", "v0.6.0", cwd=tmp_path)
    plan_path = planning / "releases" / "v0.6.0" / "PLAN.md"
    many_tasks = "\n".join(f"- [ ] T-{i:03d} task number {i}" for i in range(1, 40))
    plan_path.write_text(
        "# Release v0.6.0\n\n"
        "## Objective\n\nLarge phase stress test.\n\n"
        "## Acceptance Criteria\n\n- Bounded.\n\n"
        "## Status\n\nin_progress\n\n"
        "## Current\n\nPhase:\nPH1\n\nTask:\nT-001\n\n"
        "## Phases\n\n"
        f"### PH1 Big\n\nStatus:\nin_progress\n\nTasks:\n\n{many_tasks}\n\n"
        "## Blockers\n\nNone.\n\n"
        "## Next Action\n\nT-001 start\n",
        encoding="utf-8",
    )
    res = run_plan("brief", cwd=tmp_path)
    assert res.returncode == 0
    assert len(res.stdout.splitlines()) <= 65
    assert "more tasks" in res.stdout


def test_brief_git_flag_tolerates_non_git_and_includes_git_when_present(tmp_path, monkeypatch):
    init_project(tmp_path)
    # Prevent git from discovering the parent Planscope repo above .pytest-tmp
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    res = run_plan("brief", "--git", cwd=tmp_path)
    assert res.returncode == 0
    assert "Git:" not in res.stdout

    # Initialize a git repo inside tmp_path and confirm --git emits compact status
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    res2 = run_plan("brief", "--git", cwd=tmp_path)
    assert res2.returncode == 0
    assert "Git:" in res2.stdout


# ---- query --------------------------------------------------------------------


def test_query_active_knowledge_and_project_scope(tmp_path):
    planning = init_project(tmp_path)
    run_plan("open", "v0.2.0", cwd=tmp_path)
    knowledge = planning / "releases" / "v0.2.0" / "KNOWLEDGE.md"
    knowledge.write_text(
        "# Release Knowledge\n\n"
        "## F-001\n\nTitle:\nSQLite WAL locking on Windows\n\nFinding:\nClose handles.\n\n"
        "## F-002\n\nTitle:\nIPC schema version\n\nFinding:\nUse contract v1.\n",
        encoding="utf-8",
    )
    project = planning / "PROJECT.md"
    project.write_text(
        "# Project Context\n\n## Authority Map\n\n- Contracts: contracts/ipc.json\n\n"
        "## Long-Term Decisions\n\n### D-001\n\nDecision:\nUse stdlib only.\n",
        encoding="utf-8",
    )

    r1 = run_plan("query", "sqlite", cwd=tmp_path)
    assert r1.returncode == 0
    assert "F-001" in r1.stdout
    assert "F-002" not in r1.stdout

    r2 = run_plan("query", "D-001", "--scope", "project", cwd=tmp_path)
    assert r2.returncode == 0
    assert "Use stdlib only." in r2.stdout

    r3 = run_plan("query", "nonexistent-xyz", cwd=tmp_path)
    assert r3.returncode == 0
    assert "No matches" in r3.stdout


# ---- init --local -------------------------------------------------------------


def test_init_local_omits_project_and_roadmap_and_passes_doctor(tmp_path):
    planning = _init_local(tmp_path)
    assert (planning / "INDEX.md").is_file()
    assert not (planning / "PROJECT.md").exists()
    assert not (planning / "ROADMAP.md").exists()

    doc = run_plan("doctor", cwd=tmp_path)
    assert doc.returncode == 0, doc.stdout
    assert "local mode" in doc.stdout
    assert "0 failure(s), 0 warning(s)" in doc.stdout

    brief = run_plan("brief", cwd=tmp_path)
    assert brief.returncode == 0
    assert "mode: local" in brief.stdout


# ---- task scope: open --task / close [--discard] ------------------------------


def test_task_scope_full_lifecycle_discard_preserves_local_mode(tmp_path):
    planning = _init_local(tmp_path)
    op = run_plan("open", "--task", "tauri-cutover", cwd=tmp_path)
    assert op.returncode == 0, op.stderr
    task_dir = planning / "releases" / "tauri-cutover"
    assert task_dir.is_dir()

    # Single-active-scope guard blocks opening a second release or task
    dup = run_plan("open", "v1.0.0", cwd=tmp_path)
    assert dup.returncode == 2
    assert "already exists" in dup.stderr

    # Doctor passes in local mode with active task
    sync = run_plan("sync", cwd=tmp_path)
    assert sync.returncode == 0, sync.stderr
    doc = run_plan("doctor", cwd=tmp_path)
    assert doc.returncode == 0, doc.stdout
    assert "0 failure(s), 0 warning(s)" in doc.stdout

    # Normal close blocked while task is incomplete
    bad_close = run_plan("close", "tauri-cutover", "--discard", cwd=tmp_path)
    assert bad_close.returncode == 2

    # Complete task (no SUMMARY.md needed!) and close with --discard
    _complete_task_plan(task_dir)
    ok_close = run_plan("close", "tauri-cutover", "--discard", cwd=tmp_path)
    assert ok_close.returncode == 0, ok_close.stderr
    assert "discarded" in ok_close.stdout
    assert not task_dir.exists()
    assert not (planning / "archive" / "tauri-cutover").exists()

    # Local mode preserved after close
    doc2 = run_plan("doctor", cwd=tmp_path)
    assert doc2.returncode == 0, doc2.stdout
    assert "local mode" in doc2.stdout
    assert "0 failure(s), 0 warning(s)" in doc2.stdout


def test_task_scope_close_archives_by_default(tmp_path):
    planning = init_project(tmp_path)
    run_plan("open", "--task", "fix-ipc", cwd=tmp_path)
    task_dir = planning / "releases" / "fix-ipc"
    _complete_task_plan(task_dir)

    res = run_plan("close", "fix-ipc", cwd=tmp_path)
    assert res.returncode == 0, res.stderr
    assert (planning / "archive" / "fix-ipc").is_dir()
    assert not task_dir.exists()


def test_task_slug_validation_and_discard_rejected_for_releases(tmp_path):
    init_project(tmp_path)
    # Invalid task slugs
    for bad in ("v1.0.0", "none", "BadCase", "a"):
        r = run_plan("open", "--task", bad, cwd=tmp_path)
        assert r.returncode == 2, f"expected failure for slug {bad!r}"

    # Both version and --task rejected
    both = run_plan("open", "v1.0.0", "--task", "fix-ipc", cwd=tmp_path)
    assert both.returncode == 2

    # --discard rejected on SemVer release
    run_plan("open", "v0.1.0", cwd=tmp_path)
    disc = run_plan("close", "v0.1.0", "--discard", cwd=tmp_path)
    assert disc.returncode == 2
    assert "--discard is only supported for task scopes" in disc.stderr
