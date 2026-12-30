// Run from the repository root: go run ./tools
package main

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
)

func main() {
	for _, platform := range []string{"windows", "linux", "darwin"} {
		for _, arch := range []string{"amd64", "arm64"} {
			name := "planscope-" + platform + "-" + arch
			if platform == "windows" {
				name = "planscope.exe"
				if arch == "arm64" {
					name = "planscope-arm64.exe"
				}
			}
			path := filepath.Join(".agents/skills/planscope/scripts", name)
			cmd := exec.Command("go", "build", "-trimpath", "-buildvcs=false", "-ldflags", "-s -w", "-o", path, ".")
			cmd.Env = append(os.Environ(), "CGO_ENABLED=0", "GOOS="+platform, "GOARCH="+arch)
			cmd.Stdout = os.Stdout
			cmd.Stderr = os.Stderr
			if err := cmd.Run(); err != nil {
				panic(err)
			}
			fmt.Println(name)
		}
	}
}
