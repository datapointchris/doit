package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"maps"
	"math"
	"strings"

	"github.com/datapointchris/goclikit"
	"github.com/spf13/pflag"
)

// pursuitField is one field of a pursuit's record, as a flag of `doit pursuits
// create` and `doit pursuits set`.
type pursuitField struct {
	// key is the field's name in the record, and its flag is key with each
	// underscore a hyphen.
	key  string
	kind fieldKind
	// help is the field's description in schemas/pursuit-records.schema.json,
	// which TestEachPursuitFlagCarriesTheSchemasHelpForItsField holds equal.
	help string
	// form says how to type a value whose flag type does not say it, or "".
	// Its backquoted word is the value's name in --help, as pflag reads one.
	form string
}

// fieldKind is how a flag's value becomes the field's value.
type fieldKind int

const (
	textField fieldKind = iota
	// costField is a number above 0.
	costField
	// wholeField is a whole number above 0.
	wholeField
	switchField
	// jsonField is a mapping or a read, typed as JSON, because a shell has no
	// other way to name one.
	jsonField
	// pathsField is one dotted path, or a list of them where the flag repeats.
	pathsField
)

// pursuitFields are every field a pursuit's record takes, in the order the
// register writes them.
var pursuitFields = []pursuitField{
	{
		key: "description", kind: textField, form: "",
		help: "The thing itself, in a few plain words. It titles the row where the pursuit has no resolve, so it names what you would do.",
	},
	{
		key: "reason", kind: textField, form: "",
		help: "Why it costs what it does. `doit pursuits list`, `drift`, `dormant` and `doit next --explain` print it, and nothing adjusts by it.",
	},
	{
		key: "delay_cost", kind: costField, form: "",
		help: "What falling behind on it costs against the rest: a number above 0, and 1 where it is left out. A pursuit wanted out of the order is paused instead.",
	},
	{
		key: "cadence", kind: textField, form: "",
		help: "One occurrence every so many whole days, such as 3d. A pursuit takes cadence or weekly_minutes, and one with neither is tracked: never due, still logged and counted.",
	},
	{
		key: "weekly_minutes", kind: wholeField, form: "",
		help: "This many minutes a week, which measures the pursuit in time, so `doit pursuits log` asks how long each sitting took.",
	},
	{
		key: "until", kind: textField, form: "As a `date`, YYYY-MM-DD.",
		help: "An end date. After it the pursuit pauses and says so.",
	},
	{
		key: "paused", kind: switchField, form: "",
		help: "Keeps the pursuit but out of the order, and the days it spends paused ask for nothing.",
	},
	{
		key: "resolve", kind: jsonField, form: "As `json`, such as {\"app\": \"life\", \"path\": \"/tasks\", \"query\": {\"limit\": 3}}.",
		help: "A read answering \"specifically what?\": {app, path, query} asks GET <app>/api/v1/<path>. One row is a decision, and several are choices.",
	},
	{
		key: "resolve_where", kind: jsonField, form: "As `json`, such as {\"category\": \"home\"}.",
		help: "Field to value pairs keeping only the rows that are this pursuit, where the app's query has no filter for it.",
	},
	{
		key: "choices_shown", kind: wholeField, form: "",
		help: "How many choices to show where three is not the number. It also lists them under the pursuit on the desk panel.",
	},
	{
		key: "items", kind: textField, form: "",
		help: "The key holding the rows where the read nests them.",
	},
	{
		key: "label", kind: textField, form: "",
		help: "The field of each row to show.",
	},
	{
		key: "id", kind: textField, form: "",
		help: "The field of each row that fills {id} in view and on_log.",
	},
	{
		key: "context", kind: pathsField, form: "Repeat it for each `path`.",
		help: "Where the item lives, shown after its title: one dotted path or several. A number indexes a list, as in projects.0.name.",
	},
	{
		key: "detail", kind: textField, form: "",
		help: "The field to take a one-sentence gist from. `doit next --json` and the journal entry carry it, and the row does not.",
	},
	{
		key: "view", kind: textField, form: "",
		help: "A command that opens the item in full, with {id} filled in. doit prints it and never runs it.",
	},
	{
		key: "on_log", kind: textField, form: "",
		help: "A command `doit pursuits log` runs once it has named the item, such as completing the task, with {id} filled in.",
	},
	{
		key: "evidence", kind: jsonField, form: "As `json`, such as {\"app\": \"life\", \"path\": \"/tasks\", \"query\": {\"status\": \"completed\"}}.",
		help: "A read written as resolve is, answering rows of what got done, so a pursuit done in its own app stops being offered. It must reach back to the zero point, because each day a limit drops is owed.",
	},
	{
		key: "evidence_time", kind: textField, form: "",
		help: "The timestamp field on each evidence row.",
	},
	{
		key: "evidence_items", kind: textField, form: "",
		help: "The key holding the evidence rows where they are nested.",
	},
	{
		key: "evidence_where", kind: jsonField, form: "As `json`, such as {\"category\": \"home\"}.",
		help: "Field to value pairs selecting the evidence rows that count.",
	},
	{
		key: "groups", kind: jsonField, form: "As `json`, such as {\"morning\": {\"stretch\": {\"description\": \"Stretch\"}}}.",
		help: "A heading: group name to {item id: item}, with the one pace over them that any item done pays. Each item takes a description, an optional command and evidence. `doit next` offers an item from the group done longest ago.",
	},
	{
		key: "notes", kind: textField, form: "",
		help: "Your own words about it. A comment typed above its entry in `doit pursuits edit` lands here, and the edit shows it there again. Nothing reads it.",
	},
}

