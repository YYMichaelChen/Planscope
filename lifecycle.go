package main

import (
	"encoding/json"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
)

const lcPlanning = ".planning"

var (
	lcVersionRE  = regexp.MustCompile(`^v\d+\.\d+(?:\.\d+)?$`)
	lcTaskRE     = regexp.MustCompile(`^[a-z0-9][a-z0-9-]{1,40}$`)
	lcPhaseHRE   = regexp.MustCompile(`(?m)^###[ \t]+(\S.*)$`)
	lcStatusRE   = regexp.MustCompile(`(?m)^Status:[ \t]*\n?(\S+)?`)
	lcCloseRE    = regexp.MustCompile(`^-\s*\[([ xX])\]\s*(.+?)\s*$`)
	lcContextMap = [][2]string{
		{"Active Plan", "PLAN"}, {"Active Knowledge", "KNOWLEDGE"}, {"Recent Log", "LOG"},
	}
)

var (
	lcReleaseCloseout = []string{
		"Acceptance criteria verified",
		"Durable findings classified",
		"Durable project rules promoted to authoritative repository sources where applicable",
		"Release evidence written to its durable destination where applicable",
		"Superseded planning copies removed or compressed",
		"PROJECT.md contains no avoidable duplicate of an authoritative project rule",
		"ROADMAP.md updated",
		"SUMMARY.md created",
	}
	lcTaskCloseout = []string{
		"Acceptance criteria verified",
		"Durable findings promoted or none needed",
		"Working state ready to clear",
	}
)

type lcPhase struct {
	heading, status, body string
}

type lcCloseItem struct {
	text    string
	checked bool
}

type lcPlan struct {
	status, phase, task, next, blockers string
	phases                              []lcPhase
	closeout                            []lcCloseItem
	hasCloseout                         bool
}

func lifecycle(cmd string, args []string) {
	switch cmd {
	case "init":
		lcInit(args)
	case "open":
		lcOpen(args)
	case "suspend":
		lcSuspend()
	case "resume":
		lcResume(args)
	case "close":
		lcClose(args)
	case "status":
		lcStatus(args)
	default:
		fail("unknown lifecycle command %q", cmd)
	}
}

func lcInit(args []string) {
	target := "."
	isLocal := false
	for _, a := range args {
		switch a {
		case "--local":
			isLocal = true
		default:
			if target != "." {
				fail("unexpected argument %q", a)
			}
			target = a
		}
	}
	planning := filepath.Join(target, ".planning")
	if exists(planning) {
		fail("%s already exists.", planning)
	}
	if err := os.MkdirAll(filepath.Join(planning, "releases"), 0o755); err != nil {
		fail("%v", err)
	}
	if err := os.Mkdir(filepath.Join(planning, "archive"), 0o755); err != nil {
		fail("%v", err)
	}
	if isLocal {
		text := lcRenderIndex(template("INDEX.md"), "", true)
		write(filepath.Join(planning, "INDEX.md"), text)
		fmt.Printf("Initialized local-mode %s\n", planning)
		cmd := exec.Command("git", "check-ignore", "-q", ".planning/")
		cmd.Dir = target
		if err := cmd.Run(); err != nil {
			if ee, ok := err.(*exec.ExitError); ok && ee.ExitCode() == 1 {
				fmt.Println("WARN: .planning/ is not ignored. Consider .git/info/exclude.")
			}
		}
		fmt.Println("Created: INDEX.md (local mode), releases/, archive/")
		fmt.Println("Next: `planscope open --task <slug>` or `planscope open vX.Y`.")
		return
	}
	for _, name := range []string{"INDEX.md", "PROJECT.md", "ROADMAP.md"} {
		write(filepath.Join(planning, name), template(name))
	}
	fmt.Printf("Initialized %s\n", planning)
	fmt.Println("Created: INDEX.md, PROJECT.md, ROADMAP.md, releases/, archive/")
	fmt.Println("Next: fill in PROJECT.md and ROADMAP.md, then `planscope open vX.Y`.")
}

func lcRequirePlanning() {
	st, err := os.Stat(lcPlanning)
	if err != nil || !st.IsDir() {
		fail("No .planning/ directory found. Run `planscope init` first.")
	}
}

func lcIsDir(p string) bool {
	st, err := os.Lstat(p)
	return err == nil && st.IsDir() && st.Mode()&os.ModeSymlink == 0
}

func lcIsFile(p string) bool {
	st, err := os.Lstat(p)
	return err == nil && st.Mode().IsRegular()
}

func lcIsLinked(p string) bool {
	st, err := os.Lstat(p)
	return err == nil && st.Mode()&(os.ModeSymlink|os.ModeIrregular) != 0
}

// lcDirs validates a scope group directory and returns sorted entry names.
func lcDirs(group string) []string {
	if lcIsLinked(group) || (exists(group) && !lcIsDir(group)) {
		fail("Expected a local directory: %s", group)
	}
	if !exists(group) {
		return nil
	}
	entries, err := os.ReadDir(group)
	if err != nil {
		fail("%v", err)
	}
	names := make([]string, 0, len(entries))
	for _, e := range entries {
		p := filepath.Join(group, e.Name())
		if lcIsLinked(p) || !lcIsDir(p) || !lcValidScope(e.Name()) {
			fail("Unexpected scope entry: %s", p)
		}
		names = append(names, e.Name())
	}
	sort.Strings(names)
	return names
}

