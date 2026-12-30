package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"time"
)

const (
	viewBriefMaxLines      = 65
	viewBriefMaxChars      = 4000
	viewQueryMaxChars      = 6000
	viewBriefJSONMaxChars  = 6000
	viewTasksJSONMaxChars  = 12000
	viewArchiveListMax     = 50
	viewArchiveShowMax     = 6000
	viewArchiveSearchMax   = 5
	viewArchiveExcerptChar = 500
)

type viewBudget struct {
	remaining int
	lines     int
	parts     []string
}

func viewNewBudget(chars, lines int) *viewBudget {
	return &viewBudget{remaining: chars, lines: lines}
}

func viewCountRunes(s string) int { return len([]rune(s)) }

func (b *viewBudget) add(text string) bool {
	cost := viewCountRunes(text) + 1
	if cost > b.remaining {
		return false
	}
	if b.lines != 0 {
		count := strings.Count(text, "\n") + 1
		if count > b.lines {
			return false
		}
		b.lines -= count
		if b.lines == 0 {
			b.remaining = 0
		}
	}
	b.remaining -= cost
	b.parts = append(b.parts, text)
	return true
}

func (b *viewBudget) render() string { return strings.Join(b.parts, "\n") }

func viewClip(s string, size int) string {
	r := []rune(s)
	if len(r) <= size {
		return s
	}
	if size <= 3 {
		if size <= 0 {
			return ""
		}
		return string(r[:size])
	}
	return strings.TrimRight(string(r[:size-3]), " \t\r\n") + "..."
}

func viewIsPlaceholder(s string) bool {
	return strings.HasPrefix(s, "[") && strings.HasSuffix(s, "]")
}

func viewFirstValue(body string) string {
	for _, line := range strings.Split(body, "\n") {
		s := strings.TrimSpace(line)
		if s != "" && !viewIsPlaceholder(s) {
			return s
		}
	}
	return ""
}

// viewSection mirrors core.section_body: finds a heading of any level whose title
// equals heading, returning trimmed lines until the next heading of same/higher level.
func viewSection(text, heading string) string {
	lines := strings.Split(text, "\n")
	start, level := -1, 0
	for i, raw := range lines {
		line := strings.TrimRight(raw, "\r")
		stripped := strings.TrimSpace(line)
		if !strings.HasPrefix(stripped, "#") {
			continue
		}
		hashes := len(stripped) - len(strings.TrimLeft(stripped, "#"))
		title := strings.TrimSpace(stripped[hashes:])
		if start == -1 {
			if title == heading {
				start = i + 1
				level = hashes
			}
		} else if hashes <= level {
			return strings.TrimSpace(strings.Join(lines[start:i], "\n"))
		}
	}
	if start == -1 {
		return ""
	}
	return strings.TrimSpace(strings.Join(lines[start:], "\n"))
}

func viewWorkingValue(text, heading string) string {
	var parts []string
	for _, line := range strings.Split(viewSection(text, heading), "\n") {
		s := strings.TrimSpace(line)
		if s != "" && !viewIsPlaceholder(s) {
			parts = append(parts, s)
		}
	}
	return strings.Join(parts, " ")
}

func viewConstraints(indexText string) []string {
	items := []string{}
	for _, line := range strings.Split(viewSection(indexText, "Critical Constraints"), "\n") {
		s := strings.TrimSpace(line)
		if s == "" {
			continue
		}
		if strings.HasPrefix(s, "- [") && strings.HasSuffix(s, "]") {
			continue
		}
		if viewIsPlaceholder(s) {
			continue
		}
		items = append(items, s)
	}
	return items
}

type viewIndex struct {
	activeRelease string
	currentFocus  string
	currentPhase  string
	nextAction    string
	blockers      string
	constraints   []string
}

func viewParseIndex(text string) viewIndex {
	activeBody := viewSection(text, "Active Release")
	var activeLines []string
	for _, l := range strings.Split(activeBody, "\n") {
		if s := strings.TrimSpace(l); s != "" {
			activeLines = append(activeLines, s)
		}
	}
	activeRelease, releasePath := "", ""
	for i, line := range activeLines {
		if viewIsPlaceholder(line) {
			continue
		}
		if line == "Path:" && i+1 < len(activeLines) {
			cand := strings.TrimRight(activeLines[i+1], "/")
			if !viewIsPlaceholder(cand) {
				releasePath = cand
			}
			continue
		}
		if activeRelease == "" && line != "Path:" && line != releasePath {
			activeRelease = line
		}
	}
	return viewIndex{
		activeRelease: activeRelease,
		currentFocus:  viewFirstValue(viewSection(text, "Current Focus")),
		currentPhase:  viewFirstValue(viewSection(text, "Current Phase")),
		nextAction:    viewWorkingValue(text, "Next Action"),
		blockers:      viewWorkingValue(text, "Current Blockers"),
		constraints:   viewConstraints(text),
	}
}

