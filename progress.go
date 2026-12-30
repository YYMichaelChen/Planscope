package main

import (
	"fmt"
	"path/filepath"
	"regexp"
	"strings"
)

type progPhaseBlock struct {
	heading    string
	begin, end int
}

func progSetSection(text, heading, body string) string {
	re := regexp.MustCompile(`(?m)^## ` + regexp.QuoteMeta(heading) + `\r?\n`)
	loc := re.FindStringIndex(text)
	trimmedBody := strings.TrimRight(body, " \t\r\n")
	if loc == nil {
		return strings.TrimRight(text, " \t\r\n") + "\n\n## " + heading + "\n\n" + trimmedBody + "\n"
	}
	rest := text[loc[1]:]
	stop := len(text)
	if idx := strings.Index(rest, "\n## "); idx >= 0 {
		stop = loc[1] + idx
	}
	return text[:loc[1]] + "\n" + trimmedBody + "\n" + text[stop:]
}

func progPhasesSpan(text string) (int, int) {
	re := regexp.MustCompile(`(?m)^## Phases[ \t]*\r?$`)
	loc := re.FindStringIndex(text)
	if loc == nil {
		fail("PLAN.md has no '## Phases' section.")
	}
	start := loc[1]
	stop := len(text)
	nextRe := regexp.MustCompile(`(?m)^## `)
	if nloc := nextRe.FindStringIndex(text[start:]); nloc != nil {
		stop = start + nloc[0]
	}
	return start, stop
}

func progPhaseBlocks(text string) []progPhaseBlock {
	start, stop := progPhasesSpan(text)
	chunk := text[start:stop]
	re := regexp.MustCompile(`(?m)^###[ \t]+(\S.*)$`)
	matches := re.FindAllStringSubmatchIndex(chunk, -1)
	blocks := make([]progPhaseBlock, 0, len(matches))
	for i, m := range matches {
		bEnd := len(chunk)
		if i+1 < len(matches) {
			bEnd = matches[i+1][0]
		}
		blocks = append(blocks, progPhaseBlock{
			heading: strings.TrimSpace(chunk[m[2]:m[3]]),
			begin:   start + m[0],
			end:     start + bEnd,
		})
	}
	return blocks
}

func progStatusRe() *regexp.Regexp {
	return regexp.MustCompile(`Status:\s*\n?(\S+)`)
}

func progStatusOf(text, heading string) string {
	for _, b := range progPhaseBlocks(text) {
		if b.heading == heading {
			m := progStatusRe().FindStringSubmatch(text[b.begin:b.end])
			if m != nil {
				return m[1]
			}
			return ""
		}
	}
	return ""
}

func progSetPhaseStatus(text, heading, status string) string {
	for _, b := range progPhaseBlocks(text) {
		if b.heading == heading {
			block := text[b.begin:b.end]
			re := regexp.MustCompile(`(Status:\s*\n?)\S+`)
			loc := re.FindStringSubmatchIndex(block)
			if loc == nil {
				fail("Phase %q has no Status line in PLAN.md.", heading)
			}
			newBlock := block[:loc[0]] + block[loc[2]:loc[3]] + status + block[loc[1]:]
			return text[:b.begin] + newBlock + text[b.end:]
		}
	}
	fail("Phase %q not found in PLAN.md.", heading)
	return text
}

func progTaskID(raw string) string {
	fields := strings.Fields(raw)
	if len(fields) == 0 {
		fail("This progress action requires a task ID (e.g. T-002).")
	}
	return fields[0]
}

func progTaskRe(taskID string) *regexp.Regexp {
	// Go's RE2 has no lookahead; ([ \t].*)? enforces the trailing space-or-EOL boundary.
	return regexp.MustCompile(`(?m)^(-\s*)\[([ xX])\](\s+)` + regexp.QuoteMeta(taskID) + `([ \t].*)?$`)
}

func progFindTask(text, taskID string) (string, bool, string) {
	_, stop := progPhasesSpan(text)
	re := progTaskRe(taskID)
	for _, b := range progPhaseBlocks(text) {
		m := re.FindStringSubmatchIndex(text[b.begin:b.end])
		if m != nil && b.begin+m[0] < stop {
			seg := text[b.begin:b.end]
			checked := strings.ToLower(seg[m[4]:m[5]]) == "x"
			suffix := ""
			if m[8] >= 0 {
				suffix = seg[m[8]:m[9]]
			}
			label := strings.TrimSpace(taskID + suffix)
			return b.heading, checked, label
		}
	}
	fail("Task %s not found in PLAN.md.", taskID)
	return "", false, ""
}

