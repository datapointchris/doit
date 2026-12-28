package main

import (
	"context"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"

	"github.com/datapointchris/goclikit"
	"github.com/datapointchris/gotermstyle"
	"github.com/spf13/cobra"

	"github.com/datapointchris/doit/cli/internal/screens"
	"github.com/datapointchris/doit/cli/internal/service"
)

func newScenariosCommand() *cobra.Command {
	cmd := goclikit.AsNamespace(&cobra.Command{
		Use:   "scenarios",
		Short: "Goal sets and tracked weeks saved as text, each read over five years and set beside the others",
		Long: "A scenario is YAML you type: a note, the tracked week's hours and taken rows, and goals, each\n" +
			"with the settings `doit goals set` takes. A goal left without an amount derives one from its\n" +
			"target and its end. Each read prices it again, so nothing is kept but the text.\n\n" +
			"show reads a scenario a year, a month, a week and a day, month by month over five years, and\n" +
			"what adopting it writes. compare sets several side by side with the week's fit of each. adopt\n" +
			"puts one in force in one write: it ends each goal that covers a pursuit one of its goals paces,\n" +
			"sets its goals, and gives the tracked week its hours and taken rows.",
		Example: "  doit scenarios create shelf-in-five-years --from-goals   the goals in force, saved as one\n" +
			"  doit scenarios edit shelf-in-five-years                  its text in the editor\n" +
			"  doit scenarios compare as-2026-went shelf-in-five-years  side by side\n" +
			"  doit scenarios adopt shelf-in-five-years                 put it in force, after a prompt",
		GroupID: whatYouDeclared,
	})
	cmd.AddCommand(
		newScenariosListCommand(), newScenariosShowCommand(), newScenariosCreateCommand(), newScenariosEditCommand(),
		newScenariosHistoryCommand(), newScenariosCompareCommand(), newScenariosAdoptCommand(), newScenariosDeleteCommand(),
	)
	return cmd
}

func newScenariosListCommand() *cobra.Command {
	var asJSON bool
	cmd := &cobra.Command{
		Use:     "list",
		Short:   "Every saved scenario, newest edit first",
		Example: "  doit scenarios list\n  doit scenarios list --json",
		Args:    cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			raw, listed, err := client.Scenarios(cmd.Context())
			if err != nil {
				return err
			}
			if asJSON {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			return screens.ScenarioList(cmd.OutOrStdout(), listed, screens.TerminalWidths(), gotermstyle.PaletteFor(os.Stdout))
		},
	}
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}