type viewPhase struct {
	heading string
	status  string
	body    string
}

type viewPlan struct {
	status       string
	currentPhase string
	currentTask  string
	nextAction   string
	blockers     string
	objective    string
	recentErrors []string
	phases       []viewPhase
}

var viewStatusRe = regexp.MustCompile(`Status:\s*\n?(\S+)`)
var viewPhaseHeadRe = regexp.MustCompile(`(?m)^###\s+(\S.*)$`)
var viewAnyH2H3Re = regexp.MustCompile(`(?m)^#{2,3}\s`)

func viewParsePlan(text string) viewPlan {
	p := viewPlan{
		status:     viewFirstValue(viewSection(text, "Status")),
		nextAction: viewWorkingValue(text, "Next Action"),
		blockers:   viewWorkingValue(text, "Blockers"),
	}
	curLines := []string{}
	for _, l := range strings.Split(viewSection(text, "Current"), "\n") {
		if s := strings.TrimSpace(l); s != "" {
			curLines = append(curLines, s)
		}
	}
	for i, line := range curLines {
		if line == "Phase:" && i+1 < len(curLines) {
			p.currentPhase = curLines[i+1]
		} else if line == "Task:" && i+1 < len(curLines) {
			p.currentTask = curLines[i+1]
		}
	}
	var objLines []string
	for _, l := range strings.Split(viewSection(text, "Objective"), "\n") {
		if s := strings.TrimSpace(l); s != "" && !viewIsPlaceholder(s) {
			objLines = append(objLines, s)
		}
	}
	p.objective = strings.Join(objLines, " ")
	for _, line := range strings.Split(viewSection(text, "Recent Errors"), "\n") {
		s := strings.TrimSpace(line)
		if s == "" || strings.EqualFold(s, "none") || strings.EqualFold(s, "none.") || viewIsPlaceholder(s) {
			continue
		}
		p.recentErrors = append(p.recentErrors, s)
	}

	matches := viewPhaseHeadRe.FindAllStringSubmatchIndex(text, -1)
	for _, m := range matches {
		heading := strings.TrimSpace(text[m[2]:m[3]])
		// body ends at next heading of level <= 3
		bodyStart := m[1]
		bodyEnd := len(text)
		if loc := viewAnyH2H3Re.FindStringIndex(text[bodyStart:]); loc != nil {
			bodyEnd = bodyStart + loc[0]
		}
		body := strings.TrimSpace(text[bodyStart:bodyEnd])
		status := ""
		if sm := viewStatusRe.FindStringSubmatch(body); sm != nil {
			status = strings.TrimSpace(sm[1])
		}
		p.phases = append(p.phases, viewPhase{heading: heading, status: status, body: body})
	}
	return p
}

func viewSelectActivePhase(p viewPlan) (string, string) {
	if len(p.phases) == 0 {
		return "", ""
	}
	target := strings.TrimSpace(p.currentPhase)
	if target != "" {
		for _, ph := range p.phases {
			if ph.heading == target || strings.HasPrefix(ph.heading, target+" ") {
				return ph.heading, ph.body
			}
		}
	}
	for _, st := range []string{"in_progress", "pending"} {
		for _, ph := range p.phases {
			if ph.status == st {
				return ph.heading, ph.body
			}
		}
	}
	last := p.phases[len(p.phases)-1]
	return last.heading, last.body
}

func viewDrift(ix viewIndex, p viewPlan) bool {
	pairs := [][2]string{
		{p.currentPhase, ix.currentPhase},
		{p.currentTask, ix.currentFocus},
		{p.nextAction, ix.nextAction},
		{p.blockers, ix.blockers},
	}
	for _, pr := range pairs {
		if pr[0] != "" && pr[0] != pr[1] {
			return true
		}
	}
	return false
}

var viewVersionRe = regexp.MustCompile(`^v\d+\.\d+(?:\.\d+)?$`)
var viewSlugRe = regexp.MustCompile(`^[a-z0-9][a-z0-9-]{1,40}$`)

func viewValidScopeName(name string) bool {
	if viewVersionRe.MatchString(name) {
		return true
	}
	return name != "none" && viewSlugRe.MatchString(name)
}

func viewOr(s, fallback string) string {
	if s != "" {
		return s
	}
	return fallback
}

