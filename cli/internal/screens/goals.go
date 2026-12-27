package screens

import (
	"fmt"
	"io"
	"math"
	"slices"
	"strconv"
	"strings"

	"github.com/datapointchris/gotermboard/printedtable"
	"github.com/datapointchris/gotermstyle"

	"github.com/datapointchris/doit/cli/internal/service"
)

// GoalSetUsage is how a goal is set, which the list names where none is.
const GoalSetUsage = "doit goals set <goal> --statement <words> --measure <measure> --period <1w|2w|1mo> --amount <n>"

// GoalPeriodsCommand lists each period that waits for review.
const GoalPeriodsCommand = "doit goals periods list"

// GoalList prints every goal, what each asks a period and where it stands
// now, and how many closed periods wait for review.
func GoalList(w io.Writer, listed service.Goals, widths Widths, p gotermstyle.Palette) error {
	pr := &printer{w: w, p: p, widths: widths}
	pr.rule(line{}.add("Goals", gotermstyle.CodeCyan))
	if len(listed.Goals) == 0 {
		// Printed whole, because it ends in a command to type.
		pr.whole(line{}.add("  No goal is set. Set one with `", "").add(GoalSetUsage, gotermstyle.CodeCyan).add("`.", ""))
		return pr.written
	}
	table := indentedTable(widths, []printedtable.Column{{Title: "goal", Whole: true}, {Title: "asks"}, {Title: "now"}})
	for _, goal := range listed.Goals {
		now, code := goalNow(goal)
		table.Rows = append(table.Rows, []printedtable.Cell{
			printedtable.C(goal.Name, gotermstyle.CodeWhite), printedtable.C(goal.AsksText, ""), printedtable.C(now, code),
		})
	}
	printIndented(pr, table)
	if listed.Waiting > 0 {
		pr.blank()
		pr.whole(line{}.add(groupIndent+waitingText(listed.Waiting, "goal period")+": `"+GoalPeriodsCommand+"`", gotermstyle.CodeYellow))
	}
	longRun(pr, listed.LongRun)
	return pr.written
}

// sparkGlyphs are the heights a year's or a week's count is drawn at, lowest first.
var sparkGlyphs = []rune("▁▂▃▄▅▆▇█")

// sparkCell draws value against the most any cell holds, as a dot where it is none.
func sparkCell(value, most float64) string {
	if value <= 0 || most <= 0 {
		return "·"
	}
	return string(sparkGlyphs[min(int(math.Round(value/most*float64(len(sparkGlyphs)-1))), len(sparkGlyphs)-1)])
}

// longRun prints each running goal's far end: a bar of its done against its
// total, then each year's count where more than one year holds one, then when
// its pace gets there. A goal with no total prints a cell for each week. A
// row whose read failed prints no figure and says why.
func longRun(pr *printer, rows []service.GoalLongRun) {
	if len(rows) == 0 {
		return
	}
	pr.blank()
	pr.rule(line{}.add("Long run", gotermstyle.CodeCyan))
	nameWidth := 0
	for _, row := range rows {
		nameWidth = max(nameWidth, cells(row.Goal)+2)
	}
	under := strings.Repeat(" ", len(groupIndent)+nameWidth)
	for _, row := range rows {
		name := line{}.add(groupIndent+padded(row.Goal, nameWidth), gotermstyle.CodeWhite)
		if row.Error != nil || row.Text == nil {
			pr.wrap(name.add("failed to read: "+deref(row.Error), gotermstyle.CodeYellow))
			continue
		}
		if row.Weeks != nil {
			most := slices.Max(append([]float64{0}, row.Weeks...))
			var strip strings.Builder
			for _, week := range row.Weeks {
				strip.WriteString(sparkCell(week, most))
			}
			pr.cut(name.add(strip.String(), gotermstyle.CodeGreen).add("  "+*row.Text, ""))
			continue
		}
		filled := 0
		if row.Total != nil && *row.Total > 0 && row.Done != nil {
			filled = min(max(int(math.Round(*row.Done / *row.Total * barCells)), 0), barCells)
		}
		bar := strings.Repeat("█", filled) + strings.Repeat("░", barCells-filled)
		pr.cut(name.add(bar, gotermstyle.CodeGreen).add("  "+*row.Text, ""))
		if len(row.ByYear) > 1 {
			most := 0
			for _, year := range row.ByYear {
				most = max(most, year.Done)
			}
			years := make([]string, 0, len(row.ByYear))
			for _, year := range row.ByYear {
				years = append(years, fmt.Sprintf("%d %s %d", year.Year, sparkCell(float64(year.Done), float64(most)), year.Done))
			}
			pr.wrap(line{}.add(under+deref(row.DoneWords)+" by year  ", codeDim).add(strings.Join(years, " · "), ""))
		}
		if row.PaceText != nil {
			pr.wrap(line{}.add(under+*row.PaceText, codeDim))
		}
	}
}

