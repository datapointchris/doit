package main

import (
	"errors"
	"fmt"
	"io"
	"maps"
	"net/http"
	"os"
	"slices"
	"strconv"
	"strings"
	"time"

	"github.com/datapointchris/goclikit"
	"github.com/datapointchris/gotermboard/terminalcontrol"
	"github.com/datapointchris/gotermstyle"
	"github.com/spf13/cobra"

	"github.com/datapointchris/doit/cli/internal/actor"
	"github.com/datapointchris/doit/cli/internal/deskfiles"
	"github.com/datapointchris/doit/cli/internal/pursuits"
	"github.com/datapointchris/doit/cli/internal/screens"
	"github.com/datapointchris/doit/cli/internal/service"
)

func newPursuitsCommand() *cobra.Command {
	cmd := goclikit.AsNamespace(&cobra.Command{
		Use:   "pursuits",
		Short: "What `doit next` orders: each pursuit, its goal and its delay cost",
		Long: "What `doit next` orders: each pursuit, its goal and its delay cost. Bare `doit pursuits`\n" +
			"lists them, as `doit pursuits list` does.\n\n" +
			"A pursuit is something you mean to keep doing, at a pace you declare. Its delay cost is\n" +
			"what falling behind on it costs, 1 where it declares none, and it orders the pursuit\n" +
			"among those owed. A pile is rows waiting on you in another app, owed once more wait than\n" +
			"its limit, and read live, so nothing logs it. Each pursuit, pile and cycle is a record.\n" +
			"`doit pursuits create`, `set` and `delete` write one pursuit, and `doit pursuits edit`\n" +
			"opens every record as one text.",
		Example: "  doit pursuits list                   every pursuit and when it is next due\n" +
			"  doit pursuits set walk --paused      take walk out of the order\n" +
			"  doit pursuits log read --minutes 40  record a 40-minute sitting of a timed pursuit\n" +
			"  doit pursuits drift                  what each goal asked for against what you did",
		GroupID: whatYouDeclared,
		Args:    cobra.ArbitraryArgs,
		RunE: func(cmd *cobra.Command, args []string) error {
			if len(args) > 0 {
				return goclikit.UnknownCommand(cmd, args[0])
			}
			return listPursuits(cmd, false)
		},
	})
	cmd.AddCommand(
		newPursuitsListCommand(), newPursuitsLogCommand(), newPursuitsSkipCommand(), newPursuitsResumeCommand(),
		newPursuitsResetCommand(), newPursuitsDriftCommand(), newPursuitsDormantCommand(), newPursuitsEvidenceCommand(),
		newPursuitsCreateCommand(), newPursuitsSetCommand(), newPursuitsDeleteCommand(), newPursuitsEditCommand(),
		newPursuitsNamesCommand(),
	)
	return cmd
}

func newPursuitsListCommand() *cobra.Command {
	var asJSON bool
	cmd := &cobra.Command{
		Use:   "list",
		Short: "Every pursuit, its delay cost, goal and when it is next due, then every pile",
		Example: "  doit pursuits list         every pursuit and pile, its delay cost, goal and when it is due\n" +
			"  doit pursuits list --json  the same pursuits and the state behind them, as data",
		Args: cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error { return listPursuits(cmd, asJSON) },
	}
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}

// listPursuits prints every pursuit, and rewrites the names the shell completes.
func listPursuits(cmd *cobra.Command, asJSON bool) error {
	client, err := service.Open(cmd.Context())
	if err != nil {
		return err
	}
	raw, list, err := client.PursuitList(cmd.Context())
	if err != nil {
		return err
	}
	if asJSON {
		return printJSON(cmd.OutOrStdout(), raw)
	}
	saveCompletionNames(cmd.ErrOrStderr(), list.Pursuits)
	offers, err := client.Offers(cmd.Context())
	if err != nil {
		return err
	}
	return screens.PursuitList(cmd.OutOrStdout(), list, offers, screens.TerminalWidths(), gotermstyle.PaletteFor(os.Stdout))
}

// saveCompletionNames rewrites the names file that the zsh completion reads.
func saveCompletionNames(errOut io.Writer, register map[string]service.RegisterEntry) {
	descriptions := make(map[string]any, len(register))
	for name, entry := range register {
		descriptions[name] = entry.Description
	}
	if err := deskfiles.WriteCompletionNames(descriptions); err != nil {
		_, _ = fmt.Fprintln(errOut, "doit: the names the shell completes were not saved:", err)
	}
}

