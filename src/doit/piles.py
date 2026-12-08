"""The fleet's piles: rows waiting on the person in an app, read as days of arrivals over a limit.

A pile is declared beside the pursuits, in the register's `piles:` block, and
joins `doit next` as a row. It has no pace and no balance. Its depth is read
live from the app that holds the rows, so nothing is logged against it, and a
skip is the one verb that takes it.

A row counts while the person can see it waiting, and nothing else counts. Each
reading keeps when each waiting row began to wait. A row already answered is
gone from the pile, so it counts nowhere.

The days over the limit are Little's law turned around: rows over the limit,
divided by the rows arriving a day. The arrivals are the waiting rows that began
to wait inside the last ARRIVALS_WINDOW_DAYS. So a pile's days grow with its
depth against its limit, and while every row is younger than the window they
read `ARRIVALS_WINDOW_DAYS × (1 − limit / rows)`.
"""

import datetime as dt
from collections.abc import Iterable
from typing import NamedTuple

from doit.journal import parse_time
from doit.render import span_text

# Arrivals are counted over this many days.
ARRIVALS_WINDOW_DAYS = 28

# Each adapter names one read that the service makes. The service's
# `Readers.pile_reads` holds the read for each.
FLEET_INBOX = 'fleet-inbox'
INGESTION_REVIEW = 'ingestion-review'
ADAPTERS = (FLEET_INBOX, INGESTION_REVIEW)

# A pile declares these keys and no others. Anything else is refused, as a pursuit's typo is.
FIELDS = {'description', 'adapter', 'limit', 'delay_cost', 'command'}

# Every pursuit verb but skip and resume refuses a pile with this reason.
READ_LIVE = 'is a pile, and its depth is read live'

# A pile's row on `doit next` carries this kind, and a pursuit's row carries none.
KIND = 'pile'


def days_over(waiting_since: list[dt.datetime], limit: int, now: dt.datetime) -> float | None:
    """Rows over the limit as days of the rows that arrived. Negative under the limit, as rows of room.

    None is a pile over its limit whose rows all began waiting before the
    window. It stays owed, and says it is unpriced.
    """
    over = len(waiting_since) - limit
    if over <= 0:
        return float(over)
    came = arrived(waiting_since, now)
    if came == 0:
        return None
    return over / (came / ARRIVALS_WINDOW_DAYS)


def arrived(waiting_since: list[dt.datetime], now: dt.datetime) -> int:
    """The waiting rows that began to wait inside the arrivals window."""
    window = dt.timedelta(days=ARRIVALS_WINDOW_DAYS)
    return sum(1 for since in waiting_since if now - since < window)


def parsed(values: Iterable[object]) -> list[dt.datetime]:
    """Each row's `waiting_since` as an instant, refused where one is missing or carries no offset."""
    found = []
    for value in values:
        when = parse_time(str(value)) if isinstance(value, str) and value else None
        if when is None or when.tzinfo is None:
            raise ValueError(f'a waiting row began waiting at {value!r}, which is no instant with an offset')
        found.append(when)
    return found


def reading(waiting_since: list[dt.datetime], now: dt.datetime) -> dict:
    """One pile's entry in the evidence cache: when it was asked, when its rows were read, and when each began to wait."""
    stamp = now.isoformat()
    return {
        'checked_at': stamp,
        'read_at': stamp,
        'waiting_since': sorted(when.astimezone(dt.UTC).isoformat() for when in waiting_since),
    }


def kept_reading(entry: dict, previous: dict) -> dict:
    """A failed read's entry, carrying the previous reading forward, so one failed read leaves the pile at its newest depth."""
    if 'error' not in entry or not previous.get('read_at'):
        return entry
    return {**entry, 'read_at': previous['read_at'], 'waiting_since': previous.get('waiting_since') or []}


class Standing(NamedTuple):
    """Where a pile stands on its newest reading. `waiting` is None on a pile never read."""

    waiting: int | None
    arrived: int | None
    days_over: float | None
    read_at: dt.datetime | None
    error: str | None

    @property
    def owed(self) -> bool:
        """Over its limit, or never read. Where no read has succeeded, the pile never reads as under its limit."""
        return self.waiting is None or self.days_over is None or self.days_over > 0


def standing_of(config: dict, entry: dict | None, now: dt.datetime) -> Standing:
    """A pile's standing from its cached reading, or the never-read standing with the read's refusal."""
    found = entry or {}
    error = found.get('error') or None
    read_at = parse_time(found.get('read_at'))
    if read_at is None:
        return Standing(None, None, None, None, error or 'not read yet')
    waiting = [when for value in found.get('waiting_since') or [] if (when := parse_time(str(value))) is not None]
    return Standing(len(waiting), arrived(waiting, now), days_over(waiting, int(config['limit']), now), read_at, error)


def state_entry(config: dict, standing: Standing) -> dict:
    """A pile in the state the service answers: what it declares, and where its newest reading stands."""
    return {
        'adapter': config['adapter'],
        'limit': config['limit'],
        'command': config.get('command'),
        'description': config.get('description') or '',
        'waiting': standing.waiting,
        'arrived': standing.arrived,
        'days_over': None if standing.days_over is None else round(standing.days_over, 2),
        'owed': standing.owed,
        'read_at': None if standing.read_at is None else standing.read_at.isoformat(),
        'error': standing.error,
    }


def goal_text(entry: dict) -> str:
    """A pile's `goal` cell: `394 waiting, limit 100`, or the limit alone where no read has succeeded."""
    if entry['waiting'] is None:
        return f'limit {entry["limit"]}'
    return f'{entry["waiting"]} waiting, limit {entry["limit"]}'


def due_text(entry: dict) -> str:
    """A pile's `due` cell: `3w over`, `over, unpriced`, `room for 12`, or `not read`."""
    if entry['waiting'] is None:
        return 'not read'
    days = entry['days_over']
    if days is None:
        return 'over, unpriced'
    if days > 0:
        return f'{span_text(days)} over'
    return f'room for {entry["limit"] - entry["waiting"]}'


def age_text(entry: dict, now: dt.datetime) -> str:
    """How old a pile's newest reading is, as `read 2h ago`."""
    read_at = parse_time(entry.get('read_at'))
    if read_at is None:
        return 'never read'
    minutes = max(round((now - read_at).total_seconds() / 60), 0)
    if minutes < 60:
        return f'read {minutes}m ago'
    if minutes < 48 * 60:
        return f'read {round(minutes / 60)}h ago'
    return f'read {span_text(minutes / 1440)} ago'


def item_lines(entry: dict, now: dt.datetime) -> list[str]:
    """What a pile's row offers to do: its command, else its description, then why its newest read failed."""
    first = entry.get('command') or entry.get('description') or ''
    if not entry.get('error'):
        return [first]
    refusal = f'{entry["adapter"]}: {entry["error"]}'
    if entry['waiting'] is None:
        return [refusal]
    return [first, f'{refusal} · {age_text(entry, now)}']
