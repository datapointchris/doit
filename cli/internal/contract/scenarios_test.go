//go:build unix

package contract

import (
	"encoding/json"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/santhosh-tekuri/jsonschema/v6"

	serviceclient "github.com/datapointchris/doit/cli/internal/service"
)

const scenarioPursuits = `pursuits:
  read:
    description: Read
    weekly_minutes: 480
  art:
    description: Art
    cadence: 7d
`

// On Sat 26 Dec 2026, with a goal of 8h a week on read, each scenarios verb
// runs against this commit's service: create from the goals and in the
// editor, edit, show, compare, fit --scenario, adopt, history and delete.
// Adopting ends the goal on read and sets the shelf's, and each --json
// answer matches its file in schemas/.
func TestScenarioVerbsSaveCompareAdoptAndDeleteThroughTheService(t *testing.T) {
	if testing.Short() {
		t.Skip("starts the Python service, which the commit hook's -short run leaves to CI")
	}
	root, err := filepath.Abs(filepath.Join("..", "..", ".."))
	if err != nil {
		t.Fatal(err)
	}
	clock := filepath.Join(t.TempDir(), "clock")
	if err := os.WriteFile(clock, []byte("2026-12-26T20:00:00-05:00"), 0o600); err != nil {
		t.Fatal(err)
	}
	served := startService(t, root, "DOIT_API_CLOCK_FILE="+clock)
	served.writeText(t, "pursuits", scenarioPursuits)
	week := served.send(t, http.MethodPut, "/api/v1/tracked-week",
		strings.NewReader(`{"hours": 80, "taken": {"job": 12}, "habits_inside": {}, "budget_minutes": null, "version": ""}`))
	_ = week.Body.Close()
	if week.StatusCode != http.StatusOK {
		t.Fatalf("setting the tracked week answered %d: %s", week.StatusCode, served.stderr)
	}
	on := newDesk(t, served.url)
	schemas := schemasIn(t, filepath.Join(root, "schemas"))
	run := func(at desk, want int, args ...string) string {
		t.Helper()
		printed, stderr, exit := at.run(t, args...)
		if exit != want {
			t.Fatalf("doit %s exited %d, wanting %d, printing:\n%s%s", strings.Join(args, " "), exit, want, printed, stderr)
		}
		return printed + stderr
	}
	read := func(urn string, answer any, args ...string) {
		t.Helper()
		printed := run(on, 0, append(args, "--json")...)
		raw, err := jsonschema.UnmarshalJSON(strings.NewReader(printed))
		if err != nil || json.Unmarshal([]byte(printed), answer) != nil {
			t.Fatalf("doit %s --json printed:\n%s", strings.Join(args, " "), printed)
		}
		matches(t, schemas, urn, "doit "+strings.Join(args, " "), raw)
	}
	// typing is the desk with an editor that leaves the file as the shell command makes it.
	typing := func(name, command string) desk {
		t.Helper()
		editor := filepath.Join(on.home, name)
		// The edit verb reads an unchanged modification time as an editor that saved nothing.
		script := "#!/bin/sh\n" + command + " && touch -t 203001010000 \"$1\"\n"
		if err := os.WriteFile(editor, []byte(script), 0o700); err != nil {
			t.Fatal(err)
		}
		at := on
		at.env = append(append([]string(nil), on.env...), "VISUAL="+editor)
		return at
	}
	fixture := func(name string) string { return filepath.Join(root, "api", "tests", "book-scenarios", name+".yml") }

	run(on, 0, "goals", "set", "read-eight-hours", "--statement", "Read eight hours a week", "--measure", "pursuit",
		"--measure-of", "read", "--period", "1w", "--amount", "480")
	if listed := run(on, 0, "scenarios", "list"); !strings.Contains(listed, "doit scenarios create") {
		t.Errorf("doit scenarios list with none saved does not name doit scenarios create:\n%s", listed)
	}
	run(on, 0, "scenarios", "create", "as-it-stands", "--from-goals")
	run(on, 2, "scenarios", "create", "as-it-stands", "--from-goals")
	run(on, 2, "scenarios", "edit", "nobody")
	if saved := run(typing("type-the-shelf", "cp '"+fixture("shelf-in-five-years")+"' \"$1\""), 0, "scenarios", "create", "shelf"); !strings.Contains(saved, "scenario shelf: saved.") {
		t.Errorf("doit scenarios create shelf in the editor printed:\n%s", saved)
	}
	run(typing("type-a-note", "sed -i 's/^note: .*/note: Read the whole shelf by 2031/' \"$1\""), 0, "scenarios", "edit", "shelf")
	run(typing("type-twenty", "cp '"+fixture("20-a-year")+"' \"$1\""), 0, "scenarios", "create", "20-a-year")

	var listed serviceclient.Scenarios
	read("urn:doit:scenario-list:v1", &listed, "scenarios", "list")
	if len(listed.Scenarios) != 3 || listed.Scenarios[0].Name != "20-a-year" {
		t.Errorf("doit scenarios list holds %+v, wanting three, the newest edit first", listed.Scenarios)
	}
	var shown serviceclient.Scenario
	read("urn:doit:scenario:v1", &shown, "scenarios", "show", "shelf")
	if shown.Note == nil || *shown.Note != "Read the whole shelf by 2031" || len(shown.Months) != 60 || shown.Adoption == nil {
		t.Fatalf("doit scenarios show shelf answered %+v", shown)
	}
	if printed := run(on, 0, "scenarios", "show", "shelf"); !strings.Contains(printed, "ends read-eight-hours, which paces read") {
		t.Errorf("doit scenarios show shelf does not say adopting it ends read-eight-hours:\n%s", printed)
	}
	var compared serviceclient.ScenarioCompare
	read("urn:doit:scenario-compare:v1", &compared, "scenarios", "compare", "shelf", "20-a-year")
	if printed := run(on, 0, "scenarios", "compare", "shelf", "20-a-year"); !strings.Contains(printed, "258 books by") ||
		!strings.Contains(printed, "2031") || !strings.Contains(printed, "2039") {
		t.Errorf("doit scenarios compare shelf 20-a-year does not read the shelf by 2031 and 2039:\n%s", printed)
	}
	var fit serviceclient.Fit
	read("urn:doit:week-fit:v1", &fit, "fit", "--scenario", "shelf")
	if fit.ScenarioText == nil || fit.StatedHours == nil || *fit.StatedHours != 84 {
		t.Errorf("doit fit --scenario shelf did not price the scenario's week of 84h: %+v", fit)
	}
	run(on, 2, "fit", "--scenario", "nobody")

	if refused := run(on, 2, "scenarios", "adopt", "shelf"); !strings.Contains(refused, "--yes") {
		t.Errorf("doit scenarios adopt with nobody to answer does not name --yes:\n%s", refused)
	}
	if adopted := run(on, 0, "scenarios", "adopt", "shelf", "--yes"); !strings.Contains(adopted, "adds read-the-shelf") ||
		!strings.Contains(adopted, "scenario shelf: adopted.") {
		t.Errorf("doit scenarios adopt shelf --yes printed:\n%s", adopted)
	}
	var again serviceclient.ScenarioAdopted
	read("urn:doit:scenario-writes:v1#/definitions/adopted", &again, "scenarios", "adopt", "shelf", "--yes")
	var goals serviceclient.Goals
	served.read(t, "/api/v1/goals", &goals)
	ended := map[string]bool{}
	for _, goal := range goals.Goals {
		ended[goal.Name] = goal.EndedAt != nil
	}
	if again.Changed || !ended["read-eight-hours"] || ended["read-the-shelf"] {
		t.Errorf("adopting shelf left the goals ended as %v, and adopting it again changed %v", ended, again.Changed)
	}

	var history serviceclient.ScenarioHistory
	read("urn:doit:scenario-history:v1", &history, "scenarios", "history", "shelf")
	if len(history.Versions) != 2 {
		t.Errorf("doit scenarios history shelf holds %d versions, wanting its create and its edit", len(history.Versions))
	}
	run(on, 0, "scenarios", "history", "shelf")
	run(on, 0, "scenarios", "delete", "20-a-year")
	run(on, 2, "scenarios", "show", "20-a-year")
	run(on, 2, "scenarios", "delete", "20-a-year")
}
