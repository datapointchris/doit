package desknudge

import (
	"context"
	"encoding/json"
	"os"
	"runtime"
	"strconv"
	"strings"
	"syscall"
	"time"

	"github.com/datapointchris/doit/cli/internal/programs"
)

// onMacOS is whether this desk runs macOS. There the console's owner, AeroSpace
// and the system's own programs answer what Hyprland, logind and the XDG tools
// answer on Linux.
var onMacOS = runtime.GOOS == "darwin"

const (
	// macChimeSound is the system sound that a firing plays.
	macChimeSound = "/System/Library/Sounds/Glass.aiff"
	// macIdleAfter is how long without input reads as an idle desk.
	macIdleAfter = 10 * time.Minute
	// macNoBundleID is what AeroSpace prints for a bare binary's window.
	macNoBundleID = "NULL-APP-BUNDLE-ID"
)

func macFocusedWindowProgram() programs.Program {
	return programs.Program{
		Argv:  []string{"aerospace", "list-windows", "--focused", "--json", "--format", "%{app-bundle-id}%{app-name}%{window-title}"},
		Bound: programBound,
	}
}

// macDisplayAsleepProgram prints 1 while the main display sleeps and 0 while it
// is on, through CoreGraphics' CGDisplayIsAsleep.
func macDisplayAsleepProgram() programs.Program {
	return programs.Program{
		Argv:  []string{"osascript", "-l", "JavaScript", "-e", `ObjC.import("CoreGraphics"); $.CGDisplayIsAsleep($.CGMainDisplayID())`},
		Bound: programBound,
	}
}

func macChimeProgram() programs.Program {
	return programs.Program{Argv: []string{"afplay", macChimeSound}, Bound: programBound}
}

// macNotifyProgram hands the summary and the body to the script as arguments,
// so neither is read as AppleScript.
func macNotifyProgram(summary, body string) programs.Program {
	return programs.Program{
		Argv: []string{
			"osascript", "-e", "on run argv",
			"-e", "display notification (item 2 of argv) with title (item 1 of argv)",
			"-e", "end run", summary, body,
		},
		Bound: programBound,
	}
}

func macIdleTimeProgram() programs.Program {
	return programs.Program{Argv: []string{"ioreg", "-c", "IOHIDSystem", "-d", "4"}, Bound: programBound}
}

// macConsoleIsOurs is whether this user owns /dev/console, which macOS gives to
// whoever is logged in at the screen. Read with no program.
func macConsoleIsOurs() bool {
	info, err := os.Stat("/dev/console")
	if err != nil {
		return false
	}
	owner, ok := info.Sys().(*syscall.Stat_t)
	return ok && strconv.FormatUint(uint64(owner.Uid), 10) == strconv.Itoa(os.Getuid())
}

// macFocusedWindow is the focused window as AeroSpace names it, or why it could
// not be read. Its class is the app's bundle id, or the app's name for a bare
// binary, which has none.
func macFocusedWindow(ctx context.Context) any {
	out, err := macFocusedWindowProgram().Run(ctx)
	if err != nil {
		return failedRead{err.Error()}
	}
	var rows []struct {
		BundleID string `json:"app-bundle-id"`
		App      string `json:"app-name"`
		Title    string `json:"window-title"`
	}
	if err := json.Unmarshal([]byte(out), &rows); err != nil {
		return failedRead{"aerospace list-windows --focused --json printed no list"}
	}
	if len(rows) == 0 {
		return window{}
	}
	class := rows[0].BundleID
	if class == "" || class == macNoBundleID {
		class = rows[0].App
	}
	return window{Class: nonEmpty(class), Title: nonEmpty(rows[0].Title)}
}

// macDisplayAsleep is whether the main display sleeps. A failed read says on.
func macDisplayAsleep(ctx context.Context) bool {
	out, err := macDisplayAsleepProgram().Run(ctx)
	return err == nil && strings.TrimSpace(out) == "1"
}

// macIdle is whether the desk has had no input for macIdleAfter. A failed read
// reads as active.
func macIdle(ctx context.Context) bool {
	out, err := macIdleTimeProgram().Run(ctx)
	if err != nil {
		logger.Warn("could not read the time since the last input, so the panel's parts are read as for a desk in use: " + err.Error())
		return false
	}
	idle, ok := macIdleTime(out)
	if !ok {
		logger.Warn("ioreg printed no HIDIdleTime, so the panel's parts are read as for a desk in use")
		return false
	}
	return idle >= macIdleAfter
}

// macIdleTime is the time since the last input, which ioreg prints as
// HIDIdleTime in nanoseconds.
func macIdleTime(ioreg string) (time.Duration, bool) {
	for line := range strings.SplitSeq(ioreg, "\n") {
		name, value, found := strings.Cut(line, "=")
		if !found || strings.Trim(name, "| ") != `"HIDIdleTime"` {
			continue
		}
		nanoseconds, err := strconv.ParseInt(strings.TrimSpace(value), 10, 64)
		if err != nil {
			return 0, false
		}
		return time.Duration(nanoseconds), true
	}
	return 0, false
}
