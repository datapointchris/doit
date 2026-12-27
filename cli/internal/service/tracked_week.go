package service

import (
	"context"
	"encoding/json"
	"net/http"
)

// TrackedWeek is GET /tracked-week: every hour a week tracked, the hours that
// carry no goal, each habit that a pursuit already counts, and the minutes a
// day the forecast takes as free. A set built on it names its Version.
type TrackedWeek struct {
	// Hours is every hour a week tracked, or nil where none is stated.
	Hours *float64 `json:"hours"`
	// Taken is the hours a week that carry no goal, by a name of the person's own.
	Taken map[string]float64 `json:"taken"`
	// HabitsInside maps each life habit's id to the pursuit whose own logs hold its time.
	HabitsInside map[string]string `json:"habits_inside"`
	// HabitsInsideMissingPursuit names each habit in HabitsInside whose pursuit
	// the register does not declare. Such a habit counts on its own.
	HabitsInsideMissingPursuit []string `json:"habits_inside_missing_pursuit"`
	// BudgetMinutes is the forecast's day as the week states it, or nil where it states none.
	BudgetMinutes *int `json:"budget_minutes"`
	// ForecastDayMinutes is the minutes a day a forecast takes as free.
	ForecastDayMinutes int `json:"forecast_day_minutes"`
	// ForecastDaySource is fit, budget_minutes or default, and ForecastDayText
	// says it in words. ForecastDayFailed names each read the fit needed that
	// failed, which left the day on the budget.
	ForecastDaySource string   `json:"forecast_day_source"`
	ForecastDayFailed []string `json:"forecast_day_failed"`
	ForecastDayText   string   `json:"forecast_day_text"`
	// EditedBy and ValidFrom are "" where no tracked week was ever set.
	EditedBy  string `json:"edited_by"`
	ValidFrom string `json:"valid_from"`
	// Version is "" where no tracked week was ever set, which a first set names.
	Version string `json:"version"`
}

// TrackedWeekSet is PUT /tracked-week: the tracked week as it now stands, and
// whether the set changed anything.
type TrackedWeekSet struct {
	TrackedWeek TrackedWeek `json:"tracked_week"`
	// Changed is false where the service already held what was set.
	Changed bool `json:"changed"`
}

// TrackedWeekAsked is the body of PUT /tracked-week: the whole tracked week,
// and the version of it that the set was built on.
type TrackedWeekAsked struct {
	Hours         *float64           `json:"hours"`
	Taken         map[string]float64 `json:"taken"`
	HabitsInside  map[string]string  `json:"habits_inside"`
	BudgetMinutes *int               `json:"budget_minutes"`
	Version       string             `json:"version"`
}

// TrackedWeek reads the tracked week, and answers the body it came in too.
func (c *Client) TrackedWeek(ctx context.Context) (json.RawMessage, TrackedWeek, error) {
	var answer TrackedWeek
	raw, err := c.Get(ctx, "/tracked-week", nil, &answer)
	return raw, answer, err
}

// SetTrackedWeek replaces the tracked week whole. The service refuses a
// version that another set has moved past with 409, and what it cannot hold,
// such as a habit inside no pursuit, with 422. Sent again after it landed, it
// finds the week already holds it and changes nothing.
func (c *Client) SetTrackedWeek(ctx context.Context, asked TrackedWeekAsked) (json.RawMessage, TrackedWeekSet, error) {
	if asked.Taken == nil {
		asked.Taken = map[string]float64{}
	}
	if asked.HabitsInside == nil {
		asked.HabitsInside = map[string]string{}
	}
	var raw json.RawMessage
	if err := c.Put(ctx, "/tracked-week", asked, &raw); err != nil {
		return nil, TrackedWeekSet{}, err
	}
	var answer TrackedWeekSet
	if err := c.decode(ctx, http.MethodPut, Prefix+"/tracked-week", raw, &answer); err != nil {
		return raw, TrackedWeekSet{}, err
	}
	return raw, answer, nil
}
