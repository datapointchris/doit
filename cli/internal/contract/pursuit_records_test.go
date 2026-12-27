//go:build unix

package contract

import (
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
// read of the records matches its file in schemas/.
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
	walk := func(what string) serviceclient.PursuitRecord {
		t.Helper()
		var answer map[string]any
		served.read(t, "/api/v1/pursuits", &answer)
		matches(t, schemas, "urn:doit:pursuit-records:v1", "GET /api/v1/pursuits "+what, answer)
		var held serviceclient.PursuitRecords
		served.read(t, "/api/v1/pursuits", &held)
		for _, record := range held.Records {
			if record.Name == "walk" {
				return record
			}
		}
		t.Fatalf("GET /api/v1/pursuits %s holds no walk: %+v", what, held.Records)
		return serviceclient.PursuitRecord{}
	}

	run(0, "create", "walk", "--description", "Walk outside", "--cadence", "1d", "--delay-cost", "2")
	created := walk("after the create")
	run(0, "set", "walk", "--delay-cost", "3", "--paused", "--reason", "Legs")
	set := walk("after the set")
	if set.Settings["delay_cost"] != 3.0 || set.Settings["paused"] != true || set.Settings["description"] != "Walk outside" {
		t.Fatalf("doit pursuits set walk --delay-cost 3 --paused left %+v", set.Settings)
	}
	run(0, "set", "walk", "--paused=false", "--reason", "")
	cleared := walk("after the clearing set")
	if _, paused := cleared.Settings["paused"]; paused || cleared.Settings["reason"] != nil || cleared.Settings["delay_cost"] != 3.0 {
		t.Fatalf("doit pursuits set walk --paused=false --reason '' left %+v", cleared.Settings)
	}

	client := serviceclient.New(served.url, oauth2.StaticTokenSource(&oauth2.Token{AccessToken: token}), "", "")
	_, _, err = client.SetPursuit(t.Context(), "walk", map[string]any{"cadence": "2d"}, created.Version)
	var refused *serviceclient.Refused
	if !errors.As(err, &refused) || refused.Status != http.StatusConflict || !strings.Contains(refused.Message, cleared.Version) {
		t.Fatalf("a set on the version the later sets moved past answered %v, wanting a 409 naming version %s", err, cleared.Version)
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
	if notes := walk("after the edit").Settings["notes"]; notes != "After lunch." {
		t.Fatalf("the comment typed above walk left notes %v", notes)
	}

	run(0, "create", "read", "--weekly-minutes", "120")
	run(0, "delete", "walk")
	var left serviceclient.PursuitRecords
	served.read(t, "/api/v1/pursuits", &left)
	if len(left.Records) != 1 || left.Records[0].Name != "read" {
		t.Fatalf("doit pursuits delete walk left %+v", left.Records)
	}
}
