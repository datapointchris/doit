"""The lanes `doit dashboard` shows, built by the service from each source's answer.

Answers "what is outstanding across everything?" in one glance: open tasks,
habits still due, what you're learning, what you're reading, maintenance due, the
next project items, and what's approaching. Development issues are left out:
they are mostly an agent's queue, and are read in the tracker that holds them.

Lanes, not a merged list. Each lane is independently ordered by its own backend
and you pick one by time and energy — there is no cross-source ranking, no
scoring, and no metrics, because a single ordering over unlike things would be
invented rather than meaningful.

`doit next` is the sibling that does rank across everything, and it is allowed to
because it is not inventing the ordering — it scores each pursuit by a delay cost
you declared and a focus you stated. Nothing here should grow toward that: this is the read of what is
outstanding, that is the decision about the next hour.

Every row names a thing you could act on. A lane that can only report structure
(a track's current unit, a maintenance entry's slug) states it as context or
resolves it to the underlying resource instead of spending a row on it.

This shapes lanes and ranks nothing. Every backend owns its own domain rules
(which book is next, which habit is due today, when a review item is overdue);
this module only shapes what they return. That is why it knows no app's
semantics. doit's service runs the functions here over each app's answer and
over its own review register, whose rows are the ones `doit review list --json`
prints, so the backend still owns due-ness and nothing here re-derives a
schedule.

`is_due_row` below therefore mirrors `doit.cadence.is_due` rather than importing
it. Inside one package that reads as removable duplication. It is not: backends
own due-ness, and the day this file imports the cadence module is the day the
dashboard starts re-deriving a schedule a backend already computed.

Not to be confused with `fleet info`, which is the dev brief across *repos* for
a coding session. Same plumbing, different audience.
"""

import datetime as dt
import shlex
from dataclasses import dataclass
from dataclasses import field
from itertools import chain
from urllib.parse import urlsplit

from doit import lanes as lanemodel
from doit import pursuits
from doit import sources
from doit.lanes import GridCell
from doit.lanes import Lane as LaneView
from doit.lanes import Row
from doit.lanes import Urgency
from doit.lanes import unavailable
from doit.render import first_sentence
from doit.render import join_context

# The dashboard is a glance: three rows a lane, or ten when you asked for that
# one lane specifically. Grids are exempt — see LaneView.
ROW_CAP = 3
FOCUSED_ROW_CAP = 10

# Lanes whose useful unit is bigger than the default. Tasks is the list you
# actually pick from. Learning rows a study plan's head, every started resource
# and then what follows, which three rows would cut short. Upcoming holds what
# is owed above what is next, and three owed trips would hide every date ahead.
LANE_ROW_CAPS = {'tasks': 5, 'learning': 5, 'upcoming': 8}

# The newest `life overview` schema that this build understands. A newer one is
# reported rather than half-read, because life and this service release apart.
# v3 task rows carry no priority; a row's position in the list is its rank.
# v4 holds no issues section, because the tracker is slate's.
# v5 holds no project_items section, because projects are the projects app's.
# v6 holds no articles section, because the articles list is the content library's.
LIFE_SCHEMA_VERSION = 6

# The adapter whose source reads the content library's articles list.
CONTENT_LIBRARY_ARTICLES = 'content-library-articles'

# The `GET /overview` schema of nomad's API this build understands. A newer one
# is reported the same way.
NOMAD_SCHEMA_VERSION = 1

UPCOMING = 'upcoming'

# One feedback lane per app, named for the app, and never one combined across apps.
MESO_FEEDBACK = 'meso - feedback'

# The lane of items that wait in ingestion on a person's placement, and its adapter.
INGESTION_REVIEW = 'ingestion-review'
INGESTION_REVIEW_SCHEMA_VERSION = 4

# The reasons a row names before the guess, because the guess alone reads as a side that only waits on a person's yes.
INGESTION_LEADING_REASONS = ('gate-would-drop', 'note-unclear', 'rule-would-hide')

# How a person decides a waiting item, from the key its row's handle prints.
INGESTION_PLACE = 'doit ingestion items place <key> <destination>'
INGESTION_DROP = 'doit ingestion items drop <key>'

# How many of a queue to list; the rest of the pile is a count in the heading.
QUEUE_ROWS = 3

# Past a season out an exact day count stops meaning anything, so the relative
# label switches unit rather than switching format.
RELATIVE_DAYS_LIMIT = 90


def life_context(results: dict[str, sources.Result], sections: tuple[str, ...]) -> tuple[dict | None, str]:
    """The life payload plus any reason the given sections are degraded.

    A payload is refused outright only when the call failed or its schema is
    newer than this build understands. A section-keyed warning still returns the
    payload: that lane degrades, the rest of the snapshot does not.
    """
    result = results.get('life')
    if result is None or result.payload is None:
        return None, sources.reason('life', result)

    payload = result.payload
    if not isinstance(payload, dict):
        return None, 'life returned unreadable --json output'

    version = payload.get('schema_version', 0)
    if version > LIFE_SCHEMA_VERSION:
        return None, f'life overview schema v{version} is newer than this dashboard — update doit'

    for warning in payload.get('warnings') or []:
        if warning.get('section') in sections:
            return payload, warning.get('message', '')
    return payload, ''


def plural(count: int, noun: str) -> str:
    return f'{count} {noun}' if count == 1 else f'{count} {noun}s'


def clean(text: str | None) -> str:
    """Collapse a stored string onto one line.

    A backend can store text carrying newlines and tabs, such as a title scraped
    from a page, and those would break the row's alignment and its clip width.
    """
    return ' '.join((text or '').split())


