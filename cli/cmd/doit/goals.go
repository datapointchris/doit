package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"strconv"
	"strings"

	"github.com/datapointchris/goclikit"
	"github.com/datapointchris/gotermstyle"
	"github.com/spf13/cobra"

	"github.com/datapointchris/doit/cli/internal/screens"
	"github.com/datapointchris/doit/cli/internal/service"
)

func newGoalsCommand() *cobra.Command {
	cmd := goclikit.AsNamespace(&cobra.Command{
		Use:   "goals",
		Short: "Goals above your pursuits: an amount each period, or a target by a date that derives one",
		Long: "A goal counts a measure over periods of a whole number of Monday weeks or calendar months,\n" +
			"such as 1w, 2w or 1mo, and may pace one pursuit. It asks an amount each period, or a target\n" +
			"by an end date, which divides into an amount a period.\n\n" +
			"Each period closes as it ends and waits for your review: renew it, recalculate it from the\n" +
			"target, change the amount, or end the goal. Until the review, a mark logged late still\n" +
			"counts in the period it happened in. Nothing a period left undone carries into the next.",
		Example: "  doit goals list                              every goal and where each stands\n" +
			"  doit goals show read-the-shelf               the goal read a year, a month and a week\n" +
			"  doit goals set paint-weekly --statement 'Paint once a week' --measure pursuit \\\n" +
			"    --measure-of paint --period 1w --amount 1\n" +
			"  doit goals periods list                      each closed period that waits for review",
		GroupID: whatYouDeclared,
	})
	cmd.AddCommand(
		newGoalsListCommand(), newGoalsShowCommand(), newGoalsSetCommand(), newGoalsEndCommand(),
		newGoalsHistoryCommand(), newGoalPeriodsCommand(),
	)
	return cmd
}

func newGoalsListCommand() *cobra.Command {
	var asJSON bool
	cmd := &cobra.Command{
		Use:   "list",
		Short: "Every goal, the period each stands in now and its long run, and how many periods wait for review",
		Long: "Every goal, what it asks a period and where its period stands now. Below them, each running\n" +
			"goal's long run: its done against the app's own total, such as the owned books, or against its\n" +
			"target where the app keeps no total. Each year's count and the last year's pace follow, with\n" +
			"the year that pace gets there. A goal with neither total shows a rate, a cell for each of the\n" +
			"last 13 weeks. A row whose app failed to read says so and shows no figure.",
		Example: "  doit goals list\n  doit goals list --json",
		Args:    cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			raw, listed, err := client.Goals(cmd.Context())
			if err != nil {
				return err
			}
			if asJSON {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			return screens.GoalList(cmd.OutOrStdout(), listed, screens.TerminalWidths(), gotermstyle.PaletteFor(os.Stdout))
		},
	}
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}

