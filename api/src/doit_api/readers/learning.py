"""What the service reads from learning: the overview its lane is drawn from, and what was finished over a window."""

from __future__ import annotations

from doit.window import Bounds

from .apps import App

# How many finished items one read returns, matching what `learning completed` shows, so a lane reads the same from either.
COMPLETED_LIMIT = 100

# How many finished items a goal's count asks for. A count needs every row, and learning publishes no cap, so this is
# far past what one person finishes in any window a goal reads.
COUNTED_LIMIT = 100_000


def overview(learning: App) -> object:
    return learning.get('/overview')


def completed(learning: App, bounds: Bounds, limit: int = COMPLETED_LIMIT) -> tuple[object, str]:
    """Everything finished inside the window, newest first, and the sentence the CLI writes when its limit cut the list.

    One row past the limit is asked for, as the CLI asks, so a list the limit
    cut can say so. The sentence is what marks the group partial. learning
    keeps a hand-recorded item's day as a date and sends it as midnight UTC, so
    that row's `completed_at` is passed on as the day it names.
    """
    rows = learning.get(
        '/completed',
        {'include_resources': True, 'since': bounds.start.isoformat(), 'until': bounds.stop.isoformat(), 'limit': limit + 1},
    )
    if isinstance(rows, list):
        rows = [day_of_manual(row) for row in rows]
    if isinstance(rows, list) and len(rows) > limit:
        return rows[:limit], f'{limit} newest completed item(s), cut by --limit; older ones exist.'
    return rows, ''


def day_of_manual(row: object) -> object:
    """A hand-recorded item with its `completed_at` as the plain day learning keeps, and any other row as it came."""
    if isinstance(row, dict) and row.get('source') == 'manual' and isinstance(row.get('completed_at'), str):
        return {**row, 'completed_at': row['completed_at'][:10]}
    return row