func viewRunGit(args ...string) (string, bool) {
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, "git", args...)
	var out bytes.Buffer
	cmd.Stdout = &out
	cmd.Stderr = &bytes.Buffer{}
	if err := cmd.Run(); err != nil {
		return "", false
	}
	return out.String(), true
}

func viewGitLines() []string {
	out := []string{}
	st, ok := viewRunGit("status", "-sb")
	if !ok {
		return out
	}
	var statusLines []string
	for _, l := range strings.Split(st, "\n") {
		if strings.TrimSpace(l) != "" {
			statusLines = append(statusLines, strings.TrimRight(l, "\r"))
		}
	}
	if len(statusLines) > 0 {
		out = append(out, "Git:")
		limit := len(statusLines)
		if limit > 5 {
			limit = 5
		}
		for _, l := range statusLines[:limit] {
			out = append(out, "  "+l)
		}
		if len(statusLines) > 5 {
			out = append(out, fmt.Sprintf("  ... (+%d more)", len(statusLines)-5))
		}
	}
	lg, _ := viewRunGit("log", "-n", "3", "--oneline")
	for _, l := range strings.Split(lg, "\n") {
		if strings.TrimSpace(l) != "" {
			out = append(out, "  commit: "+strings.TrimRight(l, "\r"))
		}
	}
	return out
}

func viewPausedAvailable() bool {
	entries, err := os.ReadDir(filepath.Join(".planning", "suspended"))
	if err != nil {
		return false
	}
	for _, e := range entries {
		if e.Type()&os.ModeSymlink == 0 {
			return true
		}
	}
	return len(entries) > 0
}

func viewLoadActivePlan(ix viewIndex) (*viewPlan, string, bool) {
	name := active()
	if name == "" {
		name = ix.activeRelease
	}
	if name == "" || name == "none" {
		return nil, "", false
	}
	dir := scopeDir(name)
	planPath := filepath.Join(dir, "PLAN.md")
	if !exists(planPath) {
		fail("Active PLAN.md missing. Run: planscope doctor")
	}
	p := viewParsePlan(read(planPath))
	return &p, name, true
}

func viewWarnings(ix viewIndex, p *viewPlan, heading string, selected string, tasks []string) []string {
	warnings := []string{}
	if viewDrift(ix, *p) {
		warnings = append(warnings, "INDEX is stale. Run: planscope sync")
	}
	if p.status != "complete" {
		if p.nextAction == "" {
			warnings = append(warnings, "Set Next Action in PLAN.md.")
		}
		if p.currentPhase == "Closeout" && p.currentTask == "Closeout" {
			return warnings
		}
		if selected == "" {
			warnings = append(warnings, "Current task not found in active phase. Review PLAN.md.")
		}
		if p.currentPhase == "" || !(heading == p.currentPhase || strings.HasPrefix(heading, p.currentPhase+" ")) {
			warnings = append(warnings, "Current phase not found. Review PLAN.md.")
		} else {
			for _, ph := range p.phases {
				if ph.heading == heading && ph.status == "complete" {
					warnings = append(warnings, "Current phase already complete. Update PLAN.md.")
					break
				}
			}
		}
		inProg := 0
		for _, ph := range p.phases {
			if ph.status == "in_progress" {
				inProg++
			}
		}
		if inProg > 1 {
			warnings = append(warnings, "Multiple phases in progress. Review PLAN.md.")
		}
	}
	return warnings
}

var viewCheckedRe = regexp.MustCompile(`^-\s+\[[xX]\]`)
var viewCurrentRe = regexp.MustCompile(`^-\s+(?:\[[ xX]\]\s+)?`)

func viewActiveTasks(p viewPlan) (tasks, pending, upcoming []string, heading, selected string) {
	heading, body := viewSelectActivePhase(p)
	for _, line := range strings.Split(body, "\n") {
		t := strings.TrimSpace(line)
		if strings.HasPrefix(t, "- ") {
			tasks = append(tasks, t)
			if !viewCheckedRe.MatchString(t) {
				pending = append(pending, t)
			}
		}
	}
	cur := "?"
	if f := strings.Fields(p.currentTask); len(f) > 0 {
		cur = f[0]
	}
	pat := regexp.MustCompile(viewCurrentRe.String() + regexp.QuoteMeta(cur) + `\b`)
	for _, t := range tasks {
		if pat.MatchString(t) {
			selected = t
			break
		}
	}
	for _, t := range pending {
		if t != selected {
			upcoming = append(upcoming, t)
		}
	}
	return tasks, pending, upcoming, heading, selected
}

