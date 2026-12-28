CREATE TABLE browser_login_attempts (
    state_sha256  BLOB PRIMARY KEY,
    nonce         TEXT NOT NULL,
    code_verifier TEXT NOT NULL,
    return_to     TEXT NOT NULL,
    expires_ts    TEXT NOT NULL
);
CREATE TABLE browser_sessions (
    cookie_sha256 BLOB PRIMARY KEY,
    identity      TEXT NOT NULL,
    created_ts    TEXT NOT NULL,
    seen_ts       TEXT NOT NULL,
    expires_ts    TEXT NOT NULL
);
CREATE TABLE desk_nudge_answers (
    nudge_id TEXT NOT NULL,
    answer TEXT NOT NULL CHECK (answer IN ('good_timing', 'too_soon', 'too_late', 'bothered')),
    fired_at TEXT NOT NULL,
    answered_at TEXT NOT NULL,
    machine TEXT NOT NULL,
    recorded_by TEXT NOT NULL,
    stored_at TEXT NOT NULL, valid_from TEXT GENERATED ALWAYS AS (stored_at) VIRTUAL,
    PRIMARY KEY (nudge_id, answer)
);
CREATE TABLE desk_nudge_answers_history (
        nudge_id TEXT NOT NULL,
        answer TEXT NOT NULL CHECK (answer IN ('good_timing', 'too_soon', 'too_late', 'bothered')),
        fired_at TEXT NOT NULL,
        answered_at TEXT NOT NULL,
        machine TEXT NOT NULL,
        recorded_by TEXT NOT NULL,
        stored_at TEXT NOT NULL,
     valid_from TEXT NOT NULL, valid_to TEXT NOT NULL, CHECK (valid_from <= valid_to), UNIQUE (nudge_id, valid_from, valid_to));
CREATE TABLE documents (
        name TEXT PRIMARY KEY CHECK (name IN ('pursuits', 'review', 'sources')),
        text TEXT NOT NULL,
        edited_by TEXT NOT NULL,
     valid_from TEXT NOT NULL);
CREATE TABLE documents_history (
        name TEXT NOT NULL CHECK (name IN ('pursuits', 'review', 'sources')),
        text TEXT NOT NULL,
        edited_by TEXT NOT NULL,
     valid_from TEXT NOT NULL, valid_to TEXT NOT NULL, CHECK (valid_from <= valid_to), UNIQUE (name, valid_from, valid_to));
CREATE TABLE draws (
    draw_id TEXT PRIMARY KEY,
    created_utc TEXT NOT NULL,
    selection TEXT NOT NULL CHECK (json_valid(selection))
);
CREATE TABLE evidence_cache (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    payload TEXT NOT NULL CHECK (json_valid(payload)),
    updated_at TEXT NOT NULL
);
CREATE TABLE focuses (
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
     valid_from TEXT NOT NULL);
CREATE TABLE focuses_history (
        -- A UUIDv7 the service makes as the focus is set.
        focus_id TEXT NOT NULL,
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
     valid_from TEXT NOT NULL, valid_to TEXT NOT NULL, CHECK (valid_from <= valid_to), UNIQUE (focus_id, valid_from, valid_to));
CREATE TABLE forecast_readings (
    machine TEXT NOT NULL,
    generated TEXT NOT NULL,
    generated_utc TEXT NOT NULL,
    reading TEXT NOT NULL CHECK (json_valid(reading)),
    stored_at TEXT NOT NULL,
    PRIMARY KEY (machine, generated)
);
CREATE TABLE goal_periods (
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
 valid_from TEXT NOT NULL, PRIMARY KEY (goal, starts_on));
CREATE TABLE goal_periods_history (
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
 valid_from TEXT NOT NULL, valid_to TEXT NOT NULL,
    CHECK (valid_from <= valid_to), UNIQUE (goal, starts_on, valid_from, valid_to));
CREATE TABLE goals (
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
     valid_from TEXT NOT NULL);
CREATE TABLE goals_history (
        -- The goal's name, such as read-the-shelf, which every verb and route names it by.
        name TEXT NOT NULL,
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
     valid_from TEXT NOT NULL, valid_to TEXT NOT NULL, CHECK (valid_from <= valid_to), UNIQUE (name, valid_from, valid_to));
