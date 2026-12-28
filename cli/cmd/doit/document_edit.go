package main

import (
	"context"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strings"

	udiff "github.com/aymanbagabas/go-udiff"
	"github.com/datapointchris/gotermboard"
	"github.com/datapointchris/gotermstyle"
	"github.com/spf13/cobra"

	"github.com/datapointchris/doit/cli/internal/deskfiles"
	"github.com/datapointchris/doit/cli/internal/service"
)

// editedText is one text the service keeps whole, as an edit round-trips it
// through the editor: a document, or a scenario.
type editedText struct {
	// name is the text in each message, such as review or scenario shelf.
	name string
	// file is the stem of the file the editor opens, and of the edit kept on this desk.
	file string
	// again is the command that edits it again, which a kept edit's message names.
	again string
	// load reads the text and its version, or the text to start from where
	// none is saved, and whether one is saved.
	load func(ctx context.Context) (service.Document, bool, error)
	// save sends the text, built on the version loaded.
	save func(ctx context.Context, text, version string) error
}

// documentText is the service's document called name, started from its template where none is written yet.
func documentText(client *service.Client, name string) editedText {
	return editedText{
		name:  name,
		file:  name,
		again: fmt.Sprintf("doit %s edit", name),
		load:  func(ctx context.Context) (service.Document, bool, error) { return loadDocument(ctx, client, name) },
		save: func(ctx context.Context, text, version string) error {
			_, err := client.SaveDocument(ctx, name, text, version)
			return err
		},
	}
}

// editText edits one text the service keeps in the editor. It sends a save
// only once the editor wrote the file and exited 0. The save names the
// version the edit loaded. The service validates the whole text and writes
// nothing it refuses. A refusal names the first fault and reopens the edit
// with the text as it was left. A save on a version that another save moved
// past keeps the edit, shows it beside the text now held, and asks which to
// start from. A save that fails any other way keeps the text on this desk,
// beside the version it loaded. The next edit starts from it while the
// service still holds that version, and otherwise asks which text to start
// from. A kept edit goes once a save lands, or where it holds the text the
// service holds. It reports whether the text now stands.
func editText(cmd *cobra.Command, edited editedText) (bool, error) {
	ctx, out, errOut := cmd.Context(), cmd.OutOrStdout(), cmd.ErrOrStderr()
	name := edited.name
	held, stored, err := edited.load(ctx)
	if err != nil {
		return false, err
	}
	kept := keptEditOf(edited.file)
	text := held.Text
	if keptText, loaded, found := kept.read(); found {
		if loaded != nil && *loaded == held.Version {
			text = keptText
			_, _ = fmt.Fprintln(errOut, yellow(errOut, fmt.Sprintf("%s: starting from the edit kept at %s, which was never saved.", name, kept.text)))
		} else if text, err = startingText(out, errOut, edited, kept, keptText, loaded, held); err != nil {
			return false, err
		}
	}
	folder, err := os.MkdirTemp("", "doit-")
	if err != nil {
		return false, err
	}
	defer func() { _ = os.RemoveAll(folder) }()
	editing := filepath.Join(folder, edited.file+".yml")
	for {
		if err := os.WriteFile(editing, []byte(text), 0o600); err != nil {
			return false, err
		}
		handed, err := os.Stat(editing)
		if err != nil {
			return false, err
		}
		if err := openInEditor(ctx, editing); err != nil {
			if _, _, found := kept.read(); found {
				return false, fmt.Errorf("%w, so %s was not saved, and the kept edit stays at %s", err, name, kept.text)
			}
			return false, fmt.Errorf("%w, so %s was not saved", err, name)
		}
		returned, err := os.Stat(editing)
		if err != nil {
			return false, err
		}
		saved, err := os.ReadFile(editing)
		if err != nil {
			return false, err
		}
		text = string(saved)
		wrote := !returned.ModTime().Equal(handed.ModTime())
		if !wrote || (text == held.Text && stored) {
			leftUnsaved(out, name, kept, held.Text, wrote)
			return stored, nil
		}
		err = edited.save(ctx, text, held.Version)
		var refused *service.Refused
		switch {
		case err == nil:
			kept.remove()
			_, _ = fmt.Fprintf(out, "%s: saved.\n", name)
			return true, nil
		case errors.As(err, &refused) && refused.Status == http.StatusUnprocessableEntity:
			_, _ = fmt.Fprintln(errOut, yellow(errOut, name+": "+refused.Message))
			if !canAsk() {
				return false, nil
			}
			if answer, err := asked(out, "  Edit again? [Y/n] "); err != nil || strings.EqualFold(answer, "n") || strings.EqualFold(answer, "no") {
				return false, nil
			}
		case errors.As(err, &refused) && refused.Status == http.StatusConflict:
			loaded := held.Version
			if keepErr := kept.write(text, loaded); keepErr != nil {
				return false, fmt.Errorf("%w, and the edit could not be kept at %s: %w", err, kept.text, keepErr)
			}
			_, _ = fmt.Fprintln(errOut, yellow(errOut, name+": "+refused.Message))
			if held, stored, err = edited.load(ctx); err != nil {
				return false, fmt.Errorf("%w, and the edit is kept at %s, where the next `%s` offers it", err, kept.text, edited.again)
			}
			if text, err = startingText(out, errOut, edited, kept, text, &loaded, held); err != nil {
				return false, err
			}
		default:
			if keepErr := kept.write(text, held.Version); keepErr != nil {
				return false, fmt.Errorf("%w, and the edit could not be kept at %s: %w", err, kept.text, keepErr)
			}
			return false, fmt.Errorf("%w, and the edit is kept at %s, where the next `%s` offers it", err, kept.text, edited.again)
		}
	}
}

