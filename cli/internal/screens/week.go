package screens

import (
	"fmt"
	"io"
	"math"
	"slices"
	"strings"

	"github.com/datapointchris/gotermstyle"

	"github.com/datapointchris/doit/cli/internal/service"
)

const (
	// barCells is how many cells a week row's bar spans.
	barCells = 28
	// packedWidth is the widest line a group of pursuits or habits packs onto, so the list reads as a paragraph.
	packedWidth = 80
	noFigure    = "—"
)

// Fit prints the week's fit: each group of rows with its hours and how they
// were found, its subtotal and the running sum, and the last line that sets
// the priced rows against the stated week. Taken and goal rows print one to a
// line. Pursuits and habits print packed, name and hours.
func Fit(w io.Writer, fit service.Fit, widths Widths, p gotermstyle.Palette) error {
	pr := &printer{w: w, p: p, widths: widths}
	stated := "no hours stated"
	if fit.StatedHours != nil {
		stated = hoursText(*fit.StatedHours) + "h stated"
	}
	pr.rule(line{}.add("Weekly fit", gotermstyle.CodeCyan).add(" · "+stated+" · "+fit.WeekText, ""))
	if fit.ScenarioText != nil {
		pr.wrap(line{}.add("  "+*fit.ScenarioText, gotermstyle.CodeYellow))
	}
	if fit.ProposedText != nil {
		pr.wrap(line{}.add("  "+*fit.ProposedText, gotermstyle.CodeYellow))
	}
	nameWidth, hoursWidth := fitColumns(fit)
	for _, group := range fit.Groups {
		rows := rowsOf(fit, group.Group)
		if group.Failed != nil || (group.Priced == 0 && group.Group != "taken" && group.Group != "goal") {
			fitGroupLine(pr, group, nameWidth, hoursWidth)
			continue
		}
		pr.whole(line{}.add(group.Title, codeGroup))
		if group.Group == "taken" || group.Group == "goal" {
			for _, row := range rows {
				fitRowLine(pr, row, nameWidth, hoursWidth)
			}
		} else {
			packRows(pr, rows)
		}
		subtotal := line{}.add(groupIndent+padded("subtotal", nameWidth), codeDim).
			add(fmt.Sprintf("%*s", hoursWidth, group.HoursText), "").add("   "+group.RunningText, codeDim)
		pr.wrap(subtotal)
		if group.Note != nil && group.Group != "pursuit" {
			pr.wrap(line{}.add(groupIndent+*group.Note, codeDim))
		}
	}
	pr.wrap(line{}.add(fit.SummaryText, gotermstyle.CodeWhite))
	if fit.NoHoursText != nil {
		pr.wrap(line{}.add(*fit.NoHoursText, gotermstyle.CodeYellow))
	}
	return pr.written
}

// fitColumns are the name column's width, which the longest one-to-a-line row
// sets with a gap after it, and the hours column's.
func fitColumns(fit service.Fit) (int, int) {
	nameWidth, hoursWidth := runes("subtotal"), runes(noFigure)
	for _, row := range fit.Rows {
		if row.Group == "taken" || row.Group == "goal" {
			nameWidth = max(nameWidth, runes(row.Name))
		}
		hoursWidth = max(hoursWidth, runes(row.HoursText))
	}
	for _, group := range fit.Groups {
		hoursWidth = max(hoursWidth, runes(group.HoursText))
	}
	return nameWidth + 5, hoursWidth
}

func rowsOf(fit service.Fit, group string) []service.FitRow {
	var rows []service.FitRow
	for _, row := range fit.Rows {
		if row.Group == group {
			rows = append(rows, row)
		}
	}
	return rows
}

// fitGroupLine prints a group as one line: its title, no figure, and why,
// where it priced nothing or its read failed.
func fitGroupLine(pr *printer, group service.FitGroup, nameWidth, hoursWidth int) {
	said, code := "", codeDim
	switch {
	case group.Failed != nil:
		said, code = *group.Failed, gotermstyle.CodeYellow
	case group.Note != nil:
		said = *group.Note
	}
	pr.wrap(line{}.add(padded(group.Title, nameWidth+len(groupIndent)), codeGroup).
		add(fmt.Sprintf("%*s", hoursWidth, group.HoursText), "").add("   "+said, code))
}

