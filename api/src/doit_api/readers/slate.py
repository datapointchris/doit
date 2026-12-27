"""What the service reads from slate: the issues closed over a window, and the records in a pursuit."""

from __future__ import annotations

from collections.abc import Callable

from doit.window import Bounds

from .apps import RESOURCE_MEDIA_TYPE
from .apps import App
from .apps import ReadFailed

# The most rows slate answers on one page. A page that full may have more behind it.
PAGE_ROWS = 500


def resources(slate: App, path: str, query: dict[str, object]) -> list[dict]:
    """The resources slate lists at ``path``, refused where the page came back full, since more may follow it."""
    answer = slate.get(path, {**query, 'limit': PAGE_ROWS}, accept=RESOURCE_MEDIA_TYPE)
    items = answer.get('items') if isinstance(answer, dict) else None
    if not isinstance(items, list):
        raise ReadFailed(f'slate answered GET {path} with {type(answer).__name__} where a list of resources under `items` was expected')
    if len(items) >= PAGE_ROWS:
        raise ReadFailed(f'slate answered GET {path} with a full page of {PAGE_ROWS}, so more may follow and it cannot be counted')
    return [item for item in items if isinstance(item, dict)]


def number_of(item: dict) -> object:
    return (item.get('metadata') or {}).get('identifiers', {}).get('slate-record')


def pursuit_records(slate: App, pursuit: str) -> list[dict]:
    """Every initiative and open idea in the pursuit, as `{number, kind, state, started_at}`.

    An initiative's `started_at` is when its first issue was completed, and is
    None while none is. An open idea has started nothing, and an idea that
    became an initiative is listed as that initiative.
    """
    initiatives = resources(slate, '/initiatives', {'pursuit': pursuit, 'status': 'all'})
    ideas = resources(slate, '/ideas', {'pursuit': pursuit})
    started: dict[object, str] = {}
    for issue in resources(slate, '/issues', {'pursuit': pursuit, 'status': 'completed'}):
        number = ((issue.get('spec') or {}).get('initiative') or {}).get('number')
        closed = (issue.get('status') or {}).get('closed_ts')
        if number is not None and isinstance(closed, str) and (number not in started or closed < started[number]):
            started[number] = closed
    return [
        {
            'number': number_of(item),
            'kind': 'initiative',
            'state': (item.get('status') or {}).get('state'),
            'started_at': started.get(number_of(item)),
        }
        for item in initiatives
    ] + [{'number': number_of(item), 'kind': 'idea', 'state': 'open', 'started_at': None} for item in ideas]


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
