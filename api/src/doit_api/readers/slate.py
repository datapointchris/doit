"""What the service reads from slate: the issues closed over a window."""

from __future__ import annotations

from collections.abc import Callable

from doit.window import Bounds

from .apps import RESOURCE_MEDIA_TYPE
from .apps import App
from .apps import ReadFailed


def issues_completed(slate: App, bounds: Bounds) -> list[dict[str, object]]:
    """Every issue completed inside the window, as the `title`, `closed_ts` and `closed_by` the issues lane reads.

    slate answers each issue as a resource, and the service hands on only these
    three keys, so a doit CLI on any desk reads the same rows whichever shape slate serves.
    """
    query: dict[str, object] = {'status': 'completed', 'since': bounds.start.isoformat(), 'until': bounds.stop.isoformat()}
    answer = slate.get('/issues', query, accept=RESOURCE_MEDIA_TYPE)
    items = answer.get('items') if isinstance(answer, dict) else None
    if not isinstance(items, list):
        raise ReadFailed(f'slate answered GET /issues with {type(answer).__name__} where a list of resources under `items` was expected')
    return [
        {'title': item['spec']['title'], 'closed_ts': item['status']['closed_ts'], 'closed_by': item['status']['closed_by']}
        for item in items
    ]


# What each slate completions source reads over a window. The CLI command each
# twin answers for is the adapter's own, in `doit.happened`.
COMPLETIONS: dict[str, Callable[[App, Bounds], object]] = {
    'slate-issues': issues_completed,
}
