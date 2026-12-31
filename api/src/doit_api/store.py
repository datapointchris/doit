"""doit's store: one Postgres database holding the config, the journal and what the service computed.

Five kinds of table live here.

**Config, versioned.** The three documents a person edits (`pursuits`,
`review`, `sources`) are kept as their text in `documents`, comments and
layout included, and each entry in them is a row of its own table. Every one of
those tables follows the SQL:2011 system-versioned temporal-table pattern: a row
carries `valid_from`, and a trigger copies the row an update or a delete replaced
into `<table>_history` with the `valid_to` that closed it. Postgres has no native
system versioning, so the triggers are the mechanism. The table can then be read
as of any instant, and two reads diff. The tracked week is config of the same
kind that no document holds: `doit tracked-week set` writes its one row. Each
scenario is a row of `scenarios`, its text kept as typed. A delete sets its
`deleted_at`, so its history keeps every version.

**Records, appended.** The journal, forecast readings and the desk nudge's answers
are events. Each is keyed on what identifies it: a journal entry's UUIDv7, a
reading's machine and moment, and an answer's nudge and answer. So a write sent
again adds nothing. A journal entry keeps its day and its minutes beside it, as
`doit.journal` reads them, so a reader outside doit takes doit's answer.

**Review completions and desk nudge answers, appended and versioned.** Each is
an event a person can get wrong, so one can be taken back. A nudge's timing
answer is taken back by the answer that replaces it. Both tables carry the same
triggers as the config tables, and a row is valid from the moment it was stored.
A delete leaves the row in the table's `_history`. A completion's `done_on` is the
day it says the thing happened, which an entry recorded late sets apart from when
it was stored.

**State the service keeps.** The offered counts, the standing draw and the
evidence cache are small rows the service rewrites. Offers are counted twice,
as a lifetime total and as a row per day, because a report over a window can only
read the second.

**The page's logins.** pybrowserlogin's `PostgresStore` keeps each login attempt
and browser session in `browser_login_attempts` and `browser_sessions`, on a
connection of its own from this store's pool. A session row identifies a live
login, so neither table ships, and its writes need not wait on the writer lock.

**The warehouse outbox.** Each change to a shipped table writes a row to
`warehouse_outbox` in the transaction that made it, holding the changed row
whole. The SQL function `ship_row` builds every outbox row, keyed and cut by
the table's row in `warehouse_shipped_tables`. A trigger on each shipped table
calls it through `ship_change`, and `ship_snapshot` calls it for each row a
table holds. `ship_each_table` writes each table's declaration and trigger at
the end of every migrate run, so a table a migration adds ships with nothing
written for it. `NOT_SHIPPED` names each table left out and why. When a table
first ships, when its declaration changes, and after any run that applied a
migration, its rows as they stand are copied in as `snapshot` rows. A row ships under a key that never names another row later.
Every write holds the one writer lock, an advisory lock held to its commit, so
`seq` is the order the changes committed in, and the relay in `warehouse_relay`
ships past it.

Alembic owns the schema, from the revisions under `doit_api/migrations`. The
migrate Job runs them as the database's owner before a release serves. The
service signs in as the app role, which holds no DDL, and refuses a store at
any revision but this release's head.

A timestamp the service writes is ISO 8601 UTC text with its `Z`, to the
millisecond, so a column sorts as it reads. A record's own times keep the offset
they were written with, because the local day an entry landed on is part of what
it says. So timestamps and JSON stay text, as SQLite held them.

Every write waits up to `LOCK_TIMEOUT_MS` for the writer lock or a row lock.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import logging
import re
import threading
from collections.abc import Callable
from collections.abc import Iterable
from collections.abc import Iterator
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import sqlalchemy as sa
from alembic import command
from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from alembic.util import CommandError
from pybrowserlogin.postgresstore import SCHEMA as PYBROWSERLOGIN_SCHEMA
from pybrowserlogin.postgresstore import PostgresStore

from doit import journal
from doit import pursuits
from doit import pursuits_text

log = logging.getLogger(__name__)

LOCK_TIMEOUT_MS = 10_000
CONNECT_TIMEOUT_SECONDS = 10

# The advisory lock every write takes, 'doit' as four bytes. The migrate run takes it too.
WRITER_LOCK = 0x646F6974

MIGRATIONS = 'doit_api:migrations'

# Each versioned table, its key column, and the columns an edit compares. The
# history table holds the same columns plus `valid_to`.
VERSIONED: dict[str, tuple[str, tuple[str, ...]]] = {
    'documents': ('name', ('text', 'edited_by')),
    'pursuits': ('name', ('settings', 'edited_by')),
    'pursuit_cycles': ('name', ('settings', 'edited_by')),
    'review_entries': ('id', ('block', 'description', 'cadence', 'command', 'show')),
    'sources': ('id', ('block', 'adapter', 'command', 'timeout', 'lanes')),
    # Read by entry, which holds one row a day, so nothing writes it through `put`.
    'review_completions': ('entry', ('done_on', 'recorded_by', 'stored_at')),
    'desk_nudge_answers': ('nudge_id', ('answer', 'fired_at', 'answered_at', 'machine', 'recorded_by', 'stored_at')),
    'focuses': ('focus_id', ('statement', 'until', 'emphasis', 'set_by', 'set_at', 'ended_at', 'end_reason')),
    'piles': ('name', ('settings', 'edited_by')),
    'tracked_week': ('singleton', ('hours', 'taken', 'habits_inside', 'budget_minutes', 'edited_by')),
    'goals': ('name', ('settings', 'ended_at', 'end_reason', 'set_by', 'set_at')),
    'scenarios': ('name', ('text', 'edited_by', 'deleted_at')),
}

# Each block of the register, and the table that holds its entries as records.
RECORD_TABLES = {'pursuits': 'pursuits', 'piles': 'piles', 'cycles': 'pursuit_cycles'}

# A period's columns beside its goal. Its key is its goal and its first day,
# so it stays out of VERSIONED, whose readers key on one column, and
# `goal_period_history` reads its history.
GOAL_PERIOD_VALUES = ('starts_on', 'ends_on', 'amount', 'done', 'closed_at', 'frozen_at', 'review', 'reviewed_at', 'note')

# The column a table lists its rows by where SQLite listed them by rowid: the
# order each row was first stored in. It is the store's own, so no row ships it.
STORED_ORDER = 'stored_order'


def settings_text(block: str, settings: dict) -> str:
    """A record's settings as its `settings` column holds them: JSON, a date as its ISO text.

    The fields stand in the order the text renders them, and every value keeps
    the order it was written in, because a heading tries its groups in that order.
    """
    return json.dumps(pursuits_text.in_field_order(block, settings), default=str)


def records_of(document: dict) -> dict[str, list[tuple[str, str]]]:
    """Each block's records in a register, as each name and its settings column, in the register's order.

    A cycle's name keys its record, so its settings leave the name out. Notes
    holding nothing are left out, so a record's version moves only with what it says.
    """
    found: dict[str, list[tuple[str, str]]] = {}
    for block in RECORD_TABLES:
        declared = document.get(block) or ({} if block != 'cycles' else [])
        entries = [(entry['name'], entry) for entry in declared] if isinstance(declared, list) else list(declared.items())
        found[block] = [(str(name), settings_text(block, stored_settings(block, entry))) for name, entry in entries]
    return found


def stored_settings(block: str, entry: dict) -> dict:
    """An entry's settings as its record holds them: no name for a cycle, and no empty notes."""
    return {
        field: value
        for field, value in entry.items()
        if not (block == 'cycles' and field == 'name') and not (field == 'notes' and not str(value or '').strip())
    }


