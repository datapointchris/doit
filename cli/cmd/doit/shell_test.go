package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// A Tab runs `doit __complete`, which has to answer from this binary and the
// names file alone, with no request to the service.
func TestATabCompletesEveryVerbAndThePursuitNamesFromTheNamesFile(t *testing.T) {
	cache := t.TempDir()
	if err := os.MkdirAll(filepath.Join(cache, "doit"), 0o755); err != nil {
		t.Fatal(err)
	}
	names := "chores\tThe maintenance list\nread\tRead a book\n"
	if err := os.WriteFile(filepath.Join(cache, "doit", "next-names.txt"), []byte(names), 0o600); err != nil {
		t.Fatal(err)
	}
	env := []string{"XDG_CACHE_HOME=" + cache}

	verbs := runDoitWith(t, env, "__complete", "")
	for _, verb := range []string{"next", "tui", "pursuits", "config", "shell", "desk-nudge"} {
		if !strings.Contains(verbs.stdout, "\n"+verb+"\t") && !strings.HasPrefix(verbs.stdout, verb+"\t") {
			t.Errorf("doit __complete '' offers no %s:\n%s", verb, verbs.stdout)
		}
	}
	for _, verb := range []string{"log", "skip"} {
		offered := runDoitWith(t, env, "__complete", "pursuits", verb, "")
		if want := names + ":4\n"; offered.exit != 0 || offered.stdout != want {
			t.Errorf("doit __complete pursuits %s '' printed %q, want the names file then the no-files directive %q", verb, offered.stdout, want)
		}
	}
}