// completePursuitNames offers each pursuit in the names file as the first
// argument, with its description. A Tab reads only that file, so it asks no
// service, and a desk where nothing has written it is offered nothing.
func completePursuitNames(_ *cobra.Command, args []string, toComplete string) ([]cobra.Completion, cobra.ShellCompDirective) {
	if len(args) > 0 {
		return nil, cobra.ShellCompDirectiveNoFileComp
	}
	written, err := os.ReadFile(deskfiles.CompletionNamesPath())
	if err != nil {
		return nil, cobra.ShellCompDirectiveNoFileComp
	}
	var offered []cobra.Completion
	for line := range strings.Lines(string(written)) {
		line = strings.TrimSuffix(line, "\n")
		if line != "" && strings.HasPrefix(line, toComplete) {
			offered = append(offered, line)
		}
	}
	return offered, cobra.ShellCompDirectiveNoFileComp
}

func newPursuitsLogCommand() *cobra.Command {
	var ago, item string
	var on *string
	var minutes int
	var assumeYes, noWrite bool
	cmd := &cobra.Command{
		Use:   "log [pursuit] [note...]",
		Short: "Record having done one, writing through to the app that owns it",
		Long: "Record having done one, writing through to the app that owns it.\n\n" +
			"Pass every field to log in one line. Leave one out at a terminal and it is asked for,\n" +
			"with the pursuits listed and the current draw marked. A field already passed is never\n" +
			"asked about, and --no-input skips every question.",
		Example: "  doit pursuits log                                  pick the pursuit and answer what it asks\n" +
			"  doit pursuits log read --minutes 40 chapter three  all of it in one line, with a note\n" +
			"  doit pursuits log read --ago 3h --minutes 40       something you did earlier\n" +
			"  doit pursuits log chore --on 2026-11-04            something you did on an earlier day\n" +
			"  doit pursuits log tasks --item 532 --yes           complete the drawn task 532 with no question asked\n" +
			"  doit pursuits log chore --no-write                 record it without running the pursuit's on_log command",
		Args:              cobra.ArbitraryArgs,
		ValidArgsFunction: completePursuitNames,
		RunE: func(cmd *cobra.Command, args []string) error {
			occurredAt, err := pastInstant(*on, time.Now())
			if err != nil {
				return err
			}
			wanted := logWanted{assumeYes: assumeYes, noWrite: noWrite, ago: ago, occurredAt: occurredAt}
			if cmd.Flags().Changed("minutes") {
				wanted.minutes = &minutes
			}
			if cmd.Flags().Changed("item") {
				wanted.itemID = &item
			}
			if len(args) > 0 {
				wanted.name, wanted.words = args[0], args[1:]
			}
			return logPursuit(cmd, wanted)
		},
	}
	cmd.Flags().StringVar(&ago, "ago", "", "Log something you did earlier: a span such as 30s, 90m, 3h, 2d or 1w")
	on = addOnFlag(cmd)
	cmd.MarkFlagsMutuallyExclusive("ago", "on")
	cmd.Flags().Var((*minutesAboveZero)(&minutes), "minutes", "How long it took, in whole minutes (asked for when a pursuit is measured in time)")
	cmd.Flags().BoolVarP(&assumeYes, "yes", "y", false, "Run the pursuit's on_log command without asking. "+
		"Where nobody can be asked, a log whose on_log would run is refused without it or --no-write")
	cmd.Flags().BoolVar(&noWrite, "no-write", false, "Log only; never touch the owning app")
	cmd.Flags().StringVar(&item, "item", "", "The id of the choice you did, among the pursuit's current ones. Refused, naming the ids "+
		"it holds, where none carries it. Without it, several choices are asked about at a terminal and none is named otherwise")
	return cmd
}

// logWanted is what `doit pursuits log` was given.
type logWanted struct {
	name       string
	words      []string
	minutes    *int
	itemID     *string
	ago        string
	occurredAt string
	assumeYes  bool
	noWrite    bool
}

