package login

import (
	"os"
	"path/filepath"
	"testing"

	"github.com/datapointchris/goclilogin"
)

// A desk with no keyring keeps its login in token.json under $XDG_STATE_HOME/doit,
// so a Config naming another directory logs that desk out.
func TestALoginHeldInDoitsStateDirectoryIsTheOneRequestsUse(t *testing.T) {
	state := t.TempDir()
	t.Setenv("XDG_STATE_HOME", state)
	if err := os.Mkdir(filepath.Join(state, "doit"), 0o700); err != nil {
		t.Fatal(err)
	}
	// With no expiry the token stays live, so asking for it reaches no issuer.
	held := `{"doit-cli-testbox": {"access_token": "held-access", "token_type": "Bearer"}}`
	if err := os.WriteFile(filepath.Join(state, "doit", "token.json"), []byte(held), 0o600); err != nil {
		t.Fatal(err)
	}

	deployment := goclilogin.Deployment{ClientID: goclilogin.Setting{Value: "doit-cli-testbox"}}
	source, err := TokenSource(t.Context(), deployment, goclilogin.NewTestTokenStore(Config(deployment)))
	if err != nil {
		t.Fatal(err)
	}
	token, err := source.Token()
	if err != nil {
		t.Fatal(err)
	}
	if token.AccessToken != "held-access" {
		t.Errorf("got the token %q; want held-access, the one in doit's state directory", token.AccessToken)
	}
}
