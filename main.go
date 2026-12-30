package main

import (
	"embed"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"
)

//go:embed .agents/skills/planscope/templates/*.md
var templates embed.FS

const version = "2.0.0-dev.3"
const indexPath = ".planning/INDEX.md"

func fail(format string, args ...any) { panic(fmt.Errorf(format, args...)) }
func must(err error) {
	if err != nil {
		panic(err)
	}
}
func today() string { return time.Now().Format("2006-01-02") }
func exists(path string) bool {
	_, err := os.Stat(path)
	if os.IsNotExist(err) {
		return false
	}
	must(err)
	return true
}
func read(path string) string {
	b, err := os.ReadFile(path)
	if os.IsNotExist(err) {
		return ""
	}
	must(err)
	return strings.ReplaceAll(strings.TrimPrefix(string(b), "\ufeff"), "\r\n", "\n")
}
func preserveMode(path, temp string) {
	if st, e := os.Stat(path); e == nil {
		must(os.Chmod(temp, st.Mode().Perm()))
	} else if !os.IsNotExist(e) {
		must(e)
	}
}
func write(path, text string) {
	dir := filepath.Dir(path)
	must(os.MkdirAll(dir, 0755))
	f, err := os.CreateTemp(dir, ".plan-*")
	must(err)
	defer os.Remove(f.Name())
	defer f.Close()
	_, err = f.WriteString(text)
	must(err)
	must(f.Close())
	preserveMode(path, f.Name())
	must(os.Rename(f.Name(), path))
}
func template(name string) string {
	b, e := templates.ReadFile(".agents/skills/planscope/templates/" + name)
	must(e)
	return strings.ReplaceAll(string(b), "\r\n", "\n")
}
func bounds(text, h string) (int, int) {
	m := regexp.MustCompile(`(?m)^## ` + regexp.QuoteMeta(h) + `[ \t]*$`).FindStringIndex(text)
	if m == nil {
		return -1, -1
	}
	start := m[1]
	end := len(text)
	if i := strings.Index(text[start:], "\n## "); i >= 0 {
		end = start + i
	}
	return start, end
}
func section(text, h string) string {
	s, e := bounds(text, h)
	if s < 0 {
		return ""
	}
	return strings.TrimSpace(text[s:e])
}
func replaceSection(text, h, b string) string {
	s, e := bounds(text, h)
	if s < 0 {
		return strings.TrimRight(text, "\n") + "\n\n## " + h + "\n\n" + strings.TrimSpace(b) + "\n"
	}
	return text[:s] + "\n\n" + strings.TrimSpace(b) + "\n" + text[e:]
}

func validScope(name string) bool { return lcValidScope(name) }
func scopeDir(name string) string {
	if !validScope(name) {
		fail("Invalid scope: %q", name)
	}
	return filepath.Join(".planning", "releases", name)
}
func active() string {
	n, _, _ := strings.Cut(section(read(indexPath), "Active Release"), "\n")
	n = strings.TrimSpace(n)
	if n == "none" || n == "[version or none]" || n == "" {
		return ""
	}
	if !validScope(n) {
		fail("Invalid active scope: %q", n)
	}
	return n
}
func localMode() bool { return strings.Contains(section(read(indexPath), "Context Map"), "[external]") }
func syncIndex() {
	n := lcCurrent()
	if n == "" {
		fail("No active release.")
	}
	p := read(filepath.Join(scopeDir(n), "PLAN.md"))
	if p == "" {
		fail("Active PLAN.md missing")
	}
	plan := lcParsePlan(p)
	write(indexPath, lcTransitionIndex(read(indexPath), n, &plan))
}
func main() {
	defer func() {
		if e := recover(); e != nil {
			fmt.Fprintln(os.Stderr, "ERROR:", e)
			os.Exit(2)
		}
	}()
	a := os.Args[1:]
	if len(a) == 0 || a[0] == "--help" || a[0] == "-h" || len(a) > 1 && a[1] == "--help" {
		fmt.Println(`Planscope`, version, `
init [--local] | brief [--git] [--json] | tasks --json | status [--suspended]
open VERSION | open --task SLUG [--from-stdin] | suspend | resume NAME
start ID | done ID | block ID --reason TEXT | next TEXT | sync
checkpoint --done TEXT --pending TEXT --next TEXT
query TERM [--scope active|project|all] [--limit N] [--offset N]
compact | doctor [--strict] | close NAME [--discard] [--force]
archive list | archive show NAME | archive search TERM | install`)
		return
	}
	cmd, args := a[0], a[1:]
	switch cmd {
	case "--version":
		fmt.Println("planscope", version)
		return
	case "install":
		if len(args) == 0 {
			fail("install: specify --project PATH, --project-omp PATH, --global-omp [PROFILE], --global or --global-agents; optional --check or --link")
		}
		install(args)
		return
	case "init":
		lifecycle(cmd, args)
		return
	}
	dir, e := os.Getwd()
	must(e)
	for !exists(filepath.Join(dir, indexPath)) {
		parent := filepath.Dir(dir)
		if parent == dir || exists(filepath.Join(dir, ".git")) || exists(filepath.Join(dir, ".planning")) {
			if cmd == "doctor" {
				fmt.Println("FAIL: .planning/INDEX.md missing")
				os.Exit(1)
			}
			fail("No .planning/INDEX.md found. Run planscope init first.")
		}
		dir = parent
	}
	must(os.Chdir(dir))
	switch cmd {
	case "sync":
		syncIndex()
		fmt.Println("Synchronized INDEX.md")
	case "open", "status", "suspend", "resume", "close":
		lifecycle(cmd, args)
	case "start", "done", "block", "next", "checkpoint":
		progress(cmd, args)
	case "doctor", "compact":
		checks(cmd, args)
	case "brief", "tasks", "archive", "query":
		views(cmd, args)
	default:
		fail("Unknown command: %s", cmd)
	}
}