func viewMarshal(v any) string {
	var buf bytes.Buffer
	enc := json.NewEncoder(&buf)
	enc.SetEscapeHTML(false)
	if err := enc.Encode(v); err != nil {
		fail("JSON encode failed: %v", err)
	}
	return strings.TrimRight(buf.String(), "\n")
}

func viewBriefJSON(wantGit bool) {
	indexPath := filepath.Join(".planning", "INDEX.md")
	if !exists(indexPath) {
		fail("Missing INDEX.md. Run: planscope doctor")
	}
	ixText := read(indexPath)
	ix := viewParseIndex(ixText)
	mode := "full"
	if localMode() {
		mode = "local"
	}
	payload := map[string]any{
		"scope":       nil,
		"mode":        mode,
		"next_action": viewClip(viewOr(ix.nextAction, "(none recorded)"), 500),
		"constraints": []string{},
	}
	cons := payload["constraints"].([]string)
	for i, c := range ix.constraints {
		if i >= 5 {
			break
		}
		cons = append(cons, viewClip(c, 150))
	}
	payload["constraints"] = cons

	p, name, ok := viewLoadActivePlan(ix)
	if ok && p != nil {
		kind := "task"
		if viewVersionRe.MatchString(name) {
			kind = "release"
		}
		tasks, pending, upcoming, heading, selected := viewActiveTasks(*p)
		if upcoming == nil {
			upcoming = []string{}
		}
		upOut := []string{}
		for i, u := range upcoming {
			if i >= 5 {
				break
			}
			upOut = append(upOut, viewClip(u, 180))
		}
		comp := []string{}
		for _, ph := range p.phases {
			if ph.status == "complete" {
				comp = append(comp, viewClip(strings.Fields(ph.heading)[0], 60))
			}
		}
		if len(comp) > 20 {
			comp = comp[:20]
		}
		errs := []string{}
		start := len(p.recentErrors) - 3
		if start < 0 {
			start = 0
		}
		for _, e := range p.recentErrors[start:] {
			errs = append(errs, viewClip(e, 160))
		}
		sp := name
		payload["scope"] = sp
		payload["kind"] = kind
		payload["status"] = viewClip(viewOr(p.status, "?"), 40)
		payload["objective"] = viewClip(p.objective, 240)
		payload["current_phase"] = viewClip(viewOr(p.currentPhase, "?"), 100)
		payload["current_task"] = viewClip(viewOr(p.currentTask, "?"), 180)
		payload["next_action"] = viewClip(viewOr(p.nextAction, "(none recorded)"), 500)
		payload["blockers"] = viewClip(viewOr(p.blockers, "None."), 500)
		payload["active_phase"] = viewClip(heading, 120)
		payload["upcoming_tasks"] = upOut
		payload["tasks_done"] = len(tasks) - len(pending)
		payload["tasks_total"] = len(tasks)
		payload["completed_phases"] = comp
		payload["recent_errors"] = errs
		payload["warnings"] = viewWarnings(ix, p, heading, selected, tasks)
	} else {
		payload["paused_available"] = viewPausedAvailable()
	}
	if wantGit {
		g := []string{}
		for _, line := range viewGitLines() {
			g = append(g, viewClip(line, 160))
		}
		payload["git"] = g
	}
	encoded := viewMarshal(payload)
	for _, key := range []string{"git", "recent_errors", "upcoming_tasks", "completed_phases", "constraints", "objective", "active_phase"} {
		if viewCountRunes(encoded) < viewBriefJSONMaxChars {
			break
		}
		payload["truncated"] = true
		delete(payload, key)
		encoded = viewMarshal(payload)
	}
	if viewCountRunes(encoded) >= viewBriefJSONMaxChars {
		for _, k := range []string{"next_action", "blockers", "current_task", "current_phase"} {
			if s, ok := payload[k].(string); ok {
				payload[k] = viewClip(s, 120)
			}
		}
		encoded = viewMarshal(payload)
	}
	fmt.Println(encoded)
}