func lcValidScope(name string) bool {
	if lcVersionRE.MatchString(name) {
		return true
	}
	return name != "none" && lcTaskRE.MatchString(name)
}

func lcValidateScope(name string) bool {
	if lcVersionRE.MatchString(name) {
		return false
	}
	if name != "none" && lcTaskRE.MatchString(name) {
		return true
	}
	fail("Invalid scope %q. Expected a version (vX.Y / vX.Y.Z) or a lowercase task slug (e.g. tauri-cutover).", name)
	return false
}

func lcValidateVersion(v string) {
	if !lcVersionRE.MatchString(v) {
		fail("Invalid version %q. Expected format: vX.Y or vX.Y.Z (e.g. v0.8, v1.1.0).", v)
	}
}

func lcValidateTask(s string) {
	if s == "none" || lcVersionRE.MatchString(s) || !lcTaskRE.MatchString(s) {
		fail("Invalid task slug %q. Expected lowercase kebab-case (2-41 chars, e.g. tauri-cutover, fix-ipc) and not a version string.", s)
	}
}

// lcSection extracts a markdown section body and reports whether it exists.
func lcSection(text, heading string) (string, bool) {
	lines := strings.Split(text, "\n")
	start, level := -1, 0
	for i, line := range lines {
		trim := strings.TrimSpace(line)
		if !strings.HasPrefix(trim, "#") {
			continue
		}
		n := len(trim) - len(strings.TrimLeft(trim, "#"))
		title := strings.TrimSpace(trim[n:])
		if start < 0 {
			if title == heading {
				start, level = i+1, n
			}
		} else if n <= level {
			return strings.TrimSpace(strings.Join(lines[start:i], "\n")), true
		}
	}
	if start < 0 {
		return "", false
	}
	return strings.TrimSpace(strings.Join(lines[start:], "\n")), true
}

func lcFirstValue(body string) string {
	for _, line := range strings.Split(body, "\n") {
		s := strings.TrimSpace(line)
		if s != "" && !(strings.HasPrefix(s, "[") && strings.HasSuffix(s, "]")) {
			return s
		}
	}
	return ""
}

func lcWorkValue(text, heading string) string {
	body, _ := lcSection(text, heading)
	parts := []string{}
	for _, line := range strings.Split(body, "\n") {
		s := strings.TrimSpace(line)
		if lcFirstValue(s) != "" {
			parts = append(parts, s)
		}
	}
	return strings.Join(parts, " ")
}

func lcParsePlan(text string) lcPlan {
	p := lcPlan{status: lcFirstValue(lcMustSection(text, "Status")),
		next: lcWorkValue(text, "Next Action"), blockers: lcWorkValue(text, "Blockers")}
	cur, _ := lcSection(text, "Current")
	lines := []string{}
	for _, l := range strings.Split(cur, "\n") {
		if s := strings.TrimSpace(l); s != "" {
			lines = append(lines, s)
		}
	}
	for i, l := range lines {
		if l == "Phase:" && i+1 < len(lines) {
			p.phase = lines[i+1]
		} else if l == "Task:" && i+1 < len(lines) {
			p.task = lines[i+1]
		}
	}
	for _, m := range lcPhaseHRE.FindAllStringSubmatchIndex(text, -1) {
		heading := strings.TrimSpace(text[m[2]:m[3]])
		body, _ := lcSection(text, heading)
		st := ""
		if sm := lcStatusRE.FindStringSubmatch(body); sm != nil {
			st = sm[1]
		}
		p.phases = append(p.phases, lcPhase{heading: heading, status: st, body: body})
	}
	if cb, ok := lcSection(text, "Closeout"); ok {
		p.hasCloseout = true
		for _, line := range strings.Split(cb, "\n") {
			if m := lcCloseRE.FindStringSubmatch(strings.TrimSpace(line)); m != nil {
				p.closeout = append(p.closeout, lcCloseItem{text: m[2], checked: m[1] != " "})
			}
		}
	}
	return p
}

func lcMustSection(text, heading string) string {
	b, _ := lcSection(text, heading)
	return b
}

func lcIndexActive(text string) (name, path string) {
	body := lcMustSection(text, "Active Release")
	lines := []string{}
	for _, l := range strings.Split(body, "\n") {
		if s := strings.TrimSpace(l); s != "" {
			lines = append(lines, s)
		}
	}
	for i, l := range lines {
		if strings.HasPrefix(l, "[") && strings.HasSuffix(l, "]") {
			continue
		}
		if l == "Path:" && i+1 < len(lines) {
			c := strings.TrimRight(lines[i+1], "/")
			if !(strings.HasPrefix(c, "[") && strings.HasSuffix(c, "]")) {
				path = c
			}
			continue
		}
		if name == "" && l != "Path:" && l != path {
			name = l
		}
	}
	return
}