// leftUnsaved reports an edit that ends with nothing sent: the editor saved
// nothing, or saved the text the service holds. A kept edit that differs from
// that text stays, because no save has landed it.
func leftUnsaved(out io.Writer, name string, kept keptEdit, held string, wrote bool) {
	said := "no change"
	if !wrote {
		said = "the editor saved nothing, so nothing was sent"
	}
	if keptText, _, found := kept.read(); found && keptText != held {
		_, _ = fmt.Fprintf(out, "%s: %s. The kept edit stays at %s.\n", name, said, kept.text)
		return
	}
	kept.remove()
	_, _ = fmt.Fprintf(out, "%s: %s.\n", name, said)
}

// loadDocument reads the document called name, or its template where none is
// saved, and whether one is saved.
func loadDocument(ctx context.Context, client *service.Client, name string) (service.Document, bool, error) {
	held, err := client.Document(ctx, name)
	if err == nil {
		return held, true, nil
	}
	var refused *service.Refused
	if !errors.As(err, &refused) || refused.Status != http.StatusNotFound {
		return service.Document{}, false, err
	}
	held, err = client.DocumentTemplate(ctx, name)
	return held, false, err
}

// keptEdit is an edit kept on this desk after its save failed: its text, and
// beside it the version of the document that the edit loaded.
type keptEdit struct{ text, version string }

func keptEditOf(file string) keptEdit {
	dir := deskfiles.StateDir()
	return keptEdit{text: filepath.Join(dir, file+"-unsaved.yml"), version: filepath.Join(dir, file+"-unsaved.version")}
}

// read is the kept text and the version it loaded, which is nil where none is
// kept beside it. found is false where no edit is kept.
func (k keptEdit) read() (text string, loaded *string, found bool) {
	saved, err := os.ReadFile(k.text)
	if err != nil {
		return "", nil, false
	}
	version, err := os.ReadFile(k.version)
	if err != nil {
		return string(saved), nil, true
	}
	named := strings.TrimSpace(string(version))
	return string(saved), &named, true
}

// write keeps text as built on the version loaded. The old version goes
// first, so a write cut short leaves text with no version, which the next edit
// asks about.
func (k keptEdit) write(text, loaded string) error {
	if err := os.Remove(k.version); err != nil && !errors.Is(err, os.ErrNotExist) {
		return err
	}
	if err := deskfiles.Replace(k.text, []byte(text)); err != nil {
		return err
	}
	return deskfiles.Replace(k.version, []byte(loaded+"\n"))
}

