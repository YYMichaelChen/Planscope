package main

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestMoveFailures(t *testing.T) {
	for _, resume := range []bool{false, true} {
		for _, failure := range []string{"write", "move", "replace", "rollback"} {
			t.Run(failure, func(t *testing.T) {
				t.Chdir(t.TempDir())
				a, b := ".planning/releases/work", ".planning/suspended/work"
				if resume {
					a, b = b, a
				}
				write(indexPath, "original")
				write(filepath.Join(a, "KNOWLEDGE.md"), "private")
				bad := errors.New("injected")
				stage := os.WriteFile
				if failure == "write" {
					stage = func(string, []byte, os.FileMode) error { return bad }
				}
				rename := func(src, dest string) error {
					if failure == "move" || filepath.ToSlash(dest) == indexPath || failure == "rollback" && src == b {
						return bad
					}
					return os.Rename(src, dest)
				}
				err := moveWith(a, b, "changed", stage, rename)
				if err == nil || read(indexPath) != "original" {
					t.Fatal(err)
				}
				if failure == "rollback" {
					if !strings.Contains(err.Error(), "move it back") || !strings.Contains(err.Error(), "doctor") {
						t.Fatal(err)
					}
					a, b = b, a
				}
				if read(filepath.Join(a, "KNOWLEDGE.md")) != "private" || exists(b) {
					t.Fatal(err)
				}
			})
		}
	}
}
