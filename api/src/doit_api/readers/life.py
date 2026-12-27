"""What the service reads from life: the overview the dashboard's lanes are drawn from, and what was completed over a window.

life composes the overview at `GET /overview`, the read `life overview --json`
makes, so the lanes read the same document from either. It lists the habit
board whole, which the day's habits meter counts, and carries the board's
`checklists`, which the desk panel view lists under each habit.
"""

from __future__ import annotations

from collections.abc import Callable

from doit.window import Bounds

from .apps import App
from .apps import local_zone


def overview(life: App) -> object:
    """life's overview, with today read in the service's zone."""
    return life.get('/overview', {'timezone': local_zone()})


def window(bounds: Bounds, *, zoned: bool = False) -> dict[str, object]:
    """A completions window as life reads one: two RFC 3339 instants, and the zone where it reads days."""
    query: dict[str, object] = {'since': bounds.start.isoformat(), 'until': bounds.stop.isoformat()}
    if zoned:
        query['timezone'] = local_zone()
    return query


# What each life completions source reads over a window. The CLI command each
# twin answers for is the adapter's own, in `doit.happened`.
COMPLETIONS: dict[str, Callable[[App, Bounds], object]] = {
    'life-habits': lambda life, bounds: life.get('/habits/completed', window(bounds, zoned=True)),
    'life-tasks': lambda life, bounds: life.get('/tasks', {'status': 'completed', **window(bounds)}),
    'life-books': lambda life, bounds: life.get('/books', window(bounds, zoned=True)),
}


def owned_books(life: App) -> object:
    """Every book life holds as owned, read or not, each with its `read_finish_date` where it was finished."""
    return life.get('/books', {'ownership': 'owned'})


def habits(life: App) -> object:
    """Every current habit, each with its `minutes` a day where life holds them, which `fit.habits_of` reads.

    A life release before habits carried minutes answers none, so each habit then reads as unpriced.
    """
    return life.get('/habits', {'current': 'true'})


def habit(life: App, habit_id: str) -> object:
    """One habit as life holds it. A goal counting its completions asks first, because a deleted habit's completions read as none."""
    return life.get(f'/habits/{habit_id}')
