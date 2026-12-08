//go:build unix

package contract

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/santhosh-tekuri/jsonschema/v6"
)

// focusAnswer is a focus as the service answers it, as far as this test reads it.
type focusAnswer struct {
	FocusID   string             `json:"focus_id"`
	Statement string             `json:"statement"`
	Emphasis  map[string]float64 `json:"emphasis"`
	EndReason *string            `json:"end_reason"`
	Standing  string             `json:"standing"`
}

type focusStanding struct {
	Current *focusAnswer `json:"in_force"`
	Latest  *focusAnswer `json:"latest"`
}

type focusSet struct {
	Focus   focusAnswer  `json:"focus"`
	Ended   *focusAnswer `json:"ended"`
	Changed bool         `json:"changed"`
}

// Each focus verb, against the service it ships beside: set, show, next's
// focus, a second set replacing the first, end, and list. Each --json answer a
// script parses matches its file in schemas/.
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
	schemas := schemasIn(t, filepath.Join(root, "schemas"))
	until := time.Now().AddDate(0, 0, 30).Format(time.DateOnly)
	read := func(into any, args ...string) any {
		t.Helper()
		printed, stderr, exit := on.run(t, append(args, "--json")...)
		raw, err := jsonschema.UnmarshalJSON(strings.NewReader(printed))
		if exit != 0 || err != nil || json.Unmarshal([]byte(printed), into) != nil {
			t.Fatalf("doit %s --json exited %d, printing:\n%s%s", strings.Join(args, " "), exit, printed, stderr)
		}
		return raw
	}
	var standing focusStanding
	matches(t, schemas, "urn:doit:focus-standing:v1", "focus show with none set", read(&standing, "focus", "show"))
	if standing.Current != nil || standing.Latest != nil {
		t.Errorf("doit focus show with none set answered %+v", standing)
	}
	var none []focusAnswer
	if read(&none, "focus", "list"); len(none) != 0 {
		t.Errorf("doit focus list on an empty table answered %+v", none)
	}
	var unfocused struct {
		Focus *focusAnswer `json:"focus"`
	}
	if read(&unfocused, "next"); unfocused.Focus != nil {
		t.Errorf("doit next answered a focus with none in force: %+v", unfocused.Focus)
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

	studyFirst := []string{"focus", "set", "--statement", "Study computer science first.", "--until", until, "--emphasis", "study-computer-science=2"}
	var first focusSet
	matches(t, schemas, "urn:doit:focus:v1", "the focus set", read(&first, studyFirst...).(map[string]any)["focus"])
	if !first.Changed || first.Ended != nil || first.Focus.Emphasis["study-computer-science"] != 2 || first.Focus.Standing != "in force" {
		t.Fatalf("doit focus set answered %+v", first)
	}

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
	answered := read(&next, "next")
	matches(t, schemas, "urn:doit:pursuit-state:v1", "next's state", answered.(map[string]any)["state"])
	if next.Focus == nil || next.Focus.FocusID != first.Focus.FocusID {
		t.Fatalf("doit next --json answered focus %+v, wanting %s", next.Focus, first.Focus.FocusID)
	}
	for _, row := range next.OfferRows {
		if row.Score == nil || row.Weight == nil {
			t.Errorf("next's row for %s carries no score or no weight, which a doit released before the score requires", row.Name)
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
	if printed, stderr, exit := on.run(t, "next"); exit != 0 || !strings.Contains(printed, "study computer science first") {
		t.Errorf("doit next exited %d without the focus's statement, printing:\n%s%s", exit, printed, stderr)
	}
	var listing struct{}
	matches(t, schemas, "urn:doit:pursuit-state:v1", "pursuits list's state", read(&listing, "pursuits", "list").(map[string]any)["state"])

	var again focusSet
	if read(&again, studyFirst...); again.Changed || again.Focus.FocusID != first.Focus.FocusID {
		t.Errorf("a set naming what the focus in force holds answered %+v", again)
	}
	var second focusSet
	read(&second, "focus", "set", "--statement", "Read more.", "--until", until, "--emphasis", "read-library=1.5")
	if second.Ended == nil || second.Ended.FocusID != first.Focus.FocusID || second.Ended.EndReason == nil || *second.Ended.EndReason != "replaced" {
		t.Errorf("a second set answered %+v, wanting the first ended as replaced", second)
	}

	if printed, stderr, exit := on.run(t, "focus", "end", "--reason", "the term ended"); exit != 0 || !strings.Contains(printed, "Read more.") {
		t.Errorf("doit focus end exited %d, printing:\n%s%s", exit, printed, stderr)
	}
	if printed, stderr, exit := on.run(t, "focus", "end", "--reason", "again"); exit != 1 {
		t.Errorf("ending with none in force exited %d, wanting 1:\n%s%s", exit, printed, stderr)
	}
	standing = focusStanding{}
	matches(t, schemas, "urn:doit:focus-standing:v1", "focus show after an end", read(&standing, "focus", "show"))
	if standing.Current != nil || standing.Latest == nil || standing.Latest.EndReason == nil || *standing.Latest.EndReason != "the term ended" {
		t.Errorf("doit focus show after an end answered %+v", standing)
	}

	var listed []focusAnswer
	for _, held := range read(&listed, "focus", "list").([]any) {
		matches(t, schemas, "urn:doit:focus:v1", "a listed focus", held)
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
}

// schemasIn compiles every file in the repository's schemas/, so a $ref by $id resolves.
func schemasIn(t *testing.T, dir string) *jsonschema.Compiler {
	t.Helper()
	files, err := filepath.Glob(filepath.Join(dir, "*.schema.json"))
	if err != nil || len(files) == 0 {
		t.Fatalf("no schema files in %s: %v", dir, err)
	}
	compiler := jsonschema.NewCompiler()
	compiler.AssertFormat()
	for _, file := range files {
		text, err := os.ReadFile(file)
		if err != nil {
			t.Fatal(err)
		}
		document, err := jsonschema.UnmarshalJSON(bytes.NewReader(text))
		if err != nil {
			t.Fatalf("%s: %v", file, err)
		}
		id, _ := document.(map[string]any)["$id"].(string)
		if err := compiler.AddResource(id, document); err != nil {
			t.Fatalf("%s: %v", file, err)
		}
	}
	return compiler
}

// matches fails the test where an answer the CLI printed breaks the schema named by id.
func matches(t *testing.T, compiler *jsonschema.Compiler, id, what string, answer any) {
	t.Helper()
	schema, err := compiler.Compile(id)
	if err != nil {
		t.Fatalf("%s: %v", id, err)
	}
	if err := schema.Validate(answer); err != nil {
		t.Errorf("%s does not match %s: %v", what, id, err)
	}
}
