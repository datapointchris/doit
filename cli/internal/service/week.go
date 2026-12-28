package service

import (
	"context"
	"encoding/json"
	"net/url"
)

// Fit is GET /fit: every row that asks hours of the week, priced against the
// tracked week's hours. schemas/week-fit.schema.json describes the whole answer.
type Fit struct {
	WeekText string `json:"week_text"`
	// StatedHours is the tracked week's hours, or nil where it states none.
	StatedHours *float64 `json:"stated_hours"`
	// ProposedText names each amount --amount priced in place of a goal's own, or nil.
	ProposedText *string `json:"proposed_text"`
	// ScenarioText names the scenario --scenario priced in force, or nil.
	ScenarioText *string    `json:"scenario_text"`
	Groups       []FitGroup `json:"groups"`
	Rows         []FitRow   `json:"rows"`
	SummaryText  string     `json:"summary_text"`
	// NoHoursText names the command that states the hours, where none are stated.
	NoHoursText *string `json:"no_hours_text"`
}

// FitGroup is one group of the fit's rows, with its subtotal and the running sum after it.
type FitGroup struct {
	Group       string `json:"group"`
	Title       string `json:"title"`
	Rows        int    `json:"rows"`
	Priced      int    `json:"priced"`
	HoursText   string `json:"hours_text"`
	RunningText string `json:"running_text"`
	// Note is what the group says beside its rows, or nil.
	Note *string `json:"note"`
	// Failed is why the group's own read failed, or nil.
	Failed *string `json:"failed"`
}

// FitRow is one row of the fit. Hours is nil where it is unpriced, failed,
// inside the fleet row, or counted inside a pursuit.
type FitRow struct {
	Name      string   `json:"name"`
	Kind      string   `json:"kind"`
	Group     string   `json:"group"`
	Hours     *float64 `json:"hours"`
	HoursText string   `json:"hours_text"`
	Basis     string   `json:"basis"`
	Unpriced  *string  `json:"unpriced"`
	Failed    *string  `json:"failed"`
	Proposed  bool     `json:"proposed"`
}

// Week is GET /week: each goal's period holding today, and each paced pursuit
// that no goal covers, in the Monday week. schemas/week.schema.json describes it.
type Week struct {
	WeekText string `json:"week_text"`
	ReadText string `json:"read_text"`
	Today    string `json:"today"`
	// Days are the week's seven days, Monday first, as ISO dates.
	Days []string `json:"days"`
	// EvenPace is the share of the Monday week gone by now.
	EvenPace float64   `json:"even_pace"`
	Goals    []WeekRow `json:"goals"`
	Pursuits []WeekRow `json:"pursuits"`
	// NoGoalsText names the command that sets a goal, where none is in force.
	NoGoalsText *string `json:"no_goals_text"`
}

// WeekRow is one goal's period, or one pursuit's week, against what it asks.
// Its texts are nil where its done could not be read, and Failed says why.
type WeekRow struct {
	Name string `json:"name"`
	Kind string `json:"kind"`
	// PeriodText names the row's period where it is not the Monday week, as a month.
	PeriodText *string `json:"period_text"`
	// ShareDone is done over amount, at most 1.
	ShareDone *float64 `json:"share_done"`
	// DaysBehind is how many days done lags even pace in the row's period, below 0 where it is ahead.
	DaysBehind *float64 `json:"days_behind"`
	// EvenPace is the share of the row's own period gone by now.
	EvenPace  float64 `json:"even_pace"`
	DoneText  *string `json:"done_text"`
	LeftText  *string `json:"left_text"`
	CountText *string `json:"count_text"`
	// CountFailed is why a converted goal's own count could not be read.
	CountFailed *string `json:"count_failed"`
	// DaysDone holds each day of the week with a sitting, or nil where the row names no pursuit or its days failed.
	DaysDone []string `json:"days_done"`
	// DaysFailed is why the row's days could not be read.
	DaysFailed *string `json:"days_failed"`
	Failed     *string `json:"failed"`
}

// Fit reads the week's fit. Each amount, as <goal>=<n>, prices that goal at n
// in place of its own amount. A scenario other than "" prices that saved
// scenario as adopting it would put it in force. The service writes nothing.
func (c *Client) Fit(ctx context.Context, amounts []string, scenario string) (json.RawMessage, Fit, error) {
	query := url.Values{}
	if len(amounts) > 0 {
		query["amount"] = amounts
	}
	if scenario != "" {
		query.Set("scenario", scenario)
	}
	var answer Fit
	raw, err := c.Get(ctx, "/fit", query, &answer)
	return raw, answer, err
}

// Week reads what each goal has left in its period, closing each period that has ended.
func (c *Client) Week(ctx context.Context) (json.RawMessage, Week, error) {
	var answer Week
	raw, err := c.Get(ctx, "/week", nil, &answer)
	return raw, answer, err
}