def register_of(held: dict[str, list[Record]]) -> dict:
    """The register the records hold, in its order, typed as a read of its text types it."""
    return pursuits.register_from_records(
        *({record.name: json.loads(record.settings) for record in held[block]} for block in pursuits_text.BLOCKS)
    )


def journal_answers(record: dict, now: dt.datetime) -> tuple[str | None, float | None]:
    """An entry's day in the zone of `now` and its minutes, each as `doit.journal` reads them."""
    day = journal.local_day(record, now)
    return (day.isoformat() if day else None, journal.recorded_minutes(record))


def run(connection: sa.Connection, statement: str, parameters: Mapping[str, Any] | None = None) -> sa.CursorResult:
    """One statement with named binds, as `:name`, on ``connection``."""
    return connection.execute(sa.text(statement), dict(parameters or {}))


def alembic_config(url: sa.URL | str | None = None) -> AlembicConfig:
    """Alembic's config for this release's revisions, logging in at ``url`` where it is given."""
    config = AlembicConfig()
    config.set_main_option('script_location', MIGRATIONS)
    config.attributes['configure_logger'] = False
    if url is not None:
        config.attributes['url'] = url
    return config


def release_head() -> str:
    """The revision this release's newest migration leaves a store at."""
    head = ScriptDirectory.from_config(alembic_config()).get_current_head()
    assert head is not None, 'the release holds its migrations'
    return head


def upgrade(owner_url: sa.URL | str) -> None:
    """Run each migration the store at ``owner_url`` has not run, as the migrate Job does, signed in as its owner."""
    command.upgrade(alembic_config(owner_url), 'head')


def tables_created_by(schema: str) -> tuple[str, ...]:
    return tuple(sorted(re.findall(r'CREATE TABLE (?:IF NOT EXISTS )?(\w+)', schema)))


# Each table the pinned pybrowserlogin declares, named by the library's own
# schema rather than the revision's copy of it. A release that adds a table
# therefore keeps that table out of the warehouse before any migration creates it.
BROWSER_LOGIN_TABLES = tables_created_by(PYBROWSERLOGIN_SCHEMA)

# Each table whose changes stay out of the warehouse, and why. Every other table
# ships, except the outbox and the `_history` tables, whose versions each ship as
# they are written.
NOT_SHIPPED = {
    'draws': 'the standing draw, rewritten at each draw',
    'evidence_cache': "the apps' last answers, rewritten at each read",
    'offer_counts': 'the lifetime total, which offer_counts_by_day holds day by day',
    'imports': 'nothing writes it',
    'pursuits_text_versions': 'each text the records rendered after a write, which the record tables, shipped, already hold',
    'alembic_version': 'the revision the store stands at, which the release names',
    'warehouse_shipped_tables': 'what each shipped table ships, which every migrate run writes again',
    **dict.fromkeys(BROWSER_LOGIN_TABLES, "the page's login state: each started login's PKCE verifier and nonce, and each live session"),
}

# The columns that key each shipped row, where they are not the table's primary
# key. A review completion's id was a rowid that SQLite gave again once the newest
# row was deleted, so completions shipped under their entry and day, and the
# warehouse still keys them so.
RECORD_KEYS = {'review_completions': ('entry', 'done_on')}

OUTBOX_COLUMNS = 'event_id, table_name, record_key, operation, "row", actor, changed_at'


def hold_the_writer_lock(connection: sa.Connection) -> None:
    """Wait up to `LOCK_TIMEOUT_MS` for the writer lock, and hold it until the transaction ends."""
    run(connection, f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT_MS}ms'")
    run(connection, 'SELECT pg_advisory_xact_lock(:lock)', {'lock': WRITER_LOCK})


def shipped_tables(connection: sa.Connection) -> list[str]:
    names: Iterable[str] = run(
        connection,
        """
        SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = current_schema() AND c.relkind = 'r' ORDER BY c.relname
        """,
    ).scalars()
    return [name for name in names if not name.endswith('_history') and name != 'warehouse_outbox' and name not in NOT_SHIPPED]


