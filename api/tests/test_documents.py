import contextlib
import json
import sqlite3

import pytest
from stand_ins import client_for
from stand_ins import save_document

from doit import piles
from doit_api.readers.declared_reads import Readers
from doit_api.readers.github import GitHub
from doit_api.settings import ClickHouseSettings
from doit_api.settings import GitHubSettings
from doit_api.store import MIGRATIONS
from doit_api.store import Store
from doit_api.store import StoreAheadOfRelease

PURSUITS = """\
pursuits:
  tasks:
    description: Clear one task
    cadence: 2d
    delay_cost: 3
    resolve: {app: life, path: /tasks, query: {limit: 3}}
    label: name
    id: id
"""


def test_an_edit_keeps_the_row_it_replaced_and_a_refused_document_writes_nothing(store):
    client = client_for(store)
    save_document(client, 'pursuits', PURSUITS).raise_for_status()

    save_document(client, 'pursuits', PURSUITS.replace('delay_cost: 3', 'delay_cost: 5'))
    refused = save_document(client, 'pursuits', PURSUITS.replace('cadence: 2d', 'cadence: often'))

    versions = client.get('/api/v1/history/pursuits', params={'key': 'tasks'}).json()
    assert [(json.loads(row['settings'])['delay_cost'], row['valid_to'] is None) for row in versions] == [(3, False), (5, True)]
    assert refused.status_code == 422
    assert len(client.get('/api/v1/documents/pursuits/versions').json()) == 2


PILES = """
piles:
  clear-the-inbox:
    adapter: fleet-inbox
    limit: 100
"""


def test_saving_refuses_an_adapter_with_no_reader_and_a_weight_after_the_contract(store):
    """A pile naming an adapter that the service cannot read would never be read, so the document is refused whole.

    A pursuit's `weight` is refused too, naming `delay_cost`, which replaced it.
    """
    client = client_for(store)
    readers = Readers({}, GitHub(GitHubSettings()), ClickHouseSettings())

    saved = save_document(client, 'pursuits', PURSUITS + PILES)
    refused = save_document(client, 'pursuits', PURSUITS + PILES.replace('fleet-inbox', 'fleet-outbox'))
    weighted = save_document(client, 'pursuits', PURSUITS.replace('delay_cost: 3', 'weight: 3') + PILES)

    assert saved.status_code == 200
    assert refused.status_code == 422
    assert 'fleet-outbox' in refused.json()['message']
    assert weighted.status_code == 422
    assert 'weight is replaced by delay_cost' in weighted.json()['message']
    assert set(readers.pile_reads) == set(piles.ADAPTERS), 'every adapter that a save accepts has a read'
    assert [json.loads(row['settings'])['adapter'] for row in client.get('/api/v1/history/piles').json()] == ['fleet-inbox']


def test_a_held_register_with_a_forecast_block_answers_every_view_and_a_save_of_it_is_refused(store):
    """A register saved before the tracked week still holds the block, and the person deletes it at their next save.

    `doit tracked-week set --budget-minutes 60` after the migration, then a
    save of that register: the refusal states the 60 and offers no command
    that would put the block's 90 back.
    """
    client = client_for(store)
    held = '# the day\nforecast:\n  budget_minutes: 90\n\n' + PURSUITS
    with store.write() as connection:
        Store.put(connection, 'documents', 'pursuits', {'text': held, 'edited_by': 'chris'}, '2026-11-01T00:00:00.000Z')

    views = [client.get(path) for path in ('/api/v1/pursuits', '/api/v1/next', '/api/v1/today', '/api/v1/pursuits/register')]
    refused_unset = save_document(client, 'pursuits', held).json()['message']
    week: dict[str, object] = {'hours': None, 'taken': {}, 'habits_inside': {}, 'budget_minutes': 60, 'version': ''}
    client.put('/api/v1/tracked-week', json=week).raise_for_status()
    refused_set = save_document(client, 'pursuits', held)
    saved = save_document(client, 'pursuits', PURSUITS)

    assert [view.status_code for view in views] == [200, 200, 200, 200]
    assert 'lines 2 to 3' in refused_unset
    assert '`doit tracked-week set --budget-minutes 90`' in refused_unset
    assert refused_set.status_code == 422
    assert 'takes 60 minutes a day' in refused_set.json()['message']
    assert '--budget-minutes 90' not in refused_set.json()['message']
    assert saved.status_code == 200


STRETCH = 'items:\n  stretch:\n    description: Stretch\n    cadence: 1w\n'


def test_a_save_names_the_version_it_loaded_and_one_naming_another_or_none_is_refused(store):
    """A save sent again after its answer was lost names the version before it, and is answered 200 with `changed: false`."""
    client = client_for(store)
    template = client.get('/api/v1/documents/review/template').json()

    first = client.put('/api/v1/documents/review', json={'text': STRETCH, 'version': template['version']})
    sent_again = client.put('/api/v1/documents/review', json={'text': STRETCH, 'version': template['version']})
    from_template = client.put('/api/v1/documents/review', json={'text': STRETCH.replace('1w', '2w'), 'version': template['version']})
    unnamed = client.put('/api/v1/documents/review', json={'text': STRETCH.replace('1w', '2w')})

    assert first.status_code == 200
    assert first.json()['version'] == client.get('/api/v1/documents/review').json()['version']
    assert (sent_again.status_code, sent_again.json()['changed']) == (200, False)
    assert from_template.status_code == 409
    assert first.json()['version'] in from_template.json()['message']
    assert unnamed.status_code == 428


def test_a_store_that_a_newer_release_migrated_is_refused_at_open(tmp_path):
    path = tmp_path / 'doit.db'
    Store(path)
    with contextlib.closing(sqlite3.connect(path)) as connection:
        connection.execute(f'PRAGMA user_version = {len(MIGRATIONS) + 1}')

    with pytest.raises(StoreAheadOfRelease) as refused:
        Store(path)

    assert (refused.value.ran, refused.value.held) == (len(MIGRATIONS) + 1, len(MIGRATIONS))