func (k keptEdit) remove() {
	_ = os.Remove(k.text)
	_ = os.Remove(k.version)
}

// startingText shows a kept edit beside the text the service holds, as a diff,
// and asks which one the edit starts from. loaded is nil where no version file
// sits beside the kept text.
func startingText(out, errOut io.Writer, edited editedText, kept keptEdit, keptText string, loaded *string, held service.Document) (string, error) {
	name := edited.name
	if keptText == held.Text {
		return held.Text, nil
	}
	built := "names no version it was built on"
	if loaded != nil {
		built = "was built on " + versionNamed(*loaded)
	}
	_, _ = fmt.Fprintln(errOut, yellow(errOut, fmt.Sprintf("%s: the edit kept at %s %s, and the service holds %s.", name, kept.text, built, versionNamed(held.Version))))
	_, _ = fmt.Fprint(out, paintedDiff(out, udiff.Unified("the text the service holds", "the kept edit", held.Text, keptText)))
	if !canAsk() {
		return "", fmt.Errorf("%s: the edit kept at %s may undo a save it never saw, and nobody is here to choose. Run `%s` at a terminal to choose which text to start from", name, kept.text, edited.again)
	}
	_, _ = fmt.Fprintf(out, "  The kept edit stays at %s until a save from either text lands.\n", kept.text)
	for {
		answer, err := asked(out, "  Start from the kept edit or the saved text? [k/s] ")
		if err != nil {
			return "", fmt.Errorf("%s: %w, and the edit stays kept at %s", name, err, kept.text)
		}
		switch strings.ToLower(answer) {
		case "k", "kept":
			return keptText, nil
		case "s", "saved":
			return held.Text, nil
		}
	}
}

func versionNamed(version string) string {
	if version == "" {
		return "no saved version"
	}
	return "version " + version
}

// paintedDiff is a unified diff with each removed line red and each added line
// green, where out renders color.
func paintedDiff(out io.Writer, diff string) string {
	file, _ := out.(*os.File)
	if file == nil {
		return diff
	}
	palette := gotermstyle.PaletteFor(file)
	lines := strings.SplitAfter(diff, "\n")
	for index, line := range lines {
		switch {
		case strings.HasPrefix(line, "@@"):
			lines[index] = palette.Paint(gotermstyle.CodeCyan, strings.TrimSuffix(line, "\n")) + "\n"
		case strings.HasPrefix(line, "-") && !strings.HasPrefix(line, "---"):
			lines[index] = palette.Paint(gotermstyle.CodeRed, strings.TrimSuffix(line, "\n")) + "\n"
		case strings.HasPrefix(line, "+") && !strings.HasPrefix(line, "+++"):
			lines[index] = palette.Paint(gotermstyle.CodeGreen, strings.TrimSuffix(line, "\n")) + "\n"
		}
	}
	return strings.Join(lines, "")
}

// openInEditor opens path in the person's editor, as gotermboard names it:
// $VISUAL, then $EDITOR, then vi. It waits as long as the person edits. An
// editor that exits non-zero or is killed abandons the edit, as git takes a
// commit message, because vi's `:cq` is how a person backs out.
func openInEditor(ctx context.Context, path string) error {
	editor := gotermboard.EditorCommand(ctx, path)
	editor.Stdin, editor.Stdout, editor.Stderr = os.Stdin, os.Stdout, os.Stderr
	if err := editor.Run(); err != nil {
		var exited *exec.ExitError
		if errors.As(err, &exited) {
			return fmt.Errorf("the editor %s ended with %s", editor.Path, exited.ProcessState)
		}
		return fmt.Errorf("could not open the editor %s: %w", editor.Path, err)
	}
	return nil
}

// yellow is text in yellow where out renders color.
func yellow(out any, text string) string {
	file, _ := out.(*os.File)
	if file == nil {
		return text
	}
	return gotermstyle.PaletteFor(file).Paint(gotermstyle.CodeYellow, text)
}
