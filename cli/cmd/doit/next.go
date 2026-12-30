package main

import (
	"fmt"
	"os"
	"time"

	"github.com/datapointchris/gotermstyle"
	"github.com/spf13/cobra"

	"github.com/datapointchris/doit/cli/internal/deskfiles"
	"github.com/datapointchris/doit/cli/internal/screens"
	"github.com/datapointchris/doit/cli/internal/service"
)

func newNextCommand() *cobra.Command {
	var explain, reroll, asJSON bool
	cmd := &cobra.Command{
		Use:   "next",
		Short: "What to do now, from your pursuits",
		Long: "What to do now, from your pursuits.\n\n" +
			"A pursuit is something you mean to keep doing, at a pace you declare. The draw is\n" +
			"this table: everything owed, by score, then the rest by when each comes due. A score\n" +
			"is days overdue × the pursuit's delay cost × the emphasis the focus in force gives it.\n" +
			"A pile is rows waiting on you in another app. It is owed while more rows wait than its\n" +
			"limit allows. Its days overdue are then the days since rows last left it.\n\n" +
			"The draw stands for a while, so running this again shows the same one. `doit dashboard`\n" +
			"lists everything outstanding rather than ordering it.",
		Example: "  doit next            what to do now, with every other pursuit under it\n" +
			"  doit next --explain  the same draw with every factor behind each score\n" +
			"  doit next --reroll   a fresh draw, before the standing one expires\n" +
			"  doit next --json     the draw and the state behind it, as data",
		GroupID: whatToDoNow,
		Args:    cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			// The service reads a desk's name from its hostname's first label.
			machine, _ := os.Hostname()
			raw, answer, err := client.Next(cmd.Context(), machine, reroll)
			if err != nil {
				return err
			}
			if asJSON {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			descriptions := make(map[string]any, len(answer.Pursuits))
			for name, entry := range answer.Pursuits {
				descriptions[name] = entry.Description
			}
			if err := deskfiles.WriteCompletionNames(descriptions); err != nil {
				_, _ = fmt.Fprintln(cmd.ErrOrStderr(), "doit: the names the shell completes were not saved:", err)
			}
			widths, palette := screens.TerminalWidths(), gotermstyle.PaletteFor(os.Stdout)
			if explain {
				return screens.Explain(cmd.OutOrStdout(), answer, widths, palette)
			}
			return screens.Next(cmd.OutOrStdout(), answer, time.Now(), widths, palette)
		},
	}
	cmd.Flags().BoolVar(&explain, "explain", false, "The same draw with every number behind it")
	cmd.Flags().BoolVar(&reroll, "reroll", false, "Force a fresh draw before the standing one expires")
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}
