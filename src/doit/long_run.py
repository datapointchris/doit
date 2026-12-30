"""A goal's long-run row: how far it stands toward its far end, and when its pace gets there.

Each row is a goal, read on one of three bases:

- `app_total`, where the measure's app holds a whole set, such as the 330 owned
  books. The total and the done are the app's own counts.
- `target`, where the app holds no whole set and the goal names a target. The
  done counts toward the target from the goal's first day.
- `rate`, where neither holds. The row counts each of the last 13 Monday weeks,
  because a total that nobody set or counted would be an invented denominator.

A row with a total reads its pace from the dates of the done ones. It counts
each year, and rolls the last year's count forward to the year the total is
reached. Where the goal names an end, the row says what the rest of its total
asks a year by then.

Nothing here reads an app or a store. The service hands each function what it read.
"""

from __future__ import annotations

import datetime as dt
from collections import Counter
from collections.abc import Callable
from collections.abc import Sequence
from typing import Any
from typing import NamedTuple

from doit import goals
from doit import happened
from doit import measures
from doit import window
from doit.window import Bounds

APP_TOTAL = 'app_total'
TARGET = 'target'
RATE = 'rate'

# How many Monday weeks a rate row counts, this one among them.
RATE_WEEKS = 13
DAYS_A_YEAR = 365.25
# Before any record an app holds, so a read from it reads everything.
EVER = dt.date(1970, 1, 1)


class Held(NamedTuple):
    """What an app holds of a measure's whole set: how many, how many are done, and the day each done one was."""

    total: int
    done: int
    done_on: list[dt.date]
    # How many started records stand in each of slate's states, for a measure that counts records started, and None for any other.
    started_by_state: dict[str, int] | None = None


def source_of(goal: goals.Goal) -> str:
    """The source a long-run row's failed read logs, apart from the goal's period, which reads the same measure."""
    return f'goal:{goal.name}:long-run'


def basis_of(goal: goals.Goal) -> str:
    """How a goal's long-run row reads: against its app's whole set, toward its target, or as a rate."""
    if measures.MEASURES[goal.measure].whole_set is not None:
        return APP_TOTAL
    return TARGET if goal.target is not None else RATE


def ever(now: dt.datetime) -> Bounds:
    """Every instant up to ``now``."""
    return Bounds(window.first_instant(EVER), now)


def rate_weeks(now: dt.datetime) -> list[Bounds]:
    """The last `RATE_WEEKS` Monday weeks, oldest first, the week holding ``now`` last."""
    monday = now.date() - dt.timedelta(days=now.weekday())
    starts = [monday - dt.timedelta(weeks=back) for back in range(RATE_WEEKS - 1, -1, -1)]
    return [Bounds(window.first_instant(start), window.first_instant(start + dt.timedelta(weeks=1))) for start in starts]


def days_of(rows: Sequence[object], field: str, now: dt.datetime) -> list[dt.date]:
    """The local day each row's ``field`` names, leaving out a row with none."""
    found = (happened.local_date(row.get(field), now) for row in rows if isinstance(row, dict))
    return [day for day in found if day is not None]


def listed(answer: object, what: str) -> list[dict]:
    if not isinstance(answer, list):
        raise ValueError(f'{what} came as {type(answer).__name__}, where a list was asked for')
    return [row for row in answer if isinstance(row, dict)]


def owned_books(answer: object, measure_of: str | None, rows: object, now: dt.datetime) -> Held:
    """The owned books, and the day each finished one was finished."""
    owned = [book for book in listed(answer, "life's owned books") if book.get('ownership') == 'owned']
    finished = days_of(owned, 'read_finish_date', now)
    return Held(len(owned), len(finished), finished)


