package service

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/url"
	"strconv"
)

// GoalSettings are a goal's settings typed for a screen, as
// schemas/goal-records.schema.json describes each. A setting the goal leaves
// out is nil, and one this doit does not know is not here.
type GoalSettings struct {
	Statement      string   `json:"statement"`
	Measure        string   `json:"measure"`
	MeasureOf      *string  `json:"measure_of,omitempty"`
	Pursuit        *string  `json:"pursuit,omitempty"`
	Unit           string   `json:"unit"`
	Target         *float64 `json:"target,omitempty"`
	StartsOn       string   `json:"starts_on"`
	EndsOn         *string  `json:"ends_on,omitempty"`
	Period         string   `json:"period"`
	Amount         float64  `json:"amount"`
	Floor          *float64 `json:"floor,omitempty"`
	MinutesPerUnit *float64 `json:"minutes_per_unit,omitempty"`
	RateBasis      *string  `json:"rate_basis,omitempty"`
}

// Goal is one goal as GET /goals answers it: its settings, the period it
// stands in now, and its period that waits for review. A write names Version.
type Goal struct {
	Name string `json:"name"`
	// Settings are the goal's settings, each value as the service sent it,
	// so a set sends back whole a setting this doit does not know.
	Settings map[string]json.RawMessage `json:"settings"`
	// Shown is Settings typed, which a screen reads.
	Shown        GoalSettings `json:"-"`
	Unit         string       `json:"unit"`
	MeasureWords string       `json:"measure_words"`
	// AsksText is what each period asks, as a person says it, such as "8h a week".
	AsksText string `json:"asks_text"`
	// InForceToday is whether a period of the goal holds today.
	InForceToday bool    `json:"in_force"`
	EndedAt      *string `json:"ended_at"`
	EndReason    *string `json:"end_reason"`
	SetBy        string  `json:"set_by"`
	SetAt        string  `json:"set_at"`
	ValidFrom    string  `json:"valid_from"`
	Version      string  `json:"version"`
	// Current is nil where no period holds today: before the goal starts, or once it ends.
	Current *GoalPosition `json:"current"`
	// Waiting is the goal's closed period that waits for review, or nil.
	Waiting *GoalPeriod `json:"waiting"`
}

// UnmarshalJSON decodes the goal, and its settings both as sent and typed.
func (goal *Goal) UnmarshalJSON(data []byte) error {
	type plain Goal
	if err := json.Unmarshal(data, (*plain)(goal)); err != nil {
		return err
	}
	var typed struct {
		Settings GoalSettings `json:"settings"`
	}
	if err := json.Unmarshal(data, &typed); err != nil {
		return err
	}
	goal.Shown = typed.Settings
	return nil
}

// GoalPosition is where a goal stands in the period that holds today. Each
// number is nil where the measure failed to read, and Error says why.
type GoalPosition struct {
	StartsOn   string   `json:"starts_on"`
	EndsOn     string   `json:"ends_on"`
	SpanText   string   `json:"span_text"`
	Amount     float64  `json:"amount"`
	Done       *float64 `json:"done"`
	Left       *float64 `json:"left"`
	EvenPace   *float64 `json:"even_pace"`
	DaysBehind *float64 `json:"days_behind"`
	DoneText   *string  `json:"done_text"`
	Error      *string  `json:"error"`
}

// GoalPeriod is one closed period of a goal. Done is read live until the
// review freezes it, and is nil where that read failed. An end freezes it nil
// where the measure cannot be read, and Note says why.
type GoalPeriod struct {
	Goal                   string   `json:"goal"`
	StartsOn               string   `json:"starts_on"`
	EndsOn                 string   `json:"ends_on"`
	SpanText               string   `json:"span_text"`
	Amount                 float64  `json:"amount"`
	Unit                   string   `json:"unit"`
	Done                   *float64 `json:"done"`
	Frozen                 bool     `json:"frozen"`
	ClosedAt               string   `json:"closed_at"`
	FrozenAt               *string  `json:"frozen_at"`
	Review                 string   `json:"review"`
	ReviewedAt             *string  `json:"reviewed_at"`
	Note                   *string  `json:"note"`
	Floor                  *float64 `json:"floor"`
	Error                  *string  `json:"error"`
	DoneText               *string  `json:"done_text"`
	ProposedAmount         *float64 `json:"proposed_amount"`
	MeasuredMinutesPerUnit *float64 `json:"measured_minutes_per_unit"`
	FinishOn               *string  `json:"finish_on"`
	ChoicesText            *string  `json:"choices_text"`
}

