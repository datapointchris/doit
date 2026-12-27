package service

import (
	"context"
	"encoding/json"
	"net/http"
	"net/url"
)

// PursuitRecord is one pursuit as the service keeps it, as
// schemas/pursuit-records.schema.json describes it. A write of it names Version.
type PursuitRecord struct {
	Name string `json:"name"`
	// Settings are the pursuit's fields, each under its name in the register,
	// each value as the service sent it. A heading's groups and items keep
	// their order, which a decode into a Go map would sort.
	Settings  map[string]json.RawMessage `json:"settings"`
	Version   string                     `json:"version"`
	EditedBy  *string                    `json:"edited_by"`
	ValidFrom string                     `json:"valid_from"`
}

// PursuitRecords is the `records` of GET /pursuits, each pursuit in its written order.
type PursuitRecords struct {
	Records []PursuitRecord `json:"records"`
}

// PursuitWritten is what a create or a set of one pursuit answers.
type PursuitWritten struct {
	Record PursuitRecord `json:"record"`
	// Changed is false where the service already held what was sent.
	Changed bool `json:"changed"`
}

// PursuitDeleted is what a delete of one pursuit answers.
type PursuitDeleted struct {
	Name string `json:"name"`
	// Changed is false where no pursuit had the name.
	Changed bool `json:"changed"`
}

func pursuitPath(name string) string { return "/pursuits/" + url.PathEscape(name) }

// PursuitRecords reads every pursuit as the service keeps it.
func (c *Client) PursuitRecords(ctx context.Context) (PursuitRecords, error) {
	var answer PursuitRecords
	_, err := c.Get(ctx, "/pursuits", nil, &answer)
	return answer, err
}

// CreatePursuit adds a pursuit at the end of the register. The service refuses
// one whose name a pursuit already has with 409, and settings the register
// cannot hold with 422. Sent again after it landed, it changes nothing.
func (c *Client) CreatePursuit(ctx context.Context, name string, settings map[string]json.RawMessage) (json.RawMessage, PursuitWritten, error) {
	var raw json.RawMessage
	if err := c.Post(ctx, "/pursuits", map[string]any{"name": name, "settings": settings}, true, &raw); err != nil {
		return nil, PursuitWritten{}, err
	}
	var answer PursuitWritten
	err := c.decode(ctx, http.MethodPost, Prefix+"/pursuits", raw, &answer)
	return raw, answer, err
}

// SetPursuit replaces a pursuit's settings whole, built on version. The
// service refuses a version that another write moved past with 409.
func (c *Client) SetPursuit(
	ctx context.Context, name string, settings map[string]json.RawMessage, version string,
) (json.RawMessage, PursuitWritten, error) {
	var raw json.RawMessage
	if err := c.Put(ctx, pursuitPath(name), map[string]any{"settings": settings, "version": version}, &raw); err != nil {
		return nil, PursuitWritten{}, err
	}
	var answer PursuitWritten
	err := c.decode(ctx, http.MethodPut, Prefix+pursuitPath(name), raw, &answer)
	return raw, answer, err
}

// DeletePursuit removes a pursuit, built on version. Its history and its
// journal stay. The service refuses a delete the register would not hold,
// such as of a pursuit a cycle names, with 422.
func (c *Client) DeletePursuit(ctx context.Context, name, version string) (json.RawMessage, PursuitDeleted, error) {
	var raw json.RawMessage
	path := pursuitPath(name) + "?" + url.Values{"version": {version}}.Encode()
	if err := c.Delete(ctx, path, &raw); err != nil {
		return nil, PursuitDeleted{}, err
	}
	var answer PursuitDeleted
	err := c.decode(ctx, http.MethodDelete, Prefix+pursuitPath(name), raw, &answer)
	return raw, answer, err
}
