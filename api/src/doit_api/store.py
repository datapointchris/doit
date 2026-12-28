"""doit's store: one SQLite database holding the config, the journal and what the service computed.

Five kinds of table live here.

**Config, versioned.** The three documents a person edits (`pursuits`,
`review`, `sources`) are kept as their text in `documents`, comments and
layout included, and each entry in them is a row of its own table. Every one of
those tables follows the SQL:2011 system-versioned temporal-table pattern: a row
carries `valid_from`, and a trigger copies the row an update or a delete replaced
into `<table>_history` with the `valid_to` that closed it. SQLite has no native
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

**The page's logins.** pybrowserlogin keeps each login attempt and browser
session in `browser_login_attempts` and `browser_sessions`, writing through
`Store.write`, so its writes queue with doit's. A session row identifies a
live login, so neither table ships.

**The warehouse outbox.** Each change to a shipped table writes a row to
`warehouse_outbox` in the transaction that made it, holding the changed row
whole. Triggers write it, and `ship_each_table` keeps the triggers in step with
the tables each time the store opens, so a table or column added later ships
with nothing written for it. `NOT_SHIPPED` names each table left out and why.
When a table first ships, its rows as they stand are copied in as `snapshot`
rows. Each migration drops the triggers first, so every table ships a snapshot
again once it ends. A row ships under a key that never names another row later.
Every write holds the one writer lock, so `seq` is the order the
changes committed in, and the relay in `warehouse_relay` ships past it.

A timestamp the service writes is ISO 8601 UTC text with its `Z`, to the
millisecond, so a column sorts as it reads. A record's own times keep the offset
they were written with, because the local day an entry landed on is part of what
it says.

Every connection waits up to `BUSY_TIMEOUT_MS` for a writer, and the database is
in WAL mode, so a read never waits on the forecast loop's write.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import logging
import sqlite3
import threading
from collections.abc import Iterable
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from pybrowserlogin.sqlitestore import SCHEMA as PYBROWSERLOGIN_SCHEMA
from pybrowserlogin.sqlitestore import SqliteStore

from doit import journal
from doit import pursuits
from doit import pursuits_text

log = logging.getLogger(__name__)

BUSY_TIMEOUT_MS = 10_000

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

FIRST_VERSIONED_TABLES = ('documents', 'pursuits', 'pursuit_cycles', 'review_entries', 'sources')

# Each block of the register, and the table that holds its entries as records.
RECORD_TABLES = {'pursuits': 'pursuits', 'piles': 'piles', 'cycles': 'pursuit_cycles'}

# What a record table's history kept before the move gave each record its
# `edited_by`. The migrations that made those tables build from it, so a new
# store runs them as written.
SETTINGS_ONLY = ('settings',)

# The forecast's day as the first migration made it, which `TRACKED_WEEK_SCHEMA`
# copies into `tracked_week` and drops. It is text rather than built from
# `TABLE_COLUMNS`, so a new store still runs every migration as written.
FORECAST_SETTINGS_SCHEMA = """
CREATE TABLE forecast_settings (
        singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
        budget_minutes INTEGER CHECK (budget_minutes IS NULL OR budget_minutes > 0),
     valid_from TEXT NOT NULL);
CREATE TABLE forecast_settings_history (
        singleton INTEGER NOT NULL CHECK (singleton = 1),
        budget_minutes INTEGER CHECK (budget_minutes IS NULL OR budget_minutes > 0),
     valid_from TEXT NOT NULL, valid_to TEXT NOT NULL, CHECK (valid_from <= valid_to), UNIQUE (singleton, valid_from, valid_to));
CREATE INDEX forecast_settings_history_by_key ON forecast_settings_history (singleton, valid_from);
CREATE TRIGGER forecast_settings_keeps_what_an_update_replaced AFTER UPDATE ON forecast_settings
BEGIN
    INSERT INTO forecast_settings_history (singleton, budget_minutes, valid_from, valid_to)
    VALUES (OLD.singleton, OLD.budget_minutes, OLD.valid_from, NEW.valid_from);
