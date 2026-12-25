import json

from stand_ins import client_for

from doit import piles
from doit_api.readers.declared_reads import Readers
from doit_api.readers.github import GitHub
from doit_api.settings import ClickHouseSettings
from doit_api.settings import GitHubSettings

PURSUITS = """\
forecast:
  budget_minutes: 120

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
    client.put('/api/v1/documents/pursuits', json={'text': PURSUITS}).raise_for_status()

    client.put('/api/v1/documents/pursuits', json={'text': PURSUITS.replace('delay_cost: 3', 'delay_cost: 5')})
    refused = client.put('/api/v1/documents/pursuits', json={'text': PURSUITS.replace('cadence: 2d', 'cadence: often')})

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

    saved = client.put('/api/v1/documents/pursuits', json={'text': PURSUITS + PILES})
    refused = client.put('/api/v1/documents/pursuits', json={'text': PURSUITS + PILES.replace('fleet-inbox', 'fleet-outbox')})
    weighted = client.put('/api/v1/documents/pursuits', json={'text': PURSUITS.replace('delay_cost: 3', 'weight: 3') + PILES})

    assert saved.status_code == 200
    assert refused.status_code == 422
    assert 'fleet-outbox' in refused.json()['message']
    assert weighted.status_code == 422
    assert 'weight is replaced by delay_cost' in weighted.json()['message']
    assert set(readers.pile_reads) == set(piles.ADAPTERS), 'every adapter that a save accepts has a read'
    assert [json.loads(row['settings'])['adapter'] for row in client.get('/api/v1/history/piles').json()] == ['fleet-inbox']
