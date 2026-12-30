"""A goal: an amount of one measure each period, closed period by period with nothing carried.

A goal counts one measure, as `doit.measures` names them, and may pace the
pursuit it names. Its period is a whole number of Monday weeks or calendar
months, from its `starts_on`. Each period asks the goal's amount, and once it
ends it closes: its row keeps the amount and, once reviewed, what was done. The
next period asks the amount in force again, so no later period owes a
shortfall.

A target, a span and an amount describe one line. Any two fix the third. A count
by a date divides down into an amount a period, through `proposed_amount`. An
amount rolls up into the date the target is met, through `finish_on`. Each
amount reads per year, month, week and day, through `readings`, on a year of 52
weeks and 12 months, so a day is an average.

A period's span holds its first and last days, `starts_on` and `ends_on`, in
the service's zone. It ends at the first instant of the day after `ends_on`.

A goal paces its pursuit over stretches that `stretches` reads from the goal's
versions, so a goal moved to another pursuit keeps what it paced before. While
a stretch runs, the goal's period asks its amount in place of the pursuit's own
pace, converted by `in_pursuit_unit`. `pursuit_pacing` hands that, and when
each pursuit's latest stretch stopped, to `pursuits.build_state`. The pursuit's
zero point is no earlier than that stop. `pace_conflict` names a pause, a
term or a cycle that would leave a period asking nothing.

Nothing here reads a store, an app or a clock. The service hands each function
what it read.
"""

from __future__ import annotations

import dataclasses as dc
import datetime as dt
import math
from collections.abc import Collection
from collections.abc import Iterable
from collections.abc import Mapping
from collections.abc import Sequence
from typing import Any
from typing import NamedTuple

from doit import allocate
from doit import measures
from doit import pursuits
from doit import window
from doit.window import Bounds
from doit.window import Period

# The shape of each goal read, which schemas/goal-records.schema.json describes.
SCHEMA_VERSION = 1

WEEKS_A_YEAR = 52
MONTHS_A_YEAR = 12
DAYS_A_WEEK = 7
# The days a goal's last year counts back over, from today's.
LAST_YEAR_DAYS = 365

PENDING = 'pending'
UNREVIEWED = 'renewed_unreviewed'
REVIEWS = (PENDING, 'renewed', 'recalculated', 'changed', 'ended', UNREVIEWED)

# Each answer a closed period takes, and the review it leaves.
ANSWERS = {'renew': 'renewed', 'recalculate': 'recalculated', 'change': 'changed', 'end': 'ended'}

ASSUMED = 'assumed'
MEASURED = 'measured'
RATE_BASES = (ASSUMED, MEASURED)

# The unit of a measure that counts time in hours, which a week prices at 60 minutes each.
HOURS = 'hours'
MINUTES_AN_HOUR = 60

# Every key a goal's settings hold, in the order they are written.
SETTINGS = (
    'statement',
    'measure',
    'measure_of',
    'pursuit',
    'unit',
    'target',
    'starts_on',
    'ends_on',
    'period',
    'amount',
    'floor',
    'minutes_per_unit',
    'rate_basis',
)

# Settings a goal keeps once one of its periods has closed, because each closed row was counted by them.
FIXED_ONCE_CLOSED = ('measure', 'measure_of', 'starts_on', 'period')

# The path segments a URL resolves away, so a record named either is reachable from no page.
DOT_SEGMENTS = ('.', '..')


class Span(NamedTuple):
    """One period: its first day and its last, both inside it."""

    starts_on: dt.date
    ends_on: dt.date

    @property
    def stop(self) -> dt.date:
        """The day after the last, where the next period starts."""
        return self.ends_on + dt.timedelta(days=1)

    def days(self) -> int:
        return (self.stop - self.starts_on).days

    def bounds(self) -> Bounds:
        """The span as instants in the service's zone, half-open."""
        return Bounds(window.first_instant(self.starts_on), window.first_instant(self.stop))


@dc.dataclass(frozen=True)
class Goal:
    """A goal as its record holds it, its settings typed."""

    name: str
    statement: str
    measure: str
    measure_of: str | None
    pursuit: str | None
    unit: str
    target: float | None
    starts_on: dt.date
    ends_on: dt.date | None
    period: Period
    amount: float
    floor: float | None = None
    minutes_per_unit: float | None = None
    rate_basis: str | None = None
    ended_at: dt.datetime | None = None
    end_reason: str | None = None


def goal_of(name: str, settings: Mapping[str, Any], ended_at: str | None = None, end_reason: str | None = None) -> Goal:
    """A goal from the settings its record holds, which `checked` already passed."""
    return Goal(
        name=name,
        statement=str(settings['statement']),
        measure=str(settings['measure']),
        measure_of=None if settings.get('measure_of') is None else str(settings['measure_of']),
        pursuit=settings.get('pursuit'),
        unit=str(settings['unit']),
        target=None if settings.get('target') is None else float(settings['target']),
        starts_on=dt.date.fromisoformat(str(settings['starts_on'])),
        ends_on=None if settings.get('ends_on') is None else dt.date.fromisoformat(str(settings['ends_on'])),
        period=window.period(str(settings['period'])),
        amount=float(settings['amount']),
        floor=None if settings.get('floor') is None else float(settings['floor']),
        minutes_per_unit=None if settings.get('minutes_per_unit') is None else float(settings['minutes_per_unit']),
        rate_basis=settings.get('rate_basis'),
        ended_at=None if ended_at is None else dt.datetime.fromisoformat(ended_at.replace('Z', '+00:00')),
        end_reason=end_reason,
    )