def view_handle(command: str, item: dict, key: str = 'id') -> str:
    """What to type to see one row in full.

    Every backend here has a `view` verb, and it is the right one for a glance:
    it is the read, so a dashboard never puts a write in front of you, and it is
    uniform across the namespaces so the column means one thing everywhere. Empty
    when the backend gave no id, because a handle that would fail is worse than
    no handle — it reads as something you can run.

    `key` exists for project items, whose id is a UUID that would run to sixty
    columns. They carry a short `number` alongside it, and `projects` takes
    either.
    """
    identifier = item.get(key)
    return f'{command} {identifier}' if identifier else ''


def source_host(url: str) -> str:
    """The site an article came from.

    Three hundred unread titles say what to read and nothing about where it is or
    who wrote it, and the host is the one field that separates a vendor blog post
    from a paper without opening either.
    """
    host = urlsplit(url or '').netloc
    return host.removeprefix('www.')


def describe(title: str, detail: str | None) -> str:
    """A row's own words plus the gist of whatever note the backend carries,
    because a bare title like "Glove 80" names a thing without saying what to do
    with it.

    The gist, not the note: an item's notes hold the reasoning, the rejected
    alternatives and the pre-flight checks, and flattening all of that into a row
    that then gets clipped ends the line in the middle of the second paragraph.
    """
    detail = first_sentence(detail)
    return f'{title} — {detail}' if detail else title


def build_tasks_lane(results: dict[str, sources.Result], today: dt.date) -> LaneView:
    payload, reason = life_context(results, ('tasks',))
    if payload is None:
        return unavailable('tasks', 'TASKS', reason)

    section = payload.get('tasks') or {}
    items = section.get('items') or []
    total = section.get('total', len(items))
    # life sends tasks in queue order, pinned first, so a row's position is its
    # rank. `#3` rather than a bare `3`: in a gutter that elsewhere holds words,
    # a lone numeral reads as a row number. The position is not the id, so the
    # handle is what you act on.
    rows = [
        Row(
            'pin' if task.get('pinned') else f'#{position}',
            describe(task.get('name', ''), task.get('notes', '')),
            task.get('category', ''),
            handle=view_handle('life tasks show', task),
        )
        for position, task in enumerate(items, start=1)
    ]
    return LaneView(
        name='tasks',
        title='TASKS',
        meta=f'{total} open',
        rows=rows,
        total=total,
        hints=['life tasks list'],
        reason=reason,
    )


def habit_completion_argv(habit_id: str) -> list[str]:
    """The command that completes one habit in life, as an argv.

    The habits lane's hint is built from it. The desk nudge's `habitProgram`, in
    `cli/internal/desknudge`, builds the same argv for a pick in Go, so a change
    here is made there too.
    """
    return ['life', 'habits', 'complete', habit_id]


def build_habits_lane(results: dict[str, sources.Result], today: dt.date) -> LaneView:
    payload, reason = life_context(results, ('habits',))
    if payload is None:
        return unavailable(lanemodel.HABITS, 'HABITS', reason)

    section = payload.get('habits') or {}
    due = section.get('due_today') or []
    done = section.get('completed_today') or []
    current_total = section.get('current_total', len(due) + len(done))

    # Every current habit is due every day, so the useful view is the whole set
    # with the finished ones ticked off — not a ranked excerpt. Both halves arrive
    # from life in habit-id order, and merging them on that id keeps a habit in the
    # same place all day, so ticking one off never shuffles the rest.
    #
    # Only the outstanding ones carry an id in the cell: a completion record
    # identifies the completion, not the habit, and a finished habit needs no
    # handle anyway. What the record does carry is when it happened.
    entries = [(habit, False) for habit in due] + [(habit, True) for habit in done]
    entries.sort(key=lambda entry: habit_sort_key(entry[0], entry[1]))
    grid = [
        GridCell(habit.get('name', ''), True, done_at=str(habit.get('complete_date') or ''))
        if completed
        else GridCell(habit.get('name', ''), False, str(habit.get('id', '')))
        for habit, completed in entries
    ]

    return LaneView(
        name=lanemodel.HABITS,
        title='HABITS',
        meta=f'{len(done)} of {current_total} done today',
        grid=grid,
        hints=[' '.join(habit_completion_argv('<id>'))],
        reason=reason,
    )


def habit_sort_key(habit: dict, completed: bool) -> tuple[int, int]:
    """Where a board row sits, by the id of the habit it stands for.

    A completion names its habit in `habit_id`, while a due row is the habit and
    carries `id`. A completion with neither — a legacy row, or one whose habit was
    deleted — has no habit to place it by, so the first element sends it to the end.
    """
    habit_id = habit.get('habit_id') if completed else habit.get('id')
    if not isinstance(habit_id, int):
        return (1, 0)
    return (0, habit_id)


def build_books_lane(results: dict[str, sources.Result], today: dt.date) -> LaneView:
    payload, reason = life_context(results, ('books',))
    if payload is None:
        return unavailable('books', 'BOOKS', reason)

    section = payload.get('books') or {}
    reading = section.get('reading') or []
    next_up = section.get('next_up') or []

    rows = round_robin(
        [book_row('reading', book) for book in reading],
        [book_row('next', book) for book in next_up[:QUEUE_ROWS]],
    )
    # The queue size comes from the backend's own total, never from the handful
    # of rows built here — life's --limit would otherwise decide what the heading
    # claims the pile is.
    queued = section.get('next_up_total', len(next_up))
    return LaneView(
        name='books',
        title='BOOKS',
        meta=f'{len(reading)} reading · {queued} queued',
        rows=rows,
        total=len(reading) + queued,
        hints=['life books list --ownership owned'],
        reason=reason,
    )


def book_row(label: str, book: dict) -> Row:
    return Row(label, clean(book.get('title', '')), clean(book.get('author', '')), handle=view_handle('life books show', book))


