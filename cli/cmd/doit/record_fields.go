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

// recordField is one field of a record's settings, as a flag of the verbs
// that write the record, such as `doit pursuits set` and `doit goals set`.
type recordField struct {
	// key is the field's name in the record, and its flag is key with each
	// underscore a hyphen.
	key  string
	kind fieldKind
	// help is the field's description in the record's schema, which a test
	// of each table holds equal.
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

func (f recordField) flag() string { return strings.ReplaceAll(f.key, "_", "-") }

// usage is the flag's line in --help: the field's help, then how to type it.
// The help's backquotes become single quotes, because pflag would print the
// first backquoted command as the flag's value name.
func (f recordField) usage() string {
	help := strings.ReplaceAll(f.help, "`", "'")
	if f.form == "" {
		return help
	}
	return help + " " + f.form
}

// addFieldFlags declares a flag for each of fields on flags.
func addFieldFlags(flags *pflag.FlagSet, fields []recordField) {
	for _, field := range fields {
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

// fieldFlagNames is each of fields' flags, for a refusal that names them.
func fieldFlagNames(fields []recordField) string {
	names := make([]string, 0, len(fields))
	for _, field := range fields {
		names = append(names, "--"+field.flag())
	}
	return strings.Join(names, ", ")
}

// changedFields is each field whose flag was given, with the value it sets,
// or nil where the flag's value clears the field: a 0, an empty value or
// --paused=false.
func changedFields(flags *pflag.FlagSet, fields []recordField) (map[string]json.RawMessage, error) {
	changed := map[string]json.RawMessage{}
	for _, field := range fields {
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
func fieldValue(flags *pflag.FlagSet, field recordField) (json.RawMessage, error) {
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
