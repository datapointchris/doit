"""Ships each change in the store's outbox to the fleet's collector, one `doit.resource_changed` log record a change.

The relay reads the outbox in `seq` order, hands a batch to the collector as one
OTLP export, and removes the batch from the outbox only once the collector has
taken it. So a change may ship twice, and its second copy carries the same
CloudEvents id, which the warehouse collapses on. When the collector refuses a
batch for its content, the relay logs the batch and passes over it, because the
collector would refuse it again. Any other failure leaves the batch for the next
pass, after a wait that doubles up to `RETRY_CEILING_SECONDS`.

Each record's attributes take OpenTelemetry's `cloudevents.*` names. Its subject
is `doit/<table>/<key>`, each key column escaped as a path segment, so every
change to one row is found under one name. `fleet.actor` is the login that made
the write, where the row names one, under the attribute the fleet library's
identifiers schema gives it. Its body is the outbox row as JSON.

One process runs the relay, because one pod serves the store.
"""

from __future__ import annotations

import datetime as dt
import enum
import json
import logging
import os
import socket
import threading
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote

import requests
from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
from opentelemetry.logs import SeverityNumber
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import InMemoryLogRecordExporter
from opentelemetry.sdk.logs.export import LogRecordExportResult
from opentelemetry.sdk.logs.export import SimpleLogRecordProcessor
from opentelemetry.sdk.resources import Resource
from opentelemetry.semconv._incubating.attributes.cloudevents_attributes import CLOUDEVENTS_EVENT_ID
from opentelemetry.semconv._incubating.attributes.cloudevents_attributes import CLOUDEVENTS_EVENT_SOURCE
from opentelemetry.semconv._incubating.attributes.cloudevents_attributes import CLOUDEVENTS_EVENT_SPEC_VERSION
from opentelemetry.semconv._incubating.attributes.cloudevents_attributes import CLOUDEVENTS_EVENT_SUBJECT
from opentelemetry.semconv._incubating.attributes.cloudevents_attributes import CLOUDEVENTS_EVENT_TYPE

from .store import OutboxRow
from .store import Store

log = logging.getLogger(__name__)

KIND = 'doit.resource_changed'
SOURCE = 'doit'
# The version of a record's attributes and body, which a reader of the warehouse branches on.
SCHEMA_VERSION = '1'
SCOPE = 'doit_api.warehouse_relay'

BATCH_ROWS = 250
BATCH_BYTES = 4 << 20
POLL_SECONDS = 5.0
RETRY_CEILING_SECONDS = 60.0

# OpenTelemetry's own settings for where logs go. The exporter reads either, and
# OTEL_EXPORTER_OTLP_HEADERS beside them.
ENDPOINT_VARIABLES = ('OTEL_EXPORTER_OTLP_LOGS_ENDPOINT', 'OTEL_EXPORTER_OTLP_ENDPOINT')

IDENTIFIERS_COPY = Path(__file__).parent / 'fleet_library_copies' / 'identifiers-shared-across-stores-schema.json'
ACTOR_ATTRIBUTE = json.loads(IDENTIFIERS_COPY.read_text())['properties']['actor']['x-otel-attribute']


class Answer(enum.Enum):
    TAKEN = 'taken'
    REFUSED = 'refused'
    FAILED = 'failed'


Send = Callable[[list[OutboxRow]], Answer]


def configured() -> bool:
    """Whether OpenTelemetry's environment names a collector to ship to."""
    return any(os.environ.get(name) for name in ENDPOINT_VARIABLES)


def subject_of(change: OutboxRow) -> str:
    return f'{SOURCE}/{change.table_name}/' + '/'.join(quote(str(part), safe='') for part in change.key)


def attributes_of(change: OutboxRow) -> dict[str, str]:
    attributes = {
        'fleet.kind': KIND,
        'fleet.schema_version': SCHEMA_VERSION,
        CLOUDEVENTS_EVENT_ID: change.event_id,
        CLOUDEVENTS_EVENT_SOURCE: SOURCE,
        CLOUDEVENTS_EVENT_SPEC_VERSION: '1.0',
        CLOUDEVENTS_EVENT_TYPE: KIND,
        CLOUDEVENTS_EVENT_SUBJECT: subject_of(change),
    }
    if change.actor:
        attributes[ACTOR_ATTRIBUTE] = change.actor
    return attributes