def track_items(answer: object, measure_of: str | None, rows: object, now: dt.datetime) -> Held:
    """The items in learning's tracks, or in the one ``measure_of`` names, by learning's own counts.

    ``rows`` are the measure's completions over every day, which date the done
    ones. learning counts a track's done items itself, so the two may differ
    where an item was done outside a track.
    """
    if not isinstance(answer, dict) or not isinstance(answer.get('tracks'), list):
        raise ValueError("learning's overview came without its tracks")
    warned = [w for w in answer.get('warnings') or [] if isinstance(w, dict) and w.get('section') == 'tracks']
    said = ''.join(f': {w.get("message", "")}' for w in warned[:1])
    tracks = [track for track in answer['tracks'] if isinstance(track, dict)]
    if not tracks and warned:
        raise ValueError(f'learning could not read its tracks, so their items cannot be counted{said}')
    if measure_of is not None:
        tracks = [track for track in tracks if measure_of in (track.get('display_name'), track.get('name'))]
        if not tracks:
            raise ValueError(f'track {measure_of} is gone from learning, so its items cannot be counted')
    # learning leaves out the progress of a track it failed to count, so the rest would read as the whole.
    uncounted = [str(track.get('display_name') or track.get('name')) for track in tracks if not isinstance(track.get('progress'), dict)]
    if uncounted:
        raise ValueError(f'learning answered no progress for {", ".join(uncounted)}, so its items cannot be counted{said}')
    progress = [track['progress'] for track in tracks]
    done = listed(rows, "learning's completed items")
    if measure_of is not None:
        done = [row for row in done if row.get('track_name') == measure_of]
    return Held(
        sum(int(part.get('total_items') or 0) for part in progress),
        sum(int(part.get('completed_items') or 0) for part in progress),
        days_of(done, 'completed_at', now),
    )


def plan_steps(answer: object, measure_of: str | None, rows: object, now: dt.datetime) -> Held:
    """producer's plan steps, and the day each checked one was checked."""
    steps = listed(answer, "producer's plan steps")
    checked = days_of(steps, 'done_at', now)
    return Held(len(steps), len(checked), checked)


def pursuit_records(answer: object, measure_of: str | None, rows: object, now: dt.datetime) -> Held:
    """slate's records in the pursuit, the day each started one started, and how many started ones stand in each state."""
    records = listed(answer, "slate's records in the pursuit")
    started = [record for record in records if record.get('started_at')]
    states = Counter(str(record.get('state')) for record in started)
    return Held(len(records), len(started), days_of(started, 'started_at', now), dict(sorted(states.items())))


# Each whole set's parser, keyed by the read that `measures.WholeSet.read` names.
HELD: dict[str, Callable[[object, str | None, object, dt.datetime], Held]] = {
    'life-owned-books': owned_books,
    'learning-tracks': track_items,
    'producer-plan': plan_steps,
    'slate-pursuit-records': pursuit_records,
}


def held(read: str, measure_of: str | None, answer: object, rows: object, now: dt.datetime) -> Held:
    """The whole set as its app answered the read ``read``, refused with a ValueError naming what the answer lacks.

    ``rows`` are the measure's completions over every day, for a whole set
    whose own answer dates none of its done ones, and None for the rest.
    """
    return HELD[read](answer, measure_of, rows, now)


def by_year(days: Sequence[dt.date], today: dt.date) -> list[dict[str, int]]:
    """Each year's count, from the first year holding one through this year, a year with none among them."""
    if not days:
        return []
    counts = Counter(day.year for day in days)
    return [{'year': year, 'done': counts.get(year, 0)} for year in range(min(counts), max(*counts, today.year) + 1)]


def in_last_year(days: Sequence[dt.date], today: dt.date) -> int:
    """How many of ``days`` fall in `goals.last_year`, the window `doit goals show` prices a pace at."""
    since = goals.last_year_starts(today)
    return sum(1 for day in days if since <= day <= today)


def count_text(amount: float, unit: str) -> str:
    """A count as a long-run row says it: whole from 10 up, `2.5` below, and hours for minutes."""
    if unit == 'minutes':
        return goals.amount_text(amount, unit)
    return f'{amount:.0f}' if amount >= 10 else f'{round(amount, 1):g}'


def pace_text(
    goal: goals.Goal, total: float, done: float, per_year: float, now: dt.datetime, done_words: str
) -> tuple[str, dt.date | None, float | None]:
    """When the last year's pace reaches the total, and what the rest asks a year by the goal's end, with the finish day and the ask.

    The ask divides the row's own rest over the goal's periods left, so every
    figure on the row counts from one baseline.
    """
    today, unit = now.date(), goal.unit
    left = total - done
    if left <= 0:
        return f'all {count_text(total, unit)} are {done_words}', None, None
    finish = None
    if per_year > 0:
        finish = today + dt.timedelta(days=left / per_year * DAYS_A_YEAR)
        said = f'at {count_text(per_year, unit)} a year all {count_text(total, unit)} are {done_words} in {finish.year}'
    else:
        said = f'with none {done_words} in the last year, no pace reaches the {count_text(left, unit)} left'
    asks = None
    periods = goals.periods_left(goal, today)
    if periods and goal.ends_on is not None:
        asks = goals.readings(goal, left / periods).per_year
        verb = 'asks' if left == 1 else 'ask'
        said += f'; the {count_text(left, unit)} left by {goal.ends_on.isoformat()} {verb} {count_text(asks, unit)} a year'
    return said, finish, asks