def build_articles_lane(results: dict[str, sources.Result], today: dt.date) -> LaneView:
    """The content library's articles list: what is being read, then the newest unread."""
    result = results.get(CONTENT_LIBRARY_ARTICLES)
    if result is None or not isinstance(result.payload, dict):
        return unavailable('articles', 'ARTICLES', sources.reason(CONTENT_LIBRARY_ARTICLES, result))

    section = result.payload
    reading = section.get('reading') or []
    unread = section.get('unread') or []
    unread_total = section.get('unread_total', len(unread))

    rows = [article_row('reading', article) for article in reading]
    rows += [article_row('next', article) for article in unread[:QUEUE_ROWS]]
    return LaneView(
        name='articles',
        title='ARTICLES',
        meta=f'{unread_total} unread{article_reading(section, today)}',
        rows=rows,
        total=unread_total + len(reading),
        hints=['content-library lists show articles --state unread'],
        reason=sources.first_line(result.stderr),
    )


def article_reading(section: dict, today: dt.date) -> str:
    """Whether the pile is moving, appended to the unread count.

    Three states rather than one number, because the useful fact changes with the
    answer. Reads inside the window are a rate. None inside it makes the date the
    only thing worth saying, and it is the case the lane exists for. Nothing ever
    read leaves the count to speak for itself — a bare "0 read" says less than the
    backlog already did.

    Both fields are read defensively, so a payload carrying neither shows the
    unread count alone.
    """
    read_recently = section.get('read_last_30_days')
    if read_recently:
        return f' · {read_recently} read in 30d'
    last = section.get('last_read_at')
    elapsed = days_away_from(last, today) if last else None
    if elapsed is None:
        return ''
    return f' · last read {pursuits.format_elapsed(elapsed)}'


def days_away_from(timestamp: str, today: dt.date) -> float | None:
    """Days between a stamp and today, for the elapsed formatter."""
    try:
        return float((today - dt.date.fromisoformat(str(timestamp)[:10])).days)
    except ValueError:
        return None


def article_row(label: str, article: dict) -> Row:
    return Row(
        label,
        clean(article.get('title', '')),
        source_host(article.get('url', '')),
        handle=view_handle('content-library items show', article, key='key'),
    )


def build_projects_lane(results: dict[str, sources.Result], today: dt.date) -> LaneView:
    """The focus project and its items, as `projects next` picks them.

    Projects are worked one at a time, so the meta names the focus once and the
    rows are its queue. A document with no `project` field names each row's own.
    """
    result = results.get('projects')
    if result is None or not isinstance(result.payload, dict):
        return unavailable('projects', 'PROJECTS', sources.reason('projects', result))

    section = result.payload
    reason = ''
    next_items = section.get('next') or []
    blocked = section.get('blocked') or []
    next_total = section.get('next_total', len(next_items))
    blocked_total = section.get('blocked_total', len(blocked))
    focus = section.get('project') or {}

    rows = [project_item_row('next', item, focus) for item in next_items]
    rows += [project_item_row('blocked', item, focus) for item in blocked]
    counts = f'{next_total} next · {blocked_total} blocked'
    return LaneView(
        name='projects',
        title='PROJECTS',
        meta=join_context([focus.get('name'), counts]),
        rows=rows,
        total=next_total + blocked_total,
        hints=['projects next'],
        reason=reason,
    )


def project_item_row(label: str, item: dict, focus: dict) -> Row:
    """The item, what it means, and where the work lands.

    The repo comes first because it is the one word that says where you would go
    to do this; the projects follow because they say which effort it serves. The
    focus project is named in the lane's meta, so a row names only the other
    projects it also sits in. Either field can be absent: an errand has no repo,
    and an older overview omits membership entirely.
    """
    projects = [project.get('name', '') for project in item.get('projects') or [] if not focus or project.get('id') != focus.get('id')]
    where = join_context([item.get('repo'), *projects])
    return Row(
        label,
        describe(item.get('title', ''), item.get('notes', '')),
        where,
        handle=view_handle('projects items show', item, key='number'),
    )


@dataclass(frozen=True)
class UpcomingShare:
    """What one source adds to the upcoming lane, each row beside the key it sorts on.

    `available` is False where the source gave no rows to add, and `reason` says
    why. A share that answered can still carry a reason for a part it could not read.
    """

    dated_rows: list[tuple[tuple[str, str], Row]] = field(default_factory=list)
    meta: str = ''
    total: int = 0
    hints: tuple[str, ...] = ()
    reason: str = ''
    available: bool = True


def life_upcoming(results: dict[str, sources.Result], today: dt.date) -> UpcomingShare:
    payload, reason = life_context(results, ('countdowns', 'events'))
    if payload is None:
        return UpcomingShare(reason=reason, available=False)

    countdowns = payload.get('countdowns') or {}
    events = payload.get('events') or {}

    # An event's venue is where it is, which is most of what you want from a row
    # about somewhere you have to be; a countdown has only its notes.
    entries = []
    for countdown in countdowns.get('items') or []:
        text = describe(countdown.get('name', ''), countdown.get('notes', ''))
        entries.append((countdown.get('due_date', ''), text, view_handle('life countdowns show', countdown)))
    for event in events.get('items') or []:
        text = describe(event.get('name', ''), event.get('venue') or event.get('notes', ''))
        entries.append((event_date(event.get('date', '')), text, view_handle('life events show', event)))

    # The gutter always answers "how far away", the note always answers "which
    # day". Which kind of entry it is says nothing about what you would do next,
    # so it does not earn the column — the handle names it anyway.
    dated_rows = [
        ((due, ''), Row(relative_day(due, today), text, calendar_day(due), day_urgency(due, today), handle))
        for due, text, handle in entries
    ]
    countdown_total = countdowns.get('total', 0)
    event_total = events.get('total', 0)
    return UpcomingShare(
        dated_rows=dated_rows,
        meta=f'{plural(countdown_total, "countdown")} · {plural(event_total, "event")}',
        total=countdown_total + event_total,
        hints=('life countdowns list', 'life events list'),
        reason=reason,
    )


