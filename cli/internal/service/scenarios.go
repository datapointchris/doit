package service

import (
	"context"
	"encoding/json"
	"net/http"
	"net/url"
)

// ScenarioListed is one saved scenario as GET /scenarios lists it.
type ScenarioListed struct {
	Name string `json:"name"`
	// Note is nil where the scenario states none, or its text does not read against the register.
	Note      *string  `json:"note"`
	WeekHours *float64 `json:"week_hours"`
	Goals     []string `json:"goals"`
	EditedBy  string   `json:"edited_by"`
	ValidFrom string   `json:"valid_from"`
	Version   string   `json:"version"`
}

// Scenarios is GET /scenarios, newest edit first. schemas/scenario-list.schema.json describes it.
type Scenarios struct {
	Scenarios []ScenarioListed `json:"scenarios"`
	// NoScenariosText names what to run where none is saved.
	NoScenariosText *string `json:"no_scenarios_text"`
	// FromGoalsText is the goals in force and the tracked week as a scenario's text.
	FromGoalsText string `json:"from_goals_text"`
}

// ScenarioGoal is one goal of a scenario read every way. Its figures are nil
// where no amount derives, and Failed says why.
type ScenarioGoal struct {
	Goal          string   `json:"goal"`
	Statement     string   `json:"statement"`
	MeasureWords  string   `json:"measure_words"`
	Pursuit       *string  `json:"pursuit"`
	Unit          string   `json:"unit"`
	Target        *float64 `json:"target"`
	StartsOn      string   `json:"starts_on"`
	EndsOn        *string  `json:"ends_on"`
	AmountDerived bool     `json:"amount_derived"`
	AsksText      *string  `json:"asks_text"`
	// Cells are the goal a year, a month, a week and a day, as the compare prints them.
	Cells      []string `json:"cells"`
	FinishText string   `json:"finish_text"`
	HoursAWeek *float64 `json:"hours_a_week"`
	HoursBasis *string  `json:"hours_basis"`
	Failed     *string  `json:"failed"`
	// TowardFailed is why what is done toward the goal's target failed to read, so its months carry no done.
	TowardFailed *string `json:"toward_failed"`
}

// ScenarioMonth is one month of a scenario's five years.
type ScenarioMonth struct {
	Month      string              `json:"month"`
	HoursAWeek float64             `json:"hours_a_week"`
	Goals      []ScenarioMonthGoal `json:"goals"`
}

// ScenarioMonthGoal is what one goal asks in a month, and what is done toward
// it by the month's end. DoneByEnd and TargetMet are nil where what is done
// toward its target failed to read.
type ScenarioMonthGoal struct {
	Goal      string   `json:"goal"`
	Asks      float64  `json:"asks"`
	DoneByEnd *float64 `json:"done_by_end"`
	TargetMet *bool    `json:"target_met"`
}

// Adoption is what adopting a scenario writes, as its plan's lines print it.
// An adoption names PlanVersion, so what is written is what was shown.
type Adoption struct {
	PlanVersion string `json:"plan_version"`
	// Refused is why an adoption would write nothing, or nil where it would land.
	Refused        *string  `json:"refused"`
	ChangesNothing bool     `json:"changes_nothing"`
	Lines          []string `json:"lines"`
	// LineKinds says what each of Lines does, at the same place: adds, changes,
	// ends, keeps or week. A service older than the field answers none, and the
	// plan then prints with no line marked.
	LineKinds []string `json:"line_kinds,omitempty"`
}

// Scenario is GET /scenarios/{name}. schemas/scenario.schema.json describes it.
// Where its text does not read against the register, ReadFailed says why, and Goals, Months and
// Adoption are empty.
type Scenario struct {
	Name       string             `json:"name"`
	Version    string             `json:"version"`
	EditedBy   string             `json:"edited_by"`
	ValidFrom  string             `json:"valid_from"`
	Text       string             `json:"text"`
	ReadFailed *string            `json:"read_failed"`
	Note       *string            `json:"note"`
	WeekHours  *float64           `json:"week_hours"`
	Taken      map[string]float64 `json:"taken"`
	Goals      []ScenarioGoal     `json:"goals"`
	Months     []ScenarioMonth    `json:"months"`
	Adoption   *Adoption          `json:"adoption"`
}

// ScenarioVersion is one saved version of a scenario, or its delete.
type ScenarioVersion struct {
	Text      string  `json:"text"`
	Version   string  `json:"version"`
	DeletedAt *string `json:"deleted_at"`
	EditedBy  string  `json:"edited_by"`
	ValidFrom string  `json:"valid_from"`
	ValidTo   *string `json:"valid_to"`
}

// ScenarioHistory is GET /scenarios/{name}/history, oldest first.
type ScenarioHistory struct {
	Name     string            `json:"name"`
	Versions []ScenarioVersion `json:"versions"`
}

// ScenarioColumn is one scenario of a compare, with its fit in force.
type ScenarioColumn struct {
	Name string      `json:"name"`
	Note *string     `json:"note"`
	Fit  ScenarioFit `json:"fit"`
}

