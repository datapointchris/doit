"""doit's service on a store holding an invented week, on a clock that starts inside it, for the page's smoke.

docker-compose.dev.yml runs this in the service's own image, so the page meets
the release's routes. It seeds an empty store with the pursuits, the tracked
week, the goals and the journal that `PURSUITS`, `TRACKED_WEEK`, `seed()` and
`JOURNAL` declare, as a person would have written them from Monday 2026-11-30.
The journal is shaped like the week of 2026-12-07's, and every record is
invented. read-weekly's first week has ended, so its period waits for review.
Then it serves as the image does, with every view's clock starting at
Saturday 2026-12-12 19:30 and running on. The provider names every login `dev`,
so the seeded records name `dev` too. life is a stand-in in this process that
answers `BOOKS` and no habits, and every other app is unconfigured.

    python serve.py
"""

from __future__ import annotations

import datetime as dt
import json
import time
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import httpx2

from doit import window
from doit_api import main
from doit_api.app import DoneBody
from doit_api.computed_views import Views
from doit_api.readers.apps import App
from doit_api.readers.declared_reads import Readers
from doit_api.readers.github import GitHub
from doit_api.settings import AppSettings
from doit_api.settings import Settings
from doit_api.store import Store

BY = 'dev'
# The words a fixed route under /goals takes, which no goal may be named.
FIXED_GOAL_ROUTES = ('history', 'periods')

PURSUITS: dict[str, dict[str, Any]] = {
    'read': {'description': 'Read', 'weekly_minutes': 480},
    'study': {'description': 'Study', 'weekly_minutes': 480},
    'chore': {'description': 'Do a chore', 'cadence': '2d'},
    'exercise': {'description': 'Exercise', 'cadence': '3d'},
}
TRACKED_WEEK = {'hours': 84, 'taken': {'job': 10}, 'habits_inside': {}, 'budget_minutes': None}
READ_WEEKLY = {
    'statement': 'Read eight hours a week',
    'measure': 'pursuit',
    'measure_of': 'read',
    'pursuit': 'read',
    'period': '1w',
    'amount': 480,
}
CHORE_WEEKLY = {
    'statement': 'Do four chores a week',
    'measure': 'pursuit',
    'measure_of': 'chore',
    'pursuit': 'chore',
    'period': '1w',
    'amount': 4,
}

# Each log as (pursuit, day, hour, minutes), minutes None for a pursuit counted in sittings.
JOURNAL = [
    ('read', '2026-12-01', 21, 60),
    ('read', '2026-12-03', 21, 90),
    ('read', '2026-12-05', 15, 120),
    ('chore', '2026-12-02', 9, None),
    ('chore', '2026-12-05', 10, None),
    ('read', '2026-12-11', 19, 30),
    ('read', '2026-12-12', 18, 30),
    ('chore', '2026-12-12', 10, None),
    ('chore', '2026-12-12', 11, None),
]


# life's owned books in the shape of its 2026-12-26 catalog: 323 owned and 65 finished, by year 4, 34, 11 and 16.
# So 258 wait on the shelf, which the three book scenarios in web/e2e/book-scenarios read by 2043, 2039 and 2031.
FINISHED = [f'2023-0{1 + n % 9}-10' for n in range(4)] + [f'2024-{1 + n % 12:02d}-12' for n in range(34)]
FINISHED += [f'2025-0{1 + n % 9}-14' for n in range(11)] + [f'2026-{1 + n % 11:02d}-16' for n in range(16)]
BOOKS = [
    {
        'id': number,
        'title': f'Book {number}',
        'ownership': 'owned',
        'progress': 'read' if number < len(FINISHED) else 'unread',
        'read_finish_date': FINISHED[number] if number < len(FINISHED) else None,
    }
    for number in range(323)
]
# What the life stand-in answers, by path. Any other path answers 404, as life's router does.
LIFE_ROUTES: dict[str, Any] = {'/api/v1/books': BOOKS, '/api/v1/habits': []}


def life_answer(request: httpx2.Request) -> httpx2.Response:
    if request.url.path not in LIFE_ROUTES:
        return httpx2.Response(404, json={'error': 'Not Found', 'message': f'no route {request.url.path}'})
    return httpx2.Response(200, content=json.dumps(LIFE_ROUTES[request.url.path]))


def life_stand_in(issuer: str) -> App:
    """life as an app answered in this process, with a token nobody checks."""
    settings = AppSettings('life', 'https://life.stand-in', 'life-svc-doit', 'secret', (), 'URL', 'SECRET')
    tokens = SimpleNamespace(token=lambda: SimpleNamespace(access_token='stand-in-token'))
    return App(settings, issuer, client=httpx2.Client(transport=httpx2.MockTransport(life_answer)), tokens=tokens)


def at(day: str, hour: int, minute: int = 0) -> dt.datetime:
    """An instant on ``day`` in the machine's zone, where the service reads its days."""
    return window.first_instant(dt.date.fromisoformat(day)) + dt.timedelta(hours=hour, minutes=minute)


SERVED_FROM = at('2026-12-12', 19, 30)


class SeedClock:
    """The seed's clock, which it moves, a millisecond on at each read so no two writes share a moment."""

    def __init__(self) -> None:
        self.at = at('2026-11-30', 9)

    def __call__(self) -> dt.datetime:
        self.at += dt.timedelta(milliseconds=1)
        return self.at


def readers_of(settings: Settings) -> Readers:
    return Readers({name: App(app, settings.issuer) for name, app in settings.apps.items()}, GitHub(settings.github), settings.clickhouse)


def seed(settings: Settings) -> None:
    """Write the invented records into an empty store, each at the moment a person would have."""
    store = Store(settings.database_path)
    if store.records()['pursuits']:
        return
    clock = SeedClock()
    views = Views(store, readers_of(settings), clock=clock)
    for name, declared in PURSUITS.items():
        views.create_record('pursuits', name, declared, BY)
    views.set_tracked_week(TRACKED_WEEK, '', BY)
    views.set_goal('read-weekly', READ_WEEKLY, '', BY, FIXED_GOAL_ROUTES)
    clock.at = at('2026-12-07', 8)
    views.set_goal('chore-weekly', CHORE_WEEKLY, '', BY, FIXED_GOAL_ROUTES)
    clock.at = at('2026-12-12', 19)
    for pursuit, day, hour, minutes in JOURNAL:
        logged = {'pursuit': pursuit, 'duration_minutes': minutes, 'occurred_at': at(day, hour).isoformat()}
        views.log(DoneBody.model_validate(logged).model_dump(), BY)


started = time.monotonic()


def served_clock() -> dt.datetime:
    return SERVED_FROM + dt.timedelta(seconds=time.monotonic() - started)


class ViewsOnTheInventedWeek(Views):
    """The service's views, every one on the clock that starts at SERVED_FROM, reading life from its stand-in."""

    def __init__(self, store: Store, readers: Readers, *args: Any, **kwargs: Any) -> None:
        readers.apps['life'] = life_stand_in(Settings.from_environment().issuer)
        super().__init__(store, readers, *args, **{**kwargs, 'clock': served_clock})


if __name__ == '__main__':
    seed(Settings.from_environment())
    started = time.monotonic()
    # The image's own wiring, with each view it builds on the invented week's clock.
    with patch.object(main, 'Views', ViewsOnTheInventedWeek):
        main.serve()
