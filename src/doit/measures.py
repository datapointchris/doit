"""What counts as done for a goal's measure, counted from what the service read.

A measure names one thing a goal counts. `measure` is an open string on the
wire, so a later release adds a measure without changing a goal's shape. Each
measure this release counts is in `MEASURES`, with the completions adapter that
reads it. A goal on a measure in `WITHOUT_READER` is refused when it is set,
saying this release has no reader for it.

| Measure | `measure_of` | Unit | Read from |
| --- | --- | --- | --- |
| `pursuit` | a pursuit's name | the pursuit's: minutes or sittings | the journal and app evidence, through `pursuits.done_within` |
| `life.habit_completions` | a habit's id | completions | the `life-habits` completions adapter |
| `life.books_finished` | none | books | the `life-books` adapter, by `read_finish_date` |
| `learning.items_done` | a track, or none | items | the `learning-completed` adapter, by `completed_at` |
| `producer.steps_done` | none | steps | producer's plan, by each step's `done_at` |
| `slate.records_started` | a slate pursuit's number | records | slate's initiatives and ideas in it, by its burn-up |

A log pays its pursuit, never a goal's count. An hour of reading pays the `read`
pursuit's minutes, and only a book finished in life pays a books goal.

A measure with a `whole_set` names everything its app holds of it, done or not,
such as the owned books. The long-run rows of `doit goals list` count against
that set, as `doit.long_run` reads it. The set's `read` names its parser in
`long_run.HELD` and its read in the service's `Readers.whole_set_reads`.

Nothing here reads an app or a store. The service hands each function what it read.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass

from doit import happened
from doit import pursuits
from doit.window import Bounds

PURSUIT = 'pursuit'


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
}

# Measures the design names that need a read no release holds yet.
WITHOUT_READER = ('warehouse.hours_with_claude_in_repos',)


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


def counted_inside(measure: str) -> str | None:
    """The fit's taken row whose hours already hold a goal on ``measure``, or None where its hours are its own."""
    found = MEASURES.get(measure)
    return None if found is None else found.counted_inside


def read_of(measure: str) -> str:
    """The read that counts ``measure``, as a failed read's log names it: its adapter, its whole set's read, or the journal."""
    found = MEASURES[measure]
    return found.adapter or (found.whole_set.read if found.whole_set else 'journal')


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
        raise ValueError(f'{read_of(measure)} answered {type(rows).__name__}, where a list of rows was asked for')
    within = happened.rows_within(rows, str(found.date_field), bounds, now)
    if found.subject_field is None or measure_of is None:
        return float(len(within))
    return float(sum(1 for row in within if str(row.get(found.subject_field)) == str(measure_of)))
