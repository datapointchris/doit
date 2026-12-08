package screens

import (
	"fmt"
	"io"
	"strings"
	"time"
	"unicode"
	"unicode/utf8"

	"github.com/datapointchris/gotermboard/printedtable"
	"github.com/datapointchris/gotermstyle"

	"github.com/datapointchris/doit/cli/internal/service"
)

const (
	gutter = "   "
	// readableChoiceWidth is the room a choice needs to say what it is. Below
	// it, the standing columns give way one at a time.
	readableChoiceWidth = 30
	// minChoiceWidth is what a choice keeps once every column that can give way has.
	minChoiceWidth = 12
)

// offerColumn is one column of `doit next` before the item.
type offerColumn struct {
	heading string
	cell    func(service.OfferRow) string
	right   bool
	// code is the cell's color on an offered row.
	code string
	// marksLate colors the cell yellow on a row that is late.
	marksLate bool
	// dropOrder is when the column gives way in a narrow pane, from 1, or 0 for never.
	dropOrder int
}

// The name, the date and the score are what the screen is read for, so they
// never give way. A factor of 1 is blank, so a factor shows only where it weighs.
var offerColumns = []offerColumn{
	{heading: "pursuit", cell: func(r service.OfferRow) string { return r.Name }, code: gotermstyle.CodeWhite},
	{heading: "due", cell: func(r service.OfferRow) string { return r.Due }, marksLate: true},
	{heading: "× cost", cell: func(r service.OfferRow) string { return r.DelayCost }, right: true, dropOrder: 2},
	{heading: "× focus", cell: func(r service.OfferRow) string { return r.Emphasis }, right: true, dropOrder: 1},
	{heading: "score", cell: func(r service.OfferRow) string { return r.Score }, right: true},
	{heading: "goal", cell: func(r service.OfferRow) string { return r.Goal }, dropOrder: 3},
	{heading: "done", cell: func(r service.OfferRow) string { return r.Tally }, dropOrder: 4},
}

// orderLegend says how `doit next` orders its rows, under the table and under `--explain`.
const orderLegend = "owed rows by score: days overdue × cost × focus · the rest by when each comes due"

// offeredMark stands in the gutter of an offered row, and is as wide as the gutter.
const offeredMark = "●  "

// lastDrop is the highest dropOrder in offerColumns.
func lastDrop() int {
	last := 0
	for _, column := range offerColumns {
		last = max(last, column.dropOrder)
	}
	return last
}

// Next prints what to do now: the focus in force, the hours with Claude,
// today's events, then every
// pursuit, the offered ones first in the draw's order, and the rest dimmed
// under them.
func Next(w io.Writer, answer service.Next, now time.Time, widths Widths, p gotermstyle.Palette) error {
	pr := &printer{w: w, p: p, widths: widths}
	pr.rule(line{}.add("What now", gotermstyle.CodeCyan).add(" · "+now.Format("Mon 02 Jan"), ""))
	if answer.Focus != nil {
		pr.cut(line{}.add(gutter+focusLine(*answer.Focus), gotermstyle.CodeBold))
	}
	if answer.HoursWithClaude != nil {
		pr.cut(line{}.add(gutter+hoursLine(*answer.HoursWithClaude), ""))
	}
	if answer.HoursWithClaudeError != "" {
		// Said rather than left blank, because a blank reads as no hours.
		pr.whole(line{}.add(gutter+"hours with Claude unavailable — "+answer.HoursWithClaudeError, gotermstyle.CodeYellow))
	}
	// One per line. Joined on one line, two dates read as one event.
	for _, event := range answer.Context {
		pr.cut(line{}.add(gutter+event, gotermstyle.CodeMagenta))
	}
	if answer.ContextError != "" {
		// Said rather than left blank, because a blank reads as a quiet day.
		pr.whole(line{}.add(gutter+"events unavailable — "+answer.ContextError, gotermstyle.CodeYellow))
	}
	pr.blank()
	offers(pr, answer.OfferRows)
	if len(answer.OfferRows) > 0 {
		pr.blank()
		pr.wrap(line{}.add("  "+orderLegend, codeDim))
	}
	return pr.written
}

