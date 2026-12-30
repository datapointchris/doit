# doit — development context

## What this is

The layer that decides what to attend to and drives it. It stewards no records of its own — the
per-domain CLIs do that — so a change that has `doit` deciding a domain rule belongs in the CLI
that owns the domain, not here.

doit covers what a person does themselves, and that includes the person's own review of the fleet.
The `learn-the-fleet` heading offers that review one item a day. The review register keeps
`align-obsession-with-fleet`. Slate and fleet track the engineering work that agents do,
so no pursuit or daily list carries it. When a fleet job files inbox rows, doit sees them as the
inbox pile, never as a register item.

The cards, the Labs and the tool registry live in the terminal-library repo, and howto reads and
shows them. doit reads nothing from either. The `command` of a practice entry or a heading item is text in its document. doit shows that text and
never runs it.

## `doit` is the Go binary, and runs every command line

`cli/cmd/doit` builds `doit`, which runs every command line itself, bare `doit`, `doit --help` and
`doit tui` among them. `doit tui` draws the boards in `cli/internal/tui`, one per tab, in process.
The Python in `src/doit` is the rules that the service runs, and holds no command.

- **The cobra tree is the one list of verbs.**
  `TestEveryCommandTheRepoPrintsIsInTheCommandTree` in `cli/cmd/doit` walks each `doit` command
  that the README and the Python source print through the cobra tree.
- **A Tab runs `doit __complete`, and starts no other program and asks no service.** The zsh script
  is cobra's, printed by `doit shell completion zsh`. A pursuit's name after `pursuits log` or `skip`
  is read from `next-names.txt` by `completePursuitNames` in `cli/cmd/doit/pursuits.go`. goclikit
  starts no self-update check on a Tab. `shell` carries goclikit's `StartsNoUpdateCheck` mark,
  because a shell's startup runs it.

- **`cli/internal/login` holds the login's identifiers for the product `doit`**: the config file,
  the keychain service `doit-cli`, and `$XDG_STATE_HOME/doit` for the fallback token file and the
  refresh lock. Each desk's login lives under them, so changing any one logs every desk out.
- **`cli/internal/deskfiles` writes `next-names.txt` in `$XDG_CACHE_HOME/doit/`, which a Tab reads
  without asking the service.** It holds one `name<TAB>description` line per pursuit, sorted by
  name. Each command that fetches the pursuits rewrites it. `doit __complete` reads it on each Tab
  after `pursuits log` or `pursuits skip`. The contract test fails where the reader looks at
  another path.
- **`cli/internal/service` is the Go client of the service.** A route's call is a method that names
  the path and the Go type of its answer. Each field that type declares without `omitempty` is one
  the verb needs, and an answer lacking it is refused with the service's version, never drawn empty.
  The service codes a request its release does not take: `unknown_field` or `unknown_route`. The
  client prints both versions for either code, and treats neither as a mistake in what was typed.
- **The `cli/` release stream** builds `doit_<version>_<os>_<arch>.tar.gz` for each platform in
  `cli-build`'s matrix, with `checksums.txt`. `doit update` installs from it, and so does a
  machine's own package manager.

## What will look like a bug and is not

**Keep the dashboard's duplicate of due-ness.** It imports nothing from the cadence module and
mirrors the `overdue` field the review register emits. Backends own due-ness and speak `--json`,
and that contract is what lets the dashboard need no dependencies.

**Keep the journal's record of each pursuit's pace, though the register declares it.** The register
says only what is asked from now on. Standing counts back to the zero point, so a pace read off the
register alone reprices every past day whenever it is edited, and bills a pause in full the day it
ends. A build writes a `pace` record wherever the register disagrees with the newest one, and
`asked_since` prices each span at the pace recorded over it.

**Keep evidence as a list of dates, never a count of rows, and age none of them out.** Row counts
do not compare across apps: a habits backend answers with hundreds and a books backend with one. A
date either carries evidence or does not, whichever app was asked. Standing counts back to a
pursuit's zero point, so a date dropped is a payment the balance no longer sees, and the pursuit
reads as owing it forever.

