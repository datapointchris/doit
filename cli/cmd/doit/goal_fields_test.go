package main

import (
	"encoding/json"
	"os"
	"slices"
	"testing"
)

// Each setting the goal schema describes has a flag of `doit goals set`. The
// service fills unit, and --minutes-per-unit sets rate_basis, so neither has one.
func TestEachGoalSettingTheSchemaDescribesHasAFlag(t *testing.T) {
	data, err := os.ReadFile("../../../schemas/goal-records.schema.json")
	if err != nil {
		t.Fatal(err)
	}
	var schema struct {
		Definitions struct {
			Settings struct {
				Properties map[string]json.RawMessage `json:"properties"`
			} `json:"settings"`
		} `json:"definitions"`
	}
	if err := json.Unmarshal(data, &schema); err != nil {
		t.Fatal(err)
	}
	command := newGoalsSetCommand()
	flagged := []string{"unit", "rate_basis"}
	for _, field := range goalFields {
		flagged = append(flagged, field.key)
		if command.Flags().Lookup(field.flag()) == nil {
			t.Errorf("doit goals set has no --%s", field.flag())
		}
	}
	for key := range schema.Definitions.Settings.Properties {
		if !slices.Contains(flagged, key) {
			t.Errorf("the schema describes setting %s, which no flag of doit goals set takes", key)
		}
	}
}
