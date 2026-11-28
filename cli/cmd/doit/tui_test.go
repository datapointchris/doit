package main

import (
	"encoding/json"
	"strings"
	"testing"

	"github.com/spf13/cobra"

	"github.com/datapointchris/doit/cli/internal/desknudge"
)

// An agent runs doit tui with no terminal, so it is refused rather than left
// waiting on a keyboard, and --json hands it the now tab's snapshot.
func TestDoitTuiRefusesWithNoTerminalAndPrintsTheNowTabsSnapshotWithJSON(t *testing.T) {
	if refused := runDoitWith(t, nil, "tui"); refused.exit != 2 {
		t.Errorf("doit tui with no terminal: exit %d, stderr %q; want exit 2", refused.exit, refused.stderr)
	}

	printed := runDoitWith(t, nil, "tui", "--view", "now", "--json")
	var panel desknudge.Panel
	if err := json.Unmarshal([]byte(printed.stdout), &panel); err != nil || printed.exit != 0 {
		t.Fatalf("doit tui --json: exit %d, %v\n%s%s", printed.exit, err, printed.stdout, printed.stderr)
	}
	if panel.SchemaVersion != desknudge.PanelSchemaVersion || panel.Step != desknudge.StepToday || len(panel.Rows) == 0 {
		t.Errorf("doit tui --json printed %+v; want today's step with the note that no rows are read yet", panel)
	}
}

// Bare doit opens the board where a person holds the terminal, and prints its help anywhere else,
// so an agent or a script sees no change.
func TestBareCommandOpensTheBoardOnATerminalAndPrintsHelpWithout(t *testing.T) {
	held := onTerminal
	t.Cleanup(func() { onTerminal = held })
	for _, terminal := range []bool{true, false} {
		onTerminal = func() bool { return terminal }
		root := newRootCommand()
		tui, _, err := root.Find([]string{"tui"})
		if err != nil {
			t.Fatal(err)
		}
		opened := false
		tui.RunE = func(*cobra.Command, []string) error {
			opened = true
			return nil
		}
		var out strings.Builder
		root.SetOut(&out)
		root.SetArgs([]string{})
		if err := root.Execute(); err != nil {
			t.Fatalf("bare doit with a terminal %t: %v", terminal, err)
		}
		if helped := strings.Contains(out.String(), "What to attend to now"); opened != terminal || helped == terminal {
			t.Errorf("bare doit with a terminal %t opened the board %t and printed its help %t", terminal, opened, helped)
		}
	}
}