def body_of(change: OutboxRow) -> str:
    return json.dumps(
        {
            'seq': change.seq,
            'table_name': change.table_name,
            'operation': change.operation,
            'key': change.key,
            'row': change.row,
            'changed_at': change.changed_at,
        },
        separators=(',', ':'),
    )


def nanoseconds_of(stamp: str) -> int:
    """The store's UTC text as Unix nanoseconds."""
    return int(dt.datetime.fromisoformat(stamp).timestamp() * 1_000_000_000)


def otlp_sender(version: str, endpoint: str | None = None, timeout: float | None = None) -> Send:
    """A sender that hands the collector each batch as one export, and reads whether it took the batch.

    The exporter keeps the HTTP status to itself, so a response hook on its
    session records the last one. A 400 or a 413 refuses what the batch holds,
    and any other failure is about the collector or the way to it. The exporter
    retries a 429, 502, 503 or 504 and a lost connection itself, within its
    timeout. `endpoint` is the full logs URL, and None reads OpenTelemetry's
    environment.
    """
    status: list[int | None] = [None]
    session = requests.Session()
    session.hooks['response'].append(lambda answer, *_args, **_kwargs: status.__setitem__(0, answer.status_code))
    exporter = OTLPLogExporter(endpoint=endpoint, timeout=timeout, session=session)
    resource = Resource.create({'service.name': SOURCE, 'service.version': version, 'service.instance.id': socket.gethostname()})

    def send(changes: list[OutboxRow]) -> Answer:
        built = InMemoryLogRecordExporter()
        provider = LoggerProvider(resource=resource)
        provider.add_log_record_processor(SimpleLogRecordProcessor(built))
        logger = provider.get_logger(SCOPE, version=version)
        observed = time.time_ns()
        for change in changes:
            logger.emit(
                timestamp=nanoseconds_of(change.changed_at),
                observed_timestamp=observed,
                severity_number=SeverityNumber.INFO,
                severity_text='INFO',
                event_name=KIND,
                body=body_of(change),
                attributes=attributes_of(change),
            )
        status[0] = None
        if exporter.export(built.get_finished_logs()) is LogRecordExportResult.SUCCESS:
            return Answer.TAKEN
        return Answer.REFUSED if status[0] in (400, 413) else Answer.FAILED

    return send


class WarehouseRelay:
    """A daemon thread shipping the outbox until `stop` is called."""

    def __init__(self, store: Store, send: Send) -> None:
        self.store = store
        self.send = send
        self.failures = 0
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self.run, name='warehouse-relay', daemon=True)

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.stopping.set()
        self.thread.join(timeout=5)

    def run(self) -> None:
        wait = 0.0
        while not self.stopping.wait(wait):
            try:
                wait = self.ship_one_batch()
            except Exception:
                log.exception('warehouse_relay_failed')
                wait = self.backoff()

    def ship_one_batch(self) -> float:
        """Ship the oldest batch waiting, and answer how long to wait before the next."""
        batch = self.store.unshipped(BATCH_ROWS, BATCH_BYTES)
        if not batch:
            self.failures = 0
            return POLL_SECONDS
        answer = self.send(batch)
        span = {'first_seq': batch[0].seq, 'last_seq': batch[-1].seq, 'changes': len(batch)}
        if answer is Answer.FAILED:
            log.warning('warehouse_batch_failed', extra=span)
            return self.backoff()
        if answer is Answer.REFUSED:
            log.error('warehouse_batch_refused', extra=span)
        else:
            log.debug('warehouse_batch_shipped', extra=span)
        self.store.forget_shipped(batch[-1].seq)
        self.failures = 0
        return 0.0

    def backoff(self) -> float:
        self.failures += 1
        return min(POLL_SECONDS * 2 ** (self.failures - 1), RETRY_CEILING_SECONDS)