func lcCheckPointers(text, activeName string) {
	path := "[none]"
	if activeName != "" {
		path = "releases/" + activeName
	}
	body := lcMustSection(text, "Active Release")
	lines := []string{}
	for _, l := range strings.Split(body, "\n") {
		if s := strings.TrimSpace(l); s != "" {
			lines = append(lines, s)
		}
	}
	wantName := activeName
	if wantName == "" {
		wantName = "none"
	}
	initial := activeName == "" && strings.Join(lines, "\n") == "[version or none]\nPath:\n[release path]"
	wantLines := []string{wantName, "Path:", path}
	if !initial && strings.Join(lines, "\n") != strings.Join(wantLines, "\n") {
		fail("INDEX.md active pointers disagree with releases/. Run: planscope doctor")
	}
	ctx := lcMustSection(text, "Context Map")
	for _, pair := range lcContextMap {
		expected := "[none]"
		if initial {
			expected = "[release]/" + pair[1] + ".md"
		} else if activeName != "" {
			expected = path + "/" + pair[1] + ".md"
		}
		re := regexp.MustCompile(`(?m)^` + regexp.QuoteMeta(pair[0]) + `:\s*(\S+)`)
		matches := re.FindAllStringSubmatch(ctx, -1)
		if len(matches) != 1 || matches[0][1] != expected {
			fail("INDEX.md %s must point to %s. Run: planscope doctor", pair[0], expected)
		}
	}
}

func lcCurrent() string {
	names := lcDirs(filepath.Join(lcPlanning, "releases"))
	if len(names) > 1 {
		fail("Multiple active scopes. Run: planscope doctor")
	}
	idxPath := filepath.Join(lcPlanning, "INDEX.md")
	if !lcIsFile(idxPath) || lcIsLinked(idxPath) {
		fail("Expected a local INDEX.md. Run: planscope doctor")
	}
	name := ""
	if len(names) == 1 {
		name = names[0]
	}
	lcCheckPointers(read(idxPath), name)
	return name
}

func lcSetSection(text, heading, body string) string {
	// Use replaceSection when the section exists; replaceSection handles formatting.
	if _, ok := lcSection(text, heading); !ok {
		fail("INDEX.md has no '## %s' section.", heading)
	}
	return replaceSection(text, heading, body)
}

func lcTransitionIndex(text, name string, plan *lcPlan) string {
	path := "[none]"
	label := name
	if name == "" {
		label = "none"
	} else {
		path = "releases/" + name
	}
	text = lcSetSection(text, "Active Release", label+"\n\nPath:\n\n"+path)
	for _, pair := range lcContextMap {
		ref := "[none]"
		if name != "" {
			ref = path + "/" + pair[1] + ".md"
		}
		re := regexp.MustCompile(`(?m)^` + regexp.QuoteMeta(pair[0]) + `:\s*\S+`)
		loc := re.FindStringIndex(text)
		if loc == nil {
			fail("INDEX.md Context Map missing %s.", pair[0])
		}
		text = text[:loc[0]] + pair[0] + ":\n" + ref + text[loc[1]:]
	}
	if plan != nil {
		focus, phase, next, blockers := plan.task, plan.phase, plan.next, plan.blockers
		if focus == "" {
			focus = "Not selected."
		}
		if phase == "" {
			phase = "Not started."
		}
		if next == "" {
			next = "(none recorded)"
		}
		if blockers == "" {
			blockers = "None."
		}
		text = lcSetSection(text, "Current Focus", focus)
		text = lcSetSection(text, "Current Phase", phase)
		text = lcSetSection(text, "Next Action", next)
		text = lcSetSection(text, "Current Blockers", blockers)
	} else {
		for _, f := range []string{"Current Focus", "Current Phase", "Current Blockers"} {
			text = lcSetSection(text, f, "None.")
		}
		text = lcSetSection(text, "Next Action", "Resume a suspended scope or open new work.")
	}
	lcCheckPointers(text, name)
	return text
}