func viewBriefText(wantGit bool) {
	indexPath := filepath.Join(".planning", "INDEX.md")
	if !exists(indexPath) {
		fail("Missing INDEX.md. Run: planscope doctor")
	}
	ix := viewParseIndex(read(indexPath))
	mode := "full"
	if localMode() {
		mode = "local"
	}
	p, name, ok := viewLoadActivePlan(ix)
	var all []string
	constraintsLines := func() []string {
		var out []string
		if len(ix.constraints) > 0 {
			out = append(out, "Constraints:")
			for i, item := range ix.constraints {
				if i >= 5 {
					break
				}
				out = append(out, "  "+viewClip(item, 150))
			}
			if len(ix.constraints) > 5 {
				out = append(out, "  ... more constraints in INDEX.md")
			}
		}
		return out
	}
	if ok && p != nil {
		kind := "task"
		if viewVersionRe.MatchString(name) {
			kind = "release"
		}
		all = append(all, fmt.Sprintf("Scope: %s %s (mode: %s, status: %s)", kind, viewClip(name, 100), mode, viewClip(viewOr(p.status, "?"), 40)))
		_, _, upcoming, heading, selected := viewActiveTasks(*p)
		all = append(all, fmt.Sprintf("Current: %s / %s", viewClip(viewOr(p.currentPhase, "?"), 100), viewClip(viewOr(p.currentTask, "?"), 180)))
		if selected != "" {
			all = append(all, "  "+viewClip(selected, 180))
		}
		all = append(all,
			"Next Action: "+viewClip(viewOr(p.nextAction, "(none recorded)"), 500),
			"Blockers: "+viewClip(viewOr(p.blockers, "None."), 500),
		)
		for _, w := range viewWarnings(ix, p, heading, selected, nil) {
			all = append(all, "WARN: "+w)
		}
		if p.objective != "" {
			all = append(all, "Objective: "+viewClip(p.objective, 240))
		}
		all = append(all, constraintsLines()...)
		if len(p.recentErrors) > 0 {
			all = append(all, "Recent Errors:")
			start := len(p.recentErrors) - 3
			if start < 0 {
				start = 0
			}
			for _, e := range p.recentErrors[start:] {
				all = append(all, "  "+viewClip(e, 160))
			}
			if len(p.recentErrors) > 3 {
				all = append(all, "  ... older errors omitted")
			}
		}
		if heading != "" {
			all = append(all, "Active phase: "+viewClip(heading, 120))
			for i, u := range upcoming {
				if i >= 5 {
					break
				}
				all = append(all, "  "+viewClip(u, 180))
			}
			if len(upcoming) > 5 {
				all = append(all, fmt.Sprintf("  ... (+%d more tasks; see PLAN.md)", len(upcoming)-5))
			}
			// recompute progress from full active phase task list
			tasks, pending, _, _, _ := viewActiveTasks(*p)
			all = append(all, fmt.Sprintf("Progress: %d/%d tasks complete", len(tasks)-len(pending), len(tasks)))
		}
		var comp []string
		for _, ph := range p.phases {
			if ph.status == "complete" {
				comp = append(comp, viewClip(strings.Fields(ph.heading)[0], 60))
			}
		}
		if len(comp) > 0 {
			all = append(all, "Completed phases: "+viewClip(strings.Join(comp, ", "), 100))
		}
	} else {
		all = append(all,
			fmt.Sprintf("Scope: none (mode: %s)", mode),
			"Next Action: "+viewClip(viewOr(ix.nextAction, "(none recorded)"), 500),
		)
		if viewPausedAvailable() {
			all = append(all, "Paused work available. Run: planscope status --suspended")
		}
		all = append(all, constraintsLines()...)
	}
	if wantGit {
		for _, line := range viewGitLines() {
			all = append(all, viewClip(line, 160))
		}
	}
	marker := "... brief truncated; inspect source for details."
	budget := viewNewBudget(viewBriefMaxChars-viewCountRunes(marker)-1, viewBriefMaxLines-1)
	for _, line := range all {
		if !budget.add(line) {
			fmt.Println(budget.render())
			fmt.Println(marker)
			return
		}
	}
	fmt.Println(budget.render())
}

func viewQuerySections(text, term, prefix string) []string {
	needle := strings.ToLower(term)
	var blocks []string
	var curLines []string
	open := false
	for _, raw := range strings.Split(text, "\n") {
		line := strings.TrimRight(raw, "\r")
		if strings.HasPrefix(line, prefix) {
			if open {
				blocks = append(blocks, strings.TrimSpace(strings.Join(curLines, "\n")))
			}
			open = true
			curLines = []string{line}
		} else if open {
			if prefix == "### " && strings.HasPrefix(line, "## ") {
				blocks = append(blocks, strings.TrimSpace(strings.Join(curLines, "\n")))
				open = false
			} else {
				curLines = append(curLines, line)
			}
		}
	}
	if open {
		blocks = append(blocks, strings.TrimSpace(strings.Join(curLines, "\n")))
	}
	out := []string{}
	for _, b := range blocks {
		if strings.Contains(strings.ToLower(b), needle) {
			out = append(out, b)
		}
	}
	return out
}

