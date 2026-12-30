package main

import (
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
)

var ckBudgets = map[string][2]int{
	"INDEX.md": {80, 120}, "PROJECT.md": {250, 400}, "ROADMAP.md": {150, 250},
	"PLAN.md": {200, 300}, "KNOWLEDGE.md": {200, 300}, "LOG.md": {120, 180}, "SUMMARY.md": {100, 150},
}

var ckAllowedFiles = map[string]bool{
	"INDEX.md": true, "PROJECT.md": true, "ROADMAP.md": true,
	"PLAN.md": true, "KNOWLEDGE.md": true, "LOG.md": true, "SUMMARY.md": true,
}

var ckReleaseFiles = map[string]bool{
	"PLAN.md": true, "KNOWLEDGE.md": true, "LOG.md": true, "SUMMARY.md": true,
}

var ckTaskLineRE = regexp.MustCompile(`(?m)^-\s*\[([ xX])\]\s+(\S+)`)

const ckLogKeepLines = 60

func checks(cmd string, args []string) {
	switch cmd {
	case "compact":
		ckCompact(".planning")
	case "doctor":
		strictMode := false
		for _, a := range args {
			if a == "--strict" {
				strictMode = true
			} else {
				fail("unexpected argument %q", a)
			}
		}
		if ckDoctor(".planning", strictMode) > 0 {
			os.Exit(1)
		}
	default:
		fail("unknown checks command %q", cmd)
	}
}

// ckCatch converts panicking validators (fail/lc*) into an error message.
func ckCatch(f func()) (msg string) {
	defer func() {
		if r := recover(); r != nil {
			msg = fmt.Sprint(r)
		}
	}()
	f()
	return ""
}

func ckSplitLines(text string) []string {
	text = strings.ReplaceAll(text, "\r\n", "\n")
	if text == "" {
		return nil
	}
	text = strings.TrimSuffix(text, "\n")
	return strings.Split(text, "\n")
}

func ckIsDir(path string) bool {
	st, err := os.Stat(path)
	return err == nil && st.IsDir()
}

func ckIsFile(path string) bool {
	st, err := os.Stat(path)
	return err == nil && st.Mode().IsRegular()
}

func ckSortedDirNames(dir string, onlyDirs bool) []string {
	entries, err := os.ReadDir(dir)
	if err != nil {
		return nil
	}
	var names []string
	for _, e := range entries {
		if onlyDirs && !e.IsDir() {
			continue
		}
		names = append(names, e.Name())
	}
	sort.Strings(names)
	return names
}

func ckWorkingDocs(planning string) []string {
	var docs []string
	for _, n := range ckSortedDirNames(planning, false) {
		if strings.HasSuffix(n, ".md") && ckIsFile(filepath.Join(planning, n)) {
			docs = append(docs, filepath.Join(planning, n))
		}
	}
	relDir := filepath.Join(planning, "releases")
	for _, name := range ckSortedDirNames(relDir, true) {
		sub := filepath.Join(relDir, name)
		for _, fn := range ckSortedDirNames(sub, false) {
			if strings.HasSuffix(fn, ".md") && ckIsFile(filepath.Join(sub, fn)) {
				docs = append(docs, filepath.Join(sub, fn))
			}
		}
	}
	return docs
}

func ckIllegalFiles(planning string) []string {
	var illegal []string
	for _, name := range ckSortedDirNames(planning, false) {
		p := filepath.Join(planning, name)
		if ckIsDir(p) {
			if name != "releases" && name != "suspended" && name != "archive" {
				illegal = append(illegal, name+"/")
			}
		} else if !ckAllowedFiles[name] {
			illegal = append(illegal, name)
		}
	}
	relDir := filepath.Join(planning, "releases")
	if ckIsDir(relDir) {
		for _, name := range ckSortedDirNames(relDir, false) {
			p := filepath.Join(relDir, name)
			rel := "releases/" + name
			if !ckIsDir(p) {
				illegal = append(illegal, rel)
				continue
			}
			for _, cn := range ckSortedDirNames(p, false) {
				cp := filepath.Join(p, cn)
				if ckIsDir(cp) {
					illegal = append(illegal, rel+"/"+cn+"/")
				} else if !ckReleaseFiles[cn] {
					illegal = append(illegal, rel+"/"+cn)
				}
			}
		}
	}
	return illegal
}