def nomad_upcoming(results: dict[str, sources.Result], today: dt.date) -> UpcomingShare:
    """Every planned trip at month grain. A trip with no month sits in `queued`, which this never reads.

    nomad judged `past_its_month` in its own zone against `as_of_month`, so that
    mark decides what is owed, and `as_of_month` only says how far away a month is.
    """
    result = results.get('nomad')
    if result is None or result.payload is None:
        return UpcomingShare(reason=sources.reason('nomad', result), available=False)

    payload = result.payload
    if not isinstance(payload, dict):
        return UpcomingShare(reason='nomad answered with an overview this dashboard cannot read', available=False)

    version = payload.get('schema_version', 0)
    if version > NOMAD_SCHEMA_VERSION:
        return UpcomingShare(reason=f'nomad overview schema v{version} is newer than this dashboard — update doit', available=False)

    scheduled = payload.get('scheduled') or {}
    as_of_month = str(payload.get('as_of_month') or '')
    owed = scheduled.get('past_its_month_total', 0)
    warnings = [
        f'nomad: {warning.get("message", "")}' for warning in payload.get('warnings') or [] if warning.get('section') == 'scheduled'
    ]
    return UpcomingShare(
        dated_rows=[trip_entry(trip, as_of_month, today) for trip in scheduled.get('items') or []],
        meta=join_context([plural(scheduled.get('total', 0), 'trip'), f'{owed} owed' if owed else '']),
        total=scheduled.get('total', 0),
        hints=('nomad trips list',),
        reason='; '.join(warnings),
    )


def trip_entry(trip: dict, as_of_month: str, today: dt.date) -> tuple[tuple[str, str], Row]:
    """One trip as a row, and the key that places it among rows carrying a whole date.

    A trip has no day, so it sorts at the first of its month or at today,
    whichever is later, and after any row dated that same day. An owed trip then
    stays under what falls today, which `doit today` would otherwise cut to make
    room for it.
    """
    month = str(trip.get('planned_date') or '')
    owed = bool(trip.get('past_its_month'))
    row = Row(
        trip_distance(month, as_of_month, owed),
        describe(trip.get('name', ''), trip.get('notes', '')),
        calendar_month(month),
        Urgency.OVERDUE if owed else Urgency.NONE,
        view_handle('nomad trips show', trip),
    )
    return (max(month, today.isoformat()), month), row


def month_number(month: str) -> int | None:
    """A YYYY-MM month as a count of months, or None for anything else."""
    try:
        parsed = dt.datetime.strptime(month, '%Y-%m')
    except ValueError:
        return None
    return parsed.year * 12 + parsed.month


def trip_distance(month: str, as_of_month: str, owed: bool) -> str:
    """The gutter word for a trip, at month grain, in the words `relative_day` uses for a day."""
    planned, current = month_number(month), month_number(as_of_month)
    if planned is None or current is None:
        return 'owed' if owed else month
    away = planned - current
    if owed:
        return f'{-away}mo owed'
    return f'in {away}mo' if away else 'this month'


def calendar_month(month: str) -> str:
    try:
        return dt.datetime.strptime(month, '%Y-%m').strftime('%b %Y')
    except ValueError:
        return month


UPCOMING_SHARES = {'life': life_upcoming, 'nomad': nomad_upcoming}


def build_upcoming_lane(results: dict[str, sources.Result], today: dt.date) -> LaneView:
    """One timeline over whichever sources `results` holds, each failing on its own.

    A source that could not answer costs its own rows and adds its reason. The
    lane is unavailable only when no source gave it anything to show.
    """
    shares = [share(results, today) for source, share in UPCOMING_SHARES.items() if source in results]
    reason = '; '.join(share.reason for share in shares if share.reason)
    answered = [share for share in shares if share.available]
    if not answered:
        return unavailable(UPCOMING, UPCOMING.upper(), reason)

    dated_rows = sorted(chain.from_iterable(share.dated_rows for share in answered), key=lambda entry: entry[0])
    return LaneView(
        name=UPCOMING,
        title=UPCOMING.upper(),
        meta=' · '.join(share.meta for share in answered),
        rows=[row for _, row in dated_rows],
        total=sum(share.total for share in answered),
        hints=list(chain.from_iterable(share.hints for share in answered)),
        reason=reason,
    )


def upcoming_joined(collected: list[LaneView], registry: sources.Registry, results: dict[str, sources.Result]) -> list[LaneView]:
    """`collected` with every source's upcoming lane as one, in the place of the first.

    An adapter reads one source, so each builds a lane holding its own rows. The
    join happens here, where both answers are in hand. It is this one lane's, and
    not a merge of same-named lanes: a lane name keeps meaning one source's lane
    everywhere else.
    """
    feeding = {
        source.adapter: results[source.id]
        for source in registry.sources.values()
        if source.adapter in UPCOMING_SHARES and (not source.lanes or UPCOMING in source.lanes)
    }
    if len(feeding) < 2:
        return collected
    position = next(index for index, lane in enumerate(collected) if lane.name == UPCOMING)
    others = [lane for lane in collected if lane.name != UPCOMING]
    return [*others[:position], build_upcoming_lane(feeding, dt.date.today()), *others[position:]]


