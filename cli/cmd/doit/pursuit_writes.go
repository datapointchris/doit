package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"slices"
	"sort"

	"github.com/datapointchris/goclikit"
	"github.com/datapointchris/gotermboard/terminalcontrol"
	"github.com/datapointchris/gotermstyle"
	"github.com/spf13/cobra"

	"github.com/datapointchris/doit/cli/internal/service"
)

func newPursuitsCreateCommand() *cobra.Command {
	var asJSON bool
	cmd := &cobra.Command{
		Use:   "create <pursuit>",
		Short: "Add a pursuit, each flag setting one field of its record",
		Long: "Add a pursuit at the end of the register. Each flag sets one field of its record, and\n" +
			"`doit pursuits set` changes them later.\n\n" +
			"A pursuit declares how much of it you want, its pace, and what falling behind on it costs\n" +
			"against the others, its delay cost. The two never touch: an owed row scores its days\n" +
			"overdue times its delay cost times the focus's emphasis, and nothing moves a pace.\n\n" +
			"A pursuit takes at most one pace, --cadence or --weekly-minutes. One with neither is\n" +
			"tracked: never due and never offered, so it takes no delay cost, and still logged and\n" +
			"counted in `doit today` and `doit pursuits drift`.\n\n" +
			"A pace applies from the first time doit reads it, so changing one never reprices the days\n" +
			"before the change. `doit pursuits reset <pursuit>` forgives what a pursuit owes.\n\n" +
			"--resolve, --evidence, --resolve-where, --evidence-where and --groups take JSON. The\n" +
			"service refuses a record the register cannot hold, naming the field.",
		Example: "  doit pursuits create walk --description 'Walk outside' --cadence 1d --delay-cost 2\n" +
			"  doit pursuits create read --description 'A book on the shelf' --weekly-minutes 120\n" +
			"  doit pursuits create chores --cadence 3d --resolve '{\"app\": \"life\", \"path\": \"/tasks\"}' --label name --id id",
		Args: cobra.ExactArgs(1),
		RunE: func(cmd *cobra.Command, args []string) error {
			changed, err := changedFields(cmd.Flags(), pursuitFields)
			if err != nil {
				return err
			}
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			raw, created, err := client.CreatePursuit(cmd.Context(), args[0], appliedTo(nil, changed))
			var refused *service.Refused
			if errors.As(err, &refused) && refused.Status == http.StatusConflict {
				return goclikit.UsageError(err)
			}
			if err != nil {
				return refusedAsTyped(err)
			}
			refreshCompletionNames(cmd, client)
			if asJSON {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			said := "Created"
			if !created.Changed {
				said = "Already held"
			}
			return printPursuitRecord(cmd.OutOrStdout(), said, created.Record)
		},
	}
	addFieldFlags(cmd.Flags(), pursuitFields)
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}

func newPursuitsSetCommand() *cobra.Command {
	var asJSON bool
	cmd := &cobra.Command{
		Use:   "set <pursuit>",
		Short: "Change a pursuit's record, keeping each field no flag names",
		Long: "Change a pursuit's record. Each flag changes its own field, and every field that no flag\n" +
			"names keeps what the record holds. A 0, an empty value or --paused=false clears a field.\n\n" +
			"The set is refused where another write landed after this one read the pursuit, so run it\n" +
			"again on what that write left. `doit pursuits create --help` says what each field means.",
		Example: "  doit pursuits set walk --delay-cost 3\n" +
			"  doit pursuits set walk --paused        out of the order until --paused=false\n" +
			"  doit pursuits set read --reason ''     clear its reason",
		Args:              cobra.ExactArgs(1),
		ValidArgsFunction: completePursuitNames,
		RunE: func(cmd *cobra.Command, args []string) error {
			changed, err := changedFields(cmd.Flags(), pursuitFields)
			if err != nil {
				return err
			}
			if len(changed) == 0 {
				return goclikit.UsageError(errors.New("name what to change, with any of " + fieldFlagNames(pursuitFields)))
			}
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			held, err := heldPursuit(cmd, client, args[0])
			if err != nil {
				return err
			}
			raw, set, err := client.SetPursuit(cmd.Context(), held.Name, appliedTo(held.Settings, changed), held.Version)
			if err != nil {
				return refusedAsTyped(err)
			}
			refreshCompletionNames(cmd, client)
			if asJSON {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			said := "Set"
			// A set whose first answer was lost is sent again, and the service
			// answers the second send as unchanged. So nothing changed only
			// where the version read before the set still stands.
			if !set.Changed && set.Record.Version == held.Version {
				said = "Already held"
			}
			return printPursuitRecord(cmd.OutOrStdout(), said, set.Record)
		},
	}
	addFieldFlags(cmd.Flags(), pursuitFields)
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}

func newPursuitsDeleteCommand() *cobra.Command {
	var asJSON bool
	cmd := &cobra.Command{
		Use:   "delete <pursuit>",
		Short: "Delete a pursuit's record; its history and its journal stay",
		Long: "Delete a pursuit's record. Its history keeps it and its journal stays, so a\n" +
			"`doit pursuits create` of the same name starts it again. A delete the register would not\n" +
			"hold, such as of a pursuit a cycle names, is refused, naming what holds it.",
		Example:           "  doit pursuits delete walk",
		Args:              cobra.ExactArgs(1),
		ValidArgsFunction: completePursuitNames,
		RunE: func(cmd *cobra.Command, args []string) error {
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			held, err := heldPursuit(cmd, client, args[0])
			if err != nil {
				return err
			}
			raw, _, err := client.DeletePursuit(cmd.Context(), held.Name, held.Version)
			if err != nil {
				return refusedAsTyped(err)
			}
			refreshCompletionNames(cmd, client)
			if asJSON {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			palette := gotermstyle.PaletteFor(os.Stdout)
			_, err = fmt.Fprintf(cmd.OutOrStdout(), "%s %s. Its history and its journal stay.\n",
				palette.Paint(gotermstyle.CodeGreen, "Deleted"), terminalcontrol.Strip(held.Name))
			return err
		},
	}
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}

// heldPursuit is the record of the pursuit named name, as the service holds it now.
func heldPursuit(cmd *cobra.Command, client *service.Client, name string) (service.PursuitRecord, error) {
	held, err := client.PursuitRecords(cmd.Context())
	if err != nil {
		return service.PursuitRecord{}, err
	}
	found := slices.IndexFunc(held.Records, func(record service.PursuitRecord) bool { return record.Name == name })
	if found < 0 {
		return service.PursuitRecord{}, goclikit.UsageError(fmt.Errorf(
			"no pursuit is named %s. `doit pursuits list` names each one", terminalcontrol.Strip(name)))
	}
	return held.Records[found], nil
}

// refreshCompletionNames rewrites the names the shell completes after a write,
// and says so where it could not, because the write itself landed.
func refreshCompletionNames(cmd *cobra.Command, client *service.Client) {
	register, err := client.Register(cmd.Context())
	if err != nil {
		_, _ = fmt.Fprintln(cmd.ErrOrStderr(), "doit: the names the shell completes were not saved:", err)
		return
	}
	saveCompletionNames(cmd.ErrOrStderr(), register.Pursuits)
}

// printPursuitRecord prints said and the pursuit's name, then each field it
// holds, in the order the register writes them.
func printPursuitRecord(out io.Writer, said string, record service.PursuitRecord) error {
	palette := gotermstyle.PaletteFor(os.Stdout)
	if _, err := fmt.Fprintf(out, "%s %s.\n", palette.Paint(gotermstyle.CodeGreen, said), terminalcontrol.Strip(record.Name)); err != nil {
		return err
	}
	keys := make([]string, 0, len(record.Settings))
	for _, field := range pursuitFields {
		if _, held := record.Settings[field.key]; held {
			keys = append(keys, field.key)
		}
	}
	var rest []string
	for key := range record.Settings {
		if !slices.Contains(keys, key) {
			rest = append(rest, key)
		}
	}
	sort.Strings(rest)
	keys = append(keys, rest...)
	width := 0
	for _, key := range keys {
		width = max(width, len(key))
	}
	for _, key := range keys {
		var value string
		if json.Unmarshal(record.Settings[key], &value) != nil {
			var compact bytes.Buffer
			if err := json.Compact(&compact, record.Settings[key]); err != nil {
				return err
			}
			value = compact.String()
		}
		if _, err := fmt.Fprintf(out, "  %-*s  %s\n", width, key, terminalcontrol.Strip(value)); err != nil {
			return err
		}
	}
	return nil
}
