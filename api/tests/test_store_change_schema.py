"""Each change the relay ships matches schemas/store-change-record.schema.json, the source of its shape."""

import json
from pathlib import Path

import jsonschema
from stand_ins import client_for
from stand_ins import save_document

from doit_api.store import Store
from doit_api.store import run
from doit_api.store import shipped_tables
from doit_api.store import table_columns
from doit_api.warehouse_relay import SCHEMA_VERSION
from doit_api.warehouse_relay import body_of

SCHEMA = json.loads((Path(__file__).parents[2] / 'schemas' / 'store-change-record.schema.json').read_text())


def test_each_shipped_change_matches_the_schema_and_a_taken_back_completion_keeps_its_own_key(store):
    client = client_for(store)
    save_document(client, 'pursuits', 'pursuits:\n  walk:\n    description: Walk\n    cadence: 1d\n')
    client.post('/api/v1/journal/done', json={'pursuit': 'walk', 'machine': 'Desk.local', 'duration_minutes': 30})
    at = '2026-12-26T12:00:00.000Z'
    with store.write() as connection:
        Store.add_completion(connection, 'water-filter', '2026-12-20', 'chris', at)
        Store.remove_completion(connection, 'water-filter', '2026-12-20')
        Store.add_completion(connection, 'oil-change', '2026-12-26', 'chris', at)

    changes = store.unshipped(1000, 1 << 24)
    validator = jsonschema.Draft7Validator(SCHEMA)
    for change in changes:
        validator.validate(json.loads(body_of(change)))
    with store.connect() as connection:
        tables = shipped_tables(connection)
        left_out = dict(run(connection, 'SELECT table_name, left_out FROM warehouse_shipped_tables').all())
        columns = {table: sorted(name for name, _ in table_columns(table, connection) if name not in left_out[table]) for table in tables}
    rows = {branch['if']['properties']['table_name']['const']: branch['then']['properties']['row'] for branch in SCHEMA['allOf']}

    assert {table: sorted(row['properties']) for table, row in rows.items()} == columns
    assert sorted(SCHEMA['properties']['table_name']['enum']) == tables
    assert SCHEMA['$id'] == f'urn:doit:store-change-record:v{SCHEMA_VERSION}'
    assert [(change.operation, change.key) for change in changes if change.table_name == 'review_completions'] == [
        ('insert', ['water-filter', '2026-12-20']),
        ('delete', ['water-filter', '2026-12-20']),
        ('insert', ['oil-change', '2026-12-26']),
    ]
