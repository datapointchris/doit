"""What counts as done for a goal's measure, counted from what the service read.

A measure names one thing a goal counts. `measure` is an open string on the
wire, so a later release adds a measure without changing a goal's shape. Each
measure this release counts is in `MEASURES`, with the read that counts it. A
goal on any other measure is refused when it is set.

| Measure | `measure_of` | Unit | Read from |
| --- | --- | --- | --- |
| `pursuit` | a pursuit's name | the pursuit's: minutes or sittings | the journal and app evidence, through `pursuits.done_within` |
| `life.habit_completions` | a habit's id | completions | the `life-habits` completions adapter |
| `life.books_finished` | none | books | the `life-books` adapter, by `read_finish_date` |
| `learning.items_done` | a track, or none | items | the `learning-completed` adapter, by `completed_at` |
| `producer.steps_done` | none | steps | producer's plan, by each step's `done_at` |
| `slate.records_started` | a slate pursuit's number | records | slate's initiatives and ideas in it, by its burn-up |
| `warehouse.hours_with_claude_in_repos` | repo names, comma-separated | hours | the warehouse's typed-session hours by day and repo |
| `doit.share_done` | none | percent | each current habit's days checked and each pursuit goal's done, through `share_of` |

A log pays its pursuit, never a goal's count. An hour of reading pays the `read`
pursuit's minutes, and only a book finished in life pays a books goal.

A measure with a `whole_set` names everything its app holds of it, done or not,
such as the owned books. The long-run rows of `doit goals list` count against
that set, as `doit.long_run` reads it. The set's `read` names its parser in
`long_run.HELD` and its read in the service's `Readers.whole_set_reads`.

A measure with a `read` of its own is read by the service's `Readers.measure_reads`,
which answers one row per day with an amount, such as a day's hours. The hours
with Claude in named repos count inside the fit's fleet row, so a goal on them
adds no hours of its own.

An `averaged` measure is a share rather than a count, so it holds at any span:
50 percent of a month is 50 percent of each of its weeks. The readings of a
year, a month and a week, the long run's rate and a scenario's months each
read its amount as it stands, where a count would be summed or divided.
`doit.share_done` is one. Each current habit is an item asking one check a day,
and each goal on a pursuit is an item asking its amount spread over its
periods' days. Each item's share is capped at whole, so extra on one item
covers no other, and the measure is their mean.

Nothing here reads an app or a store. The service hands each function what it read.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import NamedTuple

from doit import happened
from doit import pursuits
from doit.window import Bounds

PURSUIT = 'pursuit'
HOURS_IN_REPOS = 'warehouse.hours_with_claude_in_repos'
SHARE_DONE = 'doit.share_done'

# A repo's name as an issue's footprint spells it.
REPO_NAME = re.compile(r'[A-Za-z0-9._-]+')


@dataclass(frozen=True)
class WholeSet:
    """Everything an app holds of a measure, done or not, which a goal's long-run row counts against."""

    # The read that answers it, which a failed read's `source_failed` line names as its adapter.
    read: str
    # What the set holds, and what its done ones are, as a long-run row says them: `owned books`, `read`.
    words: str
    done: str
    # Whether the set's own answer dates each done one. Where not, the measure's adapter dates them.
    dated: bool = True


@dataclass(frozen=True)
class Measure:
    """One thing a goal counts, and where its count comes from."""

    name: str
    # The unit, plural and one, where the measure fixes it. A pursuit's is its own.
    unit: str
    one: str
    # How a goal's header names it, with {of} filled by measure_of.
    words: str
    # The completions adapter that reads it, and the field each row is dated by. Without an adapter, the whole set's rows are counted.
    adapter: str | None
    date_field: str | None
    # What measure_of names: required, none, or optional.
    subject: str
    # The field of a row that measure_of must equal, where measure_of names one.
    subject_field: str | None
    # What measure_of is, in a refusal.
    of: str
    # The fit's taken row this measure's hours already count inside, such as the fleet row, so a goal on it adds none of its own.
    counted_inside: str | None = None
    # Everything the app holds of the measure, where it holds a whole set to count against.
    whole_set: WholeSet | None = None
    # Whether measure_of is a whole number, such as a habit's id.
    numbered: bool = False
    # Whether measure_of names repos, comma-separated.
    repos: bool = False
    # The service's own read that counts it, where neither an adapter nor a whole set does.
    read: str | None = None
    # The field of a row that holds its amount, where a row counts more than one, such as a day's hours.
    amount_field: str | None = None
    # Whether the measure is a share that holds at any span, so it is read as it stands and never summed.
    averaged: bool = False


