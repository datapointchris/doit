package main

import (
	"encoding/json"
	"os"
	"slices"
	"strings"
	"testing"
)

// The help each flag of `doit goals set` prints is its setting's description
// in the goal schema. The service fills unit, and --minutes-per-unit sets
// rate_basis, so neither has a flag.
func TestEachGoalFlagCarriesTheSchemasHelpForItsSetting(t *testing.T) {
	data, err := os.ReadFile("../../../schemas/goal-records.schema.json")
	if err != nil {
		t.Fatal(err)
	}
	var schema struct {
		Definitions struct {
			Settings struct {
				Properties map[string]struct {
					Description string `json:"description"`
				} `json:"properties"`
			} `json:"settings"`
		} `json:"definitions"`
	}
	if err := json.Unmarshal(data, &schema); err != nil {
		t.Fatal(err)
	}
	settings := schema.Definitions.Settings.Properties
	command := newGoalsSetCommand()
	flagged := []string{"unit", "rate_basis"}
	for _, field := range goalFields {
		flagged = append(flagged, field.key)
		flag := command.Flags().Lookup(field.flag())
		want := settings[field.key].Description
		if flag == nil || want == "" || field.help != want || !strings.HasPrefix(flag.Usage, strings.ReplaceAll(want, "`", "'")) {
			t.Errorf("doit goals set --%s lacks the schema's help %q", field.flag(), want)
		}
	}
	for key := range settings {
		if !slices.Contains(flagged, key) {
			t.Errorf("the schema describes setting %s, which no flag of doit goals set takes", key)
		}
	}
}