def months_after(day: dt.date, months: int) -> dt.date:
    """The first of the month ``months`` after ``day``'s month."""
    index = day.year * 12 + day.month - 1 + months
    return dt.date(index // 12, index % 12 + 1, 1)


def nth_span(period: Period, starts_on: dt.date, index: int) -> Span:
    """The period ``index`` periods after the one starting on ``starts_on``."""
    if period.unit == 'week':
        start = starts_on + dt.timedelta(weeks=period.length * index)
        return Span(start, start + dt.timedelta(weeks=period.length, days=-1))
    start = months_after(starts_on, period.length * index)
    return Span(start, months_after(start, period.length) - dt.timedelta(days=1))


def index_on(period: Period, starts_on: dt.date, day: dt.date) -> int:
    """Which period from ``starts_on`` holds ``day``, counting the first as 0."""
    if period.unit == 'week':
        return (day - starts_on).days // (7 * period.length)
    return ((day.year - starts_on.year) * 12 + day.month - starts_on.month) // period.length


def period_start_holding(period: Period, day: dt.date) -> dt.date:
    """The first day of the week or month holding ``day``, where a goal set on it starts by default."""
    if period.unit == 'week':
        return day - dt.timedelta(days=day.weekday())
    return day.replace(day=1)


def span_holding(goal: Goal, day: dt.date) -> Span | None:
    """The goal's period holding ``day``, or None before its start or after its end."""
    if day < goal.starts_on or (goal.ends_on is not None and day > goal.ends_on):
        return None
    return nth_span(goal.period, goal.starts_on, index_on(goal.period, goal.starts_on, day))


def current_span(goal: Goal, today: dt.date) -> Span | None:
    """The period that asks the goal's amount today, or None where the goal has ended, lapsed or not started."""
    if goal.ended_at is not None:
        return None
    return span_holding(goal, today)


def held_within(goal: Goal, bounds: Bounds) -> Bounds | None:
    """The part of ``bounds`` the goal held, from its first day to its last or its end, or None where it held none."""
    start = max(bounds.start, window.first_instant(goal.starts_on))
    stops = [bounds.stop]
    if goal.ends_on is not None:
        stops.append(window.first_instant(goal.ends_on + dt.timedelta(days=1)))
    if goal.ended_at is not None:
        stops.append(goal.ended_at)
    stop = min(stops)
    return Bounds(start, stop) if start < stop else None


def asked_within(goal: Goal, bounds: Bounds) -> float:
    """What the goal asked of the days it held inside ``bounds``, each period's amount spread evenly over its days."""
    held = held_within(goal, bounds)
    if held is None:
        return 0.0
    first = held.start.astimezone().date()
    asked = 0.0
    for offset in range(held.days()):
        span = span_holding(goal, first + dt.timedelta(days=offset))
        if span is not None:
            asked += goal.amount / span.days()
    return asked


def runs(goal: Goal, today: dt.date) -> bool:
    """Whether the goal still runs: not ended, and not past its last day."""
    return goal.ended_at is None and (goal.ends_on is None or goal.ends_on >= today)


def holds_its_pursuit(goal: Goal, today: dt.date) -> bool:
    """Whether the goal still paces its pursuit: it names one, and it runs."""
    return goal.pursuit is not None and runs(goal, today)


def set_refusal(
    name: str,
    settings: Mapping[str, Any],
    held: Goal | None,
    beside: Iterable[Goal],
    closed: bool,
    register: Mapping[str, dict],
    cycles: Sequence[pursuits.Cycle],
    today: dt.date,
) -> str | None:
    """Why a set that writes ``settings`` to goal ``name`` is refused, or None where nothing refuses it.

    ``held`` is the goal as it stands, ``beside`` every other goal as it will
    stand once the write lands, and ``closed`` whether ``held`` has a closed
    period. The refusals, in order: an ended name, a pursuit that the register
    keeps from being paced, another goal pacing the same pursuit, and a setting
    that a closed period fixed. A set that changes nothing is never refused, so
    a caller asks this only of a write that moves the goal.
    """
    if held is not None and held.ended_at is not None:
        return (
            f'goal {name} ended at {held.ended_at.isoformat()}: {held.end_reason}. Its history keeps it, so a new goal takes another name'
        )
    draft = goal_of(name, {**settings, 'amount': settings.get('amount') or 0.0})
    pursuit = draft.pursuit
    if pursuit is not None and pursuit in register:
        conflict = pace_conflict(draft, register[pursuit], cycles, today)
        if conflict is not None:
            return f'{conflict}, so goal {name} cannot pace it. Change that with `doit pursuits edit` first, or pace another pursuit'
    if pursuit is not None:
        pacing = next((other.name for other in beside if other.pursuit == pursuit and holds_its_pursuit(other, today)), None)
        if pacing is not None:
            return f'pursuit {pursuit} is paced by goal {pacing}, and a pursuit takes one goal at a time. End {pacing} first'
    if held is not None and closed:
        fixed = fixed_since_closed(held, settings)
        if fixed:
            return (
                f'goal {name} has closed periods counted by its {", ".join(fixed)}, so those stay. '
                'A new goal by another name can count another way'
            )
    return None


class Stretch(NamedTuple):
    """A stretch over which a goal paced one pursuit, from ``start`` until ``stop``, or on past now where None.

    ``goal`` is the goal as the last of its versions in the stretch held it.
    """

    goal: Goal
    pursuit: str
    start: dt.datetime
    stop: dt.datetime | None

    def runs_at(self, now: dt.datetime) -> bool:
        return self.start <= now and (self.stop is None or now < self.stop)


def stretches(versions: Iterable[tuple[Goal, dt.datetime]], register: Mapping[str, dict]) -> list[Stretch]:
    """Every stretch over which a goal paced a pursuit, from each goal's versions and when each was set.

    A goal's first version paces from its first period's first day, and each
    later one from when it was set. Each paces until the next is set, its
    `ended_at` or the end of its `ends_on`, whichever comes first. So moving a
    goal to another pursuit, ending it or bringing its end forward leaves each
    stretch it paced as it was. A version whose amount converts into nothing in
    its pursuit's unit paces nothing, so the pursuit keeps its own pace then.
    Versions in a row on one pursuit join into one stretch.
    """
    by_goal: dict[str, list[tuple[Goal, dt.datetime]]] = {}
    for goal, set_at in versions:
        by_goal.setdefault(goal.name, []).append((goal, set_at))
    found: list[Stretch] = []
    for held in by_goal.values():
        held.sort(key=lambda version: version[1])
        last: Stretch | None = None
        for index, (goal, set_at) in enumerate(held):
            pursuit = goal.pursuit
            if pursuit is None or pursuit not in register:
                last = None
                continue
            if in_pursuit_unit(goal, goal.amount, pursuits.is_timed(register[pursuit])) is None:
                last = None
                continue
            start = window.first_instant(goal.starts_on)
            if index:
                start = max(start, set_at)
            ends = None if goal.ends_on is None else window.first_instant(goal.ends_on + dt.timedelta(days=1))
            following = held[index + 1][1] if index + 1 < len(held) else None
            stop = min((instant for instant in (following, goal.ended_at, ends) if instant is not None), default=None)
            if stop is not None and stop <= start:
                continue
            if last is not None and last.pursuit == pursuit and last.stop == start:
                last = Stretch(goal, pursuit, last.start, stop)
                found[-1] = last
            else:
                last = Stretch(goal, pursuit, start, stop)
                found.append(last)
    return found


def in_pursuit_unit(goal: Goal, amount: float, timed: bool) -> float | None:
    """``amount`` of the goal as its pursuit counts it, or None where nothing converts it.

    A goal on the pursuit measure already counts in its pursuit's unit. An app
    measure converts into a timed pursuit's minutes at `minutes_per_unit`. It
    converts into nothing where no rate is set, or where the pursuit counts
    checkoffs, because a unit of the app's has no length in checkoffs.
    """
    if goal.measure == measures.PURSUIT:
        return amount
    if timed and goal.minutes_per_unit is not None:
        return amount * goal.minutes_per_unit
    return None


def pursuit_pacing(held: Sequence[Stretch], register: Mapping[str, dict], now: dt.datetime) -> pursuits.PursuitPacing:
    """What the stretches ``held`` ask of each registered pursuit at ``now``, and what each paced up to then.

    A stretch running at ``now`` covers its pursuit, and its goal's period
    holding today asks its amount. A stretch begun inside that period, as a
    goal moved from another pursuit begins, asks the period's share from its
    start on. The latest to stop by ``now`` is where the pursuit's own pace
    takes effect again. Its zero point is no earlier than that stop, so
    nothing from before it is billed.
    """
    today = now.date()
    asks: dict[str, pursuits.PeriodAsk] = {}
    ends: dict[str, dt.datetime] = {}
    for stretch in held:
        name, goal = stretch.pursuit, stretch.goal
        if name not in register or stretch.start >= now:
            continue
        if not stretch.runs_at(now):
            stopped = stretch.stop or now
            ends[name] = max(ends.get(name, stopped), stopped)
            continue
        span = current_span(goal, today)
        timed = pursuits.is_timed(register[name])
        amount = in_pursuit_unit(goal, goal.amount, timed)
        if span is None or amount is None:
            continue
        bounds = span.bounds()
        start = max(bounds.start, stretch.start)
        share = (bounds.stop - start) / (bounds.stop - bounds.start)
        asks[name] = pursuits.PeriodAsk(goal.name, span.starts_on, span.ends_on, goal.period.words(), amount * share, amount, timed, start)
    return pursuits.PursuitPacing(asks, ends)


def covered_spans(
    held: Sequence[Stretch], rows: Mapping[str, Sequence[Mapping[str, Any]]], register: Mapping[str, dict], now: dt.datetime
) -> dict[str, list[pursuits.CoveredSpan]]:
    """Each period of each stretch up to ``now``, by pursuit, oldest first.

    A closed period asks the amount its row keeps, and an open one the amount
    in force. Each is cut to the stretch, so a goal moved to another pursuit
    mid-period splits that period between the two. ``rows`` are each goal's
    period rows, by goal.
    """
    found: dict[str, list[pursuits.CoveredSpan]] = {}
    for stretch in held:
        goal = stretch.goal
        last = now if stretch.stop is None else min(stretch.stop, now)
        if stretch.pursuit not in register or last <= stretch.start:
            continue
        timed = pursuits.is_timed(register[stretch.pursuit])
        amounts = {str(row['starts_on']): float(row['amount']) for row in rows.get(goal.name, [])}
        for span in periods_of(goal, last.astimezone().date()):
            bounds = span.bounds()
            start, stop = max(bounds.start, stretch.start), min(bounds.stop, last)
            amount = in_pursuit_unit(goal, amounts.get(span.starts_on.isoformat(), goal.amount), timed)
            if stop <= start or amount is None:
                continue
            found.setdefault(stretch.pursuit, []).append(pursuits.CoveredSpan(goal.name, span.starts_on, span.ends_on, start, stop, amount))
    for spans in found.values():
        spans.sort(key=lambda covered: covered.start)
    return found


def pace_conflict(goal: Goal, config: Mapping[str, Any], cycles: Sequence[pursuits.Cycle], today: dt.date) -> str | None:
    """What in the register keeps ``goal`` from pacing its pursuit, or None where nothing does.

    A pause takes the pursuit out of the order, a term ending before the
    goal's end does the same partway, and a cycle in force holds the pursuit
    to a cadence of its own. ``config`` is the pursuit's settings, and
    ``cycles`` the register's. A goal whose amount converts into nothing in
    the pursuit's unit paces nothing, so nothing keeps it from pacing.
    """
    name = goal.pursuit
    if name is None or in_pursuit_unit(goal, goal.amount, pursuits.is_timed(dict(config))) is None:
        return None
    if config.get('paused'):
        return f'{name} is paused'
    until = config.get('until')
    if isinstance(until, str):
        until = dt.date.fromisoformat(until)
    if until is not None and (goal.ends_on is None or until < goal.ends_on):
        ending = 'has no end' if goal.ends_on is None else f'ends on {goal.ends_on}'
        return f"{name}'s term ends on {until}, and goal {goal.name} {ending}"
    holding = next((cycle for cycle in pursuits.running_cycles(list(cycles), today) if name in cycle.cadence), None)
    if holding is not None:
        return f'cycle {holding.name} holds {name} to {holding.cadence[name]} through {holding.until}'
    return None


def periods_of(goal: Goal, through: dt.date) -> list[Span]:
    """Every period from the goal's start that starts on or before ``through``, and none past its end."""
    spans: list[Span] = []
    last = through if goal.ends_on is None else min(through, goal.ends_on)
    if last < goal.starts_on:
        return spans
    for index in range(index_on(goal.period, goal.starts_on, last) + 1):
        spans.append(nth_span(goal.period, goal.starts_on, index))
    return spans


def closed_spans_without_row(goal: Goal, held: Collection[dt.date], now: dt.datetime) -> list[Span]:
    """Each period that has ended and holds no row yet, oldest first.

    A period ends at the first instant of the day after its last. One still
    running when the goal was ended never closes, because nobody owes a review
    of a goal they ended.
    """
    last = now if goal.ended_at is None else min(now, goal.ended_at)
    return [
        span
        for span in periods_of(goal, last.astimezone().date())
        if window.first_instant(span.stop) <= last and span.starts_on not in held
    ]


class Due(NamedTuple):
    """What a goal's close writes: each new period's span, and each waiting period that the newest one turns unreviewed."""

    new: list[Span]
    turning: list[dt.date]


def due(goal: Goal, rows: Sequence[Mapping[str, Any]], now: dt.datetime) -> Due:
    """The goal's periods that a close inserts, and the pending ones it turns `renewed_unreviewed`.

    Only the newest close waits for review, as `waiting` says. A period still
    pending when a later one closes turns unreviewed, its done frozen then.
    ``rows`` are the goal's period rows as the store holds them.
    """
    held = {dt.date.fromisoformat(str(row['starts_on'])) for row in rows}
    new = closed_spans_without_row(goal, held, now)
    pending_starts = sorted([*(dt.date.fromisoformat(str(row['starts_on'])) for row in pending(rows)), *(span.starts_on for span in new)])
    return Due(new, pending_starts[:-1])


def pending(rows: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """The goal's period rows whose done has not frozen, oldest first."""
    return sorted((row for row in rows if row['review'] == PENDING), key=lambda row: str(row['starts_on']))


def waiting(goal: Goal, rows: Sequence[Mapping[str, Any]]) -> Mapping[str, Any] | None:
    """The goal's period that waits for review: its newest pending row, or None, and None for a goal that ended.

    An older pending row waits to turn unreviewed, which it does once its
    measure reads. So every reader of what waits, a count included, asks here.
    """
    found = pending(rows)
    if goal.ended_at is not None or not found:
        return None
    return found[-1]


def still_counts_its_pursuit(goal: Goal, rows: Sequence[Mapping[str, Any]], today: dt.date) -> bool:
    """Whether the goal still reads its pursuit: it paces it, or it counts the pursuit and a period's done has not frozen."""
    return holds_its_pursuit(goal, today) or (goal.measure == measures.PURSUIT and bool(pending(rows)))


def last_year_starts(today: dt.date) -> dt.date:
    """The first day of the last year that `doit goals show` and each long-run row price a pace at."""
    return today - dt.timedelta(days=LAST_YEAR_DAYS)


def last_year(now: dt.datetime) -> Bounds:
    """The last year up to ``now``, from the first instant of `last_year_starts`."""
    return Bounds(window.first_instant(last_year_starts(now.date())), now)


def periods_left(goal: Goal, today: dt.date) -> int | None:
    """How many periods from the one holding ``today`` through the goal's end, or None where it has no end."""
    if goal.ends_on is None:
        return None
    if today > goal.ends_on:
        return 0
    first = 0 if today < goal.starts_on else index_on(goal.period, goal.starts_on, today)
    return index_on(goal.period, goal.starts_on, goal.ends_on) - first + 1


def proposed_amount(goal: Goal, done: float, today: dt.date) -> float | None:
    """What each period from today's asks to meet the target by the goal's end: a count by a date divided down.

    ``done`` is what counts toward the target since the goal started. None where
    the goal has no target, no end, or no period left.
    """
    left = periods_left(goal, today)
    if goal.target is None or not left:
        return None
    return max(goal.target - done, 0.0) / left


def finish_on(goal: Goal, done: float, amount: float, today: dt.date) -> dt.date | None:
    """The last day of the period in which ``amount`` a period meets the target: an amount rolled up to a date.

    The count starts at the period holding ``today``, or at the goal's first
    where it has not started. None where the goal has no target or the amount
    asks nothing.
    """
    if goal.target is None or amount <= 0:
        return None
    remaining = goal.target - done
    if remaining <= 0:
        return today
    needed = math.ceil(remaining / amount - 1e-9)
    first = 0 if today < goal.starts_on else index_on(goal.period, goal.starts_on, today)
    return nth_span(goal.period, goal.starts_on, first + needed - 1).ends_on


class Readings(NamedTuple):
    """An amount a period read per year, month, week and day."""

    per_year: float
    per_month: float
    per_week: float
    per_day: float


def readings(goal: Goal, amount: float) -> Readings:
    """``amount`` each of the goal's periods, read per year, month, week and day, or as it stands for a share."""
    if measures.averaged(goal.measure):
        return Readings(amount, amount, amount, amount)
    if goal.period.unit == 'month':
        per_year = amount / goal.period.length * MONTHS_A_YEAR
    else:
        per_year = amount / goal.period.length * WEEKS_A_YEAR
    per_week = per_year / WEEKS_A_YEAR
    return Readings(per_year, per_year / MONTHS_A_YEAR, per_week, per_week / DAYS_A_WEEK)


def reading_cells(goal: Goal, each: Readings) -> list[str]:
    """``each`` read a year, a month, a week and a day, as table cells.

    A goal in minutes reads each as a duration. Any other reads whole units a
    year, one decimal a month, and two a week and a day.
    """
    values = (each.per_year, each.per_month, each.per_week, each.per_day)
    if goal.unit == 'minutes':
        return [amount_text(value, goal.unit) for value in values]
    return [f'{each.per_year:.0f}', f'{each.per_month:.1f}', f'{each.per_week:.2f}', f'{each.per_day:.2f}']


def amount_for(goal: Goal, per_year: float) -> float:
    """The amount a goal's period asks at ``per_year`` a year, the inverse of `readings`."""
    if measures.averaged(goal.measure):
        return per_year
    if goal.period.unit == 'month':
        return per_year / MONTHS_A_YEAR * goal.period.length
    return per_year / WEEKS_A_YEAR * goal.period.length


class Position(NamedTuple):
    """Where a period stands: done against its amount, and against even pace."""

    done: float
    amount: float
    left: float
    # The share of the amount the period asks by now, at the share of it elapsed.
    even_pace: float
    # How many days of the amount done lags even pace, below 0 where it is ahead.
    days_behind: float


def position(goal: Goal, span: Span, done: float, now: dt.datetime, amount: float | None = None) -> Position:
    """``done`` in ``span`` against the amount, and the days it lags even pace: the share of the period elapsed."""
    return position_in(span.bounds(), span.days(), goal.amount if amount is None else amount, done, now)


def position_in(bounds: Bounds, days: float, amount: float, done: float, now: dt.datetime) -> Position:
    """``done`` in a period of ``days`` days inside ``bounds`` against ``amount``, as `position` reads a goal's span."""
    place = allocate.period_place(amount, done, bounds.share_elapsed(now), days)
    return Position(done, amount, place.left, place.even_pace, place.days_behind)


def measured_minutes_per_unit(minutes: float, units: float) -> float | None:
    """The minutes the paced pursuit logged for each unit finished over the closed periods, or None where none was finished."""
    return minutes / units if units > 0 else None


def duration_text(minutes: float) -> str:
    """Minutes as the goal screens say them: `1h 00m`, `0h 45m`."""
    hours, rest = divmod(round(minutes), 60)
    return f'{hours}h {rest:02d}m'


def amount_text(amount: float, unit: str) -> str:
    """An amount in a goal's unit: `8h` or `7h 56m` in minutes, `4.3` in a count."""
    if unit != 'minutes':
        return f'{round(amount, 2):g}'
    text = duration_text(amount)
    return text.removesuffix(' 00m')


def asks_text(goal: Goal, amount: float) -> str:
    """What each period asks, as a person says it: `8h a week`, `4.3 books a month`, `1 sitting every 2 weeks`."""
    said = amount_text(amount, goal.unit)
    if goal.unit != 'minutes':
        said += ' ' + (measures.one_of(goal.measure, goal.unit) if said == '1' else goal.unit)
    period = goal.period
    return f'{said} a {period.unit}' if period.length == 1 else f'{said} every {period.words()}'


def week_text(starts_on: dt.date) -> str:
    """A Monday week named as a period is: `week of Mon 07 Dec`."""
    return f'week of {starts_on:%a %d %b}'


def span_text(goal: Goal, span: Span) -> str:
    """How a period is named: `week of Mon 07 Dec`, `2 weeks from Mon 07 Dec`, `month of Jan 2027`."""
    if goal.period.unit == 'week':
        return week_text(span.starts_on) if goal.period.length == 1 else f'{goal.period.length} weeks from {span.starts_on:%a %d %b}'
    start = span.starts_on.strftime('%b %Y')
    return f'month of {start}' if goal.period.length == 1 else f'{goal.period.length} months from {start}'


def settings_changes(before: Mapping[str, Any], after: Mapping[str, Any]) -> list[str]:
    """Each setting a write moves, as `amount 8h → 6h`, in the order the settings are written."""

    def shown(key: str, value: Any) -> str:
        if value is None:
            return '—'
        return amount_text(value, str(after.get('unit'))) if key in ('target', 'amount', 'floor') else str(value)

    moved = [key for key in SETTINGS if before.get(key) != after.get(key)]
    return [f'{key} {shown(key, before.get(key))} → {shown(key, after.get(key))}' for key in moved]


def done_text(done: float, amount: float, unit: str) -> str:
    """Done against the amount: `1h 00m of 8h`, `2 of 4`."""
    shown = duration_text(done) if unit == 'minutes' else amount_text(done, unit)
    return f'{shown} of {amount_text(amount, unit)}'


def left_text(done: float, amount: float, unit: str, undone: str = 'short') -> str:
    """What a period has undone, as `7h 00m short` or `7h 00m left`, or how far past its amount it went."""
    left = amount - done
    if left > 0:
        return f'{duration_text(left) if unit == "minutes" else amount_text(left, unit)} {undone}'
    over = -left
    if over <= 0:
        return 'met'
    return f'met, {duration_text(over) if unit == "minutes" else amount_text(over, unit)} over'


class WeeklyMinutes(NamedTuple):
    """What an amount a period asks a week, in minutes, and the rate that priced it, or None and why nothing prices it."""

    minutes: float | None
    # `at a measured 45m a sitting of read`, `at an assumed 3h a book`, empty for a goal in its pursuit's minutes, or the reason.
    basis: str


def weekly_minutes(goal: Goal, amount: float, timed: bool | None, sitting: tuple[float, str] | None = None) -> WeeklyMinutes:
    """What ``amount`` a period asks a week, in minutes, for `rate_line` and the fit.

    ``timed`` says whether the goal's pursuit counts minutes, and is None where
    the register holds no such pursuit. A goal on the pursuit measure counts in
    its pursuit's unit: minutes stand as they are, and sittings are priced at
    ``sitting``, the length and source `forecast.durations` gives. An app
    measure prices a unit at its `minutes_per_unit`, the rate
    `in_pursuit_unit` converts by. Like that conversion, it prices nothing on a
    pursuit that counts sittings, because a unit has no length there.
    """
    if measures.averaged(goal.measure):
        return WeeklyMinutes(0.0, 'asks no time of its own, since it reads the habits and pursuit goals')
    each = readings(goal, amount).per_week
    if goal.measure == measures.PURSUIT:
        if goal.unit == 'minutes':
            return WeeklyMinutes(each, '')
        if sitting is None:
            return WeeklyMinutes(None, f'no sitting length for {goal.measure_of}')
        length, source = sitting
        shown = 'a measured' if source == 'measured' else 'an assumed'
        return WeeklyMinutes(each * length, f'at {shown} {duration_text(length).removesuffix(" 00m")} a sitting of {goal.measure_of}')
    if goal.unit == HOURS:
        return WeeklyMinutes(each * MINUTES_AN_HOUR, '')
    one = measures.one_of(goal.measure, goal.unit)
    if goal.minutes_per_unit is None:
        return WeeklyMinutes(
            None, f'no minutes a {one} are set' + ('' if goal.pursuit is None else f', so {goal.pursuit} keeps its own pace')
        )
    if goal.pursuit is not None and timed is False:
        pursuit = goal.pursuit
        return WeeklyMinutes(None, f'{pursuit} counts sittings, so a {one} has no length in its unit, and {pursuit} keeps its own pace')
    shown = 'a measured' if goal.rate_basis == MEASURED else 'an assumed'
    return WeeklyMinutes(each * goal.minutes_per_unit, f'at {shown} {duration_text(goal.minutes_per_unit).removesuffix(" 00m")} a {one}')


def rate_line(goal: Goal, amount: float, timed: bool | None, sitting: tuple[float, str] | None = None) -> str | None:
    """What ``amount`` a period asks of the paced pursuit a week, in its minutes, as one sentence, or why nothing prices it.

    `weekly_minutes` prices it. A goal in its pursuit's minutes needs no price,
    and neither does a pursuit's sittings with no length to price them at.
    """
    priced = weekly_minutes(goal, amount, timed, sitting)
    if goal.measure == measures.PURSUIT and (goal.unit == 'minutes' or priced.minutes is None):
        return None
    if goal.unit == HOURS:
        return None
    if priced.minutes is None:
        return priced.basis
    weekly = duration_text(priced.minutes).removesuffix(' 00m')
    return f'{priced.basis}, {amount_text(amount, goal.unit)} a {goal.period.words()} asks {weekly} a week'


def checked_number(value: object, name: str, *, zero: bool = False) -> float:
    """A number above 0, or at or above it where ``zero`` allows, refused with a ValueError naming the field."""
    if not isinstance(value, int | float) or isinstance(value, bool) or not math.isfinite(value) or value < 0 or (value == 0 and not zero):
        least = 'at or above 0' if zero else 'above 0'
        raise ValueError(f'{name}={value!r}: a number {least}')
    return float(value)


def checked_day(value: object, name: str) -> dt.date:
    try:
        return dt.date.fromisoformat(str(value))
    except ValueError:
        raise ValueError(f'{name}={value!r}: a date, YYYY-MM-DD') from None


def checked(
    name: str,
    asked: Mapping[str, Any],
    register: Mapping[str, dict],
    today: dt.date,
    held: Goal | None = None,
    taken: Collection[str] = (),
    *,
    starts_any_period: bool = False,
) -> dict[str, Any]:
    """A goal's settings as its record holds them, refused with a ValueError naming the first fault.

    This is the one goal validator, so a goal from any writer passes the same
    checks. `unit` is filled from the measure, and `starts_on` defaults to the
    held goal's start, or for a new goal to the first day of the period
    holding ``today``. `amount` stays None where a
    target and an end can derive it, which the caller does with what is done.
    ``held`` is the goal as it stands, where one does. ``taken`` holds each
    name the service's routes take, which no goal can be named.
    ``starts_any_period`` lets the goal start before the period holding today.
    A scenario's read takes it, because a scenario saved before its first
    period began still reads after it, and only a set must start no earlier.
    """
    unknown = sorted(set(asked) - set(SETTINGS))
    if unknown:
        raise ValueError(f'{", ".join(unknown)}: not a goal setting; a goal holds {", ".join(SETTINGS)}')
    if not name.strip() or '/' in name or name in DOT_SEGMENTS:
        raise ValueError(f'{name!r}: a goal is named by a word or two, such as read-the-shelf')
    if name in taken:
        raise ValueError(f'{name}: a route under /goals is named so, so no goal can be; name it another way')
    statement = str(asked.get('statement') or '').strip()
    if not statement:
        raise ValueError('statement is required: what the goal is for, in your words')
    measure = str(asked.get('measure') or '')
    if not measure:
        raise ValueError(f'measure is required: what the goal counts, one of {", ".join(measures.MEASURES)}')
    if (refused := measures.refusal(measure)) is not None:
        raise ValueError(refused)
    found = measures.MEASURES[measure]
    measure_of = asked.get('measure_of')
    measure_of = None if measure_of is None or str(measure_of).strip() == '' else str(measure_of).strip()
    if found.subject == 'required' and measure_of is None:
        raise ValueError(f'measure_of is required for {measure}: {found.of}')
    if found.subject == 'none' and measure_of is not None:
        raise ValueError(f'measure_of={measure_of!r}: {measure} counts every one, so it names nothing')
    if found.numbered and not str(measure_of).isdigit():
        raise ValueError(f'measure_of={measure_of!r}: {found.of}')
    if found.repos and measure_of is not None:
        measure_of = ','.join(measures.repos_of(measure, measure_of))
    if measure == measures.PURSUIT and measure_of not in register:
        raise ValueError(f'measure_of={measure_of!r}: not a pursuit in the register; `doit pursuits list` names them')
    pursuit = asked.get('pursuit')
    pursuit = None if pursuit is None or str(pursuit).strip() == '' else str(pursuit).strip()
    if measure == measures.PURSUIT:
        pursuit = pursuit or measure_of
        if pursuit != measure_of:
            raise ValueError(f'pursuit={pursuit}: a goal on the pursuit measure paces the pursuit it counts, {measure_of}')
    if pursuit is not None and pursuit not in register:
        raise ValueError(f'pursuit={pursuit!r}: not a pursuit in the register; `doit pursuits list` names them')
    if pursuit is not None and found.counted_inside is not None:
        raise ValueError(
            f"pursuit={pursuit}: {measure} counts inside the fit's {found.counted_inside} row, "
            'so a goal on it paces no pursuit, whose own row would leave the fit'
        )
    unit = measures.unit_of(measure, measure_of, register)
    if asked.get('unit') not in (None, unit):
        raise ValueError(f'unit={asked["unit"]!r}: a goal on {measure} counts in {unit}')
    try:
        period = window.period(str(asked.get('period') or ''))
    except window.Refused as error:
        raise ValueError(f'period: {error}') from None
    if asked.get('starts_on') is not None:
        starts_on = checked_day(asked['starts_on'], 'starts_on')
    else:
        starts_on = held.starts_on if held is not None else period_start_holding(period, today)
    boundary = period_start_holding(period, starts_on)
    if boundary != starts_on:
        first = 'Monday' if period.unit == 'week' else 'first of a month'
        later = boundary + dt.timedelta(weeks=1) if period.unit == 'week' else months_after(boundary, 1)
        raise ValueError(f'starts_on={starts_on}: a {period} period starts on a {first}, such as {boundary} or {later}')
    current = period_start_holding(period, today)
    if not starts_any_period and starts_on != (None if held is None else held.starts_on) and starts_on < current:
        raise ValueError(
            f'starts_on={starts_on}: a goal starts in the period holding today or later, from {current}, '
            'so no period closes before the goal was set'
        )
    ends_on = None if asked.get('ends_on') is None else checked_day(asked['ends_on'], 'ends_on')
    if ends_on is not None:
        if ends_on < starts_on:
            raise ValueError(f'ends_on={ends_on}: before starts_on, {starts_on}')
        last = nth_span(period, starts_on, index_on(period, starts_on, ends_on))
        if last.ends_on != ends_on:
            earlier = nth_span(period, starts_on, index_on(period, starts_on, ends_on) - 1).ends_on
            shown = f'{earlier} or {last.ends_on}' if earlier >= starts_on else str(last.ends_on)
            raise ValueError(f'ends_on={ends_on}: a goal ends on the last day of a {period} period, such as {shown}')
    target = None if asked.get('target') is None else checked_number(asked['target'], 'target')
    amount = None if asked.get('amount') is None else checked_number(asked['amount'], 'amount')
    if amount is None and (target is None or ends_on is None):
        raise ValueError('amount is required, unless a target and ends_on derive it: how much each period asks')
    floor = None if asked.get('floor') is None else checked_number(asked['floor'], 'floor', zero=True)
    minutes_per_unit = None if asked.get('minutes_per_unit') is None else checked_number(asked['minutes_per_unit'], 'minutes_per_unit')
    rate_basis = asked.get('rate_basis')
    if measure == measures.PURSUIT and (minutes_per_unit is not None or rate_basis is not None):
        raise ValueError(
            'minutes_per_unit: a goal on the pursuit measure counts in its own unit, so its sitting length prices it rather than a rate'
        )
    if unit == HOURS and (minutes_per_unit is not None or rate_basis is not None):
        raise ValueError(f'minutes_per_unit: a goal on {measure} counts hours, which are time already, so no rate prices it')
    if rate_basis is not None and rate_basis not in RATE_BASES:
        raise ValueError(f'rate_basis={rate_basis!r}: {" or ".join(RATE_BASES)}')
    if minutes_per_unit is not None and rate_basis is None:
        rate_basis = ASSUMED
    if rate_basis == ASSUMED and minutes_per_unit is None:
        raise ValueError('rate_basis=assumed: give minutes_per_unit, the minutes one unit is assumed to take')
    settings = {
        'statement': statement,
        'measure': measure,
        'measure_of': measure_of,
        'pursuit': pursuit,
        'unit': unit,
        'target': target,
        'starts_on': starts_on.isoformat(),
        'ends_on': None if ends_on is None else ends_on.isoformat(),
        'period': str(period),
        'amount': amount,
        'floor': floor,
        'minutes_per_unit': minutes_per_unit,
        'rate_basis': rate_basis,
    }
    return {key: value for key, value in settings.items() if value is not None or key == 'amount'}


def fixed_since_closed(held: Goal, settings: Mapping[str, Any]) -> list[str]:
    """Each setting a change moves that a goal with a closed period keeps, because its closed rows were counted by it."""
    was = {
        'measure': held.measure,
        'measure_of': held.measure_of,
        'starts_on': held.starts_on.isoformat(),
        'period': str(held.period),
    }
    return [key for key in FIXED_ONCE_CLOSED if settings.get(key) != was[key]]
