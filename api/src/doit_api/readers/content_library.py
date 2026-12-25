"""What the service reads from the content library: its articles list, as the articles lane draws it, and the articles read over a window.

The library answers `GET /lists/articles` with the entries newest-added first,
and counts the entries in each state under the query's read window. A service
reads no private entry and no note, so a row carries the item's key, title and
address, and when it was last read.
"""

from __future__ import annotations

import datetime as dt

from doit.dashboard import QUEUE_ROWS
from doit.window import Bounds

from .apps import App
from .apps import ReadFailed

ARTICLES = '/lists/articles'

# The days the lane counts reads over, so a pile that is moving says how fast.
READ_WINDOW = dt.timedelta(days=30)

# The most entries one page of a list answers.
PAGE_LIMIT = 500

# Before every entry's read_at, so a window from it keeps each entry ever read.
EVER = dt.datetime(1970, 1, 1, tzinfo=dt.UTC)


def row(entry: dict) -> dict:
    """An entry as a lane's row reads it: the item's key, title and address, and when it was last read."""
    item = entry.get('item') or {}
    return {'key': entry.get('key', ''), 'title': item.get('title', ''), 'url': item.get('url', ''), 'read_at': entry.get('read_at')}


def page(library: App, query: dict[str, object]) -> dict:
    """One page of the articles list, or a `ReadFailed` where the answer is not the list's."""
    answer = library.get(ARTICLES, query)
    if not isinstance(answer, dict):
        raise ReadFailed(f'content-library answered GET {ARTICLES} with {type(answer).__name__}, not the list')
    return answer


def entries(library: App, query: dict[str, object]) -> list[dict]:
    """Every entry `query` keeps, page after page."""
    kept: list[dict] = []
    after = None
    while True:
        answered = page(library, {**query, 'limit': PAGE_LIMIT, 'after': after})
        kept += answered.get('entries') or []
        after = answered.get('next')
        if not after:
            return kept


def articles(library: App, now: dt.datetime) -> dict:
    """The articles lane's model: what is being read, the first unread, the unread count, and how recently anything was read."""
    reading = entries(library, {'state': 'reading'})
    unread = page(library, {'state': 'unread', 'limit': QUEUE_ROWS})
    recent = page(library, {'read_after': (now - READ_WINDOW).isoformat(), 'limit': 1})
    read_recently = sum((recent.get('counts') or {}).values())
    last_read_at = None
    if not read_recently:
        stamps = [entry['read_at'] for entry in entries(library, {'read_after': EVER.isoformat()}) if entry.get('read_at')]
        last_read_at = max(stamps, key=dt.datetime.fromisoformat, default=None)
    return {
        'reading': [row(entry) for entry in reading],
        'unread': [row(entry) for entry in unread.get('entries') or []],
        'unread_total': (unread.get('counts') or {}).get('unread', 0),
        'read_last_30_days': read_recently,
        'last_read_at': last_read_at,
    }


def read_in(library: App, bounds: Bounds) -> list[dict]:
    """The articles last read inside `bounds`, one row each."""
    return [row(entry) for entry in entries(library, {'read_after': bounds.start.isoformat(), 'read_before': bounds.stop.isoformat()})]