func viewRank(block, term string) int {
	first := strings.SplitN(block, "\n", 2)[0]
	heading := strings.ToLower(strings.TrimLeft(first, "# "))
	if strings.HasPrefix(heading, term) {
		if len(heading) == len(term) || strings.ContainsRune(" \t:：.,;)", rune(heading[len(term)])) {
			return 0
		}
	}
	titleRe := regexp.MustCompile(`(?im)^Title:\s*(.+)$`)
	if strings.Contains(heading, term) {
		return 1
	}
	if m := titleRe.FindStringSubmatch(block); m != nil && strings.Contains(strings.ToLower(m[1]), term) {
		return 1
	}
	return 2
}

func viewExcerpt(block, needle string) string {
	prefix := viewClip(block, 1200)
	if viewCountRunes(block) <= 1200 || strings.Contains(strings.ToLower(prefix), needle) {
		return prefix
	}
	heading := viewClip(strings.SplitN(block, "\n", 2)[0], 150)
	loc := strings.Index(strings.ToLower(block), needle)
	if loc < 0 {
		return prefix
	}
	matchRune := viewCountRunes(block[:loc])
	start := matchRune - 100
	minStart := viewCountRunes(heading)
	if start < minStart {
		start = minStart
	}
	r := []rune(block)
	lead := heading + "\n... "
	return lead + viewClip(string(r[start:]), 1200-viewCountRunes(lead))
}

func viewPyRepr(s string) string {
	if !strings.Contains(s, "'") {
		return "'" + s + "'"
	}
	return strconv.Quote(s)
}

func viewQuery(args []string) {
	scope := "active"
	limit, offset := 5, 0
	var pos []string
	for i := 0; i < len(args); i++ {
		a := args[i]
		val := func() string {
			if eq := strings.IndexByte(a, '='); eq >= 0 {
				return a[eq+1:]
			}
			if i+1 < len(args) {
				i++
				return args[i]
			}
			return ""
		}
		switch {
		case a == "--scope" || strings.HasPrefix(a, "--scope="):
			scope = val()
		case a == "--limit" || strings.HasPrefix(a, "--limit="):
			fmt.Sscanf(val(), "%d", &limit)
		case a == "--offset" || strings.HasPrefix(a, "--offset="):
			fmt.Sscanf(val(), "%d", &offset)
		default:
			pos = append(pos, a)
		}
	}
	term := ""
	if len(pos) > 0 {
		term = strings.TrimSpace(pos[0])
	}
	if term == "" {
		fail("Query term cannot be empty.")
	}
	if limit < 1 || offset < 0 {
		fail("--limit must be positive and --offset non-negative")
	}
	if scope != "active" && scope != "project" && scope != "all" {
		fail("Invalid --scope: %s", scope)
	}
	type match struct{ source, block string }
	var matches []match
	name := active()
	if scope == "active" || scope == "all" {
		if name != "" {
			kp := filepath.Join(scopeDir(name), "KNOWLEDGE.md")
			if exists(kp) {
				rel := filepath.ToSlash(filepath.Join("releases", name, "KNOWLEDGE.md"))
				for _, b := range viewQuerySections(read(kp), term, "## ") {
					matches = append(matches, match{rel, b})
				}
			}
		} else if scope == "active" {
			fmt.Println("No active scope to query.")
			return
		}
	}
	if scope == "project" || scope == "all" {
		pp := filepath.Join(".planning", "PROJECT.md")
		if exists(pp) {
			text := read(pp)
			for _, b := range viewQuerySections(text, term, "### ") {
				matches = append(matches, match{"PROJECT.md", b})
			}
			for _, h := range []string{"Authority Map", "Cross-Release Constraints", "Stable Context"} {
				body := viewSection(text, h)
				if body != "" && strings.Contains(strings.ToLower(h+"\n"+body), strings.ToLower(term)) {
					matches = append(matches, match{"PROJECT.md", "## " + h + "\n\n" + body})
				}
			}
		} else if scope == "project" {
			fmt.Println("PROJECT.md not present (local mode or not initialized).")
			return
		}
	}
	label := viewClip(viewPyRepr(term), 120)
	if len(matches) == 0 {
		fmt.Printf("No matches for %s in scope=%s.\n", label, scope)
		return
	}
	needle := strings.ToLower(term)
	sort.SliceStable(matches, func(i, j int) bool {
		return viewRank(matches[i].block, needle) < viewRank(matches[j].block, needle)
	})
	budget := viewNewBudget(viewQueryMaxChars-320, 0)
	shownEnd := offset
	count := len(matches)
	if offset < count {
		upper := offset + limit
		if upper > count {
			upper = count
		}
		for _, m := range matches[offset:upper] {
			if !budget.add(fmt.Sprintf("--- %s ---\n%s", m.source, viewExcerpt(m.block, needle))) {
				break
			}
			shownEnd++
		}
	}
	if shownEnd == offset {
		fmt.Printf("Found %d match(es); no results at this offset.\n", count)
		return
	}
	fmt.Printf("Found %d match(es) for %s in scope=%s. Showing %d-%d:\n", count, label, scope, offset+1, shownEnd)
	fmt.Println(budget.render())
	if shownEnd < count {
		fmt.Printf("%d more matches. Repeat query with --offset %d\n", count-shownEnd, shownEnd)
	}
}

