package screens

import (
	"fmt"
	"io"
	"slices"
	"strings"

	udiff "github.com/aymanbagabas/go-udiff"
	"github.com/datapointchris/gotermboard/printedtable"
	"github.com/datapointchris/gotermstyle"

	"github.com/datapointchris/doit/cli/internal/service"
)

// ScenarioList prints every saved scenario, newest edit first.
func ScenarioList(w io.Writer, listed service.Scenarios, widths Widths, p gotermstyle.Palette) error {
	pr := &printer{w: w, p: p, widths: widths}
	if len(listed.Scenarios) == 0 {
		pr.wrap(line{}.add(deref(listed.NoScenariosText), ""))
		return pr.written
	}
	table := printedtable.Table{Width: widths.Layout, Columns: []printedtable.Column{
		{Title: "scenario", Whole: true}, {Title: "note"}, {Title: "goals"}, {Title: "week", Right: true}, {Title: "saved"},
	}}
	for _, scenario := range listed.Scenarios {
		week := "—"
		if scenario.WeekHours != nil {
			week = hoursText(*scenario.WeekHours) + "h"
		}
		table.Rows = append(table.Rows, []printedtable.Cell{
			printedtable.C(scenario.Name, gotermstyle.CodeWhite),
			printedtable.C(deref(scenario.Note), ""),
			printedtable.C(strings.Join(scenario.Goals, ", "), ""),
			printedtable.C(week, ""),
			printedtable.C(instantText(scenario.ValidFrom, "2006-01-02")+" by "+scenario.EditedBy, codeDim),
		})
	}
	for _, drawn := range table.Lines(p) {
		pr.write(drawn)
	}
	return pr.written
}

// ScenarioShow prints one scenario: each goal read every way, its five years
// by month, and what adopting it writes.
func ScenarioShow(w io.Writer, shown service.Scenario, widths Widths, p gotermstyle.Palette) error {
	pr := &printer{w: w, p: p, widths: widths}
	title := line{}.add("Scenario "+shown.Name, gotermstyle.CodeCyan)
	if shown.Note != nil {
		title = title.add(" · "+*shown.Note, "")
	}
	pr.rule(title)
	if shown.ReadFailed != nil {
		pr.wrap(line{}.add(*shown.ReadFailed, gotermstyle.CodeYellow))
		return pr.written
	}
	pr.wrap(line{}.add(scenarioWeek(shown), codeDim))
	pr.blank()
	scenarioGoals(pr, shown.Goals)
	if len(shown.Months) > 0 {
		pr.blank()
		pr.rule(line{}.add("Five years by month", gotermstyle.CodeCyan))
		scenarioMonths(pr, shown)
	}
	if shown.Adoption != nil {
		pr.blank()
		pr.rule(line{}.add("Adopting it", gotermstyle.CodeCyan))
		ScenarioPlan(pr.w, *shown.Adoption, widths, p)
	}
	return pr.written
}

// planLineCodes colors a plan's line by the kind the service names for it. An end is final, so it reads red.
var planLineCodes = map[string]string{"adds": gotermstyle.CodeGreen, "ends": gotermstyle.CodeRed, "keeps": codeDim}

// ScenarioPlan prints what adopting a scenario writes, one line each, or why it would write nothing.
func ScenarioPlan(w io.Writer, plan service.Adoption, widths Widths, p gotermstyle.Palette) {
	pr := &printer{w: w, p: p, widths: widths}
	if plan.ChangesNothing {
		pr.wrap(line{}.add("  The goals and the tracked week already hold it, so adopting writes nothing.", codeDim))
		return
	}
	for at, said := range plan.Lines {
		kind := ""
		if at < len(plan.LineKinds) {
			kind = plan.LineKinds[at]
		}
		pr.wrap(line{}.add("  "+said, planLineCodes[kind]))
	}
	if plan.Refused != nil {
		pr.wrap(line{}.add("  refused, so nothing would be written: "+*plan.Refused, gotermstyle.CodeYellow))
	}
}

func scenarioWeek(shown service.Scenario) string {
	said := []string{}
	if shown.WeekHours != nil {
		said = append(said, hoursText(*shown.WeekHours)+"h a week")
	}
	if shown.Taken != nil {
		names := make([]string, 0, len(shown.Taken))
		for name := range shown.Taken {
			names = append(names, name)
		}
		slices.Sort(names)
		for _, name := range names {
			said = append(said, fmt.Sprintf("%s takes %sh", name, hoursText(shown.Taken[name])))
		}
	}
	if len(said) == 0 {
		return "the tracked week's hours and taken rows as they stand"
	}
	return "week: " + strings.Join(said, ", ")
}

