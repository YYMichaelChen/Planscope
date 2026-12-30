package main

import (
	"strings"
	"testing"
)

func TestLCParseBatchAndRender(t *testing.T) {
	obj, crit, phases := lcParseBatch(`{"objective":"  Ship   batch ","phases":[{"title":"One","tasks":["Do A","Do B"]}]}`)
	if obj != "Ship batch" || len(crit) != 1 || len(phases) != 1 {
		t.Fatalf("unexpected parse result: %q %v %v", obj, crit, phases)
	}
	tmpl := "# Release [version]\n\n## Closeout\n\n- [ ] Custom\n"
	out := lcRenderBatchPlan(tmpl, false, obj, crit, phases)
	if !strings.Contains(out, "- [ ] T-001 Do A") || !strings.Contains(out, "Task:\nT-001") || !strings.Contains(out, "- [ ] Custom") {
		t.Fatalf("rendered plan missing expected content:\n%s", out)
	}
}

func TestLCBudgetState(t *testing.T) {
	if lcBudgetState("INDEX.md", 80) != "OK" || lcBudgetState("INDEX.md", 81) != "COMPACT RECOMMENDED" || lcBudgetState("INDEX.md", 121) != "MUST COMPACT" {
		t.Fatal("unexpected budget state boundaries")
	}
}