func viewMinInt(a, b int) int {
	if a < b {
		return a
	}
	return b
}

type viewTaskItem struct {
	ID    string `json:"id"`
	Text  string `json:"text"`
	Done  bool   `json:"done"`
	Phase string `json:"phase"`
}

func viewTasksJSON() {
	ix := viewParseIndex(read(filepath.Join(".planning", "INDEX.md")))
	p, name, ok := viewLoadActivePlan(ix)
	scopeVal := any(nil)
	if ok && p != nil {
		sp := name
		scopeVal = sp
	}
	cp, ct := "", ""
	if p != nil {
		cp = viewClip(p.currentPhase, 100)
		ct = viewClip(p.currentTask, 180)
	}
	result := map[string]any{
		"scope":         scopeVal,
		"current_phase": cp,
		"current_task":  ct,
		"total":         0,
		"truncated":     false,
		"tasks":         []viewTaskItem{},
	}
	if p == nil {
		fmt.Println(viewMarshal(result))
		return
	}
	re := regexp.MustCompile(`^-\s+\[([ xX])\]\s+(\S+)?\s*(.*)$`)
	allTasks := []viewTaskItem{}
	for _, ph := range p.phases {
		for _, line := range strings.Split(ph.body, "\n") {
			m := re.FindStringSubmatch(strings.TrimSpace(line))
			if m == nil {
				continue
			}
			id := ""
			if m[2] != "" {
				id = viewClip(m[2], 40)
			}
			phaseID := ph.heading
			if f := strings.Fields(ph.heading); len(f) > 0 {
				phaseID = f[0]
			}
			allTasks = append(allTasks, viewTaskItem{
				ID:    id,
				Text:  viewClip(strings.Join(strings.Fields(m[3]), " "), 200),
				Done:  strings.ToLower(m[1]) == "x",
				Phase: viewClip(phaseID, 40),
			})
		}
	}
	result["total"] = len(allTasks)
	kept := []viewTaskItem{}
	limit := len(allTasks)
	if limit > 100 {
		limit = 100
	}
	for _, item := range allTasks[:limit] {
		kept = append(kept, item)
		cand := map[string]any{
			"scope": result["scope"], "current_phase": cp, "current_task": ct,
			"total": len(allTasks), "truncated": len(kept) < len(allTasks), "tasks": kept,
		}
		if viewCountRunes(viewMarshal(cand)) > viewTasksJSONMaxChars {
			kept = kept[:len(kept)-1]
			break
		}
	}
	result["tasks"] = kept
	result["truncated"] = len(kept) < len(allTasks)
	fmt.Println(viewMarshal(result))
}

func viewArchiveDirs() []string {
	root := filepath.Join(".planning", "archive")
	entries, err := os.ReadDir(root)
	if err != nil {
		return nil
	}
	var out []string
	for _, e := range entries {
		if e.Type()&os.ModeSymlink != 0 || !e.IsDir() {
			continue
		}
		if !viewValidScopeName(e.Name()) {
			continue
		}
		out = append(out, e.Name())
	}
	return out
}

func viewArchiveList() {
	dirs := viewArchiveDirs()
	type item struct {
		Name      string   `json:"name"`
		Files     []string `json:"files"`
		Objective string   `json:"objective"`
	}
	items := []item{}
	allowed := map[string]bool{"PLAN.md": true, "KNOWLEDGE.md": true, "LOG.md": true, "SUMMARY.md": true}
	limit := viewMinInt(len(dirs), viewArchiveListMax)
	for _, name := range dirs[:limit] {
		dir := filepath.Join(".planning", "archive", name)
		files := []string{}
		entries, _ := os.ReadDir(dir)
		for _, e := range entries {
			if e.Type()&os.ModeSymlink == 0 && e.Type().IsRegular() && allowed[e.Name()] {
				files = append(files, e.Name())
			}
		}
		sort.Strings(files)
		obj := ""
		sp := filepath.Join(dir, "SUMMARY.md")
		if exists(sp) {
			obj = viewClip(viewFirstValue(viewSection(read(sp), "Objective")), 160)
		}
		items = append(items, item{Name: name, Files: files, Objective: obj})
	}
	fmt.Println(viewMarshal(map[string]any{
		"total": len(dirs), "truncated": len(dirs) > viewArchiveListMax, "archives": items,
	}))
}