func lcRenderIndex(tmpl, scopeName string, forceLocal bool) string {
	keepLocal := forceLocal || localMode()
	// Also honor an existing INDEX that already uses local markers.
	if old := read(filepath.Join(lcPlanning, "INDEX.md")); old != "" {
		ctx := lcMustSection(old, "Context Map")
		if strings.Contains(ctx, "Project:\n[external]") || strings.Contains(ctx, "Project:\r\n[external]") {
			keepLocal = true
		}
	}
	var repl map[string]string
	if scopeName == "" {
		repl = map[string]string{
			"[version or none]":               "none",
			"[release path]":                  "[none]",
			"[task ID and short description]": "None.",
			"[phase ID and title]":            "None.",
			"[single concrete next action]":   "Open a task (`planscope open --task <slug>`) or release (`planscope open vX.Y`).",
			"[release]/PLAN.md":               "[none]",
			"[release]/KNOWLEDGE.md":          "[none]",
			"[release]/LOG.md":                "[none]",
		}
	} else {
		next := "Define the release objective and first phase."
		if !lcVersionRE.MatchString(scopeName) {
			next = "Define the task objective and first phase."
		}
		repl = map[string]string{
			"[version or none]":               scopeName,
			"[release path]":                  "releases/" + scopeName,
			"[task ID and short description]": "Not selected.",
			"[phase ID and title]":            "Not started.",
			"[single concrete next action]":   next,
			"[release]/PLAN.md":               "releases/" + scopeName + "/PLAN.md",
			"[release]/KNOWLEDGE.md":          "releases/" + scopeName + "/KNOWLEDGE.md",
			"[release]/LOG.md":                "releases/" + scopeName + "/LOG.md",
		}
	}
	pairs := []string{}
	for k, v := range repl {
		pairs = append(pairs, k, v)
	}
	text := strings.NewReplacer(pairs...).Replace(tmpl)
	if keepLocal {
		text = strings.Replace(text, "Project:\nPROJECT.md", "Project:\n[external]", 1)
		text = strings.Replace(text, "Roadmap:\nROADMAP.md", "Roadmap:\n[external]", 1)
	}
	if old := read(filepath.Join(lcPlanning, "INDEX.md")); old != "" {
		if cons, ok := lcSection(old, "Critical Constraints"); ok && cons != "" {
			text = strings.Replace(text, "- [only constraints immediately relevant to active work]", cons, 1)
		}
	}
	return text
}

func lcTaskPlan(slug string) string {
	items := make([]string, len(lcTaskCloseout))
	for i, it := range lcTaskCloseout {
		items[i] = "- [ ] " + it
	}
	return fmt.Sprintf("# Task %s\n\n## Objective\n\n[one clear task objective]\n\n## Acceptance Criteria\n\n- [verifiable criterion]\n\n## Status\n\nin_progress\n\n## Current\n\nPhase:\nPH1\n\nTask:\nT-001\n\n## Phases\n\n### PH1 [title]\n\nStatus:\nin_progress\n\nTasks:\n\n- [ ] T-001 [task]\n\n## Recent Errors\n\nNone.\n\n## Blockers\n\nNone.\n\n## Next Action\n\nT-001 [single concrete action]\n\n## Closeout\n\n%s\n", slug, strings.Join(items, "\n"))
}

type lcOpenOpts struct {
	version string
	task    string
	batch   bool
}

func lcParseOpenArgs(args []string) lcOpenOpts {
	var o lcOpenOpts
	for i := 0; i < len(args); i++ {
		switch args[i] {
		case "--task":
			if i+1 >= len(args) {
				fail("--task requires a slug")
			}
			i++
			o.task = args[i]
		case "--from-stdin":
			o.batch = true
		default:
			if strings.HasPrefix(args[i], "--task=") {
				o.task = strings.TrimPrefix(args[i], "--task=")
			} else if o.version == "" {
				o.version = args[i]
			} else {
				fail("unexpected argument %q", args[i])
			}
		}
	}
	return o
}

func lcOpen(args []string) {
	o := lcParseOpenArgs(args)
	if o.task != "" && o.version != "" {
		fail("Provide either a release version or `--task <slug>`, not both.")
	}
	if o.task == "" && o.version == "" {
		fail("Provide a release version (e.g. v0.8) or `--task <slug>`.")
	}
	if o.batch {
		lcOpenBatch(o)
		return
	}
	lcDoOpen(o)
}

func lcDoOpen(o lcOpenOpts) {
	name := o.version
	if o.task != "" {
		lcValidateTask(o.task)
		name = o.task
	} else {
		lcValidateVersion(o.version)
	}
	lcRequirePlanning()
	if existing := lcCurrent(); existing != "" {
		fail("Active release %s already exists. Close it before opening %s, or use planscope suspend.", existing, name)
	}
	for _, d := range lcDirs(filepath.Join(lcPlanning, "suspended")) {
		if d == name {
			fail("%s is suspended. Use planscope resume %s.", name, name)
		}
	}
	dir := filepath.Join(lcPlanning, "releases", name)
	if err := os.MkdirAll(dir, 0o755); err != nil {
		fail("%v", err)
	}
	if o.task != "" {
		write(filepath.Join(dir, "PLAN.md"), lcTaskPlan(name))
	} else {
		write(filepath.Join(dir, "PLAN.md"), strings.ReplaceAll(template("PLAN.md"), "[version]", name))
	}
	for _, fn := range []string{"KNOWLEDGE.md", "LOG.md"} {
		write(filepath.Join(dir, fn), strings.ReplaceAll(template(fn), "[version]", name))
	}
	plan := lcParsePlan(read(filepath.Join(dir, "PLAN.md")))
	write(indexPath, lcTransitionIndex(read(indexPath), name, &plan))
	if o.task != "" {
		fmt.Printf("Opened task %s at %s\n", name, dir)
		fmt.Println("INDEX.md active working set synchronized.")
		fmt.Println("Next: fill in the task PLAN.md objective, criteria and phases.")
	} else {
		fmt.Printf("Opened release %s at %s\n", name, dir)
		fmt.Println("INDEX.md active working set synchronized.")
		fmt.Println("Next: fill in the PLAN.md objective, acceptance criteria and phases.")
	}
}

