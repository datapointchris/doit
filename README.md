# doit

What to do now, and everything that decides it.

Every other personal CLI here stewards records. life holds tasks, habits, books, events,
countdowns and recipes. The content library holds the articles list. projects holds projects,
learning holds tracks, meso holds workouts, and nomad holds trips. doit is the one that consumes
them and points somewhere: what is outstanding, what to do next, what is due to revisit and what to
practice.

doit owns no domain record. Which book is next, which habit is due and when a task is late are
answered by the CLI that owns the domain, and doit lays the answer out. A change that has doit
deciding a domain rule belongs in that CLI instead.

doit covers what a person does themselves. Engineering work that agents do belongs in the tracker
those agents read, and no pursuit or daily list carries it.

## Install

`doit` is one Go binary, and runs every command line.

```bash
# doit, from the newest cli/vX.Y.Z release, into a directory on PATH
os=$(uname -s | tr '[:upper:]' '[:lower:]')                  # linux or darwin
arch=$(uname -m | sed 's/x86_64/amd64/; s/aarch64/arm64/')   # amd64 or arm64
tag=$(gh release list --repo datapointchris/doit --limit 30 --json tagName \
  --jq '[.[].tagName | select(startswith("cli/"))][0]')
gh release download "$tag" --repo datapointchris/doit --pattern "doit_*_${os}_${arch}.tar.gz" --output - |
  tar -xz -C ~/.local/bin doit

doit --version        # the installed release
doit update --check   # whether a newer release exists
```

Each `cli/` release carries one `doit_<version>_<os>_<arch>.tar.gz` for each platform it builds,
with `doit` at the archive's root, and `checksums.txt`.

`doit update` replaces the Go binary with its newest release, checked against the release's
checksums. It refuses a local build, which carries no release version to compare. The Go binary
checks for a newer release at most once a day, and names one it finds in a line on stderr.

## Starting from scratch