// fitRowLine prints one taken or goal row: its name, hours and how they were found.
func fitRowLine(pr *printer, row service.FitRow, nameWidth, hoursWidth int) {
	basis, code := row.Basis, codeDim
	switch {
	case row.Failed != nil:
		code = gotermstyle.CodeYellow
	case row.Unpriced != nil:
		basis += " · " + *row.Unpriced
		code = codeDimYellow
	}
	name := gotermstyle.CodeWhite
	if row.Proposed {
		name = gotermstyle.CodeYellow
	}
	pr.wrap(line{}.add(groupIndent, "").add(padded(row.Name, nameWidth), name).
		add(fmt.Sprintf("%*s", hoursWidth, row.HoursText), "").add("   "+basis, code))
}

// packRows prints each priced row as its name and hours, packed with a dot
// between them onto lines no wider than packedWidth, so a name never parts
// from its hours. Each unpriced row follows on its own line with why.
func packRows(pr *printer, rows []service.FitRow) {
	width := min(pr.widths.Console, packedWidth) - len(groupIndent)
	var current line
	for _, row := range rows {
		if row.Hours == nil {
			continue
		}
		item := line{}.add(row.Name, gotermstyle.CodeWhite).add(" "+strings.TrimSuffix(row.HoursText, "h"), "")
		if len(current) > 0 && cells(current.plain())+3+cells(item.plain()) > width {
			pr.cut(append(line{}.add(groupIndent, ""), current...))
			current = nil
		}
		if len(current) > 0 {
			current = current.add(" · ", codeDim)
		}
		current = append(current, item...)
	}
	if len(current) > 0 {
		pr.cut(append(line{}.add(groupIndent, ""), current...))
	}
	for _, row := range rows {
		if row.Hours != nil {
			continue
		}
		why, code := row.Basis, codeDim
		switch {
		case row.Failed != nil:
			why, code = *row.Failed, gotermstyle.CodeYellow
		case row.Unpriced != nil:
			why = *row.Unpriced
		}
		pr.wrap(line{}.add(groupIndent, "").add(row.Name, gotermstyle.CodeWhite).add(" "+noFigure+" "+why, code))
	}
}

// Week prints what each goal has left in its period, as a bar against even
// pace with done and what is left beside it, and then the strip of the days
// that held its sittings. With no goal in force, it prints each paced
// pursuit's week the same way, and names the command that sets a goal.
func Week(w io.Writer, week service.Week, widths Widths, p gotermstyle.Palette) error {
	pr := &printer{w: w, p: p, widths: widths}
	rows, title := week.Goals, "What each goal has left"
	if len(rows) == 0 {
		rows, title = week.Pursuits, "What each paced pursuit has left"
	}
	pr.rule(line{}.add(title, gotermstyle.CodeCyan).add(" · "+week.WeekText+", "+week.ReadText, ""))
	if len(rows) == 0 {
		pr.wrap(line{}.add("  No goal is in force, and no pursuit is paced.", codeDim))
	}
	nameWidth, doneWidth, leftWidth, ownPeriod := runes("exercise"), 0, 0, false
	for _, row := range rows {
		nameWidth = max(nameWidth, runes(row.Name))
		doneWidth = max(doneWidth, runes(textOf(row.DoneText)))
		leftWidth = max(leftWidth, runes(textOf(row.LeftText)))
		ownPeriod = ownPeriod || row.PeriodText != nil
	}
	nameWidth += 9
	if len(rows) > 0 {
		pr.whole(line{}.add(strings.Repeat(" ", nameWidth+paceCell(week.EvenPace))+"▼ even pace today", codeDim))
	}
	for _, row := range rows {
		weekRowLine(pr, row, nameWidth, doneWidth, leftWidth)
	}
	if ownPeriod {
		pr.wrap(line{}.add(strings.Repeat(" ", nameWidth)+"│ even pace in a row's own period", codeDim))
	}
	if strip := stripRows(rows); len(strip) > 0 {
		pr.blank()
		pr.whole(line{}.add("Where the sittings fell", codeGroup))
		pr.whole(line{}.add(strings.Repeat(" ", nameWidth)+"M  T  W  T  F  S  S", codeDim))
		for _, row := range strip {
			pr.whole(stripLine(row, week, nameWidth))
		}
	}
	if week.NoGoalsText != nil {
		pr.blank()
		pr.wrap(line{}.add(*week.NoGoalsText, codeDim))
	}
	return pr.written
}