def build_learning_lane(results: dict[str, sources.Result], today: dt.date) -> LaneView:
    result = results.get('learning')
    if result is None or not isinstance(result.payload, dict):
        return unavailable('learning', 'LEARNING', sources.reason('learning', result))

    payload = result.payload
    # The source turns a part it could not read into a warning and exits 0, so an empty lane would read as nothing to study.
    warnings = '; '.join(w.get('message', '') for w in payload.get('warnings') or [] if w.get('message'))

    # The rows are the plan's own head, in its order: every started resource,
    # then what the plan draws after them, five in all. A source older than
    # plan_head prints none, and an empty lane would read as nothing to study.
    head = payload.get('plan_head')
    if head is None:
        return unavailable('learning', 'LEARNING', warnings or 'the source predates plan_head; update its CLI')
    rows = [plan_entry_row(entry) for entry in head]
    started = sum(1 for entry in head if entry.get('started'))
    meta = f'{started} started · {len(head) - started} next'

    if warnings and not rows:
        return unavailable('learning', 'LEARNING', warnings)
    return LaneView(
        name='learning',
        title='LEARNING',
        meta=meta,
        rows=rows,
        total=len(rows),
        hints=['learning overview'],
        reason=warnings,
    )


def build_training_lane(results: dict[str, sources.Result], today: dt.date) -> LaneView:
    """meso's cycles, as the training that is currently prescribed.

    Named for the training rather than for meso, which is the tool that supplies
    it. A lane name is typed at `--lane` and printed as the header, so it is the
    same word in both places and `meso` stays the source id it already is.

    Rows are workouts rather than cycles, because a cycle is a plan and a workout
    is the thing you can go and do — the same reason the learning lane rows
    resources rather than track units.

    A cycle nearing or past its target date is the one exception. Its lateness
    is a fact about the cycle, so it gets a single row ahead of the cycle's
    workouts. Stamped on every workout instead, it would paint one you did
    yesterday as overdue as one you never started.

    What was already performed is deliberately absent. A dashboard lane says
    what is outstanding, and a session is the opposite of outstanding.
    """
    result = results.get('meso')
    if result is None or not isinstance(result.payload, list):
        return unavailable('training', 'TRAINING', sources.reason('meso', result))

    rows = []
    active = 0
    prescribed = 0
    for cycle in result.payload:
        if not isinstance(cycle, dict) or cycle.get('status') != 'active':
            continue
        active += 1
        target_row = cycle_target_row(cycle, today)
        if target_row is not None:
            rows.append(target_row)
        for workout in cycle.get('workouts') or []:
            if not isinstance(workout, dict):
                continue
            prescribed += 1
            rows.append(
                Row(
                    label=str(workout.get('phase') or 'do'),
                    text=str(workout.get('workout_name') or ''),
                    note=performed_note(workout, today),
                    handle=f'meso workouts show {workout.get("workout_id")}',
                )
            )

    plural = '' if active == 1 else 's'
    return LaneView(
        name='training',
        title='TRAINING',
        meta=f'{active} cycle{plural} active · {prescribed} prescribed',
        rows=rows,
        total=len(rows),
        hints=['meso cycles list', 'meso sessions list'],
    )


# How close a cycle's target date comes before the lane starts naming it.
CYCLE_DUE_DAYS = 14


def cycle_target_row(cycle: dict, today: dt.date) -> Row | None:
    """The cycle's target date as one row, once it is near or past.

    A cycle with its date well ahead, or none at all, says nothing outstanding,
    so it gets no row. meso's overview carries no cycle id, so the handle is the
    listing that shows every cycle's dates.
    """
    target = cycle.get('target_date')
    if not isinstance(target, str):
        return None
    remaining = days_away(target, today)
    if remaining is None or remaining > CYCLE_DUE_DAYS:
        return None
    return Row(
        label='target',
        text=str(cycle.get('name') or ''),
        note=relative_day(target, today),
        urgency=Urgency.OVERDUE if remaining < 0 else Urgency.DUE,
        handle='meso cycles list',
    )


def performed_note(workout: dict, today: dt.date) -> str:
    """When a prescribed workout was last done, ahead of how often it is asked for.

    The day leads, so a narrow pane clips the frequency rather than the date. A
    null `last_performed_on` is a workout never performed. A payload without the
    field comes from an app release older than it, and keeps the frequency alone
    rather than calling every workout `never`.
    """
    frequency = str(workout.get('frequency') or '')
    if 'last_performed_on' not in workout:
        return frequency
    last = workout['last_performed_on']
    when = pursuits.format_elapsed(days_away_from(last, today) if last else None)
    return f'{when} · {frequency}' if frequency else when


def meso_adapter(result: sources.Result) -> list[LaneView]:
    """meso's cycle model, as one lane. Named for the source it reads, like every
    other adapter, because `adapter:` in the sources document answers "whose model is
    this" — the lane it builds is named for its subject instead."""
    return [build_training_lane({'meso': result}, dt.date.today())]


def meso_feedback_adapter(result: sources.Result) -> list[LaneView]:
    """What is open in meso's feedback, newest first as meso lists it. The bodies are read in meso."""
    payload = result.payload
    if not isinstance(payload, list):
        return [unavailable(MESO_FEEDBACK, MESO_FEEDBACK.upper(), sources.reason('meso-feedback', result))]

    today = dt.date.today()
    rows = [
        Row(
            relative_day(event_date(str(item.get('created_at') or '')), today),
            first_sentence(item.get('body')),
            str(item.get('context_path') or ''),
            handle=view_handle('meso admin feedback show', item),
        )
        for item in payload
    ]
    return [
        LaneView(
            name=MESO_FEEDBACK,
            title=MESO_FEEDBACK.upper(),
            meta=f'{len(rows)} open',
            rows=rows,
            total=len(rows),
            hints=['meso admin feedback list'],
            omit_when_empty=True,
        )
    ]


class UnreadableReview(ValueError):
    """An answer to ingestion's `GET /review` in a shape or schema_version this doit does not read."""