// focusLine is the focus in force as `doit next` heads its table with it:
// its last day, then its statement as the rest of the sentence.
func focusLine(held service.Focus) string {
	statement := strings.TrimSuffix(strings.TrimSpace(held.Statement), ".")
	if first, size := utf8.DecodeRuneInString(statement); size > 0 {
		statement = string(unicode.ToLower(first)) + statement[size:]
	}
	return "focus through " + dayOf(held.Until) + ": " + statement
}

// hoursLine is the hours with Claude as `doit next` prints them under the focus.
func hoursLine(hours service.HoursWithClaude) string {
	return fmt.Sprintf("with Claude %.1fh a day over the last 7 days · today so far %.1fh", hours.MeanHoursPerDayOverLast7Days, hours.TodayHours)
}

// dayOf is a YYYY-MM-DD date as the screens print a day, or the text as sent
// where it is not one.
func dayOf(date string) string {
	day, err := time.Parse(time.DateOnly, date)
	if err != nil {
		return date
	}
	return day.Format("02 Jan")
}

// offers prints every pursuit as a row. The standing columns come first at
// fixed widths, so a narrow pane eats the tail of a choice rather than which
// pursuit the row is or how late it is.
func offers(pr *printer, rows []service.OfferRow) {
	if len(rows) == 0 {
		return
	}
	var offered, rest []service.OfferRow
	for _, row := range rows {
		if row.Offered {
			offered = append(offered, row)
		} else {
			rest = append(rest, row)
		}
	}
	widths := make([]int, len(offerColumns))
	for index, column := range offerColumns {
		widths[index] = runes(column.heading)
		for _, row := range rows {
			widths[index] = max(widths[index], runes(column.cell(row)))
		}
	}
	shown := make([]int, len(offerColumns))
	for index := range offerColumns {
		shown[index] = index
	}
	room := func() int {
		used := len(gutter)
		for _, index := range shown {
			used += widths[index] + len(gutter)
		}
		return pr.widths.Layout - used
	}
	for drop := 1; drop <= lastDrop() && room() < readableChoiceWidth; drop++ {
		kept := shown[:0:0]
		for _, index := range shown {
			if offerColumns[index].dropOrder != drop {
				kept = append(kept, index)
			}
		}
		shown = kept
	}
	body := max(room(), minChoiceWidth)
	cell := func(text string, index int) string {
		if pad := widths[index] - runes(text); pad > 0 {
			if offerColumns[index].right {
				return strings.Repeat(" ", pad) + text
			}
			return text + strings.Repeat(" ", pad)
		}
		return text
	}

	headings := make([]string, len(shown))
	for position, index := range shown {
		headings[position] = cell(offerColumns[index].heading, index)
	}
	pr.cut(line{}.add(gutter+strings.Join(headings, gutter)+gutter+"item", gotermstyle.CodeBold))

	// A pursuit offering several choices is a block, and blocks printed flush
	// run the last choice of one into the name of the next. So the gap goes in
	// wherever any block is taller than a line.
	spaced := false
	for _, row := range offered {
		spaced = spaced || len(row.Choices) > 1
	}
	for position, row := range offered {
		if spaced && position > 0 {
			pr.blank()
		}
		for choiceIndex, choice := range row.Choices {
			printed := line{}.add(gutter, "")
			if choiceIndex == 0 {
				printed = line{}.add(offeredMark, gotermstyle.CodeGreen)
			}
			// The standing is the pursuit's, not each choice's, so it is said once.
			for _, index := range shown {
				text := strings.Repeat(" ", widths[index])
				if choiceIndex == 0 {
					text = cell(offerColumns[index].cell(row), index)
				}
				code := offerColumns[index].code
				if offerColumns[index].marksLate && row.Late {
					code = gotermstyle.CodeYellow
				}
				printed = printed.add(text, code).add(gutter, "")
			}
			code := gotermstyle.CodeGreen
			if row.Failed {
				code = gotermstyle.CodeRed
			}
			pr.cut(printed.add(fitted(choice, body, false), code))
		}
	}

	if len(rest) > 0 {
		pr.blank()
	}
	for _, row := range rest {
		printed := line{}.add(gutter, codeDim)
		for position, index := range shown {
			if position > 0 {
				printed = printed.add(gutter, codeDim)
			}
			code := codeDim
			if offerColumns[index].marksLate && row.Late {
				code = codeDimYellow
			}
			printed = printed.add(cell(offerColumns[index].cell(row), index), code)
		}
		pr.cut(printed)
	}
}