func (f pursuitField) flag() string { return strings.ReplaceAll(f.key, "_", "-") }

// usage is the flag's line in --help: the field's help, then how to type it.
// The help's backquotes become single quotes, because pflag would print the
// first backquoted command as the flag's value name.
func (f pursuitField) usage() string {
	help := strings.ReplaceAll(f.help, "`", "'")
	if f.form == "" {
		return help
	}
	return help + " " + f.form
}

// addPursuitFieldFlags declares a flag for each field on flags.
func addPursuitFieldFlags(flags *pflag.FlagSet) {
	for _, field := range pursuitFields {
		switch field.kind {
		case costField:
			flags.Float64(field.flag(), 0, field.usage())
		case wholeField:
			flags.Int(field.flag(), 0, field.usage())
		case switchField:
			flags.Bool(field.flag(), false, field.usage())
		case pathsField:
			flags.StringArray(field.flag(), nil, field.usage())
		case textField, jsonField:
			flags.String(field.flag(), "", field.usage())
		}
	}
}

// fieldFlagNames is every field's flag, for a refusal that names them.
func fieldFlagNames() string {
	names := make([]string, 0, len(pursuitFields))
	for _, field := range pursuitFields {
		names = append(names, "--"+field.flag())
	}
	return strings.Join(names, ", ")
}

// changedFields is each field whose flag was given, with the value it sets,
// or nil where the flag's value clears the field: a 0, an empty value or
// --paused=false.
func changedFields(flags *pflag.FlagSet) (map[string]json.RawMessage, error) {
	changed := map[string]json.RawMessage{}
	for _, field := range pursuitFields {
		if !flags.Changed(field.flag()) {
			continue
		}
		value, err := fieldValue(flags, field)
		if err != nil {
			return nil, goclikit.UsageError(err)
		}
		changed[field.key] = value
	}
	return changed, nil
}

// fieldValue is what the flag of field was given, as the record holds it, or
// nil where it clears the field. A JSON flag's text is sent as typed, so the
// keys of a heading's groups keep the order they were typed in.
func fieldValue(flags *pflag.FlagSet, field pursuitField) (json.RawMessage, error) {
	name := field.flag()
	switch field.kind {
	case costField:
		cost, err := flags.GetFloat64(name)
		if err != nil || cost == 0 {
			return nil, err
		}
		if math.IsNaN(cost) || math.IsInf(cost, 0) || cost < 0 {
			return nil, fmt.Errorf("--%s %v: give a number above 0, or 0 to clear it", name, cost)
		}
		return json.Marshal(cost)
	case wholeField:
		whole, err := flags.GetInt(name)
		if err != nil || whole == 0 {
			return nil, err
		}
		if whole < 0 {
			return nil, fmt.Errorf("--%s %d: give a whole number above 0, or 0 to clear it", name, whole)
		}
		return json.Marshal(whole)
	case switchField:
		on, err := flags.GetBool(name)
		if err != nil || !on {
			return nil, err
		}
		return json.RawMessage("true"), nil
	case pathsField:
		paths, err := flags.GetStringArray(name)
		if err != nil {
			return nil, err
		}
		paths = nonEmpty(paths)
		switch len(paths) {
		case 0:
			return nil, nil
		case 1:
			return json.Marshal(paths[0])
		}
		return json.Marshal(paths)
	case jsonField:
		text, err := flags.GetString(name)
		if err != nil || strings.TrimSpace(text) == "" {
			return nil, err
		}
		var object map[string]json.RawMessage
		if err := json.Unmarshal([]byte(text), &object); err != nil {
			return nil, fmt.Errorf("--%s: %q is not a JSON object (%v). %s", name, text, err, strings.ReplaceAll(field.form, "`", ""))
		}
		return json.RawMessage(text), nil
	case textField:
		text, err := flags.GetString(name)
		if err != nil || strings.TrimSpace(text) == "" {
			return nil, err
		}
		return json.Marshal(text)
	}
	return nil, errors.New("--" + name + " has no reading")
}

func nonEmpty(texts []string) []string {
	kept := make([]string, 0, len(texts))
	for _, text := range texts {
		if strings.TrimSpace(text) != "" {
			kept = append(kept, text)
		}
	}
	return kept
}

// appliedTo is held's settings with each changed field set, and each nil one
// removed. held is not changed.
func appliedTo(held, changed map[string]json.RawMessage) map[string]json.RawMessage {
	settings := maps.Clone(held)
	if settings == nil {
		settings = map[string]json.RawMessage{}
	}
	for key, value := range changed {
		if value == nil {
			delete(settings, key)
			continue
		}
		settings[key] = value
	}
	return settings
}