// paceCell is the bar's cell that a share of the period falls in.
func paceCell(share float64) int {
	return min(max(int(math.Round(share*barCells)), 0), barCells-1)
}

// doneOf is a row's done against its amount, with a converted goal's own count beside it.
func doneOf(row service.WeekRow) string {
	switch {
	case row.CountText != nil:
		return textOf(row.DoneText) + " · " + *row.CountText
	case row.CountFailed != nil:
		return textOf(row.DoneText) + " · count failed to read"
	}
	return textOf(row.DoneText)
}

func textOf(text *string) string {
	if text == nil {
		return ""
	}
	return *text
}

// weekRowLine prints one row: its bar, done against what it asks, and what is
// left, then a converted goal's own count and a period that is not the week.
// Such a row marks its own even pace in its bar. A converted goal's count that
// failed to read says why on the line below.
func weekRowLine(pr *printer, row service.WeekRow, nameWidth, doneWidth, leftWidth int) {
	name := line{}.add(padded(row.Name, nameWidth), gotermstyle.CodeWhite)
	if row.Failed != nil || row.ShareDone == nil {
		why := "failed to read"
		if row.Failed != nil {
			why += ": " + *row.Failed
		}
		pr.wrap(name.add(why, gotermstyle.CodeYellow))
		return
	}
	filled := int(math.Round(*row.ShareDone * barCells))
	bar := []rune(strings.Repeat("█", filled) + strings.Repeat("░", barCells-filled))
	if row.PeriodText != nil {
		bar[paceCell(row.EvenPace)] = '│'
	}
	code := gotermstyle.CodeGreen
	if row.DaysBehind != nil && *row.DaysBehind > 0 {
		code = gotermstyle.CodeYellow
	}
	printed := name.add(string(bar), code).
		add(fmt.Sprintf("   %*s   ", doneWidth, textOf(row.DoneText)), "").
		add(padded(textOf(row.LeftText), leftWidth), "")
	var notes []string
	if row.CountText != nil {
		notes = append(notes, *row.CountText)
	}
	if row.PeriodText != nil {
		notes = append(notes, *row.PeriodText)
	}
	if len(notes) > 0 {
		printed = printed.add(" · "+strings.Join(notes, " · "), codeDim)
	}
	pr.cut(printed.rstripped())
	if row.CountFailed != nil {
		pr.wrap(line{}.add(strings.Repeat(" ", nameWidth)+"its count failed to read: "+*row.CountFailed, gotermstyle.CodeYellow))
	}
}

// stripRows are the rows whose pursuit names the days that held a sitting, or why they could not be read.
func stripRows(rows []service.WeekRow) []service.WeekRow {
	var found []service.WeekRow
	for _, row := range rows {
		if (row.DaysDone != nil || row.DaysFailed != nil) && row.Failed == nil {
			found = append(found, row)
		}
	}
	return found
}

// stripLine prints a row's week as one cell a day: a mark on a day that held
// a sitting, a dot on a day gone by or today that held none, and nothing on a
// day still to come. Days that could not be read say why, and draw no cell.
func stripLine(row service.WeekRow, week service.Week, nameWidth int) line {
	printed := line{}.add(padded(row.Name, nameWidth), gotermstyle.CodeWhite)
	if row.DaysFailed != nil {
		return printed.add("days failed to read: "+*row.DaysFailed, gotermstyle.CodeYellow)
	}
	for _, day := range week.Days {
		switch {
		case slices.Contains(row.DaysDone, day):
			printed = printed.add("■  ", gotermstyle.CodeGreen)
		case day <= week.Today:
			printed = printed.add("·  ", codeDim)
		default:
			printed = printed.add("   ", "")
		}
	}
	return printed.add("  "+doneOf(row), codeDim)
}