// pursuitUnnamed is the usage error of a command that needs a pursuit's name,
// where none was passed and nobody can be asked. verb names the command.
func pursuitUnnamed(verb string) error {
	return goclikit.UsageError(fmt.Errorf("which pursuit? Pass it as the argument:  doit pursuits %s <pursuit>", verb))
}

// logPursuit logs one pursuit, asking for whatever was not passed where
// someone can answer. Every log held on this desk is sent before the new one.
// The service's check matches the name and refuses bad minutes or items, so
// nothing runs or is written before it passes.
func logPursuit(cmd *cobra.Command, wanted logWanted) error {
	ctx, out, errOut := cmd.Context(), cmd.OutOrStdout(), cmd.ErrOrStderr()
	if wanted.name == "" && !canAsk() {
		return pursuitUnnamed("log")
	}
	client, err := service.Open(ctx)
	if err != nil {
		return err
	}
	held := pursuits.DeskHeldLogs()
	sent, waiting, err := sentHeld(cmd, client, held)
	if err != nil {
		return err
	}
	check, err := checkedPursuit(cmd, client, wanted)
	if errors.Is(err, errAbandoned) {
		_, _ = fmt.Fprintln(errOut, "  Nothing logged.")
		return exitCode(1)
	}
	if err != nil {
		return err
	}
	if slices.Contains(sent, check.Pursuit) {
		name := terminalcontrol.Strip(check.Pursuit)
		_, _ = fmt.Fprintf(errOut, "  That held log was %s's, so nothing more is logged. Run it again to log %s once more.\n", name, name)
		return nil
	}
	// A second log here would be stored beside the held one once the service takes both.
	if slices.Contains(waiting, check.Pursuit) {
		_, _ = fmt.Fprintf(errOut, "  A log of %s is already held for a service that takes it, so nothing more is logged.\n", terminalcontrol.Strip(check.Pursuit))
		return exitCode(1)
	}
	note := strings.Join(wanted.words, " ")
	if len(wanted.words) == 0 && canAsk() {
		if note, err = asked(out, "  note, or Enter to skip: "); err != nil {
			_, _ = fmt.Fprintln(errOut, "  Nothing logged.")
			return exitCode(1)
		}
	}
	if wanted.minutes == nil && check.MinutesRefusal != nil {
		if !canAsk() {
			return goclikit.UsageError(fmt.Errorf("%s: pass --minutes <n>", *check.MinutesRefusal))
		}
		if wanted.minutes, err = askedMinutes(out, errOut); err != nil {
			_, _ = fmt.Fprintln(errOut, "  Nothing logged.")
			return exitCode(1)
		}
	}
	chosen := check.Chosen
	if check.Ask && canAsk() {
		chosen = askedChoice(out, check.Choices)
	}
	if wanted.noWrite {
		check.OnLog = nil
	}
	if err := refuseUnaskedOnLog(check, chosen, note, wanted); err != nil {
		return err
	}
	body, logged, err := pursuits.Log(ctx, client, pursuits.Run{
		Check: check, Chosen: chosen, Held: held,
		Entry: pursuits.Entry{
			ID: service.NewWriteID(time.Now()), Note: note, Minutes: wanted.minutes, Machine: actor.MachineName(), Actor: actor.Identity(),
		},
		Approve: func(onLog *pursuits.OnLog) (bool, map[string]any) { return approvedOnLog(cmd, onLog, wanted.assumeYes) },
	})
	downstream, _ := body["downstream"].(map[string]any)
	if failure := pursuits.Failure(downstream); failure != "" {
		_, _ = fmt.Fprintln(errOut, yellow(errOut, "  "+terminalcontrol.Strip(fmt.Sprint(downstream["command"]))+" "+failure))
	}
	var stillHeld *pursuits.HeldError
	switch {
	case errors.As(err, &stillHeld):
		_, _ = fmt.Fprintln(errOut, yellow(errOut, "  The log is held at "+stillHeld.Path+
			", and the next doit pursuits log sends it again. The service stores it once, however this send ended."))
		return err
	case err != nil && pursuits.Acted(downstream):
		repair := pursuits.RepairLines(body)
		_, _ = fmt.Fprintln(errOut, yellow(errOut, "  "+terminalcontrol.Strip(repair[0])))
		_, _ = fmt.Fprintln(errOut, "  "+terminalcontrol.Strip(repair[1]))
		return err
	case err != nil:
		return err
	}
	palette := gotermstyle.PaletteFor(os.Stdout)
	_, _ = fmt.Fprintln(out, palette.Paint(gotermstyle.CodeGreen, "Logged")+" "+terminalcontrol.Strip(pursuits.Line(body, logged)))
	if pursuits.Acted(downstream) {
		_, _ = fmt.Fprintln(out, palette.Paint(gotermstyle.CodeGreen, "Ran")+" "+terminalcontrol.Strip(fmt.Sprint(downstream["command"])))
	}
	return nil
}