func newScenariosShowCommand() *cobra.Command {
	var asJSON bool
	cmd := &cobra.Command{
		Use:   "show <scenario>",
		Short: "One scenario read every way, month by month over five years, and what adopting it writes",
		Long: "Each goal of the scenario a year, a month, a week and a day, the year its target is met, and\n" +
			"its hours a week as the fit prices it. Then the five years by month: the hours a week each\n" +
			"month asks, and what each goal has done by its end. Last, each goal adopting it adds, changes\n" +
			"and ends, and the tracked week's new hours and taken rows.",
		Example: "  doit scenarios show shelf-in-five-years\n  doit scenarios show shelf-in-five-years --json",
		Args:    cobra.ExactArgs(1),
		RunE: func(cmd *cobra.Command, args []string) error {
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			raw, shown, err := client.Scenario(cmd.Context(), args[0])
			if err != nil {
				return refusedAsTyped(err)
			}
			if asJSON {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			return screens.ScenarioShow(cmd.OutOrStdout(), shown, screens.TerminalWidths(), gotermstyle.PaletteFor(os.Stdout))
		},
	}
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}

// scenarioText is a saved scenario as the editor round-trips it, or the goals
// in force as its text where none is saved by that name.
func scenarioText(client *service.Client, name string) editedText {
	return editedText{
		name:  "scenario " + name,
		file:  "scenario-" + name,
		again: "doit scenarios edit " + name,
		load: func(ctx context.Context) (service.Document, bool, error) {
			_, shown, err := client.Scenario(ctx, name)
			if err == nil {
				return service.Document{Text: shown.Text, Version: shown.Version}, true, nil
			}
			var refused *service.Refused
			if !errors.As(err, &refused) || refused.Status != http.StatusNotFound {
				return service.Document{}, false, err
			}
			_, listed, err := client.Scenarios(ctx)
			return service.Document{Text: listed.FromGoalsText, Version: ""}, false, err
		},
		save: func(ctx context.Context, text, version string) error {
			_, _, err := client.SaveScenario(ctx, name, text, version)
			return err
		},
	}
}

// savedScenario is whether a scenario is saved by name, as the list names each one.
func savedScenario(ctx context.Context, client *service.Client, name string) (service.Scenarios, bool, error) {
	_, listed, err := client.Scenarios(ctx)
	if err != nil {
		return listed, false, err
	}
	for _, scenario := range listed.Scenarios {
		if scenario.Name == name {
			return listed, true, nil
		}
	}
	return listed, false, nil
}

// textFromFile is a scenario's text as a file holds it, or as stdin does where the path is "-".
func textFromFile(cmd *cobra.Command, path string) (string, error) {
	if path == "-" {
		text, err := io.ReadAll(cmd.InOrStdin())
		return string(text), err
	}
	text, err := os.ReadFile(path)
	return string(text), err
}

// saveScenarioFromFile saves the text a file holds as the scenario, built on
// version, with no editor. When the service refuses the text, nothing is
// saved, and the refusal names its first fault.
func saveScenarioFromFile(cmd *cobra.Command, client *service.Client, name, path, version string) error {
	text, err := textFromFile(cmd, path)
	if err != nil {
		return goclikit.UsageError(err)
	}
	_, saved, err := client.SaveScenario(cmd.Context(), name, text, version)
	if err != nil {
		return refusedAsTyped(err)
	}
	said := "saved"
	if !saved.Changed {
		said = "holds that text already, so nothing was written"
	}
	_, err = fmt.Fprintf(cmd.OutOrStdout(), "scenario %s: %s.\n", name, said)
	return err
}

func newScenariosCreateCommand() *cobra.Command {
	var fromGoals bool
	var fromFile string
	cmd := &cobra.Command{
		Use:   "create <scenario>",
		Short: "Write a new scenario in the editor, starting from the goals in force, or save those goals or a file as one",
		Long: "Open the editor on the goals in force and the tracked week, written as a scenario, and save\n" +
			"what the editor leaves. --from-goals saves that text as it is, with no editor. --from-file\n" +
			"saves the text a file holds, or stdin's with -, with no editor.",
		Example: "  doit scenarios create shelf-in-five-years\n  doit scenarios create as-it-stands --from-goals\n" +
			"  doit scenarios create paint-weekly --from-file paint-weekly.yml",
		Args: cobra.ExactArgs(1),
		RunE: func(cmd *cobra.Command, args []string) error {
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			name := args[0]
			listed, found, err := savedScenario(cmd.Context(), client, name)
			if err != nil {
				return err
			}
			if found {
				return goclikit.UsageError(fmt.Errorf("scenario %s is saved; `doit scenarios edit %s` edits it", name, name))
			}
			if fromFile != "" {
				return saveScenarioFromFile(cmd, client, name, fromFile, "")
			}
			if !fromGoals {
				_, err := editText(cmd, scenarioText(client, name))
				return refusedAsTyped(err)
			}
			if _, _, err := client.SaveScenario(cmd.Context(), name, listed.FromGoalsText, ""); err != nil {
				return refusedAsTyped(err)
			}
			_, err = fmt.Fprintf(cmd.OutOrStdout(), "scenario %s: saved from the goals in force.\n", name)
			return err
		},
	}
	cmd.Flags().BoolVar(&fromGoals, "from-goals", false, "Save the goals in force and the tracked week as the scenario, with no editor")
	cmd.Flags().StringVar(&fromFile, "from-file", "", "Save the text this file holds as the scenario, with no editor; - reads stdin")
	cmd.MarkFlagsMutuallyExclusive("from-goals", "from-file")
	return cmd
}

func newScenariosEditCommand() *cobra.Command {
	var fromFile string
	cmd := &cobra.Command{
		Use:   "edit <scenario>",
		Short: "Edit a scenario's text in the editor, comments and all, or replace it with a file's",
		Long: "Open the scenario's text in $VISUAL or $EDITOR, and save it once the editor writes and exits.\n" +
			"The service checks the whole text first, and a refusal names the first fault and reopens the\n" +
			"edit. A save that another save moved past keeps the edit and asks which text to start from.\n" +
			"--from-file replaces the text with a file's, or stdin's with -, with no editor. When the\n" +
			"service refuses that text, nothing is saved.",
		Example: "  doit scenarios edit shelf-in-five-years\n  doit scenarios edit shelf-in-five-years --from-file shelf.yml",
		Args:    cobra.ExactArgs(1),
		RunE: func(cmd *cobra.Command, args []string) error {
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			name := args[0]
			listed, found, err := savedScenario(cmd.Context(), client, name)
			if err != nil {
				return err
			} else if !found {
				return goclikit.UsageError(fmt.Errorf("no scenario named %s; `doit scenarios create %s` writes one", name, name))
			}
			if fromFile == "" {
				_, err = editText(cmd, scenarioText(client, name))
				return refusedAsTyped(err)
			}
			version := ""
			for _, scenario := range listed.Scenarios {
				if scenario.Name == name {
					version = scenario.Version
				}
			}
			return saveScenarioFromFile(cmd, client, name, fromFile, version)
		},
	}
	cmd.Flags().StringVar(&fromFile, "from-file", "", "Replace the text with the one this file holds, with no editor; - reads stdin")
	return cmd
}

func newScenariosHistoryCommand() *cobra.Command {
	var asJSON bool
	cmd := &cobra.Command{
		Use:     "history <scenario>",
		Short:   "Every saved version of a scenario, its delete among them, oldest first",
		Example: "  doit scenarios history shelf-in-five-years",
		Args:    cobra.ExactArgs(1),
		RunE: func(cmd *cobra.Command, args []string) error {
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			raw, history, err := client.ScenarioHistory(cmd.Context(), args[0])
			if err != nil {
				return refusedAsTyped(err)
			}
			if asJSON {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			return screens.ScenarioHistory(cmd.OutOrStdout(), history, screens.TerminalWidths(), gotermstyle.PaletteFor(os.Stdout))
		},
	}
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}

func newScenariosCompareCommand() *cobra.Command {
	var asJSON bool
	cmd := &cobra.Command{
		Use:   "compare <scenario> [<scenario>...]",
		Short: "Scenarios side by side: each goal a year, a month, a week and a day, when its target is met, and each fit",
		Long: "One column for each scenario named, in that order. Each goal reads a year, a month, a week\n" +
			"and a day, the year its target is met, and its hours a week. The fit's rows end the table,\n" +
			"each priced as adopting that scenario would put it in force. A goal a scenario leaves out\n" +
			"shows — there.",
		Example: "  doit scenarios compare as-2026-went 20-a-year shelf-in-five-years\n" +
			"  doit scenarios compare as-2026-went shelf-in-five-years --json",
		Args: cobra.MinimumNArgs(1),
		RunE: func(cmd *cobra.Command, args []string) error {
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			raw, compared, err := client.CompareScenarios(cmd.Context(), args)
			if err != nil {
				return refusedAsTyped(err)
			}
			if asJSON {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			return screens.ScenarioCompare(cmd.OutOrStdout(), compared, screens.TerminalWidths(), gotermstyle.PaletteFor(os.Stdout))
		},
	}
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}

func newScenariosAdoptCommand() *cobra.Command {
	var yes, asJSON bool
	cmd := &cobra.Command{
		Use:   "adopt <scenario>",
		Short: "Put a scenario in force in one write: end the goals it replaces, set its goals and its week",
		Long: "Print what adopting the scenario writes, then ask: each goal it adds and changes, each running\n" +
			"goal it ends because that goal covers a pursuit one of its goals paces, and the tracked week's\n" +
			"new hours and taken rows. Every end, every set and the week land in one write, or none does.\n" +
			"An end is final: no later set or adoption takes the name of a goal it ended.\n" +
			"The write names the plan it printed, so a goal or the week that moved since refuses it.\n" +
			"--yes adopts with no question, which is how a script adopts.",
		Example: "  doit scenarios adopt shelf-in-five-years\n  doit scenarios adopt shelf-in-five-years --yes",
		Args:    cobra.ExactArgs(1),
		RunE: func(cmd *cobra.Command, args []string) error {
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			out, name := cmd.OutOrStdout(), args[0]
			_, shown, err := client.Scenario(cmd.Context(), name)
			if err != nil {
				return refusedAsTyped(err)
			}
			if shown.ReadFailed != nil {
				return errors.New(*shown.ReadFailed)
			}
			plan := *shown.Adoption
			// Under --json, stdout carries only the answer, so the plan and the question go to stderr.
			planOut, planTerminal := out, os.Stdout
			if asJSON {
				planOut, planTerminal = cmd.ErrOrStderr(), os.Stderr
			}
			widths, palette := screens.TerminalWidths(), gotermstyle.PaletteFor(planTerminal)
			_, _ = fmt.Fprintf(planOut, "Adopting scenario %s:\n", name)
			screens.ScenarioPlan(planOut, plan, widths, palette)
			if plan.Refused != nil {
				return fmt.Errorf("scenario %s cannot be adopted, so nothing is written: %s", name, *plan.Refused)
			}
			if !plan.ChangesNothing && !yes {
				if !canAsk() {
					return goclikit.UsageError(fmt.Errorf("adopting %s writes goals and the tracked week, and nobody is here to answer; pass --yes to adopt", name))
				}
				if !confirmed(planOut, "Adopt it? [y/N] ") {
					_, err := fmt.Fprintln(planOut, "Nothing was written.")
					return err
				}
			}
			raw, adopted, err := client.AdoptScenario(cmd.Context(), name, shown.Version, plan.PlanVersion)
			if err != nil {
				return refusedAsTyped(err)
			}
			if asJSON {
				return printJSON(out, raw)
			}
			said := "adopted"
			if !adopted.Changed {
				said = "already in force, so nothing was written"
			}
			_, err = fmt.Fprintf(out, "scenario %s: %s.\n", name, said)
			return err
		},
	}
	cmd.Flags().BoolVarP(&yes, "yes", "y", false, "Adopt with no question")
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output the adoption's answer as JSON to stdout; the plan and the question go to stderr")
	return cmd
}

func newScenariosDeleteCommand() *cobra.Command {
	var asJSON bool
	cmd := &cobra.Command{
		Use:     "delete <scenario>",
		Short:   "Take a scenario off the list; its history keeps every version",
		Example: "  doit scenarios delete 20-a-year",
		Args:    cobra.ExactArgs(1),
		RunE: func(cmd *cobra.Command, args []string) error {
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			name := args[0]
			listed, _, err := savedScenario(cmd.Context(), client, name)
			if err != nil {
				return err
			}
			version := ""
			for _, scenario := range listed.Scenarios {
				if scenario.Name == name {
					version = scenario.Version
				}
			}
			if version == "" {
				return goclikit.UsageError(fmt.Errorf("no scenario named %s; `doit scenarios list` names each one", name))
			}
			raw, _, err := client.DeleteScenario(cmd.Context(), name, version)
			if err != nil {
				return refusedAsTyped(err)
			}
			if asJSON {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			_, err = fmt.Fprintf(cmd.OutOrStdout(), "scenario %s: deleted. `doit scenarios history %s` keeps every version.\n", name, name)
			return err
		},
	}
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}
