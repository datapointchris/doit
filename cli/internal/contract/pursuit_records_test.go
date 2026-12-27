//go:build unix

package contract

import (
	"encoding/json"
	"errors"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"golang.org/x/oauth2"

	serviceclient "github.com/datapointchris/doit/cli/internal/service"
)

// doit pursuits create, set and delete each write one record against the
// service they ship beside. A set keeps each field that no flag names, and a
// 0, an empty value or --paused=false clears one. A set on a version another
// write moved past is refused with 409, and what was typed wrong exits 2.
// doit pursuits edit keeps a comment typed above an entry as its notes. The
// read of the records matches its file in schemas/. A set on a heading, such
// as the register's learn-the-fleet, keeps its groups and items in the order
// they were typed, because a heading offers the first item never done.
func TestPursuitsCreateSetDeleteAndEditWriteTheRecords(t *testing.T) {
	if testing.Short() {
		t.Skip("starts the Python service, which the commit hook's -short run leaves to CI")
	}
	root, err := filepath.Abs(filepath.Join("..", "..", ".."))
	if err != nil {
		t.Fatal(err)
	}
	served := startService(t, root)
	on := newDesk(t, served.url)
	schemas := schemasIn(t, filepath.Join(root, "schemas"))
	run := func(want int, args ...string) {
		t.Helper()
		if printed, stderr, exit := on.run(t, append([]string{"pursuits"}, args...)...); exit != want {
			t.Fatalf("doit pursuits %v exited %d, wanting %d, printing:\n%s%s", args, exit, want, printed, stderr)
		}
	}
	pursuit := func(name, what string) serviceclient.PursuitRecord {
		t.Helper()
		var answer map[string]any
		served.read(t, "/api/v1/pursuits", &answer)
		matches(t, schemas, "urn:doit:pursuit-records:v1", "GET /api/v1/pursuits "+what, answer)
		var held serviceclient.PursuitRecords
		served.read(t, "/api/v1/pursuits", &held)
		for _, record := range held.Records {
			if record.Name == name {
				return record
			}
		}
		t.Fatalf("GET /api/v1/pursuits %s holds no %s: %+v", what, name, held.Records)
		return serviceclient.PursuitRecord{}
	}
	walk := func(what string) map[string]any {
		t.Helper()
		settings := map[string]any{}
		for key, value := range pursuit("walk", what).Settings {
			var decoded any
			if err := json.Unmarshal(value, &decoded); err != nil {
				t.Fatalf("walk's %s is not JSON: %s", key, value)
			}
			settings[key] = decoded
		}
		return settings
	}

	run(0, "create", "walk", "--description", "Walk outside", "--cadence", "1d", "--delay-cost", "2")
	created := pursuit("walk", "after the create")
	run(0, "set", "walk", "--delay-cost", "3", "--paused", "--reason", "Legs")
	if set := walk("after the set"); set["delay_cost"] != 3.0 || set["paused"] != true || set["description"] != "Walk outside" {
		t.Fatalf("doit pursuits set walk --delay-cost 3 --paused left %+v", set)
	}
	run(0, "set", "walk", "--paused=false", "--reason", "")
	cleared := walk("after the clearing set")
	if _, paused := cleared["paused"]; paused || cleared["reason"] != nil || cleared["delay_cost"] != 3.0 {
		t.Fatalf("doit pursuits set walk --paused=false --reason '' left %+v", cleared)
	}
	clearedVersion := pursuit("walk", "after the clearing set").Version

	run(0, "create", "learn", "--cadence", "1d", "--groups",
		`{"zeta": {"z-first": {"description": "Z"}, "a-second": {"description": "A"}}, "alpha": {"only": {"description": "O"}}}`)
	run(0, "set", "learn", "--delay-cost", "2")
	groups := string(pursuit("learn", "after the set on a heading").Settings["groups"])
	if strings.Index(groups, "zeta") > strings.Index(groups, "alpha") || strings.Index(groups, "z-first") > strings.Index(groups, "a-second") {
		t.Fatalf("doit pursuits set learn --delay-cost 2 left the groups in another order: %s", groups)
	}

	client := serviceclient.New(served.url, oauth2.StaticTokenSource(&oauth2.Token{AccessToken: token}), "", "")
	_, _, err = client.SetPursuit(t.Context(), "walk", map[string]json.RawMessage{"cadence": json.RawMessage(`"2d"`)}, created.Version)
	var refused *serviceclient.Refused
	if !errors.As(err, &refused) || refused.Status != http.StatusConflict || !strings.Contains(refused.Message, clearedVersion) {
		t.Fatalf("a set on the version the later sets moved past answered %v, wanting a 409 naming version %s", err, clearedVersion)
	}
	for _, typed := range [][]string{
		{"set", "walk"},
		{"set", "nobody", "--delay-cost", "2"},
		{"set", "walk", "--cadence", "often"},
		{"set", "walk", "--resolve", "{"},
		{"create", "walk", "--cadence", "2d"},
	} {
		run(2, typed...)
	}

	editor := filepath.Join(on.home, "type-a-comment-above-walk")
	// The edit verb reads an unchanged modification time as an editor that
	// saved nothing, and a script can finish inside the clock's last tick.
	script := "#!/bin/sh\nawk '/^  walk:$/ { print \"  # After lunch.\" } { print }' \"$1\" > \"$1.typed\" &&\n" +
		"mv \"$1.typed\" \"$1\" && touch -t 203001010000 \"$1\"\n"
	if err := os.WriteFile(editor, []byte(script), 0o700); err != nil {
		t.Fatal(err)
	}
	edit := on
	edit.env = append(append([]string(nil), on.env...), "VISUAL="+editor)
	if printed, stderr, exit := edit.run(t, "pursuits", "edit"); exit != 0 || !strings.Contains(printed, "pursuits: saved.") {
		t.Fatalf("doit pursuits edit exited %d, printing:\n%s%s", exit, printed, stderr)
	}
	if notes := walk("after the edit")["notes"]; notes != "After lunch." {
		t.Fatalf("the comment typed above walk left notes %v", notes)
	}

	run(0, "create", "read", "--weekly-minutes", "120")
	run(0, "delete", "walk")
	var left serviceclient.PursuitRecords
	served.read(t, "/api/v1/pursuits", &left)
	if len(left.Records) != 2 || left.Records[0].Name != "learn" || left.Records[1].Name != "read" {
		t.Fatalf("doit pursuits delete walk left %+v", left.Records)
	}
}