func progSetTaskChecked(text, taskID string, checked bool) string {
	start, stop := progPhasesSpan(text)
	box := " "
	if checked {
		box = "x"
	}
	chunk := text[start:stop]
	re := progTaskRe(taskID)
	loc := re.FindStringSubmatchIndex(chunk)
	if loc == nil {
		fail("Task %s not found in PLAN.md.", taskID)
	}
	prefix := chunk[loc[2]:loc[3]]
	sep := chunk[loc[6]:loc[7]]
	suffix := ""
	if loc[8] >= 0 {
		suffix = chunk[loc[8]:loc[9]]
	}
	newChunk := chunk[:loc[0]] + prefix + "[" + box + "]" + sep + taskID + suffix + chunk[loc[1]:]
	return text[:start] + newChunk + text[stop:]
}

func progOpenTasks(text string) [][2]string {
	var result [][2]string
	re := regexp.MustCompile(`(?m)^-\s*\[ \]\s+(\S+)(.*)$`)
	for _, b := range progPhaseBlocks(text) {
		for _, m := range re.FindAllStringSubmatch(text[b.begin:b.end], -1) {
			result = append(result, [2]string{b.heading, m[1]})
		}
	}
	return result
}

func progSetCurrent(text, phaseHeading, taskID string) string {
	phaseID := ""
	if fields := strings.Fields(phaseHeading); len(fields) > 0 {
		phaseID = fields[0]
	}
	current := "Phase:\n" + phaseID + "\n\nTask:\n" + taskID
	return progSetSection(text, "Current", current)
}

func progStart(text, taskID string) string {
	heading, checked, label := progFindTask(text, taskID)
	if checked {
		fail("Task %s is already complete.", taskID)
	}
	text = progSetTaskChecked(text, taskID, false)
	for _, b := range progPhaseBlocks(text) {
		if b.heading != heading && progStatusOf(text, b.heading) == "in_progress" {
			text = progSetPhaseStatus(text, b.heading, "pending")
		}
	}
	text = progSetPhaseStatus(text, heading, "in_progress")
	text = progSetCurrent(text, heading, taskID)
	text = progSetSection(text, "Next Action", label)
	return progSetSection(text, "Blockers", "None.")
}

func progDone(text, taskID string) string {
	heading, _, _ := progFindTask(text, taskID)
	text = progSetTaskChecked(text, taskID, true)
	begin, end := 0, 0
	for _, b := range progPhaseBlocks(text) {
		if b.heading == heading {
			begin, end = b.begin, b.end
			break
		}
	}
	uncheckedRe := regexp.MustCompile(`(?m)^-\s*\[ \]`)
	if !uncheckedRe.MatchString(text[begin:end]) {
		text = progSetPhaseStatus(text, heading, "complete")
	}
	if tasks := progOpenTasks(text); len(tasks) > 0 {
		if progCurrentField(text, "Task:") != taskID {
			return text
		}
		return progStart(text, tasks[0][1])
	}
	text = progSetCurrent(text, "Closeout", "Closeout")
	text = progSetSection(text, "Blockers", "None.")
	return progSetSection(text, "Next Action", "Verify acceptance criteria and review the Closeout checklist.")
}

func progWorkingValue(text, heading string) string {
	var parts []string
	for _, line := range strings.Split(section(text, heading), "\n") {
		if s := strings.TrimSpace(line); s != "" {
			parts = append(parts, s)
		}
	}
	return strings.Join(parts, " ")
}

func progCurrentField(text, key string) string {
	var lines []string
	for _, line := range strings.Split(section(text, "Current"), "\n") {
		if s := strings.TrimSpace(line); s != "" {
			lines = append(lines, s)
		}
	}
	for i, line := range lines {
		if line == key && i+1 < len(lines) {
			return lines[i+1]
		}
	}
	return ""
}

func progOrDefault(values ...string) string {
	for _, v := range values {
		if v != "" {
			return v
		}
	}
	return ""
}

