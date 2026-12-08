package service

import (
	"context"
	"encoding/json"
	"net/http"
)

// Focus is one focus as the service holds it: where attention goes until a
// last day, and a factor for each pursuit it names. A named pursuit's score
// is multiplied by its factor.
type Focus struct {
	FocusID   string `json:"focus_id"`
	Statement string `json:"statement"`
	// Until is the focus's last day, as YYYY-MM-DD. It counts through that day.
	Until string `json:"until"`
	// Emphasis is each named pursuit's factor. A pursuit not named reads 1.
	Emphasis map[string]float64 `json:"emphasis"`
	SetBy    string             `json:"set_by"`
	SetAt    string             `json:"set_at"`
	// EndedAt is when the focus was ended or replaced, or "" where it never was.
	EndedAt string `json:"ended_at"`
	// EndReason is why it ended, `replaced` where a later set ended it, or "".
	EndReason string `json:"end_reason"`
	// Standing is `in force`, `lapsed` or `ended`, read on the service's today.
	Standing string `json:"standing"`
}

// FocusStanding is GET /focus: the focus in force, or nil, and the focus set
// last, whatever it stands at, or nil where none was ever set.
type FocusStanding struct {
	Current *Focus `json:"in_force"`
	Latest  *Focus `json:"latest"`
}

// FocusSet is PUT /focus: the focus now in force, the one it ended, or nil,
// and whether the set changed anything.
type FocusSet struct {
	Focus Focus  `json:"focus"`
	Ended *Focus `json:"ended"`
	// Changed is false where the focus in force already held what was set.
	Changed bool `json:"changed"`
}

// FocusEnded is POST /focus/end: the focus as it stands once ended.
type FocusEnded struct {
	Focus Focus `json:"focus"`
}

// FocusAsked is the body of PUT /focus.
type FocusAsked struct {
	Statement string             `json:"statement"`
	Until     string             `json:"until"`
	Emphasis  map[string]float64 `json:"emphasis"`
}

// FocusStanding reads the focus in force and the latest one set, and answers
// the body it came in too.
func (c *Client) FocusStanding(ctx context.Context) (json.RawMessage, FocusStanding, error) {
	var answer FocusStanding
	raw, err := c.Get(ctx, "/focus", nil, &answer)
	return raw, answer, err
}

// Focuses reads every focus, the latest set first, and answers the body it came in too.
func (c *Client) Focuses(ctx context.Context) (json.RawMessage, []Focus, error) {
	var answer []Focus
	raw, err := c.Get(ctx, "/focus/history", nil, &answer)
	return raw, answer, err
}

// SetFocus sets a focus from now, ending the one in force as replaced. Sent
// again, it finds the focus in force already holds it and changes nothing.
func (c *Client) SetFocus(ctx context.Context, asked FocusAsked) (json.RawMessage, FocusSet, error) {
	var raw json.RawMessage
	if err := c.Put(ctx, "/focus", asked, &raw); err != nil {
		return nil, FocusSet{}, err
	}
	var answer FocusSet
	if err := c.decode(ctx, http.MethodPut, Prefix+"/focus", raw, &answer); err != nil {
		return raw, FocusSet{}, err
	}
	return raw, answer, nil
}

// EndFocus ends the focus in force now, with why. Sent again after it landed,
// it is refused, because no focus is then in force.
func (c *Client) EndFocus(ctx context.Context, reason string) (json.RawMessage, FocusEnded, error) {
	var raw json.RawMessage
	if err := c.Post(ctx, "/focus/end", map[string]string{"reason": reason}, false, &raw); err != nil {
		return nil, FocusEnded{}, err
	}
	var answer FocusEnded
	if err := c.decode(ctx, http.MethodPost, Prefix+"/focus/end", raw, &answer); err != nil {
		return raw, FocusEnded{}, err
	}
	return raw, answer, nil
}