func ckContextRef(idxText, label string) string {
	lines := ckSplitLines(section(idxText, "Context Map"))
	for i, line := range lines {
		if strings.TrimSpace(line) == label+":" && i+1 < len(lines) {
			return strings.TrimSpace(lines[i+1])
		}
	}
	return ""
}

func ckIsLocalIndexText(idxText string) bool {
	isMarker := func(s string) bool { return s == "[external]" || s == "[none]" }
	return isMarker(ckContextRef(idxText, "Project")) && isMarker(ckContextRef(idxText, "Roadmap"))
}

func ckHasSection(text, heading string) bool {
	_, ok := lcSection(text, heading)
	return ok
}

func ckDoctor(planning string, strictMode bool) int {
	failures, warnings := 0, 0
	failf := func(format string, a ...any) {
		failures++
		fmt.Printf("FAIL    %s\n", fmt.Sprintf(format, a...))
	}
	warnf := func(format string, a ...any) {
		warnings++
		fmt.Printf("WARN    %s\n", fmt.Sprintf(format, a...))
	}
	okf := func(format string, a ...any) {
		fmt.Printf("OK      %s\n", fmt.Sprintf(format, a...))
	}

	if !ckIsDir(planning) {
		abs, _ := filepath.Abs(planning)
		failf("%s/ not found at %s", planning, abs)
		fmt.Printf("\ndoctor: %d failure(s), %d warning(s)\n", failures, warnings)
		return failures
	}
	absPlan, _ := filepath.Abs(planning)
	okf(".planning/ exists at %s", absPlan)

	idxPath := filepath.Join(planning, "INDEX.md")
	idxText := ""
	if ckIsFile(idxPath) {
		okf("INDEX.md exists")
		idxText = read(idxPath)
	} else {
		failf("INDEX.md missing")
	}

	if idxText != "" && ckIsLocalIndexText(idxText) {
		okf("local mode (PROJECT.md / ROADMAP.md managed externally)")
	} else {
		for _, name := range []string{"PROJECT.md", "ROADMAP.md"} {
			if ckIsFile(filepath.Join(planning, name)) {
				okf("%s exists", name)
			} else {
				failf("%s missing", name)
			}
		}
	}

	for _, name := range []string{"releases", "archive"} {
		dir := filepath.Join(planning, name)
		if ckIsDir(dir) {
			okf("%s/ exists", name)
		} else if exists(dir) {
			failf("%s/ is not a directory", name)
		}
	}

	relDir := filepath.Join(planning, "releases")
	releaseNames := ckSortedDirNames(relDir, true)
	if len(releaseNames) > 1 {
		failf("multiple active release directories: %s", strings.Join(releaseNames, ", "))
	} else if len(releaseNames) == 1 {
		okf("single active release directory: %s", releaseNames[0])
	}
	activeDirName := ""
	if len(releaseNames) > 0 {
		activeDirName = releaseNames[0]
	}

	suspDir := filepath.Join(planning, "suspended")
	var paused []string
	if msg := ckCatch(func() { paused = lcDirs(suspDir) }); msg != "" {
		failf("%s", msg)
	}
	for _, name := range paused {
		sub := filepath.Join(suspDir, name)
		if exists(filepath.Join(relDir, name)) {
			failf("%s exists in both releases/ and suspended/", name)
		}
		if msg := ckCatch(func() { lcResumable(sub) }); msg != "" {
			failf("suspended/%s: %s", name, msg)
		}
	}
	if ckIsFile(idxPath) {
		if msg := ckCatch(func() { lcCheckPointers(idxText, activeDirName) }); msg != "" {
			failf("%s", msg)
		}
	}

	var p lcPlan
	hasPlan := false
	if activeDirName != "" {
		actDir := filepath.Join(relDir, activeDirName)
		isTask := !lcVersionRE.MatchString(activeDirName)
		for _, fn := range []string{"PLAN.md", "KNOWLEDGE.md", "LOG.md"} {
			if ckIsFile(filepath.Join(actDir, fn)) {
				okf("active release has %s", fn)
			} else {
				failf("active release missing %s/%s", activeDirName, fn)
			}
		}
		planPath := filepath.Join(actDir, "PLAN.md")
		if ckIsFile(planPath) {
			text := read(planPath)
			var missing []string
			for _, s := range []string{"Objective", "Acceptance Criteria", "Status", "Current", "Phases", "Blockers", "Next Action"} {
				if !ckHasSection(text, s) {
					missing = append(missing, s)
				}
			}
			if len(missing) > 0 {
				failf("PLAN.md missing sections: %s", strings.Join(missing, ", "))
			} else {
				okf("PLAN.md section schema valid")
			}
			p = lcParsePlan(text)
			hasPlan = true
			if p.status != "in_progress" && p.status != "complete" {
				failf("PLAN release Status is invalid: %q", p.status)
			} else {
				okf("PLAN release Status valid: %s", p.status)
			}
			invalidCount := 0
			for _, ph := range p.phases {
				if ph.status != "pending" && ph.status != "in_progress" && ph.status != "complete" {
					invalidCount++
					failf("phase %q has invalid status %q (allowed: ['complete', 'in_progress', 'pending'])", ph.heading, ph.status)
				}
			}
			if len(p.phases) > 0 && invalidCount == 0 {
				okf("all %d phase statuses valid", len(p.phases))
			}
			req := lcReleaseCloseout
			if isTask {
				req = lcTaskCloseout
			}
			if !p.hasCloseout {
				warnf("PLAN.md has no '## Closeout' section (pre-v1.1.2 plan); add the checklist before close")
			} else {
				present := map[string]bool{}
				for _, c := range p.closeout {
					present[c.text] = true
				}
				var missingItems, unchecked []string
				for _, item := range req {
					if !present[item] {
						missingItems = append(missingItems, item)
					}
				}
				for _, c := range p.closeout {
					if !c.checked {
						unchecked = append(unchecked, c.text)
					}
				}
				if len(missingItems) > 0 {
					failf("PLAN.md Closeout missing required items: %s", strings.Join(missingItems, ", "))
				}
				if len(unchecked) > 0 && p.status == "complete" {
					failf("PLAN Status is 'complete' but closeout items are unchecked: %s", strings.Join(unchecked, ", "))
				} else if len(unchecked) == 0 && len(missingItems) == 0 {
					okf("PLAN closeout checklist complete")
				}
			}
		}
	}

	if ckIsFile(idxPath) {
		name, rpath := lcIndexActive(idxText)
		if activeDirName != "" {
			actual := activeDirName
			if name == "" || name == "none" {
				warnf("INDEX active release is none but releases/%s exists; resolve manually", actual)
			} else if name != actual {
				failf("INDEX active release %s != actual release directory %s", name, actual)
			} else if rpath != "releases/"+actual {
				failf("INDEX release path %q != releases/%s", rpath, actual)
			} else {
				okf("INDEX active release matches actual directory")
			}
		} else if name != "" && name != "none" {
			rp := rpath
			if rp == "" {
				rp = "(empty)"
			}
			failf("active release path invalid: %s", rp)
		}

		if lcWorkValue(idxText, "Next Action") == "" {
			warnf("INDEX Next Action is empty")
		} else {
			okf("INDEX Next Action present")
		}

		if hasPlan && name != "" && name != "none" {
			fields := [][3]string{
				{"Current Phase", p.phase, lcFirstValue(section(idxText, "Current Phase"))},
				{"Current Focus", p.task, lcFirstValue(section(idxText, "Current Focus"))},
				{"Next Action", p.next, lcWorkValue(idxText, "Next Action")},
				{"Current Blockers", p.blockers, lcWorkValue(idxText, "Current Blockers")},
			}
			var drifted []string
			for _, f := range fields {
				if f[1] != "" && f[1] != f[2] {
					drifted = append(drifted, f[0])
				}
			}
			if len(drifted) > 0 {
				warnf("INDEX %s is stale. Run: plan sync", strings.Join(drifted, ", "))
			} else {
				okf("INDEX matches PLAN current state")
			}
		}
	}

	if illegal := ckIllegalFiles(planning); len(illegal) > 0 {
		for _, f := range illegal {
			failf("illegal planning file: %s", f)
		}
	} else {
		okf("no illegal planning filenames")
	}

	for _, path := range ckWorkingDocs(planning) {
		base := filepath.Base(path)
		lim, ok := ckBudgets[base]
		if !ok {
			continue
		}
		n := lcCountLines(read(path))
		rel, _ := filepath.Rel(planning, path)
		rel = filepath.ToSlash(rel)
		state := lcBudgetState(base, n)
		if state == "MUST COMPACT" {
			failf("%s: %d lines exceeds hard budget %d", rel, n, lim[1])
		} else if state == "COMPACT RECOMMENDED" {
			warnf("%s: %d lines exceeds soft budget %d", rel, n, lim[0])
		}
	}

	fmt.Printf("\ndoctor: %d failure(s), %d warning(s)\n", failures, warnings)
	if strictMode {
		strictFailures := ckStrict(planning)
		if strictFailures > 0 {
			failures += strictFailures
		}
	}
	return failures
}