**Answer a document save of the text already held with 200, whatever version it names.** The client
retries a `PUT` whose answer was lost, and the retry names the version from before its own save. A
409 there would refuse a save that landed. Two writers who saved the same text lost nothing. A
document's version is a hash of its text rather than its `valid_from`, because two saves in one
millisecond, or on a test's fixed clock, share a `valid_from`. The tracked week's version is a hash
of its values for the same reason, and a set of the values already held answers 200 the same way.

**Keep the pursuits text rendered from the records, with each entry's comments in its `notes`.**
Each pursuit, pile and cycle is a record that `doit pursuits create`, `set` and `delete` write
alone. `/documents/pursuits` renders every record as one text, and parses a save back into them.
PyYAML keeps no comments, so `doit/pursuits_text.py` reads them from the scanner's tokens. It writes
each comment block into the notes of the entry it sits above. A save that leaves a comment with no
entry to hold it is refused, rather than dropping words the person typed. The text's version is a
hash of every record and the tracked week, so a save is refused where any of them changed since
the load. Every record write passes through `documents.write_register`, so a refusal that every
write must meet goes there.

**Keep the `forecast:` block out of every record, and refuse a save that carries one.** The
tracked week holds the forecast's day. A register saved before the tracked week still held the
block in its text, and `documents_history` keeps that text. `pursuits.refuse_forecast_block`
refuses the block at a save. The refusal names the block's lines and the tracked week's budget. It
offers the block's value to set only where the tracked week states none, because a set since the
block left the records may have moved the day past it. A text holding the block, such as an edit
kept on a desk from before the register became records, is refused until the block is gone.

**Keep a `habits_inside` row whose pursuit left the register.** A pursuits save may rename or remove
a pursuit that a tracked-week row names, and nothing moves the row. The set carries a held row
unrefused, and the read names it in `habits_inside_missing_pursuit`, so the habit counts on its
own. Refusing the row would block every later set over a row the person never typed. Refusing the
pursuits save would tie each register edit to the tracked week. The focus reads a missing pursuit
the same way, at a factor of 1.

**Keep the desk nudge's clock blind to input.** A short absence comes every few minutes at a desk,
so a clock that pauses or resets on one rarely reaches its interval, and the nudge never fires.
Only a nudge ending restarts it. An idle hint may gate a background read, never the count.

**Do not reconcile `doit today` and the due list on a timed pursuit.** `doit today` counts every
minute the pace asked before today and nothing paid. The due list calls a pursuit owed only once it
is a whole checkoff behind, and a timed pursuit's checkoff is a week. So work can read hours behind
there while `doit next` still says `due in 3d`. One says how far behind, the other when it comes
due. Converting a counted checkoff into minutes, or either unit into points, would let the two be
summed. Both conversions were weighed and rejected, because a checkoff has no length and a point is
a quantity nobody declared.

**Join the `upcoming` lane and no other.** Two adapters build a lane named `upcoming`, because a
person's dates and planned trips live in two apps and read as one timeline.
`dashboard.upcoming_joined` joins them, and each source fails on its own: it costs its rows and adds
its reason. A merge of every same-named lane was rejected, because it changes what a lane name means
for every other source. Feedback stays the opposite way: one lane per app, never combined, so three
apps draw three lanes.

**Run every desk nudge pick inside the watch.** The panel's view lives in this desk's cache, a pick
takes the desk nudge's state lock, and a pick runs `life habits complete` and a pursuit's `on_log`,
none of which the service runs. `doit desk-nudge panel pick` hands the key to the watch over its
socket rather than running the pick itself. A second runner of picks would be a second owner of the
state file and of every completion rule.

**Never run a started tick again after the watch restarts.** `life habits tick` carries no key, so
a second run records a second set. A tick that the watch stopped inside is recorded uncertain, and
the person ticks again where it did not land. A started habit, log or review does run again,
because life's re-read, the journal entry's id and the review's day each stop a second record.

