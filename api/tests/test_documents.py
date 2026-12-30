import json

import pytest
import sqlalchemy as sa
from stand_ins import client_for
from stand_ins import save_document

from doit import piles
from doit_api.readers.declared_reads import Readers
from doit_api.readers.github import GitHub
from doit_api.settings import ClickHouseSettings
from doit_api.settings import GitHubSettings
from doit_api.store import Store
from doit_api.store import StoreAheadOfRelease
from doit_api.store import StoreBehindRelease
from doit_api.store import release_head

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
forecast:
  budget_minutes: 90

pursuits:
  stretch:
    description: Stretch
    cadence: 1d
"""


def test_a_save_holding_a_forecast_block_is_refused_with_the_budget_the_tracked_week_states(store):
    """A register edited before the tracked week held the forecast's day still carries its `forecast` block, and a save refuses it.

    Where the tracked week states no budget, the refusal offers the block's 90
    to set. After `doit tracked-week set --budget-minutes 60`, it states the 60
    and offers no command that would put the 90 back.
    """
    client = client_for(store)
    refused_unset = save_document(client, 'pursuits', HELD).json()['message']
    week: dict[str, object] = {'hours': None, 'taken': {}, 'habits_inside': {}, 'budget_minutes': 60, 'version': ''}
    client.put('/api/v1/tracked-week', json=week).raise_for_status()
    refused_set = save_document(client, 'pursuits', HELD)

    assert 'lines 1 to 2' in refused_unset
    assert '`doit tracked-week set --budget-minutes 90`' in refused_unset
    assert refused_set.status_code == 422
    assert 'takes 60 minutes a day' in refused_set.json()['message']
    assert '--budget-minutes 90' not in refused_set.json()['message']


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


def test_a_store_a_newer_release_migrated_or_no_migration_reached_is_refused_at_open(postgres):
    """The service's role holds no DDL, so a store short of this release's head is refused as surely as one past it."""
    ahead, empty = postgres.migrated_database(), postgres.empty_database()
    owner = sa.create_engine(postgres.as_owner(ahead))
    with owner.begin() as connection:
        connection.execute(sa.text("UPDATE alembic_version SET version_num = 'f0f0f0f0f0f0'"))
    owner.dispose()

    with pytest.raises(StoreAheadOfRelease) as past:
        Store(postgres.as_app(ahead))
    with pytest.raises(StoreBehindRelease) as short:
        Store(postgres.as_app(empty))
    postgres.drop(ahead)
    postgres.drop(empty)

    assert (past.value.revision, past.value.head) == ('f0f0f0f0f0f0', release_head())
    assert (short.value.revision, short.value.head) == (None, release_head())
