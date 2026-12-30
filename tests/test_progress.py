"""Tests for spwf.progress.run (PLAN/LOG updates, sync, human closeout)."""

import sys
from argparse import Namespace
from pathlib import Path

import pytest

SKILL_SCRIPTS = (
    Path(__file__).resolve().parent.parent
    / ".agents" / "skills" / "planscope" / "scripts"
)
sys.path.insert(0, str(SKILL_SCRIPTS))

from spwf import progress  # noqa: E402
from spwf.core import PlanError  # noqa: E402

from conftest import init_project, run_plan  # noqa: E402


def _open_scope(tmp_path, monkeypatch, scope="v0.1"):
    planning = init_project(tmp_path)
    result = run_plan("open", scope, cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    monkeypatch.chdir(tmp_path)
    return planning / "releases" / scope


def _run(action, **kwargs):
    return progress.run(Namespace(action=action, **kwargs))


def test_done_checks_task_keeps_ids_and_closeout_human(tmp_path, monkeypatch):
    scope = _open_scope(tmp_path, monkeypatch)
    assert _run("done", task="T-001") == 0

    plan_text = (scope / "PLAN.md").read_text(encoding="utf-8")
    assert "- [x] T-001 [task]" in plan_text
    assert "- [ ] T-002 [task]" in plan_text
    assert "### PH1 [title]" in plan_text and "### PH2 [title]" in plan_text
    assert "Task:\nT-002" in plan_text
    # Closeout and release Status stay for the human.
    assert plan_text.count("- [x]") == 1
    status_body = plan_text.split("## Status\n\n", 1)[1].split("\n\n", 1)[0]
    assert status_body == "in_progress"

    index = (scope.parents[1] / "INDEX.md").read_text(encoding="utf-8")
    assert "T-002" in index


def test_done_last_task_completes_phase_without_renumbering(tmp_path, monkeypatch):
    scope = _open_scope(tmp_path, monkeypatch)
    _run("done", task="T-001")
    _run("done", task="T-002")
    plan = (scope / "PLAN.md").read_text(encoding="utf-8")
    ph1 = plan.split("### PH1", 1)[1].split("### PH2", 1)[0]
    assert "Status:\ncomplete" in ph1
    assert "T-003" in plan


def test_start_block_next_update_plan_and_sync_index(tmp_path, monkeypatch):
    scope = _open_scope(tmp_path, monkeypatch)
    assert _run("start", task="T-003") == 0
    plan = (scope / "PLAN.md").read_text(encoding="utf-8")
    assert "PH2" in plan and "T-003" in plan

    assert _run("block", task="T-003", reason="waiting on API key") == 0
    index = (scope.parents[1] / "INDEX.md").read_text(encoding="utf-8")
    assert "waiting on API key" in index

    assert _run("next", next="T-003 inspect credentials") == 0
    index = (scope.parents[1] / "INDEX.md").read_text(encoding="utf-8")
    assert "T-003 inspect credentials" in index


def test_checkpoint_records_log_and_plan(tmp_path, monkeypatch):
    scope = _open_scope(tmp_path, monkeypatch)
    assert _run(
        "checkpoint",
        next="T-001 continue wiring",
        done="wired parser",
        pending="edge-case tests",
    ) == 0

    plan = (scope / "PLAN.md").read_text(encoding="utf-8")
    log = (scope / "LOG.md").read_text(encoding="utf-8")
    for text in (plan, log):
        assert "wired parser" in text
        assert "edge-case tests" in text
        assert "T-001 continue wiring" in text
    assert "- [ ] Acceptance criteria verified" in plan

    index = (scope.parents[1] / "INDEX.md").read_text(encoding="utf-8")
    assert "T-001 continue wiring" in index


def test_invalid_inputs_raise_plan_error(tmp_path, monkeypatch):
    _open_scope(tmp_path, monkeypatch)
    with pytest.raises(PlanError):
        _run("done", task="T-999")
    with pytest.raises(PlanError):
        _run("block", task="T-001", reason="  ")