def table_columns(table: str, connection: sa.Connection) -> list[tuple[str, bool]]:
    """Each column of ``table`` in its order, and whether the database computes it."""
    rows = run(
        connection,
        """
        SELECT attname, attgenerated <> '' FROM pg_attribute
        WHERE attrelid = CAST(:table AS regclass) AND attnum > 0 AND NOT attisdropped ORDER BY attnum
        """,
        {'table': table},
    )
    return [(name, generated) for name, generated in rows]


def record_key_columns(table: str, connection: sa.Connection) -> list[str]:
    """The columns that key each shipped row of `table`, chosen so a key never names another row later."""
    if table in RECORD_KEYS:
        return list(RECORD_KEYS[table])
    return list(
        run(
            connection,
            """
            SELECT a.attname FROM pg_index i
            JOIN LATERAL unnest(CAST(i.indkey AS int2[])) WITH ORDINALITY AS k(attnum, place) ON true
            JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = k.attnum
            WHERE i.indrelid = CAST(:table AS regclass) AND i.indisprimary ORDER BY k.place
            """,
            {'table': table},
        ).scalars()
    )


def left_out_columns(table: str, connection: sa.Connection) -> list[str]:
    """The columns a shipped row of ``table`` leaves out: each the database computes, and `stored_order`."""
    return [name for name, generated in table_columns(table, connection) if generated or name == STORED_ORDER]


def ship_each_table(connection: sa.Connection, *, migrated: bool) -> None:
    """Declare what each shipped table ships in `warehouse_shipped_tables`, give it its trigger, and copy in the rows that need it.

    `ship_row` keys and cuts every outbox row by that table's row, so this is
    the one place the rule is written. A table whose row changed, as after a
    column is added, or that had none, ships its rows as they stand, once.
    Where ``migrated``, every table does, because a migration may have changed
    rows with no trigger to see it, as a column added with a default does. A
    table that stopped shipping loses its trigger and its row.
    """
    held = {
        name: (list(key), list(left_out))
        for name, key, left_out in run(connection, 'SELECT table_name, record_key, left_out FROM warehouse_shipped_tables')
    }
    triggered: set[str] = set(
        run(
            connection,
            """
            SELECT c.relname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
            WHERE NOT t.tgisinternal AND t.tgname = c.relname || '_ships_each_change'
            """,
        ).scalars()
    )
    tables = shipped_tables(connection)
    for table in sorted(triggered - set(tables)):
        run(connection, f'DROP TRIGGER {table}_ships_each_change ON {table}')
    run(connection, 'DELETE FROM warehouse_shipped_tables WHERE table_name <> ALL(:tables)', {'tables': tables})
    for table in tables:
        key, left_out = wanted = (record_key_columns(table, connection), left_out_columns(table, connection))
        if held.get(table) != wanted:
            run(
                connection,
                """
                INSERT INTO warehouse_shipped_tables (table_name, record_key, left_out) VALUES (:table, :key, :left_out)
                ON CONFLICT (table_name) DO UPDATE SET record_key = excluded.record_key, left_out = excluded.left_out
                """,
                {'table': table, 'key': key, 'left_out': left_out},
            )
        if table not in triggered:
            run(
                connection,
                f'CREATE TRIGGER {table}_ships_each_change AFTER INSERT OR UPDATE OR DELETE ON {table} '
                'FOR EACH ROW EXECUTE FUNCTION ship_change()',
            )
        if migrated or held.get(table) != wanted:
            run(connection, 'SELECT ship_snapshot(:table)', {'table': table})


@dataclass(frozen=True)
class OutboxRow:
    """One change waiting in the outbox, as the relay ships it."""

    seq: int
    event_id: str
    table_name: str
    key: list
    operation: str
    row: dict
    actor: str | None
    changed_at: str


def stamp(at: dt.datetime) -> str:
    """An instant as the store writes it: ISO 8601 UTC to the millisecond, with its `Z`."""
    return at.astimezone(dt.UTC).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'


def utc_of(text: str) -> str:
    """A record's own ISO 8601 time, offset and all, as the store's UTC text; the text itself where it does not parse."""
    try:
        parsed = dt.datetime.fromisoformat(text)
    except ValueError:
        return text
    if parsed.tzinfo is None:
        parsed = parsed.astimezone()
    return stamp(parsed)


@dataclass(frozen=True)
class Document:
    name: str
    text: str
    edited_by: str
    valid_from: str


@dataclass(frozen=True)
class Record:
    """One pursuit, pile or cycle as its table holds it, its settings as JSON text."""

    name: str
    settings: str
    edited_by: str | None
    position: int | None
    valid_from: str


class StoreAheadOfRelease(RuntimeError):
    """The store stands at a revision this release does not hold, so a newer release migrated it past what this one reads."""

    def __init__(self, revision: str, head: str) -> None:
        self.revision = revision
        self.head = head
        super().__init__(
            f'the store stands at revision {revision}, which this release of doit-api does not hold; its newest is {head}. '
            'A newer release migrated it, so run that release, or restore a dump taken before it.'
        )


class StoreBehindRelease(RuntimeError):
    """The store stands short of this release's head, so the migrate Job has not run this release's migrations."""

    def __init__(self, revision: str | None, head: str) -> None:
        self.revision = revision
        self.head = head
        standing = f'stands at revision {revision}' if revision else 'has run no migration'
        super().__init__(
            f'the store {standing}, and this release of doit-api reads revision {head}. '
            "Run this release's `doit-api-migrate` as the database's owner."
        )