def checked_review(payload: object) -> list[dict]:
    """The items of ingestion's review answer, refused where it carries no `items` list or a schema_version newer than this doit reads.

    The review lane and the ingestion pile both read through here, so the pile
    never counts an answer that the lane refuses.
    """
    if not isinstance(payload, dict) or not isinstance(payload.get('items'), list):
        raise UnreadableReview('ingestion answered its review queue in a shape this doit does not read')
    version = payload.get('schema_version', 0)
    if version > INGESTION_REVIEW_SCHEMA_VERSION:
        raise UnreadableReview(f'ingestion review schema v{version} is newer than this doit reads — update doit')
    return [item for item in payload['items'] if isinstance(item, dict)]


def review_pile(payload: object) -> list[object]:
    """When each item of a checked review answer began to wait, refused where an item carries no `waiting_since_ts`."""
    waiting = [item.get('waiting_since_ts') for item in checked_review(payload)]
    if not all(waiting):
        raise UnreadableReview('ingestion answered a review item with no waiting_since_ts')
    return waiting


def ingestion_review_adapter(result: sources.Result) -> list[LaneView]:
    """The items that wait in ingestion on a person's placement, the longest waiting first as ingestion lists them.

    A row is the item's zone, its title, and the quality gate's guess wherever
    ingestion gives one, else why the item waits. Its handle is the item's
    key, which `doit ingestion items place` and `drop` take. A child's key
    ends in `#<n>`, which zsh's extendedglob reads as a pattern, so the handle
    is quoted for the shell.

    Where the item holds a note's draft, its title is followed by the draft's
    summary and idea, labeled as the draft. A model wrote them over the item's
    text, and a placement with no note takes them. A v1 answer carries no draft.
    """
    title = INGESTION_REVIEW.upper()
    try:
        items = checked_review(result.payload)
    except UnreadableReview as refusal:
        return [unavailable(INGESTION_REVIEW, title, sources.reason(INGESTION_REVIEW, result) or str(refusal))]
    rows = [
        Row(
            str(item.get('zone') or ''),
            review_item_text(item),
            waiting_note(item),
            handle=shlex.quote(str(item.get('key') or '')),
        )
        for item in items
    ]
    meta = f'{len(items)} waiting'
    if items:
        since = days_away_from(event_date(str(items[0].get('waiting_since_ts') or '')), dt.date.today())
        meta += f' · oldest {pursuits.format_elapsed(since)}'
    return [
        LaneView(
            name=INGESTION_REVIEW,
            title=title,
            meta=meta,
            rows=rows,
            total=len(items),
            hints=['ingestion review list', INGESTION_PLACE, INGESTION_DROP],
        )
    ]


def review_item_text(item: dict) -> str:
    """The item's title, then its note's draft as `draft: <summary's first sentence> · idea: <idea>` where it holds one."""
    title = clean(item.get('title')) or str(item.get('key') or '')
    draft = item.get('note_draft')
    if not isinstance(draft, dict):
        return title
    summary = first_sentence(str(draft.get('summary') or ''))
    idea = clean(str(draft.get('idea') or ''))
    shown = ' · '.join(part for part in (summary, f'idea: {idea}' if idea else '') if part)
    return f'{title} — draft: {shown}' if shown else title


def waiting_note(item: dict) -> str:
    """The quality gate's guess wherever ingestion gives one, as `personal 0.58`, else why the item waits.

    A guess under a leading reason keeps that reason before it, as `note-unclear · personal 0.40`. A
    `rule-would-hide` reason names the routing rule that would drop or place the item, as
    `rule-would-hide quiet-misc · personal 0.58`.
    """
    reason = str(item.get('reason') or '')
    named = reason
    rule = item.get('rule')
    if reason == 'rule-would-hide' and isinstance(rule, dict) and rule.get('name'):
        named = f'{reason} {rule["name"]}'
    guess = item.get('guess')
    if not isinstance(guess, dict):
        return named
    shown = f'{guess.get("side", "")} {float(guess.get("confidence") or 0):.2f}'
    return f'{named} · {shown}' if reason in INGESTION_LEADING_REASONS else shown


def nomad_adapter(result: sources.Result) -> list[LaneView]:
    """nomad's planned trips, as the upcoming lane. `source_lanes` joins it with life's where both are asked."""
    return [build_upcoming_lane({'nomad': result}, dt.date.today())]


def plan_entry_row(entry: dict) -> Row:
    """One resource from the plan's head, noted with the stream that draws it.

    A started one is `open` and the rest are `start`. The handle is the read
    verb rather than the URL the resource carries: a link is not something you
    type, and `view` prints it along with everything else the row had no room for.
    """
    label = 'open' if entry.get('started') else 'start'
    handle = view_handle('learning resources show', entry, key='resource_id')
    return Row(label, entry.get('title', ''), entry.get('stream_name') or '', handle=handle)


def build_maintenance_lane(results: dict[str, sources.Result], today: dt.date) -> LaneView:
    review = results.get('review')
    items = review.payload if review else None
    if not isinstance(items, list):
        return unavailable('maintenance', 'MAINTENANCE', sources.reason('doit review', review))

    # The register slug (`indy-reindex`) identifies a row to the tooling; what it
    # is for only exists in the description, so that is what gets shown — and the
    # register's own `command` is the handle, because a row saying "Re-index indy"
    # without saying `indy index` names the intent and withholds the act.
    labels = {register.block: register.row_label for register in lanemodel.REVIEW_REGISTERS}
    ranked: dict[str, list[tuple[tuple[int, int], Row]]] = {block: [] for block in labels}
    for item in items:
        block = item.get('block', 'items')
        if is_due_row(item) and block in ranked:
            ranked[block].append(maintenance_row(labels[block], item.get('desc') or item.get('id', ''), item, item.get('command', '')))

    # Ranked within a block, then interleaved across the two. One sort would put
    # every review above every lab, because a never-run row of either kind ranks
    # identically, so a heading reading "14 reviews · 16 labs due" would sit
    # above ten reviews and no lab at all.
    for group in ranked.values():
        group.sort(key=lambda entry: entry[0])
    rows = round_robin(*([row for _, row in group] for group in ranked.values()))
    counts = ' · '.join(plural(len(group), labels[block]) for block, group in ranked.items())
    return LaneView(
        name='maintenance',
        title='MAINTENANCE',
        meta=f'{counts} due',
        rows=rows,
        total=len(rows),
        hints=['doit review due'],
    )