// Goals is GET /goals.
type Goals struct {
	Goals []Goal `json:"goals"`
	// Waiting is how many goals have a closed period that waits for review.
	Waiting int `json:"waiting"`
	// LongRun is each goal not ended, in the order of Goals.
	LongRun []GoalLongRun `json:"long_run"`
}

// GoalLongRun is one goal's long-run row: how far it stands toward its far
// end, and when its pace gets there. Every figure is nil where the row's read
// failed, and Error says why.
type GoalLongRun struct {
	Goal string `json:"goal"`
	// Basis is app_total, read against the app's whole set, target, or rate,
	// where neither a whole set nor a target gives a total.
	Basis string   `json:"basis"`
	Unit  string   `json:"unit"`
	Total *float64 `json:"total"`
	Done  *float64 `json:"done"`
	Text  *string  `json:"text"`
	// DoneWords is what a done one is, such as "read", which names ByYear.
	DoneWords *string    `json:"done_words"`
	ByYear    []YearDone `json:"by_year"`
	LastYear  *float64   `json:"last_year"`
	FinishOn  *string    `json:"finish_on"`
	AsksYear  *float64   `json:"asks_per_year"`
	PaceText  *string    `json:"pace_text"`
	Weeks     []float64  `json:"weeks"`
	// StartedByState counts the started records in each of slate's states.
	StartedByState map[string]int `json:"started_by_state"`
	Minutes        *float64       `json:"pursuit_minutes"`
	Error          *string        `json:"error"`
}

// YearDone is how many were done in one year.
type YearDone struct {
	Year int `json:"year"`
	Done int `json:"done"`
}

// GoalReading is one row of `doit goals show`: an amount a period, read a
// year, a month and a week, and the day the target is met at it.
type GoalReading struct {
	Label    string  `json:"label"`
	Amount   float64 `json:"amount"`
	PerYear  float64 `json:"per_year"`
	PerMonth float64 `json:"per_month"`
	PerWeek  float64 `json:"per_week"`
	PerDay   float64 `json:"per_day"`
	FinishOn *string `json:"finish_on"`
	// AmountInForce is whether this row's amount is the goal's.
	AmountInForce bool     `json:"in_force"`
	Cells         []string `json:"cells"`
}

// GoalReadings is GET /goals/{name}: one goal both ways.
type GoalReadings struct {
	Goal     Goal          `json:"goal"`
	Readings []GoalReading `json:"readings"`
	// DoneTowardTarget is nil where the measure failed to read.
	DoneTowardTarget *float64 `json:"done_toward_target"`
	ReadingsErrors   []string `json:"readings_errors"`
	// RateLine is nil where the amount is already in minutes.
	RateLine *string      `json:"rate_line"`
	Periods  []GoalPeriod `json:"periods"`
}

// GoalPeriods is GET /goals/periods: each closed period that waits for review.
type GoalPeriods struct {
	Periods []GoalPeriod `json:"periods"`
}

// GoalChange is one change to a goal or one of its periods.
type GoalChange struct {
	At     string  `json:"at"`
	Goal   string  `json:"goal"`
	What   string  `json:"what"`
	Change string  `json:"change"`
	By     *string `json:"by"`
}

// GoalHistory is GET /goals/history, oldest first.
type GoalHistory struct {
	Changes []GoalChange `json:"changes"`
}

// GoalWritten is what a set or an end of a goal answers.
type GoalWritten struct {
	Goal Goal `json:"goal"`
	// Changed is false where the service already held what was sent.
	Changed bool `json:"changed"`
}

// PeriodAnswered is what an answer to a period's review answers.
type PeriodAnswered struct {
	Goal   Goal       `json:"goal"`
	Period GoalPeriod `json:"period"`
	// Changed is false where the period already held this answer.
	Changed bool `json:"changed"`
}