The pursuits, the registers and every record live in doit's service, described under
[The service](#the-service--one-store-and-every-view-computed-behind-it). A machine logs in to it
once, and every command after that reads and writes there.

```bash
doit auth login https://doit.example.com   # once per machine: names the service and logs you in
doit config show             # what this machine resolved, and where each value came from

doit sources example         # an annotated sources document, printed, writing nothing
doit sources edit            # the sources in your editor, starting from that example where none are written
doit sources list            # every configured source, and whether the service's read of it answers
doit dashboard               # every lane, each ordered by the app that owns it

doit pursuits create walk --cadence 1d   # add a pursuit; its --help says what each field means
doit pursuits set walk --paused          # change one field of it, keeping the rest
doit pursuits edit           # every pursuit, pile and cycle as one text in your editor
doit pursuits list           # each pursuit, its delay cost, its goal, when it is due
doit next                    # everything owed by score, then the rest of the screen by when each comes due
doit pursuits log            # record one; whatever you leave out is asked for

doit review edit             # the review register in your editor, starting from a one-item template
doit review due              # what is due to revisit, most overdue first

eval "$(doit shell completion zsh)"   # in .zshrc: completion for the verbs and your pursuit names

doit today                   # every record at once: what the day still owes, and what it has had
doit happened --since 7d     # what every record says happened over the week, and who did it
```

Each pursuit, pile and cycle is a record of its own, and the review register and the sources are
documents. `doit pursuits edit` opens every record as one text, and its save writes each record the
text changed. A comment typed above an entry is kept as that entry's `notes`, and the next edit
shows it there again. Each `edit` opens what the service holds, or an example where nothing is
written yet. It
sends a save only once the editor has written the file and exited 0. So quitting without writing,
or backing out with vi's `:cq`, sends nothing. The
service validates the whole text and stores nothing it refuses. A refusal names the first fault and
reopens the editor on the text as you left it, so one typo never costs the edit. A save that fails
any other way keeps the text in `$XDG_STATE_HOME/doit/<name>-unsaved.yml`, beside
`<name>-unsaved.version`, the version of the document it was built on. The next `edit` starts from
it while the service still holds that version. Where another save has moved the document since,
or no version is kept beside the text, `edit` shows the kept edit as a diff against the text held
and asks which to start from. A save refused because another save landed while you edited asks
the same, at once. The kept edit stays until a save from either text lands. doit never rewrites a
document itself, so your comments and layout survive.

## The grammar

The noun comes first and the verb last: `doit review due`, `doit forecast run`. The draw sits at the
root as `next`, because it is what you type most. Logging and skipping a pursuit are
`doit pursuits log` and `doit pursuits skip`, beside the file that holds the pursuits. The other
single-verb reads sit at the root beside `next`, and `doit --help` lists them.

Bare `doit` opens `doit tui` where stdin and stdout are both terminals, and prints its help anywhere
else. Bare `doit pursuits` lists the pursuits, as `doit pursuits list` does, because that list is
what the namespace is nearly always opened for. Every other node prints its help when given no
arguments, so the tree can be walked one word at a time without a cryptic error. A usage error
exits 2. `--no-input` never prompts, and fails
naming the flag that would have answered.

## Which surface answers which question

| Ask | Surface | Reads |
| --- | --- | --- |
| What should I do now | `next` | the pursuits, the journal, each pursuit's `resolve` and `evidence` reads |
| What is outstanding anywhere | `dashboard` | every `sources:` entry, plus doit's own review register |
| What does today still want, and what has it had | `today` | the same sources, every `completions:` entry but closed issues, the journal, the review completions |
| What happened over a window, and who did it | `happened` | every `completions:` entry, the journal and the evidence cache, the review completions |
| Is each goal getting what it asked for | `pursuits drift` | the journal and how often each pursuit was offered each day |
| Would this register fit in my days | `forecast run`, `forecast trend` | the register and the journal run through the real draw, then each stored forecast against the journal |
| How many hours does my week hold, and what does a forecast take as free | `tracked-week show`, `tracked-week set` | the tracked week, and the fit where it states hours |
| Does what I ask of a week fit in the hours I track | `fit`, `fit --amount <goal>=<n>` | the tracked week, the fleet's hours with Claude in the warehouse, each goal, the pursuits, the journal, and life's current habits |
| What does each goal have left this week, and where did the sittings fall | `week` | each goal in force, its measure's count in its period, and the journal |
| What does each goal ask a period, and when does it meet its target | `goals list`, `goals show`, `goals periods list` | each goal, its closed periods, and the count of its measure |
| What is due to revisit or practice | `review due` | the review register and its completions |
| Where does each item that ingestion holds for me go | `dashboard --lane ingestion-review`, then `ingestion items place` or `drop` | ingestion's review queue, read and decided through the service |
| Which apps does doit ask | `sources list` | the sources, each read once by the service |
| What is this machine set to, and who set it | `config show` | the config file, the environment and the defaults, asking no service |
| How long have I been at the desk | `desk-nudge status` | this desk's clock, asking no service |
| What can I mark done from here | `desk-nudge panel open` to click them done in a window, `desk-nudge panel show`, or `tui` | the rows that the desk nudge's watch last read from `today` and `pursuits`, asking no service |
| What does a document say | `doit <name> edit`, or the page's documents tab | the document |
| What changed between two of a document's versions | the page's documents tab | the document's stored versions |

The service answers every row except those marked asking no service, reading what the row names.

`dashboard`, `today` and `next` are three densities over the same records, not three subjects.
`dashboard` ranks across nothing. `next` ranks across everything, because you declared the
ordering. `today` admits only what a day can finish. `next` and `dashboard` meet in one line under
the lanes, naming the pursuits that are behind.

## `next` — the one ranked list, because you declared the ranking

```bash
doit next                                     # everything owed by score, then the rest by when each comes due
doit next --explain                           # the same draw with every factor behind each score
doit focus set --statement "Finish the work projects" --until 2026-12-31 --emphasis work=1.5
                                              # bring work forward while it is owed, through the year's end
doit focus show                               # the focus in force and each pursuit's emphasis
doit pursuits log read-library --minutes 40   # record a 40-minute sitting of a timed pursuit
doit pursuits log chores --on 2026-07-17      # record a day it was done, after the fact
doit pursuits skip chores --for 2w            # out of the draw until it expires, owing nothing meanwhile
doit pursuits resume chores                   # end that skip early
doit pursuits reset chores                    # move the zero point to now, which forgives what it owed
doit pursuits drift                           # what each goal asked for against what got done
doit forecast run                             # the register run forward through the real order
doit forecast trend                           # what earlier forecasts predicted, against what got logged
doit tracked-week set --budget-minutes 120    # a forecast's day where the week states no hours
doit tracked-week set --hours 84 --taken job=10
                                              # the hours a week you track, and those no goal carries
doit fit                                      # every row that asks hours of the week, against those hours
doit fit --amount read-the-shelf=2            # the same, priced with two books a week, writing nothing
doit fit --scenario shelf-in-five-years       # the same, priced with a saved scenario in force
doit scenarios compare as-2026-went 20-a-year # goal sets side by side, each read over five years
doit scenarios adopt shelf-in-five-years      # put one in force in one write, after a prompt
doit week                                     # what each goal has left in its period, against even pace
```

A pursuit is a strand of life you want to spend attention on. It declares two separate things:
its pace, which is how much of it you want, and its delay cost, which is what falling behind on it
costs against the others. `doit pursuits create --help` says what every field means, and
`schemas/pursuit-records.schema.json` holds the same help beside each field's type.

`doit pursuits log` writes through to the app that owns the item. It offers to run the pursuit's
`on_log` command on this machine, such as completing the task it resolved to. The template is split
into arguments before `{id}`, `{label}`, `{note}`, `{minutes}` and `{pursuit}` are filled in, so a
label holding a space or a quote stays one argument, as the desk nudge's pick runs it. `--yes` runs it
without asking, and `--no-write` logs only. The service records the log and what the command did,
and never runs one itself.

### A pursuit declares its goal, and its delay cost only orders

A pursuit declares at most one pace. `cadence: 3d` asks for one occurrence every three days, in
whole days only, so twice a week is `3d` or `4d`. `weekly_minutes: 240` asks for four hours a week
and makes the pursuit measured in time. `doit pursuits log` asks a timed pursuit how long it took and never
asks a counted one. `weekly_minutes:` is what a week asks for. `doit pursuits log --minutes` is how long one
sitting took. A timed pursuit is paid only by what is logged that way. An app reports which day
something happened and never how long, so the register refuses `evidence` on a pursuit measured in
minutes. While a goal paces a pursuit, the goal's period asks in place of this pace, as the section
on goals below says.

A delay cost never moves a pace. It orders what is owed and nothing else. An owed row's score is
its days overdue, times its delay cost, times the emphasis that the focus in force gives it. That
is cost of delay, as Reinertsen and SAFe's weighted shortest job first weigh work. So whether a
pursuit is getting enough is answered by its own goal alone, whatever the rest of the register
costs and however much else got logged that week.

A delay cost is set by hand, 1 where none is declared, and `reason:` says why it is what it is. It
must be above 0, because a pursuit wanted out of the order is paused. `doit pursuits list` and `doit
next --explain` print it, and `doit pursuits drift --json` carries it. Nothing reads it to adjust
anything. The register refuses `weight:`. Its refusal names `delay_cost` as the field that took its
place.

A pursuit declaring no pace is tracked. It asks for nothing, so it is never due, never offered, and
takes no delay cost. Its logs and its app's evidence are read all the same, so `doit today` lists it as
done and `doit pursuits drift` counts it. That suits something already done plenty of, whose time
you want to see. `doit pursuits log --minutes` records how long a sitting took when given, and nothing asks
for it. A delay cost with no pace is refused, because a forgotten pace leaves exactly that shape.

### A focus brings named pursuits forward until its last day

`doit focus set` records where attention goes until a last day, in your words, with an emphasis
for each pursuit it names. An owed pursuit's score is multiplied by its emphasis, which is 1 for
every pursuit that the focus does not name. A focus counts through its last day and lapses after
it, with every emphasis back at 1.

One focus is in force at a time. Setting one ends the one before it as replaced, and `doit focus
end --reason` ends one early. Every focus stays in the store, so `doit focus list` reads past ones.
The forecast walks with the focus in force, and drops it after its last day. An emphasis never moves a pace, so a focus
changes which owed row comes first and never what any pursuit owes.

### A pile is owed by the rows that wait past its limit

Some work arrives in another app as rows that wait on you. The register's `piles:` block, beside
`pursuits:`, declares each such pile:

```yaml
piles:
  clear-the-inbox:
    adapter: fleet-inbox        # the service read that counts its rows
    limit: 100                  # how many rows may wait before it is owed
    delay_cost: 1.5             # 1 where none is declared
    command: claude /answer-waiting
    description: The fleet inbox's rows that wait on me
```

`fleet-inbox` counts the fleet inbox's rows that wait on a person. `ingestion-review` counts the
items in ingestion's review queue. Each row counts from when it began to wait.

A pile declares no pace. It is owed once more rows wait than its limit allows. Its days over are
its rows over the limit, divided by the rows that arrived each day over the last 28 days. That is
Little's law: the excess, read as days of arrivals. So 394 rows against a limit of 100, with 322
arriving in 28 days, read as about 26 days over. Its row shows those days.

The days over decide whether a pile is owed. They do not order it. Over its limit, its days
overdue are the days since a read last found rows gone from it. Its score is those days times its
delay cost and its emphasis, as a pursuit's is. So working a pile drops it behind the owed
pursuits. It climbs back while nothing leaves it. Ordering by depth would keep a deep pile first,
because rows arrive about as fast as they are answered.

Over its limit with no arrival in 28 days, a pile stays owed and unpriced. It follows the scored
rows with a blank score. Until a read reaches it, a pile stays owed after the scored rows, and its
row shows the read's refusal in red.

The service reads each pile when it refreshes the pursuits' evidence. When a read fails, the pile
keeps its newest reading. Its row then names the failure and the reading's age.

Nothing logs a pile, because its depth is read live. Rows that leave the app lower its depth and
restart its clock.
`doit pursuits skip` and `resume` take a pile, and `log` and `reset` refuse one. Picking a pile in
the desk panel shows its `command` and records nothing. `doit pursuits list` prints each pile
under the pursuits, with its rows against its limit and the age of its reading. The forecast
leaves piles out, because nothing predicts a pile's depth.

### A cycle tightens a pace for a stretch, and lapses by itself

A cycle holds a pursuit that counts occurrences to a tighter pace for a stretch. It lapses by
itself after its `until` date, so nothing has to be put back by hand. Cycles sit in a list beside
`pursuits:`, and the pursuits stay as declared:

```yaml
cycles:
  - name: tidy-up
    until: 2026-09-05
    cadence: {chores: 2d}
```

`cadence` maps each pursuit to its pace for the stretch. It is a floor, so where two running cycles
hold one pursuit, the shorter cadence wins. A cycle sets no target and keeps no count. What matters
for a while is a focus, set with `doit focus set`, rather than a cycle.

### A goal asks an amount each period, and each period closes for review

A goal counts a measure over periods of a whole number of Monday weeks or calendar months, such as
`1w`, `2w` or `1mo`. It asks an amount each period. Where it names a target and an end, the amount derives from them:
what is left of the target, over the periods left. A measure is one of these:

- `pursuit`, the minutes or sittings logged on the pursuit that `--measure-of` names
- `life.habit_completions`, the completions of the habit whose id `--measure-of` names
- `life.books_finished`, every book life marks finished
- `learning.items_done`, the items done in the track `--measure-of` names, or in every track
- `producer.steps_done`, the steps checked in producer's plan
- `slate.records_started`, the initiatives started in the slate pursuit whose number `--measure-of`
  names, each once slate's burn-up of it counts a completed issue
- `warehouse.hours_with_claude_in_repos`, the hours with Claude in the repos that `--measure-of`
  names, comma-separated, such as `budget,investor`. They are the warehouse's typed-session hours,
  so `doit fit` lists the goal inside the fleet row rather than adding its hours again
- `doit.share_done`, the percent of the habits and pursuit goals done. Each current habit asks one
  check a day. Each goal on a pursuit asks its amount, spread evenly over the days of its period.
  Every item's share stops at whole, so extra on one item covers no other. The measure is the mean
  of those shares. The share holds at any span, so its year, month and week all read its amount.
  Its long run averages the weeks instead of summing them. It asks no time of its own in `doit fit`

```sh
doit goals set paint-weekly --statement 'Paint once a week' --measure pursuit \
  --measure-of paint --period 1w --amount 1
doit goals set read-the-shelf --statement 'Read the books I own within five years' \
  --measure life.books_finished --pursuit read --period 1mo --starts-on 2027-01-01 \
  --target 258 --ends-on 2031-12-31 --minutes-per-unit 480
doit goals show read-the-shelf --amount 1.7
```

`doit goals show` reads one goal both ways. Its rows are the rate the last year went, each amount
that `--amount` names, the line through the target, and the amount in force. Each row reads a
year, a month and a week, at 52 weeks and 12 months a year, and says when the target is met:

```text
read-the-shelf · Read the books I own within five years
measure books finished, from life · paces read · 1mo from 2027-01-01

scenario               books a year  a month  a week  258 books by
as the last year went            16      1.3    0.31          2043
1.7 a month                      20      1.7    0.39          2039
258 by 2031-12-31                52      4.3    0.99          2031  ← in force
at an assumed 8h a book, 4.3 a month asks 7h 56m a week
```

`doit goals list` ends on each running goal's long run. Where the measure's app keeps a whole set,
such as the owned books, the plan's steps, the tracks' items or a pursuit's records, the row reads
the app's own done against the app's own total. Where it keeps none, a goal's target is the total,
counted from the goal's first day. A goal with neither shows a rate, one cell for each of the last
13 Monday weeks, because a total nobody set or counted would be made up. Beside the count, a goal
on an app's measure shows every hour logged on the timed pursuit it paces. A pursuit's records show
how many started ones stand in each of slate's states. The block below is the screen replay in
`cli/internal/screens/testdata/goals-long-run.goals.100.txt`, where learning failed to answer:

```text
Long run ───────────────────────────────────────────────────────────────────────────────────────────
  read-the-shelf   ██████░░░░░░░░░░░░░░░░░░░░░░  65 of 330 owned books read · 1h 30m on read
                   read by year  2023 ▂ 4 · 2024 █ 34 · 2025 ▃ 11 · 2026 ▄ 16
                   at 16 a year all 330 are read in 2043; the 265 left by 2031-12-31 ask 53 a year
  album-and-piano  █░░░░░░░░░░░░░░░░░░░░░░░░░░░  6 of 157 plan steps done · 0h on music
                   at 6 a year all 157 are done in 2052; the 151 left by 2031-12-31 ask 30 a year
  learning         failed to read: learning answered 503 to GET /overview: learning is down
  audio-visual     █████████████████░░░░░░░░░░░  3 of 5 records started · 2 active · 1 completed
                   at 3 a year all 5 are started in 2027; the 2 left by 2027-12-31 ask 1.8 a year
  exercise         ·█·█···█····█  4 sittings in 13 weeks · no total exists, so this is a rate
```

The pace is the count of the last 365 days, the same window that `doit goals show` reads, rolled
forward to the year it reaches the total. Where the goal names an end, the line adds what the rest
of the row's total asks a year, over the goal's periods left. A row whose app failed to read says
why and shows no figure, and the rest of the list reads as usual.

`--pursuit` names the pursuit that a goal on an app's measure paces, and `--minutes-per-unit`
prices one unit in its minutes. `--minutes-per-unit measured` takes the rate instead: the minutes
logged on the pursuit over the closed periods, for each unit finished in them. Each pursuit takes
one goal at a time. While a goal paces a pursuit, a delete or a rename of that pursuit is refused,
in a verb or in `doit pursuits edit`. So is one while a goal counts the pursuit and a period of it
has not frozen. A goal counts in the unit it was set in, so adding or removing a counted pursuit's
`weekly_minutes` is refused too.

From the first day of its first period, a goal paces its pursuit in place of the pursuit's own
pace. Each period asks its amount in the pursuit's unit. A goal that counts the pursuit asks its
own amount. A goal on an app's measure asks its amount times `--minutes-per-unit`, of a timed
pursuit. `doit today` leaves the pursuit out of the ask, the behind and the catch-up, and prints
its period on a line of its own. Its row in the still-due list says what the period has left:

```text
read 6h 56m left of 7h 56m this week · read-the-shelf
```

`doit next` orders it by its days behind even pace, the period's amount times the share elapsed,
times its delay cost and focus. It owes once it is a whole day of the amount behind. Every `goal`
cell names the goal that supplies it, as `7h 56m a week · read-the-shelf`.
`doit pursuits drift` gives each of the goal's periods a row under the pursuit's, with what the
period asked against what got done. The pursuit's row adds each period to what its own pace asked
since its zero point. So once the goal ends, the row holds nothing from before the goal. A goal whose amount converts into nothing in the pursuit's unit
paces nothing, so the pursuit keeps its own pace. A goal on an app's measure with no
`--minutes-per-unit` is one such case. A counted pursuit under an app's measure is another, because
a book has no length in checkoffs.

A goal paces a pursuit over stretches, which the service reads from the goal's versions. A stretch
runs from the goal's first day, or from the set that moved the goal onto the pursuit. It stops at
the set that moved it off, at its end, or after its `ends_on`. So `doit goals set <goal> --pursuit
<other>` leaves each stretch with the pursuit it paced. The new pursuit is asked the period's share
from the move on.

The journal records no pace while a goal paces the pursuit. Ending a goal writes nothing to the
journal either. Once the goal stops pacing the pursuit, the pursuit's zero point is no earlier than
the goal's end, so a goal that lapses and one that is ended behave alike. Neither the goal's span nor
a debt from before the goal is billed. A reset after the goal's end still moves the zero point past
it. A pace edited while the goal ran takes effect at the end.

Each act that would leave a period asking less is refused while the goal paces the pursuit:

- `doit pursuits reset <pursuit>` is refused, naming `doit goals periods list` and `doit goals end`.
  A reset of every pursuit leaves this one out.
- `paused: true` is refused, in a set or in `doit pursuits edit`, and so is an `until` before the
  goal's `ends_on`.
- `doit goals set` is refused on a pursuit that is paused, ends its term first, or is held by a
  cycle in force.

`doit pursuits skip` still takes the pursuit out of the draw, and says that its period still asks
its amount.

Each `doit goals` read and write first closes each period that has ended. `today`, `next` and
`dashboard` close them too, and read no measure to do it, so a slow app never holds them up. A
closed period waits for your review. The dashboard's last line names each goal whose period waits,
as `waits for review · read-weekly's week of Mon 07 Dec  ·  doit goals periods list`, and
`doit goals periods list` names each one with its answers:

```text
1 period closed and waits for review
read     week of Mon 07 Dec   1h 00m of 8h · 7h 00m short · nothing carried
         renew at 8h · change the amount · end the goal

Answer one with `doit goals periods renew <goal>`, `recalculate <goal>`, `change <goal> --amount <n>` or `end <goal>`.
```

Until the review, the period's done is read live. So a mark logged late still counts in the period
it happened in. The answer freezes what the period did:

```sh
doit goals periods renew read       # keep the amount
doit goals periods recalculate read-the-shelf   # what is left of the target, over the periods left
doit goals periods change read --amount 360
doit goals periods end read         # end the goal at this review
```

Where the next period closes before an answer, the next goals read renews the waiting one
unreviewed. Nothing a period left undone carries into the next, which opens at the amount in force.
`doit goals history` names every change to each goal and its periods, and
`doit goals end <goal> --reason <why>` ends a goal now. An end freezes each period still open. One
whose measure cannot be read, such as a habit deleted in life, freezes with no done and a note
saying why. So a goal whose measure is gone still ends.

### `doit fit` prices the week in hours, and `doit week` shows what each goal has left

`doit fit` sets every row that asks hours of a week against the hours the tracked week states.
These rows come from invented records shaped like 2026-12-26's:

```text
Weekly fit · 84h stated · week of Mon 21 Dec ─────────────────────────────────
taken, with no goal
  fleet, hours with Claude     57.5h   measured mean_hours, 4 whole weeks (44 to 87)
  job                          10.0h   declared
  subtotal                     67.5h   running 67.5 of 84
pursuits at their own pace
  read 8.0 · study 8.0 · learn-the-fleet 5.2 · tasks 1.8 · exercise 1.6
  journal 1.0 · art 0.8 · project 0.8 · chore 0.6 · socialize 0.2
  subtotal                     27.9h   running 95.4 of 84
habits                             —   9 current, none with a length yet
priced rows ask 95.4h of 84h: 11.4h over, with 9 rows unpriced
```

- **The fleet's row is measured.** It is the mean `mean_hours` of the 4 whole Monday weeks before
  this one, from the warehouse's `gold.hours_with_claude_by_day`. Where the read fails, the row
  says so and shows no figure. So does a table with no row over those weeks, or one last built
  before they ended, because its missing days would otherwise read as hours of 0.
- **Each `taken` row of the tracked week is declared.** A taken row named for a pursuit holds that
  pursuit, which then leaves its own row. So `--taken work=10` prices `work` once, at 10 hours.
- **Each goal in force is priced at what its period asks.** A goal on its pursuit's own count
  prices at the pursuit's sitting, as the forecast measures it. A goal on an app's count prices at
  its `minutes_per_unit`. A goal whose amount converts into nothing paces nothing: its pursuit keeps
  its own row, and the goal's row is unpriced and says why.
- **Each paced pursuit that no goal covers is priced at its own pace**: a timed one at its minutes
  a week, a counted one at its sittings a week times its measured sitting.
- **Each current habit in life is priced at its minutes a day.** A habit with no minutes in life is
  unpriced. A habit in the tracked week's `habits_inside` counts inside its pursuit, unless the
  register no longer holds that pursuit.

`--amount <goal>=<n>` prices a goal at `n` a period in place of its own, and writes nothing. With no
hours stated, `doit fit` prices every row and names `doit tracked-week set --hours`.

`doit week` draws each goal's period holding today as a bar against even pace, then the Monday
week as one cell a day:

```text
What each goal has left · week of Mon 21 Dec, read Sat 26 Dec evening ────────
                                        ▼ even pace today
read             ████░░░░░░░░░░░░░░░░░░░░░░░░   1h 00m of 7h 56m   6h 56m left · 0 of 1 book
study            ░░░░░░░░░░░░░░░░░░░░░░░░░░░░       0h 00m of 8h   8h 00m left
chore            ██████████████░░░░░░░░░░░░░░             2 of 4   2 left
exercise         ░░░░░░░░░░░░░░░░░░░░░░░░░░░░             0 of 2   2 left
art              ███████░░░░░░░░░░░░░░░░│░░░░             1 of 4   3 left      · month of Dec 2026
                 │ even pace in a row's own period

Where the sittings fell
                 M  T  W  T  F  S  S
read             ·  ·  ·  ·  ■  ■       1h 00m of 7h 56m · 0 of 1 book
study            ·  ·  ·  ·  ·  ·       0h 00m of 8h
chore            ·  ·  ·  ·  ·  ■       2 of 4
exercise         ·  ·  ·  ·  ·  ·       0 of 2
art              ·  ·  ·  ·  ·  ·       1 of 4
```

A books goal that converts into read's minutes reads in those minutes, with its count beside them.
A monthly goal names its month and marks the month's even pace in its bar. With no goal in force,
`doit week` draws each paced pursuit's week the same way, and names `doit goals set`. A converted
goal whose count fails to read keeps its minutes and says why under its bar. A pursuit whose
evidence fails to read says so in the strip, in place of its days.

### A scenario is a goal set saved as text, read over five years, and adopted in one write

A scenario is YAML you type: a note, the tracked week's `week_hours` and `taken` rows, and goals,
each with the settings `doit goals set` takes. A goal left without an amount derives one from its
target and its end, from what is done toward the target today. The service keeps the text as typed,
and every read prices it again, so no projection is kept.

```yaml
# doit scenarios edit shelf-in-five-years
note: Read the shelf in five years
week_hours: 84
taken: {job: 10}
goals:
  read-the-shelf: {statement: Read the shelf, measure: life.books_finished, pursuit: read, target: 258,
                   starts_on: 2027-01-01, ends_on: 2031-12-31, period: 1mo, minutes_per_unit: 480}
```

`doit scenarios compare` sets scenarios side by side. These columns come from an invented catalog
shaped like 2026-12-26's, with 258 owned books unread and 16 finished in 2026:

```text
                                as-2026-went  20-a-year  shelf-in-five-years
read-the-shelf  a year                    16         20                   52
                a month                  1.3        1.7                  4.3
                a week                  0.31       0.38                 0.99
                a day                   0.04       0.05                 0.14
                258 books by            2043       2039                 2031
                hours a week             2.5        3.1                  7.9  at an assumed 8h a book
fit of 84h      priced rows             89.8       90.4                 95.3  read's 8.0h replaced by each
                free                5.8 over   6.4 over            11.3 over
```

- **Each goal reads a year, a month, a week and a day**, the year its target is met at that
  amount, and its hours a week as the fit prices it. A goal with no target reads `no target`
  there, and a goal one scenario leaves out shows `—`.
- **Each fit prices the scenario as adopting it would put it in force.** Every scenario goal counts
  whatever its start. Each goal it ends or replaces leaves, and so does the row of each pursuit a
  scenario goal takes over. `doit fit --scenario <name>` prints one of them whole.
- **`doit scenarios show` reads one scenario month by month over five years.** The window opens on
  the month holding today, or on the first goal's first month where every goal starts later. Each
  month asks each goal's amount, cut to the days it runs, until its target is met.

`doit scenarios adopt <name>` prints what it writes, then asks. It lists each goal it adds and
changes, each running goal it ends because that goal covers a pursuit one of its goals paces, and
the tracked week's new hours and taken rows. Every end, every set and the week land in one write,
each end giving `replaced by scenario <name>` as its reason. An end is final, so no later set or
adoption takes that goal's name again. Adopting a `--from-goals` text saved before the end is
refused on that name.
A goal the scenario does not name, on a pursuit it does not pace, stays. The write names the plan it
printed, so a goal or the week that moved since refuses it and writes nothing. So does any goal a set would refuse, such as one whose
first period has passed. A read still takes that goal, so a scenario saved last year still compares.

`doit scenarios create <name>` opens the editor on the goals in force and the tracked week, written
as a scenario, and `--from-goals` saves that text with no editor. `create` and `edit` each take
`--from-file <path>`. That flag saves the file's text with no editor, and a path of `-` reads
stdin. So a script writes a scenario. `doit scenarios history <name>`
prints each version as a diff of the one before, and `doit scenarios delete <name>` takes it off the
list while its history keeps every version.

### `doit next` offers one item of a heading, from its stalest group

Under `groups:`, a heading declares its items in named groups, with one pace over all of them.
When any item is done, that day pays the heading's pace. No item carries a pace of its own.

```yaml
pursuits:
  learn-the-fleet:
    description: One thing that keeps the fleet known to me
    cadence: 1d
    groups:
      know-the-fleet:
        quiz-question:
          description: A quiz question that fleet quiz picks
          command: claude /quiz-on-fleet-and-work-stack
          evidence: {app: fleet, path: /quiz/answers/}
          evidence_items: answers
          evidence_time: answered_at
        sweep-repos-for-drift:
          description: Cross-repo activity, new tools and drift
          command: claude /sweep-repos-for-drift
          evidence:
            app: fleet
            path: /warehouse/skill-runs
            query: {skill: sweep-repos-for-drift, started_by: person, every_run: true}
          evidence_items: runs
          evidence_time: started_at
      practice-tools:
        awk-fields:
          description: Read fields and aggregate with awk
          command: howto labs show awk-fields
```

`doit next` offers one item, as Slurm's Fair Tree splits shares level by level.

- First it compares the groups by the last day that each one was done, and picks the oldest.
- Within that group, it picks the item that was done longest ago.
- Items that were never done sort before every item that was done.
- When two items tie, the order in the register decides.

So the register's first never-done item stays offered until someone does it. Only what was done
moves the offer. Offering an item moves nothing.

Each item names the app that records it, in its own `evidence`, as a pursuit does. Every day that
an app reports any item pays the heading once. When no app records an item, log it with
`doit pursuits log learn-the-fleet --item <id>`, or pick it in the desk panel. Without `--item`,
the log asks which item was done. When an item's read fails, the heading's row names the failure
under the offered item.

`choices_shown` shows more items than the one offered. The heading needs a `cadence`. It takes no
`resolve`, `on_log`, `evidence` or `weekly_minutes` of its own. Each item id is unique across every
group, because `--item` names it.

### Standing is one balance, and the screen states it as a date

Standing is one balance in whichever unit applies: what the goal asked for since the pursuit's zero
point, less what was done since. Three chores in one evening count as three. Twenty minutes of
reading pays twenty minutes off a week's goal. Nothing ages out. A month away is owed in full for as
long as it goes unpaid, and a burst stays credited the same way. A reset forgives a debt, and so
does the end of a goal that paced the pursuit.

Each day is asked for at the pace in force that day. doit journals a pursuit's pace whenever the
register says something the journal has not recorded, so editing one never reprices the days before
the edit. A span the register took a pursuit out of asks for nothing: paused or past its `until`. Moving a pursuit between a cadence and `weekly_minutes` starts its balance again,
because a count and a number of minutes do not add.

The zero point is written the first time doit reads a pursuit, one interval back. So a pursuit just
declared opens one checkoff owed, and goes overdue as time passes. A pursuit that a goal paces keeps
no balance. Once the goal stops pacing it, its balance runs again from a zero point no earlier than
the goal's end.

That balance is never the number on screen. Every view states standing as a date: `3d overdue`,
`due today`, `due in 2w`. `doit.allocate` holds the conversion. A skip still running holds the date
until it ends. `doit next --json` carries the raw balance, and `doit pursuits drift` sets what each
goal asked for beside what got done.

`doit pursuits skip` takes a pursuit out of the draw until the skip expires, and it owes nothing
meanwhile, unless a goal paces it.
`doit pursuits reset` with no name moves every zero point, after confirming. The journal is
append-only either way. A skip and a reset are markers written into it, never a rewrite of what
happened.

### The screen is one list in one order

Every pursuit owing a whole checkoff is shown, however many there are. When less than a screen is
owed, the pursuits due soonest fill the rest. A register with nothing outstanding says what there
is rather than going blank. When you are a whole checkoff ahead on a pursuit, it fills no row,
unless nothing else could.

The offered list is one list. What is owed comes first, highest score first, then soonest due. What
fills the rest follows, soonest due first. Nothing in it is sampled, so one journal gives one list.
That one order is what the screen shows, what the forecast walks top-down, and what `rank_offered`
counts in a journal entry. The draw is cached for fifteen minutes, so running `next` again while
deciding shows the same rows and the same choices.

A pursuit whose `resolve` read matches several rows offers the first three, stacked under its
name. Its `choices_shown` raises or lowers that count, so `choices_shown: 5` with
`query: {limit: 5}` offers five tasks. One row is a decision the register made. Several are a
choice you make, so `doit pursuits log` asks which one wherever the pursuit's `on_log` would
complete it. Enter names none, and so does a log with nobody there to ask. `--item <id>` names one
without asking, and is refused, naming the ids it holds, where no current choice carries that id.

`doit next` is one table with a row for every active pursuit and every pile. Each row states when
it next comes due, its delay cost and its emphasis where either is not 1, an owed row's score, the
goal, and what was done of what the goal asked since its zero point and over how many days. The
focus in force heads the table, and nothing stands there when none holds. Under it stand the hours
spent building with Claude, read from the warehouse's `gold.hours_with_claude_by_day`. The line
gives the mean a day over the 7 days before today, and today's so far as of the warehouse's last
hourly build. Nothing ranks by them. A failed read says `hours with Claude unavailable` and why,
because a blank line would read as no hours. The offered rows come
first, marked `●`, and carry what to do. A pile's row shows its rows against its limit and the
command that works it down. Every other row follows, dimmed, with its standing and nothing to do. A
skipped one says `skipped` in place of a date. A narrow pane drops columns, the factors first, and
keeps the name, the date and the score.

The forecast walks the real order against a journal it builds as it goes, over a week, two weeks and
a month. Nothing in the order is sampled, so one walk is the reading. Each simulated day applies the
focus in force that day, so a focus lapses inside the walk. Each day also applies the goals in force
that day. A pursuit that a goal paces is asked a day's share of the goal's amount, at 52 weeks and
12 months a year, as `doit goals show` reads it. Once the goal ends inside the walk, the pursuit
asks its own pace again, and so does each horizon's `asked`. A day's budget is `--budget` on the
command. Where the tracked week states its hours, it is those hours less each `doit fit` row that
names no pursuit, over 7 days: the fleet, each taken row holding no pursuit, each habit on its own
row, and each goal with no pursuit. The walk spends the rest on the pursuits, so their own rows stay
in the day. It is 0 where those rows ask every hour. Where no hours are stated, or a
read the fit needs fails, it is the tracked week's `budget_minutes`, which
`doit tracked-week set --budget-minutes` sets, or 120 minutes where that is unset. A reading keeps
where its day came from, which `doit forecast run` prints after `day:`. A register saved with a `forecast:` block still reads,
and its next save is refused naming the block's lines, because the tracked week holds the day.
The forecast simulates the competition for that budget, because whether a register's goals fit in its
days cannot be read off the page.

## `dashboard` — every lane, ranked across none of them

```bash
doit dashboard                 # every lane, three rows deep
doit dashboard --lane tasks    # one lane, ten rows deep
doit dashboard --json          # the dashboard's answer, for a script
doit sources list              # which apps it asks, and whether each answers
doit sources contract          # the lane document that each adapter's read is shaped into
```

Each lane is ordered by the app that owns it, and no lane is comparable to the one beside it. An
ordering over unlike things would be invented rather than meaningful, so the dashboard ranks across
none of them. A lane of rows shows three, unless `LANE_ROW_CAPS` in `src/doit/dashboard.py` gives
it more. Naming one lane with `--lane` shows ten. A grid such as the habits is a set only useful
whole, so it is never cut.

The sources document declares which sources to ask, so turning one on or off is an edit, never a
release. Each source names an adapter. The service reads the adapter's app over HTTP and the
adapter shapes the answer into lanes. The adapter carries the read as well as the shape, because
the two are one contract with that app. An app with no adapter needs a release before doit can ask
it. A source declared with a `command` instead is shown as failed, saying the service runs no
command.

A source that is not configured is silent. One that is configured and fails shows its error on its
lane. A lane is never silently dropped, because a dashboard that quietly omits one reads as nothing
outstanding. The command exits 0 whatever its lanes say. A script reading `--json` checks each
lane's `status`. A `--lane` that names no lane exits 2 and prints nothing on stdout, naming on
stderr the lanes the sources offered. `doit sources list` exits 0 too, and names each source whose
read failed.

The dashboard computes no schedule. It mirrors the `overdue` each backend emits, because the backend
owns due-ness. The MAINTENANCE lane shows three rows of review and practice items, and there are
usually more. `doit review due` is that lane at full depth.

The INGESTION-REVIEW lane lists each item that ingestion holds for you to place, the longest
waiting first. A row shows the item's zone and title. Its note is the quality gate's side guess
wherever ingestion gives one, whatever the reason the item waits, and otherwise that reason. Its
handle is the item's key, which both verbs take:

```bash
doit ingestion items place reddit/t3_1h9xk2 life-articles --cause subreddit
doit ingestion items drop reddit/t3_1hb0qa --cause subreddit
```

The service sends each decision to ingestion with your login, and ingestion records it as yours.
The records stay in ingestion. `--cause` names what decided it, such as the subreddit or the title,
and ingestion records it with the decision. A destination that ingestion does not declare is refused
with the ones it does.

The dashboard is the glance across tasks, habits, books and learning. `fleet info` is the other
pane: the development brief across repos that a coding session reads.

## `today` — only what a day can finish

```bash
doit today          # what the day still owes, above what it has had
doit today --json   # the two lists side by side, each group in the lane contract's shape
```

An outstanding count can only climb, so a lane of hundreds of unread articles reads exactly like a
lane of two overdue chores. `doit today` admits only what a day can finish.

The top list is what is still owed. Habits and pursuits show up to ten rows and every other group
three, then a row saying how many more and what to type to see them. Anything done today is off it,
however far behind its record still is. So a pursuit logged this morning is listed as done and only
as done. The list underneath names everything the day has had, grouped by where it was recorded and
in the order it happened.

Above both, one line says what today asks to hold every pace. It counts minutes across the timed
pursuits and checkoffs of the counted ones, each in its own unit and never converted into the
other. The next line counts the habits, review and practice as checklists. Under them is what is behind
beyond today, and how much more a day, in each unit, would clear it over each timescale worth
showing. A pursuit that a goal paces counts in none of those lines. Its goal's period is a line of
its own, after the checklists.

### Done is the day's share of `happened`

The done list is what `doit happened` reads, over the day, minus closed issues. An issue closed is
engineering work, which the issue tracker reports, and only `doit happened` asks for it. The section
below says where each entry comes from. A group that could not be read is said once, in the due list.

## `happened` — every record over one window

```bash
doit happened                                     # the last 7 days, to now
doit happened --since 2026-10-19 --until 2026-10-25
doit happened --since 12h --json                  # each group in the lane contract's shape
doit happened --until 2026-09-01                  # everything up to September
```

`--since` and `--until` each take a span, a day, or an RFC 3339 instant. `doit happened --help` lists
the forms. `--until` alone runs from the earliest record.

Pursuits come from the journal and the evidence cache together, so one satisfied inside its own CLI
is listed without also being typed. Every journal entry in the window counts, whether or not the
register still names its pursuit. Review and practice items come from their recorded completions.
Everything else is a `completions:` entry in the sources, asked about the same window.

A line above the groups names every record asked and how many answered. A group that answered with
nothing prints nothing, so that line is what says it was asked. A group that could not be read
always prints, with why. A backend that answered and still wrote to stderr, such as a list cut at
its own limit, leaves its group partial: the rows print under what it said. The command exits 1
when no record could be asked, and 0 otherwise.

Each entry shows its day when the window spans several, and the hour its record kept. A record that
keeps only the day lists its entries after that day's timed ones, with the hour blank rather than
shown as midnight.

Where a record says who did a thing, the entry says which of three: `by hand`, `session` for a
Claude session someone drives, or `unattended` for a scheduled run. `doit pursuits log` stamps each journal
entry the same way. An identity in a shape doit does not recognize reads `unknown`, and the line
above the groups counts it. A group whose record keeps no actor has no actor column. `--json`
carries the identity as recorded.

A `completions:` entry takes the same settings a lane source takes, and answers "what happened"
instead of "what is outstanding". Its adapter asks the app for the window itself, so the app
filters its own rows rather than shipping a backlog to be filtered here. Nothing is required. With
the block absent, `doit happened` and `doit today` list doit's own records and say nothing about
the rest.

## `review` — an entry is done when you record it

```bash
doit review due              # what is due to revisit or practice, most overdue first
doit review done <id>        # record it done today
doit review done <id> --on 2026-07-17  # record a day it was done, after the fact
doit review undo <id>        # take back its newest completion
```

The review register is one of the service's documents, edited with `doit review edit`. Each item
declares what to revisit and a cadence such as `2w` or `1mo`. Its last-done date is the newest `doit review done` for it, and
nothing else. Running the command an item names does not mark it done.

A wrong completion reads exactly like the review having happened, so it has to be correctable.
`doit review undo` takes back the newest one, and the entry reads as it did before. The service
keeps the removed row, and `GET /api/v1/history/review_completions?key=<id>` reads it back with the
moment it was taken back as its `valid_to`.

The register's `practice:` block holds what you work through on a schedule, each entry with the same
fields. `doit review done <id>` records one. `doit today` counts it as its own checklist, so a deck of never-practiced items cannot bury the maintenance that
is due. When a howto Lab has no schedule of its own, put it under a heading in the pursuits. The
heading offers the Lab when its group comes round.

```yaml
practice:
  scales:
    description: Play the major scales in every key
    cadence: 2w
```

## `desk-nudge` — a nudge toward the next thing every interval at the desk

```bash
doit desk-nudge watch                      # the loop that a desk's user service runs
doit desk-nudge status                     # where the clock stands, and what the nudge suggests
doit desk-nudge answer too_soon            # answer the nudge that is showing
doit desk-nudge answer too_late            # with none showing: you were ready before it fired
doit desk-nudge answer too_late --last     # change this desk's newest nudge's answer
doit desk-nudge pause                      # hold the clock until resume
doit desk-nudge panel open                 # the panel as a page in a window, where a click completes a row
doit desk-nudge panel show --json          # the panel's rows, read with no request
doit desk-nudge panel pick habit:17 --json # complete one row, and print the next step
doit desk-nudge panel pick pursuit:chore --note 'vacuumed the house'   # log a pursuit, saying what it was
```

The watch ticks every `tickEvery`, in `cli/internal/desknudge/state.go`, and counts the time since
the last nudge ended. When that reaches the interval, it reads the service's desk panel view with a
draw, as `doit next` draws. It turns the pill to `ready` with the first pursuit offered, and plays
the sound theme's `message-new-instant` through `canberra-gtk-play`, raised by `chimeVolumeDB` in
`cli/internal/desknudge/programs.go`. On macOS it plays the system's Glass sound through `afplay`.
While every display is off, as an idle daemon leaves them overnight, it fires without the sound. A status bar flashes the pill while its class is `ready`.
Nothing opens and nothing takes focus. The nudge stays ready for `readyFor`, in `state.go`. An
answer, a completing panel pick, that window running out or `pause` ends it, and the clock restarts
at zero. The panel offers four answers while a nudge is ready: good timing, too soon, too late and
bothered me.

The interval starts at `STARTING_INTERVAL_MINUTES`. Each too soon multiplies it by `ANSWER_STEP`,
and each too late divides it by the same step. Both are in `src/doit/desk_nudge.py`. The service
stores every answer and computes the interval from all of them, so it follows the login to any desk.
An answer that the service could store later is kept on the desk, and the watch sends it again each
tick. One that the service refuses is recorded and dropped.

Too late can come before the nudge does. Answering `too_late` while the clock counts calls a nudge
at that moment and answers it, and the clock starts again. The panel offers it as `too late · ready
before the nudge`.

Good timing, too soon and too late say when a nudge came, so a nudge holds one of them. A second
replaces the first, and the service keeps the replaced answer in the `desk_nudge_answers` history.
Bothered me is a separate question, so it replaces nothing. For `readyFor` of counted time after a
timing answer, the panel offers to change it. `answer <answer> --last` changes the newest nudge's
answer at any time, and `--nudge <id>` changes any nudge's.

The clock does not watch for input, so stepping away neither pauses nor resets it:

- A tick adds at most `tickCap`, twice `tickEvery`, so a suspend or a stopped watch goes uncounted.
- The clock counts only while a desk session exists. On Linux that is a Hyprland socket under
  `$XDG_RUNTIME_DIR/hypr/`. On macOS that is this user owning `/dev/console`. macOS gives that
  file to whoever is logged in at the screen. Otherwise the phase is `no_desk`, and the count
  holds until the desk returns.
- Nothing but a nudge ending restarts it.

`$XDG_STATE_HOME/doit/desk-nudge.json` holds the clock. A status bar reads only its `pill` object:
it prints the `text` and the `class`, and reads `nudge stopped` once the time is past `stale_after`.
The rest of the file is the watch's own. `status --json` carries the same `pill`, and
`schemas/desk-nudge-status.schema.json` describes it with the rest of the status. A state file that
cannot be read is moved aside, with `.unreadable-` and the time added to its name, and the clock
starts fresh.

Each firing, early call, answer, pick, expiry, gap, pause and resume appends one JSON line to
`$XDG_STATE_HOME/doit/desk-nudge-events.jsonl`, which `schemas/desk-nudge-record.schema.json`
describes. A firing's line carries every row that `claude-sessions --json` prints and the focused
window that `hyprctl` names, so a later rule can learn when a nudge lands well. On macOS,
AeroSpace names the focused window. The record, status
and panel schema files are the source of each shape. A Go test runs the watch and validates each
file and line it writes against them.

`answer` exits 0 once the service stores the answer. It exits 4 where no answer came, and 1 where
the login or the service failed. The answer is then kept on the desk, and the watch sends it again.
It exits 1 where the service refuses the answer itself, which keeps nothing, and 2 where no nudge is
there to answer. `status`, `pause`, `resume` and `answer` work from the state file whether or not a
watch runs. `watch` exits 1 where another watch already runs. It exits 0 once another build of
`doit` replaces the one it started from, so that the user service starts the new one.

### The panel completes any of today's rows in one pick

`doit tui` draws the rows that `panel show` reads, and hands the picked row's key to the watch as
`panel pick` does. The service computes every part of the panel, and the watch builds every
completion, so the screen holds no rule. The suggestion comes first. The four answers follow while
a nudge is ready. After a timing answer, the change to it follows instead, and otherwise the too
late row that calls a nudge early. Then come every pursuit and every row of `doit today` that
something completes, in each lane's own order:

- **A pursuit** is listed whether or not it is owed today, owed ones first, so any can be logged.
  It is logged to the service's journal, as `doit pursuits log` logs it. Its `on_log`
  runs unasked, because the pick is the asking. The template is split into arguments before the
  item's fields are put in, so a label holding a quote or a space stays one argument. A pursuit
  whose `on_log` completes one of its choices lists each choice as its own row, such as
  `tasks · Wash the dog`, and the pick names it as `--item` does. Where those choices could not be
  read, or there are none, the pursuit is a note, because a log naming no choice completes nothing.
  A pick may carry a note saying what the log was, such as which chore, as `doit pursuits log chore
  <note>` does. `panel pick --note` sends one. So does the panel page's "what was it?" field beside
  up next's amounts, and the one at the end of its log line. The watch refuses a note on a pick
  that logs no pursuit.
- **A pursuit counted in minutes** opens one more step: log its usual amount, the one most often
  logged, or step up or down by `minutesStep`. With nothing logged in minutes yet, it offers
  `minutesWithoutUsual`, both in `cli/internal/desknudge/panel.go`, and calls none of them usual.
- **A review or practice entry** is marked done on the service, as `doit review done` marks it.
  These rows stop where `doit today` stops them.
- **A habit** runs `life habits complete <id> --date <day>`, on the desk's day when it was picked,
  stopped after `habitBound` in `cli/internal/desknudge/programs.go`.
- **A habit's checklist item** is one row, such as `tick:3`, whose pick runs
  `life habits tick 3 --date <day>` to record one set. Its text ends on its sets today, as
  `Exercise · Squat · 2 of 5 sets`. Its `untick_key`, `untick:3`, runs `life habits untick 3` to
  take the latest set back, and `u` picks it in `doit tui`. The service's view names both keys. The
  row stays once the habit is done, so a set can still be taken back.
- **`upcoming` is left out**, because nothing completes a trip or a countdown.

The watch reads the service's desk panel view into `$XDG_CACHE_HOME/doit/desk-nudge-panel.json`,
so the panel opens with no request. It reads the view at each firing, after each pick, when the
panel page opens, and every `panelReadEvery` in `cli/internal/desknudge/watch.go`. All but the timed
read draw, so the page opens on a suggestion even before a nudge fires. The timed read leaves the
standing draw alone, and counts nothing as offered. That read waits while logind marks the session
idle, as hypridle's 10-minute listener sets it, and the first tick back reads the view. On macOS
it waits once `ioreg` shows ten minutes without input. The cache
holds what each row completes, never a command. The draw after a pick leaves out what was just
logged, so the suggestion moves on. A read that fails keeps the last rows, and the first row says
why:
`rows from 14:05 — doit unreachable`, `rows from 14:05 — run doit auth login`, or
`rows from 14:05 — doit answered in a shape this doit does not read`. The last of those comes from
a view at a version that this doit does not read, which a `doit update` settles.

The watch runs each pick itself, so one desk has one owner of the state file. `panel pick` hands
the key to the watch over `$XDG_RUNTIME_DIR/doit/watch.sock`, in a directory only this user can
read. A shell without `$XDG_RUNTIME_DIR` looks in logind's `/run/user/<uid>`, then in
`$XDG_STATE_HOME`. With no watch running, `panel pick` exits 4 and names `doit desk-nudge watch`,
and `panel show` still prints the cache. Where a watch holds the desk and answers no pick, such as
an older doit's, `panel pick` exits 4 and says that restarting the service starts this doit's
watch.

A pick is taken once. Its row shows the pick while it commits, then leaves the panel, and the same
key is refused until the watch reads the rows again after the completion ended. A completion that
its owner refused frees the row at once, so it can be picked again. A pick that completes a row
while a nudge is ready ends the nudge, as an answer does, and restarts the clock. Opening a minutes
step ends nothing, and neither does a completion that failed. A pick at any other time leaves the
clock alone. Each completing pick appends a `picked` line. A notification names a pick that failed,
and confirms one from `panel pick` that went through. An answer row is recorded and exits as
`doit desk-nudge answer` records and exits it.

`panel pick` prints the next step, or a `done` step saying what was completed, and exits 0 for
either. It exits 2 where it will not act on the key, such as a row picked already, and nothing ran.
It exits 1 where the completion did not go through, and 4 where the service gave no answer.
`schemas/desk-nudge-panel.schema.json` describes each step.

### `panel open` shows today's rows as a page in a window that closes when it loses focus

```bash
doit desk-nudge panel open   # 0 once the window opens, 4 with no watch, 1 where it cannot open
```

`panel open` asks the watch over its socket for the page's address, then replaces itself with
`webviewrs -n doit-panel -t "doit panel" --dark --close-on-blur <url>`. Esc closes the window, and
so does focus moving elsewhere. A second `panel open` while the window is open raises that window,
because webviewrs focuses a window name that is already open.

- **Where no watch answers**, it exits 4 and names the `doit-next-task-nudge` user service. A key
  binding has no terminal, so a notification says the same. A later run can outlast this, once the
  service starts.
- **Where the watch answers and serves no page**, it exits 1, and a notification says why. An older
  doit's watch serves none, and neither does a watch that could not listen on `127.0.0.1` at its
  start. Restarting the service settles both.
- **With no `webviewrs` on `PATH`**, it names it and exits 1.

The watch serves the page on `127.0.0.1`, on a port it picks at each start:

- **It refuses any `Host` but that address and port**, so a site that rebinds its own name to
  `127.0.0.1` reaches nothing.
- **Every route needs a `SameSite=Strict`, HttpOnly cookie.** The first load trades a one-use code
  for it. The socket's `POST /page-codes` mints the code, which expires after `CodeLifetime` in
  `cli/internal/panelpage/page.go`. Only a process that can open the socket gets one.
- **The page reaches the socket's routes under `/api/`**, so `GET /api/panel` and
  `POST /api/picks` answer as `GET /panel` and `POST /picks` do.
- **It assumes one person per desk.** The code travels in webviewrs's argv, which any local user
  can read from `/proc`, and redeem in the moments before the window does.

A restarted watch listens on a new port and admits no earlier cookie. So a window open across the
restart can reach nothing, and says so: Esc closes it, and the next `panel open` starts a fresh one.

The page only enters marks, so it shows no goal, figure or bar. It draws one labeled line for each
kind of mark, from the condensed parts of the view's version 2:

```text
up next   read   [15m] [30m] [45m] [1h]   what was it? [          ]
log       [read ▾] [sketch ▾] [chore] [piano ▾] [journal] ...   what was it? [          ]
tasks     [Wash the dog] [Book the tickets] [Descale the kettle]
review    [tidy-the-notes]
upcoming  Lakes trip — March in 9w · Coastal loop ride in 20w
habits    [Brush teeth] [Floss] [Vitamins] [Herbal tea]
Workout   Squat ●●○○○  Lunge ○○○○○  Push-up ●●●●●
nudge     in 21m [too late]
```

- **Up next** is the suggestion. Each amount logs at once, with its usual amount among them and
  drawn as the one Enter in its note logs. A counted pursuit offers done, and one that writes
  through offers each choice to complete. A pile says the command that works it down.
- **The log line** holds a chip for each pursuit, owed ones first and edged. A counted chip logs on
  its click. A timed one, or one with a choice behind its ▾, opens an entry under the line with its
  amounts or done and its choices, such as a course's next chapters, as text. Every log from the
  line carries the note at its end.
- **A pursuit whose log completes a choice**, such as tasks, has a line of its task rows, each a
  pick.
- **Each lane** is a line. A review or practice row is a chip, and its title carries its text and
  its command. An upcoming row is text, since nothing completes it.
- **Habits** are chips, and each checklist habit has a line of its own: a chip that completes it,
  then each item with one circle per set. An empty circle ticks a set and a filled one takes the
  latest back.
- **The nudge's answers** are the last line, while the clock offers any.

A click commits at once, and a row ticked done stays in its place for the rest of the day. A lane
that failed draws its reason, and rows read before the service stopped answering are marked stale.
A watch that has not read the view yet shows why, such as a desk with no login, and the page asks
again every few seconds. On opening, the page asks the watch to read
the view with a draw through `POST /api/panel/reads`. It reads the panel again whenever its window
shows, and starts afresh when the desk's day changes. Every control takes Tab and Space.

The page is Vue, in `cli/web`. `npm run build` there writes it into
`cli/internal/panelpage/dist/`, which the binary embeds. A checkout holds only a placeholder page
there, so a binary from `go build` alone serves a page saying how to build it. The release builds
the page first, and fails where the build wrote no script under `dist/assets`. `.nvmrc` names the
Node version.

### A click on the panel page commits at once, as `panel pick` does

A click on the panel page posts its key to `POST /api/picks`, the route that `panel pick` uses, and
the answer says how the pick ended. The watch runs the pick under a context that the request cannot
cancel, so a window that closes on blur mid-pick still lets the pick finish.

The panel takes back a set by its untick, and changes a timing answer by offering the others. A misclicked habit is taken back on life's own
page, and a review entry with `doit review undo`. A pursuit log stays in the journal.

`POST /picks` takes `{"key": "habit:17", "minutes": null}`, and a pursuit's log may add `"note"`.
It answers the step the pick leads to,
or a refusal as `{"exit_code", "message"}`. The route table at the top of
`cli/internal/desknudge/socket.go` lists each status it answers.

A POST of a key whose pick still runs is refused, so a double click is one pick. A POST after the
pick ended is a second pick, so a client never resends one. A pick that went through on the page
sends no notification, because its row shows it.

Every pick lands on the desk's day when it was picked, so one that a restart takes up the next day
still counts for the day it was picked.

- **A habit** is read again from `life habits completed` for its day as it commits, because life
  stores a second completion of a habit. One already done that day is skipped. Otherwise
  `life habits complete` runs. A completion that another client records between the read and the
  write still lands twice.
- **A habit's ticks and unticks** run one at a time, in the order picked.
- **A pursuit and a review entry** commit through the service. The journal keeps a pursuit's entry
  under the pick's id, so the service stores a resent entry once.

Each row carries its `picks`, and the panel's `picks` lists them all, each `committing` while its
command runs, or how it ended:

- **`done`** went through. Until the view is read again, its row stays in place on the page and
  leaves `panel show`.
- **`refused`** recorded nothing, so its row can be picked again. It says why.
- **`uncertain`** may have landed, as a call that ran out of time may. Its row is held until
  the view is read again.
- **`skipped`** found the habit already done on its day.

A refused or skipped pick shows until its key is picked again, or the view is read on a later day.
A pick that did not go through also sends a notification.

A pick is marked started in the state file's `running_picks` before its command runs. When the
watch exits, it waits up to `drainWithin` in `cli/internal/desknudge/watch.go` for the picks under
way. A pick still running then stays marked started, and the next watch reads the mark. A habit is
read again, so one already done is skipped. A pursuit's entry is sent again under its id. A review
entry is marked done again on the day it was picked, which the service stores once. A tick or an
untick is recorded `uncertain` and never run again, because `life habits tick` carries no key that
would stop a second set.

### `doit tui` draws the panel in the terminal, where a click or a key completes a row

```bash
doit tui                                  # open on the tab last moved to
doit tui --view now                       # open on the now tab
COLUMNS=120 LINES=30 doit tui --once      # print the opening tab's frame, then exit
doit tui --view now --json                # print the now tab's snapshot
```

`doit tui` is one program on Bubble Tea with a tab per view. Its `now` tab draws the suggestion
under `up next`, then each row under the `doit today` lane it came from. A click puts the cursor on
a row, and a second click or enter completes it. A timed pursuit opens its minutes under its row,
where `+` and `-` take the step that doit offers above or below, and enter logs them. Enter on
another row closes those minutes first and completes nothing. While a nudge is ready, each answer
sits on a number key and a footer hint that a click also runs. A note, such as why the rows are
old, draws above the table.

The tab reads the rows again on a timer, with the same code as `doit desk-nudge panel show`, from
the files the watch writes. It hands each pick to the watch over its socket, as `panel pick` does.
So the board parses no key, and doit keeps every rule about what a row is and what a pick does.

The next run opens on the tab last moved to, unless `--view` names one. Each tab keeps its panel,
its summaries, and the groups folded and rows opened, in doit's state directory, which
`doit config show` names.

`--once` prints one frame at `COLUMNS` by `LINES`, and `--json` the tab's snapshot, so an agent
reads what a person reads. A snapshot follows what its tab draws. A program that reads the panel's
rows reads `doit desk-nudge panel show --json`, whose shape `schemas/desk-nudge-panel.schema.json`
defines. With no terminal and neither flag, `doit tui` refuses with exit 2 and names both.

## The page — the week, the goals, the scenarios and the documents in a browser, behind the service's login

doit's host serves a page beside the desks' CLI. Opening it with no session sends the browser
through the identity provider's login and back to the page it asked for. The service holds the
session, so the browser keeps one HttpOnly cookie and no token. `log out` ends that session. The
provider keeps its own, so a later login may not ask for anything. The page opens on the week tab.

The week tab is `doit week` and `doit fit` at a glance:

- **Each goal's period is a bar of what it has done**, with even pace marked, its figures, and
  the strip of the Monday week's days that carried it. A monthly goal names its month in the row.
  Each paced pursuit that no goal covers has a bar below. A row whose read failed says why, and
  shows no figure.
- **The fit's line opens the fit**, every group and row it priced.
- **Each closed period that waits for review takes the four answers** `doit goals periods` takes,
  through the same route.
- **The tracked week is a form beside the week**, saved whole on the version it loaded.

The goals tab is `doit goals list` and `doit goals show`:

- **Its index shows each goal's long run**, from `GET /api/v1/goals`, and a form to set a goal.
- **Each goal shows its readings both ways, its long run and its periods**, beside a form of its
  settings and its saved versions. Each field's help is its description in
  `schemas/goal-records.schema.json`, and the measures it offers are that schema's examples. The
  schema marks the unit `readOnly`, because the service fills it, so the form never sends it.
- **A save names the version it loaded.** A stale one is refused, and the tab shows the stored
  goal against your edit.

The scenarios tab is `doit scenarios`:

- **A new scenario starts from the goals in force and the tracked week**, as
  `doit scenarios create` opens it to edit.
- **Each scenario shows its text in an editor, its goals read every way, its five years by month
  and what adopting it writes**, from `GET /api/v1/scenarios/{name}`. A save names the version it
  loaded. A stale one is refused, and the tab shows the stored text against your edit.
- **Adopting asks first**, then sends the version and the plan it showed, so the service writes
  that plan whole or refuses it. A refusal reads the plan again.
- **Compare sets any scenarios side by side**, one column each in the order picked, as
  `doit scenarios compare` prints them. The page's address holds the picks.
- **A delete takes a scenario off the list.** Its saved versions stay beside it, deletes among
  them, and any two diff.

The history tab shows how the goals and their periods, the pursuits, the tracked week and the
scenarios moved, newest first, each named as a person knows it, from `GET /api/v1/history`. A
pursuit that a goal covers names the goal on the pursuits tab. A scenario's save names its
version's number, which the scenarios tab shows beside each saved version.

The documents tab shows the review, sources and pursuits documents as their text, as
`doit <name> edit` opens them:

- **A save names the version it loaded.** One that another save moved past is refused with the
  service's sentence. The tab then shows the stored text against your edit, and you start from
  either.
- **A refused save keeps your edit**, with the service's sentence beside the save button.
- **Each document keeps its edit while you look at another**, and the page asks before a logout
  or a reload drops one.
- **Any two versions diff**, from the list beside the editor.

The pursuits tab edits each pursuit, pile and cycle in a form:

- **Each field's help shows beside it.** It is the field's description in
  `schemas/<kind>-records.schema.json`. A pursuit's field carries the same help in
  `doit pursuits create --help`.
- **A pursuit's pace is minutes a week, a cadence in days, or neither.** Neither tracks it
  without asking for it.
- **A pursuit's reads are one YAML block**: `resolve`, `evidence`, `view`, `on_log` and every
  field beside them that the form has no control for. Each field the block takes is listed with
  its help under it. The service refuses a read it cannot make, in its own words.
- **A save names the version it loaded.** One that another write moved past is refused. The tab
  then shows the stored record against your edit, and you start from either.
- **Each record's saved versions sit beside its form**, and any two diff. They are read from
  `GET /api/v1/<kind>/<name>/versions`.

The page is a Vue app in `web/`. Its image is Caddy serving the build. `task web:test:e2e` drives
it against the service and a stand-in provider, through `docker-compose.dev.yml`, and
`task web:dev` serves it from source against the same stack. That stack's service holds an
invented week of 2026-12-07, on a clock that starts on Saturday 12 Dec at 19:30, so every run
reads the same week.

## The service — one store, and every view computed behind it

`api/` is doit as a service: a FastAPI app over one Postgres database. It holds each pursuit, pile
and cycle as a record, the documents a person edits (the review register and the sources), the
tracked week, the journal, the review completions, the offered counts and the forecast readings. Every pursuit, review,
lane, forecast and source view has a route, and the CLI's `--json` prints that route's answer.

The CLI is the service's client. A command that reads asks a route and renders what it answers,
and a command that writes posts what it records, naming the machine and who ran it. A machine
logged in anywhere sees the same draw, the same journal and the same nudge schedule, because there
is one copy of each.

- **History is kept on every edit.** A document is stored as its text, comments included, and each
  entry in it is also a row of its own table. Each pursuit, pile and cycle is a row alone, with its
  `notes` and the login that last wrote it. An update keeps the row it replaced, with when it
  held, in the table's `_history` twin: the SQL:2011 system-versioned temporal-table pattern, done
  with triggers. `GET /api/v1/pursuits/read/versions` is every pace and delay cost the pursuit ever had,
  and `/piles/<name>/versions` and `/cycles/<name>/versions` read a pile's and a cycle's.
  `GET /api/v1/documents/pursuits/versions` keeps each text the pursuits were saved as before
  they became records. After those come each text the records rendered once a write changed them,
  with the login of that write.
- **Each pursuit, pile and cycle is written on its own version.** `GET /api/v1/pursuits` answers
  each pursuit's record under `records`, and `GET /api/v1/piles` and `GET /api/v1/cycles` answer
  theirs. Each record carries a `version`, a hash of its settings. `POST` to the same path adds
  one. `PUT <path>/<name>` replaces its settings whole and sends that `version` back. `DELETE
  <path>/<name>?version=` removes it. A `PUT` or `DELETE` naming a version that another write
  moved past is refused with 409, and one naming none with 428. A `POST` of a name that holds
  other settings is refused with 409. Each write is checked against the whole register it would
  leave. A name holding a `/` is refused, because a set and a delete name the record in a path.
  `doit pursuits create`, `set` and
  `delete` are those writes. `schemas/pursuit-records.schema.json`, `pile-records.schema.json` and
  `cycle-records.schema.json` are the shapes of the reads.
- **A document save names the version it loaded.** `GET /api/v1/documents/<name>` answers a
  `version`, a hash of the text, and a template answers the empty string. A `PUT` sends it back
  beside the text. The service refuses a version that another save moved past with 409, naming the
  version held, and a save naming none with 428. So two writers, such as a terminal and a page,
  never overwrite each other unseen. A save of the text already held succeeds whatever version it
  names. So a save sent again after a lost answer is answered 200, with the same `version` and
  `changed: false`. `schemas/document.schema.json` is the shape of the read. The pursuits
  document is every pursuit, pile and cycle rendered as one text. Its `version` covers all of
  them and the tracked week, so its save is refused where any of them changed since the load.
- **The tracked week is one record, set the same way.** `GET /api/v1/tracked-week` answers its
  hours, its `taken` rows, its `habits_inside`, its `budget_minutes` and a `version`, a hash of
  those values. `PUT` replaces it whole and sends that `version` back, refused with 409 and 428 as
  a document save is. `doit tracked-week set` reads it, changes the fields its flags name, and
  sends the rest as it read them. A set refuses a `habits_inside` row it adds or changes whose
  pursuit the register lacks. A held row whose pursuit a register save renamed or removed rides
  along unrefused, counts its habit on its own, and is named in `habits_inside_missing_pursuit`.
  `GET /api/v1/tracked-week` also answers `forecast_day_minutes`, the forecast's day, worked out
  at the read. `forecast_day_source`, `forecast_day_failed` and `forecast_day_text` say where it
  came from. `schemas/tracked-week.schema.json` is the shape of the read.
  `GET /api/v1/history/tracked_week` is every version it held, with its stored fields alone.
- **The fit and the week are computed views.** `GET /api/v1/fit` prices the week, and each
  `?amount=<goal>=<n>` prices a goal at `n` without writing it. `?scenario=<name>` prices a saved
  scenario as adopting it would put it in force, and names it in `scenario`. `GET /api/v1/week` answers each
  goal's period and each uncovered pursuit's week, and closes each period that has ended. The
  shapes are `schemas/week-fit.schema.json` and `schemas/week.schema.json`.
- **Goals and their periods are records, written on the version they were read at.**
  `GET /api/v1/goals` answers every goal with its `version`, the period it stands in now, and its
  period that waits. `GET /api/v1/goals/{name}` adds the readings, and `?amount=` repeats to add a
  row. `GET /api/v1/goals/periods` answers each period that waits, with the amount `recalculate`
  would set and its goal's `goal_version`. `GET /api/v1/goals/history` answers every change, and
  `GET /api/v1/goals/{name}/versions` each saved version of one goal. `PUT /api/v1/goals/{name}` takes the
  settings whole, `POST /api/v1/goals/{name}/end` ends a goal, and
  `POST /api/v1/goals/{name}/periods/{starts_on}` answers a review. A period's answer and the
  goal's new amount land in one transaction. Each write sends the goal's `version` back, refused
  with 409 and 428 as a document save is. An answer to a period that no longer waits is refused
  with 409. `history` and `periods` are routes under `/api/v1/goals`, so no goal takes either name.
  `schemas/goal-records.schema.json`,
  `goal-readings`, `goal-periods` and `goal-history` are the shapes of the reads.
- **Scenarios are texts, written on the version they were read at, and adopted on the plan they
  showed.** `GET /api/v1/scenarios` lists them, and `GET /api/v1/scenarios/{name}` answers one's text
  and `version`, each goal read, its sixty months, and its `adoption`: what adopting it writes, with
  a `plan_version`. `PUT /api/v1/scenarios/{name}` takes `{text, version}`, and `DELETE` takes
  `?version=`, each refused with 409 and 428 as a document save is. A delete keeps every version at
  `GET /api/v1/scenarios/{name}/history`. `GET /api/v1/scenarios/compare` repeats `?scenario=`.
  `POST /api/v1/scenarios/{name}/adopt` takes `{version, plan_version}` and writes every end, every
  goal and the tracked week in one transaction. A refused plan, or a version that moved, answers 409
  and writes nothing, and a plan already in force answers `changed: false`. `compare` is a route
  under `/api/v1/scenarios`, so no scenario takes that name. `schemas/scenario.schema.json`,
  `scenario-list`, `scenario-compare`, `scenario-history` and `scenario-writes` are the shapes.
- **`GET /api/v1/history` is how the goals and their periods, the pursuits, the tracked week and
  the scenarios moved**, oldest first. Each row names a goal, a pursuit or a scenario by its name,
  or the tracked week, and says the change in words. A pursuit's row says when a goal began or
  stopped pacing it, at the start and stop of the goal's stretch, so a goal's first stretch starts
  on its first period's first day. A scenario's row names a save by the `number` that
  `GET /api/v1/scenarios/{name}/history` gives its version. A row's `kind` is an open set, so a
  later kind arrives with no new version, and a reader shows a kind it does not know as its words.
  `schemas/change-history.schema.json` is its shape.
- **The journal is an event log, and the views are read models of it.** A write appends an entry
  and never edits one. Every view replays the log.
- **Apps are read over HTTP, with the service's own credential.** Each app is asked as a
  client-credentials client. Its scopes are that app's `*_SCOPES` tuple in
  `api/src/doit_api/settings.py`: every read the service makes of the app, and each write it
  passes on for a person. ingestion's placements and drops are such writes. The service posts
  them with its own token and names the person's login in the body. A source names an adapter,
  and the adapter name selects the HTTP read. A pursuit's `resolve` and `evidence` name an app, a path and a query,
  and the register refuses either written as a command:

  ```yaml
  resolve:
    app: life
    path: /tasks
    query: {limit: 3}
  ```

  A read that fails becomes the reason on its lane or row, and the service logs it at error as
  `source_failed` with the source's name.
- **A forecast is taken on an interval inside the process**, every `DOIT_API_FORECAST_INTERVAL`.
- **The desk panel view answers every part of the desk nudge's panel, at the version the watch
  asks for.** `GET /api/v1/desk-panel-view` computes each part with the root package's rules in
  `doit.desk_panel`. With `schema_version=2` it answers the condensed parts that the panel page
  draws: the suggestion with its choices and usual minutes, the nudge's answers, a chip for each
  pursuit, the task rows of each pursuit that writes through, a chip for each habit, each checklist
  habit with its items, and the due lanes that are neither pursuits nor habits. It carries no
  figure of what today asks, because the panel shows no goal or bar.
  `schemas/desk-panel-view.schema.json` is its contract. With no `schema_version` it answers
  version 1, the whole parts with today's figures, which a watch released before version 2 reads.
  `schemas/desk-panel-view-v1.schema.json` is that contract. Every row that a pick completes
  carries its key and what it completes, the same in both. With `draw=true` it draws as `/next`
  does. Without it, it reads the standing draw, and saves no draw and counts no offer.

Every `/api/v1` route answers a person's login, verified as an RFC 9068 access token from the
issuer. `/health`, `/ready` and `/.well-known/oauth-protected-resource` answer anyone.

Where `DOIT_API_WEB_CLIENT_SECRET` is set, the service also logs a browser in for the page, as the
issuer's confidential client `doit-web`, through
[pybrowserlogin](https://github.com/datapointchris/pybrowserlogin). It serves
`GET /api/auth/login`, the callback at `/api/auth/callback` and `POST /api/auth/logout`, and keeps
each session in its store. `/api/v1` then takes the session's cookie with an `X-CSRF: 1` header
beside a token. A request carrying a token is judged on the token alone. The login reads the
issuer in the background, so the service starts while the issuer is down. Only a login and its
callback wait for it. `/ready` reports it as `browser_login`: `ready`, `connecting` or `off`.
`GET /api/v1/documents` lists every document a person can edit, with `edited_by` and
`valid_from` null for one nobody has saved, and the page builds its links from that list.

The image is built from the repository root, because the service runs the root package:

```bash
docker build -f api/Dockerfile -t doit-api .
```

It reads its configuration from the environment and nowhere else:

| Variable | Holds |
| --- | --- |
| `DOIT_API_ISSUER` | The OIDC issuer whose tokens the API accepts. Required. |
| `DOIT_API_PUBLIC_URL` | The URL clients reach the API at. Required. |
| `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_USERNAME`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | The database and the login. The service's login reads and writes rows. `doit-api-migrate` logs in as the role that owns the schema. Required. |
| `TZ` | The zone "today" is computed in: the person's own. |
| `DOIT_API_FORECAST_INTERVAL` | How often a forecast is taken, as a whole number and one of `m`, `h` or `d`. Optional. |
| `DOIT_API_DRAW_LIFETIME` | How long a draw keeps answering `doit next`, in the same form. `15m` when unset. |
| `DOIT_API_<APP>_URL`, `DOIT_API_<APP>_CLIENT_SECRET` | Each app the service reads, named as in `Settings.from_environment`. |
| `DOIT_API_GITHUB_CLIENT_ID`, `DOIT_API_GITHUB_PRIVATE_KEY` | The GitHub App the pull request lane reads through. |
| `DOIT_API_CLICKHOUSE_URL`, `_USER`, `_PASSWORD` | The account that reads desk check results. |
| `DOIT_API_WAREHOUSE_LOGS_URL` | The OTLP logs URL that each change to the store ships to. Unset, the store keeps every change. |
| `DOIT_API_WEB_CLIENT_SECRET` | The page's client secret at the issuer. Unset, no login route is mounted and only a token is admitted. |
| `DOIT_API_WEB_CLIENT_ID` | The page's client at the issuer. `doit-web` when unset. |

An app, GitHub or ClickHouse left unset is not an error at startup. Its lanes say which variable
is missing, so the service runs while a credential is on its way.

### On Kubernetes

Each release pushes `deploy/` to `oci://ghcr.io/datapointchris/doit/manifests:<version>`, with
each image named by digest. It holds two kustomize paths, applied in order:

- `migrate/` runs the Job `doit-migrate`, which runs `doit-api-migrate` from the API's image. Each
  migration the release holds runs against the database, signed in as the role that owns its
  schema. The Job's force annotation replaces it when a release changes its image.
- `app/` runs the API as a StatefulSet of one behind the Service `doit-api`. The forecast loop and
  the warehouse relay run inside the API's process, so a second pod would take each forecast and
  ship each change twice. The page runs as the Deployment `doit-web` behind the Service of the
  same name, from the image `ghcr.io/datapointchris/doit-web`.

The API refuses to start on a database whose newest migration is not this release's, so `app/`
waits for `migrate/` to finish.

The cluster supplies what the base leaves out:

- A ConfigMap and a Secret, both named `doit-api-settings`, holding the variables above. Each
  credential goes in the Secret.
- A Secret named `doit-api-github-app`, holding the two `DOIT_API_GITHUB_*` variables. It is
  optional. A pod started before it exists reads it once restarted.
- Two Secrets holding the five `POSTGRES_*` variables: `postgres` for the role that owns the
  schema, which the Job reads, and `postgres-app` for a role that reads and writes rows and
  changes no schema, which the API reads. The database sorts text by byte, as `LC_COLLATE` `C`
  does, so a read's order matches the order Python compares the same strings in. The first
  migration refuses any other.
- A route on the address `DOIT_API_PUBLIC_URL` names. It sends `/api` and
  `/.well-known/oauth-protected-resource` to `doit-api`, and every other path to `doit-web`.
- Where a forward-auth portal stands in front of that address, it lets two kinds of request
  through unasked: `/.well-known/oauth-protected-resource`, and each `/api/v1` request carrying a
  bearer token. A desk's `doit auth login` reads that document before it holds any token, and no
  CLI request carries the portal's cookie. Every other request meets the portal first, the page's
  login among them. Where the portal and the issuer are one provider, the service's login then
  completes without asking again.
  The page reads a 401 by its status alone, so a 401 from the portal sends a read to log in, as
  the service's does.
- Each NetworkPolicy the API's pod needs to reach the issuer and its sources. The page's pod
  reaches only the cluster's DNS.

The API's pod runs as uid 10024, and the page's as uid 10050. Each runs under the restricted Pod
Security profile, on a read-only root filesystem.

Each image is tagged `sha-<commit>`, by the first 12 characters of the last commit touching what
it holds, and `latest`. A release that changed nothing an image holds builds nothing for it, and
pins the one already published.

The release signs both images and the manifests with Sigstore, as this repository's release
workflow on `main`. Check a version before applying it:

```bash
cosign verify \
  --certificate-identity https://github.com/datapointchris/doit/.github/workflows/release.yml@refs/heads/main \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  ghcr.io/datapointchris/doit/manifests:<version>
```

## Where it writes

The service holds the documents and every record. A machine keeps these of its own, and the service
needs none of them.

- **Config** is `$XDG_CONFIG_HOME/doit/config.toml`. It names the service, its issuer and this
  machine's client, which `doit auth login` writes. The login's tokens are in the system keychain.
- **State** is `$XDG_STATE_HOME/doit/`. It holds any edit the service never took, and the desk
  nudge's clock and records.
- **Cache** is `$XDG_CACHE_HOME/doit/`. It holds what the shell's completion reads without asking
  the service, each rewritten by the command that fetches it. It also holds the desk
  nudge panel's rows, which the watch rewrites.
- **Runtime** is `$XDG_RUNTIME_DIR/doit/`, or `doit/` under logind's `/run/user/<uid>` or
  `$XDG_STATE_HOME` where that variable is unset. It holds `watch.sock`, where the desk nudge watch
  takes picks while it runs.
