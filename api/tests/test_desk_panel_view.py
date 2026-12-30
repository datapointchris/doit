"""The desk panel view, read from the app on a temporary store seeded from recorded documents and life's recorded answers."""

import datetime as dt
import json
from pathlib import Path

from jsonschema import Draft7Validator
from referencing import Registry
from referencing import Resource
from stand_ins import NOW
from stand_ins import client_for
from stand_ins import save_document
from stand_ins import stand_in

from doit import journal
from doit import piles
from doit import pursuits
from doit.lanes import CompletionKind
from doit_api.computed_views import NOTHING_TO_DRAW

REPO = Path(__file__).resolve().parents[2]
RECORDED = REPO / 'tests' / 'fixtures' / 'desk-panel-view'
SCHEMA = json.loads((REPO / 'schemas' / 'desk-panel-view.schema.json').read_text())
WHOLE_SCHEMA = json.loads((REPO / 'schemas' / 'desk-panel-view-v1.schema.json').read_text())
# Version 1 refers to version 2 for every part that both share.
SCHEMAS = Registry().with_resources((schema['$id'], Resource.from_contents(schema)) for schema in (SCHEMA, WHOLE_SCHEMA))


def recorded(name: str):
    return json.loads((RECORDED / name).read_text())


def life_overview(request) -> dict:
    """The overview life composes from its recorded board, tasks and events."""
    board, tasks, events = recorded('life-habits-day.json'), recorded('life-tasks.json'), recorded('life-events.json')
    return {
        'schema_version': 6,
        'generated_at': NOW.isoformat(),
        'tasks': {'items': tasks, 'total': len(tasks)},
        'habits': {
            'due_today': board['due'],
            'completed_today': board['completed'],
            'current_total': board['current_total'],
            'checklists': board['checklists'],
        },
        'books': {'reading': [], 'next_up': [], 'next_up_total': 0},
        'countdowns': {'items': [], 'total': 0},
        'events': {'items': events, 'total': len(events)},
        'warnings': [],
    }


def life():
    """life's API answering from what it recorded: fourteen habits, two done and one with a checklist, three tasks and two events."""
    return stand_in(
        'life',
        {
            '/overview': life_overview,
            '/habits/completed': lambda request: recorded('life-habits-completed.json'),
            '/tasks': lambda request: recorded('life-tasks.json'),
            '/books': lambda request: [],
        },
    )


def seeded(store):
    """The service at `NOW`, ten days after it first read the recorded documents, with `read` logged long before at 45, 30 and 45."""
    long_ago = NOW - dt.timedelta(days=60)
    logged = [
        pursuits.new_record(
            journal.Event.DONE, 'read', None, {'occurred_at': (long_ago + dt.timedelta(days=day)).isoformat(), 'duration_minutes': amount}
        )
        for day, amount in enumerate((45, 30, 45))
    ]
    store.append(logged, 'person-1', long_ago)
    first = client_for(store, {'life': life()}, clock=lambda: NOW - dt.timedelta(days=10))
    for document in ('pursuits', 'review', 'sources'):
        save_document(first, document, (RECORDED / f'{document}.yml').read_text()).raise_for_status()
    first.get('/api/v1/pursuits').raise_for_status()
    return client_for(store, {'life': life()})


def panel(client, **query) -> dict:
    """The view as the watch asks for it, at version 2, unless `query` names another."""
    query = {'schema_version': 2, **query}
    answered = client.get('/api/v1/desk-panel-view', params={name: value for name, value in query.items() if value is not None})
    assert answered.status_code == 200, answered.text
    Draft7Validator(SCHEMA if query['schema_version'] == 2 else WHOLE_SCHEMA, registry=SCHEMAS).validate(answered.json())
    return answered.json()


def keys_of(part) -> list[str]:
    """Every key a part of the view carries, in order, wherever it sits."""
    if isinstance(part, dict):
        return [*([part['key']] if part.get('key') else []), *(key for value in part.values() for key in keys_of(value))]
    if isinstance(part, list):
        return [key for value in part for key in keys_of(value)]
    return []