class ShareItem(NamedTuple):
    """One item a share counts: what it did and what it asked over the same days, in its own unit."""

    done: float
    asked: float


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
        numbered=True,
    ),
    'life.books_finished': Measure(
        'life.books_finished',
        'books',
        'book',
        'books finished, from life',
        'life-books',
        'read_finish_date',
        'none',
        None,
        'nothing',
        whole_set=WholeSet('life-owned-books', 'owned books', 'read'),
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
        whole_set=WholeSet('learning-tracks', 'track items', 'done', dated=False),
    ),
    'producer.steps_done': Measure(
        'producer.steps_done',
        'steps',
        'step',
        'plan steps done, from producer',
        None,
        'done_at',
        'none',
        None,
        'nothing',
        whole_set=WholeSet('producer-plan', 'plan steps', 'done'),
    ),
    'slate.records_started': Measure(
        'slate.records_started',
        'records',
        'record',
        'records started in pursuit {of}, from slate',
        None,
        'started_at',
        'required',
        None,
        "a slate pursuit's number, a whole number",
        whole_set=WholeSet('slate-pursuit-records', 'records', 'started'),
        numbered=True,
    ),
    HOURS_IN_REPOS: Measure(
        HOURS_IN_REPOS,
        'hours',
        'hour',
        'typed-session hours in {of}, from the warehouse',
        None,
        'day',
        'required',
        None,
        'repo names, comma-separated, as issue footprints name them, such as budget,investor',
        counted_inside='fleet',
        repos=True,
        read='hours-with-claude-in-repos',
        amount_field='hours',
    ),
    SHARE_DONE: Measure(
        SHARE_DONE,
        'percent',
        'percent',
        'the share of the habits and pursuit goals done',
        None,
        None,
        'none',
        None,
        'nothing',
        averaged=True,
    ),
}


def refusal(name: str) -> str | None:
    """Why a goal cannot be set on the measure ``name``, or None where a reader counts it."""
    if name in MEASURES:
        return None
    return f'{name!r} is not a measure; the measures are {", ".join(MEASURES)}'


def repos_of(measure: str, measure_of: str) -> list[str]:
    """Each repo a measure_of lists, in order, refused with a ValueError naming the first that does not read."""
    names = [name.strip() for name in measure_of.split(',')]
    for name in names:
        if not REPO_NAME.fullmatch(name):
            raise ValueError(f'measure_of={measure_of!r}: {MEASURES[measure].of}; {name!r} is no repo name')
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        raise ValueError(f'measure_of={measure_of!r} names {", ".join(repeated)} twice')
    return names


def listed(names: list[str]) -> str:
    """Names as a sentence lists them: `budget`, `budget and investor`, `a, b and c`."""
    return names[0] if len(names) == 1 else f'{", ".join(names[:-1])} and {names[-1]}'


def unit_of(measure: str, measure_of: str | None, register: Mapping[str, dict]) -> str:
    """The unit a goal on ``measure`` counts in: the measure's, or a pursuit's minutes or sittings."""
    if measure == PURSUIT:
        return 'minutes' if pursuits.is_timed(register.get(str(measure_of)) or {}) else 'sittings'
    return MEASURES[measure].unit


def averaged(measure: str) -> bool:
    """Whether ``measure`` is a share read as it stands, rather than a count summed over its spans."""
    found = MEASURES.get(measure)
    return found is not None and found.averaged


def share_of(items: list[ShareItem]) -> float:
    """The mean of each item's done over asked, each capped at whole, as a percent, or 0 where no item asked anything."""
    shares = [min(item.done / item.asked, 1.0) for item in items if item.asked > 0]
    return 100 * sum(shares) / len(shares) if shares else 0.0


def counted_inside(measure: str) -> str | None:
    """The fit's taken row whose hours already hold a goal on ``measure``, or None where its hours are its own."""
    found = MEASURES.get(measure)
    return None if found is None else found.counted_inside


def read_of(measure: str) -> str:
    """The read that counts ``measure``, as a failed read's log names it: its adapter, its own read, its whole set's, or the journal."""
    found = MEASURES[measure]
    return found.adapter or found.read or (found.whole_set.read if found.whole_set else 'journal')


def one_of(measure: str, unit: str) -> str:
    """One of the unit, as a sentence names it: a book, a sitting, a minute."""
    return MEASURES[measure].one or unit.removesuffix('s')


def words(measure: str, measure_of: str | None) -> str:
    """How a goal's header names what it counts, such as `books finished, from life`."""
    found = MEASURES[measure]
    of = listed(repos_of(measure, measure_of)) if found.repos and measure_of else measure_of
    return found.words.format(of=of or 'every track')


def counted(measure: str, measure_of: str | None, rows: object, bounds: Bounds, now: dt.datetime) -> float:
    """How many of an app's completions rows are the measure's, dated inside ``bounds``, or the sum of their amounts.

    The adapter asked the app for the window already. The rows are filtered
    here again, so an app that ignored the window cannot report a backlog as
    one period's work. A measure with an `amount_field` sums that field rather
    than counting rows.
    """
    found = MEASURES[measure]
    if not isinstance(rows, list):
        raise ValueError(f'{read_of(measure)} answered {type(rows).__name__}, where a list of rows was asked for')
    within = happened.rows_within(rows, str(found.date_field), bounds, now)
    if found.amount_field is not None:
        return float(sum(float(row[found.amount_field]) for row in within))
    if found.subject_field is None or measure_of is None:
        return float(len(within))
    return float(sum(1 for row in within if str(row.get(found.subject_field)) == str(measure_of)))