func newGoalsShowCommand() *cobra.Command {
	var amounts []float64
	var asJSON bool
	cmd := &cobra.Command{
		Use:   "show <goal>",
		Short: "One goal both ways: its target divided into an amount a period, and each amount rolled up to a date",
		Long: "One goal read a year, a month and a week: at the rate the last year went, at each amount\n" +
			"--amount names, at the amount that meets the target by the end, and at the amount in force.\n" +
			"Each row says when the target is met at its amount.",
		Example: "  doit goals show read-the-shelf\n" +
			"  doit goals show read-the-shelf --amount 1.7   add a row at 1.7 books a month",
		Args: cobra.ExactArgs(1),
		RunE: func(cmd *cobra.Command, args []string) error {
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			raw, shown, err := client.Goal(cmd.Context(), args[0], amounts)
			if err != nil {
				return refusedAsTyped(err)
			}
			if asJSON {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			return screens.GoalReadings(cmd.OutOrStdout(), shown, screens.TerminalWidths(), gotermstyle.PaletteFor(os.Stdout))
		},
	}
	cmd.Flags().Float64SliceVar(&amounts, "amount", nil, "An amount a period to read beside the rest; repeat for each")
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}

func newGoalsSetCommand() *cobra.Command {
	var asJSON bool
	cmd := &cobra.Command{
		Use:   "set <goal>",
		Short: "Set a goal, or change one, keeping each setting no flag names",
		Long: "Set a goal. Each flag changes its own setting, and every setting that no flag names keeps\n" +
			"what the goal holds. A 0 or an empty value clears a setting. A new goal names at least its\n" +
			"statement, measure and period, and an amount or a target with an end date.\n\n" +
			"--amount 0 derives the amount again: what is left of the target, over the periods left.\n" +
			"--minutes-per-unit measured takes the rate the goal's closed periods logged on its pursuit.\n\n" +
			"The set is refused where another write landed after this one read the goal, so run it\n" +
			"again on what that write left.",
		Example: "  doit goals set paint-weekly --statement 'Paint once a week' --measure pursuit \\\n" +
			"    --measure-of paint --period 1w --amount 1\n" +
			"  doit goals set read-the-shelf --statement 'Read the books I own within five years' \\\n" +
			"    --measure life.books_finished --pursuit read --period 1mo --starts-on 2027-01-01 \\\n" +
			"    --target 258 --ends-on 2031-12-31 --minutes-per-unit 480\n" +
			"  doit goals set read-the-shelf --minutes-per-unit measured",
		Args: cobra.ExactArgs(1),
		RunE: func(cmd *cobra.Command, args []string) error {
			changed, err := changedFields(cmd.Flags(), goalFields)
			if err != nil {
				return err
			}
			if len(changed) == 0 {
				return goclikit.UsageError(errors.New("name what to set, with any of " + fieldFlagNames(goalFields)))
			}
			if err := rateBasisOf(changed); err != nil {
				return goclikit.UsageError(err)
			}
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			held, _, err := client.HeldGoal(cmd.Context(), args[0])
			if err != nil {
				return err
			}
			settings := appliedTo(held.Settings, changed)
			delete(settings, "unit")
			raw, set, err := client.SetGoal(cmd.Context(), args[0], settings, held.Version)
			if err != nil {
				return refusedAsTyped(err)
			}
			if asJSON {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			said := "Set"
			// A set whose first answer was lost is sent again, and the service
			// answers the second send as unchanged. So nothing changed only
			// where the version read before the set still stands.
			if !set.Changed && set.Goal.Version == held.Version {
				said = "Already held"
			}
			return screens.GoalWritten(cmd.OutOrStdout(), said, set.Goal, screens.TerminalWidths(), gotermstyle.PaletteFor(os.Stdout))
		},
	}
	addFieldFlags(cmd.Flags(), goalFields)
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}

// rateBasisOf sets rate_basis beside a changed minutes_per_unit: assumed for a
// number, measured for the word, where the service then measures the rate.
func rateBasisOf(changed map[string]json.RawMessage) error {
	value, given := changed["minutes_per_unit"]
	if !given {
		return nil
	}
	if value == nil {
		changed["rate_basis"] = nil
		return nil
	}
	var text string
	if err := json.Unmarshal(value, &text); err != nil {
		return err
	}
	if strings.TrimSpace(text) == "measured" {
		changed["minutes_per_unit"] = nil
		changed["rate_basis"] = json.RawMessage(`"measured"`)
		return nil
	}
	minutes, err := strconv.ParseFloat(strings.TrimSpace(text), 64)
	if err != nil || minutes < 0 {
		return fmt.Errorf("--minutes-per-unit %q: give a number of minutes above 0, the word measured, or 0 to clear it", text)
	}
	if minutes == 0 {
		changed["minutes_per_unit"], changed["rate_basis"] = nil, nil
		return nil
	}
	changed["minutes_per_unit"], _ = json.Marshal(minutes)
	changed["rate_basis"] = json.RawMessage(`"assumed"`)
	return nil
}

func newGoalsEndCommand() *cobra.Command {
	var reason string
	var asJSON bool
	cmd := &cobra.Command{
		Use:   "end <goal>",
		Short: "End a goal now, keeping its periods and its history",
		Long: "End a goal now. Its period that waits for review is answered ended, and an older one still\n" +
			"open is renewed unreviewed. A period whose measure cannot be read, such as a habit deleted in\n" +
			"life, freezes with no done and a note saying why. The goal's pursuit is free to take another goal.",
		Example: "  doit goals end paint-weekly --reason 'painting moved to the weekend'",
		Args:    cobra.ExactArgs(1),
		RunE: func(cmd *cobra.Command, args []string) error {
			if strings.TrimSpace(reason) == "" {
				return goclikit.UsageError(errors.New("say why the goal ends, with --reason"))
			}
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			held, found, err := client.HeldGoal(cmd.Context(), args[0])
			if err != nil {
				return err
			}
			if !found {
				return goclikit.UsageError(fmt.Errorf("no goal named %s; `doit goals list` names each one", args[0]))
			}
			raw, ended, err := client.EndGoal(cmd.Context(), args[0], reason, held.Version)
			if err != nil {
				return refusedAsTyped(err)
			}
			if asJSON {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			said := "Ended"
			if !ended.Changed {
				said = "Already ended"
			}
			return screens.GoalWritten(cmd.OutOrStdout(), said, ended.Goal, screens.TerminalWidths(), gotermstyle.PaletteFor(os.Stdout))
		},
	}
	cmd.Flags().StringVar(&reason, "reason", "", "Why the goal ends")
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}

func newGoalsHistoryCommand() *cobra.Command {
	var asJSON bool
	cmd := &cobra.Command{
		Use:     "history [<goal>]",
		Short:   "Every change to each goal and its periods, by name, oldest first",
		Example: "  doit goals history\n  doit goals history read-the-shelf",
		Args:    cobra.MaximumNArgs(1),
		RunE: func(cmd *cobra.Command, args []string) error {
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			goal := ""
			if len(args) == 1 {
				goal = args[0]
			}
			raw, history, err := client.GoalHistory(cmd.Context(), goal)
			if err != nil {
				return refusedAsTyped(err)
			}
			if asJSON {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			return screens.GoalHistory(cmd.OutOrStdout(), history, screens.TerminalWidths(), gotermstyle.PaletteFor(os.Stdout))
		},
	}
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}

func newGoalPeriodsCommand() *cobra.Command {
	cmd := goclikit.AsNamespace(&cobra.Command{
		Use:   "periods",
		Short: "Each closed period that waits for review, and the answers it takes",
		Long: "A goal's period closes as it ends, and waits for one of four answers. renew keeps the\n" +
			"amount, recalculate divides what is left of the target over the periods left, change sets\n" +
			"an amount, and end ends the goal. The answer freezes what the period did. Where the next\n" +
			"period closes first, the waiting one is renewed unreviewed.",
		Example: "  doit goals periods list\n" +
			"  doit goals periods renew read-the-shelf\n" +
			"  doit goals periods change read-the-shelf --amount 3",
	})
	cmd.AddCommand(
		newGoalPeriodsListCommand(),
		newGoalPeriodAnswerCommand("renew", "Keep the amount for the periods to come"),
		newGoalPeriodAnswerCommand("recalculate", "Set the amount that meets the target by the end, from what is done"),
		newGoalPeriodAnswerCommand("change", "Set the amount that --amount names"),
		newGoalPeriodAnswerCommand("end", "End the goal at this review"),
	)
	return cmd
}

func newGoalPeriodsListCommand() *cobra.Command {
	var asJSON bool
	cmd := &cobra.Command{
		Use:     "list",
		Short:   "Each closed period that waits for review, with what it did and what each answer sets",
		Example: "  doit goals periods list\n  doit goals periods list --json   with the amount recalculate would set",
		Args:    cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			raw, waiting, err := client.GoalPeriods(cmd.Context())
			if err != nil {
				return err
			}
			if asJSON {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			return screens.GoalPeriods(cmd.OutOrStdout(), waiting, screens.TerminalWidths(), gotermstyle.PaletteFor(os.Stdout))
		},
	}
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}

// newGoalPeriodAnswerCommand answers the review of the period a goal has
// waiting with answer.
func newGoalPeriodAnswerCommand(answer, short string) *cobra.Command {
	var amount float64
	var note string
	var asJSON bool
	cmd := &cobra.Command{
		Use:     answer + " <goal>",
		Short:   short,
		Example: fmt.Sprintf("  doit goals periods %s read-the-shelf", answer),
		Args:    cobra.ExactArgs(1),
		RunE: func(cmd *cobra.Command, args []string) error {
			asked := service.PeriodAnswer{Answer: answer}
			if answer == "change" {
				if amount <= 0 {
					return goclikit.UsageError(errors.New("name the amount each period asks from now, with --amount"))
				}
				asked.Amount = &amount
			}
			if strings.TrimSpace(note) != "" {
				asked.Note = &note
			}
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			held, found, err := client.HeldGoal(cmd.Context(), args[0])
			if err != nil {
				return err
			}
			if !found {
				return goclikit.UsageError(fmt.Errorf("no goal named %s; `doit goals list` names each one", args[0]))
			}
			if held.Waiting == nil {
				return goclikit.UsageError(fmt.Errorf("goal %s has no period waiting for review; `doit goals periods list` names each that waits", held.Name))
			}
			asked.Version = held.Version
			raw, answered, err := client.AnswerPeriod(cmd.Context(), held.Name, held.Waiting.StartsOn, asked)
			if err != nil {
				return refusedAsTyped(err)
			}
			if asJSON {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			return screens.PeriodAnswered(cmd.OutOrStdout(), answered, gotermstyle.PaletteFor(os.Stdout))
		},
	}
	if answer == "change" {
		cmd.Example = "  doit goals periods change read-the-shelf --amount 3"
		cmd.Flags().Float64Var(&amount, "amount", 0, "What each period asks from now, in the goal's unit")
	}
	cmd.Flags().StringVar(&note, "note", "", "Words to keep with the answer")
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}
