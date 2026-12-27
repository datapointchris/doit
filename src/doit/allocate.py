"""Standing and the score — the arithmetic behind `doit next`.

``cadence`` is the deterministic half of the family's scheduling: a declared
interval, a derived due date, an item that is either due or not. This module is
the half `doit next` runs on, and it has two jobs that never touch.

**Standing is a running balance, in the pursuit's own unit.** Every pursuit
declares its pace — one occurrence every so many days, or so many minutes a
week — and the schedule asks for one checkoff per interval: one occurrence, or
one week's minutes. What has been asked for since the pursuit's zero point less
what was done since is the balance. The pace is declared rather than derived, so nothing
else in the register can move it: a pursuit's goal says the same thing whatever
the other pursuits weigh and however much got logged last week.

**The score decides order among owed rows and nothing else.** It is cost of
delay, as Reinertsen and SAFe's WSJF weigh work: how far behind a pursuit is,
times what falling behind on it costs, times what the focus in force asks of
it. So the order moves as things fall behind and as they are caught up, rather
than standing the same every day. The most overdue stays on top until enough of
it is done.

Nothing here reads a file or a clock — every function takes numbers and returns
numbers, so the model is testable without a journal or a register.
"""

import math
from collections.abc import Iterable
from typing import NamedTuple

# The interval of a pursuit measured in time. Its pace is declared as minutes a
# week, so one checkoff is one week's minutes and the schedule asks for it weekly.
WEEK_DAYS = 7.0


def balance(elapsed: float, interval: float, size: float, done: float) -> float:
    """What the schedule has asked for over ``elapsed`` days, less what was done.

    Positive is behind and negative is ahead, in whatever unit ``size`` counts in:
    minutes for a pursuit measured in time, whole checkoffs for one counted in
    occurrences. A pursuit with no interval is owed nothing, since there is no
    schedule to fall behind.
    """
    if interval <= 0 or math.isinf(interval):
        return 0.0
    return (elapsed / interval) * size - done


def days_until_due(owed: float, interval: float, size: float) -> float | None:
    """Days until one more checkoff is owed. Negative is already overdue.

    The balance restated on the one axis every pursuit shares. A balance counts
    minutes for one pursuit and checkoffs for another, so two rows cannot be
    compared without converting by hand; dividing by the size gives checkoffs, and
    the interval turns those into days. A pursuit owing nothing is due one
    interval from now, and each checkoff owed past the first is one interval late.

    Ordering by this deliberately re-orders against checkoffs owed, because the
    interval differs per pursuit. Two checkoffs owed on a daily schedule is one
    day late; one and a half on a ten-day schedule is five. The second is the one
    that has been waiting, and that is the question the screen asks.
    """
    if interval <= 0 or math.isinf(interval) or size <= 0:
        return None
    return interval - owed / size * interval


def projected_days_until_due(owed: float, interval: float, size: float, holding: Iterable[tuple[float, float]] = ()) -> float | None:
    """Days until one checkoff is owed, with the clock stopped while a skip runs.

    The balance grows at one checkoff per interval, except inside a skip. So
    ``holding`` is each span from now that a skip covers, as ``(days until it
    starts, days until it ends)``, disjoint and in order. Inside one, the
    schedule asks for nothing.

    Overdue keeps :func:`days_until_due`, which says how late: a whole checkoff
    owed is due now, and each one past it is one interval later.
    """
    if interval <= 0 or math.isinf(interval) or size <= 0:
        return None
    if owed >= size:
        return days_until_due(owed, interval, size)
    rate = size / interval
    day = 0.0
    for start, finish in sorted(holding):
        start = max(start, day)
        if day + (size - owed) / rate <= start:
            break
        owed += rate * (start - day)
        day = max(finish, start)
    return day + (size - owed) / rate


class PeriodPlace(NamedTuple):
    """Where one goal period stands, as `goals.Position` describes each field."""

    left: float
    even_pace: float
    days_behind: float


def period_place(amount: float, done: float, share_elapsed: float, days: float) -> PeriodPlace:
    """``done`` in a period of ``days`` days against its ``amount``, with ``share_elapsed`` of the period gone."""
    even = amount * share_elapsed
    per_day = amount / days
    behind = (even - done) / per_day if per_day else 0.0
    return PeriodPlace(max(amount - done, 0.0), even, behind)


def score(days_overdue: float | None, delay_cost: float, emphasis: float) -> float:
    """What a row weighs among the owed rows: zero until it is past due.

    Days overdue is :func:`days_until_due` negated, so counted and timed pursuits
    stand on one axis. The delay cost says what falling behind on this pursuit
    costs, and the emphasis is what the focus in force asks of it. Both are
    declared, and neither moves a pace or a balance.
    """
    if days_overdue is None or days_overdue <= 0:
        return 0.0
    return days_overdue * delay_cost * emphasis
