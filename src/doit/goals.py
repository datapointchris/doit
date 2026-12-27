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

Nothing here reads a store, an app or a clock. The service hands each function
what it read.
"""

from __future__ import annotations

import dataclasses as dc
import datetime as dt
import math
from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from typing import Any
from typing import NamedTuple

from doit import measures
from doit import window
from doit.window import Bounds
from doit.window import Period

# The shape of each goal read, which schemas/goal-records.schema.json describes.
SCHEMA_VERSION = 1

WEEKS_A_YEAR = 52
MONTHS_A_YEAR = 12
DAYS_A_WEEK = 7

PENDING = 'pending'
UNREVIEWED = 'renewed_unreviewed'
REVIEWS = (PENDING, 'renewed', 'recalculated', 'changed', 'ended', UNREVIEWED)

# Each answer a closed period takes, and the review it leaves.
ANSWERS = {'renew': 'renewed', 'recalculate': 'recalculated', 'change': 'changed', 'end': 'ended'}

ASSUMED = 'assumed'
MEASURED = 'measured'
RATE_BASES = (ASSUMED, MEASURED)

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


def holds_its_pursuit(goal: Goal, today: dt.date) -> bool:
    """Whether the goal still paces its pursuit: not ended, and not past its last day."""
    return goal.pursuit is not None and goal.ended_at is None and (goal.ends_on is None or goal.ends_on >= today)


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
    """``amount`` each of the goal's periods, read per year, month, week and day."""
    if goal.period.unit == 'month':
        per_year = amount / goal.period.length * MONTHS_A_YEAR
    else:
        per_year = amount / goal.period.length * WEEKS_A_YEAR
    per_week = per_year / WEEKS_A_YEAR
    return Readings(per_year, per_year / MONTHS_A_YEAR, per_week, per_week / DAYS_A_WEEK)


def amount_for(goal: Goal, per_year: float) -> float:
    """The amount a goal's period asks at ``per_year`` a year, the inverse of `readings`."""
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
    asked = goal.amount if amount is None else amount
    bounds = span.bounds()
    length = (bounds.stop - bounds.start).total_seconds()
    share = min(max((now - bounds.start).total_seconds() / length, 0.0), 1.0)
    even = asked * share
    per_day = asked / span.days()
    behind = (even - done) / per_day if per_day else 0.0
    return Position(done, asked, max(asked - done, 0.0), even, behind)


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


def rate_line(goal: Goal, amount: float, sitting: tuple[float, str] | None = None) -> str | None:
    """What ``amount`` a period asks of the paced pursuit a week, in its minutes, as one sentence.

    An app measure prices a unit at its `minutes_per_unit`. A pursuit's
    sittings are priced at ``sitting``: the pursuit's sitting length and whether
    it was measured, from `forecast.durations`. A goal in its pursuit's minutes
    needs no price.
    """
    each = readings(goal, amount)
    period = goal.period.words()
    if goal.measure == measures.PURSUIT:
        if goal.unit == 'minutes' or sitting is None:
            return None
        length, basis = sitting
        weekly = each.per_week * length
        shown = 'a measured' if basis == 'measured' else 'an assumed'
        return (
            f'at {shown} {duration_text(length).removesuffix(" 00m")} a sitting of {goal.measure_of}, '
            f'{amount_text(amount, goal.unit)} a {period} asks {duration_text(weekly).removesuffix(" 00m")} a week'
        )
    one = measures.one_of(goal.measure, goal.unit)
    if goal.minutes_per_unit is None:
        return f'no minutes a {one} are set, so what it asks of {goal.pursuit or "a pursuit"} is unpriced'
    basis = 'a measured' if goal.rate_basis == MEASURED else 'an assumed'
    weekly = each.per_week * goal.minutes_per_unit
    return (
        f'at {basis} {duration_text(goal.minutes_per_unit).removesuffix(" 00m")} a {one}, '
        f'{amount_text(amount, goal.unit)} a {period} asks {duration_text(weekly).removesuffix(" 00m")} a week'
    )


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
) -> dict[str, Any]:
    """A goal's settings as its record holds them, refused with a ValueError naming the first fault.

    This is the one goal validator, so a goal from any writer passes the same
    checks. `unit` is filled from the measure, and `starts_on` defaults to the
    held goal's start, or for a new goal to the first day of the period
    holding ``today``. `amount` stays None where a
    target and an end can derive it, which the caller does with what is done.
    ``held`` is the goal as it stands, where one does. ``taken`` holds each
    name the service's routes take, which no goal can be named.
    """
    unknown = sorted(set(asked) - set(SETTINGS))
    if unknown:
        raise ValueError(f'{", ".join(unknown)}: not a goal setting; a goal holds {", ".join(SETTINGS)}')
    if not name.strip() or '/' in name:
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
    if measure == 'life.habit_completions' and not str(measure_of).isdigit():
        raise ValueError(f'measure_of={measure_of!r}: {found.of}')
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
    if starts_on != (None if held is None else held.starts_on) and starts_on < current:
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