def maintenance_row(label: str, text: str, item: dict, handle: str) -> tuple[tuple[int, int], Row]:
    """A row plus how late it is, paired so the lane can rank on the number the
    backend gave rather than on the sentence built from it — sorting the note
    text would put "12d overdue" above "3d overdue".

    Never-run leads: its lateness is not small but unbounded, since nothing has
    ever shown the task happening, so it is at least as neglected as anything
    carrying a real date. `doit review due` and `cadence.is_due` rank it the same
    way over the same data.

    Within never-run the shortest cadence leads, on `cadence_days` as the backend
    computed it — something wanted weekly and never once done has missed far more
    of its own cycles than something wanted twice a year. Without that tiebreak
    every never-run row ties, which on a fresh register is most of the lane
    ordered by nothing at all.
    """
    overdue = item.get('overdue')
    if overdue is None:
        return (0, item.get('cadence_days', 0)), Row(label, text, 'never run', Urgency.OVERDUE, handle)
    if overdue == 0:
        return (2, 0), Row(label, text, 'due today', Urgency.DUE, handle)
    return (1, -overdue), Row(label, text, f'{overdue}d overdue', Urgency.OVERDUE, handle)


def round_robin(*groups: list[Row]) -> list[Row]:
    """Order rows so every kind gets a slot before any kind gets a second one.

    The row cap is deliberately small, so a straight concatenation would let one
    kind fill the lane: three books in progress would hide what is next, which is
    the least useful ordering of exactly the same rows.
    """
    ordered = []
    for index in range(max((len(group) for group in groups), default=0)):
        for group in groups:
            if index < len(group):
                ordered.append(group[index])
    return ordered


def is_due_row(item: dict) -> bool:
    """A row is due when it has never been done, or is at/past its due date.

    Mirrors doit.cadence.is_due over the `overdue` field the backends already
    computed — the dashboard never re-derives a cadence itself. See the module
    docstring for why this is not the duplication it looks like.
    """
    overdue = item.get('overdue')
    return overdue is None or overdue >= 0


def event_date(timestamp: str) -> str:
    """The calendar date of an RFC3339 event timestamp, for sorting alongside
    countdowns, which carry a bare date."""
    try:
        return dt.datetime.fromisoformat(timestamp).astimezone().date().isoformat()
    except ValueError:
        return timestamp[:10]


def days_away(due: str, today: dt.date) -> int | None:
    try:
        return (dt.date.fromisoformat(due) - today).days
    except ValueError:
        return None


def relative_day(due: str, today: dt.date) -> str:
    """A gutter-width distance. Past a season out the label changes unit, never
    format, so every row in the lane still answers the same question."""
    delta = days_away(due, today)
    if delta is None:
        return due
    if delta == 0:
        return 'today'
    if delta < 0:
        return f'{-delta}d ago'
    if delta <= RELATIVE_DAYS_LIMIT:
        return f'in {delta}d'
    target = dt.date.fromisoformat(due)
    months = (target.year - today.year) * 12 + (target.month - today.month)
    return f'in {months}mo'


def calendar_day(due: str) -> str:
    try:
        return dt.date.fromisoformat(due).strftime('%d %b %Y')
    except ValueError:
        return due


def day_urgency(due: str, today: dt.date) -> Urgency:
    delta = days_away(due, today)
    if delta is None:
        return Urgency.NONE
    if delta < 0:
        return Urgency.OVERDUE
    if delta == 0:
        return Urgency.DUE
    return Urgency.NONE


# Which builder answers which lane, and which source's model it reads. This is
# doit's knowledge of apps that predate the lane contract, and it shrinks by one
# entry every time an app starts emitting lanes itself.
LIFE_LANES = (
    ('tasks', build_tasks_lane),
    (lanemodel.HABITS, build_habits_lane),
    ('books', build_books_lane),
    (UPCOMING, build_upcoming_lane),
)


def life_adapter(result: sources.Result) -> list[LaneView]:
    """life's overview model, as lanes. Unregistered the day life emits them."""
    today = dt.date.today()
    return [build({'life': result}, today) for _, build in LIFE_LANES]


# A PR is meant to be read the day it lands, so both thresholds are short.
PR_DUE = 3
PR_OVERDUE = 7
PR_ROWS = 5


def prs_adapter(result: sources.Result) -> list[LaneView]:
    """The open pull requests the service read from GitHub, shaped into one lane here.

    The read answers "what pull requests are open" and nothing else. What a lane
    looks like is doit's question, so doit is what answers it.
    """
    payload = result.payload
    if not isinstance(payload, list):
        return [unavailable('prs', 'PRS', sources.reason('prs', result))]

    oldest = max((pr.get('age_days', 0) for pr in payload), default=0)
    ranked = sorted(payload, key=lambda pr: -pr.get('age_days', 0))[:PR_ROWS]
    rows = [
        Row(
            pr.get('repo', ''),
            f'{pr.get("title", "")} (draft)' if pr.get('draft') else pr.get('title', ''),
            f'{pr.get("age_days", 0)}d',
            pr_urgency(pr.get('age_days', 0)),
            'prs',
        )
        for pr in ranked
    ]
    return [
        LaneView(
            name='prs',
            title='PRS',
            meta='none open' if not payload else f'{len(payload)} open · oldest {oldest}d',
            rows=rows,
            total=len(payload),
            hints=['prs list'],
            # A source that answered but said its list is cut is partial, never whole.
            reason=sources.first_line(result.stderr),
        )
    ]