// goalNow is where a goal stands today, and the code it prints in.
func goalNow(goal service.Goal) (string, string) {
	switch {
	case goal.EndedAt != nil:
		return "ended " + instantDay(*goal.EndedAt), codeDim
	case goal.Current == nil:
		return "starts " + goal.Shown.StartsOn, codeDim
	case goal.Current.DoneText == nil:
		return goal.Current.SpanText + " · unread: " + deref(goal.Current.Error), gotermstyle.CodeYellow
	}
	return goal.Current.SpanText + " · " + *goal.Current.DoneText, ""
}

// GoalReadings prints one goal read a year, a month and a week at each row's
// amount, with the day each meets the target, then where the goal stands.
func GoalReadings(w io.Writer, shown service.GoalReadings, widths Widths, p gotermstyle.Palette) error {
	pr := &printer{w: w, p: p, widths: widths}
	goal := shown.Goal
	pr.wrap(line{}.add(goal.Name, gotermstyle.CodeCyan).add(" · "+goal.Shown.Statement, ""))
	pr.wrap(line{}.add(goalMeasureLine(goal), codeDim))
	pr.blank()
	perYear := "a year"
	if goal.Unit != "minutes" {
		perYear = goal.Unit + " a year"
	}
	finish := "target met"
	if target := goal.Shown.Target; target != nil {
		finish = fmt.Sprintf("%s %s by", formatAmount(*target), goal.Unit)
	}
	table := printedtable.Table{Width: widths.Layout, Columns: []printedtable.Column{
		{Title: "scenario"},
		{Title: perYear, Right: true},
		{Title: "a month", Right: true},
		{Title: "a week", Right: true},
		{Title: finish, Right: true},
		{},
	}}
	for _, reading := range shown.Readings {
		cells := []printedtable.Cell{printedtable.C(reading.Label, gotermstyle.CodeWhite)}
		for _, cell := range reading.Cells {
			cells = append(cells, printedtable.C(cell, ""))
		}
		marker := ""
		if reading.AmountInForce {
			marker = "← in force"
		}
		table.Rows = append(table.Rows, append(cells, printedtable.C(marker, gotermstyle.CodeGreen)))
	}
	for _, drawn := range table.Lines(p) {
		pr.write(drawn)
	}
	if shown.RateLine != nil {
		pr.wrap(line{}.add(*shown.RateLine, ""))
	}
	for _, reason := range shown.ReadingsErrors {
		pr.wrap(line{}.add("unread: "+reason, gotermstyle.CodeYellow))
	}
	goalStanding(pr, goal)
	return pr.written
}

// goalMeasureLine is a goal's second line: what it counts, what it paces,
// and its period from its first day.
func goalMeasureLine(goal service.Goal) string {
	parts := []string{"measure " + goal.MeasureWords}
	if goal.Shown.Pursuit != nil && goal.Shown.Measure != "pursuit" {
		parts = append(parts, "paces "+*goal.Shown.Pursuit)
	}
	return strings.Join(append(parts, goal.Shown.Period+" from "+goal.Shown.StartsOn), " · ")
}

// goalStanding prints where a goal stands now, and its period that waits.
func goalStanding(pr *printer, goal service.Goal) {
	pr.blank()
	if goal.EndedAt != nil {
		pr.wrap(line{}.add(fmt.Sprintf("ended %s: %s", instantDay(*goal.EndedAt), deref(goal.EndReason)), codeDim))
	} else {
		now, code := goalNow(goal)
		pr.wrap(line{}.add("now   ", codeDim).add(now, code))
	}
	if waiting := goal.Waiting; waiting != nil {
		pr.whole(line{}.add("waits for review: ", gotermstyle.CodeYellow).add(waiting.SpanText+" · "+periodDone(*waiting), "").
			add(" · `"+GoalPeriodsCommand+"`", codeDim))
	}
}

