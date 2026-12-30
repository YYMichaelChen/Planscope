package main

import (
	"os"
	"path/filepath"
	"testing"
)

func TestInstallFailureKeepsWorkingCopy(t *testing.T) {
	src := instTestSrc(t)
	dest := filepath.Join(t.TempDir(), "planscope")
	write(filepath.Join(dest, "SKILL.md"), "old")
	if err := os.Symlink(filepath.Join(src, "missing"), filepath.Join(src, "broken")); err != nil {
		t.Skip(err)
	}
	defer func() {
		if recover() == nil || read(filepath.Join(dest, "SKILL.md")) != "old" {
			t.Fatal("failed update damaged old installation")
		}
	}()
	instOne(src, dest, false, false)
}
func TestNativeUpgrade(t *testing.T) {
	src := instTestSrc(t)
	dest := filepath.Join(t.TempDir(), "planscope")
	write(filepath.Join(dest, "SKILL.md"), "old")
	instOne(src, dest, false, false)
	if !instTreesEqual(src, dest) {
		t.Fatal("upgrade incomplete")
	}
}
