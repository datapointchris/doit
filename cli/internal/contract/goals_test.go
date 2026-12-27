//go:build unix

package contract

import (
	"encoding/json"
	"net/http"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"

	"github.com/santhosh-tekuri/jsonschema/v6"

	serviceclient "github.com/datapointchris/doit/cli/internal/service"
)

const goalPursuits = `pursuits:
  read:
    description: Read
    weekly_minutes: 480
`

// On records shaped like the week of 2026-12-07, a goal of 8h a week on read
// shows 1h 00m of 8h by Saturday evening. Once the week ends, its period
// waits for review with the amount the goal held, and a renew freezes it.
// Each --json answer matches its file in schemas/.
func TestGoalVerbsSetShowAndReviewAPeriodThroughTheService(t *testing.T) {
	if testing.Short() {
		t.Skip("starts the Python service, which the commit hook's -short run leaves to CI")
	}
	root, err := filepath.Abs(filepath.Join("..", "..", ".."))
	if err != nil {
		t.Fatal(err)
	}
	clock := filepath.Join(t.TempDir(), "clock")
	moveClockTo := func(instant string) {
		t.Helper()
		if err := os.WriteFile(clock, []byte(instant), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	moveClockTo("2026-12-12T20:00:00-05:00")
	served := startService(t, root, "DOIT_API_CLOCK_FILE="+clock)
	served.writeText(t, "pursuits", goalPursuits)
	for _, at := range []string{"2026-12-11T19:00:00-05:00", "2026-12-12T19:00:00-05:00"} {
		body := `{"pursuit": "read", "duration_minutes": 30, "occurred_at": "` + at + `"}`
		response := served.send(t, http.MethodPost, "/api/v1/journal/done", strings.NewReader(body))
		_ = response.Body.Close()
		if response.StatusCode != http.StatusCreated {
			t.Fatalf("logging read at %s answered %d: %s", at, response.StatusCode, served.stderr)
		}
	}
	on := newDesk(t, served.url)
	schemas := schemasIn(t, filepath.Join(root, "schemas"))
	run := func(want int, args ...string) string {
		t.Helper()
		printed, stderr, exit := on.run(t, args...)
		if exit != want {
			t.Fatalf("doit %s exited %d, wanting %d, printing:\n%s%s", strings.Join(args, " "), exit, want, printed, stderr)
		}
		return printed + stderr
	}
	read := func(urn string, answer any, args ...string) {
		t.Helper()
		printed := run(0, append(args, "--json")...)
		raw, err := jsonschema.UnmarshalJSON(strings.NewReader(printed))
		if err != nil || json.Unmarshal([]byte(printed), answer) != nil {
			t.Fatalf("doit %s --json printed:\n%s", strings.Join(args, " "), printed)
		}
		matches(t, schemas, urn, "doit "+strings.Join(args, " "), raw)
	}

	if listed := run(0, "goals", "list"); !strings.Contains(listed, "doit goals set") {
		t.Errorf("doit goals list with no goal does not name doit goals set:\n%s", listed)
	}
	var none serviceclient.GoalPeriods
	read("urn:doit:goal-periods:v1", &none, "goals", "periods", "list")
	if len(none.Periods) != 0 {
		t.Errorf("doit goals periods list with no goal set holds %+v", none.Periods)
	}
	if set := run(0, "goals", "set", "read-weekly", "--statement", "Read eight hours a week", "--measure", "pursuit",
		"--measure-of", "read", "--period", "1w", "--amount", "480"); !strings.Contains(set, "1h 00m of 8h · 7h 00m left") {
		t.Errorf("doit goals set does not print where the period stands on one line:\n%s", set)
	}
	run(2, "goals", "set", "read-weekly")
	if second := run(1, "goals", "set", "read-more", "--statement", "Read more", "--measure", "pursuit",
		"--measure-of", "read", "--period", "1w", "--amount", "60"); !strings.Contains(second, "read-weekly") {
		t.Errorf("a second goal on read was refused without naming read-weekly:\n%s", second)
	}
	if shown := run(0, "goals", "show", "read-weekly"); !strings.Contains(shown, "1h 00m of 8h") {
		t.Errorf("doit goals show read-weekly on Saturday evening does not read 1h 00m of 8h:\n%s", shown)
	}
	var week serviceclient.Week
	read("urn:doit:week:v1", &week, "week")
	if printed := run(0, "week"); len(week.Goals) != 1 || !strings.Contains(printed, "1h 00m of 8h   7h 00m left") {
		t.Errorf("doit week on Saturday evening does not read 1h 00m of 8h for read-weekly:\n%s", printed)
	}
	// This service has no warehouse, and its life answers no habits, so both rows show their failure.
	var fit serviceclient.Fit
	read("urn:doit:week-fit:v1", &fit, "fit", "--amount", "read-weekly=240")
	if fit.ProposedText == nil || fit.NoHoursText == nil {
		t.Errorf("doit fit --amount read-weekly=240 names no proposed amount or no stated hours: %+v", fit)
	}
	fleet := slices.IndexFunc(fit.Rows, func(row serviceclient.FitRow) bool { return row.Name == "fleet, hours with Claude" })
	habits := slices.IndexFunc(fit.Groups, func(group serviceclient.FitGroup) bool { return group.Group == "habit" })
	if fleet < 0 || fit.Rows[fleet].Failed == nil || fit.Rows[fleet].Hours != nil || habits < 0 || fit.Groups[habits].Failed == nil {
		t.Errorf("doit fit with no warehouse and no habits in life priced the fleet row or the habits: %+v", fit)
	}
	run(0, "fit")
	run(2, "fit", "--amount", "read-weekly")
	run(2, "fit", "--amount", "no-such-goal=1")
	run(0, "goals", "set", "read-weekly", "--amount", "360")
	var shown serviceclient.GoalReadings
	read("urn:doit:goal-readings:v1", &shown, "goals", "show", "read-weekly")
	if settings := shown.Goal.Shown; settings.Amount != 360 || settings.Statement != "Read eight hours a week" {
		t.Errorf("a set of --amount 360 left %+v", settings)
	}

	moveClockTo("2026-12-14T09:00:00-05:00")
	var listed serviceclient.Goals
	read("urn:doit:goal-records:v1", &listed, "goals", "list")
	var waiting serviceclient.GoalPeriods
	read("urn:doit:goal-periods:v1", &waiting, "goals", "periods", "list")
	if len(waiting.Periods) != 1 || waiting.Periods[0].StartsOn != "2026-12-07" || waiting.Periods[0].Amount != 360 || listed.Waiting != 1 {
		t.Fatalf("after the week ended, the periods waiting are %+v", waiting.Periods)
	}
	if printed := run(0, "goals", "periods", "list"); !strings.Contains(printed, "1h 00m of 6h · 5h 00m short · nothing carried") {
		t.Errorf("doit goals periods list printed:\n%s", printed)
	}
	var answered serviceclient.PeriodAnswered
	if err := json.Unmarshal([]byte(run(0, "goals", "periods", "renew", "read-weekly", "--json")), &answered); err != nil ||
		answered.Period.Review != "renewed" || answered.Period.Done == nil || *answered.Period.Done != 60 {
		t.Fatalf("doit goals periods renew answered %+v, %v", answered.Period, err)
	}
	run(2, "goals", "periods", "renew", "read-weekly")
	var history serviceclient.GoalHistory
	read("urn:doit:goal-history:v1", &history, "goals", "history", "read-weekly")
	changes := make([]string, 0, len(history.Changes))
	for _, change := range history.Changes {
		changes = append(changes, change.Change)
	}
	if joined := strings.Join(changes, "\n"); !strings.Contains(joined, "amount 8h → 6h") || !strings.Contains(joined, "renewed") {
		t.Errorf("doit goals history read-weekly names:\n%s", joined)
	}
	var ended serviceclient.GoalWritten
	if err := json.Unmarshal([]byte(run(0, "goals", "end", "read-weekly", "--reason", "the week is enough", "--json")), &ended); err != nil ||
		ended.Goal.EndedAt == nil {
		t.Errorf("doit goals end answered %+v, %v", ended.Goal, err)
	}
}