// ---- Batch open (--from-stdin) ----

type lcBatchPhase struct {
	title string
	tasks []string
}

func lcCleanField(v any, field string) string {
	s, ok := v.(string)
	if !ok {
		fail("%s must be a string.", field)
	}
	s = strings.Join(strings.Fields(s), " ")
	if s == "" {
		fail("%s must not be empty.", field)
	}
	return s
}

func lcParseBatch(raw string) (string, []string, []lcBatchPhase) {
	dec := json.NewDecoder(strings.NewReader(raw))
	dec.UseNumber()
	var data any
	if err := dec.Decode(&data); err != nil {
		fail("Invalid JSON on stdin: %v.", err)
	}
	obj, ok := data.(map[string]any)
	if !ok {
		fail("Batch input must be a JSON object.")
	}
	objective := lcCleanField(obj["objective"], "objective")
	criteria := []string{"All planned phase tasks are completed and verified."}
	if rc, present := obj["criteria"]; present && rc != nil {
		arr, ok := rc.([]any)
		if !ok || len(arr) == 0 {
			fail("criteria must be a non-empty array of strings when provided.")
		}
		criteria = make([]string, len(arr))
		for i, c := range arr {
			criteria[i] = lcCleanField(c, "criteria item")
		}
	}
	rp, ok := obj["phases"].([]any)
	if !ok || len(rp) == 0 {
		fail("phases must be a non-empty array of {title, tasks} objects.")
	}
	phases := make([]lcBatchPhase, 0, len(rp))
	for i, item := range rp {
		m, ok := item.(map[string]any)
		n := i + 1
		if !ok {
			fail("phases[%d] must be an object with title and tasks.", n)
		}
		title := lcCleanField(m["title"], fmt.Sprintf("phases[%d].title", n))
		rt, ok := m["tasks"].([]any)
		if !ok || len(rt) == 0 {
			fail("phases[%d].tasks must be a non-empty array of strings.", n)
		}
		tasks := make([]string, len(rt))
		for j, t := range rt {
			tasks[j] = lcCleanField(t, fmt.Sprintf("phases[%d].tasks item", n))
		}
		phases = append(phases, lcBatchPhase{title: title, tasks: tasks})
	}
	return objective, criteria, phases
}

func lcRenderBatchPlan(templateText string, isTask bool, objective string, criteria []string, phases []lcBatchPhase) string {
	title := strings.SplitN(templateText, "\n", 2)[0]
	blocks := []string{}
	taskNum := 1
	firstID, firstText := "", ""
	for i, ph := range phases {
		status := "pending"
		if i == 0 {
			status = "in_progress"
		}
		lines := []string{}
		for _, t := range ph.tasks {
			id := fmt.Sprintf("T-%03d", taskNum)
			if firstID == "" {
				firstID, firstText = id, t
			}
			lines = append(lines, fmt.Sprintf("- [ ] %s %s", id, t))
			taskNum++
		}
		blocks = append(blocks, fmt.Sprintf("### PH%d %s\n\nStatus:\n%s\n\nTasks:\n\n%s", i+1, ph.title, status, strings.Join(lines, "\n")))
	}
	critLines := make([]string, len(criteria))
	for i, c := range criteria {
		critLines[i] = "- " + c
	}
	body := fmt.Sprintf("%s\n\n## Objective\n\n%s\n\n## Acceptance Criteria\n\n%s\n\n## Status\n\nin_progress\n\n## Current\n\nPhase:\nPH1\n\nTask:\n%s\n\n## Phases\n\n%s\n\n## Recent Errors\n\nNone.\n\n## Blockers\n\nNone.\n\n## Next Action\n\n%s %s\n\n",
		title, objective, strings.Join(critLines, "\n"), firstID, strings.Join(blocks, "\n\n"), firstID, firstText)
	closeout, ok := lcSection(templateText, "Closeout")
	if !ok || closeout == "" {
		req := lcReleaseCloseout
		if isTask {
			req = lcTaskCloseout
		}
		items := make([]string, len(req))
		for i, r := range req {
			items[i] = "- [ ] " + r
		}
		closeout = strings.Join(items, "\n")
	}
	return body + "## Closeout\n\n" + closeout + "\n"
}

func lcOpenBatch(o lcOpenOpts) {
	raw, err := io.ReadAll(os.Stdin)
	if err != nil {
		fail("%v", err)
	}
	objective, criteria, phases := lcParseBatch(string(raw))
	lcDoOpen(o)
	name := o.version
	if o.task != "" {
		name = o.task
	}
	planPath := filepath.Join(lcPlanning, "releases", name, "PLAN.md")
	write(planPath, lcRenderBatchPlan(read(planPath), o.task != "", objective, criteria, phases))
	p := lcParsePlan(read(planPath))
	idxPath := filepath.Join(lcPlanning, "INDEX.md")
	write(idxPath, lcTransitionIndex(read(idxPath), name, &p))
	fmt.Printf("Populated PLAN.md with %d phases.\n", len(phases))
}