// Explain prints the order with every number behind it: each pursuit owed
// first by score, then the reasons the register gives, then how to read the table.
func Explain(w io.Writer, answer service.Next, widths Widths, p gotermstyle.Palette) error {
	pr := &printer{w: w, p: p, widths: widths}
	pr.rule(line{}.add("Why these", gotermstyle.CodeCyan))
	draw := answer.DrawID
	if len(draw) > 8 {
		draw = draw[:8]
	}
	pr.wrap(line{}.add("draw "+draw, ""))
	pr.blank()

	table := printedtable.Table{
		Columns: []printedtable.Column{
			{},
			{Title: "pursuit"},
			{Title: "due", Right: true},
			{Title: "× cost", Right: true},
			{Title: "× focus", Right: true},
			{Title: "score", Right: true},
			{Title: "goal", Right: true},
			{Title: "last", Right: true},
		},
		Width: widths.Console,
		Gap:   2,
	}
	for _, row := range answer.ExplainRows {
		chosen := printedtable.C("", "")
		if row.Offered {
			chosen = printedtable.C("●", gotermstyle.CodeGreen)
		}
		name := printedtable.C(row.Name, "")
		if row.Skipped {
			name.Code = gotermstyle.CodeYellow
		}
		table.Rows = append(table.Rows, []printedtable.Cell{
			chosen, name, {Text: row.Due}, {Text: row.DelayCost}, {Text: row.Emphasis}, {Text: row.Score}, {Text: row.Goal}, {Text: row.Last},
		})
	}
	for _, drawn := range table.Lines(p) {
		pr.write(drawn)
	}
	named := make([][2]string, 0, len(answer.ExplainRows))
	for _, row := range answer.ExplainRows {
		named = append(named, [2]string{row.Name, row.Reason})
	}
	reasons(pr, named)
	pr.blank()
	pr.wrap(line{}.add("  "+orderLegend, ""))
	pr.wrap(line{}.add("  ", "").add("●", gotermstyle.CodeGreen).
		add(fmt.Sprintf(" is offered: every owed row, then the soonest due, to fill %d rows", answer.DrawSize), "").
		add(" · ", "").add("yellow", gotermstyle.CodeYellow).add(" is skipped", ""))
	pr.wrap(line{}.add("  ", "").add("doit next --json", gotermstyle.CodeCyan).
		add(" carries the raw balance every column here is derived from", ""))
	return pr.written
}

// reasons prints each pursuit's reason under a table, whose columns have no
// room for a sentence. A reason wraps beside its name. named holds each
// pursuit's name and reason, and a pursuit with no reason prints nothing.
func reasons(pr *printer, named [][2]string) {
	nameWidth, reasonWidth := 0, 0
	for _, row := range named {
		if row[1] != "" {
			nameWidth = max(nameWidth, runes(row[0]))
			reasonWidth = max(reasonWidth, cells(row[1]))
		}
	}
	if nameWidth == 0 {
		return
	}
	reasonWidth = max(1, min(reasonWidth, pr.widths.Console-nameWidth-2))
	pr.blank()
	for _, row := range named {
		if row[1] == "" {
			continue
		}
		for index, piece := range (line{}.add(row[1], "")).wrapped(reasonWidth) {
			name := strings.Repeat(" ", nameWidth)
			if index == 0 {
				name = fitted(row[0], nameWidth, true)
			}
			pr.write(name + "  " + piece.paint(pr.p))
		}
	}
}
