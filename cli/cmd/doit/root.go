package main

import (
	"context"
	"errors"
	"fmt"
	"os"

	"github.com/datapointchris/goclikit"
	"github.com/datapointchris/goselfupdate/autoupdate"
	"github.com/datapointchris/gotermboard/terminalcontrol"
	"github.com/datapointchris/gotermstyle/cobrahelp"
	"github.com/spf13/cobra"

	"github.com/datapointchris/doit/cli/internal/service"
)

// version is set at build time with -ldflags.
var version = "dev"

// noInput is bound to --no-input. canAsk and `panel pick` read it, so no
// command prompts where it is set.
var noInput bool

// The help's sections, in the order the root help lists them.
const (
	whatToDoNow     = "now"
	whatCameOfIt    = "came-of-it"
	whatYouDeclared = "declared"
	thisMachine     = "machine"
)

// runRoot answers bare `doit` with the board on a terminal and its help anywhere else, and
// refuses a word naming no command the way every namespace does.
func runRoot(tui *cobra.Command) func(*cobra.Command, []string) error {
	return func(cmd *cobra.Command, args []string) error {
		if len(args) > 0 {
			return goclikit.UnknownCommand(cmd, args[0])
		}
		if !onTerminal() {
			return cmd.Help()
		}
		tui.SetContext(cmd.Context())
		return tui.RunE(tui, nil)
	}
}

func newRootCommand() *cobra.Command {
	tui := newTUICommand()
	root := goclikit.AsNamespace(&cobra.Command{
		Use:   "doit",
		Short: "What to attend to now",
		Long: "What to attend to now, from your pursuits, your review items and what your apps say is\n" +
			"outstanding.\n\n" +
			"Bare doit opens the board, as `doit tui` does, and prints this help with no terminal.\n\n" +
			"Most commands are a noun, then a verb: `doit pursuits log`. So a list, log, drift loop on\n" +
			"your pursuits changes only the last word. The views you read most are one word: `doit today`.\n\n" +
			"You never name a file or a machine. doit's service holds your records and computes every\n" +
			"view. This machine's login says where the service is, and `doit auth login <url>` writes it\n" +
			"once.\n\n" +
			"Start with `doit dashboard` to see everything outstanding, or `doit next` to be handed one\n" +
			"thing. The dashboard's last line names any pursuit that is behind, and `doit next` offers\n" +
			"it first.\n\n" +
			"A pursuit is something you mean to keep doing, at a pace you declare, with a delay cost:\n" +
			"what falling behind on it costs. The draw is what `doit next` offers from them: everything\n" +
			"owed, by days overdue × delay cost × the focus's emphasis, then the rest by when each\n" +
			"comes due. A pile is rows waiting on you in another app, such as the fleet inbox, owed\n" +
			"once more of them wait than its limit. A focus is where attention goes until a last day,\n" +
			"set with `doit focus set`.\n" +
			"A lane is one list on the dashboard: what one app says is outstanding. A review item is\n" +
			"something to revisit on a cadence.\n\n" +
			"A command exits 2 for a mistake in what was typed, 4 where the service gave no answer, so\n" +
			"the same command may work later, and 1 for any other failure or where there was nothing\n" +
			"to act on.",
		Example: "  doit                                 the board, where a key completes a row\n" +
			"  doit dashboard                       everything outstanding, every lane at a glance\n" +
			"  doit next                            what to do now, from your pursuits\n" +
			"  doit today                           what today still owes, above what it has had\n" +
			"  doit week                            what each goal has left in its period, against even pace\n" +
			"  doit happened --since 7d             what your apps and logs recorded this past week\n" +
			"  doit review due                      every review item due, where the dashboard shows the first few\n" +
			"  doit pursuits log read --minutes 40  record a 40-minute sitting of a timed pursuit",
		Version:       version,
		SilenceUsage:  true,
		SilenceErrors: true,
		Args:          cobra.ArbitraryArgs,
		RunE:          runRoot(tui),
	})
	root.SetFlagErrorFunc(refusedFlag)
	cobrahelp.Install(root)
	root.CompletionOptions.DisableDefaultCmd = true
	root.AddGroup(
		&cobra.Group{ID: whatToDoNow, Title: "What to do now"},
		&cobra.Group{ID: whatCameOfIt, Title: "What came of it"},
		&cobra.Group{ID: whatYouDeclared, Title: "What you declared"},
		&cobra.Group{ID: thisMachine, Title: "This machine"},
	)
	root.PersistentFlags().BoolVar(&noInput, "no-input", false,
		"Never prompt; fail naming the flag that would have answered")
	// -V, which leaves -v free for a --verbose. Declared before cobra adds its
	// own --version flag, which then stands aside.
	root.Flags().BoolP("version", "V", false, "Show the installed version and exit")
	root.AddCommand(
		newNextCommand(), newTodayCommand(), newWeekCommand(), newDashboardCommand(), newIngestionCommand(), tui,
		newHappenedCommand(), newForecastCommand(),
		newPursuitsCommand(), newGoalsCommand(), newScenariosCommand(), newFocusCommand(), newTrackedWeekCommand(), newFitCommand(), newReviewCommand(),
		newSourcesCommand(),
		newAuthCommand(), newConfigCommand(), newShellCommand(), newUpdateCommand(), newDeskNudgeCommand(),
	)
	return root
}

// exitCode lets a command choose its exit status without an error line, such
// as `auth status` reporting "not logged in" as a state rather than a failure.
type exitCode int

func (e exitCode) Error() string { return "" }

// execute runs the tree on os.Args and returns the process's exit status.
func execute() int {
	service.DoitVersion = version
	err := goclikit.Execute(context.Background(), newRootCommand(), autoupdate.Config{Update: updateConfig()})
	var chosen exitCode
	if err != nil && !errors.As(err, &chosen) && !errors.Is(err, goclikit.ErrReported) {
		// A refusal carries the service's words, which may quote stored text.
		fmt.Fprintln(os.Stderr, "doit:", terminalcontrol.Strip(err.Error()))
	}
	return exitCodeFor(err)
}

// exitCodeFor is 0 for success, 2 for a usage mistake, 4 where no answer came,
// a command's own choice where it made one, and 1 for anything else refused.
func exitCodeFor(err error) int {
	if err == nil {
		return 0
	}
	var chosen exitCode
	if errors.As(err, &chosen) {
		return int(chosen)
	}
	if errors.Is(err, goclikit.ErrUsage) {
		return 2
	}
	return service.ExitCode(err)
}