// sentHeld sends every log held on this desk again, and says how each ended.
// It answers the pursuits whose held log is now stored, and those whose held
// log waits for a release of the service that takes it.
func sentHeld(cmd *cobra.Command, client *service.Client, held pursuits.HeldLogs) (stored, waiting []string, err error) {
	out, errOut := cmd.OutOrStdout(), cmd.ErrOrStderr()
	sent, err := held.SendHeld(cmd.Context(), client)
	palette := gotermstyle.PaletteFor(os.Stdout)
	for _, each := range sent {
		name := terminalcontrol.Strip(fmt.Sprint(each.Body["pursuit"]))
		if each.Held != nil {
			waiting = append(waiting, fmt.Sprint(each.Body["pursuit"]))
			_, _ = fmt.Fprintln(errOut, yellow(errOut, "  The held log of "+name+" stays held at "+each.Held.Path+
				" for a service that takes it: "+terminalcontrol.Strip(each.Held.Error())))
			continue
		}
		if each.Refused != nil {
			_, _ = fmt.Fprintln(errOut, yellow(errOut, "  The held log of "+name+" was refused: "+terminalcontrol.Strip(each.Refused.Error())))
			if downstream, _ := each.Body["downstream"].(map[string]any); pursuits.Acted(downstream) {
				_, _ = fmt.Fprintln(errOut, "  "+terminalcontrol.Strip(pursuits.RepairLines(each.Body)[1]))
			}
			continue
		}
		stored = append(stored, fmt.Sprint(each.Body["pursuit"]))
		_, _ = fmt.Fprintln(out, palette.Paint(gotermstyle.CodeGreen, "Sent")+" the held log of "+terminalcontrol.Strip(pursuits.Line(each.Body, each.Logged)))
	}
	if err != nil {
		_, _ = fmt.Fprintln(errOut, yellow(errOut, "  Logs held at "+held.Dir+" wait for the service, so nothing more is logged."))
	}
	return stored, waiting, err
}

// checkedPursuit is the service's check of the pursuit wanted, asking which
// pursuit where none was named, so a caller with nobody to ask refuses an
// unnamed one first. A name typed at the question that matches no one pursuit
// is said and asked again.
func checkedPursuit(cmd *cobra.Command, client *service.Client, wanted logWanted) (service.LogCheck, error) {
	ctx, out, errOut := cmd.Context(), cmd.OutOrStdout(), cmd.ErrOrStderr()
	name, prompted := wanted.name, false
	for {
		if name == "" {
			if !prompted {
				register, err := client.Register(ctx)
				if err != nil {
					return service.LogCheck{}, err
				}
				listForPrompt(out, register.PromptRows, register.Offered)
				prompted = true
			}
			answer, err := asked(out, "\n  pursuit: ")
			if err != nil || answer == "" {
				return service.LogCheck{}, errAbandoned
			}
			name = answer
		}
		check, err := client.CheckLog(ctx, service.LogAsked{
			Pursuit: name, Minutes: wanted.minutes, ItemID: wanted.itemID, Ago: wanted.ago, OccurredAt: wanted.occurredAt,
		})
		var refused *service.Refused
		switch {
		case errors.As(err, &refused) && refused.Status == http.StatusNotFound && prompted:
			_, _ = fmt.Fprintln(errOut, "  "+terminalcontrol.Strip(refused.Message))
			name = ""
			continue
		case errors.As(err, &refused) && refused.Status == http.StatusNotFound:
			_, _ = fmt.Fprintln(errOut, "doit: "+terminalcontrol.Strip(refused.Message)+". See:  doit pursuits list")
			return check, exitCode(2)
		case errors.As(err, &refused) && refused.Status == http.StatusUnprocessableEntity:
			return check, goclikit.UsageError(err)
		}
		return check, err
	}
}