END;
CREATE TRIGGER forecast_settings_keeps_what_a_delete_removed AFTER DELETE ON forecast_settings
BEGIN
    INSERT INTO forecast_settings_history (singleton, budget_minutes, valid_from, valid_to)
    VALUES (OLD.singleton, OLD.budget_minutes, OLD.valid_from, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
END;
"""

# A pursuit's settings are the mapping of its record, held as JSON so a
# pursuit reads back exactly as it was written. The facts a question about the
# pursuits over time asks of are columns derived from it. The first migration
# builds from this text, so it keeps `weight`, which a later migration drops.
PURSUIT_COLUMNS = """
    settings TEXT NOT NULL CHECK (json_valid(settings)),
    description TEXT GENERATED ALWAYS AS (json_extract(settings, '$.description')) VIRTUAL,
    weight NUMERIC GENERATED ALWAYS AS (json_extract(settings, '$.weight')) VIRTUAL,
    cadence TEXT GENERATED ALWAYS AS (json_extract(settings, '$.cadence')) VIRTUAL,
    weekly_minutes INTEGER GENERATED ALWAYS AS (json_extract(settings, '$.weekly_minutes')) VIRTUAL,
    until TEXT GENERATED ALWAYS AS (json_extract(settings, '$.until')) VIRTUAL,
    paused INTEGER GENERATED ALWAYS AS (json_extract(settings, '$.paused')) VIRTUAL,
"""

CYCLE_COLUMNS = """
    settings TEXT NOT NULL CHECK (json_valid(settings)),
    until TEXT GENERATED ALWAYS AS (json_extract(settings, '$.until')) VIRTUAL,
"""

TABLE_COLUMNS = {
    'documents': """
        name TEXT PRIMARY KEY CHECK (name IN ('pursuits', 'review', 'sources')),
        text TEXT NOT NULL,
        edited_by TEXT NOT NULL,
    """,
    'pursuits': f'name TEXT PRIMARY KEY, {PURSUIT_COLUMNS}',
    'pursuit_cycles': f'name TEXT PRIMARY KEY, {CYCLE_COLUMNS}',
    'review_entries': """
        id TEXT PRIMARY KEY,
        block TEXT NOT NULL CHECK (block IN ('items', 'practice')),
        description TEXT,
        cadence TEXT,
        command TEXT,
        show TEXT,
    """,
    'sources': """
        id TEXT PRIMARY KEY,
        block TEXT NOT NULL CHECK (block IN ('sources', 'completions')),
        adapter TEXT,
        command TEXT CHECK (command IS NULL OR json_valid(command)),
        timeout REAL,
        lanes TEXT CHECK (lanes IS NULL OR json_valid(lanes)),
    """,
    'review_completions': """
        entry TEXT NOT NULL,
        done_on TEXT NOT NULL CHECK (done_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
        recorded_by TEXT NOT NULL,
        stored_at TEXT NOT NULL,
    """,
    'desk_nudge_answers': """
        nudge_id TEXT NOT NULL,
        answer TEXT NOT NULL CHECK (answer IN ('good_timing', 'too_soon', 'too_late', 'bothered')),
        fired_at TEXT NOT NULL,
        answered_at TEXT NOT NULL,
        machine TEXT NOT NULL,
        recorded_by TEXT NOT NULL,
        stored_at TEXT NOT NULL,
    """,
    # `until` is the last day the focus holds, in the service's zone. `emphasis`
    # maps each pursuit it names to its multiplier.
    'focuses': """
        -- A UUIDv7 the service makes as the focus is set.
        focus_id TEXT PRIMARY KEY,
        -- Where attention goes until the last day, in the person's words.
        statement TEXT NOT NULL,
        -- The last day the focus holds, as YYYY-MM-DD in the service's zone. It lapses the day after.
        until TEXT NOT NULL CHECK (until GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
        -- Each named pursuit's factor on its score, as a JSON object. A pursuit left out reads 1.
        emphasis TEXT NOT NULL CHECK (json_valid(emphasis)),
        -- The login that set it.
        set_by TEXT NOT NULL,
        -- When it was set, ISO 8601 with an offset.
        set_at TEXT NOT NULL,
        -- When a later set or `doit focus end` ended it. Null for a focus in force or lapsed.
        ended_at TEXT,
        -- Why it ended: replaced where a later set ended it, or the reason given. Null while ended_at is.
        end_reason TEXT,
    """,
    'piles': """
        -- The pile's name in the pursuits document's `piles:` block.
        name TEXT PRIMARY KEY,
        -- The pile as the document declares it, as JSON, so it reads back exactly as written.
        settings TEXT NOT NULL CHECK (json_valid(settings)),
        -- What working the pile down means, in a few words. Null where it declares none.
        description TEXT GENERATED ALWAYS AS (json_extract(settings, '$.description')) VIRTUAL,
        -- The read the service makes of the app holding the rows: fleet-inbox or ingestion-review.
        adapter TEXT GENERATED ALWAYS AS (json_extract(settings, '$.adapter')) VIRTUAL,
        -- How many rows may wait before the pile is owed, the document's `limit`.
        waiting_limit INTEGER GENERATED ALWAYS AS (json_extract(settings, '$.limit')) VIRTUAL,
        -- What falling behind on it costs against the other rows. Null where it declares none, which reads 1.
        delay_cost NUMERIC GENERATED ALWAYS AS (json_extract(settings, '$.delay_cost')) VIRTUAL,
        -- What to run to work the pile down, shown on its row. Null where it declares none.
        command TEXT GENERATED ALWAYS AS (json_extract(settings, '$.command')) VIRTUAL,
    """,
    'tracked_week': """
        -- The store holds one tracked week.
        singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
        -- Every hour a week the person tracks. Null where none is stated.
        hours REAL CHECK (hours IS NULL OR hours > 0),
        -- The hours a week that carry no goal, by name, as a JSON object such as {"job": 10}.
        taken TEXT NOT NULL CHECK (json_valid(taken)),
        -- Each life habit counted inside a pursuit, by the habit's id, as a JSON object such as {"7": "exercise"}.
        habits_inside TEXT NOT NULL CHECK (json_valid(habits_inside)),
        -- The minutes a day the forecast takes as free. Null reads doit.forecast.DEFAULT_BUDGET_MINUTES.
        budget_minutes INTEGER CHECK (budget_minutes IS NULL OR budget_minutes > 0),
        -- The login that set it.
        edited_by TEXT NOT NULL,
    """,
    'goals': """
        -- The goal's name, such as read-the-shelf, which every verb and route names it by.
        name TEXT PRIMARY KEY,
        -- The goal's settings as doit.goals.checked writes them, as JSON.
        settings TEXT NOT NULL CHECK (json_valid(settings)),
        -- What the goal counts, one of doit.measures.MEASURES.
        measure TEXT GENERATED ALWAYS AS (json_extract(settings, '$.measure')) VIRTUAL,
        -- What the measure counts of: a pursuit's name, a habit's id or a track. Null where it counts every one.
        measure_of TEXT GENERATED ALWAYS AS (json_extract(settings, '$.measure_of')) VIRTUAL,
        -- The pursuit the goal paces. Null where it paces none.
        pursuit TEXT GENERATED ALWAYS AS (json_extract(settings, '$.pursuit')) VIRTUAL,
        -- The unit the amount counts in: minutes, sittings, books, completions or items.
        unit TEXT GENERATED ALWAYS AS (json_extract(settings, '$.unit')) VIRTUAL,
        -- How much each period asks, in the unit.
        amount REAL GENERATED ALWAYS AS (json_extract(settings, '$.amount')) VIRTUAL,
        -- The period, such as 1w, 2w or 1mo.
        period TEXT GENERATED ALWAYS AS (json_extract(settings, '$.period')) VIRTUAL,
        -- The first day of the first period, YYYY-MM-DD.
        starts_on TEXT GENERATED ALWAYS AS (json_extract(settings, '$.starts_on')) VIRTUAL,
        -- The last day of the last period, YYYY-MM-DD. Null where the goal runs on.
        ends_on TEXT GENERATED ALWAYS AS (json_extract(settings, '$.ends_on')) VIRTUAL,
        -- The count the goal means to reach by ends_on. Null where it states none.
        target REAL GENERATED ALWAYS AS (json_extract(settings, '$.target')) VIRTUAL,
        -- When `doit goals end` or a period's end answer ended it, UTC. Null while it holds.
        ended_at TEXT,
        -- Why it ended. Null while ended_at is.
        end_reason TEXT,
        -- The login that last set or ended it.
        set_by TEXT NOT NULL,
        -- When it was last set or ended, UTC.
        set_at TEXT NOT NULL,
    """,
    'scenarios': """
        -- The scenario's name, such as shelf-in-five-years, which every verb and route names it by.
        name TEXT PRIMARY KEY,
        -- The scenario as it was typed, comments included: its note, the week's hours and taken rows, and its goals, as YAML.
        text TEXT NOT NULL,
        -- The login that last saved or deleted it.
        edited_by TEXT NOT NULL,
        -- When `doit scenarios delete` took it off the list, UTC. Null while it is listed.
        deleted_at TEXT,
    """,
}


def history_columns(table: str) -> str:
    """The history table's columns: the table's own, its key no longer unique."""
    key = VERSIONED[table][0]
    columns = TABLE_COLUMNS[table].replace(' PRIMARY KEY', ' NOT NULL', 1)
    return (
        f'{columns} valid_from TEXT NOT NULL, valid_to TEXT NOT NULL, CHECK (valid_from <= valid_to), UNIQUE ({key}, valid_from, valid_to)'
    )


def history_schema(table: str, values: tuple[str, ...] | None = None) -> str:
    """The history table a versioned table keeps its replaced rows in, and the triggers that fill it.

    The triggers copy the key and ``values``, which are the table's compared
    columns where none are named.
    """
    key = VERSIONED[table][0]
    return f"""
    CREATE TABLE {table}_history ({history_columns(table)});
    CREATE INDEX {table}_history_by_key ON {table}_history ({key}, valid_from);
    {';\n    '.join(history_triggers(table, values))};
    """


def history_triggers(table: str, values: tuple[str, ...] | None = None, update_of: str = '') -> list[str]:
    """The two triggers that copy a row an update or a delete replaced into the table's history, each one statement.

    ``update_of`` names the columns an update fires on, such as `settings, edited_by`, so an
    update of any other column keeps no version. Every column fires it where none are named.
    """
    key, compared = VERSIONED[table]
    copied = ', '.join((key, *(compared if values is None else values)))
    old = ', '.join(f'OLD.{column}' for column in copied.split(', '))
    fires = f' OF {update_of}' if update_of else ''
    return [
        f"""CREATE TRIGGER {table}_keeps_what_an_update_replaced AFTER UPDATE{fires} ON {table}
    BEGIN
        INSERT INTO {table}_history ({copied}, valid_from, valid_to) VALUES ({old}, OLD.valid_from, NEW.valid_from);
    END""",
        f"""CREATE TRIGGER {table}_keeps_what_a_delete_removed AFTER DELETE ON {table}
    BEGIN
        INSERT INTO {table}_history ({copied}, valid_from, valid_to)
        VALUES ({old}, OLD.valid_from, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END""",
    ]


def versioned_schema(table: str, values: tuple[str, ...] | None = None) -> str:
    return f'CREATE TABLE {table} ({TABLE_COLUMNS[table]} valid_from TEXT NOT NULL);' + history_schema(table, values)


RECORDS_SCHEMA = """
CREATE TABLE journal_events (
    id TEXT PRIMARY KEY,
    pursuit TEXT NOT NULL,
    event TEXT NOT NULL CHECK (event IN ('done', 'skip', 'reset', 'pace')),
    occurred_at TEXT NOT NULL,
    machine TEXT NOT NULL,
    actor TEXT,
    record TEXT NOT NULL CHECK (json_valid(record)),
    recorded_by TEXT NOT NULL,
    stored_at TEXT NOT NULL
);
CREATE INDEX journal_events_by_time ON journal_events (occurred_at);
CREATE INDEX journal_events_by_pursuit ON journal_events (pursuit, occurred_at);

CREATE TABLE review_completions (
    id INTEGER PRIMARY KEY,
    entry TEXT NOT NULL,
    done_on TEXT NOT NULL CHECK (done_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    recorded_by TEXT NOT NULL,
    stored_at TEXT NOT NULL,
    UNIQUE (entry, done_on)
);

CREATE TABLE forecast_readings (
    machine TEXT NOT NULL,
    generated TEXT NOT NULL,
    generated_utc TEXT NOT NULL,
    reading TEXT NOT NULL CHECK (json_valid(reading)),
    stored_at TEXT NOT NULL,
    PRIMARY KEY (machine, generated)
);
CREATE INDEX forecast_readings_by_time ON forecast_readings (generated_utc);

CREATE TABLE offer_counts (
    machine TEXT NOT NULL,
    pursuit TEXT NOT NULL,
    offered INTEGER NOT NULL CHECK (offered >= 0),
    PRIMARY KEY (machine, pursuit)
);

CREATE TABLE draws (
    draw_id TEXT PRIMARY KEY,
    created_utc TEXT NOT NULL,
    selection TEXT NOT NULL CHECK (json_valid(selection))
);
CREATE INDEX draws_by_time ON draws (created_utc);

CREATE TABLE evidence_cache (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    payload TEXT NOT NULL CHECK (json_valid(payload)),
    updated_at TEXT NOT NULL
);

CREATE TABLE nudge (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    interval_minutes INTEGER CHECK (interval_minutes IS NULL OR interval_minutes > 0),
    last_nudged_at TEXT
);

CREATE TABLE imports (
    id INTEGER PRIMARY KEY,
    imported_at TEXT NOT NULL,
    imported_by TEXT NOT NULL,
    summary TEXT NOT NULL CHECK (json_valid(summary))
);
"""

# A generated `valid_from`, so the release still serving during a rollout can insert a completion.
COMPLETION_HISTORY_SCHEMA = """
ALTER TABLE review_completions ADD COLUMN valid_from TEXT GENERATED ALWAYS AS (stored_at) VIRTUAL;
""" + history_schema('review_completions')

OFFERS_BY_DAY_SCHEMA = """
CREATE TABLE offer_counts_by_day (
    day TEXT NOT NULL CHECK (day GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    machine TEXT NOT NULL,
    pursuit TEXT NOT NULL,
    offered INTEGER NOT NULL CHECK (offered > 0),
    PRIMARY KEY (day, machine, pursuit)
);
"""

# One row per nudge and answer, because timing and bother are separate axes that one nudge can both take.
DESK_NUDGE_ANSWERS_SCHEMA = """
CREATE TABLE desk_nudge_answers (
    nudge_id TEXT NOT NULL,
    answer TEXT NOT NULL CHECK (answer IN ('good_timing', 'too_soon', 'too_late', 'bothered')),
    fired_at TEXT NOT NULL,
    answered_at TEXT NOT NULL,
    machine TEXT NOT NULL,
    recorded_by TEXT NOT NULL,
    stored_at TEXT NOT NULL,
    PRIMARY KEY (nudge_id, answer)
);
"""

# A nudge holds one timing answer, so a second one deletes the first, and the trigger keeps it in history.
DESK_NUDGE_ANSWER_HISTORY_SCHEMA = """
ALTER TABLE desk_nudge_answers ADD COLUMN valid_from TEXT GENERATED ALWAYS AS (stored_at) VIRTUAL;
""" + history_schema('desk_nudge_answers')

# Each pursuit's delay cost, read out of its settings, and the focuses a person
# sets, each kept in history once a later set or an end replaces it.
DELAY_COST_AND_FOCUSES_SCHEMA = (
    """
ALTER TABLE pursuits ADD COLUMN delay_cost NUMERIC GENERATED ALWAYS AS (json_extract(settings, '$.delay_cost')) VIRTUAL;
ALTER TABLE pursuits_history ADD COLUMN delay_cost NUMERIC GENERATED ALWAYS AS (json_extract(settings, '$.delay_cost')) VIRTUAL;
"""
    + versioned_schema('focuses')
    + """
CREATE INDEX focuses_by_set_at ON focuses (set_at);
"""
)

# Each pile's record, kept in history once an edit replaces it.
PILES_SCHEMA = versioned_schema('piles', SETTINGS_ONLY)

# A pursuit refuses `weight`, and `delay_cost` orders the rows, so
# the column derived from it goes. A past row's settings still hold the value.
WEIGHT_DROPPED_SCHEMA = """
ALTER TABLE pursuits DROP COLUMN weight;
ALTER TABLE pursuits_history DROP COLUMN weight;
"""

# Each change to a shipped table, waiting for the relay to ship it. `event_id` is
# fixed in the row, so a resend carries the same id. It is random, so a store
# restored from a backup mints no id it shipped before. `row` is every stored
# column, as it stands after an insert or an update and as it stood before a delete.
WAREHOUSE_OUTBOX_SCHEMA = """
CREATE TABLE warehouse_outbox (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL UNIQUE,
    table_name TEXT NOT NULL,
    record_key TEXT NOT NULL CHECK (json_valid(record_key)),
    operation TEXT NOT NULL CHECK (operation IN ('snapshot', 'insert', 'update', 'delete')),
    row TEXT NOT NULL CHECK (json_valid(row)),
    actor TEXT,
    changed_at TEXT NOT NULL
);
"""

# doit has no shell nudge, so the row that held its interval and last showing goes.
SHELL_NUDGE_DROPPED_SCHEMA = """
DROP TABLE nudge;
"""


# The page's login attempts and browser sessions, as pybrowserlogin 0.2.0's
# `sqlitestore.SCHEMA` declares them. It is copied rather than imported, so a
# release of the library that changes its tables earns a migration of its own.
# `SqliteStore` probes each column it binds when `browser_logins` builds it, so
# every login test fails until that migration is added.
BROWSER_LOGIN_SCHEMA = """
CREATE TABLE IF NOT EXISTS browser_login_attempts (
    state_sha256  BLOB PRIMARY KEY,
    nonce         TEXT NOT NULL,
    code_verifier TEXT NOT NULL,
    return_to     TEXT NOT NULL,
    expires_ts    TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS browser_login_attempts_by_expiry ON browser_login_attempts (expires_ts);

CREATE TABLE IF NOT EXISTS browser_sessions (
    cookie_sha256 BLOB PRIMARY KEY,
    identity      TEXT NOT NULL,
    created_ts    TEXT NOT NULL,
    seen_ts       TEXT NOT NULL,
    expires_ts    TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS browser_sessions_by_expiry ON browser_sessions (expires_ts);
"""

# The tracked week holds the forecast's day, which the pursuits document's
# `forecast` block held. The budget the block last declared moves across, as of
# when it was declared and under the login that last saved the document. The
# warehouse keeps every version `forecast_settings` held.
TRACKED_WEEK_SCHEMA = (
    versioned_schema('tracked_week')
    + """
INSERT INTO tracked_week (singleton, hours, taken, habits_inside, budget_minutes, edited_by, valid_from)
SELECT 1, NULL, '{}', '{}', budget_minutes, COALESCE((SELECT edited_by FROM documents WHERE name = 'pursuits'), 'doit-api'), valid_from
FROM forecast_settings WHERE budget_minutes IS NOT NULL;
DROP TABLE forecast_settings_history;
DROP TABLE forecast_settings;
"""
)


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


PURSUITS_TEXT_VERSIONS_SCHEMA = """
CREATE TABLE pursuits_text_versions (
    id INTEGER PRIMARY KEY,
    text TEXT NOT NULL,
    edited_by TEXT NOT NULL,
    valid_from TEXT NOT NULL
)
"""


def move_register_into_records(connection: sqlite3.Connection) -> None:
    """Make each pursuit, pile and cycle a record, from the pursuits document's text, which then leaves the documents.

    Each entry's comments become its `notes`. The comments above the first
    top-level key are the template's instructions, which became each field's
    help, so they are dropped, as is a block no record holds, such as the
    `forecast` block the tracked week replaced. `documents_history` keeps the
    whole text. Each record gains the login that last saved the text, and its
    place in the text's order, which breaks a tie in delay cost. A record the
    move leaves as it was keeps its `valid_from`, and one it changes keeps
    what it replaced in history.

    The text was checked by the release that saved it, so the move checks it
    against no rule of its own. The release's checks then never change what a
    store still at thirteen migrations becomes. The triggers it writes name
    their columns here for the same reason.
    """
    at = stamp(dt.datetime.now(dt.UTC))
    for table in RECORD_TABLES.values():
        connection.execute(f'DROP TRIGGER {table}_keeps_what_an_update_replaced')
        connection.execute(f'DROP TRIGGER {table}_keeps_what_a_delete_removed')
        connection.execute(f'ALTER TABLE {table} ADD COLUMN edited_by TEXT')
        connection.execute(f'ALTER TABLE {table}_history ADD COLUMN edited_by TEXT')
        connection.execute(f'ALTER TABLE {table} ADD COLUMN position INTEGER')
    connection.execute(PURSUITS_TEXT_VERSIONS_SCHEMA)
    held = connection.execute("SELECT text, edited_by FROM documents WHERE name = 'pursuits'").fetchone()
    if held is not None:
        moved = pursuits_text.parsed(held[0], 'pursuits', header_is_notes=False)
        renamed = cycle_names_made_unique(moved.document)
        records = records_of(moved.document)
        for block, table in RECORD_TABLES.items():
            rewrite_in_order(connection, table, records[block], held[1], at)
        connection.execute("DELETE FROM documents WHERE name = 'pursuits'")
        Store.add_pursuits_text(connection, pursuits_text.rendered(register_of(Store.records_in(connection))), held[1], at)
        log.info(
            'register_moved_into_records',
            extra={
                **{block: len(records[block]) for block in RECORD_TABLES},
                'with_notes': sum('"notes"' in settings for rows in records.values() for _, settings in rows),
                'comments_dropped': len(moved.unkept) + sum(len(comments) for comments in moved.blocks.values()),
                'blocks_dropped': sorted(moved.blocks),
                'cycles_renamed': renamed,
            },
        )
    for table in RECORD_TABLES.values():
        for trigger in history_triggers(table, ('settings', 'edited_by'), update_of='settings, edited_by'):
            connection.execute(trigger)


def cycle_names_made_unique(document: dict) -> list[str]:
    """Give each cycle that repeats an earlier cycle's name a suffix, as `tidy-up-2`, and say each it renamed.

    A register saved before the records kept every cycle it declared, though two
    shared a name, and each held its pursuits. A record is kept by its name, so
    each such cycle keeps its effect under a name of its own.
    """
    cycles = document.get('cycles')
    if not isinstance(cycles, list):
        return []
    taken = {str(cycle.get('name')) for cycle in cycles if isinstance(cycle, dict)}
    seen: set[str] = set()
    renamed = []
    for cycle in cycles:
        if not isinstance(cycle, dict):
            continue
        name = str(cycle.get('name'))
        if name in seen:
            suffix = 2
            while f'{name}-{suffix}' in taken:
                suffix += 1
            cycle['name'] = f'{name}-{suffix}'
            taken.add(cycle['name'])
            renamed.append(f'{name} as {cycle["name"]}')
        seen.add(str(cycle['name']))
    return renamed


def register_of(held: dict[str, list[Record]]) -> dict:
    """The register the records hold, in its order, typed as a read of its text types it."""
    return pursuits.register_from_records(
        *({record.name: json.loads(record.settings) for record in held[block]} for block in pursuits_text.BLOCKS)
    )


def rewrite_in_order(connection: sqlite3.Connection, table: str, wanted: list[tuple[str, str]], edited_by: str, at: str) -> None:
    """Make a record table hold exactly ``wanted``, in its order, with its history triggers dropped.

    A row whose settings stand keeps its `valid_from`, though its text now
    keeps the order its fields render in. A row whose settings move, or that
    ``wanted`` leaves out, is written into history by hand, closed at ``at``.
    """
    held = {row[0]: (row[1], row[2]) for row in connection.execute(f'SELECT name, settings, valid_from FROM {table}')}
    connection.execute(f'DELETE FROM {table}')
    for position, (name, settings) in enumerate(wanted):
        old = held.pop(name, None)
        since = old[1] if old is not None and json.loads(old[0]) == json.loads(settings) else at
        if old is not None and since == at:
            connection.execute(
                f'INSERT INTO {table}_history (name, settings, valid_from, valid_to) VALUES (?, ?, ?, ?)', (name, old[0], old[1], at)
            )
        connection.execute(
            f'INSERT INTO {table} (name, settings, edited_by, position, valid_from) VALUES (?, ?, ?, ?, ?)',
            (name, settings, edited_by, position, since),
        )
    for name, (settings, since) in held.items():
        connection.execute(
            f'INSERT INTO {table}_history (name, settings, valid_from, valid_to) VALUES (?, ?, ?, ?)', (name, settings, since, at)
        )


GOAL_PERIOD_COLUMNS = """
    -- The goal the period belongs to.
    goal TEXT NOT NULL,
    -- The period's first day, YYYY-MM-DD.
    starts_on TEXT NOT NULL CHECK (starts_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    -- The period's last day, YYYY-MM-DD.
    ends_on TEXT NOT NULL CHECK (ends_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    -- What the period asked, in the goal's unit: the amount in force when it closed.
    amount REAL NOT NULL,
    -- What was done in it, frozen by its review. Null while a late mark still counts,
    -- and null once frozen where an end found its measure unreadable, which note says.
    done REAL,
    -- When the close after its end wrote it, UTC.
    closed_at TEXT NOT NULL,
    -- When its done froze, UTC. Null while it is read live.
    frozen_at TEXT,
    -- pending until answered, then the answer; renewed_unreviewed where the next period closed first.
    review TEXT NOT NULL CHECK (review IN ('pending', 'renewed', 'recalculated', 'changed', 'ended', 'renewed_unreviewed')),
    -- When it was answered or turned unreviewed, UTC.
    reviewed_at TEXT,
    -- Words given with the answer, and why done stayed unread at an end. Null where neither was.
    note TEXT,
"""

# A period's columns beside its goal. Its key is its goal and its first day,
# so it stays out of VERSIONED, whose readers key on one column, and
# `goal_period_history` reads its history.
GOAL_PERIOD_VALUES = ('starts_on', 'ends_on', 'amount', 'done', 'closed_at', 'frozen_at', 'review', 'reviewed_at', 'note')

# Each goal and each closed period, kept in history once a write replaces it. A
# goal's version moves only with its settings, its end and who set it. A
# period's key is its goal and its first day, so its history is written here
# rather than by `history_schema`, which keys on one column.
GOALS_SCHEMA = (
    versioned_schema('goals')
    + f"""
CREATE TABLE goal_periods ({GOAL_PERIOD_COLUMNS} valid_from TEXT NOT NULL, PRIMARY KEY (goal, starts_on));
CREATE TABLE goal_periods_history ({GOAL_PERIOD_COLUMNS} valid_from TEXT NOT NULL, valid_to TEXT NOT NULL,
    CHECK (valid_from <= valid_to), UNIQUE (goal, starts_on, valid_from, valid_to));
CREATE INDEX goal_periods_history_by_key ON goal_periods_history (goal, starts_on, valid_from);
CREATE TRIGGER goal_periods_keeps_what_an_update_replaced AFTER UPDATE ON goal_periods
BEGIN
    INSERT INTO goal_periods_history (goal, {', '.join(GOAL_PERIOD_VALUES)}, valid_from, valid_to)
    VALUES (OLD.goal, {', '.join(f'OLD.{column}' for column in GOAL_PERIOD_VALUES)}, OLD.valid_from, NEW.valid_from);
END;
CREATE TRIGGER goal_periods_keeps_what_a_delete_removed AFTER DELETE ON goal_periods
BEGIN
    INSERT INTO goal_periods_history (goal, {', '.join(GOAL_PERIOD_VALUES)}, valid_from, valid_to)
    VALUES (OLD.goal, {', '.join(f'OLD.{column}' for column in GOAL_PERIOD_VALUES)}, OLD.valid_from, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
END;
"""
)


# Each saved scenario, its replaced and deleted versions kept in `scenarios_history`.
SCENARIOS_SCHEMA = versioned_schema('scenarios')


def journal_answers(record: dict, now: dt.datetime) -> tuple[str | None, float | None]:
    """An entry's day in the zone of `now` and its minutes, each as `doit.journal` reads them."""
    day = journal.local_day(record, now)
    return (day.isoformat() if day else None, journal.recorded_minutes(record))


def add_journal_answers(connection: sqlite3.Connection) -> None:
    """Keep each journal entry's day and minutes beside it, filling the entries already held.

    A reader outside doit, such as the warehouse, then takes doit's answer rather
    than reading the record again by rules of its own. The day is in the
    service's zone, as every view of doit's reads it.
    """
    connection.execute('ALTER TABLE journal_events ADD COLUMN occurred_on TEXT')
    connection.execute('ALTER TABLE journal_events ADD COLUMN minutes REAL')
    now = dt.datetime.now().astimezone()
    rows = connection.execute('SELECT id, record FROM journal_events').fetchall()
    connection.executemany(
        'UPDATE journal_events SET occurred_on = ?, minutes = ? WHERE id = ?',
        [(*journal_answers(json.loads(row[1]), now), row[0]) for row in rows],
    )


# Applied in order, each once. `PRAGMA user_version` holds how many have run. A
# change to the schema is appended here, never made to an entry a database has run.
MIGRATIONS = (
    ''.join(versioned_schema(table, SETTINGS_ONLY if table in RECORD_TABLES.values() else None) for table in FIRST_VERSIONED_TABLES)
    + FORECAST_SETTINGS_SCHEMA
    + RECORDS_SCHEMA,
    COMPLETION_HISTORY_SCHEMA,
    OFFERS_BY_DAY_SCHEMA,
    DESK_NUDGE_ANSWERS_SCHEMA,
    DESK_NUDGE_ANSWER_HISTORY_SCHEMA,
    DELAY_COST_AND_FOCUSES_SCHEMA,
    PILES_SCHEMA,
    WEIGHT_DROPPED_SCHEMA,
    WAREHOUSE_OUTBOX_SCHEMA,
    add_journal_answers,
    SHELL_NUDGE_DROPPED_SCHEMA,
    BROWSER_LOGIN_SCHEMA,
    TRACKED_WEEK_SCHEMA,
    move_register_into_records,
    GOALS_SCHEMA,
    SCENARIOS_SCHEMA,
)


def tables_created_by(schema: str) -> tuple[str, ...]:
    """The name of each table that `schema` creates, read back from a scratch database that ran it."""
    connection = sqlite3.connect(':memory:')
    try:
        connection.executescript(schema)
        return tuple(row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"))
    finally:
        connection.close()


# Each table the pinned pybrowserlogin declares, named by the library's own
# schema rather than doit's copy of it. A release that adds a table therefore
# keeps that table out of the warehouse before any migration of doit's creates it.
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
    **dict.fromkeys(BROWSER_LOGIN_TABLES, "the page's login state: each started login's PKCE verifier and nonce, and each live session"),
}

# The column naming the login that made a row, in the order a table is asked.
ACTOR_COLUMNS = ('recorded_by', 'edited_by', 'set_by')

OPERATIONS = (('insert', 'NEW'), ('update', 'NEW'), ('delete', 'OLD'))
NOW = "strftime('%Y-%m-%dT%H:%M:%fZ', 'now')"


def shipped_tables(connection: sqlite3.Connection) -> list[str]:
    names = (row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"))
    return [
        name
        for name in names
        if not name.startswith('sqlite_') and not name.endswith('_history') and name != 'warehouse_outbox' and name not in NOT_SHIPPED
    ]


def record_key_columns(table: str, connection: sqlite3.Connection) -> list[str]:
    """The columns that key each shipped row of `table`, chosen so a key never names another row later.

    They are the primary key, unless the key is a rowid that SQLite gives again once
    the newest row is deleted, as a review completion's id is after a take-back.
    Such a table ships under its first unique constraint, where it has one.
    """
    info = connection.execute(f'PRAGMA table_xinfo({table})').fetchall()
    primary = [column[1] for column in sorted(info, key=lambda column: column[5]) if column[5] > 0]
    declared = connection.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone()[0]
    reused = not primary or (len(primary) == 1 and is_rowid_alias(info, primary[0]) and 'AUTOINCREMENT' not in declared.upper())
    unique = [
        [column[2] for column in connection.execute(f'PRAGMA index_info({index[1]})')]
        for index in connection.execute(f'PRAGMA index_list({table})')
        if index[2] and index[3] == 'u'
    ]
    if reused and unique:
        return unique[0]
    return primary or ['rowid']


def is_rowid_alias(info: list, column: str) -> bool:
    return next(row[2] for row in info if row[1] == column).upper() == 'INTEGER'


def outbox_values(table: str, image: str, operation: str, connection: sqlite3.Connection) -> str:
    """The outbox row's values for one row of `table`, read through `image`: NEW, OLD or the bare table."""
    info = connection.execute(f'PRAGMA table_xinfo({table})').fetchall()
    stored = [column[1] for column in info if column[6] == 0]
    key = record_key_columns(table, connection)
    prefix = f'{image}.' if image else ''
    actor = next((f'{prefix}{column}' for column in ACTOR_COLUMNS if column in stored), 'NULL')
    record_key = ', '.join(f'{prefix}{column}' for column in key)
    row = ', '.join(f"'{column}', {prefix}{column}" for column in stored)
    return f"lower(hex(randomblob(16))), '{table}', json_array({record_key}), '{operation}', json_object({row}), {actor}, {NOW}"


OUTBOX_COLUMNS = 'event_id, table_name, record_key, operation, row, actor, changed_at'


def outbox_trigger(table: str, operation: str, image: str, connection: sqlite3.Connection) -> str:
    return (
        f'CREATE TRIGGER {table}_ships_each_{operation} AFTER {operation.upper()} ON {table}\n'
        f'    BEGIN\n'
        f'        INSERT INTO warehouse_outbox ({OUTBOX_COLUMNS})\n'
        f'        VALUES ({outbox_values(table, image, operation, connection)});\n'
        f'    END'
    )


def stop_shipping(connection: sqlite3.Connection) -> None:
    """Drop every table's outbox triggers, so a migration may drop or rename a column they name.

    `ship_each_table` then finds each table without triggers once the migrations
    end, and ships its rows as they stand. A row that a migration deleted ships
    no delete.
    """
    names = connection.execute("SELECT name FROM sqlite_master WHERE type = 'trigger' AND name GLOB '*_ships_each_*'").fetchall()
    for (name,) in names:
        connection.execute(f'DROP TRIGGER {name}')


def ship_each_table(connection: sqlite3.Connection) -> None:
    """Give each shipped table the triggers that write its changes to the outbox, and copy in each newly shipped table's rows.

    A trigger whose text differs from the one wanted, as after a column is added,
    is made again. A table that had no triggers ships its rows as they stand, once.
    That is a table shipped for the first time, or any table after a migration ran.
    """
    triggers = dict(connection.execute("SELECT name, sql FROM sqlite_master WHERE type = 'trigger'").fetchall())
    for table in shipped_tables(connection):
        names = [f'{table}_ships_each_{operation}' for operation, _ in OPERATIONS]
        newly_shipped = not any(name in triggers for name in names)
        for name, (operation, image) in zip(names, OPERATIONS, strict=True):
            wanted = outbox_trigger(table, operation, image, connection)
            if triggers.get(name) != wanted:
                connection.execute(f'DROP TRIGGER IF EXISTS {name}')
                connection.execute(wanted)
        if newly_shipped:
            connection.execute(
                f'INSERT INTO warehouse_outbox ({OUTBOX_COLUMNS}) SELECT {outbox_values(table, "", "snapshot", connection)} FROM {table}'
            )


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
    """The store has run more migrations than this release holds, so a newer release wrote a schema this one cannot read."""

    def __init__(self, path: Path, ran: int, held: int) -> None:
        self.ran = ran
        self.held = held
        super().__init__(
            f'{path} has run {ran} migrations, and this release of doit-api holds {held}. '
            'A newer release migrated it, so run that release, or restore a copy taken before it.'
        )


class Store:
    """The database at `path`, migrated to the newest schema when it opens.

    A store that a newer release migrated is refused, because this release would
    read tables whose meaning moved past it and answer from them with no error.
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self.writing = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.execute('PRAGMA journal_mode = WAL')
            ran = connection.execute('PRAGMA user_version').fetchone()[0]
            if ran > len(MIGRATIONS):
                raise StoreAheadOfRelease(path, ran, len(MIGRATIONS))
            if MIGRATIONS[ran:]:
                stop_shipping(connection)
            for number, migration in enumerate(MIGRATIONS[ran:], start=ran + 1):
                if isinstance(migration, str):
                    connection.executescript(f'BEGIN; {migration} PRAGMA user_version = {number}; COMMIT;')
                    continue
                connection.execute('BEGIN')
                try:
                    migration(connection)
                    connection.execute(f'PRAGMA user_version = {number}')
                except BaseException:
                    connection.execute('ROLLBACK')
                    raise
                connection.execute('COMMIT')
        with self.write() as connection:
            ship_each_table(connection)

    @contextlib.contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=BUSY_TIMEOUT_MS / 1000, isolation_level=None)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
        finally:
            connection.close()

    @contextlib.contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        """One write transaction, taken at once so two writers queue rather than deadlock on an upgrade."""
        with self.writing, self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            try:
                yield connection
            except BaseException:
                connection.execute('ROLLBACK')
                raise
            connection.execute('COMMIT')

    def ping(self) -> None:
        with self.connect() as connection:
            connection.execute('SELECT 1').fetchone()

    def browser_logins(self) -> SqliteStore:
        """pybrowserlogin's store over this database. It writes through `write`, so a login never races a doit write."""
        return SqliteStore(write=self.write, read=self.connect)

    def unshipped(self, most_rows: int, most_bytes: int) -> list[OutboxRow]:
        """The oldest changes waiting in the outbox, up to `most_rows` and `most_bytes` of rows, and always the first."""
        with self.connect() as connection:
            rows = connection.execute(
                f'SELECT seq, {OUTBOX_COLUMNS} FROM warehouse_outbox ORDER BY seq LIMIT ?',
                (most_rows,),
            ).fetchall()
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
            connection.execute('DELETE FROM warehouse_outbox WHERE seq <= ?', (through,))

    def document(self, name: str) -> Document | None:
        with self.connect() as connection:
            row = connection.execute('SELECT name, text, edited_by, valid_from FROM documents WHERE name = ?', (name,)).fetchone()
        return None if row is None else Document(**dict(row))

    def document_versions(self, name: str) -> list[dict]:
        """Every version of a document, oldest first, the current one last with no `valid_to`."""
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT text, edited_by, valid_from, valid_to FROM documents_history WHERE name = ?
                UNION ALL
                SELECT text, edited_by, valid_from, NULL FROM documents WHERE name = ?
                ORDER BY valid_from
                """,
                (name, name),
            ).fetchall()
        return [dict(row) for row in rows]

    def rows(self, table: str, at: str | None = None) -> list[dict]:
        """A versioned table's rows, as they stand or as they stood at the instant `at`."""
        key, values = VERSIONED[table]
        columns = ', '.join((key, *values, 'valid_from'))
        with self.connect() as connection:
            if at is None:
                found = connection.execute(f'SELECT {columns} FROM {table} ORDER BY rowid').fetchall()
            else:
                found = connection.execute(
                    f"""
                    SELECT {columns} FROM {table} WHERE valid_from <= :at
                    UNION ALL
                    SELECT {columns} FROM {table}_history WHERE valid_from <= :at AND :at < valid_to
                    """,
                    {'at': at},
                ).fetchall()
        return [dict(row) for row in found]

    def history(self, table: str, key_value: str | None = None) -> list[dict]:
        """Every version of a versioned table's rows, oldest first, the current ones with no `valid_to`."""
        key, values = VERSIONED[table]
        columns = ', '.join((key, *values, 'valid_from'))
        where = f'WHERE {key} = :key' if key_value is not None else ''
        with self.connect() as connection:
            found = connection.execute(
                f"""
                SELECT {columns}, valid_to FROM {table}_history {where}
                UNION ALL
                SELECT {columns}, NULL AS valid_to FROM {table} {where}
                ORDER BY valid_from, {key}
                """,
                {'key': key_value},
            ).fetchall()
        return [dict(row) for row in found]

    @staticmethod
    def replace(connection: sqlite3.Connection, table: str, wanted: dict[object, dict], at: str) -> dict[str, list]:
        """Make a versioned table hold exactly `wanted`, keyed by its key column, and say what moved."""
        key, _ = VERSIONED[table]
        moved: dict[str, list] = {'added': [], 'changed': [], 'removed': []}
        held = [row[key] for row in connection.execute(f'SELECT {key} FROM {table}')]
        for gone in [name for name in held if name not in wanted]:
            connection.execute(f'DELETE FROM {table} WHERE {key} = ?', (gone,))
            moved['removed'].append(gone)
        for name, row in wanted.items():
            outcome = Store.put(connection, table, name, row, at)
            if outcome != 'unchanged':
                moved[outcome].append(name)
        return moved

    @staticmethod
    def put(connection: sqlite3.Connection, table: str, key_value: object, row: dict, at: str) -> str:
        """Write one row of a versioned table, and say whether it was `added`, `changed` or `unchanged`.

        A row whose values are unchanged is left alone, so its history does not
        grow a version that changed nothing.
        """
        key, values = VERSIONED[table]
        ordered = [row.get(column) for column in values]
        held = connection.execute(f'SELECT {", ".join(values)} FROM {table} WHERE {key} = ?', (key_value,)).fetchone()
        if held is None:
            placeholders = ', '.join('?' for _ in range(len(values) + 2))
            columns = ', '.join((key, *values, 'valid_from'))
            connection.execute(f'INSERT INTO {table} ({columns}) VALUES ({placeholders})', (key_value, *ordered, at))
            return 'added'
        if [held[column] for column in values] == ordered:
            return 'unchanged'
        assignments = ', '.join(f'{column} = ?' for column in values)
        connection.execute(f'UPDATE {table} SET {assignments}, valid_from = ? WHERE {key} = ?', (*ordered, at, key_value))
        return 'changed'

    def records(self) -> dict[str, list[Record]]:
        """Every pursuit, pile and cycle, by block, each block in the register's order."""
        with self.connect() as connection:
            return Store.records_in(connection)

    @staticmethod
    def records_in(connection: sqlite3.Connection) -> dict[str, list[Record]]:
        """Every pursuit, pile and cycle as ``connection`` sees it, so a write compares against what it replaces in its own transaction."""
        return {
            block: [
                Record(*row)
                for row in connection.execute(
                    f'SELECT name, settings, edited_by, position, valid_from FROM {table} ORDER BY position, rowid'
                )
            ]
            for block, table in RECORD_TABLES.items()
        }

    @staticmethod
    def write_records(
        connection: sqlite3.Connection, held: dict[str, list[Record]], wanted: dict[str, list[tuple[str, str]]], edited_by: str, at: str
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
                connection.execute(f'DELETE FROM {table} WHERE name = ?', (name,))
            for position, (name, settings) in enumerate(wanted[block]):
                old = before.get(name)
                if old is None:
                    connection.execute(
                        f'INSERT INTO {table} (name, settings, edited_by, position, valid_from) VALUES (?, ?, ?, ?, ?)',
                        (name, settings, edited_by, position, at),
                    )
                    moved[block]['added'].append(name)
                elif old.settings != settings:
                    connection.execute(
                        f'UPDATE {table} SET settings = ?, edited_by = ?, position = ?, valid_from = ? WHERE name = ?',
                        (settings, edited_by, position, at, name),
                    )
                    moved[block]['changed'].append(name)
                elif old.position != position:
                    connection.execute(f'UPDATE {table} SET position = ? WHERE name = ?', (position, name))
        return moved

    @staticmethod
    def add_pursuits_text(connection: sqlite3.Connection, text: str, edited_by: str, at: str) -> None:
        """Keep ``text`` as the pursuits text that a write by ``edited_by`` at ``at`` left."""
        connection.execute('INSERT INTO pursuits_text_versions (text, edited_by, valid_from) VALUES (?, ?, ?)', (text, edited_by, at))

    @staticmethod
    def newest_pursuits_text(connection: sqlite3.Connection) -> dict | None:
        """The text the newest write of the records left, with who wrote it and when, or None where none was written."""
        row = connection.execute('SELECT text, edited_by, valid_from FROM pursuits_text_versions ORDER BY id DESC LIMIT 1').fetchone()
        return None if row is None else dict(zip(('text', 'edited_by', 'valid_from'), row, strict=True))

    def pursuits_text_versions(self) -> list[dict]:
        """Each text the records rendered after a write, oldest first, each closed by the next and the newest with no `valid_to`."""
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT text, edited_by, valid_from, LEAD(valid_from) OVER (ORDER BY id) AS valid_to
                FROM pursuits_text_versions ORDER BY id
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def journal(self) -> list[dict]:
        """Every journal entry, ordered by the instant it says the thing happened."""
        with self.connect() as connection:
            rows = connection.execute('SELECT record FROM journal_events ORDER BY occurred_at, id').fetchall()
        return [json.loads(row['record']) for row in rows]

    def journal_without_state_snapshots(self) -> list[dict]:
        """Every journal entry as `journal` orders them, each without its `state_at_log`.

        That snapshot is most of an entry's bytes and no view reads it, so SQLite
        cuts it out before Python parses the rest.
        """
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT json_remove(record, '$.state_at_log') AS record FROM journal_events ORDER BY occurred_at, id"
            ).fetchall()
        return [json.loads(row['record']) for row in rows]

    @staticmethod
    def append_records(connection: sqlite3.Connection, records: list[dict], recorded_by: str, now: dt.datetime) -> int:
        """Store each record not already held by its id, and say how many were new."""
        added = 0
        for record in records:
            when = journal.occurred(record)
            cursor = connection.execute(
                """
                INSERT INTO journal_events
                    (id, pursuit, event, occurred_at, occurred_on, minutes, machine, actor, record, recorded_by, stored_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (id) DO NOTHING
                """,
                (
                    record['id'],
                    str(record.get('pursuit') or ''),
                    record['event'],
                    stamp(when) if when else '',
                    *journal_answers(record, now),
                    str(record.get('machine') or ''),
                    record.get('actor'),
                    json.dumps(record, separators=(',', ':'), default=str),
                    recorded_by,
                    stamp(now),
                ),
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
            rows = connection.execute('SELECT entry, MAX(done_on) AS last FROM review_completions GROUP BY entry').fetchall()
        return {row['entry']: row['last'] for row in rows}

    @staticmethod
    def add_completion(connection: sqlite3.Connection, entry: str, day: str, recorded_by: str, at: str) -> int:
        cursor = connection.execute(
            'INSERT INTO review_completions (entry, done_on, recorded_by, stored_at) VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING',
            (entry, day, recorded_by, at),
        )
        return cursor.rowcount

    @staticmethod
    def remove_completion(connection: sqlite3.Connection, entry: str, day: str) -> int:
        """Take back one day's completion, which the table's trigger keeps in history."""
        return connection.execute('DELETE FROM review_completions WHERE entry = ? AND done_on = ?', (entry, day)).rowcount

    def review_completions(self, entry: str) -> list[dict]:
        """Every completion an entry holds, oldest day first."""
        with self.connect() as connection:
            rows = connection.execute(
                'SELECT entry, done_on, recorded_by, stored_at FROM review_completions WHERE entry = ? ORDER BY done_on', (entry,)
            ).fetchall()
        return [dict(row) for row in rows]

    def readings(self) -> list[dict]:
        with self.connect() as connection:
            rows = connection.execute('SELECT reading FROM forecast_readings ORDER BY generated_utc').fetchall()
        return [json.loads(row['reading']) for row in rows]

    def newest_reading(self, prefix: str = '') -> dict | None:
        """The newest reading whose timestamp starts with `prefix`, which every reading's does where it is empty."""
        with self.connect() as connection:
            # Compared as text rather than by LIKE, which reads a typed % or _ as a wildcard.
            row = connection.execute(
                """
                SELECT reading FROM forecast_readings WHERE substr(generated, 1, length(:prefix)) = :prefix
                ORDER BY generated_utc DESC LIMIT 1
                """,
                {'prefix': prefix},
            ).fetchone()
        return None if row is None else json.loads(row['reading'])

    def newest_reading_time(self, machine: str) -> str | None:
        """When `machine` last took a reading, as the reading holds it."""
        with self.connect() as connection:
            row = connection.execute(
                'SELECT generated FROM forecast_readings WHERE machine = ? ORDER BY generated_utc DESC LIMIT 1', (machine,)
            ).fetchone()
        return None if row is None else row['generated']

    @staticmethod
    def add_reading(connection: sqlite3.Connection, reading: dict, at: str) -> int:
        cursor = connection.execute(
            """
            INSERT INTO forecast_readings (machine, generated, generated_utc, reading, stored_at) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT DO NOTHING
            """,
            (reading['machine'], reading['generated'], utc_of(reading['generated']), json.dumps(reading), at),
        )
        return cursor.rowcount

    def offer_counts(self) -> dict[str, dict[str, int]]:
        """Offered counts by machine, then pursuit."""
        found: dict[str, dict[str, int]] = {}
        with self.connect() as connection:
            for row in connection.execute('SELECT machine, pursuit, offered FROM offer_counts ORDER BY machine, pursuit'):
                found.setdefault(row['machine'], {})[row['pursuit']] = row['offered']
        return found

    def offers_by_day(self) -> dict[str, dict[dt.date, int]]:
        """Each pursuit's offers on each day, summed over every machine."""
        found: dict[str, dict[dt.date, int]] = {}
        with self.connect() as connection:
            for row in connection.execute('SELECT pursuit, day, SUM(offered) AS offered FROM offer_counts_by_day GROUP BY pursuit, day'):
                found.setdefault(row['pursuit'], {})[dt.date.fromisoformat(row['day'])] = row['offered']
        return found

    def offers_since(self, first_day: dt.date) -> dict[str, dict[str, int]]:
        """Offered counts from `first_day` on, by machine, then pursuit."""
        found: dict[str, dict[str, int]] = {}
        with self.connect() as connection:
            for row in connection.execute(
                """
                SELECT machine, pursuit, SUM(offered) AS offered FROM offer_counts_by_day WHERE day >= ?
                GROUP BY machine, pursuit ORDER BY machine, pursuit
                """,
                (first_day.isoformat(),),
            ):
                found.setdefault(row['machine'], {})[row['pursuit']] = row['offered']
        return found

    def bump_offers(self, machine: str, names: list[str], day: dt.date) -> None:
        with self.write() as connection:
            for name in names:
                connection.execute(
                    """
                    INSERT INTO offer_counts (machine, pursuit, offered) VALUES (?, ?, 1)
                    ON CONFLICT (machine, pursuit) DO UPDATE SET offered = offered + 1
                    """,
                    (machine, name),
                )
                connection.execute(
                    """
                    INSERT INTO offer_counts_by_day (day, machine, pursuit, offered) VALUES (?, ?, ?, 1)
                    ON CONFLICT (day, machine, pursuit) DO UPDATE SET offered = offered + 1
                    """,
                    (day.isoformat(), machine, name),
                )

    def newest_draw(self) -> dict | None:
        with self.connect() as connection:
            row = connection.execute('SELECT selection FROM draws ORDER BY created_utc DESC LIMIT 1').fetchone()
        return None if row is None else json.loads(row['selection'])

    def draw(self, draw_id: str) -> dict | None:
        with self.connect() as connection:
            row = connection.execute('SELECT selection FROM draws WHERE draw_id = ?', (draw_id,)).fetchone()
        return None if row is None else json.loads(row['selection'])

    def save_draw(self, selection: dict) -> None:
        with self.write() as connection:
            connection.execute(
                """
                INSERT INTO draws (draw_id, created_utc, selection) VALUES (?, ?, ?)
                ON CONFLICT (draw_id) DO UPDATE SET selection = excluded.selection
                """,
                (selection['draw_id'], utc_of(selection['created_at']), json.dumps(selection, default=str)),
            )

    def evidence_cache(self) -> dict:
        with self.connect() as connection:
            row = connection.execute('SELECT payload FROM evidence_cache WHERE singleton = 1').fetchone()
        return {} if row is None else json.loads(row['payload'])

    def save_evidence_cache(self, payload: dict, now: dt.datetime) -> None:
        with self.write() as connection:
            connection.execute(
                """
                INSERT INTO evidence_cache (singleton, payload, updated_at) VALUES (1, ?, ?)
                ON CONFLICT (singleton) DO UPDATE SET payload = excluded.payload, updated_at = excluded.updated_at
                """,
                (json.dumps(payload), stamp(now)),
            )

    def desk_nudge_answers(self) -> list[str]:
        """Every answer given to a desk nudge, in the order the store took them."""
        with self.connect() as connection:
            rows = connection.execute('SELECT answer FROM desk_nudge_answers ORDER BY stored_at, nudge_id').fetchall()
        return [row['answer'] for row in rows]

    @staticmethod
    def add_desk_nudge_answer(connection: sqlite3.Connection, row: dict, replaces: Iterable[str]) -> tuple[dict, bool, list[str]]:
        """Store one answer unless its nudge already holds it, deleting each of `replaces` the nudge holds.

        It returns the row that the store holds, whether this added it, and the
        answers it deleted, which the delete trigger keeps in history.
        """
        others = [answer for answer in replaces if answer != row['answer']]
        replaced = [
            found['answer']
            for found in connection.execute(
                f'SELECT answer FROM desk_nudge_answers WHERE nudge_id = ? AND answer IN ({", ".join("?" * len(others))}) ORDER BY answer',
                (row['nudge_id'], *others),
            )
        ]
        connection.executemany(
            'DELETE FROM desk_nudge_answers WHERE nudge_id = ? AND answer = ?', [(row['nudge_id'], answer) for answer in replaced]
        )
        cursor = connection.execute(
            """
            INSERT INTO desk_nudge_answers (nudge_id, answer, fired_at, answered_at, machine, recorded_by, stored_at)
            VALUES (:nudge_id, :answer, :fired_at, :answered_at, :machine, :recorded_by, :stored_at)
            ON CONFLICT (nudge_id, answer) DO NOTHING
            """,
            row,
        )
        held = connection.execute(
            'SELECT nudge_id, answer, fired_at, answered_at, machine, recorded_by, stored_at'
            ' FROM desk_nudge_answers WHERE nudge_id = ? AND answer = ?',
            (row['nudge_id'], row['answer']),
        ).fetchone()
        return dict(held), cursor.rowcount == 1, replaced

    def focuses(self) -> list[dict]:
        """Every focus, the latest set first, its emphasis read back as a mapping."""
        with self.connect() as connection:
            return Store.focuses_in(connection)

    @staticmethod
    def focuses_in(connection: sqlite3.Connection) -> list[dict]:
        """Every focus as ``connection`` sees it, the latest set first, so a set reads what it ends inside its own transaction.

        Two sets in one millisecond tie on `set_at`, and the row inserted later is the later set.
        """
        columns = ', '.join(('focus_id', *VERSIONED['focuses'][1]))
        rows = connection.execute(f'SELECT {columns} FROM focuses ORDER BY set_at DESC, rowid DESC').fetchall()
        return [{**dict(row), 'emphasis': json.loads(row['emphasis'])} for row in rows]

    @staticmethod
    def put_focus(connection: sqlite3.Connection, row: dict, at: str) -> str:
        """Write one focus, as set or as ended, keeping what it replaced in `focuses_history`."""
        return Store.put(connection, 'focuses', row['focus_id'], {**row, 'emphasis': json.dumps(row['emphasis'], sort_keys=True)}, at)

    def tracked_week(self) -> dict | None:
        """The tracked week as it stands, its JSON columns read back as mappings, or None where none was ever set."""
        with self.connect() as connection:
            return Store.tracked_week_in(connection)

    @staticmethod
    def tracked_week_in(connection: sqlite3.Connection) -> dict | None:
        """The tracked week as ``connection`` sees it, so a set compares against what it replaces inside its own transaction."""
        columns = ', '.join((*VERSIONED['tracked_week'][1], 'valid_from'))
        row = connection.execute(f'SELECT {columns} FROM tracked_week WHERE singleton = 1').fetchone()
        if row is None:
            return None
        return {**dict(row), 'taken': json.loads(row['taken']), 'habits_inside': json.loads(row['habits_inside'])}

    @staticmethod
    def put_tracked_week(connection: sqlite3.Connection, row: dict, at: str) -> str:
        """Write the tracked week, keeping what it replaced in `tracked_week_history`."""
        stored = {name: json.dumps(row[name], sort_keys=True) for name in ('taken', 'habits_inside')}
        return Store.put(connection, 'tracked_week', 1, {**row, **stored}, at)

    def goals(self) -> list[dict]:
        """Every goal, the first set first, its settings read back as a mapping."""
        with self.connect() as connection:
            return Store.goals_in(connection)

    @staticmethod
    def goals_in(connection: sqlite3.Connection) -> list[dict]:
        """Every goal as ``connection`` sees it, so a write checks what it replaces inside its own transaction."""
        columns = ', '.join(('name', *VERSIONED['goals'][1], 'valid_from'))
        rows = connection.execute(f'SELECT {columns} FROM goals ORDER BY rowid').fetchall()
        return [{**dict(row), 'settings': json.loads(row['settings'])} for row in rows]

    @staticmethod
    def put_goal(connection: sqlite3.Connection, row: dict, at: str) -> str:
        """Write one goal, as set or as ended, keeping what it replaced in `goals_history`."""
        return Store.put(connection, 'goals', row['name'], {**row, 'settings': json.dumps(row['settings'])}, at)

    def goal_periods(self, goal: str | None = None) -> list[dict]:
        """Every closed period, or one goal's, by goal and then first day."""
        with self.connect() as connection:
            return Store.goal_periods_in(connection, goal)

    @staticmethod
    def goal_periods_in(connection: sqlite3.Connection, goal: str | None = None) -> list[dict]:
        columns = ', '.join(('goal', *GOAL_PERIOD_VALUES, 'valid_from'))
        where, named = ('WHERE goal = ?', (goal,)) if goal is not None else ('', ())
        rows = connection.execute(f'SELECT {columns} FROM goal_periods {where} ORDER BY goal, starts_on', named).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def insert_period(connection: sqlite3.Connection, row: dict, at: str) -> bool:
        """Write a closed period unless its goal already holds one from its first day, and say whether this wrote it.

        Two closes of one period, as from two reads at once, so write one row.
        """
        columns = ('goal', *GOAL_PERIOD_VALUES)
        cursor = connection.execute(
            f'INSERT OR IGNORE INTO goal_periods ({", ".join(columns)}, valid_from) VALUES ({", ".join("?" * (len(columns) + 1))})',
            (*(row.get(column) for column in columns), at),
        )
        return cursor.rowcount == 1

    @staticmethod
    def freeze_period(
        connection: sqlite3.Connection, goal: str, starts_on: str, done: float | None, review: str, note: str | None, at: str
    ) -> bool:
        """Freeze a waiting period's done under ``review``, where it still waits, and say whether this froze it."""
        cursor = connection.execute(
            """
            UPDATE goal_periods SET done = ?, frozen_at = ?, review = ?, reviewed_at = ?, note = ?, valid_from = ?
            WHERE goal = ? AND starts_on = ? AND review = 'pending'
            """,
            (done, at, review, at, note, at, goal, starts_on),
        )
        return cursor.rowcount == 1

    def scenarios(self) -> list[dict]:
        """Every scenario the store holds, deleted ones too, the first saved first."""
        with self.connect() as connection:
            return Store.scenarios_in(connection)

    @staticmethod
    def scenarios_in(connection: sqlite3.Connection) -> list[dict]:
        """Every scenario as ``connection`` sees it, so a write checks what it replaces inside its own transaction."""
        columns = ', '.join(('name', *VERSIONED['scenarios'][1], 'valid_from'))
        return [dict(row) for row in connection.execute(f'SELECT {columns} FROM scenarios ORDER BY rowid')]

    @staticmethod
    def put_scenario(connection: sqlite3.Connection, row: dict, at: str) -> str:
        """Write one scenario, as saved or as deleted, keeping what it replaced in `scenarios_history`."""
        return Store.put(connection, 'scenarios', row['name'], row, at)

    def goal_period_history(self, goal: str | None = None) -> list[dict]:
        """Every version of each goal's periods, or one goal's, oldest first, the current ones with no `valid_to`."""
        columns = ', '.join(('goal', *GOAL_PERIOD_VALUES, 'valid_from'))
        where = 'WHERE goal = :goal' if goal is not None else ''
        with self.connect() as connection:
            found = connection.execute(
                f"""
                SELECT {columns}, valid_to FROM goal_periods_history {where}
                UNION ALL
                SELECT {columns}, NULL AS valid_to FROM goal_periods {where}
                ORDER BY valid_from, goal, starts_on
                """,
                {'goal': goal},
            ).fetchall()
        return [dict(row) for row in found]