def pr_urgency(age: int) -> Urgency:
    if age >= PR_OVERDUE:
        return Urgency.OVERDUE
    return Urgency.DUE if age >= PR_DUE else Urgency.NONE


def dotfiles_adapter(result: sources.Result) -> list[LaneView]:
    """The desk-check lane when its read failed.

    A read that answers returns a lane document, which `sources.lanes_from` draws
    before it reaches any adapter. This entry keeps `adapter: dotfiles` valid in the
    sources document, and keeps the lane on the screen with its reason.
    """
    return [unavailable('dotfiles', 'DOTFILES', sources.reason('dotfiles', result))]


def projects_adapter(result: sources.Result) -> list[LaneView]:
    """projects' focus project and its queue, as one lane."""
    return [build_projects_lane({'projects': result}, dt.date.today())]


def content_library_articles_adapter(result: sources.Result) -> list[LaneView]:
    """The content library's articles list, as one lane."""
    return [build_articles_lane({CONTENT_LIBRARY_ARTICLES: result}, dt.date.today())]


def learning_adapter(result: sources.Result) -> list[LaneView]:
    """learning's overview model, as one lane."""
    return [build_learning_lane({'learning': result}, dt.date.today())]


# The adapters whose lanes `--lane` can name. One table rather than two
# lists, because the registration and the `--lane` enum have to agree. A separate
# enum is one an adapter can be registered without touching, and a lane `--help`
# cannot name is a lane nobody can find.
SHIPPED_ADAPTERS = (
    ('life', life_adapter, tuple(name for name, _ in LIFE_LANES)),
    ('projects', projects_adapter, ('projects',)),
    ('learning', learning_adapter, ('learning',)),
    (CONTENT_LIBRARY_ARTICLES, content_library_articles_adapter, ('articles',)),
    ('meso', meso_adapter, ('training',)),
    ('meso-feedback', meso_feedback_adapter, (MESO_FEEDBACK,)),
    (INGESTION_REVIEW, ingestion_review_adapter, (INGESTION_REVIEW,)),
    ('nomad', nomad_adapter, (UPCOMING,)),
    ('prs', prs_adapter, ('prs',)),
    ('dotfiles', dotfiles_adapter, ('dotfiles',)),
)

for adapter_id, adapter_fn, _ in SHIPPED_ADAPTERS:
    sources.register_adapter(adapter_id, adapter_fn)


def source_lanes(registry: sources.Registry, results: dict[str, sources.Result]) -> list[LaneView]:
    """The lanes the configured sources answered with, in the order the sources document lists them.

    A source that failed and named no lanes is one unavailable lane under its id.
    """
    collected: list[LaneView] = []
    for source in registry.sources.values():
        result = results[source.id]
        built = sources.lanes_from(source, result)
        if not built and result.failure is not None:
            built = [lanemodel.unavailable(source.id, source.id.upper(), sources.reason(source.id, result))]
        collected.extend(built)
    return upcoming_joined(collected, registry, results)


def arranged(collected: list[LaneView], wanted: list[str] | None) -> list[LaneView]:
    """``collected`` narrowed to ``wanted`` where given, with the alert lanes first.

    Otherwise the order is the sources document's, not a constant here — that is
    what makes it yours to change. doit's own maintenance lane comes last because
    nothing in that document governs it, and it is always built: a dashboard
    that needs configuring before it can show your own register would be
    configuration for its own sake.

    Alert lanes come first, because a problem you scroll to is a problem you read
    after deciding what to do rather than before. The sort is stable, so the
    document still decides the order among them.
    """
    if wanted:
        collected = [lane for lane in collected if lane.name in wanted]
    return sorted(collected, key=lambda lane: not lane.alert)


def cap_for(lane_name: str, row_cap: int) -> int:
    """A lane's own cap, unless you asked for one lane — then you want to see it,
    and the focused cap wins outright."""
    if row_cap == FOCUSED_ROW_CAP:
        return row_cap
    return LANE_ROW_CAPS.get(lane_name, row_cap)


def quiet_lane(lane: LaneView) -> bool:
    """A lane that answered, had nothing open, and declared it should not be drawn then.

    A lane that vanished while an agent was fixing its problems would read as a
    clean inbox, so work in flight keeps it.

    Only the terminal drops it. `--json` keeps every lane, because a consumer
    asking what doit knows wants the empty answer as much as the full one.
    """
    return (lane.alert or lane.omit_when_empty) and lane.available and not lane.rows and not lane.grid and not lane.in_flight


# How many waiting periods the dashboard's last line names, as many as its line of behind pursuits names.
WAITING_NAMES = 4
GOAL_PERIODS_COMMAND = 'doit goals periods list'


def waiting_line(waiting: list[tuple[str, str]]) -> str | None:
    """The dashboard's last line: each goal whose closed period waits for review, with the period, or None where none waits.

    ``waiting`` holds each goal's name and its period's span, as `week of Mon 07
    Dec`, in the order the goals were set. The line ends on the command that
    names every one with its answers, and counts none past those it names, as
    the behind pursuits' line does.
    """
    if not waiting:
        return None
    named = [f"{goal}'s {span}" for goal, span in waiting[:WAITING_NAMES]]
    verb = 'waits' if len(waiting) == 1 else 'wait'
    return f'{verb} for review · ' + ' · '.join(named) + f'  ·  {GOAL_PERIODS_COMMAND}'
