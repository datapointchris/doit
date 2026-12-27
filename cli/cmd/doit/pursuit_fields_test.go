package main

import (
	"encoding/json"
	"os"
	"strings"
	"testing"

	"github.com/spf13/pflag"
)

// The help a flag of `doit pursuits create` and `set` prints is the field's
// description in the record schema, the one source a later page reads too.
// A person reading `doit pursuits create --help` sees each flag's value named
// by its type, never by a command its help quotes.
func TestEachPursuitFlagCarriesTheSchemasHelpForItsField(t *testing.T) {
	data, err := os.ReadFile("../../../schemas/pursuit-records.schema.json")
	if err != nil {
		t.Fatal(err)
	}
	type described struct {
		Description string `json:"description"`
	}
	var schema struct {
		Properties struct {
			Records struct {
				Items struct {
					Properties struct {
						Settings struct {
							Properties map[string]described `json:"properties"`
						} `json:"settings"`
					} `json:"properties"`
				} `json:"items"`
			} `json:"records"`
		} `json:"properties"`
	}
	if err := json.Unmarshal(data, &schema); err != nil {
		t.Fatal(err)
	}
	fields := schema.Properties.Records.Items.Properties.Settings.Properties
	for _, verb := range []string{"create", "set"} {
		command := newPursuitsCreateCommand()
		if verb == "set" {
			command = newPursuitsSetCommand()
		}
		for _, field := range pursuitFields {
			flag := command.Flags().Lookup(field.flag())
			want := fields[field.key].Description
			if flag == nil || want == "" || field.help != want || !strings.HasPrefix(flag.Usage, strings.ReplaceAll(want, "`", "'")) {
				t.Errorf("doit pursuits %s --%s lacks the schema's help %q", verb, field.flag(), want)
				continue
			}
			if value, _ := pflag.UnquoteUsage(flag); strings.Contains(value, " ") {
				t.Errorf("doit pursuits %s --%s names its value %q in --help", verb, field.flag(), value)
			}
		}
	}
	if len(fields) != len(pursuitFields) {
		t.Errorf("the schema describes %d fields and the flags set %d", len(fields), len(pursuitFields))
	}
}