// PeriodAnswer is the body of POST /goals/{name}/periods/{starts_on}.
type PeriodAnswer struct {
	// Answer is renew, recalculate, change or end.
	Answer string `json:"answer"`
	// Amount is what change sets, and nil beside any other answer.
	Amount  *float64 `json:"amount"`
	Note    *string  `json:"note"`
	Version string   `json:"version"`
}

func goalPath(name string) string { return "/goals/" + url.PathEscape(name) }

// Goals reads every goal, and answers the body it came in too.
func (c *Client) Goals(ctx context.Context) (json.RawMessage, Goals, error) {
	var answer Goals
	raw, err := c.Get(ctx, "/goals", nil, &answer)
	return raw, answer, err
}

// Goal reads one goal with its readings, adding a row for each of amounts.
func (c *Client) Goal(ctx context.Context, name string, amounts []float64) (json.RawMessage, GoalReadings, error) {
	query := url.Values{}
	for _, amount := range amounts {
		query.Add("amount", strconv.FormatFloat(amount, 'g', -1, 64))
	}
	var answer GoalReadings
	raw, err := c.Get(ctx, goalPath(name), query, &answer)
	return raw, answer, err
}

// HeldGoal is the goal named name, or found false where none is set.
func (c *Client) HeldGoal(ctx context.Context, name string) (goal Goal, found bool, err error) {
	_, answer, err := c.Goal(ctx, name, nil)
	var refused *Refused
	if errors.As(err, &refused) && refused.Status == http.StatusNotFound {
		return Goal{}, false, nil
	}
	return answer.Goal, err == nil, err
}

// SetGoal replaces a goal's settings whole, built on version, which is ""
// for a goal not yet set. The service refuses a version another write moved
// past with 409, and settings it cannot hold with 422.
func (c *Client) SetGoal(
	ctx context.Context, name string, settings map[string]json.RawMessage, version string,
) (json.RawMessage, GoalWritten, error) {
	var raw json.RawMessage
	if err := c.Put(ctx, goalPath(name), map[string]any{"settings": settings, "version": version}, &raw); err != nil {
		return nil, GoalWritten{}, err
	}
	var answer GoalWritten
	err := c.decode(ctx, http.MethodPut, Prefix+goalPath(name), raw, &answer)
	return raw, answer, err
}

// EndGoal ends a goal now, built on version. Sent again after it landed, it
// finds the goal ended and changes nothing.
func (c *Client) EndGoal(ctx context.Context, name, reason, version string) (json.RawMessage, GoalWritten, error) {
	var raw json.RawMessage
	path := goalPath(name) + "/end"
	if err := c.Post(ctx, path, map[string]any{"reason": reason, "version": version}, true, &raw); err != nil {
		return nil, GoalWritten{}, err
	}
	var answer GoalWritten
	err := c.decode(ctx, http.MethodPost, Prefix+path, raw, &answer)
	return raw, answer, err
}

// GoalPeriods reads each closed period that waits for review.
func (c *Client) GoalPeriods(ctx context.Context) (json.RawMessage, GoalPeriods, error) {
	var answer GoalPeriods
	raw, err := c.Get(ctx, "/goals/periods", nil, &answer)
	return raw, answer, err
}

// AnswerPeriod answers the review of a goal's period from startsOn. The
// service refuses with 409 an answer to a period already answered, or turned
// renewed_unreviewed. Sent again after it landed, the same answer changes nothing.
func (c *Client) AnswerPeriod(ctx context.Context, name, startsOn string, answer PeriodAnswer) (json.RawMessage, PeriodAnswered, error) {
	var raw json.RawMessage
	path := goalPath(name) + "/periods/" + url.PathEscape(startsOn)
	if err := c.Post(ctx, path, answer, true, &raw); err != nil {
		return nil, PeriodAnswered{}, err
	}
	var answered PeriodAnswered
	err := c.decode(ctx, http.MethodPost, Prefix+path, raw, &answered)
	return raw, answered, err
}

// GoalHistory reads every change to each goal and its periods, or to the goal
// named goal where it is not "".
func (c *Client) GoalHistory(ctx context.Context, goal string) (json.RawMessage, GoalHistory, error) {
	query := url.Values{}
	if goal != "" {
		query.Set("goal", goal)
	}
	var answer GoalHistory
	raw, err := c.Get(ctx, "/goals/history", query, &answer)
	return raw, answer, err
}
