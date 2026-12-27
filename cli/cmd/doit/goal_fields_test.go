package main

import (
	"encoding/json"
	"os"
	"slices"
	"testing"
)

// Each setting the goal schema describes has a flag of `doit goals set`. A
// setting the schema marks readOnly is the service's, and --minutes-per-unit
// sets rate_basis, so none of them has one.
func TestEachGoalSettingTheSchemaDescribesHasAFlag(t *testing.T) {
	data, err := os.ReadFile("../../../schemas/goal-records.schema.json")
	if err != nil {
		t.Fatal(err)
	}
	var schema struct {
		Definitions struct {
			Settings struct {
				Properties map[string]struct {
					ReadOnly bool `json:"readOnly"`
				} `json:"properties"`
			} `json:"settings"`
		} `json:"definitions"`
	}
	if err := json.Unmarshal(data, &schema); err != nil {
		t.Fatal(err)
	}
	command := newGoalsSetCommand()
	flagged := []string{"rate_basis"}
	for key, setting := range schema.Definitions.Settings.Properties {
		if setting.ReadOnly {
			flagged = append(flagged, key)
		}
	}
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
