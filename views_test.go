package main

import (
	"strings"
	"testing"
)

func TestViewClipUnicode(t *testing.T) {
	if got := viewClip("abcdef", 5); got != "ab..." {
		t.Fatalf("viewClip = %q", got)
	}
	if got := viewClip("你好世界你好", 5); viewCountRunes(got) != 5 {
		t.Fatalf("unicode clip rune length = %d (%q)", viewCountRunes(got), got)
	}
}

func TestViewParsePlanAndActivePhase(t *testing.T) {
	text := "# Release v0.5.0\n\n## Objective\n\nShip compact recovery.\n\n" +
		"## Status\n\nin_progress\n\n## Current\n\nPhase:\nPH2\n\nTask:\nT-003\n\n" +
		"## Phases\n\n### PH1 Setup\n\nStatus:\ncomplete\n\nTasks:\n\n- [x] T-001 done\n\n" +
		"### PH2 Implementation\n\nStatus:\nin_progress\n\nTasks:\n\n- [ ] T-003 visible task\n- [ ] T-004 next task\n\n" +
		"## Recent Errors\n\n- ImportError on Windows\n\n## Blockers\n\nNone.\n\n## Next Action\n\nT-003 finish\n"
	p := viewParsePlan(text)
	if p.status != "in_progress" || p.currentPhase != "PH2" || p.currentTask != "T-003" {
		t.Fatalf("unexpected parsed plan: %+v", p)
	}
	if p.objective != "Ship compact recovery." || len(p.recentErrors) != 1 || len(p.phases) != 2 {
		t.Fatalf("unexpected phases/errors: %+v", p)
	}
	tasks, pending, upcoming, heading, selected := viewActiveTasks(p)
	if heading != "PH2 Implementation" || len(tasks) != 2 || len(pending) != 2 {
		t.Fatalf("active tasks mismatch: %v %v %q", tasks, pending, heading)
	}
	if !strings.Contains(selected, "T-003") || len(upcoming) != 1 || !strings.Contains(upcoming[0], "T-004") {
		t.Fatalf("selected=%q upcoming=%v", selected, upcoming)
	}
}

func TestViewQuerySectionsAndExcerpt(t *testing.T) {
	text := "## F-001\n\nTitle:\nSQLite WAL locking\n\nFinding:\nClose handles.\n\n## F-002\n\nTitle:\nIPC\n\nFinding:\nOther.\n"
	blocks := viewQuerySections(text, "sqlite", "## ")
	if len(blocks) != 1 || !strings.Contains(blocks[0], "F-001") {
		t.Fatalf("blocks = %v", blocks)
	}
	long := "## F-100\n\n" + strings.Repeat("a", 1300) + "\n\nFinding:\nneedle near end\n"
	ex := viewExcerpt(long, "needle")
	if !strings.Contains(ex, "needle near end") || !strings.HasPrefix(ex, "## F-100") {
		t.Fatalf("excerpt = %q", ex)
	}
}

func TestViewBudgetAndScopeValidation(t *testing.T) {
	b := viewNewBudget(10, 2)
	if !b.add("one") || b.add("two three") {
		t.Fatalf("budget enforcement failed: %+v", b.parts)
	}
	if !viewValidScopeName("v1.2.0") || !viewValidScopeName("fix-ipc") {
		t.Fatal("valid names rejected")
	}
	for _, bad := range []string{"none", "../INDEX.md", "Bad_Name"} {
		if viewValidScopeName(bad) {
			t.Fatalf("invalid name accepted: %q", bad)
		}
	}
}