// listForPrompt lists the pursuits that "Which pursuit?" offers, costliest
// first, and marks the draw still on screen.
func listForPrompt(out io.Writer, rows []service.PromptRow, offered []string) {
	palette := gotermstyle.PaletteFor(os.Stdout)
	width := 0
	for _, row := range rows {
		width = max(width, len([]rune(row.Name)))
	}
	_, _ = fmt.Fprintln(out)
	for _, row := range rows {
		mark, code := " ", "\033[2m"
		for _, name := range offered {
			if name == row.Name {
				mark, code = "›", gotermstyle.CodeWhite
			}
		}
		name := terminalcontrol.Strip(row.Name)
		_, _ = fmt.Fprintf(out, "  %s %s  %s\n", palette.Paint(gotermstyle.CodeCyan, mark),
			palette.Paint(code, name+strings.Repeat(" ", max(0, width-len([]rune(name))))),
			palette.Paint("\033[2m", terminalcontrol.Strip(row.Summary)))
	}
}

// askedMinutes asks how long it took until a whole number above 0 is typed.
// It offers no default, because Enter would write the register's checkoff
// size into the journal as a measurement.
func askedMinutes(out, errOut io.Writer) (*int, error) {
	for {
		answer, err := asked(out, "  minutes: ")
		if err != nil {
			return nil, err
		}
		if minutes, err := strconv.Atoi(answer); err == nil && minutes > 0 {
			return &minutes, nil
		}
		_, _ = fmt.Fprintln(errOut, "  A whole number of minutes.")
	}
}

// askedChoice asks which of several choices was done. Enter means none of
// them, because the first would complete whatever happened to sort first.
func askedChoice(out io.Writer, choices []service.LogChoice) map[string]any {
	palette := gotermstyle.PaletteFor(os.Stdout)
	_, _ = fmt.Fprintln(out)
	for number, choice := range choices {
		_, _ = fmt.Fprintf(out, "   %s%s\n", palette.Paint(gotermstyle.CodeCyan, strconv.Itoa(number+1)+"  "), terminalcontrol.Strip(choice.Line))
	}
	answer, err := asked(out, "\n  which one, or Enter for none: ")
	if number, convErr := strconv.Atoi(answer); err == nil && convErr == nil && number >= 1 && number <= len(choices) {
		return choices[number-1].Item
	}
	return nil
}

// refuseUnaskedOnLog refuses a log whose on_log would run where nobody can be
// asked and neither --yes nor --no-write answered, before anything is written.
// Running it unasked could complete a choice a quarter of an hour old, a wrong
// completion in another app's data. Logging without it would leave the log
// saying it wrote through when it did not.
func refuseUnaskedOnLog(check service.LogCheck, chosen map[string]any, note string, wanted logWanted) error {
	if wanted.assumeYes || canAsk() {
		return nil
	}
	onLog, err := pursuits.OnLogFor(check.OnLog, chosen, note, wanted.minutes)
	if err != nil || onLog == nil {
		return err
	}
	return goclikit.UsageError(fmt.Errorf("on_log would run %s, and nobody can be asked: pass --yes to run it, or --no-write to log only",
		terminalcontrol.Strip(onLog.Command)))
}

// approvedOnLog is whether the pursuit's on_log runs, asking first, and what
// the log records where it does not. With --yes it runs unasked. logPursuit
// refuses the log before this where nobody can be asked.
func approvedOnLog(cmd *cobra.Command, onLog *pursuits.OnLog, assumeYes bool) (bool, map[string]any) {
	if assumeYes {
		return true, nil
	}
	palette := gotermstyle.PaletteFor(os.Stdout)
	if !confirmed(cmd.OutOrStdout(), "  "+palette.Paint(gotermstyle.CodeCyan, terminalcontrol.Strip(onLog.Command))+"  run it? [y/N] ") {
		return false, onLog.Declined()
	}
	return true, nil
}

