package main

import (
	"errors"
	"fmt"
	"math"
	"net/http"
	"os"
	"strconv"
	"strings"

	"github.com/datapointchris/goclikit"
	"github.com/datapointchris/gotermstyle"
	"github.com/spf13/cobra"

	"github.com/datapointchris/doit/cli/internal/screens"
	"github.com/datapointchris/doit/cli/internal/service"
)

func newFocusCommand() *cobra.Command {
	cmd := goclikit.AsNamespace(&cobra.Command{
		Use:   "focus",
		Short: "Where attention goes until a last day, and how much each pursuit's score counts meanwhile",
		Long: "Where attention goes until a last day, in your words, and an emphasis for each pursuit\n" +
			"it names. `doit next` multiplies an owed pursuit's score by its emphasis, which is 1 for\n" +
			"every pursuit the focus does not name.\n\n" +
			"One focus is in force at a time. Setting one ends the one before it as replaced, and a\n" +
			"focus whose last day has passed lapses, with every emphasis back at 1.",
		Example: "  doit focus show   the focus in force and each emphasis\n" +
			"  doit focus set --statement \"Finish the work projects\" --until 2026-12-31 --emphasis work=1.5\n" +
			"  doit focus end --reason \"the projects shipped early\"\n" +
			"  doit focus list   every focus, the latest set first",
		GroupID: whatYouDeclared,
	})
	cmd.AddCommand(newFocusShowCommand(), newFocusSetCommand(), newFocusEndCommand(), newFocusListCommand())
	return cmd
}

func newFocusShowCommand() *cobra.Command {
	var asJSON bool
	cmd := &cobra.Command{
		Use:   "show",
		Short: "The focus in force and each pursuit's emphasis",
		Long: "The focus in force and each pursuit's emphasis. With none in force it says so, and names\n" +
			"the last focus with the day it lapsed or ended.",
		Example: "  doit focus show         the focus in force\n" +
			"  doit focus show --json  the focus in force and the last one set, as data",
		Args: cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			raw, standing, err := client.FocusStanding(cmd.Context())
			if err != nil {
				return err
			}
			if asJSON {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			return screens.FocusStanding(cmd.OutOrStdout(), standing, screens.TerminalWidths(), gotermstyle.PaletteFor(os.Stdout))
		},
	}
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}

func newFocusSetCommand() *cobra.Command {
	var statement, until string
	var emphases []string
	var asJSON bool
	cmd := &cobra.Command{
		Use:   "set",
		Short: "Set a focus from now through its last day, ending the one in force",
		Long: "Set a focus from now through its last day, ending the one in force as replaced.\n\n" +
			"--emphasis names a pursuit and the factor its score is multiplied by, above 0. A factor\n" +
			"above 1 brings the pursuit forward while it is owed, and one below 1 sends it back. It\n" +
			"never changes what a pursuit owes. Setting what the focus in force already holds changes\n" +
			"nothing.",
		Example: "  doit focus set --statement \"Finish the work projects, and get back into exercise\" \\\n" +
			"    --until 2026-12-31 --emphasis work=1.5 --emphasis exercise=1.5\n" +
			"  doit focus set --statement \"A quiet month\" --until 2027-01-31   names no pursuit",
		Args: cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			if strings.TrimSpace(statement) == "" {
				return goclikit.UsageError(errors.New("--statement is required: where attention should go, in your words"))
			}
			if until == "" {
				return goclikit.UsageError(errors.New("--until is required: the focus's last day, as YYYY-MM-DD"))
			}
			emphasis, err := emphasisOf(emphases)
			if err != nil {
				return err
			}
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			raw, set, err := client.SetFocus(cmd.Context(), service.FocusAsked{Statement: statement, Until: until, Emphasis: emphasis})
			if asJSON && raw != nil {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			// The service refuses what was typed, such as a day gone by or a
			// name no pursuit carries, so the refusal is a usage mistake.
			var refused *service.Refused
			if errors.As(err, &refused) && refused.Status == http.StatusUnprocessableEntity {
				return goclikit.UsageError(err)
			}
			if err != nil {
				return err
			}
			out := cmd.OutOrStdout()
			switch {
			case !set.Changed:
				_, _ = fmt.Fprintln(out, "The focus in force already holds this, so nothing changed.")
			case set.Ended != nil:
				_, _ = fmt.Fprintf(out, "Set. It replaces the focus that held through %s.\n", set.Ended.Until)
			}
			return screens.FocusStanding(out, service.FocusStanding{Current: &set.Focus, Latest: &set.Focus},
				screens.TerminalWidths(), gotermstyle.PaletteFor(os.Stdout))
		},
	}
	cmd.Flags().StringVar(&statement, "statement", "", "Where attention should go, in your words")
	cmd.Flags().StringVar(&until, "until", "", "The focus's last day, as YYYY-MM-DD; it holds through that day")
	cmd.Flags().StringArrayVar(&emphases, "emphasis", nil, "A pursuit and its factor, as <pursuit>=<factor>; repeat for each")
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}