**Keep `doit tui`'s now tab reading the desk nudge panel with the code of `panel show` and `panel
pick`.** `tui.DeskPanel` in `cli/internal/tui/now_tab.go` calls `Desk.Show` and `Paths.AskPick`,
as those two commands do. The tab draws the `rows` that the panel document carries, the rows that
`panel show` prints, and the watch writes them, so no reader holds the rule that lists them. The
board parses no key and lists no kind. Where it needs another fact about a row, the row carries it,
as `group`, `minutes`, `suggested` and `untick_key` do. Only the panel has this reason, so a tab
over the service's data reads the service's API.

**Let the panel page draw the panel document's `view`, not its `rows`.** The page places each part
of the view on a labeled line of its own: the suggestion, the pursuit chips, each pursuit's task
rows, each lane, the habit chips and each checklist habit with its sets. A flat list of rows cannot
carry that. It still parses no key: every key it posts is one the view names, and the watch runs
every pick. How a pick ended is the watch's to say, so the page takes it from the answer to its
`POST /api/picks` and from the panel's `picks`, and never infers it from a row's absence. The
amounts a timed pursuit's log offers are the page's own control, not the terminal's minutes step.

**Keep the desk panel view's version 1 beside version 2.** The watch asks for version 2 by
`schema_version=2` and refuses any other, and so did each watch before it with version 1, which
asked for none. Each desk's watch and page ship in that desk's binary, so a desk that has not
updated reads version 1 until it does. `desk_panel.view` writes either from one set of reads, and
`schemas/desk-panel-view-v1.schema.json` keeps the old shape. Both carry the same key for each
entry, so a pick names one key whichever version listed it.

**Keep the placeholder at `cli/internal/panelpage/dist/index.html`.** `go:embed` needs a file there,
so a checkout with no page build still compiles. `npm run build` in `cli/web` writes over it, and git
then shows it modified, so `git restore -- cli/internal/panelpage/dist/index.html` before a commit.
The release builds the page and fails where the build wrote no script under `dist/assets`.

**Close a goal's periods in the read that comes after their end.** `Views.goal_rows` closes them
before it answers any goal or period, so every goal read and write reads through it. So a period
has no row until a read after it ends. A scheduled close would be a second writer of the table,
and a job to keep running. Two reads at once write one row, through `INSERT OR IGNORE` on the
period's key. `today`, `next` and the dashboard close with `freeze=False`, which writes each ended
period and reads no measure, so a slow app never holds them up. The next goal read turns what is
owed. A period whose measure fails to read stays pending, and the read logs `source_failed`.

**Read a closed period's done live until its review.** A mark logged after a period ends counts by
its `occurred_at`, so it lands in the period it happened in. The review's answer freezes `done`.
So does the next period closing first, which turns the waiting one `renewed_unreviewed`. Nothing
left undone carries into the next period, which opens at the amount in force. `goals.waiting`
names the one period of a goal that waits, its newest pending one, and every reader of what waits
asks it. An end freezes each pending period, and one whose measure fails to read freezes with a
null `done` and the reason in `note`. A gone habit would otherwise leave a goal nobody can end.

**Read a long-run row's done and total from the app's own count, and its years and pace from the
measure's dates.** learning counts each track's done items itself, so a learning row can read 20
done while its years, dated by the completions, sum to another figure. A books row counts the owned
books, while a books goal's period counts every book finished. Each count is its app's, so
`doit/long_run.py` derives neither from the other. A goal whose app keeps no whole set reads toward
its own target, and one with neither reads as a rate, per the decision against an invented total.
A row's ask divides that row's own rest over the goal's periods left. So the ask on a whole set's
row never counts from the goal's first day, as the goal's own period does. A slate record starts
where slate's burn-up first counts a completed issue in it, so doit keeps no rule of its own for it.

**Refuse a delete or a rename of a pursuit that a goal still reads.**
`documents.refuse_dropping_a_paced_pursuit` runs in `write_register`, which every record write and
every text save passes. So a rename typed in `doit pursuits edit` meets it too. A goal reads its
pursuit while it paces it, and while it counts the pursuit and a period has not frozen. Without the
refusal, the goal would price a pursuit that no longer exists. The same check refuses adding or
removing a counted pursuit's `weekly_minutes`, because the goal counts in the unit it was set in.
It also refuses a pause, or a term ending before the goal does, on a pursuit a goal paces. The
goal's period asks in place of the pursuit's own pace, so either would hide a pursuit the period
still asks of. `goals.pace_conflict` names each one, and `doit goals set` asks it too, with a cycle
in force beside them. A register write is refused only where it brings a conflict the register
did not already hold, so an edit elsewhere in the register never meets it.

**Read a scenario's goals as a read checks them, and adopt them as a set checks them.** A save, a
show, a compare and `doit fit --scenario` pass each goal through `goals.checked` with
`starts_any_period`, which takes a first period that has passed. So a scenario saved last year still
reads, and an edit of its note still saves. An adoption checks without it, as `doit goals set`
does, and the show's `adoption.refused` carries that refusal before anyone adopts. An adoption
names the `plan_version` its prompt showed, a hash of what it writes and of the versions it read.
So an amount derived from a target, which moves as books are finished, refuses a stale prompt
rather than writing what nobody saw. `goals.set_refusal` holds every refusal a set meets once its
settings are prepared. `doit goals set`, the adoption's plan and its write each ask it. The plan
and the write ask it beside the goals as the whole adoption leaves them, from
`scenarios.adopted_beside`, so the order of the writes never refuses what the plan allowed. A plan
whose goal failed to read is refused and never reads as `changes_nothing`, so an outage cannot
pass for a scenario already in force.

**Write no pace record while a goal covers a pursuit, and write nothing when the goal ends.**
`goals.stretches` reads each stretch a goal paced a pursuit over from the goal's versions in
`goals_history`. So a set that moves the goal to another pursuit leaves each past stretch where it
was, with no journal record of its own. `goals.pursuit_pacing` hands `build_state` the stretch
running now and each pursuit's latest goal end. `pursuits.zero_point_after_goals` puts the
pursuit's zero point no earlier than that end, and `build_state` and `drift_rows` both read it. So
a goal's end forgives what was owed before the goal, with no reset written. A reset after the end
still wins. The first build after a goal ends writes the register's pace, taking effect at the end.
So a pace edited while the goal ran is never billed over the goal's span or the hours before that
build.

## The service runs no command, and the CLI's own code starts the processes below

A pursuit's `view` is printed for the reader to run, and nothing starts it. Everything else doit
learns from another program arrives over HTTP through the wrappers below.

The Go binary starts these:

- **The editor**, by `openInEditor` in `cli/cmd/doit/document_edit.go`, for every `edit` verb, with
  no bound, because it waits as long as the person edits. gotermboard's `EditorCommand` names it:
  `$VISUAL`, then `$EDITOR`, then `vi`, split on whitespace.
- **A pursuit's `on_log`**, by `pursuits.Log` in `cli/internal/pursuits/log.go`, at
  `doit pursuits log`, stopped after 30 seconds by `OnLogBound`. It runs after the log's check has
  named the item and before the log is posted, so the journal records how it ended. It asks first
  unless `--yes` is passed. Where nobody can answer, the log is refused with exit 2 before anything
  is written, unless `--yes` or `--no-write` is passed.
- **The browser**, through goclilogin's `OpenBrowser`, which runs pkg/browser's `xdg-open` or `open`,
  at `doit auth login`.
- **`webviewrs -n doit-panel -t "doit panel" --dark --close-on-blur <url>`**, by `panelWindowArgv` in
  `cli/cmd/doit/desk_nudge.go`, at `doit desk-nudge panel open`, which replaces the process with it.
- **The desk nudge's programs**, each an argv built by a function in
  `cli/internal/desknudge/programs.go`:
  - `claude-sessions --json`, by `claudeSessionsProgram`, at each firing, answer and pick.
  - `hyprctl instances -j`, then `hyprctl -i <instance> activewindow -j`, at the same moments. A
    unit started at login never has `HYPRLAND_INSTANCE_SIGNATURE`, so the instance is always named.
  - `hyprctl -i <instance> monitors -j`, as a nudge turns ready.
  - `canberra-gtk-play --id <chimeSound> --volume <chimeVolumeDB>`, by `chimeProgram`, once as a
    nudge turns ready, unless every display is off. A firing opens nothing else.
  - `notify-send -a doit`, by `notifyProgram`, for a passing notice after an answer or a pick,
    and through `Notify` where `panel open` finds no watch to answer it.
  - `loginctl show-session auto -p IdleHint --value`, by `idleHintProgram`, before each timed read
    of the desk panel view. It never moves the clock.
  - On macOS, the functions in `cli/internal/desknudge/macos_desk.go` build five argvs in place of
    the `hyprctl`, `canberra-gtk-play`, `notify-send` and `loginctl` ones, at the same moments:
    - `aerospace list-windows --focused --json --format <fields>`, by `macFocusedWindowProgram`.
    - `osascript -l JavaScript -e <CGDisplayIsAsleep of the main display>`, by
      `macDisplayAsleepProgram`.
    - `afplay <macChimeSound>`, by `macChimeProgram`.
    - `osascript` running `display notification`, by `macNotifyProgram`. The summary and the body
      arrive as the script's arguments, so neither is read as AppleScript.
    - `ioreg -c IOHIDSystem -d 4`, by `macIdleTimeProgram`. Its `HIDIdleTime` is the time since
      the last input.
  - `life habits complete <id> --date <day>`, by `habitProgram`, at a pick on a habit, on the desk's
    day when it was picked. The argv is built from the habit's id in code, never read from the
    panel's cache.
  - `life habits completed --since <day> --until <day> --json`, by `habitsCompletedProgram`, as a
    pick on a habit commits, because life accepts a second completion of a habit already done.
  - `life habits tick <item> --date <day>` and `untick`, by `tickProgram` and `untickProgram`, at a
    pick on a checklist item.
  - A pursuit's `on_log`, by `pursuits.OnLogProgram`, at a pick on that pursuit, unasked, because
    the pick is the asking. The template is split into words before the item's fields fill it, so
    no field can add an argument.

  Each program's bound is declared beside its argv, in `programs.go`, `macos_desk.go` or, for `on_log`, in
  `cli/internal/pursuits/on_log.go`. Each runs outside the state file's lock.
  `TestEachProgramTheWatchStartsHasItsArgvAndBound` is the table of every argv and bound.

The libraries start processes of their own. goclilogin runs a login's configured `token_command`.
goselfupdate runs `$GITHUB_TOKEN_COMMAND`, which defaults to `gh auth token`, for
`doit update` and its daily notice where neither `$GITHUB_TOKEN` nor `$GH_TOKEN` is set.

## Documents and records are the service's, and a machine keeps its login, its caches and its desk nudge

- **Documents** — the review register and the sources. The service stores each as its text, so
  comments and layout survive, and `editText` in `cli/cmd/doit/document_edit.go` round-trips each
  text the service keeps whole through the editor: a document, the pursuits text and a scenario.
  `doit pursuits edit` round-trips the pursuits as the text their records render. Never in the repo: it is personal, and the repo is public.
  A save names the version it loaded, and an edit kept on a desk keeps that version beside it in
  `$XDG_STATE_HOME/doit/<name>-unsaved.version`.
- **The tracked week** — one versioned row in `tracked_week`, which `doit tracked-week set` and
  `PUT /api/v1/tracked-week` replace whole. The forecast takes its day through
  `forecast.daily_budget`: where `hours` is stated, those hours less each fit row that names no
  pursuit, else `budget_minutes`.
  `doit/tracked_week.py` holds the rules for its values, and `doit/fit.py` prices the week.
- **Pursuit records** — one row for each pursuit, pile and cycle, in `pursuits`, `piles` and
  `pursuit_cycles`, each with its `notes`, the login that last wrote it and its place in the
  written order. `schemas/pursuit-records.schema.json` describes each field, and its descriptions
  are the help `doit pursuits create --help` prints.
- **Goals and their periods** — one row for each goal in `goals`, its settings as JSON, and one row
  for each closed period in `goal_periods`. `doit goals set` and `end` write a goal. A period's
  review answer writes the period and the goal in one transaction. `doit/goals.py` holds the rules,
  and `doit/measures.py` names each measure and the read that counts it.
  `schemas/goal-records.schema.json` describes each setting, and its descriptions are the help
  `doit goals set --help` prints.
- **Scenarios** — one row for each scenario in `scenarios`, its text kept as typed, comments and
  all, and its version a hash of the text. A delete sets `deleted_at`, so `scenarios_history` keeps
  every version. `doit/scenarios.py` reads the text, projects it and builds what adopting it writes.
  No projection is kept, because every read prices it again from the text.
- **Records** — the journal, review completions, offered counts, forecast readings and the desk
  nudge's answers, in the service's store. A Go verb reaches them only through `cli/internal/service`.
  Each change to them ships to the warehouse as it commits, except in the tables
  `store.NOT_SHIPPED` names. A program outside doit reads them there, from
  `silver.doit_journal_events`, `silver.doit_review_completions`,
  `silver.doit_forecast_readings` and `gold.doit_journal_entries`.
- **A machine's own** — `$XDG_CONFIG_HOME/doit/config.toml` names the service, its issuer and the
  machine's client. `$XDG_CACHE_HOME/doit/` holds what the shell reads with no request,
  each file rewritten by the command that fetches it, and the desk nudge panel's rows, which the
  watch rewrites and `panel show` reads. `$XDG_STATE_HOME/doit/tui-display.json` keeps the tab
  and display that `doit tui` was left on. `doit config show` prints each of these with
  where it came from, and a value doit newly resolves gets a row there.
- **Held logs** — `$XDG_STATE_HOME/doit/held-logs/` keeps each pursuit log from just before its
  post until the service answers it, one file per entry, named by its id. Where the answer is lost,
  the next `doit pursuits log` or pursuit pick sends it again under its id. The service then stores
  it once, and on_log never runs twice. `HeldLogs` in `cli/internal/pursuits/held.go` is the store.
- **The desk nudge's clock** — the time a desk counts is a fact of that desk, so `$XDG_STATE_HOME/doit/`
  holds the nudge's state file and its record file, which a log shipper reads. Only its answers
  go to the service, so the interval follows the login to any desk. The watch serves its picks on
  `doit/watch.sock` in the runtime directory, in a 0700 directory. `runtimeDir` in
  `cli/internal/desknudge/files.go` says which directory that is where `$XDG_RUNTIME_DIR` is unset.
  The watch also serves the panel page on `127.0.0.1`, at a port it picks at each start. The page's
  cookie is bought with a one-use code that only the socket's `POST /page-codes` mints, so a process
  that cannot open the socket reaches no route.
- **The desk nudge's schemas** — `schemas/desk-nudge-status.schema.json`,
  `desk-nudge-record.schema.json` and `desk-nudge-panel.schema.json` are the source of each shape,
  edited by hand. `TestEachDocumentTheWatchWritesMatchesItsSchemaFile` validates what the Go watch
  writes against them.

## Which sources are asked is configuration, and how each is read is code

`doit` must not know which sources a person asks, so turning one on is an edit to the sources
document, never a release. How a source is read is an adapter: an HTTP read in
`readers.declared_reads` and a builder passed to `sources.register_adapter`, joined by the adapter's
name. The read and the model it returns are one contract, and a copy of either in the
sources document is one no sweep of the code finds when the app changes.

The service runs no command, so a source declared by `command` alone, printing the lane document,
is shown as failed rather than read. An app with no adapter needs a release before doit can ask it.
A source that is not configured is silent, and one that is configured and fails shows its error. A
lane is never silently dropped — a dashboard that quietly omits a lane reads as "nothing
outstanding", which is the worst available failure.

## The service runs the root package's view code, never a copy

`api/` is a uv workspace member and depends on the root package through the workspace. Each method of
`doit_api.computed_views.Views` calls the root package's view function, handing in what it read
from the store, and the CLI renders what the route answers. A rule therefore lives in one module,
and nothing computes it twice. A change that has `api/` compute a balance, a due date or a lane
itself is the drift this arrangement exists to prevent: add a seam to the view module instead, one
that takes its data rather than reading it.

So the root package holds the rules and writes each view's rows, and never holds a command or a
client of the service. A rule refuses a bad argument with a `ValueError`, and `computed_views`
turns it into `BadRequest`. `window` owns the span grammar and its refusal, `window.Refused`, so
every field that takes a span or a window is refused in that module's words.

`cli/internal/contract` runs this commit's Go doit against this commit's service, started from
`api/tests/serve_on_a_temporary_store.py` on a temporary store. A shape changed on one side and not
the other fails there. `api/tests/` pins what the service answers on its own.

Every external effect the service has goes through one wrapper:

- **The store** is `doit_api.store.Store`, the only module that writes SQL beside the Alembic
  revisions in `api/src/doit_api/migrations/versions/`, which make the schema.
- **An app** is read through `doit_api.readers.apps.App.get`, GitHub through
  `readers.github.GitHub.call`, ClickHouse through `readers.clickhouse.rows_of`. A list the app
  answers in pages is read through `App.pages`, which follows each `Link` rel="next" to the last.
- **An app's write** goes through `App.post`. The service names the person's login in its body, so
  the app records the decision as theirs and keeps the record.
- **The warehouse** is reached through `doit_api.warehouse_relay.WarehouseRelay`. It ships each row
  of the store's `warehouse_outbox` as a `doit.resource_changed` OTLP log record. Each change to a
  shipped table writes its outbox row in the transaction that made it, through the SQL function
  `ship_row`. It keys and cuts every row, a snapshot's too, by the table's row in
  `warehouse_shipped_tables`. `store.ship_each_table` writes those rows and each table's trigger at
  the end of every `doit-api-migrate` run. So a new table ships unless `NOT_SHIPPED` names it with
  its reason. A run that applied a migration puts every
  shipped row in the outbox again, because a migration may change rows without a trigger seeing it.
  The relay runs only where `DOIT_API_WAREHOUSE_LOGS_URL` names the collector.
  OpenTelemetry's own endpoint variables never start it. A desk session inherits those, so a
  scratch store would ship its fixtures. Elsewhere the outbox keeps every change, and the service
  logs `warehouse_relay_off` at start.
  `schemas/store-change-record.schema.json` is the source of the record's shape. When a migration
  changes a shipped table's columns, the same commit changes that file.
  `test_store_change_schema.py` fails where the two differ.
- **A failed read** raises `ReadFailed`, and `readers.declared_reads` logs it at error as
  `source_failed` with the source's name. An alert is filed on that line, so keep its name and its
  `source` field. **A failed write** raises `WriteFailed`, and `computed_views.refusal_of` maps it
  to the route's status.

Shapes that look wrong and are not:

- **The image's build context is the repository root**, with `api/Dockerfile.dockerignore`
  admitting only the root package and `api/`. A context of `api/` cannot reach the view code.
- **The page's image builds from the repository root too**, with `web/Dockerfile.dockerignore`
  admitting only `web/` and `schemas/*.schema.json`. `web/src/records/field-help.ts` imports the
  record schemas at build, so each field's help on the page is its schema description, with no
  copy in `web/` to keep equal. A context of `web/` cannot reach `schemas/`. The release builds
  the image from the root with `file: web/Dockerfile`. It tags the image by the last commit
  touching `web/` or `schemas/`.
- **`deploy/` names the images `doit-api` and `doit-web` with a digest of zeros.**
  `release/pin-manifests` sets each real image and digest in the copy the release pushes, and
  builds that copy. It refuses a copy that still holds a zero digest. `validate.yml`'s
  `kubernetes-manifests` hook builds and lints each path in the committed `deploy/`: `app/` and
  `migrate/`. The zero digest is what lets kube-linter accept that base.
- **`deploy/` holds two paths, and the cluster applies `migrate/` before `app/`.** One apply of
  both would start the API beside the Job rather than after it, and the API refuses a store whose
  newest revision is not its release's head.
- **The first revision copies pybrowserlogin's `postgresstore.SCHEMA` rather than importing
  it.** A revision a store has run never changes, so a library release that moves its tables earns
  a new revision. `PostgresStore` probes its tables at construction, so every login test fails
  until one is added. `NOT_SHIPPED` names the login tables from the library's own `SCHEMA`, so a
  table that a release adds never ships. pybrowserlogin writes those tables on connections from
  `Store.driver_connection`, outside the writer lock, because they ship nothing. A store refuses to
  open where its revision is not the release's head. So backing the page's login out keeps the
  login tables in the revision and in `NOT_SHIPPED`, rather than reverting the change that added
  them.
- **Every write takes the writer lock: a thread lock, then the advisory lock `0x646F6974` for the
  transaction.** So outbox `seq` values commit in the order they were taken, and `forget_shipped`
  never drops a row the relay has not shipped. `doit-api-migrate` takes the same lock.
- **Times and JSON are `text`, not `timestamptz` or `jsonb`.** A time a record states keeps the
  offset it was written with, because the local day an entry landed on is part of what it says. A
  time the store stamps is ISO 8601 UTC with its `Z`. It stays text too, because every view
  function and every shipped row compares it as the string SQLite wrote. `jsonb` would reorder a
  document's keys, and `settings_text` keeps the written order, because a heading tries its groups
  in that order. A JSON column checks `IS JSON`, and a day column checks its `YYYY-MM-DD` pattern.
- **The app role holds only SELECT on each `_history` table and on `warehouse_shipped_tables`, and
  SELECT and DELETE on `warehouse_outbox`.** The trigger functions that write them are `SECURITY
  DEFINER`, owned by `doit`, so a compromised service cannot rewrite its own history. homelab's
  converge grants all four of SELECT, INSERT, UPDATE and DELETE only on a table where the app role
  holds none. So the revision keeps SELECT, and the converge leaves the narrowing in place.
- **Each record table keeps a `stored_order` that no shipped row carries.** Postgres keeps no
  rowid, and an UPDATE moves a row in the heap, so a read in written order orders by this identity.
- **The first revision refuses a database whose text does not sort by byte.** The reads order text
  as Python compares the same strings. `LC_COLLATE` `C` passes, and so does musl's `en_US.utf8`,
  which sorts by byte too. glibc's `en_US.utf8` is refused.
- **Each revision's `downgrade` raises.** A rollback is a new release.
- **The store keeps an `imports` table nothing writes.** It is the only record of what each desk's
  files added when they moved onto the service.
- **The store holds no `pursuits` row in `documents`.** An earlier release turned the register's
  text into records, and `documents_history` keeps every text the row held. Each write that changes
  the text the records render adds that text to `pursuits_text_versions`, and that move added the
  first. `/documents/pursuits/versions` answers the held texts, then those.
- **The record tables' history triggers fire only on `settings` or `edited_by`.** A tie in delay
  cost is broken by the written order, so each record keeps its `position`. A reorder moves only
  positions, and is no new version of any record.
- **The first revision writes the history table and triggers of `goal_periods` by hand.** Its
  loop over the versioned tables builds them for a table keyed by one column, and a period is keyed
  by its goal and its first day. Every reader of `store.VERSIONED` keys on one column too, so `goal_periods`
  stays out of it. `Store.goal_period_history` reads its history, and `/goals/history` answers it.
- **No goal takes the name of a fixed route under `/api/v1/goals`, such as `history`.** The set
  route reads the words from its router's own routes, in `fixed_goal_routes`, and hands them to
  `goals.checked`. So a new route there is refused as a goal's name with no other edit. A scenario's
  name meets `fixed_scenario_routes` the same way, so none is named `compare`.
- **`readers/projects.py` picks the focus project itself.** projects serves its items and which
  are blocked, and its CLI picks the focus in `projects next`. The module copies that rule, so a
  change to it in projects is made here too.
- **`readers/fleet.py` refuses an answer whose rows do not number `waits_on_person`.** Each fleet
  release older than the `rows=waits-on-person` filter ignores it and answers no rows. Counted as
  given, that answer reads as an empty inbox, so the pile reads as clear while its rows wait.
- **The ingestion pile asks `GET /review` itself rather than sharing the lane's read.** The
  lane reads through the sources document, and the pile reads beside the evidence. Both pass the
  answer through `dashboard.checked_review`, so the pile never counts an answer that the lane
  refuses.
- **A pile never joins `state['active']`.** Every reader of `active` prices a pace, logs, drifts
  or forecasts, and a pile does none of those. `pursuits.ordered_rows` is the one list that holds
  both, and only the order and the rows read it.
- **The desk-check lane reads every record the table keeps.** Each machine and check's newest
  outcome stands, with no time window, so a failure stays until a later pass. A window would drop
  a failure from a machine that went quiet before it was fixed.

## Generated config — never hand-edit

`.pre-commit-config.yaml`, `.github/workflows/validate.yml`, `.editorconfig`, `.markdownlint.yaml`
and the `pyproject.toml` keys listed under `[tool.forge] managed` are generated from this repo's
declared toolchain components. Regenerate with `forge repos apply precommit -F doit` and
`forge repos apply ci -F doit` — `forge dies` is the library and carries no `run` verb; a
reconcile verb takes the die name. Anything edited outside a `# > custom:` marker is overwritten
on the next sync.
