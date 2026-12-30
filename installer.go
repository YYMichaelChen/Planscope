package main

import (
	"bytes"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"unicode/utf16"
)

const instSkillName = "planscope"

type instOptions struct {
	project       string
	projectSet    bool
	projectOMP    string
	projectOMPSet bool
	globalOMP     string
	globalOMPSet  bool
	global        bool
	globalAgents  bool
	link          bool
	check         bool
}

func instHome() string {
	h, err := os.UserHomeDir()
	must(err)
	return h
}

func instExpandHome(p string) string {
	if p == "~" {
		return instHome()
	}
	if strings.HasPrefix(p, "~/") || strings.HasPrefix(p, `~\`) {
		return filepath.Join(instHome(), p[2:])
	}
	return p
}

func instAbs(p string) string {
	p = instExpandHome(p)
	abs, err := filepath.Abs(p)
	must(err)
	return abs
}

// instParseArgs parses install flags, supporting optional values like argparse nargs="?".
func instParseArgs(args []string) instOptions {
	var o instOptions
	for i := 0; i < len(args); i++ {
		a := args[i]
		name, val, hasVal := strings.Cut(a, "=")
		nextVal := func() string {
			if hasVal {
				return val
			}
			if i+1 < len(args) && !strings.HasPrefix(args[i+1], "-") {
				i++
				return args[i]
			}
			return "."
		}
		switch name {
		case "--project":
			o.project = nextVal()
			o.projectSet = true
		case "--project-omp":
			o.projectOMP = nextVal()
			o.projectOMPSet = true
		case "--global-omp":
			if hasVal {
				o.globalOMP = val
			} else if i+1 < len(args) && !strings.HasPrefix(args[i+1], "-") {
				i++
				o.globalOMP = args[i]
			} else {
				o.globalOMP = filepath.Join("~", ".omp", "agent")
			}
			o.globalOMPSet = true
		case "--global":
			o.global = true
		case "--global-agents":
			o.globalAgents = true
		case "--link":
			o.link = true
		case "--check":
			o.check = true
		default:
			fail("unknown install argument: %s", a)
		}
	}
	if o.projectSet && o.projectOMPSet {
		fail("--project and --project-omp are mutually exclusive")
	}
	return o
}

// instSourceDir locates the skill payload of an extracted bundle: the executable
// lives at <skill>/scripts/planscope[.exe], beside templates/ and SKILL.md's parent.
func instSourceDir() string {
	if exe, err := os.Executable(); err == nil {
		if real, err := filepath.EvalSymlinks(exe); err == nil {
			exe = real
		}
		cand := filepath.Dir(filepath.Dir(exe))
		if instIsFile(filepath.Join(cand, "SKILL.md")) {
			return cand
		}
	}
	fallback := filepath.Join(".agents", "skills", instSkillName)
	if instIsFile(filepath.Join(fallback, "SKILL.md")) {
		abs, err := filepath.Abs(fallback)
		must(err)
		return abs
	}
	fail("Cannot locate skill payload: keep scripts/ beside SKILL.md")
	return ""
}

func instIsFile(p string) bool {
	fi, err := os.Stat(p)
	return err == nil && !fi.IsDir()
}

func instResolve(p string) string {
	if real, err := filepath.EvalSymlinks(p); err == nil {
		return filepath.Clean(real)
	}
	abs, err := filepath.Abs(p)
	if err != nil {
		return filepath.Clean(p)
	}
	return filepath.Clean(abs)
}

func instRemoveExisting(dest string) {
	fi, err := os.Lstat(dest)
	if os.IsNotExist(err) {
		return
	}
	must(err)
	if fi.Mode()&(os.ModeSymlink|os.ModeIrregular) != 0 {
		must(os.Remove(dest))
		return
	}
	must(os.RemoveAll(dest))
}

func instLinkDir(src, dest string) {
	must(os.MkdirAll(filepath.Dir(dest), 0755))
	instRemoveExisting(dest)
	if runtime.GOOS == "windows" {
		// /u makes cmd built-ins write UTF-16LE to pipes regardless of code page.
		cmd := exec.Command("cmd", "/d", "/u", "/c", "mklink", "/J", dest, src)
		out, err := cmd.CombinedOutput()
		if err != nil {
			fail("mklink /J failed: %s", instDecodeUTF16(out))
		}
		return
	}
	must(os.Symlink(src, dest))
}

func instDecodeUTF16(b []byte) string {
	b = bytes.TrimPrefix(b, []byte{0xff, 0xfe})
	if len(b)%2 == 1 {
		b = b[:len(b)-1]
	}
	u := make([]uint16, 0, len(b)/2)
	for i := 0; i < len(b); i += 2 {
		u = append(u, uint16(b[i])|uint16(b[i+1])<<8)
	}
	return strings.TrimSpace(string(utf16.Decode(u)))
}

func instIgnore(name string, isDir bool) bool {
	return name == "__pycache__" || (!isDir && strings.HasSuffix(name, ".pyc"))
}

func instCopyDir(src, dest string) {
	must(os.MkdirAll(filepath.Dir(dest), 0755))
	instRemoveExisting(dest)
	must(os.MkdirAll(dest, 0755))
	must(filepath.WalkDir(src, func(p string, d os.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if instIgnore(d.Name(), d.IsDir()) {
			if d.IsDir() {
				return filepath.SkipDir
			}
			return nil
		}
		rel, err := filepath.Rel(src, p)
		if err != nil {
			return err
		}
		target := filepath.Join(dest, rel)
		if d.IsDir() {
			return os.MkdirAll(target, 0755)
		}
		info, err := d.Info()
		if err != nil {
			return err
		}
		in, err := os.Open(p)
		if err != nil {
			return err
		}
		defer in.Close()
		out, err := os.OpenFile(target, os.O_CREATE|os.O_TRUNC|os.O_WRONLY, info.Mode().Perm())
		if err != nil {
			return err
		}
		_, err = io.Copy(out, in)
		cerr := out.Close()
		if err != nil {
			return err
		}
		return cerr
	}))
}

func instTreesEqual(a, b string) bool {
	bi, err := os.Stat(b)
	if err != nil || !bi.IsDir() {
		return false
	}
	filesA, dirsA := instTreeEntries(a)
	filesB, dirsB := instTreeEntries(b)
	if len(filesA) != len(filesB) || len(dirsA) != len(dirsB) {
		return false
	}
	for d := range dirsA {
		if _, ok := dirsB[d]; !ok {
			return false
		}
	}
	for f := range filesA {
		if _, ok := filesB[f]; !ok {
			return false
		}
		ba, errA := os.ReadFile(filepath.Join(a, f))
		bb, errB := os.ReadFile(filepath.Join(b, f))
		if errA != nil || errB != nil || !bytes.Equal(ba, bb) {
			return false
		}
	}
	return true
}

func instTreeEntries(root string) (map[string]bool, map[string]bool) {
	files := map[string]bool{}
	dirs := map[string]bool{}
	must(filepath.WalkDir(root, func(p string, d os.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if instIgnore(d.Name(), d.IsDir()) {
			if d.IsDir() {
				return filepath.SkipDir
			}
			return nil
		}
		rel, err := filepath.Rel(root, p)
		if err != nil {
			return err
		}
		if rel != "." {
			if d.IsDir() {
				dirs[rel] = true
			} else {
				files[rel] = true
			}
		}
		return nil
	}))
	return files, dirs
}

// instOne performs a single destination install/check and returns the exit code contribution.
func instOne(src, dest string, link, check bool) int {
	// Canonical source protection, including links already pointing at it.
	srcInfo, srcErr := os.Stat(src)
	must(srcErr)
	destInfo, destErr := os.Stat(dest)
	if (destErr == nil && os.SameFile(srcInfo, destInfo)) || instResolve(dest) == instResolve(src) {
		fmt.Printf("SKIP    %s (canonical source already present)\n", dest)
		return 0
	}
	if check {
		fi, err := os.Lstat(dest)
		if err != nil {
			fmt.Printf("MISSING   %s\n", dest)
			return 1
		}
		if fi.Mode()&(os.ModeSymlink|os.ModeIrregular) != 0 {
			fmt.Printf("DRIFTED   %s (unexpected link)\n", dest)
			return 1
		}
		if instTreesEqual(src, dest) {
			fmt.Printf("IN SYNC   %s\n", dest)
			return 0
		}
		fmt.Printf("DRIFTED   %s (differs from %s)\n", dest, src)
		return 1
	}
	parent := filepath.Dir(dest)
	for path := parent; ; path = filepath.Dir(path) {
		if info, e := os.Stat(path); e == nil && os.SameFile(srcInfo, info) {
			fail("Installation target inside source: %s", dest)
		}
		if filepath.Dir(path) == path {
			break
		}
	}
	must(os.MkdirAll(parent, 0755))
	stage, err := os.MkdirTemp(parent, ".planscope-stage-*")
	must(err)
	defer os.Remove(stage)
	next := filepath.Join(stage, "new")
	old := filepath.Join(stage, "old")
	defer instRemoveExisting(next)
	if link {
		instLinkDir(src, next)
	} else {
		instCopyDir(src, next)
	}
	_, err = os.Lstat(dest)
	if err != nil && !os.IsNotExist(err) {
		must(err)
	}
	backup := err == nil
	if backup {
		must(os.Rename(dest, old))
	}
	if err := os.Rename(next, dest); err != nil {
		if backup {
			if rollback := os.Rename(old, dest); rollback != nil {
				fail("Install failed: %v; restore %s to %s: %v", err, old, dest, rollback)
			}
		}
		must(err)
	}
	if backup {
		instRemoveExisting(old)
	}
	if link {
		fmt.Printf("linked    %s -> %s\n", dest, src)
	} else {
		fmt.Printf("copied    %s -> %s\n", src, dest)
	}
	return 0
}

func install(args []string) {
	o := instParseArgs(args)
	var dests []string
	if o.projectSet || o.projectOMPSet {
		var project string
		if o.projectSet {
			project = instAbs(o.project)
		} else {
			project = instAbs(o.projectOMP)
		}
		if o.projectSet {
			dests = append(dests, filepath.Join(project, ".agents", "skills", instSkillName))
			dests = append(dests, filepath.Join(project, ".claude", "skills", instSkillName))
		}
		dests = append(dests, filepath.Join(project, ".omp", "skills", instSkillName))
	}
	if o.globalOMPSet {
		dests = append(dests, filepath.Join(instAbs(o.globalOMP), "skills", instSkillName))
	}
	if o.global {
		dests = append(dests, filepath.Join(instHome(), ".claude", "skills", instSkillName))
	}
	if o.globalAgents {
		dests = append(dests, filepath.Join(instHome(), ".agents", "skills", instSkillName))
	}
	if len(dests) == 0 {
		fail("choose an installation target (see --help)")
	}
	src := instSourceDir()
	if !instIsFile(filepath.Join(src, "SKILL.md")) {
		fail("canonical skill not found at %s", src)
	}
	rc := 0
	for _, dest := range dests {
		rc |= instOne(src, dest, o.link, o.check)
	}
	if rc != 0 {
		os.Exit(rc)
	}
}