// ---- Resumable checks and atomic moves ----

func lcClosing(p lcPlan) bool {
	if p.task != "Closeout" || p.phase != "Closeout" || len(p.phases) == 0 {
		return false
	}
	for _, ph := range p.phases {
		if ph.status != "complete" || strings.Contains(ph.body, "- [ ]") {
			return false
		}
	}
	return true
}
func lcResumable(dir string) lcPlan {
	if lcIsLinked(dir) || !lcIsDir(dir) {
		fail("Missing or invalid scope: %s", dir)
	}
	for _, fn := range []string{"PLAN.md", "KNOWLEDGE.md", "LOG.md"} {
		p := filepath.Join(dir, fn)
		if lcIsLinked(p) || !lcIsFile(p) {
			fail("Missing or invalid %s", p)
		}
	}
	allowed := map[string]bool{"PLAN.md": true, "KNOWLEDGE.md": true, "LOG.md": true, "SUMMARY.md": true}
	entries, err := os.ReadDir(dir)
	if err != nil {
		fail("%v", err)
	}
	for _, e := range entries {
		p := filepath.Join(dir, e.Name())
		if !allowed[e.Name()] || lcIsLinked(p) || !lcIsFile(p) {
			fail("Unexpected scope file: %s", p)
		}
	}
	planPath := filepath.Join(dir, "PLAN.md")
	text := read(planPath)
	missing := []string{}
	for _, s := range []string{"Objective", "Acceptance Criteria", "Status", "Current", "Phases", "Blockers", "Next Action"} {
		if _, ok := lcSection(text, s); !ok {
			missing = append(missing, s)
		}
	}
	if len(missing) > 0 {
		fail("%s missing sections: %s", planPath, strings.Join(missing, ", "))
	}
	p := lcParsePlan(text)
	inProg := []lcPhase{}
	invalid := false
	for _, ph := range p.phases {
		if ph.status == "in_progress" {
			inProg = append(inProg, ph)
		} else if ph.status != "pending" && ph.status != "complete" {
			invalid = true
		}
	}
	if lcClosing(p) && p.status == "in_progress" && p.next != "" {
		return p
	}
	phaseID := strings.Fields(p.phase)
	activeID := []string{}
	if len(inProg) == 1 {
		activeID = strings.Fields(strings.Fields(inProg[0].heading)[0])
	}
	if p.status != "in_progress" || invalid || len(inProg) != 1 ||
		len(phaseID) == 0 || len(activeID) == 0 || phaseID[0] != activeID[0] || p.task == "" {
		fail("Invalid current phase, task or status in %s", planPath)
	}
	task := strings.Fields(p.task)[0]
	taskRE := regexp.MustCompile(`(?m)^-\s+(?:\[ \]\s+)?` + regexp.QuoteMeta(task) + `(?:\s|$)`)
	if !taskRE.MatchString(inProg[0].body) {
		fail("Current task %s is not open in %s", task, planPath)
	}
	action := strings.TrimSpace(strings.TrimPrefix(p.next, task))
	switch strings.ToLower(action) {
	case "", "none", "none.", "(none recorded)", "tbd":
		fail("Set a concrete Next Action in %s first.", planPath)
	}
	if strings.HasPrefix(action, "[") && strings.HasSuffix(action, "]") {
		fail("Set a concrete Next Action in %s first.", planPath)
	}
	return p
}

func lcMoveScope(source, target, indexText string) error {
	return moveWith(source, target, indexText, os.WriteFile, os.Rename)
}
func moveWith(source, target, indexText string, stage func(string, []byte, os.FileMode) error, rename func(string, string) error) error {
	idxPath := filepath.Join(lcPlanning, "INDEX.md")
	if lcIsLinked(target) || exists(target) {
		return fmt.Errorf("Target already exists: %s", target)
	}
	if err := os.MkdirAll(filepath.Dir(target), 0o755); err != nil {
		return err
	}
	tmp, err := os.CreateTemp(lcPlanning, ".index-stage-*")
	if err != nil {
		return err
	}
	staged := tmp.Name()
	tmp.Close()
	defer os.Remove(staged)
	if err := stage(staged, []byte(indexText), 0o644); err != nil {
		return err
	}
	if err := rename(source, target); err != nil {
		return err
	}
	if err := rename(staged, idxPath); err != nil {
		if rerr := rename(target, source); rerr != nil {
			return fmt.Errorf("INDEX update failed (%v); rollback failed (%v). Back up %s and move it back to %s. Run planscope doctor.", err, rerr, target, source)
		}
		return fmt.Errorf("INDEX update failed; move rolled back: %v", err)
	}
	return nil
}

