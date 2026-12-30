"""Tests for spwf.inspect_state.run."""

import json
import sys
from argparse import Namespace
from pathlib import Path

import pytest

SKILL_SCRIPTS = (
    Path(__file__).resolve().parent.parent
    / ".agents" / "skills" / "planscope" / "scripts"
)
sys.path.insert(0, str(SKILL_SCRIPTS))

from spwf import inspect_state  # noqa: E402
from spwf.core import PlanError  # noqa: E402

from conftest import init_project, run_plan  # noqa: E402


def test_brief_json_without_active_scope(tmp_path, monkeypatch, capsys):
    init_project(tmp_path)
    monkeypatch.chdir(tmp_path)
    assert inspect_state.run(Namespace(action="brief", git=False)) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["scope"] is None
    assert payload["next_action"]


def test_tasks_json_lists_open_and_done_tasks(tmp_path, monkeypatch, capsys):
    scope = init_project(tmp_path) / "releases" / "v0.1"
    run_plan("open", "v0.1", cwd=tmp_path)
    monkeypatch.chdir(tmp_path)
    (scope / "PLAN.md").write_text(
        (scope / "PLAN.md").read_text(encoding="utf-8").replace(
            "- [ ] T-001 [task]", "- [x] T-001 done"
        ),
        encoding="utf-8",
    )
    assert inspect_state.run(Namespace(action="tasks")) == 0
    payload = json.loads(capsys.readouterr().out)
    done = {t["id"]: t["done"] for t in payload["tasks"]}
    assert payload["scope"] == "v0.1" and done.get("T-001") is True


def test_archive_list_show_search_and_traversal_guard(tmp_path, monkeypatch, capsys):
    planning = init_project(tmp_path)
    target = planning / "archive" / "v1.0.0"
    target.mkdir(parents=True)
    (target / "SUMMARY.md").write_text(
        "# Summary\n\n## Objective\n\nShipped needle feature.\n", encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)

    inspect_state.run(Namespace(action="archive", operation="list"))
    assert json.loads(capsys.readouterr().out)["archives"][0]["name"] == "v1.0.0"

    inspect_state.run(Namespace(action="archive", operation="show", term="v1.0.0"))
    assert "needle" in json.loads(capsys.readouterr().out)["summary"]

    inspect_state.run(Namespace(action="archive", operation="search", term="needle"))
    results = json.loads(capsys.readouterr().out)["results"]
    assert results[0]["name"] == "v1.0.0"

    with pytest.raises(PlanError):
        inspect_state.run(Namespace(action="archive", operation="show", term="../INDEX.md"))
