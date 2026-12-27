//go:build unix

package contract

import (
	"encoding/json"
	"errors"
	"net/http"
	"path/filepath"
	"strings"
	"testing"

	"github.com/santhosh-tekuri/jsonschema/v6"
	"golang.org/x/oauth2"

	serviceclient "github.com/datapointchris/doit/cli/internal/service"
)

// doit tracked-week set, then show, reads back what was set against the
// service it ships beside. A second set keeps each field it names no flag
// for, a set on a version that the second set moved past is refused with
// 409, and what the service cannot hold exits 2. Each --json answer matches
// its file in schemas/.
func TestTrackedWeekSetThenShowReadsItBackAndAStaleSetIsRefused(t *testing.T) {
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
	show := func(what string) serviceclient.TrackedWeek {
		t.Helper()
		printed, stderr, exit := on.run(t, "tracked-week", "show", "--json")
		var week serviceclient.TrackedWeek
		raw, err := jsonschema.UnmarshalJSON(strings.NewReader(printed))
		if exit != 0 || err != nil || json.Unmarshal([]byte(printed), &week) != nil {
			t.Fatalf("doit tracked-week show --json %s exited %d, printing:\n%s%s", what, exit, printed, stderr)
		}
		matches(t, schemas, "urn:doit:tracked-week:v1", "tracked-week show "+what, raw)
		return week
	}
	set := func(args ...string) {
		t.Helper()
		if printed, stderr, exit := on.run(t, append([]string{"tracked-week", "set"}, args...)...); exit != 0 {
			t.Fatalf("doit tracked-week set %v exited %d, printing:\n%s%s", args, exit, printed, stderr)
		}
	}

	if unset := show("with none set"); unset.Version != "" || unset.ForecastDayMinutes != 120 {
		t.Errorf("doit tracked-week show with none set answered %+v", unset)
	}

	set("--hours", "84", "--taken", "job=10")
	first := show("after the first set")
	if first.Hours == nil || *first.Hours != 84 || first.Taken["job"] != 10 || first.Version == "" {
		t.Fatalf("doit tracked-week show after --hours 84 --taken job=10 answered %+v", first)
	}

	set("--habit-inside", "7=chores", "--budget-minutes", "90")
	second := show("after the second set")
	if second.Hours == nil || *second.Hours != 84 || second.Taken["job"] != 10 || second.HabitsInside["7"] != "chores" ||
		second.ForecastDayMinutes != 90 {
		t.Fatalf("a set naming only habits and the budget left %+v", second)
	}
	if printed, stderr, exit := on.run(t, "tracked-week", "show"); exit != 0 || !strings.Contains(printed, "84 hours a week tracked") {
		t.Errorf("doit tracked-week show exited %d without its hours, printing:\n%s%s", exit, printed, stderr)
	}

	client := serviceclient.New(served.url, oauth2.StaticTokenSource(&oauth2.Token{AccessToken: token}), "", "")
	eighty := 80.0
	_, _, err = client.SetTrackedWeek(t.Context(), serviceclient.TrackedWeekAsked{Hours: &eighty, Version: first.Version})
	var refused *serviceclient.Refused
	if !errors.As(err, &refused) || refused.Status != http.StatusConflict || !strings.Contains(refused.Message, second.Version) {
		t.Fatalf("a set on the version the second set moved past answered %v, wanting a 409 naming version %s", err, second.Version)
	}

	for _, typed := range [][]string{{"--habit-inside", "7=no-such-pursuit"}, {"--hours", "200"}, {"--taken", "job"}, {}} {
		if printed, stderr, exit := on.run(t, append([]string{"tracked-week", "set"}, typed...)...); exit != 2 {
			t.Errorf("doit tracked-week set %v exited %d, wanting the usage exit 2:\n%s%s", typed, exit, printed, stderr)
		}
	}
	if after := show("after the refusals"); after.Version != second.Version {
		t.Errorf("a refused set moved the tracked week from %s to %s", second.Version, after.Version)
	}
}