func scenarioGoals(pr *printer, readings []service.ScenarioGoal) {
	if len(readings) == 0 {
		pr.wrap(line{}.add("No goal: adopting it ends none and sets none.", codeDim))
		return
	}
	table := printedtable.Table{Width: pr.widths.Layout, Columns: []printedtable.Column{
		{Title: "goal", Whole: true},
		{Title: "asks"},
		{Title: "a year", Right: true},
		{Title: "a month", Right: true},
		{Title: "a week", Right: true},
		{Title: "a day", Right: true},
		{Title: "met in", Right: true},
		{Title: "h a week", Right: true},
		{},
	}}
	for _, reading := range readings {
		cells := []printedtable.Cell{printedtable.C(reading.Goal, gotermstyle.CodeWhite)}
		if reading.Failed != nil {
			table.Rows = append(table.Rows, append(cells, printedtable.C(*reading.Failed, gotermstyle.CodeYellow),
				printedtable.C("", ""), printedtable.C("", ""), printedtable.C("", ""), printedtable.C("", ""),
				printedtable.C("", ""), printedtable.C("", ""), printedtable.C("", "")))
			continue
		}
		cells = append(cells, printedtable.C(deref(reading.AsksText), ""))
		for _, cell := range reading.Cells {
			cells = append(cells, printedtable.C(cell, ""))
		}
		hours := "—"
		if reading.HoursAWeek != nil {
			hours = fmt.Sprintf("%.1f", *reading.HoursAWeek)
		}
		table.Rows = append(table.Rows, append(cells, printedtable.C(reading.FinishText, ""), printedtable.C(hours, ""),
			printedtable.C(deref(reading.HoursBasis), codeDim)))
	}
	for _, drawn := range table.Lines(pr.p) {
		pr.write(drawn)
	}
	for _, reading := range readings {
		if reading.Failed == nil && reading.TowardFailed != nil {
			pr.wrap(line{}.add(fmt.Sprintf("  %s: what is done toward its target failed to read, so no month says what is done: %s",
				reading.Goal, *reading.TowardFailed), gotermstyle.CodeYellow))
		}
	}
}

// scenarioMonths prints each month's hours a week, and each goal's done by the month's end.
func scenarioMonths(pr *printer, shown service.Scenario) {
	columns := []printedtable.Column{{Title: "month", Whole: true}, {Title: "h a week", Right: true}}
	for _, reading := range shown.Goals {
		if reading.Failed == nil {
			columns = append(columns, printedtable.Column{Title: reading.Goal + " done", Right: true})
		}
	}
	units := map[string]string{}
	for _, reading := range shown.Goals {
		units[reading.Goal] = reading.Unit
	}
	table := printedtable.Table{Width: pr.widths.Layout, Columns: columns}
	for _, month := range shown.Months {
		cells := []printedtable.Cell{printedtable.C(month.Month, gotermstyle.CodeWhite), printedtable.C(fmt.Sprintf("%.1f", month.HoursAWeek), "")}
		for _, goal := range month.Goals {
			if goal.DoneByEnd == nil {
				cells = append(cells, printedtable.C("unread", gotermstyle.CodeYellow))
				continue
			}
			code := ""
			if goal.TargetMet != nil && *goal.TargetMet {
				code = gotermstyle.CodeGreen
			}
			done := fmt.Sprintf("%.1f", *goal.DoneByEnd)
			if units[goal.Goal] == "minutes" {
				done = fmt.Sprintf("%.0fh", *goal.DoneByEnd/60)
			}
			cells = append(cells, printedtable.C(done, code))
		}
		table.Rows = append(table.Rows, cells)
	}
	for _, drawn := range table.Lines(pr.p) {
		pr.write(drawn)
	}
}

// ScenarioCompare prints the scenarios side by side, one column each, as the
// compare's rows hold them, then each one's fit.
func ScenarioCompare(w io.Writer, compared service.ScenarioCompare, widths Widths, p gotermstyle.Palette) error {
	pr := &printer{w: w, p: p, widths: widths}
	columns := []printedtable.Column{{Whole: true}, {Whole: true}}
	for _, scenario := range compared.Scenarios {
		columns = append(columns, printedtable.Column{Title: scenario.Name, Right: true})
	}
	table := printedtable.Table{Width: widths.Layout, Columns: append(columns, printedtable.Column{})}
	group := ""
	for _, row := range compared.Rows {
		shownGroup := ""
		if row.Group != group {
			shownGroup, group = row.Group, row.Group
		}
		cells := []printedtable.Cell{printedtable.C(shownGroup, gotermstyle.CodeCyan), printedtable.C(row.Label, gotermstyle.CodeWhite)}
		for _, cell := range row.Cells {
			cells = append(cells, printedtable.C(cell, ""))
		}
		table.Rows = append(table.Rows, append(cells, printedtable.C(deref(row.Note), codeDim)))
	}
	for _, drawn := range table.Lines(p) {
		pr.write(drawn)
	}
	pr.blank()
	for _, scenario := range compared.Scenarios {
		pr.wrap(line{}.add(scenario.Name, gotermstyle.CodeWhite).add(": "+scenario.Fit.SummaryText, codeDim))
	}
	return pr.written
}

// ScenarioHistory prints each version of a scenario, oldest first, each save as a diff of the text before it.
func ScenarioHistory(w io.Writer, history service.ScenarioHistory, widths Widths, p gotermstyle.Palette) error {
	pr := &printer{w: w, p: p, widths: widths}
	before := ""
	for index, version := range history.Versions {
		if index > 0 {
			pr.blank()
		}
		what := "saved version " + version.Version
		if version.DeletedAt != nil {
			what = "deleted"
		}
		pr.whole(line{}.add(instantText(version.ValidFrom, "2006-01-02 15:04"), gotermstyle.CodeCyan).add(" · "+what+" by "+version.EditedBy, codeDim))
		if version.DeletedAt != nil {
			continue
		}
		if version.Text == before {
			pr.whole(line{}.add("  the text the version before held", codeDim))
			continue
		}
		for _, said := range strings.SplitAfter(udiff.Unified("before", history.Name, before, version.Text), "\n") {
			said = strings.TrimSuffix(said, "\n")
			code := ""
			switch {
			case said == "" || strings.HasPrefix(said, "---") || strings.HasPrefix(said, "+++"):
				continue
			case strings.HasPrefix(said, "@@"):
				code = gotermstyle.CodeCyan
			case strings.HasPrefix(said, "-"):
				code = gotermstyle.CodeRed
			case strings.HasPrefix(said, "+"):
				code = gotermstyle.CodeGreen
			}
			pr.whole(line{}.add("  "+said, code))
		}
		before = version.Text
	}
	return pr.written
}