func ckStrict(planning string) int {
	relDir := filepath.Join(planning, "releases")
	dirs := ckSortedDirNames(relDir, true)
	if len(dirs) != 1 {
		return 0
	}
	planPath := filepath.Join(relDir, dirs[0], "PLAN.md")
	idxPath := filepath.Join(planning, "INDEX.md")
	if !ckIsFile(planPath) || !ckIsFile(idxPath) {
		return 0
	}
	failures := 0
	failf := func(format string, a ...any) {
		failures++
		fmt.Printf("FAIL    strict: %s\n", fmt.Sprintf(format, a...))
	}

	text := read(planPath)
	idxText := read(idxPath)
	p := lcParsePlan(text)
	if lines := ckSplitLines(text); len(lines) > 0 && strings.TrimSpace(lines[0]) == "# Release [version]" {
		failf("PLAN.md still has unreplaced '# Release [version]' title")
	}
	for _, pair := range [][2]string{
		{"Current Focus", "[task ID and short description]"},
		{"Current Phase", "[phase ID and title]"},
		{"Next Action", "[single concrete next action]"},
	} {
		if strings.Contains(section(idxText, pair[0]), pair[1]) {
			failf("INDEX %s still contains template placeholder %s", pair[0], pair[1])
		}
	}
	for _, pair := range [][2]string{{"Current Task", p.task}, {"Current Phase", p.phase}} {
		if strings.HasPrefix(pair[1], "[") && strings.HasSuffix(pair[1], "]") {
			failf("PLAN %s is an unfilled placeholder %s", pair[0], pair[1])
		}
	}

	tasks := map[string]bool{}
	var taskOrder []string
	for _, m := range ckTaskLineRE.FindAllStringSubmatch(section(text, "Phases"), -1) {
		if _, seen := tasks[m[2]]; !seen {
			taskOrder = append(taskOrder, m[2])
		}
		tasks[m[2]] = strings.EqualFold(m[1], "x")
	}

	if p.status != "complete" {
		if p.task != "" && !lcClosing(p) {
			tid := strings.Fields(p.task)[0]
			if done, ok := tasks[tid]; !ok {
				failf("current task '%s' is not defined in PLAN Phases tasks", tid)
			} else if done {
				failf("current task '%s' is already marked complete [x]", tid)
			}
		}
		focus := lcFirstValue(section(idxText, "Current Focus"))
		idleVals := map[string]bool{"": true, "None.": true, "Not selected.": true, "Not started.": true, "(none recorded)": true}
		if !idleVals[focus] {
			token := strings.Fields(focus)[0]
			if strings.HasPrefix(token, "T-") {
				if _, ok := tasks[token]; !ok {
					failf("INDEX Current Focus references unknown task '%s'", token)
				}
			}
		}
	}
	if b := strings.TrimSpace(p.blockers); b != "" && b != "None." && b != "None" {
		failf("PLAN has unresolved blockers: %s", p.blockers)
	}
	if p.status == "complete" {
		if len(p.phases) == 0 {
			failf("PLAN Status is 'complete' but PLAN has no phases")
		}
		var openPhases []string
		for _, ph := range p.phases {
			if ph.status != "complete" {
				openPhases = append(openPhases, ph.heading)
			}
		}
		if len(openPhases) > 0 {
			failf("PLAN Status is 'complete' but phases are not complete: %s", strings.Join(openPhases, ", "))
		}
		var unchecked []string
		for _, id := range taskOrder {
			if !tasks[id] {
				unchecked = append(unchecked, id)
			}
		}
		if len(unchecked) > 0 {
			failf("PLAN Status is 'complete' but tasks are unchecked: %s", strings.Join(unchecked, ", "))
		}
	}
	if failures == 0 {
		fmt.Println("OK      strict scope consistency checks passed")
	} else {
		fmt.Printf("\nstrict: %d additional failure(s)\n", failures)
	}
	return failures
}

