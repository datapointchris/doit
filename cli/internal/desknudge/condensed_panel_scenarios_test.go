package desknudge

import (
	"context"
	"encoding/json"
	"fmt"
	"reflect"
	"slices"
	"strings"
	"testing"
)

// keysIn are every key and untick key a view names, wherever it sits.
func keysIn(part any) []string {
	var found []string
	switch part := part.(type) {
	case map[string]any:
		for _, field := range []string{"key", "untick_key"} {
			if key, ok := part[field].(string); ok {
				found = append(found, key)
			}
		}
		for _, value := range part {
			found = append(found, keysIn(value)...)
		}
	case []any:
		for _, value := range part {
			found = append(found, keysIn(value)...)
		}
	}
	return found
}

func TestThePanelKeepsEveryEntryAndShowsEachSetAsItsOwnPick(t *testing.T) {
	f := newFakeDesk(t)
	f.view = testdata(t, "desk-panel-view-condensed-day.json")
	var view map[string]any
	if err := json.Unmarshal(f.view, &view); err != nil {
		t.Fatal(err)
	}
	matches(t, schemaCompiler(t), "urn:doit:desk-panel-view:v2", "the condensed day's view", view)
	watch := f.started()
	shown := f.desk.Show()

	// The page draws the view that the panel document keeps, and doit tui draws its rows, so each holds every entry.
	var kept map[string]any
	if err := json.Unmarshal(shown.View, &kept); err != nil || !reflect.DeepEqual(kept, view) {
		t.Fatalf("the panel document keeps a view other than the one the service answered: %v", err)
	}
	listed := map[string]Row{}
	for _, row := range shown.Rows {
		for _, key := range []*string{row.Key, row.UntickKey} {
			if key != nil {
				listed[*key] = row
			}
		}
	}
	for _, key := range keysIn(view) {
		if _, ok := listed[key]; !ok {
			t.Errorf("the panel's rows hold no %s, so doit tui could not pick it", key)
		}
	}

	// Each set is its own pick: each checklist item's row counts its sets, and each tick or untick changes one.
	for _, checklist := range view["habits"].(map[string]any)["checklists"].([]any) {
		for _, raw := range checklist.(map[string]any)["items"].([]any) {
			item := raw.(map[string]any)
			row := listed[item["key"].(string)]
			sets := fmt.Sprintf("· %v of %v sets", item["ticks"], item["target"])
			if row.Kind != KindTick || row.UntickKey == nil || *row.UntickKey != item["untick_key"] || !strings.HasSuffix(row.Text, sets) {
				t.Errorf("%s's row is %+v, want a tick row ending %q that takes a set back by %s", item["name"], row, sets, item["untick_key"])
			}
		}
	}

	ctx := context.Background()
	offered := func(key string) []int {
		t.Helper()
		step, err := watch.Pick(ctx, key, nil, "", false)
		if err != nil || step.Step != StepMinutes {
			t.Fatalf("picking %s answered %+v, %v; want its minutes step", key, step, err)
		}
		var amounts []int
		for _, row := range step.Rows {
			if row.Kind == KindLogMinutes {
				amounts = append(amounts, *row.Minutes)
			}
		}
		return amounts
	}
	if amounts := offered("pursuit:sketch"); !slices.Equal(amounts, []int{45}) {
		t.Errorf("a timed chip with a usual amount offers %v, want its usual 45", amounts)
	}
	if amounts := offered("pursuit:run"); !slices.Equal(amounts, minutesWithoutUsual) {
		t.Errorf("a timed chip with no usual amount offers %v, want %v", amounts, minutesWithoutUsual)
	}

	early := shown.Clock.Early
	if early == nil {
		t.Fatal("the panel offers no answer while the clock counts, want too late to call a nudge")
	}
	twenty := 20
	for _, pick := range []struct {
		key     string
		minutes *int
		note    string
	}{
		{key: "pursuit:read", minutes: &twenty, note: "chapter two"},
		{key: "log_minutes:45:pursuit:sketch", note: "charcoal study"},
		{key: "pursuit:chore", note: "vacuumed the stairs"},
		{key: "pursuit:tasks:533"},
		{key: "review:tidy-the-notes"},
		{key: "tick:11"},
		{key: "tick:11"},
		{key: "untick:11"},
		{key: early.Key},
	} {
		if _, err := watch.Pick(ctx, pick.key, pick.minutes, pick.note, false); err != nil {
			t.Fatalf("picking %s answered %v, want it done", pick.key, err)
		}
		watch.Wait()
	}

	type logged struct {
		Pursuit string
		Minutes any
		Note    any
		Item    any
	}
	answers, logs := f.posted()
	if len(answers) != 1 || answers[0].Answer != "too_late" {
		t.Errorf("the service took the answers %+v, want the too late picked as %s", answers, early.Key)
	}
	var journal []logged
	for _, log := range logs {
		var item any
		if chosen, ok := log["item"].(map[string]any); ok {
			item = chosen["id"]
		}
		journal = append(journal, logged{log["pursuit"].(string), log["duration_minutes"], log["note"], item})
	}
	want := []logged{
		{"read", 20.0, "chapter two", nil},
		{"sketch", 45.0, "charcoal study", nil},
		{"chore", nil, "vacuumed the stairs", nil},
		{"tasks", nil, nil, "533"},
	}
	if !reflect.DeepEqual(journal, want) {
		t.Errorf("the journal took %+v, want %+v", journal, want)
	}
	day := deskClockStart.Format(dayLayout)
	if ran := f.ran("tick-task"); !slices.EqualFunc(ran, [][]string{{"tick-task", "533", "Return the library books"}}, slices.Equal) {
		t.Errorf("the task's on_log ran %q, want it once on task 533", ran)
	}
	if !slices.Equal(f.reviews, []string{"tidy-the-notes " + day}) {
		t.Errorf("the service marked done %v, want the review row", f.reviews)
	}
	sets := [][]string{tickProgram("11", day).Argv, tickProgram("11", day).Argv, untickProgram("11", day).Argv}
	if ran := f.ran("life"); !slices.EqualFunc(ran, sets, slices.Equal) {
		t.Errorf("life ran %q, want two sets ticked and one taken back: %q", ran, sets)
	}
}
