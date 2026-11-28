package tui

import (
	"testing"
	"time"

	tea "charm.land/bubbletea/v2"
	"github.com/datapointchris/gotermboard/floortest"
	"github.com/datapointchris/gotermstyle"

	"github.com/datapointchris/doit/cli/internal/desknudge"
)

// doit tui's own program, on a panel listing today's rows with every read landed, keeps the keys
// every board shares. The check runs enter's pick, and the panel answers read's pick with its
// minutes, as the desk's panel does.
func TestTheTUIMeetsTheFloor(t *testing.T) {
	t.Setenv("XDG_STATE_HOME", t.TempDir())
	fake := &fakePanel{today: desknudge.Panel{Step: "today", Rows: []desknudge.Row{
		{Key: ref("pursuit:read"), Kind: "pursuit", Text: "read · A Neutral Book", Group: ref("pursuits"), Suggested: true},
		{Key: ref("habit:17"), Kind: "habit", Text: "Stretch", Group: ref("habits")},
		{Key: ref("tick:1"), Kind: "tick", Text: "Exercise · Squat · 2 of 5 sets", Group: ref("habits"), UntickKey: ref("untick:1")},
	}}, picks: map[string]desknudge.Panel{"pursuit:read": minutesStep(45, 50, 40)}}
	program, err := Program(Inputs{Panel: fake}, gotermstyle.NewPalette(false), "")
	if err != nil {
		t.Fatal(err)
	}
	program.Update(tea.WindowSizeMsg{Width: onceFallbackWidth, Height: onceFallbackHeight})
	settle(program, program.Init())
	floortest.Check(t, program, floortest.Has{List: true})
}

// settle runs cmd and what the messages it yields start, a few rounds deep, feeding each message
// to model. Every read here is local, so a command still waiting after 200ms is a clock or a
// watch, and is dropped.
func settle(model tea.Model, cmd tea.Cmd) {
	pending := []tea.Cmd{cmd}
	for range 4 {
		var msgs []tea.Msg
		for len(pending) > 0 {
			results := make(chan tea.Msg, len(pending))
			for _, c := range pending {
				if c == nil {
					results <- nil
					continue
				}
				go func() { results <- c() }()
			}
			waiting, deadline := len(pending), time.After(200*time.Millisecond)
			pending = nil
		collect:
			for range waiting {
				select {
				case msg := <-results:
					if batch, ok := msg.(tea.BatchMsg); ok {
						pending = append(pending, batch...)
					} else if msg != nil {
						msgs = append(msgs, msg)
					}
				case <-deadline:
					break collect
				}
			}
		}
		if len(msgs) == 0 {
			return
		}
		for _, msg := range msgs {
			_, next := model.Update(msg)
			pending = append(pending, next)
		}
	}
}
