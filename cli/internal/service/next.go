package service

import (
	"context"
	"encoding/json"
	"net/url"
)

// Next is GET /next: the draw standing for this window, or a fresh one, with
// each row its screens print. The service orders and prices every row, so the
// screens only lay them out.
type Next struct {
	DrawID string `json:"draw_id"`
	// OfferRows are the offered rows in the draw's order, then each other
	// active pursuit and pile, owed first.
	OfferRows []OfferRow `json:"offer_rows"`
	// ExplainRows are every active pursuit and pile, owed first.
	ExplainRows []ExplainRow `json:"explain_rows"`
	// DrawSize is how many rows a draw fills, owed rows aside.
	DrawSize int `json:"draw_size"`
	// Context is today's events and near countdowns, one line each.
	Context []string `json:"context"`
	// ContextError is why the events could not be read, or null.
	ContextError string `json:"context_error"`
	// HoursWithClaude is the warehouse's daily hours spent building with
	// Claude, or nil where the read failed. Nothing ranks by them.
	HoursWithClaude *HoursWithClaude `json:"hours_with_claude"`
	// HoursWithClaudeError is why the hours could not be read, or null.
	HoursWithClaudeError string `json:"hours_with_claude_error"`
	// Pursuits is the register, which the names cache lists.
	Pursuits map[string]RegisterEntry `json:"pursuits"`
	// Focus is the focus in force, whose emphasis the scores ran on, or nil.
	Focus *Focus `json:"focus"`
}

// HoursWithClaude is the part of GET /next's hours_with_claude that `doit next`
// prints. schemas/hours-with-claude.schema.json describes all of it.
type HoursWithClaude struct {
	// MeanHoursPerDayOverLast7Days counts a day with no hours as 0.
	MeanHoursPerDayOverLast7Days float64 `json:"mean_hours_per_day_over_last_7_days"`
	// TodayHours is today's so far, as of the warehouse's last hourly build.
	TodayHours float64 `json:"today_hours"`
}

// OfferRow is one pursuit's row on `doit next`, each cell as it prints.
type OfferRow struct {
	Name    string `json:"name"`
	Offered bool   `json:"offered"`
	// DelayCost is the pursuit's declared delay cost, or "" where it is 1.
	DelayCost string `json:"delay_cost"`
	// Emphasis is the focus's factor on the pursuit, or "" where it is 1.
	Emphasis string `json:"emphasis"`
	// Score is days overdue × delay cost × emphasis on an owed row, or "".
	Score string `json:"score"`
	// Weight is answered empty for a doit released before the score. Nothing here reads it.
	Weight string `json:"weight,omitempty"`
	Goal   string `json:"goal"`
	Tally  string `json:"tally"`
	Due    string `json:"due"`
	// Late is a pursuit past its due date by a day or more.
	Late bool `json:"late"`
	// Choices are what an offered pursuit could be, a line each.
	Choices []string `json:"choices"`
	// Failed is a resolve that failed or matched nothing, which its choice says.
	// On a pile, it is a pile that no read has reached.
	Failed bool `json:"failed"`
	// Kind is "pile" on a pile's row, which counts rows waiting in an app. A pursuit's row carries none.
	Kind string `json:"kind,omitempty"`
	// Command is what a pile's row offers to run to work it down. A pursuit's row carries none.
	Command string `json:"command,omitempty"`
}

// ExplainRow is one pursuit's row on `doit next --explain`, each cell as it prints.
type ExplainRow struct {
	Name    string `json:"name"`
	Offered bool   `json:"offered"`
	Skipped bool   `json:"skipped"`
	// DelayCost, Emphasis and Score read as on OfferRow.
	DelayCost string `json:"delay_cost"`
	Emphasis  string `json:"emphasis"`
	Score     string `json:"score"`
	Goal      string `json:"goal"`
	Last      string `json:"last"`
	Due       string `json:"due"`
	// Weight and Pick are answered for a doit released before the score. Nothing here reads them.
	Weight string `json:"weight,omitempty"`
	Pick   string `json:"pick,omitempty"`
	// Reason is the register's reason for the pursuit, or "".
	Reason string `json:"reason"`
}

// RegisterEntry is one pursuit as the register declares it, as far as the names cache reads it.
type RegisterEntry struct {
	Description any `json:"description,omitempty"`
}

// Next reads the draw. machine is the desk it is offered to, and reroll asks
// for a fresh draw though one stands. It answers the body it came in too.
func (c *Client) Next(ctx context.Context, machine string, reroll bool) (json.RawMessage, Next, error) {
	var answer Next
	raw, err := c.Get(ctx, "/next", nextQuery(machine, reroll), &answer)
	return raw, answer, err
}

// nextQuery is the query GET /next takes.
func nextQuery(machine string, reroll bool) url.Values {
	query := url.Values{"machine": {machine}}
	if reroll {
		query.Set("reroll", "true")
	}
	return query
}