CREATE TABLE imports (
    id INTEGER PRIMARY KEY,
    imported_at TEXT NOT NULL,
    imported_by TEXT NOT NULL,
    summary TEXT NOT NULL CHECK (json_valid(summary))
);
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
, occurred_on TEXT, minutes REAL);
CREATE TABLE offer_counts (
    machine TEXT NOT NULL,
    pursuit TEXT NOT NULL,
    offered INTEGER NOT NULL CHECK (offered >= 0),
    PRIMARY KEY (machine, pursuit)
);
CREATE TABLE offer_counts_by_day (
    day TEXT NOT NULL CHECK (day GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    machine TEXT NOT NULL,
    pursuit TEXT NOT NULL,
    offered INTEGER NOT NULL CHECK (offered > 0),
    PRIMARY KEY (day, machine, pursuit)
);
CREATE TABLE piles (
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
     valid_from TEXT NOT NULL, edited_by TEXT, position INTEGER);
CREATE TABLE piles_history (
        -- The pile's name in the pursuits document's `piles:` block.
        name TEXT NOT NULL,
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
     valid_from TEXT NOT NULL, valid_to TEXT NOT NULL, edited_by TEXT, CHECK (valid_from <= valid_to), UNIQUE (name, valid_from, valid_to));
CREATE TABLE pursuit_cycles (name TEXT PRIMARY KEY,
    settings TEXT NOT NULL CHECK (json_valid(settings)),
    until TEXT GENERATED ALWAYS AS (json_extract(settings, '$.until')) VIRTUAL,
 valid_from TEXT NOT NULL, edited_by TEXT, position INTEGER);
CREATE TABLE pursuit_cycles_history (name TEXT NOT NULL,
    settings TEXT NOT NULL CHECK (json_valid(settings)),
    until TEXT GENERATED ALWAYS AS (json_extract(settings, '$.until')) VIRTUAL,
 valid_from TEXT NOT NULL, valid_to TEXT NOT NULL, edited_by TEXT, CHECK (valid_from <= valid_to), UNIQUE (name, valid_from, valid_to));
CREATE TABLE pursuits (name TEXT PRIMARY KEY,
    settings TEXT NOT NULL CHECK (json_valid(settings)),
    description TEXT GENERATED ALWAYS AS (json_extract(settings, '$.description')) VIRTUAL,
    cadence TEXT GENERATED ALWAYS AS (json_extract(settings, '$.cadence')) VIRTUAL,
    weekly_minutes INTEGER GENERATED ALWAYS AS (json_extract(settings, '$.weekly_minutes')) VIRTUAL,
    until TEXT GENERATED ALWAYS AS (json_extract(settings, '$.until')) VIRTUAL,
    paused INTEGER GENERATED ALWAYS AS (json_extract(settings, '$.paused')) VIRTUAL,
 valid_from TEXT NOT NULL, delay_cost NUMERIC GENERATED ALWAYS AS (json_extract(settings, '$.delay_cost')) VIRTUAL, edited_by TEXT, position INTEGER);
CREATE TABLE pursuits_history (name TEXT NOT NULL,
    settings TEXT NOT NULL CHECK (json_valid(settings)),
    description TEXT GENERATED ALWAYS AS (json_extract(settings, '$.description')) VIRTUAL,
    cadence TEXT GENERATED ALWAYS AS (json_extract(settings, '$.cadence')) VIRTUAL,
    weekly_minutes INTEGER GENERATED ALWAYS AS (json_extract(settings, '$.weekly_minutes')) VIRTUAL,
    until TEXT GENERATED ALWAYS AS (json_extract(settings, '$.until')) VIRTUAL,
    paused INTEGER GENERATED ALWAYS AS (json_extract(settings, '$.paused')) VIRTUAL,
 valid_from TEXT NOT NULL, valid_to TEXT NOT NULL, delay_cost NUMERIC GENERATED ALWAYS AS (json_extract(settings, '$.delay_cost')) VIRTUAL, edited_by TEXT, CHECK (valid_from <= valid_to), UNIQUE (name, valid_from, valid_to));
CREATE TABLE pursuits_text_versions (
    id INTEGER PRIMARY KEY,
    text TEXT NOT NULL,
    edited_by TEXT NOT NULL,
    valid_from TEXT NOT NULL
);
CREATE TABLE review_completions (
    id INTEGER PRIMARY KEY,
    entry TEXT NOT NULL,
    done_on TEXT NOT NULL CHECK (done_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    recorded_by TEXT NOT NULL,
    stored_at TEXT NOT NULL, valid_from TEXT GENERATED ALWAYS AS (stored_at) VIRTUAL,
    UNIQUE (entry, done_on)
);
CREATE TABLE review_completions_history (
        entry TEXT NOT NULL,
        done_on TEXT NOT NULL CHECK (done_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
        recorded_by TEXT NOT NULL,
        stored_at TEXT NOT NULL,
     valid_from TEXT NOT NULL, valid_to TEXT NOT NULL, CHECK (valid_from <= valid_to), UNIQUE (entry, valid_from, valid_to));
CREATE TABLE review_entries (
        id TEXT PRIMARY KEY,
        block TEXT NOT NULL CHECK (block IN ('items', 'practice')),
        description TEXT,
        cadence TEXT,
        command TEXT,
        show TEXT,
     valid_from TEXT NOT NULL);
CREATE TABLE review_entries_history (
        id TEXT NOT NULL,
        block TEXT NOT NULL CHECK (block IN ('items', 'practice')),
        description TEXT,
        cadence TEXT,
        command TEXT,
        show TEXT,
     valid_from TEXT NOT NULL, valid_to TEXT NOT NULL, CHECK (valid_from <= valid_to), UNIQUE (id, valid_from, valid_to));
CREATE TABLE scenarios (
        -- The scenario's name, such as shelf-in-five-years, which every verb and route names it by.
        name TEXT PRIMARY KEY,
        -- The scenario as it was typed, comments included: its note, the week's hours and taken rows, and its goals, as YAML.
        text TEXT NOT NULL,
        -- The login that last saved or deleted it.
        edited_by TEXT NOT NULL,
        -- When `doit scenarios delete` took it off the list, UTC. Null while it is listed.
        deleted_at TEXT,
     valid_from TEXT NOT NULL);
CREATE TABLE scenarios_history (
        -- The scenario's name, such as shelf-in-five-years, which every verb and route names it by.
        name TEXT NOT NULL,
        -- The scenario as it was typed, comments included: its note, the week's hours and taken rows, and its goals, as YAML.
        text TEXT NOT NULL,
        -- The login that last saved or deleted it.
        edited_by TEXT NOT NULL,
        -- When `doit scenarios delete` took it off the list, UTC. Null while it is listed.
        deleted_at TEXT,
     valid_from TEXT NOT NULL, valid_to TEXT NOT NULL, CHECK (valid_from <= valid_to), UNIQUE (name, valid_from, valid_to));
CREATE TABLE sources (
        id TEXT PRIMARY KEY,
        block TEXT NOT NULL CHECK (block IN ('sources', 'completions')),
        adapter TEXT,
        command TEXT CHECK (command IS NULL OR json_valid(command)),
        timeout REAL,
        lanes TEXT CHECK (lanes IS NULL OR json_valid(lanes)),
     valid_from TEXT NOT NULL);
CREATE TABLE sources_history (
        id TEXT NOT NULL,
        block TEXT NOT NULL CHECK (block IN ('sources', 'completions')),
        adapter TEXT,
        command TEXT CHECK (command IS NULL OR json_valid(command)),
        timeout REAL,
        lanes TEXT CHECK (lanes IS NULL OR json_valid(lanes)),
     valid_from TEXT NOT NULL, valid_to TEXT NOT NULL, CHECK (valid_from <= valid_to), UNIQUE (id, valid_from, valid_to));
CREATE TABLE tracked_week (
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
     valid_from TEXT NOT NULL);
CREATE TABLE tracked_week_history (
        -- The store holds one tracked week.
        singleton INTEGER NOT NULL CHECK (singleton = 1),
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
     valid_from TEXT NOT NULL, valid_to TEXT NOT NULL, CHECK (valid_from <= valid_to), UNIQUE (singleton, valid_from, valid_to));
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
CREATE INDEX browser_login_attempts_by_expiry ON browser_login_attempts (expires_ts);
CREATE INDEX browser_sessions_by_expiry ON browser_sessions (expires_ts);
CREATE INDEX desk_nudge_answers_history_by_key ON desk_nudge_answers_history (nudge_id, valid_from);
CREATE TRIGGER desk_nudge_answers_keeps_what_a_delete_removed AFTER DELETE ON desk_nudge_answers
    BEGIN
        INSERT INTO desk_nudge_answers_history (nudge_id, answer, fired_at, answered_at, machine, recorded_by, stored_at, valid_from, valid_to)
        VALUES (OLD.nudge_id, OLD.answer, OLD.fired_at, OLD.answered_at, OLD.machine, OLD.recorded_by, OLD.stored_at, OLD.valid_from, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER desk_nudge_answers_keeps_what_an_update_replaced AFTER UPDATE ON desk_nudge_answers
    BEGIN
        INSERT INTO desk_nudge_answers_history (nudge_id, answer, fired_at, answered_at, machine, recorded_by, stored_at, valid_from, valid_to) VALUES (OLD.nudge_id, OLD.answer, OLD.fired_at, OLD.answered_at, OLD.machine, OLD.recorded_by, OLD.stored_at, OLD.valid_from, NEW.valid_from);
    END;
CREATE TRIGGER desk_nudge_answers_ships_each_delete AFTER DELETE ON desk_nudge_answers
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'desk_nudge_answers', json_array(OLD.nudge_id, OLD.answer), 'delete', json_object('nudge_id', OLD.nudge_id, 'answer', OLD.answer, 'fired_at', OLD.fired_at, 'answered_at', OLD.answered_at, 'machine', OLD.machine, 'recorded_by', OLD.recorded_by, 'stored_at', OLD.stored_at), OLD.recorded_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER desk_nudge_answers_ships_each_insert AFTER INSERT ON desk_nudge_answers
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'desk_nudge_answers', json_array(NEW.nudge_id, NEW.answer), 'insert', json_object('nudge_id', NEW.nudge_id, 'answer', NEW.answer, 'fired_at', NEW.fired_at, 'answered_at', NEW.answered_at, 'machine', NEW.machine, 'recorded_by', NEW.recorded_by, 'stored_at', NEW.stored_at), NEW.recorded_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER desk_nudge_answers_ships_each_update AFTER UPDATE ON desk_nudge_answers
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'desk_nudge_answers', json_array(NEW.nudge_id, NEW.answer), 'update', json_object('nudge_id', NEW.nudge_id, 'answer', NEW.answer, 'fired_at', NEW.fired_at, 'answered_at', NEW.answered_at, 'machine', NEW.machine, 'recorded_by', NEW.recorded_by, 'stored_at', NEW.stored_at), NEW.recorded_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE INDEX documents_history_by_key ON documents_history (name, valid_from);
CREATE TRIGGER documents_keeps_what_a_delete_removed AFTER DELETE ON documents
    BEGIN
        INSERT INTO documents_history (name, text, edited_by, valid_from, valid_to)
        VALUES (OLD.name, OLD.text, OLD.edited_by, OLD.valid_from, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER documents_keeps_what_an_update_replaced AFTER UPDATE ON documents
    BEGIN
        INSERT INTO documents_history (name, text, edited_by, valid_from, valid_to) VALUES (OLD.name, OLD.text, OLD.edited_by, OLD.valid_from, NEW.valid_from);
    END;
CREATE TRIGGER documents_ships_each_delete AFTER DELETE ON documents
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'documents', json_array(OLD.name), 'delete', json_object('name', OLD.name, 'text', OLD.text, 'edited_by', OLD.edited_by, 'valid_from', OLD.valid_from), OLD.edited_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER documents_ships_each_insert AFTER INSERT ON documents
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'documents', json_array(NEW.name), 'insert', json_object('name', NEW.name, 'text', NEW.text, 'edited_by', NEW.edited_by, 'valid_from', NEW.valid_from), NEW.edited_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER documents_ships_each_update AFTER UPDATE ON documents
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'documents', json_array(NEW.name), 'update', json_object('name', NEW.name, 'text', NEW.text, 'edited_by', NEW.edited_by, 'valid_from', NEW.valid_from), NEW.edited_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE INDEX draws_by_time ON draws (created_utc);
CREATE INDEX focuses_by_set_at ON focuses (set_at);
CREATE INDEX focuses_history_by_key ON focuses_history (focus_id, valid_from);
CREATE TRIGGER focuses_keeps_what_a_delete_removed AFTER DELETE ON focuses
    BEGIN
        INSERT INTO focuses_history (focus_id, statement, until, emphasis, set_by, set_at, ended_at, end_reason, valid_from, valid_to)
        VALUES (OLD.focus_id, OLD.statement, OLD.until, OLD.emphasis, OLD.set_by, OLD.set_at, OLD.ended_at, OLD.end_reason, OLD.valid_from, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER focuses_keeps_what_an_update_replaced AFTER UPDATE ON focuses
    BEGIN
        INSERT INTO focuses_history (focus_id, statement, until, emphasis, set_by, set_at, ended_at, end_reason, valid_from, valid_to) VALUES (OLD.focus_id, OLD.statement, OLD.until, OLD.emphasis, OLD.set_by, OLD.set_at, OLD.ended_at, OLD.end_reason, OLD.valid_from, NEW.valid_from);
    END;
CREATE TRIGGER focuses_ships_each_delete AFTER DELETE ON focuses
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'focuses', json_array(OLD.focus_id), 'delete', json_object('focus_id', OLD.focus_id, 'statement', OLD.statement, 'until', OLD.until, 'emphasis', OLD.emphasis, 'set_by', OLD.set_by, 'set_at', OLD.set_at, 'ended_at', OLD.ended_at, 'end_reason', OLD.end_reason, 'valid_from', OLD.valid_from), OLD.set_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER focuses_ships_each_insert AFTER INSERT ON focuses
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'focuses', json_array(NEW.focus_id), 'insert', json_object('focus_id', NEW.focus_id, 'statement', NEW.statement, 'until', NEW.until, 'emphasis', NEW.emphasis, 'set_by', NEW.set_by, 'set_at', NEW.set_at, 'ended_at', NEW.ended_at, 'end_reason', NEW.end_reason, 'valid_from', NEW.valid_from), NEW.set_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER focuses_ships_each_update AFTER UPDATE ON focuses
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'focuses', json_array(NEW.focus_id), 'update', json_object('focus_id', NEW.focus_id, 'statement', NEW.statement, 'until', NEW.until, 'emphasis', NEW.emphasis, 'set_by', NEW.set_by, 'set_at', NEW.set_at, 'ended_at', NEW.ended_at, 'end_reason', NEW.end_reason, 'valid_from', NEW.valid_from), NEW.set_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE INDEX forecast_readings_by_time ON forecast_readings (generated_utc);
CREATE TRIGGER forecast_readings_ships_each_delete AFTER DELETE ON forecast_readings
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'forecast_readings', json_array(OLD.machine, OLD.generated), 'delete', json_object('machine', OLD.machine, 'generated', OLD.generated, 'generated_utc', OLD.generated_utc, 'reading', OLD.reading, 'stored_at', OLD.stored_at), NULL, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER forecast_readings_ships_each_insert AFTER INSERT ON forecast_readings
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'forecast_readings', json_array(NEW.machine, NEW.generated), 'insert', json_object('machine', NEW.machine, 'generated', NEW.generated, 'generated_utc', NEW.generated_utc, 'reading', NEW.reading, 'stored_at', NEW.stored_at), NULL, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER forecast_readings_ships_each_update AFTER UPDATE ON forecast_readings
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'forecast_readings', json_array(NEW.machine, NEW.generated), 'update', json_object('machine', NEW.machine, 'generated', NEW.generated, 'generated_utc', NEW.generated_utc, 'reading', NEW.reading, 'stored_at', NEW.stored_at), NULL, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE INDEX goal_periods_history_by_key ON goal_periods_history (goal, starts_on, valid_from);
CREATE TRIGGER goal_periods_keeps_what_a_delete_removed AFTER DELETE ON goal_periods
BEGIN
    INSERT INTO goal_periods_history (goal, starts_on, ends_on, amount, done, closed_at, frozen_at, review, reviewed_at, note, valid_from, valid_to)
    VALUES (OLD.goal, OLD.starts_on, OLD.ends_on, OLD.amount, OLD.done, OLD.closed_at, OLD.frozen_at, OLD.review, OLD.reviewed_at, OLD.note, OLD.valid_from, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
END;
CREATE TRIGGER goal_periods_keeps_what_an_update_replaced AFTER UPDATE ON goal_periods
BEGIN
    INSERT INTO goal_periods_history (goal, starts_on, ends_on, amount, done, closed_at, frozen_at, review, reviewed_at, note, valid_from, valid_to)
    VALUES (OLD.goal, OLD.starts_on, OLD.ends_on, OLD.amount, OLD.done, OLD.closed_at, OLD.frozen_at, OLD.review, OLD.reviewed_at, OLD.note, OLD.valid_from, NEW.valid_from);
END;
CREATE TRIGGER goal_periods_ships_each_delete AFTER DELETE ON goal_periods
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'goal_periods', json_array(OLD.goal, OLD.starts_on), 'delete', json_object('goal', OLD.goal, 'starts_on', OLD.starts_on, 'ends_on', OLD.ends_on, 'amount', OLD.amount, 'done', OLD.done, 'closed_at', OLD.closed_at, 'frozen_at', OLD.frozen_at, 'review', OLD.review, 'reviewed_at', OLD.reviewed_at, 'note', OLD.note, 'valid_from', OLD.valid_from), NULL, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER goal_periods_ships_each_insert AFTER INSERT ON goal_periods
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'goal_periods', json_array(NEW.goal, NEW.starts_on), 'insert', json_object('goal', NEW.goal, 'starts_on', NEW.starts_on, 'ends_on', NEW.ends_on, 'amount', NEW.amount, 'done', NEW.done, 'closed_at', NEW.closed_at, 'frozen_at', NEW.frozen_at, 'review', NEW.review, 'reviewed_at', NEW.reviewed_at, 'note', NEW.note, 'valid_from', NEW.valid_from), NULL, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER goal_periods_ships_each_update AFTER UPDATE ON goal_periods
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'goal_periods', json_array(NEW.goal, NEW.starts_on), 'update', json_object('goal', NEW.goal, 'starts_on', NEW.starts_on, 'ends_on', NEW.ends_on, 'amount', NEW.amount, 'done', NEW.done, 'closed_at', NEW.closed_at, 'frozen_at', NEW.frozen_at, 'review', NEW.review, 'reviewed_at', NEW.reviewed_at, 'note', NEW.note, 'valid_from', NEW.valid_from), NULL, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE INDEX goals_history_by_key ON goals_history (name, valid_from);
CREATE TRIGGER goals_keeps_what_a_delete_removed AFTER DELETE ON goals
    BEGIN
        INSERT INTO goals_history (name, settings, ended_at, end_reason, set_by, set_at, valid_from, valid_to)
        VALUES (OLD.name, OLD.settings, OLD.ended_at, OLD.end_reason, OLD.set_by, OLD.set_at, OLD.valid_from, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER goals_keeps_what_an_update_replaced AFTER UPDATE ON goals
    BEGIN
        INSERT INTO goals_history (name, settings, ended_at, end_reason, set_by, set_at, valid_from, valid_to) VALUES (OLD.name, OLD.settings, OLD.ended_at, OLD.end_reason, OLD.set_by, OLD.set_at, OLD.valid_from, NEW.valid_from);
    END;
CREATE TRIGGER goals_ships_each_delete AFTER DELETE ON goals
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'goals', json_array(OLD.name), 'delete', json_object('name', OLD.name, 'settings', OLD.settings, 'ended_at', OLD.ended_at, 'end_reason', OLD.end_reason, 'set_by', OLD.set_by, 'set_at', OLD.set_at, 'valid_from', OLD.valid_from), OLD.set_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER goals_ships_each_insert AFTER INSERT ON goals
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'goals', json_array(NEW.name), 'insert', json_object('name', NEW.name, 'settings', NEW.settings, 'ended_at', NEW.ended_at, 'end_reason', NEW.end_reason, 'set_by', NEW.set_by, 'set_at', NEW.set_at, 'valid_from', NEW.valid_from), NEW.set_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER goals_ships_each_update AFTER UPDATE ON goals
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'goals', json_array(NEW.name), 'update', json_object('name', NEW.name, 'settings', NEW.settings, 'ended_at', NEW.ended_at, 'end_reason', NEW.end_reason, 'set_by', NEW.set_by, 'set_at', NEW.set_at, 'valid_from', NEW.valid_from), NEW.set_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE INDEX journal_events_by_pursuit ON journal_events (pursuit, occurred_at);
CREATE INDEX journal_events_by_time ON journal_events (occurred_at);
CREATE TRIGGER journal_events_ships_each_delete AFTER DELETE ON journal_events
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'journal_events', json_array(OLD.id), 'delete', json_object('id', OLD.id, 'pursuit', OLD.pursuit, 'event', OLD.event, 'occurred_at', OLD.occurred_at, 'machine', OLD.machine, 'actor', OLD.actor, 'record', OLD.record, 'recorded_by', OLD.recorded_by, 'stored_at', OLD.stored_at, 'occurred_on', OLD.occurred_on, 'minutes', OLD.minutes), OLD.recorded_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER journal_events_ships_each_insert AFTER INSERT ON journal_events
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'journal_events', json_array(NEW.id), 'insert', json_object('id', NEW.id, 'pursuit', NEW.pursuit, 'event', NEW.event, 'occurred_at', NEW.occurred_at, 'machine', NEW.machine, 'actor', NEW.actor, 'record', NEW.record, 'recorded_by', NEW.recorded_by, 'stored_at', NEW.stored_at, 'occurred_on', NEW.occurred_on, 'minutes', NEW.minutes), NEW.recorded_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER journal_events_ships_each_update AFTER UPDATE ON journal_events
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'journal_events', json_array(NEW.id), 'update', json_object('id', NEW.id, 'pursuit', NEW.pursuit, 'event', NEW.event, 'occurred_at', NEW.occurred_at, 'machine', NEW.machine, 'actor', NEW.actor, 'record', NEW.record, 'recorded_by', NEW.recorded_by, 'stored_at', NEW.stored_at, 'occurred_on', NEW.occurred_on, 'minutes', NEW.minutes), NEW.recorded_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER offer_counts_by_day_ships_each_delete AFTER DELETE ON offer_counts_by_day
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'offer_counts_by_day', json_array(OLD.day, OLD.machine, OLD.pursuit), 'delete', json_object('day', OLD.day, 'machine', OLD.machine, 'pursuit', OLD.pursuit, 'offered', OLD.offered), NULL, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER offer_counts_by_day_ships_each_insert AFTER INSERT ON offer_counts_by_day
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'offer_counts_by_day', json_array(NEW.day, NEW.machine, NEW.pursuit), 'insert', json_object('day', NEW.day, 'machine', NEW.machine, 'pursuit', NEW.pursuit, 'offered', NEW.offered), NULL, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER offer_counts_by_day_ships_each_update AFTER UPDATE ON offer_counts_by_day
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'offer_counts_by_day', json_array(NEW.day, NEW.machine, NEW.pursuit), 'update', json_object('day', NEW.day, 'machine', NEW.machine, 'pursuit', NEW.pursuit, 'offered', NEW.offered), NULL, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE INDEX piles_history_by_key ON piles_history (name, valid_from);
CREATE TRIGGER piles_keeps_what_a_delete_removed AFTER DELETE ON piles
    BEGIN
        INSERT INTO piles_history (name, settings, edited_by, valid_from, valid_to)
        VALUES (OLD.name, OLD.settings, OLD.edited_by, OLD.valid_from, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER piles_keeps_what_an_update_replaced AFTER UPDATE OF settings, edited_by ON piles
    BEGIN
        INSERT INTO piles_history (name, settings, edited_by, valid_from, valid_to) VALUES (OLD.name, OLD.settings, OLD.edited_by, OLD.valid_from, NEW.valid_from);
    END;
CREATE TRIGGER piles_ships_each_delete AFTER DELETE ON piles
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'piles', json_array(OLD.name), 'delete', json_object('name', OLD.name, 'settings', OLD.settings, 'valid_from', OLD.valid_from, 'edited_by', OLD.edited_by, 'position', OLD.position), OLD.edited_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER piles_ships_each_insert AFTER INSERT ON piles
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'piles', json_array(NEW.name), 'insert', json_object('name', NEW.name, 'settings', NEW.settings, 'valid_from', NEW.valid_from, 'edited_by', NEW.edited_by, 'position', NEW.position), NEW.edited_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER piles_ships_each_update AFTER UPDATE ON piles
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'piles', json_array(NEW.name), 'update', json_object('name', NEW.name, 'settings', NEW.settings, 'valid_from', NEW.valid_from, 'edited_by', NEW.edited_by, 'position', NEW.position), NEW.edited_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE INDEX pursuit_cycles_history_by_key ON pursuit_cycles_history (name, valid_from);
CREATE TRIGGER pursuit_cycles_keeps_what_a_delete_removed AFTER DELETE ON pursuit_cycles
    BEGIN
        INSERT INTO pursuit_cycles_history (name, settings, edited_by, valid_from, valid_to)
        VALUES (OLD.name, OLD.settings, OLD.edited_by, OLD.valid_from, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER pursuit_cycles_keeps_what_an_update_replaced AFTER UPDATE OF settings, edited_by ON pursuit_cycles
    BEGIN
        INSERT INTO pursuit_cycles_history (name, settings, edited_by, valid_from, valid_to) VALUES (OLD.name, OLD.settings, OLD.edited_by, OLD.valid_from, NEW.valid_from);
    END;
CREATE TRIGGER pursuit_cycles_ships_each_delete AFTER DELETE ON pursuit_cycles
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'pursuit_cycles', json_array(OLD.name), 'delete', json_object('name', OLD.name, 'settings', OLD.settings, 'valid_from', OLD.valid_from, 'edited_by', OLD.edited_by, 'position', OLD.position), OLD.edited_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER pursuit_cycles_ships_each_insert AFTER INSERT ON pursuit_cycles
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'pursuit_cycles', json_array(NEW.name), 'insert', json_object('name', NEW.name, 'settings', NEW.settings, 'valid_from', NEW.valid_from, 'edited_by', NEW.edited_by, 'position', NEW.position), NEW.edited_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER pursuit_cycles_ships_each_update AFTER UPDATE ON pursuit_cycles
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'pursuit_cycles', json_array(NEW.name), 'update', json_object('name', NEW.name, 'settings', NEW.settings, 'valid_from', NEW.valid_from, 'edited_by', NEW.edited_by, 'position', NEW.position), NEW.edited_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE INDEX pursuits_history_by_key ON pursuits_history (name, valid_from);
CREATE TRIGGER pursuits_keeps_what_a_delete_removed AFTER DELETE ON pursuits
    BEGIN
        INSERT INTO pursuits_history (name, settings, edited_by, valid_from, valid_to)
        VALUES (OLD.name, OLD.settings, OLD.edited_by, OLD.valid_from, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER pursuits_keeps_what_an_update_replaced AFTER UPDATE OF settings, edited_by ON pursuits
    BEGIN
        INSERT INTO pursuits_history (name, settings, edited_by, valid_from, valid_to) VALUES (OLD.name, OLD.settings, OLD.edited_by, OLD.valid_from, NEW.valid_from);
    END;
CREATE TRIGGER pursuits_ships_each_delete AFTER DELETE ON pursuits
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'pursuits', json_array(OLD.name), 'delete', json_object('name', OLD.name, 'settings', OLD.settings, 'valid_from', OLD.valid_from, 'edited_by', OLD.edited_by, 'position', OLD.position), OLD.edited_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER pursuits_ships_each_insert AFTER INSERT ON pursuits
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'pursuits', json_array(NEW.name), 'insert', json_object('name', NEW.name, 'settings', NEW.settings, 'valid_from', NEW.valid_from, 'edited_by', NEW.edited_by, 'position', NEW.position), NEW.edited_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER pursuits_ships_each_update AFTER UPDATE ON pursuits
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'pursuits', json_array(NEW.name), 'update', json_object('name', NEW.name, 'settings', NEW.settings, 'valid_from', NEW.valid_from, 'edited_by', NEW.edited_by, 'position', NEW.position), NEW.edited_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE INDEX review_completions_history_by_key ON review_completions_history (entry, valid_from);
CREATE TRIGGER review_completions_keeps_what_a_delete_removed AFTER DELETE ON review_completions
    BEGIN
        INSERT INTO review_completions_history (entry, done_on, recorded_by, stored_at, valid_from, valid_to)
        VALUES (OLD.entry, OLD.done_on, OLD.recorded_by, OLD.stored_at, OLD.valid_from, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER review_completions_keeps_what_an_update_replaced AFTER UPDATE ON review_completions
    BEGIN
        INSERT INTO review_completions_history (entry, done_on, recorded_by, stored_at, valid_from, valid_to) VALUES (OLD.entry, OLD.done_on, OLD.recorded_by, OLD.stored_at, OLD.valid_from, NEW.valid_from);
    END;
CREATE TRIGGER review_completions_ships_each_delete AFTER DELETE ON review_completions
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'review_completions', json_array(OLD.entry, OLD.done_on), 'delete', json_object('id', OLD.id, 'entry', OLD.entry, 'done_on', OLD.done_on, 'recorded_by', OLD.recorded_by, 'stored_at', OLD.stored_at), OLD.recorded_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER review_completions_ships_each_insert AFTER INSERT ON review_completions
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'review_completions', json_array(NEW.entry, NEW.done_on), 'insert', json_object('id', NEW.id, 'entry', NEW.entry, 'done_on', NEW.done_on, 'recorded_by', NEW.recorded_by, 'stored_at', NEW.stored_at), NEW.recorded_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER review_completions_ships_each_update AFTER UPDATE ON review_completions
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'review_completions', json_array(NEW.entry, NEW.done_on), 'update', json_object('id', NEW.id, 'entry', NEW.entry, 'done_on', NEW.done_on, 'recorded_by', NEW.recorded_by, 'stored_at', NEW.stored_at), NEW.recorded_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE INDEX review_entries_history_by_key ON review_entries_history (id, valid_from);
CREATE TRIGGER review_entries_keeps_what_a_delete_removed AFTER DELETE ON review_entries
    BEGIN
        INSERT INTO review_entries_history (id, block, description, cadence, command, show, valid_from, valid_to)
        VALUES (OLD.id, OLD.block, OLD.description, OLD.cadence, OLD.command, OLD.show, OLD.valid_from, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER review_entries_keeps_what_an_update_replaced AFTER UPDATE ON review_entries
    BEGIN
        INSERT INTO review_entries_history (id, block, description, cadence, command, show, valid_from, valid_to) VALUES (OLD.id, OLD.block, OLD.description, OLD.cadence, OLD.command, OLD.show, OLD.valid_from, NEW.valid_from);
    END;
CREATE TRIGGER review_entries_ships_each_delete AFTER DELETE ON review_entries
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'review_entries', json_array(OLD.id), 'delete', json_object('id', OLD.id, 'block', OLD.block, 'description', OLD.description, 'cadence', OLD.cadence, 'command', OLD.command, 'show', OLD.show, 'valid_from', OLD.valid_from), NULL, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER review_entries_ships_each_insert AFTER INSERT ON review_entries
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'review_entries', json_array(NEW.id), 'insert', json_object('id', NEW.id, 'block', NEW.block, 'description', NEW.description, 'cadence', NEW.cadence, 'command', NEW.command, 'show', NEW.show, 'valid_from', NEW.valid_from), NULL, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER review_entries_ships_each_update AFTER UPDATE ON review_entries
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'review_entries', json_array(NEW.id), 'update', json_object('id', NEW.id, 'block', NEW.block, 'description', NEW.description, 'cadence', NEW.cadence, 'command', NEW.command, 'show', NEW.show, 'valid_from', NEW.valid_from), NULL, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE INDEX scenarios_history_by_key ON scenarios_history (name, valid_from);
CREATE TRIGGER scenarios_keeps_what_a_delete_removed AFTER DELETE ON scenarios
    BEGIN
        INSERT INTO scenarios_history (name, text, edited_by, deleted_at, valid_from, valid_to)
        VALUES (OLD.name, OLD.text, OLD.edited_by, OLD.deleted_at, OLD.valid_from, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER scenarios_keeps_what_an_update_replaced AFTER UPDATE ON scenarios
    BEGIN
        INSERT INTO scenarios_history (name, text, edited_by, deleted_at, valid_from, valid_to) VALUES (OLD.name, OLD.text, OLD.edited_by, OLD.deleted_at, OLD.valid_from, NEW.valid_from);
    END;
CREATE TRIGGER scenarios_ships_each_delete AFTER DELETE ON scenarios
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'scenarios', json_array(OLD.name), 'delete', json_object('name', OLD.name, 'text', OLD.text, 'edited_by', OLD.edited_by, 'deleted_at', OLD.deleted_at, 'valid_from', OLD.valid_from), OLD.edited_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER scenarios_ships_each_insert AFTER INSERT ON scenarios
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'scenarios', json_array(NEW.name), 'insert', json_object('name', NEW.name, 'text', NEW.text, 'edited_by', NEW.edited_by, 'deleted_at', NEW.deleted_at, 'valid_from', NEW.valid_from), NEW.edited_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER scenarios_ships_each_update AFTER UPDATE ON scenarios
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'scenarios', json_array(NEW.name), 'update', json_object('name', NEW.name, 'text', NEW.text, 'edited_by', NEW.edited_by, 'deleted_at', NEW.deleted_at, 'valid_from', NEW.valid_from), NEW.edited_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE INDEX sources_history_by_key ON sources_history (id, valid_from);
CREATE TRIGGER sources_keeps_what_a_delete_removed AFTER DELETE ON sources
    BEGIN
        INSERT INTO sources_history (id, block, adapter, command, timeout, lanes, valid_from, valid_to)
        VALUES (OLD.id, OLD.block, OLD.adapter, OLD.command, OLD.timeout, OLD.lanes, OLD.valid_from, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER sources_keeps_what_an_update_replaced AFTER UPDATE ON sources
    BEGIN
        INSERT INTO sources_history (id, block, adapter, command, timeout, lanes, valid_from, valid_to) VALUES (OLD.id, OLD.block, OLD.adapter, OLD.command, OLD.timeout, OLD.lanes, OLD.valid_from, NEW.valid_from);
    END;
CREATE TRIGGER sources_ships_each_delete AFTER DELETE ON sources
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'sources', json_array(OLD.id), 'delete', json_object('id', OLD.id, 'block', OLD.block, 'adapter', OLD.adapter, 'command', OLD.command, 'timeout', OLD.timeout, 'lanes', OLD.lanes, 'valid_from', OLD.valid_from), NULL, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER sources_ships_each_insert AFTER INSERT ON sources
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'sources', json_array(NEW.id), 'insert', json_object('id', NEW.id, 'block', NEW.block, 'adapter', NEW.adapter, 'command', NEW.command, 'timeout', NEW.timeout, 'lanes', NEW.lanes, 'valid_from', NEW.valid_from), NULL, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER sources_ships_each_update AFTER UPDATE ON sources
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'sources', json_array(NEW.id), 'update', json_object('id', NEW.id, 'block', NEW.block, 'adapter', NEW.adapter, 'command', NEW.command, 'timeout', NEW.timeout, 'lanes', NEW.lanes, 'valid_from', NEW.valid_from), NULL, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE INDEX tracked_week_history_by_key ON tracked_week_history (singleton, valid_from);
CREATE TRIGGER tracked_week_keeps_what_a_delete_removed AFTER DELETE ON tracked_week
    BEGIN
        INSERT INTO tracked_week_history (singleton, hours, taken, habits_inside, budget_minutes, edited_by, valid_from, valid_to)
        VALUES (OLD.singleton, OLD.hours, OLD.taken, OLD.habits_inside, OLD.budget_minutes, OLD.edited_by, OLD.valid_from, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER tracked_week_keeps_what_an_update_replaced AFTER UPDATE ON tracked_week
    BEGIN
        INSERT INTO tracked_week_history (singleton, hours, taken, habits_inside, budget_minutes, edited_by, valid_from, valid_to) VALUES (OLD.singleton, OLD.hours, OLD.taken, OLD.habits_inside, OLD.budget_minutes, OLD.edited_by, OLD.valid_from, NEW.valid_from);
    END;
CREATE TRIGGER tracked_week_ships_each_delete AFTER DELETE ON tracked_week
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'tracked_week', json_array(OLD.singleton), 'delete', json_object('singleton', OLD.singleton, 'hours', OLD.hours, 'taken', OLD.taken, 'habits_inside', OLD.habits_inside, 'budget_minutes', OLD.budget_minutes, 'edited_by', OLD.edited_by, 'valid_from', OLD.valid_from), OLD.edited_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER tracked_week_ships_each_insert AFTER INSERT ON tracked_week
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'tracked_week', json_array(NEW.singleton), 'insert', json_object('singleton', NEW.singleton, 'hours', NEW.hours, 'taken', NEW.taken, 'habits_inside', NEW.habits_inside, 'budget_minutes', NEW.budget_minutes, 'edited_by', NEW.edited_by, 'valid_from', NEW.valid_from), NEW.edited_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
CREATE TRIGGER tracked_week_ships_each_update AFTER UPDATE ON tracked_week
    BEGIN
        INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, row, actor, changed_at)
        VALUES (lower(hex(randomblob(16))), 'tracked_week', json_array(NEW.singleton), 'update', json_object('singleton', NEW.singleton, 'hours', NEW.hours, 'taken', NEW.taken, 'habits_inside', NEW.habits_inside, 'budget_minutes', NEW.budget_minutes, 'edited_by', NEW.edited_by, 'valid_from', NEW.valid_from), NEW.edited_by, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END;
