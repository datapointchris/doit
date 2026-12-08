"""What the service reads from fleet: when each inbox row waiting on the person began to wait.

The service's client holds `fleet.inbox.counts.read`, which reaches fleet's
status counts alone. Every inbox row that waits on a person counts, which is
fleet's `waits_on_person`. fleet decides that set, so doit never lists the
statuses that wait on a person.
"""

from __future__ import annotations

from .apps import App
from .apps import ReadFailed

# The filter that asks fleet to summarize the rows waiting on a person.
ROWS_WAITING_ON_PERSON = 'waits-on-person'


def inbox_pile(fleet: App) -> list[object]:
    """`GET /inbox/status-counts?rows=waits-on-person`: when each row waiting on the person began to wait.

    fleet's query decoder skips a key it does not know. So a fleet released
    before the filter answers `rows: []`, which would read as a pile under its
    limit. The answer is refused where its rows do not number `waits_on_person`,
    and where a row carries no `waiting_since`.
    """
    counts = fleet.get('/inbox/status-counts', {'rows': ROWS_WAITING_ON_PERSON})
    if not isinstance(counts, dict) or not isinstance(counts.get('rows'), list) or not isinstance(counts.get('waits_on_person'), int):
        raise ReadFailed('fleet answered its status counts with no rows list or no waits_on_person count')
    rows = counts['rows']
    if len(rows) != counts['waits_on_person']:
        raise ReadFailed(
            f'fleet answered {len(rows)} rows for {counts["waits_on_person"]} waiting on the person, so it ignored rows=waits-on-person'
        )
    waiting = [row.get('waiting_since') for row in rows if isinstance(row, dict)]
    if len(waiting) != len(rows) or not all(waiting):
        raise ReadFailed('fleet answered a row waiting on the person with no waiting_since')
    return waiting