func ckCompact(planning string) {
	problems := 0
	fmt.Println("== Budget check ==")
	for _, path := range ckWorkingDocs(planning) {
		base := filepath.Base(path)
		n := lcCountLines(read(path))
		state := lcBudgetState(base, n)
		if state != "OK" {
			problems++
			rel, _ := filepath.Rel(planning, path)
			lim := ckBudgets[base]
			fmt.Printf("  %s: %d lines (%s; soft %d, hard %d)\n", filepath.ToSlash(rel), n, state, lim[0], lim[1])
		}
	}
	if problems == 0 {
		fmt.Println("  All planning files within budget.")
	}

	fmt.Println("== Illegal planning files ==")
	if illegal := ckIllegalFiles(planning); len(illegal) > 0 {
		for _, name := range illegal {
			fmt.Printf("  ILLEGAL: %s (allowed: [INDEX.md KNOWLEDGE.md LOG.md PLAN.md PROJECT.md ROADMAP.md SUMMARY.md])\n", name)
		}
	} else {
		fmt.Println("  None.")
	}

	fmt.Println("== INDEX pointers ==")
	idxPath := filepath.Join(planning, "INDEX.md")
	if !ckIsFile(idxPath) {
		fmt.Println("  ERROR: INDEX.md missing.")
		problems++
	} else {
		idxText := read(idxPath)
		_, rpath := lcIndexActive(idxText)
		if rpath != "" && !ckIsDir(filepath.Join(planning, filepath.FromSlash(rpath))) {
			problems++
			fmt.Printf("  ERROR: active release path missing: %s\n", rpath)
		} else if lcWorkValue(idxText, "Next Action") == "" {
			fmt.Println("  WARNING: INDEX Next Action is empty.")
		} else {
			fmt.Println("  OK.")
		}
	}

	fmt.Println("== LOG rotation ==")
	rotated := ckRotateLogs(planning)
	if len(rotated) > 0 {
		for _, entry := range rotated {
			fmt.Printf("  Rotated: %s\n", entry)
		}
	} else {
		fmt.Println("  No LOG.md over hard limit.")
	}
	fmt.Println()
	fmt.Println("Semantic compaction (summarizing phases, merging findings,")
	fmt.Println("promoting knowledge) is agent work — see SKILL.md 'Compaction'.")
}

