package main

import (
	"errors"
	"fmt"
	"maps"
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

func newTrackedWeekCommand() *cobra.Command {
	cmd := goclikit.AsNamespace(&cobra.Command{
		Use:   "tracked-week",
		Short: "The hours a week you track, the hours no goal carries, and the minutes a day a forecast takes as free",
		Long: "The tracked week is one record: every hour a week you track, the hours a week that carry\n" +
			"no goal, such as a job, each life habit whose time a pursuit's own logs already hold, and\n" +
			"the minutes a day a forecast takes as free where no hours are stated.\n\n" +
			"Where the hours are stated, a forecast's day is what they leave once each `doit fit` row\n" +
			"that names no pursuit is taken out: the fleet, each taken row holding no pursuit, each\n" +
			"habit on its own row and each goal with no pursuit, over 7 days. The forecast spends that\n" +
			"day on the pursuits itself. Where no hours are stated, or a read the fit needs fails, it\n" +
			"takes the budget set here, and the service's default where none is set. `doit forecast run\n" +
			"--budget` comes before all of them.",
		Example: "  doit tracked-week show   what the tracked week holds\n" +
			"  doit tracked-week set --hours 84 --taken job=10 --habit-inside 7=exercise --budget-minutes 120",
		GroupID: whatYouDeclared,
	})
	cmd.AddCommand(newTrackedWeekShowCommand(), newTrackedWeekSetCommand())
	return cmd
}

func newTrackedWeekShowCommand() *cobra.Command {
	var asJSON bool
	cmd := &cobra.Command{
		Use:   "show",
		Short: "What the tracked week holds, and the minutes a day a forecast takes as free",
		Example: "  doit tracked-week show         the tracked week\n" +
			"  doit tracked-week show --json  the same, with the version a set names, as data",
		Args: cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			raw, week, err := client.TrackedWeek(cmd.Context())
			if err != nil {
				return err
			}
			if asJSON {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			return screens.TrackedWeek(cmd.OutOrStdout(), week, screens.TerminalWidths(), gotermstyle.PaletteFor(os.Stdout))
		},
	}
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}

// trackedWeekChange is what one `doit tracked-week set` changes. A field it
// leaves nil keeps what the tracked week holds.
type trackedWeekChange struct {
	hours         *float64
	taken         map[string]float64
	habitsInside  map[string]string
	budgetMinutes *int
}

func newTrackedWeekSetCommand() *cobra.Command {
	var hours float64
	var budget int
	var taken, habitsInside []string
	var asJSON bool
	cmd := &cobra.Command{
		Use:   "set",
		Short: "Change the tracked week, keeping each field no flag names",
		Long: "Change the tracked week. Each flag changes its own field, and every field that no flag\n" +
			"names keeps what the tracked week holds.\n\n" +
			"--taken and --habit-inside each change one row, and repeat for more. A 0 clears a number:\n" +
			"--hours 0 states no hours, --taken job=0 removes the job row, and --budget-minutes 0 puts\n" +
			"a forecast back on the service's default. --habit-inside 7= counts habit 7 on its own again.\n\n" +
			"The set is refused where another set landed after this one read the tracked week, so run\n" +
			"it again on what that set left.",
		Example: "  doit tracked-week set --hours 84 --taken job=10\n" +
			"  doit tracked-week set --habit-inside 7=exercise   habit 7's time is in exercise's logs\n" +
			"  doit tracked-week set --budget-minutes 90         a forecast's day where no hours are stated",
		Args: cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			change, err := trackedWeekChangeOf(cmd, hours, budget, taken, habitsInside)
			if err != nil {
				return err
			}
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			_, held, err := client.TrackedWeek(cmd.Context())
			if err != nil {
				return err
			}
			raw, set, err := client.SetTrackedWeek(cmd.Context(), change.appliedTo(held))
			if asJSON && raw != nil {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			// The service refuses what was typed, such as hours past a week
			// or a pursuit the register lacks, so the refusal is a usage mistake.
			var refused *service.Refused
			if errors.As(err, &refused) && refused.Status == http.StatusUnprocessableEntity {
				return goclikit.UsageError(err)
			}
			if err != nil {
				return err
			}
			// A set whose first answer was lost is sent again, and the service
			// answers the second send as unchanged. So nothing changed only
			// where the version read before the set still stands.
			if !set.Changed && set.TrackedWeek.Version == held.Version {
				_, _ = fmt.Fprintln(cmd.OutOrStdout(), "The tracked week already holds this, so nothing changed.")
			}
			return screens.TrackedWeek(cmd.OutOrStdout(), set.TrackedWeek, screens.TerminalWidths(), gotermstyle.PaletteFor(os.Stdout))
		},
	}
	cmd.Flags().Float64Var(&hours, "hours", 0, "Every hour a week you track; 0 states none")
	cmd.Flags().StringArrayVar(&taken, "taken", nil, "Hours a week that carry no goal, as <name>=<hours>; repeat for each")
	cmd.Flags().StringArrayVar(&habitsInside, "habit-inside", nil,
		"A life habit whose time a pursuit's logs hold, as <habit id>=<pursuit>; repeat for each")
	cmd.Flags().IntVar(&budget, "budget-minutes", 0, "The minutes a day a forecast takes as free where --hours states none or a read the fit needs fails; 0 takes the service's default")
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}

// trackedWeekChangeOf reads the flags a set was given. The service checks the
// numbers' bounds and that each pursuit is in the register.
func trackedWeekChangeOf(cmd *cobra.Command, hours float64, budget int, taken, habitsInside []string) (trackedWeekChange, error) {
	flags := cmd.Flags()
	if !flags.Changed("hours") && !flags.Changed("budget-minutes") && len(taken) == 0 && len(habitsInside) == 0 {
		return trackedWeekChange{}, goclikit.UsageError(errors.New(
			"name what to change: --hours, --taken, --habit-inside or --budget-minutes"))
	}
	var change trackedWeekChange
	if flags.Changed("hours") {
		change.hours = &hours
	}
	if flags.Changed("budget-minutes") {
		change.budgetMinutes = &budget
	}
	change.taken = map[string]float64{}
	for _, pair := range taken {
		name, text, found := strings.Cut(pair, "=")
		name = strings.TrimSpace(name)
		if !found || name == "" {
			return trackedWeekChange{}, goclikit.UsageError(fmt.Errorf("--taken %q: give it as <name>=<hours>, such as job=10", pair))
		}
		value, err := strconv.ParseFloat(strings.TrimSpace(text), 64)
		if err != nil || math.IsNaN(value) || math.IsInf(value, 0) {
			return trackedWeekChange{}, goclikit.UsageError(fmt.Errorf("--taken %q: %q is not a number of hours", pair, text))
		}
		if _, twice := change.taken[name]; twice {
			return trackedWeekChange{}, goclikit.UsageError(fmt.Errorf("--taken names %s twice", name))
		}
		change.taken[name] = value
	}
	change.habitsInside = map[string]string{}
	for _, pair := range habitsInside {
		habit, pursuit, found := strings.Cut(pair, "=")
		habit = strings.TrimSpace(habit)
		if !found || habit == "" {
			return trackedWeekChange{}, goclikit.UsageError(fmt.Errorf(
				"--habit-inside %q: give it as <habit id>=<pursuit>, such as 7=exercise", pair))
		}
		if _, twice := change.habitsInside[habit]; twice {
			return trackedWeekChange{}, goclikit.UsageError(fmt.Errorf("--habit-inside names habit %s twice", habit))
		}
		change.habitsInside[habit] = strings.TrimSpace(pursuit)
	}
	return change, nil
}

// appliedTo is the whole tracked week that held becomes under the change,
// built on held's version. A 0 or an empty pursuit clears what it names.
func (c trackedWeekChange) appliedTo(held service.TrackedWeek) service.TrackedWeekAsked {
	asked := service.TrackedWeekAsked{
		Hours:         held.Hours,
		Taken:         maps.Clone(held.Taken),
		HabitsInside:  maps.Clone(held.HabitsInside),
		BudgetMinutes: held.BudgetMinutes,
		Version:       held.Version,
	}
	if asked.Taken == nil {
		asked.Taken = map[string]float64{}
	}
	if asked.HabitsInside == nil {
		asked.HabitsInside = map[string]string{}
	}
	if c.hours != nil {
		asked.Hours = nil
		if *c.hours != 0 {
			asked.Hours = c.hours
		}
	}
	if c.budgetMinutes != nil {
		asked.BudgetMinutes = nil
		if *c.budgetMinutes != 0 {
			asked.BudgetMinutes = c.budgetMinutes
		}
	}
	for name, hours := range c.taken {
		delete(asked.Taken, name)
		if hours != 0 {
			asked.Taken[name] = hours
		}
	}
	for habit, pursuit := range c.habitsInside {
		delete(asked.HabitsInside, habit)
		if pursuit != "" {
			asked.HabitsInside[habit] = pursuit
		}
	}
	return asked
}

func newWeekCommand() *cobra.Command {
	var asJSON bool
	cmd := &cobra.Command{
		Use:   "week",
		Short: "What each goal has left in its period, against even pace, and the days that held its sittings",
		Long: "What each goal in force has left in its period holding today: a bar of what is done against\n" +
			"an even pace, what is done against what the period asks, and what is left. Below it, the\n" +
			"Monday week as one cell a day, marked on each day that held a sitting.\n\n" +
			"A goal on an app's count that converts into its pursuit's minutes reads in those minutes,\n" +
			"with the count beside them. A goal whose period is a month names its month, and marks the\n" +
			"month's even pace in its bar. With no goal in force, it shows each paced pursuit's week.\n\n" +
			"The read closes each goal period that has ended, as every goal read does.",
		Example: "  doit week         each goal's period, and where the sittings fell\n" +
			"  doit week --json  the same, as data",
		Args:    cobra.NoArgs,
		GroupID: whatToDoNow,
		RunE: func(cmd *cobra.Command, _ []string) error {
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			raw, week, err := client.Week(cmd.Context())
			if err != nil {
				return err
			}
			if asJSON {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			return screens.Week(cmd.OutOrStdout(), week, screens.TerminalWidths(), gotermstyle.PaletteFor(os.Stdout))
		},
	}
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}

func newFitCommand() *cobra.Command {
	var amounts []string
	var scenario string
	var asJSON bool
	cmd := &cobra.Command{
		Use:   "fit",
		Short: "Every row that asks hours of the week, priced against the hours the tracked week states",
		Long: "Every row that asks hours of the week, in hours: the fleet's hours with Claude, measured as\n" +
			"the mean of the last 4 whole weeks; each taken row of the tracked week; each goal in force,\n" +
			"at what its period asks; each paced pursuit that no goal covers, at its own pace; and each\n" +
			"current habit in life, at its minutes a day. The last line sets the priced rows against the\n" +
			"tracked week's hours. A forecast's day is what those hours leave once each row naming no\n" +
			"pursuit is taken out, over 7 days, because the forecast spends the rest on the pursuits.\n\n" +
			"A row with no way to find its hours is unpriced and says why, such as a habit with no\n" +
			"minutes in life. A row whose read failed says so and shows no figure. A taken row named\n" +
			"for a pursuit holds that pursuit, which then leaves its own row.\n\n" +
			"--amount <goal>=<n> prices a goal at n a period in place of its own amount, and writes\n" +
			"nothing. It repeats for each goal.\n\n" +
			"--scenario <name> prices a saved scenario as `doit scenarios adopt` would put it in force:\n" +
			"each of its goals in force whatever its start, each goal it ends or replaces gone, and its\n" +
			"week's hours and taken rows. It writes nothing.",
		Example: "  doit fit                                 the week's rows against the tracked hours\n" +
			"  doit fit --amount read-the-shelf=2       priced with two books a week, writing nothing\n" +
			"  doit fit --scenario shelf-in-five-years  priced with that scenario in force, writing nothing\n" +
			"  doit fit --json                          the same, as data",
		Args:    cobra.NoArgs,
		GroupID: whatYouDeclared,
		RunE: func(cmd *cobra.Command, _ []string) error {
			for _, pair := range amounts {
				name, text, found := strings.Cut(pair, "=")
				value, err := strconv.ParseFloat(strings.TrimSpace(text), 64)
				if !found || strings.TrimSpace(name) == "" || err != nil || !(value > 0) || math.IsInf(value, 0) {
					return goclikit.UsageError(fmt.Errorf("--amount %q: give it as <goal>=<n>, an amount above 0 a period, such as read-the-shelf=3", pair))
				}
			}
			client, err := service.Open(cmd.Context())
			if err != nil {
				return err
			}
			raw, fit, err := client.Fit(cmd.Context(), amounts, scenario)
			// The service refuses an amount naming no goal in force, or a scenario never saved, which is a mistake in what was typed.
			var refused *service.Refused
			if errors.As(err, &refused) && (refused.Status == http.StatusUnprocessableEntity || refused.Status == http.StatusNotFound) {
				return goclikit.UsageError(err)
			}
			if err != nil {
				return err
			}
			if asJSON {
				return printJSON(cmd.OutOrStdout(), raw)
			}
			return screens.Fit(cmd.OutOrStdout(), fit, screens.TerminalWidths(), gotermstyle.PaletteFor(os.Stdout))
		},
	}
	cmd.Flags().StringArrayVar(&amounts, "amount", nil, "A goal's amount a period to price in place of its own, as <goal>=<n>; repeat for each")
	cmd.Flags().StringVar(&scenario, "scenario", "", "A saved scenario to price as adopting it would put it in force, writing nothing")
	cmd.Flags().BoolVar(&asJSON, "json", false, "Output as JSON to stdout")
	return cmd
}
