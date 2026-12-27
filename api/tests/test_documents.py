import contextlib
import json
import logging
import sqlite3

import pytest
from stand_ins import client_for
from stand_ins import save_document

from doit import piles
from doit_api import store as store_module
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


HELD = """\
# How to write the register: the template's instructions.

forecast:
  budget_minutes: 90

pursuits:
  # Tasks wait in life.
  #
  # The oldest go first.
  tasks:
    description: Clear one task
    cadence: 2d
    delay_cost: 3
    # The query keeps the list short.
    resolve: {app: life, path: /tasks, query: {limit: 3}}
    label: name
    id: id
  stretch:
    description: Stretch
    cadence: 1d
    delay_cost: 3

cycles:
  - name: tidy-up
    until: 2026-09-05
    cadence: {tasks: 1d}
  - name: tidy-up
    until: 2030-01-05
    cadence: {tasks: 1d}
"""


def test_the_move_makes_records_of_a_held_register_and_a_save_still_refuses_its_forecast_block(tmp_path, monkeypatch, caplog):
    """A register saved before the records still holds its text, and the store's next open moves it once.

    The text holds a lapsed `tidy-up` cycle and a copy given a new `until`,
    which the release that saved it accepted. The move names the copy
    `tidy-up-2`, so the service starts and each cycle keeps its effect.
    Each comment in an entry lands in that entry's notes. The template's
    header and the `forecast` block are dropped, and the documents history
    keeps the text. A save of the held text still refuses the block, and
    after `doit tracked-week set --budget-minutes 60` the refusal states the
    60 and offers no command that would put the block's 90 back.
    """
    path = tmp_path / 'doit.db'
    monkeypatch.setattr(store_module, 'MIGRATIONS', MIGRATIONS[:13])
    with Store(path).write() as connection:
        Store.put(connection, 'documents', 'pursuits', {'text': HELD, 'edited_by': 'chris'}, '2026-11-01T00:00:00.000Z')
    monkeypatch.setattr(store_module, 'MIGRATIONS', MIGRATIONS)
    with caplog.at_level(logging.INFO, logger='doit_api.store'):
        store = Store(path)
        Store(path)

    client = client_for(store)
    views = [client.get(path) for path in ('/api/v1/pursuits', '/api/v1/next', '/api/v1/today', '/api/v1/pursuits/register')]
    records = {record['name']: record for record in client.get('/api/v1/pursuits').json()['records']}
    refused_unset = save_document(client, 'pursuits', HELD).json()['message']
    week: dict[str, object] = {'hours': None, 'taken': {}, 'habits_inside': {}, 'budget_minutes': 60, 'version': ''}
    client.put('/api/v1/tracked-week', json=week).raise_for_status()
    refused_set = save_document(client, 'pursuits', HELD)
    rendered = client.get('/api/v1/documents/pursuits').json()['text']
    saved = save_document(client, 'pursuits', rendered)

    moves = [record for record in caplog.records if record.getMessage() == 'register_moved_into_records']
    assert [(move.pursuits, move.with_notes, move.blocks_dropped, move.cycles_renamed) for move in moves] == [
        (2, 1, ['forecast'], ['tidy-up as tidy-up-2'])
    ]
    assert [view.status_code for view in views] == [200, 200, 200, 200]
    assert [record['name'] for record in client.get('/api/v1/cycles').json()['records']] == ['tidy-up', 'tidy-up-2']
    assert records['tasks']['settings']['notes'] == 'Tasks wait in life.\n\nThe oldest go first.\nThe query keeps the list short.'
    assert (records['tasks']['edited_by'], 'notes' in records['stretch']['settings']) == ('chris', False)
    versions = client.get('/api/v1/documents/pursuits/versions').json()
    assert [(version['text'], version['edited_by'], version['valid_to'] is None) for version in versions] == [
        (HELD, 'chris', False),
        (rendered, 'chris', True),
    ]
    assert 'lines 3 to 4' in refused_unset
    assert '`doit tracked-week set --budget-minutes 90`' in refused_unset
    assert refused_set.status_code == 422
    assert 'takes 60 minutes a day' in refused_set.json()['message']
    assert '--budget-minutes 90' not in refused_set.json()['message']
    assert (saved.status_code, saved.json()['changed']) == (200, False)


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