func lcSuspend() {
	lcRequirePlanning()
	name := lcCurrent()
	if name == "" {
		fail("No active scope to suspend.")
	}
	source := filepath.Join(lcPlanning, "releases", name)
	lcResumable(source)
	lcDirs(filepath.Join(lcPlanning, "suspended"))
	target := filepath.Join(lcPlanning, "suspended", name)
	idx := lcTransitionIndex(read(filepath.Join(lcPlanning, "INDEX.md")), "", nil)
	if err := lcMoveScope(source, target, idx); err != nil {
		fail("%v", err)
	}
	fmt.Printf("Suspended %s. Resume with: planscope resume %s\n", name, name)
}

func lcResume(args []string) {
	if len(args) != 1 {
		fail("usage: resume <scope>")
	}
	name := args[0]
	lcValidateScope(name)
	lcRequirePlanning()
	if lcCurrent() != "" {
		fail("Close or suspend the active scope before resuming another.")
	}
	suspendedRoot := filepath.Join(lcPlanning, "suspended")
	found := false
	for _, d := range lcDirs(suspendedRoot) {
		if d == name {
			found = true
		}
	}
	if !found {
		fail("No suspended scope %s. Run: planscope status --suspended", name)
	}
	source := filepath.Join(suspendedRoot, name)
	p := lcResumable(source)
	target := filepath.Join(lcPlanning, "releases", name)
	idx := lcTransitionIndex(read(filepath.Join(lcPlanning, "INDEX.md")), name, &p)
	if err := lcMoveScope(source, target, idx); err != nil {
		fail("%v", err)
	}
	fmt.Printf("Resumed %s. Run: planscope brief --git\n", name)
}

func lcClose(args []string) {
	scopeName := ""
	discard, force := false, false
	for _, a := range args {
		switch a {
		case "--discard":
			discard = true
		case "--force":
			force = true
		default:
			if scopeName != "" {
				fail("unexpected argument %q", a)
			}
			scopeName = a
		}
	}
	isTask := lcValidateScope(scopeName)
	if discard && !isTask {
		fail("--discard is only supported for task scopes; releases must be archived.")
	}
	lcRequirePlanning()
	dir := filepath.Join(lcPlanning, "releases", scopeName)
	archive := filepath.Join(lcPlanning, "archive", scopeName)
	if !lcIsDir(dir) {
		kind := "release"
		if isTask {
			kind = "task"
		}
		fail("No active %s %s at %s.", kind, scopeName, dir)
	}
	if !discard && exists(archive) {
		fail("Archive target %s already exists.", archive)
	}
	planPath := filepath.Join(dir, "PLAN.md")
	if !lcIsFile(planPath) {
		if !force {
			fail("PLAN.md missing for %s. A scope cannot be closed without its canonical plan.", scopeName)
		}
	} else if !force {
		p := lcParsePlan(read(planPath))
		if len(p.phases) == 0 {
			fail("PLAN.md contains no phases. Define and complete at least one phase before closing, or re-run with --force.")
		}
		blocked := []string{}
		for _, ph := range p.phases {
			if ph.status != "complete" {
				blocked = append(blocked, ph.heading)
			}
		}
		if len(blocked) > 0 {
			kind := "Release"
			if isTask {
				kind = "Task"
			}
			fail("%s %s has phases that are not complete: %s. Finish them or re-run with --force.", kind, scopeName, strings.Join(blocked, ", "))
		}
		if p.status != "complete" {
			fail("PLAN ## Status is %q; set it to 'complete' after semantic close, or re-run with --force.", p.status)
		}
	}
	if !isTask && !force && !lcIsFile(filepath.Join(dir, "SUMMARY.md")) {
		fail("SUMMARY.md missing for %s. Generate the release summary first (see SKILL.md 'Release Closing'), or re-run with --force.", scopeName)
	}
	if lcIsFile(planPath) && !force {
		p := lcParsePlan(read(planPath))
		req := lcReleaseCloseout
		if isTask {
			req = lcTaskCloseout
		}
		if !p.hasCloseout {
			fail("PLAN.md for %s has no '## Closeout' checklist. Add the closeout checklist and complete it, or re-run with --force.", scopeName)
		}
		present := map[string]bool{}
		unchecked := []string{}
		for _, c := range p.closeout {
			present[c.text] = true
			if !c.checked {
				unchecked = append(unchecked, c.text)
			}
		}
		for _, r := range req {
			if !present[r] {
				unchecked = append(unchecked, r)
			}
		}
		if len(unchecked) > 0 {
			fail("PLAN closeout is incomplete:\n- %s", strings.Join(unchecked, "\n"))
		}
	}
	if lcCurrent() != scopeName || lcIsLinked(filepath.Dir(archive)) {
		fail("Invalid active scope or archive directory")
	}
	idx := lcSetSection(lcTransitionIndex(read(indexPath), "", nil), "Next Action", "Open the next release or select new work.")
	if discard {
		tmp, err := os.MkdirTemp(lcPlanning, ".discard-*")
		must(err)
		defer os.Remove(tmp)
		target := filepath.Join(tmp, scopeName)
		must(lcMoveScope(dir, target, idx))
		must(os.RemoveAll(target))
	} else {
		must(lcMoveScope(dir, archive, idx))
	}
	if isTask {
		if discard {
			fmt.Printf("Closed task %s (discarded).\n", scopeName)
		} else {
			fmt.Printf("Closed task %s.\n", scopeName)
			fmt.Println("Task moved to archive.")
		}
		fmt.Println("Active task cleared.")
	} else {
		fmt.Printf("Closed %s.\n", scopeName)
		fmt.Println("Release moved to archive.")
		fmt.Println("Active release cleared.")
	}
}

