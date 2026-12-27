package screens

import (
	"cmp"
	"fmt"
	"io"
	"maps"
	"slices"
	"strconv"

	"github.com/datapointchris/gotermboard/printedtable"
	"github.com/datapointchris/gotermstyle"

	"github.com/datapointchris/doit/cli/internal/service"
)

// TrackedWeekSetUsage is how the tracked week is set, which the screen names where none is set.
const TrackedWeekSetUsage = "doit tracked-week set [--hours <hours>] [--taken <name>=<hours>]... " +
	"[--habit-inside <habit id>=<pursuit>]... [--budget-minutes <minutes>]"

// TrackedWeek prints the tracked week: its hours, each row of hours that no
// goal carries, each habit counted inside a pursuit, and the minutes a day a
// forecast takes as free, with where the service found them.
func TrackedWeek(w io.Writer, week service.TrackedWeek, widths Widths, p gotermstyle.Palette) error {
	pr := &printer{w: w, p: p, widths: widths}
	title := line{}.add("Tracked week", gotermstyle.CodeCyan)
	if week.Version == "" {
		pr.rule(title)
		pr.wrap(line{}.add("  No tracked week is set. Set one with `", "").add(TrackedWeekSetUsage, gotermstyle.CodeCyan).add("`.", ""))
	} else {
		pr.rule(title.add(fmt.Sprintf(" · set %s by %s", instantDay(week.ValidFrom), week.EditedBy), ""))
		if week.Hours != nil {
			pr.wrap(line{}.add("  "+hoursText(*week.Hours)+" hours a week tracked", ""))
		} else {
			pr.wrap(line{}.add("  It states no hours a week.", codeDim))
		}
		if len(week.Taken) > 0 {
			pr.blank()
			table := indentedTable(widths, []printedtable.Column{{Title: "taken, with no goal"}, {Title: "hours", Right: true, Whole: true}})
			for _, name := range slices.Sorted(maps.Keys(week.Taken)) {
				table.Rows = append(table.Rows, []printedtable.Cell{
					printedtable.C(name, gotermstyle.CodeWhite), printedtable.C(hoursText(week.Taken[name]), ""),
				})
			}
			printIndented(pr, table)
		}
		if len(week.HabitsInside) > 0 {
			pr.blank()
			table := indentedTable(widths, []printedtable.Column{{Title: "habit", Right: true, Whole: true}, {Title: "counted inside"}})
			for _, habit := range slices.SortedFunc(maps.Keys(week.HabitsInside), byHabitID) {
				pursuit := printedtable.C(week.HabitsInside[habit], gotermstyle.CodeWhite)
				if slices.Contains(week.HabitsInsideMissingPursuit, habit) {
					pursuit = printedtable.C(week.HabitsInside[habit]+", which the register no longer holds", codeDim)
				}
				table.Rows = append(table.Rows, []printedtable.Cell{printedtable.C(habit, ""), pursuit})
			}
			printIndented(pr, table)
			if len(week.HabitsInsideMissingPursuit) > 0 {
				pr.blank()
				habit := week.HabitsInsideMissingPursuit[0]
				pr.wrap(line{}.add(fmt.Sprintf("  A habit whose pursuit the register no longer holds counts on its own. "+
					"`--habit-inside %s=<pursuit>` moves it, and `--habit-inside %s=` clears it.", habit, habit), codeDim))
			}
		}
	}
	pr.blank()
	code := codeDim
	if len(week.ForecastDayFailed) > 0 {
		code = codeDimYellow
	}
	pr.wrap(line{}.add(fmt.Sprintf("  A forecast takes %d minutes a day as free: %s.", week.ForecastDayMinutes, week.ForecastDayText), code))
	return pr.written
}

func hoursText(hours float64) string { return strconv.FormatFloat(hours, 'g', -1, 64) }

// byHabitID orders habit ids as numbers, so habit 10 follows habit 7.
func byHabitID(a, b string) int {
	x, errA := strconv.Atoi(a)
	y, errB := strconv.Atoi(b)
	if errA != nil || errB != nil {
		return cmp.Compare(a, b)
	}
	return cmp.Compare(x, y)
}