func progRecordCheckpoint(dir, text, nextAction, doneNote, pendingNote string) string {
	doneVal := progOrDefault(doneNote, "(none recorded)")
	pendingVal := progOrDefault(pendingNote, "(none recorded)")
	body := "Done: " + doneVal + "\n\nPending: " + pendingVal + "\n\nNext: " + progOrDefault(nextAction, "(none recorded)")
	text = progSetSection(text, "Checkpoint", body)
	planPath := filepath.Join(dir, "PLAN.md")
	write(planPath, text)

	logPath := filepath.Join(dir, "LOG.md")
	logText := "# Work Log\n\n## Current State\n\n## Recent Activity\n"
	if exists(logPath) {
		logText = read(logPath)
	}
	nextVal := progOrDefault(progWorkingValue(text, "Next Action"), nextAction, "(none recorded)")
	state := "Phase:\n" + progOrDefault(progCurrentField(text, "Phase:"), "None.") +
		"\n\nTask:\n" + progOrDefault(progCurrentField(text, "Task:"), "None.") +
		"\n\nNext:\n" + nextVal +
		"\n\nBlockers:\n" + progOrDefault(progWorkingValue(text, "Blockers"), "None.")
	logText = progSetSection(logText, "Current State", state)
	entry := "### " + today() + " (checkpoint)\n\nCompleted:\n\n" + doneVal +
		"\n\nPending:\n\n" + pendingVal +
		"\n\nNext:\n\n" + nextVal +
		"\n\nResult:\n\ncheckpoint\n"
	activity := strings.TrimRight(section(logText, "Recent Activity"), " \t\r\n")
	logText = progSetSection(logText, "Recent Activity", activity+"\n\n"+entry)
	write(logPath, logText)
	return text
}

func progParseArgs(args []string) (map[string]string, []string) {
	flags := make(map[string]string)
	var pos []string
	for i := 0; i < len(args); i++ {
		a := args[i]
		if strings.HasPrefix(a, "--") {
			key := a[2:]
			if k, v, ok := strings.Cut(key, "="); ok {
				flags[k] = v
			} else if i+1 < len(args) {
				flags[key] = args[i+1]
				i++
			}
		} else {
			pos = append(pos, a)
		}
	}
	return flags, pos
}

func progress(cmd string, args []string) {
	switch cmd {
	case "start", "done", "block", "next", "checkpoint":
	default:
		fail("Unknown progress action %q. Expected one of [start done block next checkpoint].", cmd)
	}
	name := lcCurrent()
	if name == "" {
		fail("No active scope. Open one with `planscope open` first.")
	}
	dir := scopeDir(name)
	planPath := filepath.Join(dir, "PLAN.md")
	text := read(planPath)
	if text == "" {
		fail("Missing or empty PLAN.md")
	}
	flags, pos := progParseArgs(args)

	switch cmd {
	case "start":
		taskRaw := ""
		if len(pos) > 0 {
			taskRaw = pos[0]
		}
		text = progStart(text, progTaskID(taskRaw))
		write(planPath, text)
	case "done":
		taskRaw := ""
		if len(pos) > 0 {
			taskRaw = pos[0]
		}
		text = progDone(text, progTaskID(taskRaw))
		write(planPath, text)
	case "block":
		reason := strings.TrimSpace(flags["reason"])
		if reason == "" {
			fail("block requires a non-empty reason.")
		}
		if len(pos) > 0 && strings.TrimSpace(pos[0]) != "" {
			progFindTask(text, progTaskID(pos[0]))
		}
		text = progSetSection(text, "Blockers", reason)
		write(planPath, text)
	case "next":
		nextAction := strings.TrimSpace(flags["next"])
		if nextAction == "" {
			nextAction = strings.TrimSpace(strings.Join(pos, " "))
		}
		if nextAction == "" {
			fail("next requires a non-empty next action.")
		}
		text = progSetSection(text, "Next Action", nextAction)
		write(planPath, text)
	case "checkpoint":
		nextAction := strings.TrimSpace(flags["next"])
		if nextAction != "" {
			text = progSetSection(text, "Next Action", nextAction)
		}
		progRecordCheckpoint(dir, text, nextAction, strings.TrimSpace(flags["done"]), strings.TrimSpace(flags["pending"]))
	}

	syncIndex()
	fmt.Printf("Recorded progress (%s) for %s; closeout left to human review.\n", cmd, name)
}