// ScenarioFit is the week's fit with a scenario in force.
type ScenarioFit struct {
	SummaryText string `json:"summary_text"`
}

// ScenarioCompareRow is one printed row of a compare: one cell for each scenario.
type ScenarioCompareRow struct {
	Group string   `json:"group"`
	Label string   `json:"label"`
	Cells []string `json:"cells"`
	Note  *string  `json:"note"`
}

// ScenarioCompare is GET /scenarios/compare. schemas/scenario-compare.schema.json describes it.
type ScenarioCompare struct {
	Scenarios []ScenarioColumn     `json:"scenarios"`
	Rows      []ScenarioCompareRow `json:"rows"`
}

// ScenarioRecord is a scenario as a write answers it. Version is "" once it is deleted.
type ScenarioRecord struct {
	Name      string `json:"name"`
	Version   string `json:"version"`
	EditedBy  string `json:"edited_by"`
	ValidFrom string `json:"valid_from"`
}

// ScenarioSaved is what a save or a delete of a scenario answers.
type ScenarioSaved struct {
	Scenario ScenarioRecord `json:"scenario"`
	Changed  bool           `json:"changed"`
}

// ScenarioAdopted is what an adoption answers: the plan it wrote, or found already in force.
type ScenarioAdopted struct {
	Scenario string   `json:"scenario"`
	Adoption Adoption `json:"adoption"`
	Changed  bool     `json:"changed"`
}

func scenarioPath(name string) string { return "/scenarios/" + url.PathEscape(name) }

// Scenarios reads every saved scenario.
func (c *Client) Scenarios(ctx context.Context) (json.RawMessage, Scenarios, error) {
	var answer Scenarios
	raw, err := c.Get(ctx, "/scenarios", nil, &answer)
	return raw, answer, err
}

// Scenario reads one scenario: its text, each goal read, its months, and what adopting it writes.
func (c *Client) Scenario(ctx context.Context, name string) (json.RawMessage, Scenario, error) {
	var answer Scenario
	raw, err := c.Get(ctx, scenarioPath(name), nil, &answer)
	return raw, answer, err
}

// ScenarioHistory reads every saved version of one scenario.
func (c *Client) ScenarioHistory(ctx context.Context, name string) (json.RawMessage, ScenarioHistory, error) {
	var answer ScenarioHistory
	raw, err := c.Get(ctx, scenarioPath(name)+"/history", nil, &answer)
	return raw, answer, err
}

// CompareScenarios reads the scenarios named side by side, in that order.
func (c *Client) CompareScenarios(ctx context.Context, names []string) (json.RawMessage, ScenarioCompare, error) {
	var answer ScenarioCompare
	raw, err := c.Get(ctx, "/scenarios/compare", url.Values{"scenario": names}, &answer)
	return raw, answer, err
}

// SaveScenario saves a scenario's whole text, built on version, which is ""
// for one not saved. The service refuses a version another write moved past
// with 409, and text it cannot read with 422.
func (c *Client) SaveScenario(ctx context.Context, name, text, version string) (json.RawMessage, ScenarioSaved, error) {
	var raw json.RawMessage
	if err := c.Put(ctx, scenarioPath(name), map[string]string{"text": text, "version": version}, &raw); err != nil {
		return nil, ScenarioSaved{}, err
	}
	var answer ScenarioSaved
	err := c.decode(ctx, http.MethodPut, Prefix+scenarioPath(name), raw, &answer)
	return raw, answer, err
}

// DeleteScenario takes a scenario off the list, built on version. Its history keeps every version.
func (c *Client) DeleteScenario(ctx context.Context, name, version string) (json.RawMessage, ScenarioSaved, error) {
	var raw json.RawMessage
	path := scenarioPath(name) + "?" + url.Values{"version": {version}}.Encode()
	if err := c.Delete(ctx, path, &raw); err != nil {
		return nil, ScenarioSaved{}, err
	}
	var answer ScenarioSaved
	err := c.decode(ctx, http.MethodDelete, Prefix+scenarioPath(name), raw, &answer)
	return raw, answer, err
}

// AdoptScenario puts a scenario in force in one write, naming the version and
// the plan version of the read it was shown. The service refuses with 409 a
// plan it would refuse, or one that moved since. Sent again after it landed,
// it finds the plan in force and changes nothing.
func (c *Client) AdoptScenario(ctx context.Context, name, version, planVersion string) (json.RawMessage, ScenarioAdopted, error) {
	var raw json.RawMessage
	path := scenarioPath(name) + "/adopt"
	if err := c.Post(ctx, path, map[string]string{"version": version, "plan_version": planVersion}, true, &raw); err != nil {
		return nil, ScenarioAdopted{}, err
	}
	var answer ScenarioAdopted
	err := c.decode(ctx, http.MethodPost, Prefix+path, raw, &answer)
	return raw, answer, err
}