class Store:
    """The database at `url`, which must stand at this release's head when it opens.

    A store that a newer release migrated is refused, because this release would
    read tables whose meaning moved past it and answer from them with no error.
    One the migrations have not reached is refused too, because the service's
    role holds no DDL to run them.
    """

    def __init__(self, url: sa.URL | str) -> None:
        self.engine = sa.create_engine(
            url,
            pool_pre_ping=True,
            connect_args={'application_name': 'doit-api', 'connect_timeout': CONNECT_TIMEOUT_SECONDS},
        )
        self.writing = threading.Lock()
        head = release_head()
        revision = self.revision()
        if revision != head:
            try:
                known = revision is not None and ScriptDirectory.from_config(alembic_config()).get_revision(revision) is not None
            except CommandError:
                known = False
            if revision is not None and not known:
                raise StoreAheadOfRelease(revision, head)
            raise StoreBehindRelease(revision, head)

    def revision(self) -> str | None:
        """The revision the store stands at, or None where no migration ran."""
        with self.connect() as connection:
            if run(connection, "SELECT to_regclass('alembic_version')").scalar() is None:
                return None
            return run(connection, 'SELECT version_num FROM alembic_version').scalar()

    @contextlib.contextmanager
    def connect(self) -> Iterator[sa.Connection]:
        with self.engine.connect() as connection:
            yield connection

    @contextlib.contextmanager
    def write(self) -> Iterator[sa.Connection]:
        """One write transaction, holding the writer lock to its commit, so each change's `seq` is the order it committed in."""
        with self.writing, self.engine.begin() as connection:
            hold_the_writer_lock(connection)
            yield connection

    @contextlib.contextmanager
    def driver_connection(self) -> Iterator[Any]:
        """One transaction on psycopg's own connection, committed where the block ends without an exception."""
        with self.engine.begin() as connection:
            yield connection.connection

    def ping(self) -> None:
        with self.connect() as connection:
            run(connection, 'SELECT 1')

    def browser_logins(self) -> PostgresStore:
        """pybrowserlogin's store over this database, on a connection of its own from the store's pool."""
        return PostgresStore(connections=self.driver_connection)

    def unshipped(self, most_rows: int, most_bytes: int) -> list[OutboxRow]:
        """The oldest changes waiting in the outbox, up to `most_rows` and `most_bytes` of rows, and always the first."""
        with self.connect() as connection:
            rows = run(
                connection, f'SELECT seq, {OUTBOX_COLUMNS} FROM warehouse_outbox ORDER BY seq LIMIT :most', {'most': most_rows}
            ).mappings()
            batch: list[OutboxRow] = []
            size = 0
            for row in rows:
                size += len(row['row'])
                if batch and size > most_bytes:
                    break
                batch.append(
                    OutboxRow(
                        seq=row['seq'],
                        event_id=row['event_id'],
                        table_name=row['table_name'],
                        key=json.loads(row['record_key']),
                        operation=row['operation'],
                        row=json.loads(row['row']),
                        actor=row['actor'],
                        changed_at=row['changed_at'],
                    )
                )
        return batch

    def forget_shipped(self, through: int) -> None:
        """Remove each change up to `through`, once the collector holds them."""
        with self.write() as connection:
            run(connection, 'DELETE FROM warehouse_outbox WHERE seq <= :through', {'through': through})

    def document(self, name: str) -> Document | None:
        with self.connect() as connection:
            row = Store.document_in(connection, name)
        return None if row is None else Document(name=name, **row)

    @staticmethod
    def document_in(connection: sa.Connection, name: str) -> dict | None:
        """A document's text, who saved it and when, as ``connection`` sees it, or None where none was saved."""
        row = run(connection, 'SELECT text, edited_by, valid_from FROM documents WHERE name = :name', {'name': name}).mappings().first()
        return None if row is None else dict(row)

    def document_versions(self, name: str) -> list[dict]:
        """Every version of a document, oldest first, the current one last with no `valid_to`."""
        with self.connect() as connection:
            rows = run(
                connection,
                """
                SELECT text, edited_by, valid_from, valid_to FROM documents_history WHERE name = :name
                UNION ALL
                SELECT text, edited_by, valid_from, NULL FROM documents WHERE name = :name
                ORDER BY valid_from
                """,
                {'name': name},
            ).mappings()
            return [dict(row) for row in rows]

    def history(self, table: str, key_value: str | None = None) -> list[dict]:
        """Every version of a versioned table's rows, oldest first, the current ones with no `valid_to`."""
        key, values = VERSIONED[table]
        columns = ', '.join((key, *values, 'valid_from'))
        where = f'WHERE {key} = :key' if key_value is not None else ''
        with self.connect() as connection:
            found = run(
                connection,
                f"""
                SELECT {columns}, valid_to FROM {table}_history {where}
                UNION ALL
                SELECT {columns}, NULL AS valid_to FROM {table} {where}
                ORDER BY valid_from, {key}
                """,
                {'key': key_value} if key_value is not None else {},
            ).mappings()
            return [dict(row) for row in found]

    @staticmethod
    def replace(connection: sa.Connection, table: str, wanted: dict[object, dict], at: str) -> dict[str, list]:
        """Make a versioned table hold exactly `wanted`, keyed by its key column, and say what moved."""
        key, _ = VERSIONED[table]
        moved: dict[str, list] = {'added': [], 'changed': [], 'removed': []}
        held: Sequence[Any] = run(connection, f'SELECT {key} FROM {table} ORDER BY {key}').scalars().all()
        for gone in [name for name in held if name not in wanted]:
            run(connection, f'DELETE FROM {table} WHERE {key} = :key', {'key': gone})
            moved['removed'].append(gone)
        for name, row in wanted.items():
            outcome = Store.put(connection, table, name, row, at)
            if outcome != 'unchanged':
                moved[outcome].append(name)
        return moved

    @staticmethod
    def put(connection: sa.Connection, table: str, key_value: object, row: dict, at: str) -> str:
        """Write one row of a versioned table, and say whether it was `added`, `changed` or `unchanged`.

        A row whose values are unchanged is left alone, so its history does not
        grow a version that changed nothing.
        """
        key, values = VERSIONED[table]
        bound = {'key': key_value, 'valid_from': at, **{column: row.get(column) for column in values}}
        held = run(connection, f'SELECT {", ".join(values)} FROM {table} WHERE {key} = :key', {'key': key_value}).mappings().first()
        if held is None:
            columns = ', '.join((key, *values, 'valid_from'))
            placeholders = ', '.join(f':{name}' for name in ('key', *values, 'valid_from'))
            run(connection, f'INSERT INTO {table} ({columns}) VALUES ({placeholders})', bound)
            return 'added'
        if [held[column] for column in values] == [bound[column] for column in values]:
            return 'unchanged'
        assignments = ', '.join(f'{column} = :{column}' for column in values)
        run(connection, f'UPDATE {table} SET {assignments}, valid_from = :valid_from WHERE {key} = :key', bound)
        return 'changed'

    def records(self) -> dict[str, list[Record]]:
        """Every pursuit, pile and cycle, by block, each block in the register's order."""
        with self.connect() as connection:
            return Store.records_in(connection)

    @staticmethod
    def records_in(connection: sa.Connection) -> dict[str, list[Record]]:
        """Every pursuit, pile and cycle as ``connection`` sees it, so a write compares against what it replaces in its own transaction.

        A record with no position, as SQLite sorted a null, comes first.
        """
        return {
            block: [
                Record(*row)
                for row in run(
                    connection,
                    f'SELECT name, settings, edited_by, position, valid_from FROM {table} ORDER BY position NULLS FIRST, {STORED_ORDER}',
                )
            ]
            for block, table in RECORD_TABLES.items()
        }

    @staticmethod
    def write_records(
        connection: sa.Connection, held: dict[str, list[Record]], wanted: dict[str, list[tuple[str, str]]], edited_by: str, at: str
    ) -> dict[str, dict[str, list[str]]]:
        """Make each record table hold exactly ``wanted``, in its order, and say what moved in each block.

        A record whose settings move keeps what it replaced in history. One that
        only moves place in the order keeps no version, because its table's
        history triggers fire only on `settings` and `edited_by`, and a reorder
        writes `position` alone.
        """
        moved: dict[str, dict[str, list[str]]] = {}
        for block, table in RECORD_TABLES.items():
            before = {record.name: record for record in held[block]}
            names = {name for name, _ in wanted[block]}
            moved[block] = {'added': [], 'changed': [], 'removed': [name for name in before if name not in names]}
            for name in moved[block]['removed']:
                run(connection, f'DELETE FROM {table} WHERE name = :name', {'name': name})
            for position, (name, settings) in enumerate(wanted[block]):
                old = before.get(name)
                bound = {'name': name, 'settings': settings, 'edited_by': edited_by, 'position': position, 'at': at}
                if old is None:
                    run(
                        connection,
                        f'INSERT INTO {table} (name, settings, edited_by, position, valid_from) '
                        'VALUES (:name, :settings, :edited_by, :position, :at)',
                        bound,
                    )
                    moved[block]['added'].append(name)
                elif old.settings != settings:
                    run(
                        connection,
                        f'UPDATE {table} SET settings = :settings, edited_by = :edited_by, position = :position, valid_from = :at '
                        'WHERE name = :name',
                        bound,
                    )
                    moved[block]['changed'].append(name)
                elif old.position != position:
                    run(connection, f'UPDATE {table} SET position = :position WHERE name = :name', bound)
        return moved

    @staticmethod
    def add_pursuits_text(connection: sa.Connection, text: str, edited_by: str, at: str) -> None:
        """Keep ``text`` as the pursuits text that a write by ``edited_by`` at ``at`` left."""
        run(
            connection,
            'INSERT INTO pursuits_text_versions (text, edited_by, valid_from) VALUES (:text, :edited_by, :at)',
            {'text': text, 'edited_by': edited_by, 'at': at},
        )

    @staticmethod
    def newest_pursuits_text(connection: sa.Connection) -> dict | None:
        """The text the newest write of the records left, with who wrote it and when, or None where none was written."""
        row = run(connection, 'SELECT text, edited_by, valid_from FROM pursuits_text_versions ORDER BY id DESC LIMIT 1').mappings().first()
        return None if row is None else dict(row)

    def pursuits_text_versions(self) -> list[dict]:
        """Each text the records rendered after a write, oldest first, each closed by the next and the newest with no `valid_to`."""
        with self.connect() as connection:
            rows = run(
                connection,
                """
                SELECT text, edited_by, valid_from, LEAD(valid_from) OVER (ORDER BY id) AS valid_to
                FROM pursuits_text_versions ORDER BY id
                """,
            ).mappings()
            return [dict(row) for row in rows]

    def journal(self) -> list[dict]:
        """Every journal entry, ordered by the instant it says the thing happened."""
        with self.connect() as connection:
            records: Sequence[str] = run(connection, 'SELECT record FROM journal_events ORDER BY occurred_at, id').scalars().all()
        return [json.loads(record) for record in records]

    def journal_without_state_snapshots(self) -> list[dict]:
        """Every journal entry as `journal` orders them, each without its `state_at_log`.

        That snapshot is most of an entry's bytes and no view reads it, so
        Postgres cuts it out before Python parses the rest.
        """
        with self.connect() as connection:
            records: Iterable[str] = run(
                connection, "SELECT (CAST(record AS jsonb) - 'state_at_log')::text FROM journal_events ORDER BY occurred_at, id"
            ).scalars()
            return [json.loads(record) for record in records]

    @staticmethod
    def append_records(connection: sa.Connection, records: list[dict], recorded_by: str, now: dt.datetime) -> int:
        """Store each record not already held by its id, and say how many were new."""
        added = 0
        for record in records:
            when = journal.occurred(record)
            occurred_on, minutes = journal_answers(record, now)
            cursor = run(
                connection,
                """
                INSERT INTO journal_events
                    (id, pursuit, event, occurred_at, occurred_on, minutes, machine, actor, record, recorded_by, stored_at)
                VALUES (:id, :pursuit, :event, :occurred_at, :occurred_on, :minutes, :machine, :actor, :record, :recorded_by, :stored_at)
                ON CONFLICT (id) DO NOTHING
                """,
                {
                    'id': record['id'],
                    'pursuit': str(record.get('pursuit') or ''),
                    'event': record['event'],
                    'occurred_at': stamp(when) if when else '',
                    'occurred_on': occurred_on,
                    'minutes': minutes,
                    'machine': str(record.get('machine') or ''),
                    'actor': record.get('actor'),
                    'record': json.dumps(record, separators=(',', ':'), default=str),
                    'recorded_by': recorded_by,
                    'stored_at': stamp(now),
                },
            )
            added += cursor.rowcount
        return added

    def append(self, records: list[dict], recorded_by: str, now: dt.datetime) -> int:
        if not records:
            return 0
        with self.write() as connection:
            return self.append_records(connection, records, recorded_by, now)

    def review_stamps(self) -> dict[str, str]:
        """Each entry's newest completion day, the map a review reads as `last`."""
        with self.connect() as connection:
            rows = run(connection, 'SELECT entry, MAX(done_on) FROM review_completions GROUP BY entry ORDER BY entry').all()
        return dict(rows)

    @staticmethod
    def add_completion(connection: sa.Connection, entry: str, day: str, recorded_by: str, at: str) -> int:
        cursor = run(
            connection,
            'INSERT INTO review_completions (entry, done_on, recorded_by, stored_at) VALUES (:entry, :day, :recorded_by, :at) '
            'ON CONFLICT DO NOTHING',
            {'entry': entry, 'day': day, 'recorded_by': recorded_by, 'at': at},
        )
        return cursor.rowcount

    @staticmethod
    def remove_completion(connection: sa.Connection, entry: str, day: str) -> int:
        """Take back one day's completion, which the table's trigger keeps in history."""
        return run(
            connection, 'DELETE FROM review_completions WHERE entry = :entry AND done_on = :day', {'entry': entry, 'day': day}
        ).rowcount

    def review_completions(self, entry: str) -> list[dict]:
        """Every completion an entry holds, oldest day first."""
        with self.connect() as connection:
            rows = run(
                connection,
                'SELECT entry, done_on, recorded_by, stored_at FROM review_completions WHERE entry = :entry ORDER BY done_on',
                {'entry': entry},
            ).mappings()
            return [dict(row) for row in rows]

    def readings(self) -> list[dict]:
        with self.connect() as connection:
            readings: Sequence[str] = run(connection, 'SELECT reading FROM forecast_readings ORDER BY generated_utc').scalars().all()
        return [json.loads(reading) for reading in readings]

    def newest_reading(self, prefix: str = '') -> dict | None:
        """The newest reading whose timestamp starts with `prefix`, which every reading's does where it is empty."""
        with self.connect() as connection:
            # Compared as text rather than by LIKE, which reads a typed % or _ as a wildcard.
            reading = run(
                connection,
                'SELECT reading FROM forecast_readings WHERE starts_with(generated, :prefix) ORDER BY generated_utc DESC LIMIT 1',
                {'prefix': prefix},
            ).scalar()
        return None if reading is None else json.loads(reading)

    def newest_reading_time(self, machine: str) -> str | None:
        """When `machine` last took a reading, as the reading holds it."""
        with self.connect() as connection:
            return run(
                connection,
                'SELECT generated FROM forecast_readings WHERE machine = :machine ORDER BY generated_utc DESC LIMIT 1',
                {'machine': machine},
            ).scalar()

    @staticmethod
    def add_reading(connection: sa.Connection, reading: dict, at: str) -> int:
        cursor = run(
            connection,
            """
            INSERT INTO forecast_readings (machine, generated, generated_utc, reading, stored_at)
            VALUES (:machine, :generated, :generated_utc, :reading, :at)
            ON CONFLICT DO NOTHING
            """,
            {
                'machine': reading['machine'],
                'generated': reading['generated'],
                'generated_utc': utc_of(reading['generated']),
                'reading': json.dumps(reading),
                'at': at,
            },
        )
        return cursor.rowcount

    def offer_counts(self) -> dict[str, dict[str, int]]:
        """Offered counts by machine, then pursuit."""
        found: dict[str, dict[str, int]] = {}
        with self.connect() as connection:
            for machine, pursuit, offered in run(
                connection, 'SELECT machine, pursuit, offered FROM offer_counts ORDER BY machine, pursuit'
            ):
                found.setdefault(machine, {})[pursuit] = offered
        return found

    def offers_by_day(self) -> dict[str, dict[dt.date, int]]:
        """Each pursuit's offers on each day, summed over every machine."""
        found: dict[str, dict[dt.date, int]] = {}
        with self.connect() as connection:
            for pursuit, day, offered in run(
                connection, 'SELECT pursuit, day, SUM(offered) FROM offer_counts_by_day GROUP BY pursuit, day ORDER BY pursuit, day'
            ):
                found.setdefault(pursuit, {})[dt.date.fromisoformat(day)] = offered
        return found

    def offers_since(self, first_day: dt.date) -> dict[str, dict[str, int]]:
        """Offered counts from `first_day` on, by machine, then pursuit."""
        found: dict[str, dict[str, int]] = {}
        with self.connect() as connection:
            for machine, pursuit, offered in run(
                connection,
                """
                SELECT machine, pursuit, SUM(offered) FROM offer_counts_by_day WHERE day >= :first_day
                GROUP BY machine, pursuit ORDER BY machine, pursuit
                """,
                {'first_day': first_day.isoformat()},
            ):
                found.setdefault(machine, {})[pursuit] = offered
        return found

    def bump_offers(self, machine: str, names: list[str], day: dt.date) -> None:
        with self.write() as connection:
            for name in names:
                bound = {'machine': machine, 'pursuit': name, 'day': day.isoformat()}
                run(
                    connection,
                    """
                    INSERT INTO offer_counts (machine, pursuit, offered) VALUES (:machine, :pursuit, 1)
                    ON CONFLICT (machine, pursuit) DO UPDATE SET offered = offer_counts.offered + 1
                    """,
                    bound,
                )
                run(
                    connection,
                    """
                    INSERT INTO offer_counts_by_day (day, machine, pursuit, offered) VALUES (:day, :machine, :pursuit, 1)
                    ON CONFLICT (day, machine, pursuit) DO UPDATE SET offered = offer_counts_by_day.offered + 1
                    """,
                    bound,
                )

    def newest_draw(self) -> dict | None:
        with self.connect() as connection:
            selection = run(connection, 'SELECT selection FROM draws ORDER BY created_utc DESC LIMIT 1').scalar()
        return None if selection is None else json.loads(selection)

    def draw(self, draw_id: str) -> dict | None:
        with self.connect() as connection:
            selection = run(connection, 'SELECT selection FROM draws WHERE draw_id = :draw_id', {'draw_id': draw_id}).scalar()
        return None if selection is None else json.loads(selection)

    def amend_draw(self, draw_id: str, amend: Callable[[dict], dict]) -> dict | None:
        """Change a saved draw by ``amend`` applied to the copy the store holds now, and return it, or None where no draw has ``draw_id``.

        The draw is read again under the writer lock rather than taken from the
        caller. A log, a retirement and a repaired resolve each change one field
        of the same draw, and a whole draw read before another of them committed
        would erase it. So ``amend`` asks no app, because the lock is held while
        it runs.
        """
        with self.write() as connection:
            held = run(connection, 'SELECT selection FROM draws WHERE draw_id = :draw_id', {'draw_id': draw_id}).scalar()
            if held is None:
                return None
            amended = amend(json.loads(held))
            run(
                connection,
                'UPDATE draws SET selection = :selection WHERE draw_id = :draw_id',
                {'draw_id': draw_id, 'selection': json.dumps(amended, default=str)},
            )
        return amended

    def save_draw(self, selection: dict) -> None:
        """Save a newly computed draw. A change to a saved one goes through `amend_draw`."""
        with self.write() as connection:
            run(
                connection,
                """
                INSERT INTO draws (draw_id, created_utc, selection) VALUES (:draw_id, :created_utc, :selection)
                ON CONFLICT (draw_id) DO UPDATE SET selection = excluded.selection
                """,
                {
                    'draw_id': selection['draw_id'],
                    'created_utc': utc_of(selection['created_at']),
                    'selection': json.dumps(selection, default=str),
                },
            )

    def evidence_cache(self) -> dict:
        with self.connect() as connection:
            payload = run(connection, 'SELECT payload FROM evidence_cache WHERE singleton = 1').scalar()
        return {} if payload is None else json.loads(payload)

    def save_evidence_cache(self, payload: dict, now: dt.datetime) -> None:
        with self.write() as connection:
            run(
                connection,
                """
                INSERT INTO evidence_cache (singleton, payload, updated_at) VALUES (1, :payload, :updated_at)
                ON CONFLICT (singleton) DO UPDATE SET payload = excluded.payload, updated_at = excluded.updated_at
                """,
                {'payload': json.dumps(payload), 'updated_at': stamp(now)},
            )

    def desk_nudge_answers(self) -> list[str]:
        """Every answer given to a desk nudge, in the order the store took them."""
        with self.connect() as connection:
            return list(run(connection, 'SELECT answer FROM desk_nudge_answers ORDER BY stored_at, nudge_id').scalars())

    @staticmethod
    def add_desk_nudge_answer(connection: sa.Connection, row: dict, replaces: Iterable[str]) -> tuple[dict, bool, list[str]]:
        """Store one answer unless its nudge already holds it, deleting each of `replaces` the nudge holds.

        It returns the row that the store holds, whether this added it, and the
        answers it deleted, which the delete trigger keeps in history.
        """
        others = [answer for answer in replaces if answer != row['answer']]
        replaced: list[str] = list(
            run(
                connection,
                'SELECT answer FROM desk_nudge_answers WHERE nudge_id = :nudge_id AND answer = ANY(:others) ORDER BY answer',
                {'nudge_id': row['nudge_id'], 'others': others},
            ).scalars()
        )
        for answer in replaced:
            run(
                connection,
                'DELETE FROM desk_nudge_answers WHERE nudge_id = :nudge_id AND answer = :answer',
                {'nudge_id': row['nudge_id'], 'answer': answer},
            )
        cursor = run(
            connection,
            """
            INSERT INTO desk_nudge_answers (nudge_id, answer, fired_at, answered_at, machine, recorded_by, stored_at)
            VALUES (:nudge_id, :answer, :fired_at, :answered_at, :machine, :recorded_by, :stored_at)
            ON CONFLICT (nudge_id, answer) DO NOTHING
            """,
            row,
        )
        held = (
            run(
                connection,
                'SELECT nudge_id, answer, fired_at, answered_at, machine, recorded_by, stored_at'
                ' FROM desk_nudge_answers WHERE nudge_id = :nudge_id AND answer = :answer',
                {'nudge_id': row['nudge_id'], 'answer': row['answer']},
            )
            .mappings()
            .one()
        )
        return dict(held), cursor.rowcount == 1, replaced

    def focuses(self) -> list[dict]:
        """Every focus, the latest set first, its emphasis read back as a mapping."""
        with self.connect() as connection:
            return Store.focuses_in(connection)

    @staticmethod
    def focuses_in(connection: sa.Connection) -> list[dict]:
        """Every focus as ``connection`` sees it, the latest set first, so a set reads what it ends inside its own transaction.

        Two sets in one millisecond tie on `set_at`, and the row stored later is the later set.
        """
        columns = ', '.join(('focus_id', *VERSIONED['focuses'][1]))
        rows = run(connection, f'SELECT {columns} FROM focuses ORDER BY set_at DESC, {STORED_ORDER} DESC').mappings()
        return [{**row, 'emphasis': json.loads(row['emphasis'])} for row in rows]

    @staticmethod
    def put_focus(connection: sa.Connection, row: dict, at: str) -> str:
        """Write one focus, as set or as ended, keeping what it replaced in `focuses_history`."""
        return Store.put(connection, 'focuses', row['focus_id'], {**row, 'emphasis': json.dumps(row['emphasis'], sort_keys=True)}, at)

    def tracked_week(self) -> dict | None:
        """The tracked week as it stands, its JSON columns read back as mappings, or None where none was ever set."""
        with self.connect() as connection:
            return Store.tracked_week_in(connection)

    @staticmethod
    def tracked_week_in(connection: sa.Connection) -> dict | None:
        """The tracked week as ``connection`` sees it, so a set compares against what it replaces inside its own transaction."""
        columns = ', '.join((*VERSIONED['tracked_week'][1], 'valid_from'))
        row = run(connection, f'SELECT {columns} FROM tracked_week WHERE singleton = 1').mappings().first()
        if row is None:
            return None
        return {**row, 'taken': json.loads(row['taken']), 'habits_inside': json.loads(row['habits_inside'])}

    @staticmethod
    def put_tracked_week(connection: sa.Connection, row: dict, at: str) -> str:
        """Write the tracked week, keeping what it replaced in `tracked_week_history`."""
        stored = {name: json.dumps(row[name], sort_keys=True) for name in ('taken', 'habits_inside')}
        return Store.put(connection, 'tracked_week', 1, {**row, **stored}, at)

    def goals(self) -> list[dict]:
        """Every goal, the first set first, its settings read back as a mapping."""
        with self.connect() as connection:
            return Store.goals_in(connection)

    @staticmethod
    def goals_in(connection: sa.Connection) -> list[dict]:
        """Every goal as ``connection`` sees it, so a write checks what it replaces inside its own transaction."""
        columns = ', '.join(('name', *VERSIONED['goals'][1], 'valid_from'))
        rows = run(connection, f'SELECT {columns} FROM goals ORDER BY {STORED_ORDER}').mappings()
        return [{**row, 'settings': json.loads(row['settings'])} for row in rows]

    @staticmethod
    def put_goal(connection: sa.Connection, row: dict, at: str) -> str:
        """Write one goal, as set or as ended, keeping what it replaced in `goals_history`."""
        return Store.put(connection, 'goals', row['name'], {**row, 'settings': json.dumps(row['settings'])}, at)

    def goal_periods(self, goal: str | None = None) -> list[dict]:
        """Every closed period, or one goal's, by goal and then first day."""
        with self.connect() as connection:
            return Store.goal_periods_in(connection, goal)

    @staticmethod
    def goal_periods_in(connection: sa.Connection, goal: str | None = None) -> list[dict]:
        columns = ', '.join(('goal', *GOAL_PERIOD_VALUES, 'valid_from'))
        where, named = ('WHERE goal = :goal', {'goal': goal}) if goal is not None else ('', {})
        rows = run(connection, f'SELECT {columns} FROM goal_periods {where} ORDER BY goal, starts_on', named).mappings()
        return [dict(row) for row in rows]

    @staticmethod
    def insert_period(connection: sa.Connection, row: dict, at: str) -> bool:
        """Write a closed period unless its goal already holds one from its first day, and say whether this wrote it.

        Two closes of one period, as from two reads at once, so write one row.
        """
        columns = ('goal', *GOAL_PERIOD_VALUES)
        cursor = run(
            connection,
            f'INSERT INTO goal_periods ({", ".join(columns)}, valid_from) VALUES ({", ".join(f":{column}" for column in columns)}, :at) '
            'ON CONFLICT (goal, starts_on) DO NOTHING',
            {**{column: row.get(column) for column in columns}, 'at': at},
        )
        return cursor.rowcount == 1

    @staticmethod
    def freeze_period(
        connection: sa.Connection, goal: str, starts_on: str, done: float | None, review: str, note: str | None, at: str
    ) -> bool:
        """Freeze a waiting period's done under ``review``, where it still waits, and say whether this froze it."""
        cursor = run(
            connection,
            """
            UPDATE goal_periods SET done = :done, frozen_at = :at, review = :review, reviewed_at = :at, note = :note, valid_from = :at
            WHERE goal = :goal AND starts_on = :starts_on AND review = 'pending'
            """,
            {'done': done, 'at': at, 'review': review, 'note': note, 'goal': goal, 'starts_on': starts_on},
        )
        return cursor.rowcount == 1

    def scenarios(self) -> list[dict]:
        """Every scenario the store holds, deleted ones too, the first saved first."""
        with self.connect() as connection:
            return Store.scenarios_in(connection)

    @staticmethod
    def scenarios_in(connection: sa.Connection) -> list[dict]:
        """Every scenario as ``connection`` sees it, so a write checks what it replaces inside its own transaction."""
        columns = ', '.join(('name', *VERSIONED['scenarios'][1], 'valid_from'))
        return [dict(row) for row in run(connection, f'SELECT {columns} FROM scenarios ORDER BY {STORED_ORDER}').mappings()]

    @staticmethod
    def put_scenario(connection: sa.Connection, row: dict, at: str) -> str:
        """Write one scenario, as saved or as deleted, keeping what it replaced in `scenarios_history`."""
        return Store.put(connection, 'scenarios', row['name'], row, at)

    def goal_period_history(self, goal: str | None = None) -> list[dict]:
        """Every version of each goal's periods, or one goal's, oldest first, the current ones with no `valid_to`."""
        columns = ', '.join(('goal', *GOAL_PERIOD_VALUES, 'valid_from'))
        where = 'WHERE goal = :goal' if goal is not None else ''
        with self.connect() as connection:
            found = run(
                connection,
                f"""
                SELECT {columns}, valid_to FROM goal_periods_history {where}
                UNION ALL
                SELECT {columns}, NULL AS valid_to FROM goal_periods {where}
                ORDER BY valid_from, goal, starts_on
                """,
                {'goal': goal} if goal is not None else {},
            ).mappings()
            return [dict(row) for row in found]