func newPursuitsSkipCommand() *cobra.Command {
	var duration string
	cmd := &cobra.Command{
		Use:   "skip [pursuit]",
		Short: "Pass on one — out of the draw until it expires, owing nothing meanwhile",
		Example: "  doit pursuits skip                pick from what is in the draw, and pass for one interval\n" +
			"  doit pursuits skip chore --for 2w  out of the draw for two weeks, owing nothing meanwhile",
		Args:              cobra.MaximumNArgs(1),
		ValidArgsFunction: completePursuitNames,
		RunE: func(cmd *cobra.Command, args []string) error {
			ctx, out, errOut := cmd.Context(), cmd.OutOrStdout(), cmd.ErrOrStderr()
			var name string
			if len(args) > 0 {
				name = args[0]
			}
			if name == "" && !canAsk() {
				return pursuitUnnamed("skip")
			}
			client, err := service.Open(ctx)
			if err != nil {
				return err
			}
			body := map[string]any{"id": service.NewWriteID(time.Now()), "machine": actor.MachineName(), "actor": actor.Identity()}
			if duration != "" {
				body["for"] = duration
			}
			var passed service.Skipped
			for prompted := false; ; {
				if name == "" {
					if !prompted {
						if err := listDrawn(cmd, client); err != nil {
							return err
						}
						prompted = true
					}
					if name, err = asked(out, "\n  pursuit: "); err != nil || name == "" {
						_, _ = fmt.Fprintln(errOut, "  Nothing skipped.")
						return exitCode(1)
					}
				}
				body["pursuit"] = name
				passed, err = client.Skip(ctx, body)
				var refused *service.Refused
				if prompted && errors.As(err, &refused) && refused.Status == http.StatusNotFound {
					_, _ = fmt.Fprintln(errOut, "  "+terminalcontrol.Strip(refused.Message))
					name = ""
					continue
				}
				if err != nil {
					return refusedAsTyped(err)
				}
				break
			}
			until := passed.Until
			if at, err := time.Parse(time.RFC3339Nano, passed.Until); err == nil {
				until = at.Format("02 Jan 2006")
			}
			palette := gotermstyle.PaletteFor(os.Stdout)
			matched := terminalcontrol.Strip(passed.Entry.Pursuit)
			meanwhile := "Owes nothing meanwhile."
			if passed.Kind == "pile" {
				meanwhile = "Its rows keep waiting."
			}
			if passed.PeriodStillAsks != "" {
				meanwhile = "Its " + terminalcontrol.Strip(passed.PeriodStillAsks) + "."
			}
			_, _ = fmt.Fprintf(out, "%s %s — out of the draw for %dd, until %s. %s\n",
				palette.Paint(gotermstyle.CodeYellow, "Passed"), matched, passed.Days, until, meanwhile)
			_, _ = fmt.Fprintf(out, "  Back sooner:  %s\n", palette.Paint(gotermstyle.CodeCyan, "doit pursuits resume "+matched))
			return nil
		},
	}
	cmd.Flags().StringVar(&duration, "for", "", "How long to pass for, in days or weeks: 3d or 2w. One interval when omitted")
	return cmd
}

// listDrawn lists the pursuits in the draw, which are the ones a skip can pass.
func listDrawn(cmd *cobra.Command, client *service.Client) error {
	register, err := client.Register(cmd.Context())
	if err != nil {
		return err
	}
	var drawn []service.PromptRow
	for _, row := range register.PromptRows {
		if slices.Contains(register.Active, row.Name) {
			drawn = append(drawn, row)
		}
	}
	if len(drawn) == 0 {
		_, _ = fmt.Fprintln(cmd.ErrOrStderr(), "Nothing is in the draw to pass.")
		return exitCode(1)
	}
	listForPrompt(cmd.OutOrStdout(), drawn, register.Offered)
	return nil
}

func newPursuitsResumeCommand() *cobra.Command {
	return &cobra.Command{
		Use:   "resume [pursuit]",
		Short: "End a standing skip, so the pursuit returns to the next draw",
		Example: "  doit pursuits resume chore  end one skip early\n" +
			"  doit pursuits resume        end every skip",
		Args: cobra.MaximumNArgs(1),
		RunE: func(cmd *cobra.Command, args []string) error {
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			body := map[string]any{"pursuit": nil, "machine": actor.MachineName(), "actor": actor.Identity()}
			if len(args) > 0 {
				body["pursuit"] = args[0]
			}
			resumed, err := client.Resume(cmd.Context(), body)
			if err != nil {
				return refusedAsTyped(err)
			}
			out := cmd.OutOrStdout()
			if len(resumed.Resumed) == 0 {
				if len(args) > 0 {
					_, _ = fmt.Fprintf(out, "%s is not skipped, and is already in the draw.\n", terminalcontrol.Strip(args[0]))
				} else {
					_, _ = fmt.Fprintln(out, "Nothing is skipped.")
				}
				return nil
			}
			palette := gotermstyle.PaletteFor(os.Stdout)
			_, _ = fmt.Fprintf(out, "%s %s — back in the next draw.\n", palette.Paint(gotermstyle.CodeGreen, "Resumed"),
				terminalcontrol.Strip(strings.Join(resumed.Resumed, ", ")))
			return nil
		},
	}
}

