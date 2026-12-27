"""The window a read covers: `--since` and `--until`, each a span, a day or an instant.

The span grammar here is the one every flag taking a span reads.
"""

import datetime as dt
import re
from typing import NamedTuple

SPAN = re.compile(r'(\d+)([smhdw])')
DAY = re.compile(r'\d{4}-\d{2}-\d{2}')
SPAN_UNITS = {'s': 'seconds', 'm': 'minutes', 'h': 'hours', 'd': 'days', 'w': 'weeks'}
SPAN_EXAMPLES = {'s': '30s', 'm': '90m', 'h': '3h', 'd': '2d', 'w': '2w'}
FORMS = 'a span (30m, 12h, 7d, 2w), a day (2026-10-01) or an RFC 3339 instant'


class Refused(ValueError):
    """A span, a day or an instant that this grammar cannot read, or a window that ends before it starts."""


PERIOD = re.compile(r'([1-9]\d*)(w|mo)')
PERIOD_UNITS = {'w': 'week', 'mo': 'month'}


class Period(NamedTuple):
    """A goal's period: a whole number of Monday weeks or calendar months."""

    length: int
    unit: str

    def __str__(self) -> str:
        return f'{self.length}{"w" if self.unit == "week" else "mo"}'

    def words(self) -> str:
        """The period as a sentence names it: `week`, `2 weeks`, `month`."""
        return self.unit if self.length == 1 else f'{self.length} {self.unit}s'


def period(value: str) -> Period:
    """A period such as 1w, 2w or 1mo, or a refusal saying how one is spelled.

    A span is a duration, and a month has no fixed one, so a period has its own
    reader rather than `span`.
    """
    match = PERIOD.fullmatch(str(value))
    if match is None:
        raise Refused(f'a period is a whole number of weeks or months, such as 1w, 2w or 1mo, not {value!r}')
    return Period(int(match[1]), PERIOD_UNITS[match[2]])


def span(value: str, units: str = 'smhdw') -> dt.timedelta | None:
    """A span such as 30m or 2w as a duration, None where it is not one in `units`.

    Every flag that takes a span parses it here, so a letter means one thing on every flag.
    A flag narrows `units` where a finer one means nothing to it.
    """
    match = SPAN.fullmatch(value)
    if match is None or match[2] not in units:
        return None
    return dt.timedelta(**{SPAN_UNITS[match[2]]: int(match[1])})


def span_or_refuse(value: str, what: str, units: str = 'smhdw') -> dt.timedelta:
    """`value` as a span in `units`, or a refusal saying what `what` takes.

    `what` names the concept rather than a flag or a field, because a command line and a
    request body each reach this sentence by their own spelling.
    """
    if (length := span(value, units)) is not None:
        return length
    words = either([SPAN_UNITS[unit] for unit in units])
    examples = either([SPAN_EXAMPLES[unit] for unit in units])
    hint = ' There is no month or year unit: write 4w.' if 'w' in units else ''
    raise Refused(f'{what} is a span in {words}, such as {examples}, not {value!r}.{hint}')


def either(choices: list[str]) -> str:
    """`a, b or c`, the way a refusal lists what it would have taken."""
    return choices[0] if len(choices) == 1 else f'{", ".join(choices[:-1])} or {choices[-1]}'


def first_instant(day: dt.date) -> dt.datetime:
    """The day's first instant, built in the machine's zone rather than reached by adding hours."""
    return dt.datetime(day.year, day.month, day.day).astimezone()


def bound(value: str, now: dt.datetime, *, end: bool) -> dt.datetime:
    """One flag's value as an instant in the machine's zone; `end` marks `--until`, where a day includes all of itself."""
    if (length := span(value)) is not None:
        return (now - length).astimezone()
    try:
        if DAY.fullmatch(value):
            day = dt.date.fromisoformat(value)
            return first_instant(day + dt.timedelta(days=1) if end else day)
        instant = dt.datetime.fromisoformat(value)
    except ValueError:
        instant = None
    if instant is None or instant.tzinfo is None:
        raise Refused(f'{value!r} is not {FORMS}. There is no month or year unit: write 26w, or a day.')
    return instant.astimezone()


class Bounds(NamedTuple):
    """A window both ends of which are known, half-open: `start` is inside it and `stop` is not."""

    start: dt.datetime
    stop: dt.datetime

    def holds(self, instant: dt.datetime) -> bool:
        return self.start <= instant < self.stop

    def share_elapsed(self, now: dt.datetime) -> float:
        """How much of the window lies before ``now``, from 0 before it to 1 after it."""
        length = (self.stop - self.start).total_seconds()
        return min(max((now - self.start).total_seconds() / length, 0.0), 1.0)

    def touches(self, day: dt.date) -> bool:
        """Whether any of a local day falls inside, the test a record keeping only the day can be put to."""
        return first_instant(day) < self.stop and first_instant(day + dt.timedelta(days=1)) > self.start

    def days(self) -> int:
        """How many local days the window touches, so a reader knows whether a row needs its date."""
        last = (self.stop - dt.timedelta(microseconds=1)).astimezone().date()
        return (last - self.start.astimezone().date()).days + 1


def day_of(now: dt.datetime) -> Bounds:
    """The local day `now` falls in, midnight to midnight."""
    return Bounds(first_instant(now.date()), first_instant(now.date() + dt.timedelta(days=1)))


def window(since: str | None, until: str | None, now: dt.datetime) -> tuple[dt.datetime | None, dt.datetime | None]:
    """Both flags as instants, None where a flag was not given; refuses a window that ends before it starts."""
    start = bound(since, now, end=False) if since else None
    stop = bound(until, now, end=True) if until else None
    if start and stop and start >= stop:
        raise Refused(f'the window starts at {since}, which is not before its end at {until}.')
    return start, stop