def test_the_desk_panel_view_carries_each_part_from_a_recorded_store(store):
    client = seeded(store)
    view = panel(client, draw='true', machine='desk')

    suggestion = view['suggestion']
    assert (suggestion['pursuit'], suggestion['unit'], suggestion['key']) == ('tasks', 'checkoffs', None)
    assert [(choice['key'], choice['title'], choice['by']) for choice in suggestion['choices']] == [
        ('pursuit:tasks:532', 'File the receipts', 'Paperwork'),
        ('pursuit:tasks:533', 'Return the library books', 'Errands'),
        ('pursuit:tasks:534', 'Descale the kettle', 'Home'),
    ]

    chips = view['pursuits']['chips']
    assert [(chip['name'], chip['unit'], chip['owed'], chip['key'], chip['usual_minutes']) for chip in chips] == [
        ('read', 'minutes', True, 'pursuit:read', 45),
    ]
    [tasks] = view['pursuits']['tasks']
    assert (tasks['pursuit'], tasks['owed']) == ('tasks', True)
    assert [choice['key'] for choice in tasks['choices']] == ['pursuit:tasks:532', 'pursuit:tasks:533', 'pursuit:tasks:534']

    habits = view['habits']
    assert len(habits['chips']) == 13 and [habit['id'] for habit in habits['checklists']] == [7], (
        'every habit is a chip but the one with sets'
    )
    assert [(habit['id'], habit['key']) for habit in habits['chips'] if habit['done']] == [(2, None), (5, None)]
    [exercise] = habits['checklists']
    assert (exercise['key'], exercise['category']) == ('habit:7', 'Health')
    assert [(item['id'], item['name'], item['target'], item['ticks'], item['key'], item['untick_key']) for item in exercise['items']] == [
        (1, 'Squat', 5, 2, 'tick:1', 'untick:1'),
        (2, 'Lunge', 5, 0, 'tick:2', 'untick:2'),
    ]
    assert exercise['items'][0]['completes'] == {'kind': 'habit', 'ref': '7', 'item_id': '1'}

    # A desk that has not updated asks for no version, and reads version 1 with the same keys.
    whole = panel(client, machine='desk', schema_version=None)
    assert whole['schema_version'] == 1 and whole['totals'] == client.get('/api/v1/today').json()['quota']
    assert sorted(keys_of(whole)) == sorted(keys_of(view)), 'each pick names the key it named in version 1'

    lanes = {lane['name']: lane for lane in view['lanes']}
    assert set(lanes) == {'review', 'practice', 'upcoming'}
    assert ([row['key'] for row in lanes['review']['rows']], lanes['review']['total']) == (
        ['review:prune-images', 'review:check-disks', 'review:rotate-keys'],
        4,
    )
    assert [row['key'] for row in lanes['practice']['rows']] == ['practice:lab-regex']
    assert lanes['upcoming']['status'] == 'ok' and all(row['key'] is None for row in lanes['upcoming']['rows'])
    assert SCHEMA['definitions']['completion_kind']['enum'] == list(CompletionKind), 'the schema and the service name one set of kinds'


def test_a_read_without_draw_saves_no_draw_and_bumps_no_offer_and_nothing_to_draw_answers_a_null_suggestion_with_its_reason(store):
    client = seeded(store)

    quiet = panel(client)
    assert quiet['suggestion'] is None
    assert (store.newest_draw(), store.offer_counts()) == (None, {})

    drawn = panel(client, draw='true', machine='desk')['suggestion']
    assert store.offer_counts() == {'desk': {'read': 1, 'tasks': 1}}

    standing = panel(client, machine='desk')['suggestion']
    assert standing['draw_id'] == drawn['draw_id'] == store.newest_draw()['draw_id'], 'a read without draw shows the standing draw'
    assert store.offer_counts() == {'desk': {'read': 1, 'tasks': 1}}, 'and counts no offer'

    paused = (RECORDED / 'pursuits.yml').read_text().replace('    cadence: 1d\n', '    cadence: 1d\n    paused: true\n')
    paused = paused.replace('    weekly_minutes: 180\n', '    weekly_minutes: 180\n    paused: true\n')
    save_document(client, 'pursuits', paused).raise_for_status()
    nothing = panel(client, draw='true', machine='desk')
    assert (nothing['suggestion'], nothing['suggestion_reason']) == (None, NOTHING_TO_DRAW)
    assert nothing['pursuits']['status'] == 'ok' and nothing['habits']['status'] == 'ok', 'the rest of the panel still answers'


INBOX_PILE = """
piles:
  clear-the-inbox:
    adapter: fleet-inbox
    limit: 100
    delay_cost: 5
    command: claude /answer-waiting
"""


def test_a_pile_drawn_first_is_suggested_with_its_command_and_is_neither_counted_as_offered_nor_resolved(store):
    """A pick on a pile shows its command, so the suggestion carries it. Nothing is logged against a pile, so it counts no offer."""
    seeded(store)
    counts = json.loads((REPO / 'tests' / 'fixtures' / 'piles' / 'fleet-status-counts-waits-on-person.json').read_text())
    client = client_for(store, {'life': life(), 'fleet': stand_in('fleet', {'/inbox/status-counts': lambda request: counts})})
    save_document(client, 'pursuits', (RECORDED / 'pursuits.yml').read_text() + INBOX_PILE).raise_for_status()
    # The inbox was last worked 30 days back, so it tops the draw.
    cache = store.evidence_cache()
    read_at = NOW - dt.timedelta(minutes=1)
    waiting = piles.parsed(row['waiting_since'] for row in counts['rows'])
    unworked_since = (NOW - dt.timedelta(days=30)).isoformat()
    cache.setdefault('piles', {})['clear-the-inbox'] = {
        **piles.reading(waiting, read_at),
        'unworked_since': unworked_since,
        'declaration': 'fleet-inbox',
    }
    store.save_evidence_cache(cache, read_at)

    suggestion = panel(client, draw='true', machine='desk', piles='true')['suggestion']

    drawn = store.newest_draw()
    assert drawn['offered'][0] == 'clear-the-inbox'
    assert (suggestion['pursuit'], suggestion['unit'], suggestion['command'], suggestion['key']) == (
        'clear-the-inbox',
        'rows',
        'claude /answer-waiting',
        'pile:clear-the-inbox',
    )
    assert suggestion['completes'] == {'kind': 'pile', 'ref': 'clear-the-inbox', 'item_id': None}
    assert 'clear-the-inbox' not in drawn['resolved']
    assert 'clear-the-inbox' not in store.offer_counts()['desk']
    assert set(drawn['offered'][1:]) <= set(store.offer_counts()['desk']), 'every pursuit drawn beside it counts its offer'
    # A watch released before piles asks without the flag, and is suggested the first pursuit it can complete.
    assert panel(client, machine='desk')['suggestion']['pursuit'] == drawn['offered'][1]
