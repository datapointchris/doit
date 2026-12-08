//go:build unix

package contract

import (
	"encoding/json"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// focusAnswer is a focus as the service answers it, as far as this test reads it.
type focusAnswer struct {
	FocusID   string             `json:"focus_id"`
	Statement string             `json:"statement"`
	Emphasis  map[string]float64 `json:"emphasis"`
	EndReason *string            `json:"end_reason"`
	Standing  string             `json:"standing"`
}

// Each focus verb, against the service it ships beside: set, show, next's
// focus line, a second set replacing the first, end, and list.
func TestFocusVerbsRoundTripThroughTheService(t *testing.T) {
	if testing.Short() {
		t.Skip("starts the Python service, which the commit hook's -short run leaves to CI")
	}
	root, err := filepath.Abs(filepath.Join("..", "..", ".."))
	if err != nil {
		t.Fatal(err)
	}
	served := startService(t, root)
	served.write(t, "pursuits", filepath.Join(root, "tests", "fixtures", "pursuits", "pursuits.yml"))
	on := newDesk(t, served.url)
	until := time.Now().AddDate(0, 0, 30).Format(time.DateOnly)

	if printed, stderr, exit := on.run(t, "focus", "show"); exit != 0 || !strings.Contains(printed, "No focus is in force") {
		t.Errorf("doit focus show with none set exited %d, printing:\n%s%s", exit, printed, stderr)
	}
	if printed, stderr, exit := on.run(t, "focus", "list"); exit != 0 || !strings.Contains(printed, "No focus has been set") {
		t.Errorf("doit focus list on an empty table exited %d, printing:\n%s%s", exit, printed, stderr)
	}
	if printed, _, _ := on.run(t, "next"); strings.Contains(printed, "focus through") {
		t.Errorf("doit next printed a focus line with none in force:\n%s", printed)
	}

	for _, refused := range [][]string{
		{"--statement", "Study", "--until", until, "--emphasis", "no-such-pursuit=2"},
		{"--statement", "Study", "--until", until, "--emphasis", "study-computer-science=0"},
		{"--statement", "Study", "--until", "2020-01-01"},
		{"--statement", "Study", "--until", until, "--emphasis", "study-computer-science"},
	} {
		if printed, stderr, exit := on.run(t, append([]string{"focus", "set"}, refused...)...); exit != 2 {
			t.Errorf("doit focus set %v exited %d, wanting the usage exit 2:\n%s%s", refused, exit, printed, stderr)
		}
	}

	printed, stderr, exit := on.run(t, "focus", "set", "--statement", "Study computer science first.", "--until", until,
		"--emphasis", "study-computer-science=2", "--json")
	var first struct {
		Focus   focusAnswer  `json:"focus"`
		Ended   *focusAnswer `json:"ended"`
		Changed bool         `json:"changed"`
	}
	if exit != 0 || json.Unmarshal([]byte(printed), &first) != nil || !first.Changed || first.Ended != nil ||
		first.Focus.Emphasis["study-computer-science"] != 2 || first.Focus.Standing != "in force" {
		t.Fatalf("doit focus set exited %d, printing:\n%s%s", exit, printed, stderr)
	}

	printed, stderr, exit = on.run(t, "next", "--json")
	var next struct {
		Focus     *focusAnswer `json:"focus"`
		OfferRows []struct {
			Name     string  `json:"name"`
			Emphasis string  `json:"emphasis"`
			Score    *string `json:"score"`
			Weight   *string `json:"weight"`
		} `json:"offer_rows"`
		ExplainRows []struct {
			Pick *string `json:"pick"`
		} `json:"explain_rows"`
	}
	if exit != 0 || json.Unmarshal([]byte(printed), &next) != nil || next.Focus == nil || next.Focus.FocusID != first.Focus.FocusID {
		t.Fatalf("doit next --json exited %d without the focus in force, printing:\n%s%s", exit, printed, stderr)
	}
	for _, row := range next.OfferRows {
		if row.Score == nil || row.Weight == nil {
			t.Errorf("next's row for %s carries no score or no weight", row.Name)
		}
		if row.Name == "study-computer-science" && row.Emphasis != "2" {
			t.Errorf("next's row for study-computer-science reads emphasis %q under a focus of 2", row.Emphasis)
		}
	}
	for _, row := range next.ExplainRows {
		if row.Pick == nil {
			t.Error("an explain row carries no pick, which a doit released before the score requires")
		}
	}
	if printed, stderr, exit := on.run(t, "next"); exit != 0 || !strings.Contains(printed, "focus through") ||
		!strings.Contains(printed, "study computer science first") {
		t.Errorf("doit next exited %d without the focus line, printing:\n%s%s", exit, printed, stderr)
	}

	if printed, stderr, exit := on.run(t, "focus", "set", "--statement", "Study computer science first.", "--until", until,
		"--emphasis", "study-computer-science=2"); exit != 0 || !strings.Contains(printed, "nothing changed") {
		t.Errorf("a set naming what the focus in force holds exited %d, printing:\n%s%s", exit, printed, stderr)
	}

	printed, stderr, exit = on.run(t, "focus", "set", "--statement", "Read more.", "--until", until, "--emphasis", "read-library=1.5")
	if exit != 0 || !strings.Contains(printed, "It replaces the focus") || !strings.Contains(printed, "read-library") {
		t.Errorf("a second set exited %d without replacing the first, printing:\n%s%s", exit, printed, stderr)
	}

	if printed, stderr, exit := on.run(t, "focus", "end", "--reason", "the term ended"); exit != 0 || !strings.Contains(printed, "Read more.") {
		t.Errorf("doit focus end exited %d, printing:\n%s%s", exit, printed, stderr)
	}
	if printed, stderr, exit := on.run(t, "focus", "end", "--reason", "again"); exit != 1 || !strings.Contains(stderr, "No focus is in force") {
		t.Errorf("ending with none in force exited %d, wanting 1:\n%s%s", exit, printed, stderr)
	}
	if printed, stderr, exit := on.run(t, "focus", "show"); exit != 0 || !strings.Contains(printed, "ended") ||
		!strings.Contains(printed, "the term ended") {
		t.Errorf("doit focus show after an end exited %d without naming how the last ended, printing:\n%s%s", exit, printed, stderr)
	}

	printed, stderr, exit = on.run(t, "focus", "list", "--json")
	var listed []focusAnswer
	if exit != 0 || json.Unmarshal([]byte(printed), &listed) != nil || len(listed) != 2 {
		t.Fatalf("doit focus list --json exited %d, printing:\n%s%s", exit, printed, stderr)
	}
	reasons := []string{}
	for _, held := range listed {
		if held.EndReason != nil {
			reasons = append(reasons, *held.EndReason)
		}
	}
	if strings.Join(reasons, ",") != "the term ended,replaced" || listed[1].FocusID != first.Focus.FocusID {
		t.Errorf("the list holds %+v, wanting the ended focus first and the replaced one after it", listed)
	}
	if printed, stderr, exit := on.run(t, "focus", "list"); exit != 0 || !strings.Contains(printed, "replaced") {
		t.Errorf("doit focus list exited %d without an ENDED cell reading replaced, printing:\n%s%s", exit, printed, stderr)
	}
}
