package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func ckTestPlanning(t *testing.T) string {
	t.Helper()
	root := t.TempDir()
	p := filepath.Join(root, ".planning")
	for _, d := range []string{"releases", "archive"} {
		if err := os.MkdirAll(filepath.Join(p, d), 0o755); err != nil {
			t.Fatal(err)
		}
	}
	write(filepath.Join(p, "INDEX.md"), template("INDEX.md"))
	write(filepath.Join(p, "PROJECT.md"), "# Project\n")
	write(filepath.Join(p, "ROADMAP.md"), "# Roadmap\n")
	return p
}

func TestCKIllegalFilesAndBudgets(t *testing.T) {
	p := ckTestPlanning(t)
	write(filepath.Join(p, "dev_notes.md"), "x")
	write(filepath.Join(p, "archive", "anything.md"), "x")
	illegal := ckIllegalFiles(p)
	if len(illegal) != 1 || illegal[0] != "dev_notes.md" {
		t.Fatalf("unexpected illegal files: %v", illegal)
	}
}

func TestCKRotateLogsCollisionSafe(t *testing.T) {
	p := ckTestPlanning(t)
	rel := filepath.Join(p, "releases", "v0.1")
	if err := os.MkdirAll(rel, 0o755); err != nil {
		t.Fatal(err)
	}
	var sb strings.Builder
	sb.WriteString("# Work Log\n\n## Current State\n\nPhase:\nPH1\n\n## Recent Activity\n\n")
	for range 250 {
		sb.WriteString("entry line\n")
	}
	logPath := filepath.Join(rel, "LOG.md")
	write(logPath, sb.String())
	rot1 := ckRotateLogs(p)
	if len(rot1) != 1 {
		t.Fatalf("expected 1 rotation, got %v", rot1)
	}
	if !strings.Contains(section(read(logPath), "Recent Activity"), "Older entries rotated to archive/logs/") {
		t.Fatalf("rotation note missing:\n%s", read(logPath))
	}
	write(logPath, read(logPath)+strings.Repeat("extra\n", 200))
	rot2 := ckRotateLogs(p)
	if len(rot2) != 1 || rot1[0] == rot2[0] {
		t.Fatalf("expected distinct second rotation, got %v then %v", rot1, rot2)
	}
}
