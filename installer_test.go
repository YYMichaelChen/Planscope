package main

import (
	"os"
	"path/filepath"
	"testing"
)

func instTestSrc(t *testing.T) string {
	t.Helper()
	src := filepath.Join(t.TempDir(), "planscope")
	if err := os.MkdirAll(filepath.Join(src, "templates"), 0755); err != nil {
		t.Fatal(err)
	}
	os.WriteFile(filepath.Join(src, "SKILL.md"), []byte("canonical\n"), 0644)
	os.WriteFile(filepath.Join(src, "templates", "PLAN.md"), []byte("plan\n"), 0644)
	os.MkdirAll(filepath.Join(src, "__pycache__"), 0755)
	os.WriteFile(filepath.Join(src, "__pycache__", "x.pyc"), []byte("junk"), 0644)
	return src
}

func TestInstParseArgs(t *testing.T) {
	o := instParseArgs([]string{"--project", "/tmp/p", "--link", "--check"})
	if !o.projectSet || o.project != "/tmp/p" || !o.link || !o.check {
		t.Fatalf("unexpected options: %+v", o)
	}
	o = instParseArgs([]string{"--project-omp", "--global-omp=/custom/agent"})
	if o.projectOMP != "." || !o.projectOMPSet || o.globalOMP != "/custom/agent" {
		t.Fatalf("unexpected optional values: %+v", o)
	}
	defer func() {
		if recover() == nil {
			t.Fatal("expected mutual exclusion failure")
		}
	}()
	instParseArgs([]string{"--project", "--project-omp"})
}

func TestInstOneCopyCheckAndDrift(t *testing.T) {
	src := instTestSrc(t)
	dest := filepath.Join(t.TempDir(), "skills", "planscope")
	if rc := instOne(src, dest, false, false); rc != 0 {
		t.Fatalf("install rc=%d", rc)
	}
	if _, err := os.Stat(filepath.Join(dest, "__pycache__")); !os.IsNotExist(err) {
		t.Fatal("__pycache__ should not be copied")
	}
	if rc := instOne(src, dest, false, true); rc != 0 {
		t.Fatalf("in-sync check rc=%d", rc)
	}
	os.WriteFile(filepath.Join(dest, "SKILL.md"), []byte("changed"), 0644)
	if rc := instOne(src, dest, false, true); rc != 1 {
		t.Fatalf("drifted check rc=%d", rc)
	}
	missing := filepath.Join(t.TempDir(), "missing")
	if rc := instOne(src, missing, false, true); rc != 1 {
		t.Fatalf("missing check rc=%d", rc)
	}
}

func TestInstOneSkipsCanonicalAndLinks(t *testing.T) {
	src := instTestSrc(t)
	if rc := instOne(src, src, false, false); rc != 0 {
		t.Fatal("canonical copy must skip without error")
	}
	if b, _ := os.ReadFile(filepath.Join(src, "SKILL.md")); string(b) != "canonical\n" {
		t.Fatal("canonical source modified")
	}
	dest := filepath.Join(t.TempDir(), "linked")
	instLinkDir(src, dest)
	if rc := instOne(src, dest, false, true); rc != 0 {
		t.Fatalf("linked check rc=%d", rc)
	}
	// Re-linking over existing junction must replace the link without deleting src.
	instLinkDir(src, dest)
	if rc := instOne(src, dest, false, false); rc != 0 {
		t.Fatalf("canonical-linked skip rc=%d", rc)
	}
	if !instIsFile(filepath.Join(src, "SKILL.md")) {
		t.Fatal("link replacement deleted source")
	}
}