func viewArchiveFind(term string) string {
	name := strings.TrimSpace(term)
	if !viewValidScopeName(name) {
		fail("Invalid scope %q. Expected a version (vX.Y / vX.Y.Z) or a lowercase task slug.", name)
	}
	for _, d := range viewArchiveDirs() {
		if d == name {
			return filepath.Join(".planning", "archive", name)
		}
	}
	fail("Archived scope not found: %s", name)
	return ""
}

func viewArchiveShow(term string) {
	dir := viewArchiveFind(term)
	name := filepath.Base(dir)
	summary := ""
	if sp := filepath.Join(dir, "SUMMARY.md"); exists(sp) {
		summary = viewClip(read(sp), 4000)
	}
	status, objective := "", ""
	if pp := filepath.Join(dir, "PLAN.md"); exists(pp) {
		p := viewParsePlan(read(pp))
		status = viewClip(p.status, 40)
		objective = viewClip(p.objective, 240)
	}
	if summary == "" && objective == "" {
		fail("Archive has no readable SUMMARY.md or PLAN.md: %s", name)
	}
	truncated := viewCountRunes(summary) >= 4000
	for {
		payload := map[string]any{
			"name": name, "status": status, "objective": objective,
			"summary": summary, "truncated": truncated,
		}
		if viewCountRunes(viewMarshal(payload)) <= viewArchiveShowMax || summary == "" {
			fmt.Println(viewMarshal(payload))
			return
		}
		nextLen := viewCountRunes(summary) - 500
		if nextLen < 200 {
			nextLen = 200
		}
		summary = viewClip(summary, nextLen)
		truncated = true
	}
}

func viewSectionExcerpt(text, term string) string {
	sections := viewQuerySections(text, term, "## ")
	if len(sections) > 0 {
		return viewClip(sections[0], viewArchiveExcerptChar)
	}
	needle := strings.ToLower(term)
	for _, line := range strings.Split(text, "\n") {
		if strings.Contains(strings.ToLower(line), needle) {
			return viewClip(strings.TrimSpace(line), viewArchiveExcerptChar)
		}
	}
	return ""
}

func viewArchiveSearch(term string) {
	query := strings.TrimSpace(term)
	if query == "" {
		fail("Archive search requires a non-empty term.")
	}
	type res struct {
		Name    string `json:"name"`
		File    string `json:"file"`
		Excerpt string `json:"excerpt"`
	}
	results := []res{}
	for _, name := range viewArchiveDirs() {
		dir := filepath.Join(".planning", "archive", name)
		for _, fn := range []string{"SUMMARY.md", "PLAN.md"} {
			p := filepath.Join(dir, fn)
			if !exists(p) {
				continue
			}
			ex := viewSectionExcerpt(read(p), query)
			if ex != "" {
				results = append(results, res{Name: name, File: fn, Excerpt: ex})
				break
			}
		}
		if len(results) >= viewArchiveSearchMax {
			break
		}
	}
	fmt.Println(viewMarshal(map[string]any{"term": viewClip(query, 100), "results": results}))
}

func views(cmd string, args []string) {
	switch cmd {
	case "brief":
		gitFlag, jsonFlag := false, false
		for _, a := range args {
			switch a {
			case "--git":
				gitFlag = true
			case "--json":
				jsonFlag = true
			}
		}
		if jsonFlag {
			viewBriefJSON(gitFlag)
		} else {
			viewBriefText(gitFlag)
		}
	case "query":
		viewQuery(args)
	case "tasks":
		viewTasksJSON()
	case "archive":
		op, term := "", ""
		for _, a := range args {
			if strings.HasPrefix(a, "--") {
				continue
			}
			if op == "" {
				op = a
			} else if term == "" {
				term = a
			}
		}
		switch op {
		case "list":
			viewArchiveList()
		case "show":
			viewArchiveShow(term)
		case "search":
			viewArchiveSearch(term)
		default:
			if op == "" {
				op = "(none)"
			}
			fail("Unknown archive operation: %s", op)
		}
	default:
		fail("Unknown view command: %s", cmd)
	}
}
