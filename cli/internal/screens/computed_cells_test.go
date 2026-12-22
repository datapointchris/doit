package screens

import (
	"slices"
	"testing"
	"time"

	"github.com/datapointchris/gotermboard/printedtable"

	"github.com/datapointchris/doit/cli/internal/service"
)

// The two tables whose cells this package works out from the answer rather
// than passing through. How a cell is laid out is printedtable's.
func TestTheFocusesAndForecastsTablesWorkOutTheirCells(t *testing.T) {
	desk := time.Local
	time.Local = time.FixedZone("UTC-5", -5*60*60)
	t.Cleanup(func() { time.Local = desk })
	widths := Widths{Console: 200, Layout: maxLayoutWidth}

	focuses := focusesTable([]service.Focus{
		{
			Standing: "in force", SetAt: "2027-01-03T13:00:00.000Z", Until: "2027-01-31", SetBy: "chris",
			Statement: "Read and make art.", Emphasis: map[string]float64{"read": 1.5, "art": 2},
		},
		{Standing: "lapsed", SetAt: "2026-12-27T15:00:00.000Z", Until: "2027-01-02", SetBy: "chris", Statement: "A quiet week."},
		{
			Standing: "ended", SetAt: "2026-12-08T02:15:00.000Z", Until: "2026-12-31", SetBy: "chris", Statement: "Finish the work.",
			EndedAt: "2026-12-20T23:00:00.000Z", EndReason: "shipped early",
		},
	}, widths)
	expectCells(t, focuses, [][]string{
		{"03 Jan", "chris", "31 Jan", "-", "art=2 read=1.5", "Read and make art."},
		{"27 Dec", "chris", "02 Jan", "lapsed", "-", "A quiet week."},
		{"07 Dec", "chris", "31 Dec", "20 Dec shipped early", "-", "Finish the work."},
	})

	forecasts := forecastsTable([]service.ReadingSummary{
		{Generated: "2026-10-20T09:15:00.123456-04:00", Machine: "desk", BudgetMinutes: 120, Estimates: "3 measured"},
	}, widths)
	expectCells(t, forecasts, [][]string{{"2026-10-20 09:15", "desk", "120m/day", "3 measured"}})
}

func expectCells(t *testing.T, table printedtable.Table, want [][]string) {
	t.Helper()
	if len(table.Rows) != len(want) {
		t.Fatalf("the table holds %d rows; want %d", len(table.Rows), len(want))
	}
	for index, row := range table.Rows {
		var texts []string
		for _, cell := range row {
			texts = append(texts, cell.Text)
		}
		if !slices.Equal(texts, want[index]) {
			t.Errorf("row %d holds %q; want %q", index, texts, want[index])
		}
	}
}
