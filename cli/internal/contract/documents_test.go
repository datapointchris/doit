//go:build unix

package contract

import (
	"errors"
	"net/http"
	"path/filepath"
	"strings"
	"testing"

	"golang.org/x/oauth2"

	serviceclient "github.com/datapointchris/doit/cli/internal/service"
)

// A save on the version it loaded passes, one on a version another save moved
// past is refused with 409, and one from the version that save left passes.
func TestADocumentSaveNamesTheVersionItLoaded(t *testing.T) {
	if testing.Short() {
		t.Skip("starts the Python service, which the commit hook's -short run leaves to CI")
	}
	root, err := filepath.Abs(filepath.Join("..", "..", ".."))
	if err != nil {
		t.Fatal(err)
	}
	served := startService(t, root)
	client := serviceclient.New(served.url, oauth2.StaticTokenSource(&oauth2.Token{AccessToken: token}), "", "")
	ctx := t.Context()
	stretch := "items:\n  stretch:\n    description: Stretch\n    cadence: 1w\n"

	template, err := client.DocumentTemplate(ctx, "review")
	if err != nil {
		t.Fatal(err)
	}
	if _, err := client.SaveDocument(ctx, "review", stretch, template.Version); err != nil {
		t.Fatalf("the first save, on the template's version, was refused: %v", err)
	}
	loaded, err := client.Document(ctx, "review")
	if err != nil {
		t.Fatal(err)
	}
	other, err := client.SaveDocument(ctx, "review", strings.Replace(stretch, "1w", "2w", 1), loaded.Version)
	if err != nil {
		t.Fatalf("a save on the version it loaded was refused: %v", err)
	}
	_, err = client.SaveDocument(ctx, "review", strings.Replace(stretch, "1w", "3w", 1), loaded.Version)
	var refused *serviceclient.Refused
	if !errors.As(err, &refused) || refused.Status != http.StatusConflict || !strings.Contains(refused.Message, other) {
		t.Fatalf("a save on a version another save moved past answered %v, wanting a 409 naming version %s", err, other)
	}
	if _, err := client.SaveDocument(ctx, "review", strings.Replace(stretch, "1w", "3w", 1), other); err != nil {
		t.Fatalf("a save on the version the other save left was refused: %v", err)
	}

	var answer any
	served.read(t, "/api/v1/documents/review", &answer)
	matches(t, schemasIn(t, filepath.Join(root, "schemas")), "urn:doit:document:v1", "GET /api/v1/documents/review", answer)
}
