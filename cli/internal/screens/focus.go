package screens

import (
	"fmt"
	"io"
	"maps"
	"slices"
	"strconv"
	"strings"

	"github.com/datapointchris/gotermboard/printedtable"
	"github.com/datapointchris/gotermstyle"

	"github.com/datapointchris/doit/cli/internal/service"
)

// FocusSetUsage is how a focus is set, which every screen with none in force names.
const FocusSetUsage = "doit focus set --statement <text> --until <YYYY-MM-DD> [--emphasis <pursuit>=<factor>]..."

// FocusStanding prints the focus in force with each pursuit it names. With
// none in force it says so, and names how the last focus ended.
func FocusStanding(w io.Writer, standing service.FocusStanding, widths Widths, p gotermstyle.Palette) error {
	pr := &printer{w: w, p: p, widths: widths}
	held := standing.Current
	if held == nil {
		pr.rule(line{}.add("Focus", gotermstyle.CodeCyan))
		pr.wrap(line{}.add("  No focus is in force. Set one with `", "").add(FocusSetUsage, gotermstyle.CodeCyan).add("`.", ""))
		if last := standing.Latest; last != nil {
			pr.blank()
			pr.wrap(line{}.add("  The last focus "+howItEnded(*last)+":", ""))
			pr.wrap(line{}.add("  "+last.Statement, codeDim))
		}
		return pr.written
	}
	pr.rule(line{}.add("Focus", gotermstyle.CodeCyan).
		add(fmt.Sprintf(" · set %s by %s · holds through %s", instantDay(held.SetAt), held.SetBy, dayOf(held.Until)), ""))
	pr.wrap(line{}.add("  "+held.Statement, ""))
	pr.blank()
	if len(held.Emphasis) == 0 {
		pr.wrap(line{}.add("  It names no pursuit, so every score runs at an emphasis of 1.", codeDim))
		return pr.written
	}
	table := indentedTable(widths, []printedtable.Column{{Title: "pursuit"}, {Title: "emphasis", Right: true, Whole: true}})
	for _, name := range slices.Sorted(maps.Keys(held.Emphasis)) {
		table.Rows = append(table.Rows, []printedtable.Cell{
			printedtable.C(name, gotermstyle.CodeWhite), printedtable.C(factorText(held.Emphasis[name]), ""),
		})
	}
	printIndented(pr, table)
	return pr.written
}

// Focuses prints every focus, the latest set first. ENDED reads - for the
// focus in force, lapsed for one whose last day passed with nothing ending
// it, and otherwise the day it ended and why.
func Focuses(w io.Writer, focuses []service.Focus, widths Widths, p gotermstyle.Palette) error {
	pr := &printer{w: w, p: p, widths: widths}
	pr.rule(line{}.add("Focuses", gotermstyle.CodeCyan))
	if len(focuses) == 0 {
		pr.wrap(line{}.add("  No focus has been set. Set one with `", "").add(FocusSetUsage, gotermstyle.CodeCyan).add("`.", ""))
		return pr.written
	}
	printIndented(pr, focusesTable(focuses, widths))
	return pr.written
}

// focusesTable is each focus as its row.
func focusesTable(focuses []service.Focus, widths Widths) printedtable.Table {
	table := indentedTable(widths, []printedtable.Column{
		{Title: "set", Whole: true}, {Title: "by"}, {Title: "until", Whole: true}, {Title: "ended"}, {Title: "emphasis"}, {Title: "statement"},
	})
	for _, held := range focuses {
		ended := "-"
		switch held.Standing {
		case "lapsed":
			ended = "lapsed"
		case "ended":
			ended = instantDay(held.EndedAt) + " " + held.EndReason
		}
		named := "-"
		if len(held.Emphasis) > 0 {
			named = emphasisLine(held.Emphasis)
		}
		table.Rows = append(table.Rows, []printedtable.Cell{
			printedtable.C(instantDay(held.SetAt), gotermstyle.CodeWhite), printedtable.C(held.SetBy, codeDim),
			printedtable.C(dayOf(held.Until), ""), printedtable.C(ended, codeDim),
			printedtable.C(named, ""), printedtable.C(held.Statement, ""),
		})
	}
	return table
}

// howItEnded says how a focus out of force came to stop holding: it lapsed or was ended.
func howItEnded(held service.Focus) string {
	if held.Standing == "lapsed" {
		return "lapsed after its last day, " + dayOf(held.Until)
	}
	return fmt.Sprintf("ended %s, %s", instantDay(held.EndedAt), held.EndReason)
}

// emphasisLine is each named pursuit and its factor, by name, as `work=1.5`,
// the form `--emphasis` takes.
func emphasisLine(emphasis map[string]float64) string {
	parts := make([]string, 0, len(emphasis))
	for _, name := range slices.Sorted(maps.Keys(emphasis)) {
		parts = append(parts, name+"="+factorText(emphasis[name]))
	}
	return strings.Join(parts, " ")
}

// factorText is a factor as it was written, 1.5 rather than 1.500000.
func factorText(factor float64) string { return strconv.FormatFloat(factor, 'g', -1, 64) }

// instantDay is the day of an instant in the desk's zone, or the text as sent where it is not one.
func instantDay(text string) string { return instantText(text, "02 Jan") }