func lcBudgetState(name string, lines int) string {
	limits := map[string][2]int{
		"INDEX.md": {80, 120}, "PROJECT.md": {250, 400}, "ROADMAP.md": {150, 250},
		"PLAN.md": {200, 300}, "KNOWLEDGE.md": {200, 300}, "LOG.md": {120, 180}, "SUMMARY.md": {100, 150},
	}
	lim, ok := limits[name]
	if !ok {
		return "OK"
	}
	if lines > lim[1] {
		return "MUST COMPACT"
	}
	if lines > lim[0] {
		return "COMPACT RECOMMENDED"
	}
	return "OK"
}

func lcCountLines(text string) int {
	text = strings.ReplaceAll(text, "\r\n", "\n")
	if text == "" {
		return 0
	}
	text = strings.TrimSuffix(text, "\n")
	return len(strings.Split(text, "\n"))
}

func lcStatus(args []string) {
	suspendedOnly := false
	for _, a := range args {
		if a == "--suspended" {
			suspendedOnly = true
		} else {
			fail("unexpected argument %q", a)
		}
	}
	lcRequirePlanning()
	if suspendedOnly {
		names := lcDirs(filepath.Join(lcPlanning, "suspended"))
		if len(names) == 0 {
			fmt.Println("No suspended scopes.")
		} else {
			fmt.Println("Suspended scopes:")
			for _, n := range names {
				fmt.Printf("  %s\n", n)
			}
		}
		return
	}
	idxPath := filepath.Join(lcPlanning, "INDEX.md")
	idxExists := lcIsFile(idxPath)
	idxText := ""
	if idxExists {
		idxText = read(idxPath)
	}
	name, rpath := lcIndexActive(idxText)
	if !idxExists {
		fmt.Println("Active release: unknown (INDEX.md missing)")
	} else {
		activeName := name
		if activeName == "" {
			activeName = "none"
		}
		if activeName != "none" && !lcVersionRE.MatchString(activeName) {
			fmt.Printf("Active task: %s\n", activeName)
		} else {
			fmt.Printf("Active release: %s\n", activeName)
		}
		if localMode() || lcIsLocalIndex(idxText) {
			fmt.Println("Mode: local")
		}
	}
	plan := lcPlan{}
	if rpath != "" {
		pp := filepath.Join(lcPlanning, filepath.FromSlash(rpath), "PLAN.md")
		if lcIsFile(pp) {
			plan = lcParsePlan(read(pp))
			phase, task := plan.phase, plan.task
			if phase == "" {
				phase = "?"
			}
			if task == "" {
				task = "?"
			}
			fmt.Printf("Current phase: %s\nCurrent task: %s\n", phase, task)
		}
	}
	fmt.Println()
	files := []string{}
	entries, _ := os.ReadDir(lcPlanning)
	for _, e := range entries {
		if !e.IsDir() && strings.HasSuffix(e.Name(), ".md") {
			files = append(files, filepath.Join(lcPlanning, e.Name()))
		}
	}
	if rpath != "" {
		sub := filepath.Join(lcPlanning, filepath.FromSlash(rpath))
		entries, _ = os.ReadDir(sub)
		for _, e := range entries {
			if !e.IsDir() && strings.HasSuffix(e.Name(), ".md") {
				files = append(files, filepath.Join(sub, e.Name()))
			}
		}
	}
	sort.Strings(files[:lcTopCount(files, lcPlanning)])
	for _, f := range files {
		base := filepath.Base(f)
		label := base
		if filepath.Dir(f) != filepath.Clean(lcPlanning) {
			label = filepath.ToSlash(filepath.Join(rpath, base))
		}
		n := lcCountLines(read(f))
		fmt.Printf("%-12s %5d lines   %s\n", label, n, lcBudgetState(base, n))
	}
	fmt.Println()
	next := plan.next
	if next == "" {
		next = lcWorkValue(idxText, "Next Action")
	}
	if next == "" {
		next = "(none recorded)"
	}
	fmt.Printf("Next:\n%s\n", next)
	blockers := plan.blockers
	if blockers == "" {
		blockers = lcWorkValue(idxText, "Current Blockers")
	}
	if blockers != "" && blockers != "None." {
		fmt.Printf("\nBlockers:\n%s\n", blockers)
	}
}

func lcTopCount(files []string, planning string) int {
	n := 0
	for _, f := range files {
		if filepath.Dir(f) == filepath.Clean(planning) {
			n++
		}
	}
	return n
}

func lcIsLocalIndex(text string) bool {
	ctx := lcMustSection(text, "Context Map")
	return strings.Contains(ctx, "Project:\n[external]") || strings.Contains(ctx, "Project:\n[none]")
}