// emphasisOf reads each --emphasis as <pursuit>=<factor>. The service checks
// that each name is a pursuit and each factor is above 0.
func emphasisOf(given []string) (map[string]float64, error) {
	emphasis := map[string]float64{}
	for _, pair := range given {
		name, text, found := strings.Cut(pair, "=")
		name = strings.TrimSpace(name)
		if !found || name == "" {
			return nil, goclikit.UsageError(fmt.Errorf("--emphasis %q: give it as <pursuit>=<factor>, such as work=1.5", pair))
		}
		factor, err := strconv.ParseFloat(strings.TrimSpace(text), 64)
		if err != nil || math.IsNaN(factor) || math.IsInf(factor, 0) {
			return nil, goclikit.UsageError(fmt.Errorf("--emphasis %q: %q is not a number", pair, text))
		}
		if _, twice := emphasis[name]; twice {
			return nil, goclikit.UsageError(fmt.Errorf("--emphasis names %s twice", name))
		}
		emphasis[name] = factor
	}
	return emphasis, nil
}

func newFocusEndCommand() *cobra.Command {
	var reason string
	var asJSON bool
	cmd := &cobra.Command{
		Use:   "end",
		Short: "End the focus in force before its last day, saying why",
		Long: "End the focus in force before its last day, saying why. Every emphasis goes back to 1.\n" +
			"With no focus in force there is nothing to end, and it exits 1.",
		Example: "  doit focus end --reason \"the projects shipped early\"",
		Args:    cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			if strings.TrimSpace(reason) == "" {
				return goclikit.UsageError(errors.New("--reason is required: why the focus ends before its last day"))
			}
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			raw, ended, err := client.EndFocus(cmd.Context(), reason)
			if asJSON && raw != nil {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			if err != nil {
				return err
			}
			_, _ = fmt.Fprintf(cmd.OutOrStdout(), "Ended the focus that held through %s: %s\n", ended.Focus.Until, ended.Focus.Statement)
			return nil
		},
	}
	cmd.Flags().StringVar(&reason, "reason", "", "Why the focus ends before its last day")
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}

func newFocusListCommand() *cobra.Command {
	var asJSON bool
	cmd := &cobra.Command{
		Use:   "list",
		Short: "Every focus, the latest set first",
		Long: "Every focus, the latest set first. ENDED reads - for the focus in force, lapsed for one\n" +
			"whose last day passed with nothing ending it, and otherwise the day it ended and why. A\n" +
			"set ends the focus before it as replaced.",
		Example: "  doit focus list         every focus and how it ended\n" +
			"  doit focus list --json  the same focuses as data",
		Args: cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			raw, focuses, err := client.Focuses(cmd.Context())
			if err != nil {
				return err
			}
			if asJSON {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			return screens.Focuses(cmd.OutOrStdout(), focuses, screens.TerminalWidths(), gotermstyle.PaletteFor(os.Stdout))
		},
	}
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}
