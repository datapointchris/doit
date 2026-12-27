"""Each change to the store reaches an OTLP collector as one `doit.resource_changed` record, and leaves the outbox once taken."""

import json
import sqlite3
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest
from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceResponse
from stand_ins import client_for
from stand_ins import save_document

from doit_api.store import MIGRATIONS
from doit_api.store import WAREHOUSE_OUTBOX_SCHEMA
from doit_api.store import Store
from doit_api.warehouse_relay import POLL_SECONDS
from doit_api.warehouse_relay import WarehouseRelay
from doit_api.warehouse_relay import otlp_sender


class Collector:
    """An OTLP/HTTP logs endpoint on a free local port, answering each export with the next status it is given."""

    def __init__(self) -> None:
        self.records: list[dict] = []
        self.statuses: list[int] = []
        collector = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                request = ExportLogsServiceRequest.FromString(self.rfile.read(int(self.headers['Content-Length'])))
                status = collector.statuses.pop(0) if collector.statuses else 200
                if status == 200:
                    for resource_logs in request.resource_logs:
                        for scope_logs in resource_logs.scope_logs:
                            collector.records.extend(
                                {
                                    'attributes': {kv.key: kv.value.string_value for kv in record.attributes},
                                    'body': json.loads(record.body.string_value),
                                }
                                for record in scope_logs.log_records
                            )
                answer = ExportLogsServiceResponse().SerializeToString()
                self.send_response(status)
                self.send_header('Content-Type', 'application/x-protobuf')
                self.send_header('Content-Length', str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)

            def log_message(self, *_args) -> None:
                pass

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.url = f'http://127.0.0.1:{self.server.server_address[1]}/v1/logs'
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def collector() -> Iterator[Collector]:
    started = Collector()
    yield started
    started.server.shutdown()


def relay_to(store: Store, collector: Collector) -> WarehouseRelay:
    return WarehouseRelay(store, otlp_sender('test', endpoint=collector.url, timeout=0.5))


def test_a_logged_entry_ships_under_its_cloudevents_attributes_and_stays_until_the_collector_takes_it(store, collector):
    client = client_for(store)
    save_document(client, 'pursuits', 'pursuits:\n  walk:\n    description: Walk\n    cadence: 1d\n')
    entry = client.post('/api/v1/journal/done', json={'pursuit': 'walk', 'machine': 'Desk.local'}).json()['entry']
    relay = relay_to(store, collector)
    held = len(store.unshipped(250, 1 << 20))

    collector.statuses = [503]
    assert relay.ship_one_batch() == POLL_SECONDS
    assert len(store.unshipped(250, 1 << 20)) == held

    assert 0 < relay.ship_one_batch() < 1
    assert relay.ship_one_batch() == POLL_SECONDS
    assert store.unshipped(250, 1 << 20) == []
    logged = [record for record in collector.records if record['body']['key'] == [entry['id']]]
    assert len(logged) == 1
    attributes, body = logged[0]['attributes'], logged[0]['body']
    assert {name: attributes[name] for name in ('fleet.kind', 'cloudevents.event_source', 'cloudevents.event_subject', 'fleet.actor')} == {
        'fleet.kind': 'doit.resource_changed',
        'cloudevents.event_source': 'doit',
        'cloudevents.event_subject': f'doit/journal_events/{entry["id"]}',
        'fleet.actor': 'chris',
    }
    assert (body['operation'], body['key'], body['row']['pursuit'], json.loads(body['row']['record'])['id']) == (
        'insert',
        [entry['id']],
        'walk',
        entry['id'],
    )
    assert {record['body']['table_name'] for record in collector.records} >= {'journal_events', 'pursuits'}


def test_a_refused_change_holds_back_no_other_and_nothing_is_passed_over_before_the_collector_takes_one(store, collector):
    held = store.unshipped(250, 1 << 20)
    if held:
        store.forget_shipped(held[-1].seq)
    with store.write() as connection:
        Store.add_completion(connection, 'stretch', '2026-12-25', 'chris', '2026-12-25T12:00:00.000Z')
        Store.add_completion(connection, 'stretch', '2026-12-26', 'chris', '2026-12-26T12:00:00.000Z')
    relay = relay_to(store, collector)

    collector.statuses = [400, 400, 400]
    assert relay.ship_one_batch() == POLL_SECONDS
    assert (len(store.unshipped(250, 1 << 20)), collector.records) == (2, [])

    collector.statuses = [400, 400]
    assert 0 < relay.ship_one_batch() < 1
    assert store.unshipped(250, 1 << 20) == []
    assert [record['body']['key'] for record in collector.records] == [['stretch', '2026-12-26']]


def test_a_store_from_before_the_outbox_ships_each_row_it_held_once_with_its_day_and_minutes(tmp_path: Path):
    path = tmp_path / 'doit.db'
    connection = sqlite3.connect(path, isolation_level=None)
    before = MIGRATIONS[: MIGRATIONS.index(WAREHOUSE_OUTBOX_SCHEMA)]
    for number, migration in enumerate(before, start=1):
        connection.executescript(f'BEGIN; {migration} PRAGMA user_version = {number}; COMMIT;')
    at = '2026-12-01T17:00:00.000Z'
    record = json.dumps({'occurred_at': '2026-12-01T12:00:00-05:00', 'duration_minutes': 45})
    connection.execute(
        'INSERT INTO journal_events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)', ('e1', 'walk', 'done', at, 'desk', None, record, 'chris', at)
    )
    connection.close()

    Store(path)
    reopened = Store(path)

    shipped = reopened.unshipped(250, 1 << 20)
    assert [(row.table_name, row.operation, row.key, row.row['occurred_on'], row.row['minutes']) for row in shipped] == [
        ('journal_events', 'snapshot', ['e1'], '2026-12-01', 45.0)
    ]