func newPursuitsResetCommand() *cobra.Command {
	var assumeYes bool
	cmd := &cobra.Command{
		Use:   "reset [pursuit]",
		Short: "Start a balance again from now; the journal keeps its history",
		Long: "Start a balance again from now: one pursuit, or every one when none is named. The journal\n" +
			"keeps its history, because a reset is a marker written into it.\n\n" +
			"Resetting every pursuit is confirmed first, because it discards every balance at once.",
		Example: "  doit pursuits reset chore  forgive what one pursuit owes, starting its balance again from now\n" +
			"  doit pursuits reset        every pursuit, after asking\n" +
			"  doit pursuits reset --yes  every pursuit, without asking",
		Args: cobra.MaximumNArgs(1),
		RunE: func(cmd *cobra.Command, args []string) error {
			ctx, out, errOut := cmd.Context(), cmd.OutOrStdout(), cmd.ErrOrStderr()
			if len(args) == 0 && !assumeYes && !canAsk() {
				return goclikit.UsageError(errors.New("resetting every pursuit discards every balance. Pass --yes to do it unattended"))
			}
			client, err := service.Open(ctx)
			if err != nil {
				return err
			}
			body := map[string]any{"pursuits": nil, "machine": actor.MachineName(), "actor": actor.Identity()}
			if len(args) > 0 {
				body["pursuits"] = []string{args[0]}
			} else if !assumeYes {
				register, err := client.Register(ctx)
				if err != nil {
					return err
				}
				count := len(register.Pursuits)
				palette := gotermstyle.PaletteFor(os.Stdout)
				if !confirmed(out, "  "+palette.Paint(gotermstyle.CodeYellow, fmt.Sprintf("Reset all %d pursuits", count))+
					" — every accrued balance is discarded. [y/N] ") {
					_, _ = fmt.Fprintln(errOut, "  Nothing reset.")
					return exitCode(1)
				}
			}
			reset, err := client.ResetBalances(ctx, body)
			if err != nil {
				return refusedAsTyped(err)
			}
			balances := "the balance"
			if len(reset.Reset) > 1 {
				balances = "each balance"
			}
			palette := gotermstyle.PaletteFor(os.Stdout)
			if len(reset.Reset) > 0 {
				_, _ = fmt.Fprintf(out, "%s %s — %s starts again from now.\n", palette.Paint(gotermstyle.CodeGreen, "Reset"),
					terminalcontrol.Strip(strings.Join(reset.Reset, ", ")), balances)
			}
			for _, name := range slices.Sorted(maps.Keys(reset.PacedByGoals)) {
				_, _ = fmt.Fprintf(out, "Left %s, which goal %s paces: its period asks of it, and `doit goals periods list` shows them.\n",
					terminalcontrol.Strip(name), terminalcontrol.Strip(reset.PacedByGoals[name]))
			}
			return nil
		},
	}
	cmd.Flags().BoolVarP(&assumeYes, "yes", "y", false, "Zero every pursuit without confirming")
	return cmd
}

