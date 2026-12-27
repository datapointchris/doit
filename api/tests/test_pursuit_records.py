"""Each pursuit is a record that a verb writes on the version it loaded, and the pursuits document renders them all as text."""

import datetime as dt
import itertools
import json
from pathlib import Path

import jsonschema
from stand_ins import NOW
from stand_ins import client_for

WALK = {'description': 'Walk', 'cadence': '1d', 'delay_cost': 2}
SCHEMAS = Path(__file__).resolve().parents[2] / 'schemas'
OTHER_BLOCKS = """
piles:
  clear-the-inbox:
    adapter: fleet-inbox
    limit: 100

cycles:
  - name: spring
    until: 2026-12-01
    cadence: {walk: 1d}
"""


def records_of(client) -> dict[str, dict]:
    return {record['name']: record for record in client.get('/api/v1/pursuits').json()['records']}


def test_a_pursuit_is_created_set_deleted_and_round_trips_through_edit(store):
    """A save of the whole set built before a record write is refused, and a comment typed above an entry becomes its notes.

    The documents page's versions panel reads `/documents/pursuits/versions`.
    Each create, set, save and delete that lands leaves one version there.
    The pursuits tab reads one record's versions at `/pursuits/<name>/versions`.
    """
    moments = (NOW + dt.timedelta(seconds=second) for second in itertools.count())
    client = client_for(store, clock=lambda: next(moments))

    created = client.post('/api/v1/pursuits', json={'name': 'walk', 'settings': WALK})
    created_again = client.post('/api/v1/pursuits', json={'name': 'walk', 'settings': WALK})
    commanded = client.post('/api/v1/pursuits', json={'name': 'mail', 'settings': {**WALK, 'resolve': {'command': 'mail --unread'}}})
    slashed = client.post('/api/v1/pursuits', json={'name': 'walk/run', 'settings': WALK})
    loaded = client.get('/api/v1/documents/pursuits').json()
    version = records_of(client)['walk']['version']
    set_once = client.put('/api/v1/pursuits/walk', json={'settings': {**WALK, 'delay_cost': 5}, 'version': version})
    set_stale = client.put('/api/v1/pursuits/walk', json={'settings': {**WALK, 'paused': True}, 'version': version})
    set_unversioned = client.put('/api/v1/pursuits/walk', json={'settings': WALK})
    saved_stale = client.put('/api/v1/documents/pursuits', json={'text': loaded['text'], 'version': loaded['version']})

    edit = client.get('/api/v1/documents/pursuits').json()
    typed = (
        edit['text'].replace('  walk:\n', '  # After lunch.\n  walk:\n')
        + '\n  read:\n    description: Read\n    cadence: 1d\n'
        + OTHER_BLOCKS
    )
    saved = client.put('/api/v1/documents/pursuits', json={'text': typed, 'version': edit['version']})
    after_save = records_of(client)
    reads = {kind: client.get(f'/api/v1/{kind}s').json() for kind in ('pursuit', 'pile', 'cycle')}
    rendered = client.get('/api/v1/documents/pursuits').json()['text']
    deleted_stale = client.delete('/api/v1/pursuits/read', params={'version': version})
    deleted = client.delete('/api/v1/pursuits/read', params={'version': after_save['read']['version']})
    deleted_again = client.delete('/api/v1/pursuits/read', params={'version': after_save['read']['version']})

    assert (created.status_code, created_again.status_code, created_again.json()['changed']) == (201, 200, False)
    assert commanded.status_code == 422
    assert slashed.json()['message'].startswith('pursuits: walk/run: a name holds no /')
    assert [set_once.status_code, set_stale.status_code, set_unversioned.status_code, saved_stale.status_code] == [200, 409, 428, 409]
    assert saved.status_code == 200
    assert after_save['walk']['settings'] == {**WALK, 'delay_cost': 5, 'notes': 'After lunch.'}
    assert after_save['read']['settings'] == {'description': 'Read', 'cadence': '1d'}
    assert rendered == typed
    for kind, read in reads.items():
        jsonschema.Draft7Validator(json.loads((SCHEMAS / f'{kind}-records.schema.json').read_text())).validate(read)
    assert [len(read['records']) for read in reads.values()] == [2, 1, 1]
    assert [deleted_stale.status_code, deleted.json()['changed'], deleted_again.json()['changed']] == [409, True, False]
    assert list(records_of(client)) == ['walk']
    versions = client.get('/api/v1/documents/pursuits/versions').json()
    assert [version['valid_to'] is None for version in versions] == [False, False, False, True]
    assert versions[2]['text'] == rendered
    assert [row['settings']['delay_cost'] for row in client.get('/api/v1/pursuits/walk/versions').json()] == [2, 5, 5]