def answer_of(goal: goals.Goal, basis: str, **figures: Any) -> dict:
    """A long-run row as `doit goals list` answers it, as schemas/goal-records.schema.json describes it."""
    return {
        'goal': goal.name,
        'basis': basis,
        'unit': goal.unit,
        'total': None,
        'done': None,
        'text': None,
        'done_words': None,
        'by_year': [],
        'last_year': None,
        'finish_on': None,
        'asks_per_year': None,
        'pace_text': None,
        'weeks': None,
        'started_by_state': None,
        'pursuit_minutes': None,
        'error': None,
        **figures,
    }


def beside(text: str, goal: goals.Goal, started_by_state: dict[str, int] | None, pursuit_minutes: float | None) -> str:
    """The row's text with its started records in each of slate's states, and the minutes logged on its paced pursuit, beside it."""
    text += ''.join(f' · {count} {state}' for state, count in (started_by_state or {}).items())
    if pursuit_minutes is not None:
        text += f' · {goals.amount_text(pursuit_minutes, "minutes")} on {goal.pursuit}'
    return text


def total_row(goal: goals.Goal, found: Held, pursuit_minutes: float | None, now: dt.datetime) -> dict:
    """A goal read against its app's whole set: the app's done of its total, each year's count, and the pace."""
    words = measures.MEASURES[goal.measure].whole_set
    if words is None:
        raise ValueError(f'{goal.measure} has no whole set to read a goal against')
    per_year = in_last_year(found.done_on, now.date())
    said, finish, asks = pace_text(goal, found.total, found.done, per_year, now, words.done)
    text = f'{count_text(found.done, goal.unit)} of {count_text(found.total, goal.unit)} {words.words} {words.done}'
    return answer_of(
        goal,
        APP_TOTAL,
        total=found.total,
        done=found.done,
        text=beside(text, goal, found.started_by_state, pursuit_minutes),
        done_words=words.done,
        by_year=by_year(found.done_on, now.date()),
        last_year=per_year,
        finish_on=None if finish is None else finish.isoformat(),
        asks_per_year=asks,
        pace_text=said,
        started_by_state=found.started_by_state,
        pursuit_minutes=pursuit_minutes,
    )


def target_row(goal: goals.Goal, toward: float, per_year: float, pursuit_minutes: float | None, now: dt.datetime) -> dict:
    """A goal read toward its target: what counts since its first day, and the pace of the last year."""
    target = float(goal.target or 0)
    said, finish, asks = pace_text(goal, target, toward, per_year, now, 'done')
    text = goals.done_text(toward, target, goal.unit) + ('' if goal.unit == 'minutes' else f' {goal.unit}') + ' toward the target'
    return answer_of(
        goal,
        TARGET,
        total=target,
        done=toward,
        text=beside(text, goal, None, pursuit_minutes),
        done_words='done',
        last_year=per_year,
        finish_on=None if finish is None else finish.isoformat(),
        asks_per_year=asks,
        pace_text=said,
        pursuit_minutes=pursuit_minutes,
    )


def rate_row(goal: goals.Goal, weeks: Sequence[float]) -> dict:
    """A goal with no total, read as each week's count, because a made-up total would be a target nobody set."""
    if measures.averaged(goal.measure):
        done = sum(weeks) / len(weeks) if weeks else 0.0
        text = f'{count_text(done, goal.unit)} {goal.unit} a week on average, over {len(weeks)} weeks'
        return answer_of(goal, RATE, done=done, text=text, weeks=list(weeks))
    done = sum(weeks)
    shown = count_text(done, goal.unit)
    if goal.unit != 'minutes':
        shown += ' ' + (measures.one_of(goal.measure, goal.unit) if done == 1 else goal.unit)
    return answer_of(
        goal,
        RATE,
        done=done,
        text=f'{shown} in {len(weeks)} weeks · no total exists, so this is a rate',
        weeks=list(weeks),
    )


def failed_row(goal: goals.Goal, reason: str) -> dict:
    """A row whose read failed, which shows no figure and says why."""
    return answer_of(goal, basis_of(goal), error=reason)