func newPursuitsDriftCommand() *cobra.Command {
	var since, until string
	var asJSON bool
	cmd := &cobra.Command{
		Use:   "drift",
		Short: "What each goal asked for against what you did",
		Long: "What each goal asked for over a window against what got done, in each pursuit's own unit.\n\n" +
			"It never adjusts a goal. Offered counts sit beside them, which tell a pursuit that never\n" +
			"comes up from one that comes up and is passed over.",
		Example: "  doit pursuits drift                                       the default window, up to now\n" +
			"  doit pursuits drift --since 2w                            the past two weeks\n" +
			"  doit pursuits drift --since 2026-10-01 --until 2026-10-31  one whole month\n" +
			"  doit pursuits drift --json                                the same rows as data",
		Args: cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			raw, drift, err := client.Drift(cmd.Context(), since, until)
			if err != nil {
				return windowRefused(err)
			}
			if asJSON {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			return screens.Drift(cmd.OutOrStdout(), drift, until == "", screens.TerminalWidths(), gotermstyle.PaletteFor(os.Stdout))
		},
	}
	cmd.Flags().StringVar(&since, "since", "", "Where the window starts: a span back from now (30m, 12h, 7d, 2w), a day or an RFC 3339 "+
		"instant. The service's default where neither end is given, and the first record with only --until")
	cmd.Flags().StringVar(&until, "until", "", "Where the window ends, in the same forms. A day includes all of itself. Now where omitted")
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}

func newPursuitsDormantCommand() *cobra.Command {
	var asJSON bool
	cmd := &cobra.Command{
		Use:   "dormant",
		Short: "Pursuits gone quiet for more than three of their own intervals",
		Long: "Pursuits gone quiet for more than three of their own intervals.\n\n" +
			"In --json, `days_since` is null for a pursuit never done. `doit pursuits list` shows every\n" +
			"pursuit, quiet or not.",
		Example: "  doit pursuits dormant         what has gone quiet, coldest first\n" +
			"  doit pursuits dormant --json  the same rows as data",
		Args: cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			raw, dormant, err := client.Dormant(cmd.Context())
			if err != nil {
				return err
			}
			if asJSON {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			return screens.Dormant(cmd.OutOrStdout(), dormant, screens.TerminalWidths(), gotermstyle.PaletteFor(os.Stdout))
		},
	}
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}

func newPursuitsEvidenceCommand() *cobra.Command {
	var asJSON bool
	cmd := &cobra.Command{
		Use:   "evidence",
		Short: "What each app says you last did, asked now rather than on the timer",
		Long: "What each app says you last did, and which of them could not be asked.\n\n" +
			"A pursuit whose app is logged out reads as never done, which looks the same as never\n" +
			"having done it. This is where the two are told apart.",
		Example: "  doit pursuits evidence         when each app says you last did it, and which apps could not answer\n" +
			"  doit pursuits evidence --json  the same answers as data",
		Args: cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			raw, evidence, err := client.Evidence(cmd.Context())
			if err != nil {
				return err
			}
			if asJSON {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			return screens.Evidence(cmd.OutOrStdout(), evidence, screens.TerminalWidths(), gotermstyle.PaletteFor(os.Stdout))
		},
	}
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}

func newPursuitsEditCommand() *cobra.Command {
	return &cobra.Command{
		Use:   "edit",
		Short: "Edit every pursuit, pile and cycle as one text in your editor; a comment above an entry is its notes",
		Long: "Edit every pursuit, pile and cycle as one text in your editor, starting from an example\n" +
			"where none are written. The save writes each record the text changed, and is refused\n" +
			"where any record or the tracked week changed since the edit loaded it.\n\n" +
			"A comment typed above an entry is kept as that entry's notes, and the next edit shows it\n" +
			"there again. `doit pursuits create --help` says what each pursuit field means. The\n" +
			"README says what a pile's and a cycle's fields mean.",
		Example: "  doit pursuits edit  change several pursuits at once, or reorder them",
		Args:    cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			if err := editedOrExit(cmd, "pursuits"); err != nil {
				return err
			}
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			register, err := client.Register(cmd.Context())
			if err != nil {
				return err
			}
			saveCompletionNames(cmd.ErrOrStderr(), register.Pursuits)
			return nil
		},
	}
}

func newPursuitsNamesCommand() *cobra.Command {
	return &cobra.Command{
		Use:    "names",
		Short:  "Emit name<TAB>description for the shell completion",
		Hidden: true,
		Args:   cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			register, err := client.Register(cmd.Context())
			if err != nil {
				return err
			}
			saveCompletionNames(cmd.ErrOrStderr(), register.Pursuits)
			names, err := os.ReadFile(deskfiles.CompletionNamesPath())
			if err != nil {
				return err
			}
			_, err = cmd.OutOrStdout().Write(names)
			return err
		},
	}
}