// GoalPeriods prints each closed period that waits for review, with what it
// did and the answers it takes.
func GoalPeriods(w io.Writer, waiting service.GoalPeriods, widths Widths, p gotermstyle.Palette) error {
	pr := &printer{w: w, p: p, widths: widths}
	if len(waiting.Periods) == 0 {
		pr.wrap(line{}.add("No goal period waits for review.", ""))
		return pr.written
	}
	pr.wrap(line{}.add(waitingText(len(waiting.Periods), "period"), gotermstyle.CodeCyan))
	nameWidth := 0
	for _, period := range waiting.Periods {
		nameWidth = max(nameWidth, cells(period.Goal))
	}
	spanWidth := 0
	for _, period := range waiting.Periods {
		spanWidth = max(spanWidth, cells(period.SpanText))
	}
	indent := strings.Repeat(" ", nameWidth+3)
	for _, period := range waiting.Periods {
		pr.wrap(line{}.add(padded(period.Goal, nameWidth+3), gotermstyle.CodeWhite).
			add(padded(period.SpanText, spanWidth+3), "").add(periodDone(period), ""))
		if period.ChoicesText != nil {
			pr.wrap(line{}.add(indent+*period.ChoicesText, codeDim))
		}
	}
	pr.blank()
	pr.whole(line{}.add("Answer one with `doit goals periods renew <goal>`, `recalculate <goal>`, "+
		"`change <goal> --amount <n>` or `end <goal>`.", codeDim))
	return pr.written
}

// periodDone is what a closed period did against what it asked, and that
// nothing it left undone carries on.
func periodDone(period service.GoalPeriod) string {
	if period.DoneText == nil {
		return "unread: " + deref(period.Error)
	}
	return *period.DoneText + " · nothing carried"
}

// waitingText says how many of what wait for review, such as "1 period closed and waits for review".
func waitingText(waiting int, what string) string {
	if waiting == 1 {
		return "1 " + what + " closed and waits for review"
	}
	return fmt.Sprintf("%d %ss closed and wait for review", waiting, what)
}

// GoalHistory prints every change to each goal and its periods, oldest first.
func GoalHistory(w io.Writer, history service.GoalHistory, widths Widths, p gotermstyle.Palette) error {
	pr := &printer{w: w, p: p, widths: widths}
	if len(history.Changes) == 0 {
		pr.whole(line{}.add("No goal has a change yet. Set one with `", "").add(GoalSetUsage, gotermstyle.CodeCyan).add("`.", ""))
		return pr.written
	}
	table := printedtable.Table{Width: widths.Layout, Columns: []printedtable.Column{
		{Title: "at", Whole: true}, {Title: "goal", Whole: true}, {Title: "change"}, {Title: "by"},
	}}
	for _, change := range history.Changes {
		by := "the service"
		if change.By != nil {
			by = *change.By
		}
		table.Rows = append(table.Rows, []printedtable.Cell{
			printedtable.C(instantText(change.At, "2006-01-02 15:04"), codeDim), printedtable.C(change.Goal, gotermstyle.CodeWhite),
			printedtable.C(change.Change, ""), printedtable.C(by, codeDim),
		})
	}
	for _, drawn := range table.Lines(p) {
		pr.write(drawn)
	}
	return pr.written
}

// GoalWritten prints a goal a set or an end wrote, said as what happened.
func GoalWritten(w io.Writer, said string, goal service.Goal, widths Widths, p gotermstyle.Palette) error {
	pr := &printer{w: w, p: p, widths: widths}
	pr.whole(line{}.add(said+" ", "").add(goal.Name, gotermstyle.CodeCyan).add(": "+goal.AsksText+" from "+goal.Shown.StartsOn, ""))
	goalStanding(pr, goal)
	return pr.written
}

// PeriodAnswered prints how a period's review was answered, and what each
// period asks from now.
func PeriodAnswered(w io.Writer, answered service.PeriodAnswered, p gotermstyle.Palette) error {
	pr := &printer{w: w, p: p, widths: Widths{}}
	how := strings.ReplaceAll(answered.Period.Review, "_", " ")
	if !answered.Changed {
		how = "already " + how
	}
	pr.whole(line{}.add(answered.Goal.Name, gotermstyle.CodeCyan).
		add(fmt.Sprintf(": %s %s, %s", answered.Period.SpanText, how, periodDone(answered.Period)), ""))
	if answered.Goal.EndedAt == nil {
		pr.whole(line{}.add("Each period asks "+answered.Goal.AsksText+" from now.", codeDim))
	}
	return pr.written
}

func deref(text *string) string {
	if text == nil {
		return ""
	}
	return *text
}

// formatAmount prints a count with no trailing zeros, as 258 rather than 258.0.
func formatAmount(amount float64) string { return strconv.FormatFloat(amount, 'g', -1, 64) }
