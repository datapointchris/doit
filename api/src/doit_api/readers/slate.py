"""What the service reads from slate: the issues closed over a window, and the records in a pursuit."""

from __future__ import annotations

from collections.abc import Callable

from doit.window import Bounds

from .apps import RESOURCE_MEDIA_TYPE
from .apps import App
from .apps import ReadFailed

# A window holding no instant, so a progress answer lists no closes, which the start of an initiative never needs.
NO_CLOSES = {'since': '1970-01-01T00:00:00+00:00', 'until': '1970-01-01T00:00:00+00:00'}


def items_of(answer: object, path: str) -> list[dict]:
    items = answer.get('items') if isinstance(answer, dict) else None
    if not isinstance(items, list):
        raise ReadFailed(f'slate answered GET {path} with {type(answer).__name__} where a list of resources under `items` was expected')
    return [item for item in items if isinstance(item, dict)]


def resources(slate: App, path: str, query: dict[str, object]) -> list[dict]:
    """Every resource slate lists at ``path``, page after page."""
    return [item for answer in slate.pages(path, query, accept=RESOURCE_MEDIA_TYPE) for item in items_of(answer, path)]


def number_of(item: dict) -> object:
    return (item.get('metadata') or {}).get('identifiers', {}).get('slate-record')


def first_completed(slate: App, numbers: list[object]) -> dict[object, str]:
    """When slate's burn-up of each initiative first counts a completed issue, leaving out one where it never has."""
    if not numbers:
        return {}
    path = '/initiatives/progress'
    progress = items_of(slate.get(path, {'initiative': numbers, **NO_CLOSES}, accept=RESOURCE_MEDIA_TYPE), path)
    if len(progress) != len(numbers):
        raise ReadFailed(f'slate answered GET {path} with {len(progress)} initiatives where {len(numbers)} were asked for')
    started: dict[object, str] = {}
    for each in progress:
        first = next((step.get('ts') for step in each.get('burnup') or [] if (step.get('completed') or 0) > 0), None)
        if isinstance(first, str):
            started[number_of(each.get('initiative') or {})] = first
    return started


def pursuit_records(slate: App, pursuit: str) -> list[dict]:
    """Every initiative and open idea in the pursuit, as `{number, kind, state, started_at}`.

    An initiative's `started_at` is when slate's burn-up first counts a
    completed issue in it, and is None while it counts none. slate counts an
    issue from its close, or from its join where that came later. An open idea
    has started nothing, and an idea that became an initiative is listed as that
    initiative.
    """
    initiatives = resources(slate, '/initiatives', {'pursuit': pursuit, 'status': 'all'})
    ideas = resources(slate, '/ideas', {'pursuit': pursuit})
    started = first_completed(slate, [number_of(item) for item in initiatives])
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
    return [
        {'title': item['spec']['title'], 'closed_ts': item['status']['closed_ts'], 'closed_by': item['status']['closed_by']}
        for item in resources(slate, '/issues', query)
    ]


# What each slate completions source reads over a window. The CLI command each
# twin answers for is the adapter's own, in `doit.happened`.
COMPLETIONS: dict[str, Callable[[App, Bounds], object]] = {
    'slate-issues': issues_completed,
}
