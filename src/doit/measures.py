"""What counts as done for a goal's measure, counted from what the service read.

A measure names one thing a goal counts. `measure` is an open string on the
wire, so a later release adds a measure without changing a goal's shape. Each
measure this release counts is in `MEASURES`, with the completions adapter that
reads it. A goal on a measure in `WITHOUT_READER` is refused when it is set,
saying this release has no reader for it.

| Measure | `measure_of` | Unit | Read from |
| --- | --- | --- | --- |
| `pursuit` | a pursuit's name | the pursuit's: minutes or sittings | the journal and app evidence |
| `life.habit_completions` | a habit's id | completions | the `life-habits` completions adapter |
| `life.books_finished` | none | books | the `life-books` adapter, by `read_finish_date` |
| `learning.items_done` | a track, or none | items | the `learning-completed` adapter, by `completed_at` |

A log pays its pursuit, never a goal's count. An hour of reading pays the `read`
pursuit's minutes, and only a book finished in life pays a books goal.

Nothing here reads an app or a store. The service hands each function what it read.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass

from doit import happened
from doit import journal
from doit import pursuits
from doit.window import Bounds

PURSUIT = 'pursuit'


@dataclass(frozen=True)
class Measure:
    """One thing a goal counts, and where its count comes from."""

    name: str
    # The unit, plural and one, where the measure fixes it. A pursuit's is its own.
    unit: str
    one: str
    # How a goal's header names it, with {of} filled by measure_of.
    words: str
    # The completions adapter that reads it, and the field each row is dated by.
    adapter: str | None
    date_field: str | None
    # What measure_of names: required, none, or optional.
    subject: str
    # The field of a row that measure_of must equal, where measure_of names one.
    subject_field: str | None
    # What measure_of is, in a refusal.
    of: str


MEASURES = {
    PURSUIT: Measure(PURSUIT, '', '', 'logged on {of}', None, None, 'required', None, "a pursuit's name"),
    'life.habit_completions': Measure(
        'life.habit_completions',
        'completions',
        'completion',
        'completions of habit {of}, from life',
        'life-habits',
        'complete_date',
        'required',
        'habit_id',
        "a habit's id in life, a whole number",
    ),
    'life.books_finished': Measure(
        'life.books_finished', 'books', 'book', 'books finished, from life', 'life-books', 'read_finish_date', 'none', None, 'nothing'
    ),
    'learning.items_done': Measure(
        'learning.items_done',
        'items',
        'item',
        'items done in {of}, from learning',
        'learning-completed',
        'completed_at',
        'optional',
        'track_name',
        "a track's name in learning, or nothing for every track",
    ),
}

# Measures the design names that need a read no release holds yet.
WITHOUT_READER = ('producer.steps_done', 'slate.records_started', 'warehouse.hours_with_claude_in_repos')


def refusal(name: str) -> str | None:
    """Why a goal cannot be set on the measure ``name``, or None where a reader counts it."""
    if name in MEASURES:
        return None
    if name in WITHOUT_READER:
        return f'measure {name} has no reader in this release of doit, so a goal on it cannot be counted yet'
    return f'{name!r} is not a measure; the measures are {", ".join(MEASURES)}'


def unit_of(measure: str, measure_of: str | None, register: Mapping[str, dict]) -> str:
    """The unit a goal on ``measure`` counts in: the measure's, or a pursuit's minutes or sittings."""
    if measure == PURSUIT:
        return 'minutes' if pursuits.is_timed(register.get(str(measure_of)) or {}) else 'sittings'
    return MEASURES[measure].unit


def one_of(measure: str, unit: str) -> str:
    """One of the unit, as a sentence names it: a book, a sitting, a minute."""
    return MEASURES[measure].one or unit.removesuffix('s')


def words(measure: str, measure_of: str | None) -> str:
    """How a goal's header names what it counts, such as `books finished, from life`."""
    return MEASURES[measure].words.format(of=measure_of or 'every track')


def counted(measure: str, measure_of: str | None, rows: object, bounds: Bounds, now: dt.datetime) -> float:
    """How many of an app's completions rows are the measure's, dated inside ``bounds``.

    The adapter asked the app for the window already. The rows are filtered
    here again, so an app that ignored the window cannot report a backlog as
    one period's work.
    """
    found = MEASURES[measure]
    if not isinstance(rows, list):
        raise ValueError(f'{found.adapter} answered {type(rows).__name__}, where a list of rows was asked for')
    within = happened.rows_within(rows, str(found.date_field), bounds, now)
    if found.subject_field is None or measure_of is None:
        return float(len(within))
    return float(sum(1 for row in within if str(row.get(found.subject_field)) == str(measure_of)))


def pursuit_done(records: list[dict], app_days: list[dt.date], bounds: Bounds, minutes: float | None, now: dt.datetime) -> float:
    """What a pursuit's own records hold as done inside ``bounds``, in its unit: minutes, or sittings.

    This is the same count as the pursuit's standing, cut to the window. So a
    late mark counts in the window its `occurred_at` falls in, and a day an app
    reports beside a typed entry counts once.
    """
    before = [record for record in records if (when := journal.occurred(record)) is not None and when < bounds.stop]
    stop_day = bounds.stop.astimezone(now.tzinfo).date()
    days = [day for day in app_days if day < stop_day]
    return pursuits.completed_since(before, days, now, bounds.start, minutes)
