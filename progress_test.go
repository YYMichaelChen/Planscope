package main

import (
	"strings"
	"testing"
)

const progTestPlan = `# Release v0.1

## Status

in_progress

## Current

Phase:
PH1

Task:
T-001

## Phases

### PH1 [title]

Status:
in_progress

Tasks:

- [ ] T-001 [task]
- [x] T-002 [task]

### PH2 [title]

Status:
pending

Tasks:

- [ ] T-003 [task]

## Blockers

stuck

## Next Action

T-001 work

## Closeout

- [ ] Acceptance criteria verified
`

func TestProgDoneAdvancesWithoutTouchingCloseout(t *testing.T) {
	out := progDone(progTestPlan, "T-001")
	if !strings.Contains(out, "- [x] T-001 [task]") {
		t.Fatalf("T-001 not checked:\n%s", out)
	}
	if !strings.Contains(out, "### PH1 [title]\n\nStatus:\ncomplete") {
		t.Fatalf("PH1 not complete:\n%s", out)
	}
	if !strings.Contains(out, "### PH2 [title]\n\nStatus:\nin_progress") {
		t.Fatalf("PH2 not in_progress:\n%s", out)
	}
	if !strings.Contains(out, "## Current\n\nPhase:\nPH2\n\nTask:\nT-003") {
		t.Fatalf("Current not advanced:\n%s", out)
	}
	if !strings.Contains(out, "- [ ] Acceptance criteria verified") {
		t.Fatalf("Closeout modified:\n%s", out)
	}
}

func TestProgStartDemotesOtherPhasesAndClearsBlockers(t *testing.T) {
	out := progStart(progTestPlan, "T-003")
	if !strings.Contains(out, "### PH1 [title]\n\nStatus:\npending") {
		t.Fatalf("PH1 not demoted:\n%s", out)
	}
	if !strings.Contains(out, "### PH2 [title]\n\nStatus:\nin_progress") {
		t.Fatalf("PH2 not started:\n%s", out)
	}
	if !strings.Contains(out, "## Blockers\n\nNone.\n") {
		t.Fatalf("Blockers not cleared:\n%s", out)
	}
}

func TestProgSetSectionAppendsMissingHeading(t *testing.T) {
	out := progSetSection("## A\n\nbody\n", "New", "value")
	if !strings.Contains(out, "## A\n\nbody") || !strings.Contains(out, "## New\n\nvalue\n") {
		t.Fatalf("unexpected section output:\n%s", out)
	}
}
