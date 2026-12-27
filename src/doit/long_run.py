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
reached. Where the goal names a target and an end, it says what that asks a year.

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
# The days a pace counts back over, as `doit goals show` reads the last year.
LAST_YEAR_DAYS = 365
DAYS_A_YEAR = 365.25
# Before any record an app holds, so a read from it reads everything.
EVER = dt.date(1970, 1, 1)

# The slate states that settle a started record: completed, kept as someday, or dropped.
SETTLED_STATES = ('completed', 'someday', 'dropped')


class Held(NamedTuple):
    """What an app holds of a measure's whole set: how many, how many are done, and the day each done one was."""

    total: int
    done: int
    done_on: list[dt.date]
    # How many started records are settled, for a measure that counts records started, and None for any other.
    settled: int | None = None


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
    failed = [w for w in answer.get('warnings') or [] if isinstance(w, dict) and w.get('part') == 'tracks']
    if failed or (not answer['tracks'] and answer.get('warnings')):
        said = '; '.join(str(w.get('message', '')) for w in failed or answer['warnings'] if isinstance(w, dict))
        raise ValueError(f'learning could not read its tracks, so their items cannot be counted: {said}')
    tracks = [track for track in answer['tracks'] if isinstance(track, dict)]
    if measure_of is not None:
        tracks = [track for track in tracks if measure_of in (track.get('display_name'), track.get('name'))]
        if not tracks:
            raise ValueError(f'track {measure_of} is gone from learning, so its items cannot be counted')
    progress = [track.get('progress') or {} for track in tracks]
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
    """slate's records in the pursuit, the day each started one started, and how many of those are settled."""
    records = listed(answer, "slate's records in the pursuit")
    started = [record for record in records if record.get('started_at')]
    settled = sum(1 for record in started if record.get('state') in SETTLED_STATES)
    return Held(len(records), len(started), days_of(started, 'started_at', now), settled)


HELD: dict[str, Callable[[object, str | None, object, dt.datetime], Held]] = {
    'life.books_finished': owned_books,
    'learning.items_done': track_items,
    'producer.steps_done': plan_steps,
    'slate.records_started': pursuit_records,
}


def held(measure: str, measure_of: str | None, answer: object, rows: object, now: dt.datetime) -> Held:
    """The measure's whole set as its app answered it, refused with a ValueError naming what the answer lacks.

    ``rows`` are the measure's completions over every day, for a whole set
    whose own answer dates none of its done ones, and None for the rest.
    """
    return HELD[measure](answer, measure_of, rows, now)


def by_year(days: Sequence[dt.date], today: dt.date) -> list[dict[str, int]]:
    """Each year's count, from the first year holding one through this year, a year with none among them."""
    if not days:
        return []
    counts = Counter(day.year for day in days)
    return [{'year': year, 'done': counts.get(year, 0)} for year in range(min(counts), max(*counts, today.year) + 1)]


def in_last_year(days: Sequence[dt.date], today: dt.date) -> int:
    since = today - dt.timedelta(days=LAST_YEAR_DAYS)
    return sum(1 for day in days if since < day <= today)


def count_text(amount: float, unit: str) -> str:
    """A count as a long-run row says it: whole from 10 up, `2.5` below, and hours for minutes."""
    if unit == 'minutes':
        return goals.amount_text(amount, unit)
    return f'{amount:.0f}' if amount >= 10 else f'{round(amount, 1):g}'


def pace_text(
    goal: goals.Goal, total: float, done: float, per_year: float, toward: float | None, now: dt.datetime, done_words: str
) -> tuple[str, dt.date | None, float | None]:
    """When the last year's pace reaches the total, and what the goal's target asks a year, with the finish day and the ask."""
    today, unit = now.date(), goal.unit
    left = total - done
    finish = None
    if left <= 0:
        said = f'all {count_text(total, unit)} are {done_words}'
    elif per_year > 0:
        finish = today + dt.timedelta(days=left / per_year * DAYS_A_YEAR)
        said = f'at {count_text(per_year, unit)} a year all {count_text(total, unit)} are {done_words} in {finish.year}'
    else:
        said = f'with none {done_words} in the last year, no pace reaches the {count_text(left, unit)} left'
    asks = None
    proposed = None if toward is None else goals.proposed_amount(goal, toward, today)
    if proposed is not None and goal.target is not None and goal.ends_on is not None:
        asks = goals.readings(goal, proposed).per_year
        said += f'; {count_text(goal.target, unit)} by {goal.ends_on.isoformat()} asks {count_text(asks, unit)} a year'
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
        'settled': None,
        'pursuit_minutes': None,
        'error': None,
        **figures,
    }


def beside(text: str, goal: goals.Goal, settled: int | None, pursuit_minutes: float | None) -> str:
    """The row's text with its settled records and the minutes logged on its paced pursuit beside it."""
    if settled is not None:
        text += f' · {settled} kept or set aside'
    if pursuit_minutes is not None:
        text += f' · {goals.amount_text(pursuit_minutes, "minutes")} on {goal.pursuit}'
    return text


def total_row(goal: goals.Goal, found: Held, toward: float | None, pursuit_minutes: float | None, now: dt.datetime) -> dict:
    """A goal read against its app's whole set: the app's done of its total, each year's count, and the pace."""
    words = measures.MEASURES[goal.measure].whole_set
    if words is None:
        raise ValueError(f'{goal.measure} has no whole set to read a goal against')
    per_year = in_last_year(found.done_on, now.date())
    said, finish, asks = pace_text(goal, found.total, found.done, per_year, toward, now, words.done)
    text = f'{count_text(found.done, goal.unit)} of {count_text(found.total, goal.unit)} {words.words} {words.done}'
    return answer_of(
        goal,
        APP_TOTAL,
        total=found.total,
        done=found.done,
        text=beside(text, goal, found.settled, pursuit_minutes),
        done_words=words.done,
        by_year=by_year(found.done_on, now.date()),
        last_year=per_year,
        finish_on=None if finish is None else finish.isoformat(),
        asks_per_year=asks,
        pace_text=said,
        settled=found.settled,
        pursuit_minutes=pursuit_minutes,
    )


def target_row(goal: goals.Goal, toward: float, per_year: float, pursuit_minutes: float | None, now: dt.datetime) -> dict:
    """A goal read toward its target: what counts since its first day, and the pace of the last year."""
    target = float(goal.target or 0)
    said, finish, asks = pace_text(goal, target, toward, per_year, toward, now, 'done')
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