func ckRotateLogs(planning string) []string {
	var rotated []string
	relDir := filepath.Join(planning, "releases")
	for _, name := range ckSortedDirNames(relDir, true) {
		logPath := filepath.Join(relDir, name, "LOG.md")
		if !ckIsFile(logPath) {
			continue
		}
		raw, err := os.ReadFile(logPath)
		if err != nil {
			continue
		}
		text := strings.ReplaceAll(string(raw), "\r\n", "\n")
		lines := ckSplitLines(text)
		if len(lines) <= ckBudgets["LOG.md"][1] {
			continue
		}
		stamp := strings.ReplaceAll(today(), "-", "")
		destDir := filepath.Join(planning, "archive", "logs")
		if err := os.MkdirAll(destDir, 0o755); err != nil {
			fail("%v", err)
		}
		destName := ""
		for n := 1; ; n++ {
			cand := fmt.Sprintf("%s-LOG-%s-%03d.md", name, stamp, n)
			if !exists(filepath.Join(destDir, cand)) {
				destName = cand
				break
			}
		}
		if err := os.WriteFile(filepath.Join(destDir, destName), raw, 0o644); err != nil {
			fail("%v", err)
		}
		tail := lines
		if len(tail) > ckLogKeepLines {
			tail = tail[len(tail)-ckLogKeepLines:]
		}
		newText := "# Work Log\n\n## Current State\n\n" + section(text, "Current State") +
			"\n\n## Recent Activity\n\n" +
			fmt.Sprintf("(Older entries rotated to archive/logs/%s on %s.)\n\n", destName, stamp) +
			strings.Join(tail, "\n") + "\n"
		write(logPath, newText)
		rotated = append(rotated, "releases/"+name+"/LOG.md -> archive/logs/"+destName)
	}
	return rotated
}
