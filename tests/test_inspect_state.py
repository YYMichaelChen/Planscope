"""Black-box tests for `brief`, `tasks`, and `archive` views."""

import json

from conftest import init_project, run_plan


def test_brief_json_without_active_scope(tmp_path):
    init_project(tmp_path)
    result = run_plan("brief", "--json", cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["scope"] is None
    assert payload["next_action"]


def test_tasks_json_lists_open_and_done_tasks(tmp_path):
    scope = init_project(tmp_path) / "releases" / "v0.1"
    run_plan("open", "v0.1", cwd=tmp_path)
    plan = scope / "PLAN.md"
    plan.write_text(
        plan.read_text(encoding="utf-8").replace(
            "- [ ] T-001 [task]", "- [x] T-001 done"
        ),
        encoding="utf-8",
    )
    result = run_plan("tasks", "--json", cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    done = {t["id"]: t["done"] for t in payload["tasks"]}
    assert payload["scope"] == "v0.1" and done.get("T-001") is True


def test_archive_list_show_search_and_traversal_guard(tmp_path):
    planning = init_project(tmp_path)
    target = planning / "archive" / "v1.0.0"
    target.mkdir(parents=True)
    (target / "SUMMARY.md").write_text(
        "# Summary\n\n## Objective\n\nShipped needle feature.\n", encoding="utf-8"
    )

    listed = run_plan("archive", "list", cwd=tmp_path)
    assert listed.returncode == 0, listed.stderr
    assert json.loads(listed.stdout)["archives"][0]["name"] == "v1.0.0"

    shown = run_plan("archive", "show", "v1.0.0", cwd=tmp_path)
    assert shown.returncode == 0, shown.stderr
    assert "needle" in json.loads(shown.stdout)["summary"]

    searched = run_plan("archive", "search", "needle", cwd=tmp_path)
    assert searched.returncode == 0, searched.stderr
    results = json.loads(searched.stdout)["results"]
    assert results[0]["name"] == "v1.0.0"

    traversal = run_plan("archive", "show", "../INDEX.md", cwd=tmp_path)
    assert traversal.returncode != 0
