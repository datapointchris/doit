-- doit's store as its migrations build it. Rendered from a migrated database by tests/test_store_schema_file.py.

-- Each login a browser started and has not finished, by the SHA-256 of its OAuth state. A callback deletes the
-- row as it reads it.
CREATE TABLE browser_login_attempts (
    state_sha256 bytea NOT NULL,
    nonce text NOT NULL,
    code_verifier text NOT NULL,
    return_to text NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    CONSTRAINT browser_login_attempts_pkey PRIMARY KEY (state_sha256)
);

-- Each browser's login to the page, by the SHA-256 of its session cookie.
CREATE TABLE browser_sessions (
    cookie_sha256 bytea NOT NULL,
    identity jsonb NOT NULL,
    created_at timestamp with time zone NOT NULL,
    seen_at timestamp with time zone NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    CONSTRAINT browser_sessions_pkey PRIMARY KEY (cookie_sha256)
);

-- Each answer a person gave a desk nudge. A second timing answer replaces the first, and
-- desk_nudge_answers_history keeps it.
CREATE TABLE desk_nudge_answers (
    nudge_id text NOT NULL,
    answer text NOT NULL,
    fired_at text NOT NULL,
    answered_at text NOT NULL,
    machine text NOT NULL,
    recorded_by text NOT NULL,
    stored_at text NOT NULL,
    valid_from text GENERATED ALWAYS AS (stored_at) STORED,
    CONSTRAINT desk_nudge_answers_pkey PRIMARY KEY (nudge_id, answer),
    CONSTRAINT desk_nudge_answers_answer_check CHECK ((answer = ANY (ARRAY['good_timing'::text, 'too_soon'::text, 'too_late'::text, 'bothered'::text])))
);

-- Each version of desk_nudge_answers's rows that an update or a delete replaced, closed at valid_to.
CREATE TABLE desk_nudge_answers_history (
    nudge_id text NOT NULL,
    answer text NOT NULL,
    fired_at text NOT NULL,
    answered_at text NOT NULL,
    machine text NOT NULL,
    recorded_by text NOT NULL,
    stored_at text NOT NULL,
    valid_from text NOT NULL,
    valid_to text NOT NULL,
    CONSTRAINT desk_nudge_answers_history_nudge_id_valid_from_valid_to_key UNIQUE (nudge_id, valid_from, valid_to),
    CONSTRAINT desk_nudge_answers_history_answer_check CHECK ((answer = ANY (ARRAY['good_timing'::text, 'too_soon'::text, 'too_late'::text, 'bothered'::text]))),
    CONSTRAINT desk_nudge_answers_history_check CHECK ((valid_from <= valid_to))
);

-- Each document a person edits, the review register and the sources, kept as its text with its comments and
-- layout.
CREATE TABLE documents (
    name text NOT NULL,
    text text NOT NULL,
    edited_by text NOT NULL,
    valid_from text NOT NULL,
    CONSTRAINT documents_pkey PRIMARY KEY (name),
    CONSTRAINT documents_name_check CHECK ((name = ANY (ARRAY['pursuits'::text, 'review'::text, 'sources'::text])))
);

-- Each version of documents's rows that an update or a delete replaced, closed at valid_to.
CREATE TABLE documents_history (
    name text NOT NULL,
    text text NOT NULL,
    edited_by text NOT NULL,
    valid_from text NOT NULL,
    valid_to text NOT NULL,
    CONSTRAINT documents_history_name_valid_from_valid_to_key UNIQUE (name, valid_from, valid_to),
    CONSTRAINT documents_history_check CHECK ((valid_from <= valid_to)),
    CONSTRAINT documents_history_name_check CHECK ((name = ANY (ARRAY['pursuits'::text, 'review'::text, 'sources'::text])))
);

-- Each standing draw that `next` answers from, rewritten at each draw.
CREATE TABLE draws (
    draw_id text NOT NULL,
    created_utc text NOT NULL,
    selection text NOT NULL,
    CONSTRAINT draws_pkey PRIMARY KEY (draw_id),
    CONSTRAINT draws_selection_check CHECK ((selection IS JSON))
);

-- The apps' last answers, rewritten at each read.
CREATE TABLE evidence_cache (
    singleton integer NOT NULL,
    payload text NOT NULL,
    updated_at text NOT NULL,
    CONSTRAINT evidence_cache_pkey PRIMARY KEY (singleton),
    CONSTRAINT evidence_cache_payload_check CHECK ((payload IS JSON)),
    CONSTRAINT evidence_cache_singleton_check CHECK ((singleton = 1))
);

-- Each focus a person set, and how it ended.
CREATE TABLE focuses (
    -- A UUIDv7 the service makes as the focus is set.
    focus_id text NOT NULL,
    -- Where attention goes until the last day, in the person's words.
    statement text NOT NULL,
    -- The last day the focus holds, as YYYY-MM-DD in the service's zone. It lapses the day after.
    until text NOT NULL,
    -- Each named pursuit's factor on its score, as a JSON object. A pursuit left out reads 1.
    emphasis text NOT NULL,
    -- The login that set it.
    set_by text NOT NULL,
    -- When it was set, ISO 8601 with an offset.
    set_at text NOT NULL,
    -- When a later set or `doit focus end` ended it. Null for a focus in force or lapsed.
    ended_at text,
    -- Why it ended: replaced where a later set ended it, or the reason given. Null while ended_at is.
    end_reason text,
    -- The order rows were first stored in, which a read listing them in stored order sorts by. A load fills it in
    -- the order it inserts.
    stored_order bigint GENERATED BY DEFAULT AS IDENTITY,
    valid_from text NOT NULL,
    CONSTRAINT focuses_pkey PRIMARY KEY (focus_id),
    CONSTRAINT focuses_emphasis_check CHECK ((emphasis IS JSON)),
    CONSTRAINT focuses_until_check CHECK ((until ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'::text))
);

-- Each version of focuses's rows that an update or a delete replaced, closed at valid_to.
CREATE TABLE focuses_history (
    -- A UUIDv7 the service makes as the focus is set.
    focus_id text NOT NULL,
    -- Where attention goes until the last day, in the person's words.
    statement text NOT NULL,
    -- The last day the focus holds, as YYYY-MM-DD in the service's zone. It lapses the day after.
    until text NOT NULL,
    -- Each named pursuit's factor on its score, as a JSON object. A pursuit left out reads 1.
    emphasis text NOT NULL,
    -- The login that set it.
    set_by text NOT NULL,
    -- When it was set, ISO 8601 with an offset.
    set_at text NOT NULL,
    -- When a later set or `doit focus end` ended it. Null for a focus in force or lapsed.
    ended_at text,
    -- Why it ended: replaced where a later set ended it, or the reason given. Null while ended_at is.
    end_reason text,
    valid_from text NOT NULL,
    valid_to text NOT NULL,
    CONSTRAINT focuses_history_focus_id_valid_from_valid_to_key UNIQUE (focus_id, valid_from, valid_to),
    CONSTRAINT focuses_history_check CHECK ((valid_from <= valid_to)),
    CONSTRAINT focuses_history_emphasis_check CHECK ((emphasis IS JSON)),
    CONSTRAINT focuses_history_until_check CHECK ((until ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'::text))
);

-- Each forecast reading, keyed by its machine and the moment it was generated.
CREATE TABLE forecast_readings (
    machine text NOT NULL,
    generated text NOT NULL,
    generated_utc text NOT NULL,
    reading text NOT NULL,
    stored_at text NOT NULL,
    CONSTRAINT forecast_readings_pkey PRIMARY KEY (machine, generated),
    CONSTRAINT forecast_readings_reading_check CHECK ((reading IS JSON))
);

-- Each closed period of a goal: what it asked, what was done in it, and its review.
CREATE TABLE goal_periods (
    -- The goal the period belongs to.
    goal text NOT NULL,
    -- The period's first day, YYYY-MM-DD.
    starts_on text NOT NULL,
    -- The period's last day, YYYY-MM-DD.
    ends_on text NOT NULL,
    -- What the period asked, in the goal's unit: the amount in force when it closed.
    amount double precision NOT NULL,
    -- What was done in it, frozen by its review. Null while a late mark still counts, and null once frozen where an
    -- end found its measure unreadable, which note says.
    done double precision,
    -- When the close after its end wrote it, UTC.
    closed_at text NOT NULL,
    -- When its done froze, UTC. Null while it is read live.
    frozen_at text,
    -- pending until answered, then the answer; renewed_unreviewed where the next period closed first.
    review text NOT NULL,
    -- When it was answered or turned unreviewed, UTC.
    reviewed_at text,
    -- Words given with the answer, and why done stayed unread at an end. Null where neither was.
    note text,
    valid_from text NOT NULL,
    CONSTRAINT goal_periods_pkey PRIMARY KEY (goal, starts_on),
    CONSTRAINT goal_periods_ends_on_check CHECK ((ends_on ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'::text)),
    CONSTRAINT goal_periods_review_check CHECK ((review = ANY (ARRAY['pending'::text, 'renewed'::text, 'recalculated'::text, 'changed'::text, 'ended'::text, 'renewed_unreviewed'::text]))),
    CONSTRAINT goal_periods_starts_on_check CHECK ((starts_on ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'::text))
);

-- Each version of goal_periods' rows that an update or a delete replaced, closed at valid_to.
CREATE TABLE goal_periods_history (
    -- The goal the period belongs to.
    goal text NOT NULL,
    -- The period's first day, YYYY-MM-DD.
    starts_on text NOT NULL,
    -- The period's last day, YYYY-MM-DD.
    ends_on text NOT NULL,
    -- What the period asked, in the goal's unit: the amount in force when it closed.
    amount double precision NOT NULL,
    -- What was done in it, frozen by its review. Null while a late mark still counts, and null once frozen where an
    -- end found its measure unreadable, which note says.
    done double precision,
    -- When the close after its end wrote it, UTC.
    closed_at text NOT NULL,
    -- When its done froze, UTC. Null while it is read live.
    frozen_at text,
    -- pending until answered, then the answer; renewed_unreviewed where the next period closed first.
    review text NOT NULL,
    -- When it was answered or turned unreviewed, UTC.
    reviewed_at text,
    -- Words given with the answer, and why done stayed unread at an end. Null where neither was.
    note text,
    valid_from text NOT NULL,
    valid_to text NOT NULL,
    CONSTRAINT goal_periods_history_goal_starts_on_valid_from_valid_to_key UNIQUE (goal, starts_on, valid_from, valid_to),
    CONSTRAINT goal_periods_history_check CHECK ((valid_from <= valid_to)),
    CONSTRAINT goal_periods_history_ends_on_check CHECK ((ends_on ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'::text)),
    CONSTRAINT goal_periods_history_review_check CHECK ((review = ANY (ARRAY['pending'::text, 'renewed'::text, 'recalculated'::text, 'changed'::text, 'ended'::text, 'renewed_unreviewed'::text]))),
    CONSTRAINT goal_periods_history_starts_on_check CHECK ((starts_on ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'::text))
);

-- Each goal, its settings as doit.goals.checked writes them.
CREATE TABLE goals (
    -- The goal's name, such as read-the-shelf, which every verb and route names it by.
    name text NOT NULL,
    -- The goal's settings as doit.goals.checked writes them, as JSON.
    settings text NOT NULL,
    -- What the goal counts, one of doit.measures.MEASURES.
    measure text GENERATED ALWAYS AS (((settings)::jsonb ->> 'measure'::text)) STORED,
    -- What the measure counts of: a pursuit's name, a habit's id or a track. Null where it counts every one.
    measure_of text GENERATED ALWAYS AS (((settings)::jsonb ->> 'measure_of'::text)) STORED,
    -- The pursuit the goal paces. Null where it paces none.
    pursuit text GENERATED ALWAYS AS (((settings)::jsonb ->> 'pursuit'::text)) STORED,
    -- The unit the amount counts in: minutes, sittings, books, completions or items.
    unit text GENERATED ALWAYS AS (((settings)::jsonb ->> 'unit'::text)) STORED,
    -- How much each period asks, in the unit.
    amount double precision GENERATED ALWAYS AS (
CASE
    WHEN (jsonb_typeof(((settings)::jsonb -> 'amount'::text)) = 'number'::text) THEN (((settings)::jsonb ->> 'amount'::text))::double precision
    ELSE NULL::double precision
END) STORED,
    -- The period, such as 1w, 2w or 1mo.
    period text GENERATED ALWAYS AS (((settings)::jsonb ->> 'period'::text)) STORED,
    -- The first day of the first period, YYYY-MM-DD.
    starts_on text GENERATED ALWAYS AS (((settings)::jsonb ->> 'starts_on'::text)) STORED,
    -- The last day of the last period, YYYY-MM-DD. Null where the goal runs on.
    ends_on text GENERATED ALWAYS AS (((settings)::jsonb ->> 'ends_on'::text)) STORED,
    -- The count the goal means to reach by ends_on. Null where it states none.
    target double precision GENERATED ALWAYS AS (
CASE
    WHEN (jsonb_typeof(((settings)::jsonb -> 'target'::text)) = 'number'::text) THEN (((settings)::jsonb ->> 'target'::text))::double precision
    ELSE NULL::double precision
END) STORED,
    -- When `doit goals end` or a period's end answer ended it, UTC. Null while it holds.
    ended_at text,
    -- Why it ended. Null while ended_at is.
    end_reason text,
    -- The login that last set or ended it.
    set_by text NOT NULL,
    -- When it was last set or ended, UTC.
    set_at text NOT NULL,
    -- The order rows were first stored in, which a read listing them in stored order sorts by. A load fills it in
    -- the order it inserts.
    stored_order bigint GENERATED BY DEFAULT AS IDENTITY,
    valid_from text NOT NULL,
    CONSTRAINT goals_pkey PRIMARY KEY (name),
    CONSTRAINT goals_settings_check CHECK ((settings IS JSON))
);

-- Each version of goals's rows that an update or a delete replaced, closed at valid_to.
CREATE TABLE goals_history (
    -- The goal's name, such as read-the-shelf, which every verb and route names it by.
    name text NOT NULL,
    -- The goal's settings as doit.goals.checked writes them, as JSON.
    settings text NOT NULL,
    -- What the goal counts, one of doit.measures.MEASURES.
    measure text GENERATED ALWAYS AS (((settings)::jsonb ->> 'measure'::text)) STORED,
    -- What the measure counts of: a pursuit's name, a habit's id or a track. Null where it counts every one.
    measure_of text GENERATED ALWAYS AS (((settings)::jsonb ->> 'measure_of'::text)) STORED,
    -- The pursuit the goal paces. Null where it paces none.
    pursuit text GENERATED ALWAYS AS (((settings)::jsonb ->> 'pursuit'::text)) STORED,
    -- The unit the amount counts in: minutes, sittings, books, completions or items.
    unit text GENERATED ALWAYS AS (((settings)::jsonb ->> 'unit'::text)) STORED,
    -- How much each period asks, in the unit.
    amount double precision GENERATED ALWAYS AS (
CASE
    WHEN (jsonb_typeof(((settings)::jsonb -> 'amount'::text)) = 'number'::text) THEN (((settings)::jsonb ->> 'amount'::text))::double precision
    ELSE NULL::double precision
END) STORED,
    -- The period, such as 1w, 2w or 1mo.
    period text GENERATED ALWAYS AS (((settings)::jsonb ->> 'period'::text)) STORED,
    -- The first day of the first period, YYYY-MM-DD.
    starts_on text GENERATED ALWAYS AS (((settings)::jsonb ->> 'starts_on'::text)) STORED,
    -- The last day of the last period, YYYY-MM-DD. Null where the goal runs on.
    ends_on text GENERATED ALWAYS AS (((settings)::jsonb ->> 'ends_on'::text)) STORED,
    -- The count the goal means to reach by ends_on. Null where it states none.
    target double precision GENERATED ALWAYS AS (
CASE
    WHEN (jsonb_typeof(((settings)::jsonb -> 'target'::text)) = 'number'::text) THEN (((settings)::jsonb ->> 'target'::text))::double precision
    ELSE NULL::double precision
END) STORED,
    -- When `doit goals end` or a period's end answer ended it, UTC. Null while it holds.
    ended_at text,
    -- Why it ended. Null while ended_at is.
    end_reason text,
    -- The login that last set or ended it.
    set_by text NOT NULL,
    -- When it was last set or ended, UTC.
    set_at text NOT NULL,
    valid_from text NOT NULL,
    valid_to text NOT NULL,
    CONSTRAINT goals_history_name_valid_from_valid_to_key UNIQUE (name, valid_from, valid_to),
    CONSTRAINT goals_history_check CHECK ((valid_from <= valid_to)),
    CONSTRAINT goals_history_settings_check CHECK ((settings IS JSON))
);

-- What each desk's files added when they moved onto the service. Nothing writes it.
CREATE TABLE imports (
    id bigint GENERATED BY DEFAULT AS IDENTITY,
    imported_at text NOT NULL,
    imported_by text NOT NULL,
    summary text NOT NULL,
    CONSTRAINT imports_pkey PRIMARY KEY (id),
    CONSTRAINT imports_summary_check CHECK ((summary IS JSON))
);

-- Each journal entry: a done, a skip, a reset or a pace, keyed by its UUIDv7, with its day and minutes as
-- doit.journal reads them.
CREATE TABLE journal_events (
    id text NOT NULL,
    pursuit text NOT NULL,
    event text NOT NULL,
    occurred_at text NOT NULL,
    machine text NOT NULL,
    actor text,
    record text NOT NULL,
    recorded_by text NOT NULL,
    stored_at text NOT NULL,
    occurred_on text,
    minutes double precision,
    CONSTRAINT journal_events_pkey PRIMARY KEY (id),
    CONSTRAINT journal_events_event_check CHECK ((event = ANY (ARRAY['done'::text, 'skip'::text, 'reset'::text, 'pace'::text]))),
    CONSTRAINT journal_events_record_check CHECK ((record IS JSON))
);

-- Each pursuit's offers on each machine over its lifetime.
CREATE TABLE offer_counts (
    machine text NOT NULL,
    pursuit text NOT NULL,
    offered integer NOT NULL,
    CONSTRAINT offer_counts_pkey PRIMARY KEY (machine, pursuit),
    CONSTRAINT offer_counts_offered_check CHECK ((offered >= 0))
);

-- Each pursuit's offers on each machine on each day, which a report over a window reads.
CREATE TABLE offer_counts_by_day (
    day text NOT NULL,
    machine text NOT NULL,
    pursuit text NOT NULL,
    offered integer NOT NULL,
    CONSTRAINT offer_counts_by_day_pkey PRIMARY KEY (day, machine, pursuit),
    CONSTRAINT offer_counts_by_day_day_check CHECK ((day ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'::text)),
    CONSTRAINT offer_counts_by_day_offered_check CHECK ((offered > 0))
);

-- Each pile in the register, its settings as the JSON it was written as.
CREATE TABLE piles (
    -- The pile's name in the pursuits document's `piles:` block.
    name text NOT NULL,
    -- The pile as the document declares it, as JSON, so it reads back exactly as written.
    settings text NOT NULL,
    -- What working the pile down means, in a few words. Null where it declares none.
    description text GENERATED ALWAYS AS (((settings)::jsonb ->> 'description'::text)) STORED,
    -- The read the service makes of the app holding the rows: fleet-inbox or ingestion-review.
    adapter text GENERATED ALWAYS AS (((settings)::jsonb ->> 'adapter'::text)) STORED,
    -- How many rows may wait before the pile is owed, the document's `limit`.
    waiting_limit numeric GENERATED ALWAYS AS (
CASE
    WHEN (jsonb_typeof(((settings)::jsonb -> 'limit'::text)) = 'number'::text) THEN (((settings)::jsonb ->> 'limit'::text))::numeric
    ELSE NULL::numeric
END) STORED,
    -- What falling behind on it costs against the other rows. Null where it declares none, which reads 1.
    delay_cost numeric GENERATED ALWAYS AS (
CASE
    WHEN (jsonb_typeof(((settings)::jsonb -> 'delay_cost'::text)) = 'number'::text) THEN (((settings)::jsonb ->> 'delay_cost'::text))::numeric
    ELSE NULL::numeric
END) STORED,
    -- What to run to work the pile down, shown on its row. Null where it declares none.
    command text GENERATED ALWAYS AS (((settings)::jsonb ->> 'command'::text)) STORED,
    edited_by text,
    position integer,
    -- The order rows were first stored in, which a read listing them in stored order sorts by. A load fills it in
    -- the order it inserts.
    stored_order bigint GENERATED BY DEFAULT AS IDENTITY,
    valid_from text NOT NULL,
    CONSTRAINT piles_pkey PRIMARY KEY (name),
    CONSTRAINT piles_settings_check CHECK ((settings IS JSON))
);

-- Each version of piles's rows that an update or a delete replaced, closed at valid_to.
CREATE TABLE piles_history (
    -- The pile's name in the pursuits document's `piles:` block.
    name text NOT NULL,
    -- The pile as the document declares it, as JSON, so it reads back exactly as written.
    settings text NOT NULL,
    -- What working the pile down means, in a few words. Null where it declares none.
    description text GENERATED ALWAYS AS (((settings)::jsonb ->> 'description'::text)) STORED,
    -- The read the service makes of the app holding the rows: fleet-inbox or ingestion-review.
    adapter text GENERATED ALWAYS AS (((settings)::jsonb ->> 'adapter'::text)) STORED,
    -- How many rows may wait before the pile is owed, the document's `limit`.
    waiting_limit numeric GENERATED ALWAYS AS (
CASE
    WHEN (jsonb_typeof(((settings)::jsonb -> 'limit'::text)) = 'number'::text) THEN (((settings)::jsonb ->> 'limit'::text))::numeric
    ELSE NULL::numeric
END) STORED,
    -- What falling behind on it costs against the other rows. Null where it declares none, which reads 1.
    delay_cost numeric GENERATED ALWAYS AS (
CASE
    WHEN (jsonb_typeof(((settings)::jsonb -> 'delay_cost'::text)) = 'number'::text) THEN (((settings)::jsonb ->> 'delay_cost'::text))::numeric
    ELSE NULL::numeric
END) STORED,
    -- What to run to work the pile down, shown on its row. Null where it declares none.
    command text GENERATED ALWAYS AS (((settings)::jsonb ->> 'command'::text)) STORED,
    edited_by text,
    valid_from text NOT NULL,
    valid_to text NOT NULL,
    CONSTRAINT piles_history_name_valid_from_valid_to_key UNIQUE (name, valid_from, valid_to),
    CONSTRAINT piles_history_check CHECK ((valid_from <= valid_to)),
    CONSTRAINT piles_history_settings_check CHECK ((settings IS JSON))
);

-- Each cycle in the register, its settings as the JSON it was written as.
CREATE TABLE pursuit_cycles (
    name text NOT NULL,
    settings text NOT NULL,
    until text GENERATED ALWAYS AS (((settings)::jsonb ->> 'until'::text)) STORED,
    edited_by text,
    position integer,
    -- The order rows were first stored in, which a read listing them in stored order sorts by. A load fills it in
    -- the order it inserts.
    stored_order bigint GENERATED BY DEFAULT AS IDENTITY,
    valid_from text NOT NULL,
    CONSTRAINT pursuit_cycles_pkey PRIMARY KEY (name),
    CONSTRAINT pursuit_cycles_settings_check CHECK ((settings IS JSON))
);

-- Each version of pursuit_cycles's rows that an update or a delete replaced, closed at valid_to.
CREATE TABLE pursuit_cycles_history (
    name text NOT NULL,
    settings text NOT NULL,
    until text GENERATED ALWAYS AS (((settings)::jsonb ->> 'until'::text)) STORED,
    edited_by text,
    valid_from text NOT NULL,
    valid_to text NOT NULL,
    CONSTRAINT pursuit_cycles_history_name_valid_from_valid_to_key UNIQUE (name, valid_from, valid_to),
    CONSTRAINT pursuit_cycles_history_check CHECK ((valid_from <= valid_to)),
    CONSTRAINT pursuit_cycles_history_settings_check CHECK ((settings IS JSON))
);

-- Each pursuit in the register, its settings as the JSON it was written as.
CREATE TABLE pursuits (
    name text NOT NULL,
    settings text NOT NULL,
    description text GENERATED ALWAYS AS (((settings)::jsonb ->> 'description'::text)) STORED,
    cadence text GENERATED ALWAYS AS (((settings)::jsonb ->> 'cadence'::text)) STORED,
    weekly_minutes numeric GENERATED ALWAYS AS (
CASE
    WHEN (jsonb_typeof(((settings)::jsonb -> 'weekly_minutes'::text)) = 'number'::text) THEN (((settings)::jsonb ->> 'weekly_minutes'::text))::numeric
    ELSE NULL::numeric
END) STORED,
    until text GENERATED ALWAYS AS (((settings)::jsonb ->> 'until'::text)) STORED,
    paused boolean GENERATED ALWAYS AS (
CASE
    WHEN (jsonb_typeof(((settings)::jsonb -> 'paused'::text)) = 'boolean'::text) THEN (((settings)::jsonb ->> 'paused'::text))::boolean
    ELSE NULL::boolean
END) STORED,
    delay_cost numeric GENERATED ALWAYS AS (
CASE
    WHEN (jsonb_typeof(((settings)::jsonb -> 'delay_cost'::text)) = 'number'::text) THEN (((settings)::jsonb ->> 'delay_cost'::text))::numeric
    ELSE NULL::numeric
END) STORED,
    edited_by text,
    position integer,
    -- The order rows were first stored in, which a read listing them in stored order sorts by. A load fills it in
    -- the order it inserts.
    stored_order bigint GENERATED BY DEFAULT AS IDENTITY,
    valid_from text NOT NULL,
    CONSTRAINT pursuits_pkey PRIMARY KEY (name),
    CONSTRAINT pursuits_settings_check CHECK ((settings IS JSON))
);

-- Each version of pursuits's rows that an update or a delete replaced, closed at valid_to.
CREATE TABLE pursuits_history (
    name text NOT NULL,
    settings text NOT NULL,
    description text GENERATED ALWAYS AS (((settings)::jsonb ->> 'description'::text)) STORED,
    cadence text GENERATED ALWAYS AS (((settings)::jsonb ->> 'cadence'::text)) STORED,
    weekly_minutes numeric GENERATED ALWAYS AS (
CASE
    WHEN (jsonb_typeof(((settings)::jsonb -> 'weekly_minutes'::text)) = 'number'::text) THEN (((settings)::jsonb ->> 'weekly_minutes'::text))::numeric
    ELSE NULL::numeric
END) STORED,
    until text GENERATED ALWAYS AS (((settings)::jsonb ->> 'until'::text)) STORED,
    paused boolean GENERATED ALWAYS AS (
CASE
    WHEN (jsonb_typeof(((settings)::jsonb -> 'paused'::text)) = 'boolean'::text) THEN (((settings)::jsonb ->> 'paused'::text))::boolean
    ELSE NULL::boolean
END) STORED,
    delay_cost numeric GENERATED ALWAYS AS (
CASE
    WHEN (jsonb_typeof(((settings)::jsonb -> 'delay_cost'::text)) = 'number'::text) THEN (((settings)::jsonb ->> 'delay_cost'::text))::numeric
    ELSE NULL::numeric
END) STORED,
    edited_by text,
    valid_from text NOT NULL,
    valid_to text NOT NULL,
    CONSTRAINT pursuits_history_name_valid_from_valid_to_key UNIQUE (name, valid_from, valid_to),
    CONSTRAINT pursuits_history_check CHECK ((valid_from <= valid_to)),
    CONSTRAINT pursuits_history_settings_check CHECK ((settings IS JSON))
);

-- Each pursuits text the records rendered after a write of them.
CREATE TABLE pursuits_text_versions (
    id bigint GENERATED BY DEFAULT AS IDENTITY,
    text text NOT NULL,
    edited_by text NOT NULL,
    valid_from text NOT NULL,
    CONSTRAINT pursuits_text_versions_pkey PRIMARY KEY (id)
);

-- Each day a review entry was done. A take-back deletes the row, and review_completions_history keeps it.
CREATE TABLE review_completions (
    entry text NOT NULL,
    done_on text NOT NULL,
    recorded_by text NOT NULL,
    stored_at text NOT NULL,
    id bigint GENERATED BY DEFAULT AS IDENTITY,
    valid_from text GENERATED ALWAYS AS (stored_at) STORED,
    CONSTRAINT review_completions_pkey PRIMARY KEY (id),
    CONSTRAINT review_completions_entry_done_on_key UNIQUE (entry, done_on),
    CONSTRAINT review_completions_done_on_check CHECK ((done_on ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'::text))
);

-- Each version of review_completions's rows that an update or a delete replaced, closed at valid_to.
CREATE TABLE review_completions_history (
    entry text NOT NULL,
    done_on text NOT NULL,
    recorded_by text NOT NULL,
    stored_at text NOT NULL,
    valid_from text NOT NULL,
    valid_to text NOT NULL,
    CONSTRAINT review_completions_history_entry_valid_from_valid_to_key UNIQUE (entry, valid_from, valid_to),
    CONSTRAINT review_completions_history_check CHECK ((valid_from <= valid_to)),
    CONSTRAINT review_completions_history_done_on_check CHECK ((done_on ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'::text))
);

-- Each entry of the review register's items and practice blocks.
CREATE TABLE review_entries (
    id text NOT NULL,
    block text NOT NULL,
    description text,
    cadence text,
    command text,
    show text,
    valid_from text NOT NULL,
    CONSTRAINT review_entries_pkey PRIMARY KEY (id),
    CONSTRAINT review_entries_block_check CHECK ((block = ANY (ARRAY['items'::text, 'practice'::text])))
);

-- Each version of review_entries's rows that an update or a delete replaced, closed at valid_to.
CREATE TABLE review_entries_history (
    id text NOT NULL,
    block text NOT NULL,
    description text,
    cadence text,
    command text,
    show text,
    valid_from text NOT NULL,
    valid_to text NOT NULL,
    CONSTRAINT review_entries_history_id_valid_from_valid_to_key UNIQUE (id, valid_from, valid_to),
    CONSTRAINT review_entries_history_block_check CHECK ((block = ANY (ARRAY['items'::text, 'practice'::text]))),
    CONSTRAINT review_entries_history_check CHECK ((valid_from <= valid_to))
);

-- Each saved scenario, its text as typed. A delete sets deleted_at, so scenarios_history keeps every version.
CREATE TABLE scenarios (
    -- The scenario's name, such as shelf-in-five-years, which every verb and route names it by.
    name text NOT NULL,
    -- The scenario as it was typed, comments included: its note, the week's hours and taken rows, and its goals, as
    -- YAML.
    text text NOT NULL,
    -- The login that last saved or deleted it.
    edited_by text NOT NULL,
    -- When `doit scenarios delete` took it off the list, UTC. Null while it is listed.
    deleted_at text,
    -- The order rows were first stored in, which a read listing them in stored order sorts by. A load fills it in
    -- the order it inserts.
    stored_order bigint GENERATED BY DEFAULT AS IDENTITY,
    valid_from text NOT NULL,
    CONSTRAINT scenarios_pkey PRIMARY KEY (name)
);

-- Each version of scenarios's rows that an update or a delete replaced, closed at valid_to.
CREATE TABLE scenarios_history (
    -- The scenario's name, such as shelf-in-five-years, which every verb and route names it by.
    name text NOT NULL,
    -- The scenario as it was typed, comments included: its note, the week's hours and taken rows, and its goals, as
    -- YAML.
    text text NOT NULL,
    -- The login that last saved or deleted it.
    edited_by text NOT NULL,
    -- When `doit scenarios delete` took it off the list, UTC. Null while it is listed.
    deleted_at text,
    valid_from text NOT NULL,
    valid_to text NOT NULL,
    CONSTRAINT scenarios_history_name_valid_from_valid_to_key UNIQUE (name, valid_from, valid_to),
    CONSTRAINT scenarios_history_check CHECK ((valid_from <= valid_to))
);

-- Each source and completions read that the sources document declares.
CREATE TABLE sources (
    id text NOT NULL,
    block text NOT NULL,
    adapter text,
    command text,
    timeout double precision,
    lanes text,
    valid_from text NOT NULL,
    CONSTRAINT sources_pkey PRIMARY KEY (id),
    CONSTRAINT sources_block_check CHECK ((block = ANY (ARRAY['sources'::text, 'completions'::text]))),
    CONSTRAINT sources_command_check CHECK (((command IS NULL) OR (command IS JSON))),
    CONSTRAINT sources_lanes_check CHECK (((lanes IS NULL) OR (lanes IS JSON)))
);

-- Each version of sources's rows that an update or a delete replaced, closed at valid_to.
CREATE TABLE sources_history (
    id text NOT NULL,
    block text NOT NULL,
    adapter text,
    command text,
    timeout double precision,
    lanes text,
    valid_from text NOT NULL,
    valid_to text NOT NULL,
    CONSTRAINT sources_history_id_valid_from_valid_to_key UNIQUE (id, valid_from, valid_to),
    CONSTRAINT sources_history_block_check CHECK ((block = ANY (ARRAY['sources'::text, 'completions'::text]))),
    CONSTRAINT sources_history_check CHECK ((valid_from <= valid_to)),
    CONSTRAINT sources_history_command_check CHECK (((command IS NULL) OR (command IS JSON))),
    CONSTRAINT sources_history_lanes_check CHECK (((lanes IS NULL) OR (lanes IS JSON)))
);

-- The week the person tracks: its hours, the hours that carry no goal, the habits counted inside a pursuit, and
-- the forecast's day.
CREATE TABLE tracked_week (
    -- The store holds one tracked week.
    singleton integer NOT NULL,
    -- Every hour a week the person tracks. Null where none is stated.
    hours double precision,
    -- The hours a week that carry no goal, by name, as a JSON object such as {"job": 10}.
    taken text NOT NULL,
    -- Each life habit counted inside a pursuit, by the habit's id, as a JSON object such as {"7": "exercise"}.
    habits_inside text NOT NULL,
    -- The minutes a day the forecast takes as free. Null reads doit.forecast.DEFAULT_BUDGET_MINUTES.
    budget_minutes integer,
    -- The login that set it.
    edited_by text NOT NULL,
    valid_from text NOT NULL,
    CONSTRAINT tracked_week_pkey PRIMARY KEY (singleton),
    CONSTRAINT tracked_week_budget_minutes_check CHECK (((budget_minutes IS NULL) OR (budget_minutes > 0))),
    CONSTRAINT tracked_week_habits_inside_check CHECK ((habits_inside IS JSON)),
    CONSTRAINT tracked_week_hours_check CHECK (((hours IS NULL) OR (hours > (0)::double precision))),
    CONSTRAINT tracked_week_singleton_check CHECK ((singleton = 1)),
    CONSTRAINT tracked_week_taken_check CHECK ((taken IS JSON))
);

-- Each version of tracked_week's rows that an update or a delete replaced, closed at valid_to.
CREATE TABLE tracked_week_history (
    -- The store holds one tracked week.
    singleton integer NOT NULL,
    -- Every hour a week the person tracks. Null where none is stated.
    hours double precision,
    -- The hours a week that carry no goal, by name, as a JSON object such as {"job": 10}.
    taken text NOT NULL,
    -- Each life habit counted inside a pursuit, by the habit's id, as a JSON object such as {"7": "exercise"}.
    habits_inside text NOT NULL,
    -- The minutes a day the forecast takes as free. Null reads doit.forecast.DEFAULT_BUDGET_MINUTES.
    budget_minutes integer,
    -- The login that set it.
    edited_by text NOT NULL,
    valid_from text NOT NULL,
    valid_to text NOT NULL,
    CONSTRAINT tracked_week_history_singleton_valid_from_valid_to_key UNIQUE (singleton, valid_from, valid_to),
    CONSTRAINT tracked_week_history_budget_minutes_check CHECK (((budget_minutes IS NULL) OR (budget_minutes > 0))),
    CONSTRAINT tracked_week_history_check CHECK ((valid_from <= valid_to)),
    CONSTRAINT tracked_week_history_habits_inside_check CHECK ((habits_inside IS JSON)),
    CONSTRAINT tracked_week_history_hours_check CHECK (((hours IS NULL) OR (hours > (0)::double precision))),
    CONSTRAINT tracked_week_history_singleton_check CHECK ((singleton = 1)),
    CONSTRAINT tracked_week_history_taken_check CHECK ((taken IS JSON))
);

-- Each change to a shipped table, waiting for the relay to ship it as a doit.resource_changed record.
CREATE TABLE warehouse_outbox (
    seq bigint GENERATED BY DEFAULT AS IDENTITY,
    event_id text NOT NULL,
    table_name text NOT NULL,
    record_key text NOT NULL,
    operation text NOT NULL,
    row text NOT NULL,
    actor text,
    changed_at text NOT NULL,
    CONSTRAINT warehouse_outbox_pkey PRIMARY KEY (seq),
    CONSTRAINT warehouse_outbox_event_id_key UNIQUE (event_id),
    CONSTRAINT warehouse_outbox_operation_check CHECK ((operation = ANY (ARRAY['snapshot'::text, 'insert'::text, 'update'::text, 'delete'::text]))),
    CONSTRAINT warehouse_outbox_record_key_check CHECK ((record_key IS JSON)),
    CONSTRAINT warehouse_outbox_row_check CHECK (("row" IS JSON))
);

-- Each table whose changes ship to the warehouse, as every migrate run writes it from store.NOT_SHIPPED,
-- store.RECORD_KEYS and the catalog.
CREATE TABLE warehouse_shipped_tables (
    table_name text NOT NULL,
    -- The columns whose values key each shipped row, in order.
    record_key text[] NOT NULL,
    -- The columns a shipped row leaves out: each generated one, and stored_order.
    left_out text[] NOT NULL,
    CONSTRAINT warehouse_shipped_tables_pkey PRIMARY KEY (table_name),
    CONSTRAINT warehouse_shipped_tables_record_key_check CHECK ((cardinality(record_key) > 0))
);

CREATE INDEX browser_login_attempts_expires_at ON public.browser_login_attempts USING btree (expires_at);
CREATE INDEX browser_sessions_expires_at ON public.browser_sessions USING btree (expires_at);
CREATE INDEX desk_nudge_answers_history_by_key ON public.desk_nudge_answers_history USING btree (nudge_id, valid_from);
CREATE INDEX documents_history_by_key ON public.documents_history USING btree (name, valid_from);
CREATE INDEX draws_by_time ON public.draws USING btree (created_utc);
CREATE INDEX focuses_by_set_at ON public.focuses USING btree (set_at);
CREATE INDEX focuses_history_by_key ON public.focuses_history USING btree (focus_id, valid_from);
CREATE INDEX forecast_readings_by_time ON public.forecast_readings USING btree (generated_utc);
CREATE INDEX goal_periods_history_by_key ON public.goal_periods_history USING btree (goal, starts_on, valid_from);
CREATE INDEX goals_history_by_key ON public.goals_history USING btree (name, valid_from);
CREATE INDEX journal_events_by_pursuit ON public.journal_events USING btree (pursuit, occurred_at);
CREATE INDEX journal_events_by_time ON public.journal_events USING btree (occurred_at);
CREATE INDEX piles_history_by_key ON public.piles_history USING btree (name, valid_from);
CREATE INDEX pursuit_cycles_history_by_key ON public.pursuit_cycles_history USING btree (name, valid_from);
CREATE INDEX pursuits_history_by_key ON public.pursuits_history USING btree (name, valid_from);
CREATE INDEX review_completions_history_by_key ON public.review_completions_history USING btree (entry, valid_from);
CREATE INDEX review_entries_history_by_key ON public.review_entries_history USING btree (id, valid_from);
CREATE INDEX scenarios_history_by_key ON public.scenarios_history USING btree (name, valid_from);
CREATE INDEX sources_history_by_key ON public.sources_history USING btree (id, valid_from);
CREATE INDEX tracked_week_history_by_key ON public.tracked_week_history USING btree (singleton, valid_from);

CREATE OR REPLACE FUNCTION public.desk_nudge_answers_keeps_what_a_delete_removed()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO desk_nudge_answers_history (nudge_id, answer, fired_at, answered_at, machine, recorded_by, stored_at, valid_from, valid_to) VALUES (OLD.nudge_id, OLD.answer, OLD.fired_at, OLD.answered_at, OLD.machine, OLD.recorded_by, OLD.stored_at, OLD.valid_from, to_char(statement_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'));
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.desk_nudge_answers_keeps_what_an_update_replaced()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO desk_nudge_answers_history (nudge_id, answer, fired_at, answered_at, machine, recorded_by, stored_at, valid_from, valid_to) VALUES (OLD.nudge_id, OLD.answer, OLD.fired_at, OLD.answered_at, OLD.machine, OLD.recorded_by, OLD.stored_at, OLD.valid_from, NEW.valid_from);
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.documents_keeps_what_a_delete_removed()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO documents_history (name, text, edited_by, valid_from, valid_to) VALUES (OLD.name, OLD.text, OLD.edited_by, OLD.valid_from, to_char(statement_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'));
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.documents_keeps_what_an_update_replaced()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO documents_history (name, text, edited_by, valid_from, valid_to) VALUES (OLD.name, OLD.text, OLD.edited_by, OLD.valid_from, NEW.valid_from);
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.focuses_keeps_what_a_delete_removed()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO focuses_history (focus_id, statement, until, emphasis, set_by, set_at, ended_at, end_reason, valid_from, valid_to) VALUES (OLD.focus_id, OLD.statement, OLD.until, OLD.emphasis, OLD.set_by, OLD.set_at, OLD.ended_at, OLD.end_reason, OLD.valid_from, to_char(statement_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'));
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.focuses_keeps_what_an_update_replaced()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO focuses_history (focus_id, statement, until, emphasis, set_by, set_at, ended_at, end_reason, valid_from, valid_to) VALUES (OLD.focus_id, OLD.statement, OLD.until, OLD.emphasis, OLD.set_by, OLD.set_at, OLD.ended_at, OLD.end_reason, OLD.valid_from, NEW.valid_from);
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.goal_periods_keeps_what_a_delete_removed()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO goal_periods_history (goal, starts_on, ends_on, amount, done, closed_at, frozen_at, review, reviewed_at, note, valid_from, valid_to) VALUES (OLD.goal, OLD.starts_on, OLD.ends_on, OLD.amount, OLD.done, OLD.closed_at, OLD.frozen_at, OLD.review, OLD.reviewed_at, OLD.note, OLD.valid_from, to_char(statement_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'));
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.goal_periods_keeps_what_an_update_replaced()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO goal_periods_history (goal, starts_on, ends_on, amount, done, closed_at, frozen_at, review, reviewed_at, note, valid_from, valid_to) VALUES (OLD.goal, OLD.starts_on, OLD.ends_on, OLD.amount, OLD.done, OLD.closed_at, OLD.frozen_at, OLD.review, OLD.reviewed_at, OLD.note, OLD.valid_from, NEW.valid_from);
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.goals_keeps_what_a_delete_removed()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO goals_history (name, settings, ended_at, end_reason, set_by, set_at, valid_from, valid_to) VALUES (OLD.name, OLD.settings, OLD.ended_at, OLD.end_reason, OLD.set_by, OLD.set_at, OLD.valid_from, to_char(statement_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'));
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.goals_keeps_what_an_update_replaced()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO goals_history (name, settings, ended_at, end_reason, set_by, set_at, valid_from, valid_to) VALUES (OLD.name, OLD.settings, OLD.ended_at, OLD.end_reason, OLD.set_by, OLD.set_at, OLD.valid_from, NEW.valid_from);
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.piles_keeps_what_a_delete_removed()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO piles_history (name, settings, edited_by, valid_from, valid_to) VALUES (OLD.name, OLD.settings, OLD.edited_by, OLD.valid_from, to_char(statement_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'));
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.piles_keeps_what_an_update_replaced()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO piles_history (name, settings, edited_by, valid_from, valid_to) VALUES (OLD.name, OLD.settings, OLD.edited_by, OLD.valid_from, NEW.valid_from);
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.pursuit_cycles_keeps_what_a_delete_removed()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO pursuit_cycles_history (name, settings, edited_by, valid_from, valid_to) VALUES (OLD.name, OLD.settings, OLD.edited_by, OLD.valid_from, to_char(statement_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'));
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.pursuit_cycles_keeps_what_an_update_replaced()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO pursuit_cycles_history (name, settings, edited_by, valid_from, valid_to) VALUES (OLD.name, OLD.settings, OLD.edited_by, OLD.valid_from, NEW.valid_from);
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.pursuits_keeps_what_a_delete_removed()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO pursuits_history (name, settings, edited_by, valid_from, valid_to) VALUES (OLD.name, OLD.settings, OLD.edited_by, OLD.valid_from, to_char(statement_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'));
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.pursuits_keeps_what_an_update_replaced()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO pursuits_history (name, settings, edited_by, valid_from, valid_to) VALUES (OLD.name, OLD.settings, OLD.edited_by, OLD.valid_from, NEW.valid_from);
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.review_completions_keeps_what_a_delete_removed()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO review_completions_history (entry, done_on, recorded_by, stored_at, valid_from, valid_to) VALUES (OLD.entry, OLD.done_on, OLD.recorded_by, OLD.stored_at, OLD.valid_from, to_char(statement_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'));
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.review_completions_keeps_what_an_update_replaced()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO review_completions_history (entry, done_on, recorded_by, stored_at, valid_from, valid_to) VALUES (OLD.entry, OLD.done_on, OLD.recorded_by, OLD.stored_at, OLD.valid_from, NEW.valid_from);
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.review_entries_keeps_what_a_delete_removed()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO review_entries_history (id, block, description, cadence, command, show, valid_from, valid_to) VALUES (OLD.id, OLD.block, OLD.description, OLD.cadence, OLD.command, OLD.show, OLD.valid_from, to_char(statement_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'));
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.review_entries_keeps_what_an_update_replaced()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO review_entries_history (id, block, description, cadence, command, show, valid_from, valid_to) VALUES (OLD.id, OLD.block, OLD.description, OLD.cadence, OLD.command, OLD.show, OLD.valid_from, NEW.valid_from);
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.scenarios_keeps_what_a_delete_removed()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO scenarios_history (name, text, edited_by, deleted_at, valid_from, valid_to) VALUES (OLD.name, OLD.text, OLD.edited_by, OLD.deleted_at, OLD.valid_from, to_char(statement_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'));
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.scenarios_keeps_what_an_update_replaced()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO scenarios_history (name, text, edited_by, deleted_at, valid_from, valid_to) VALUES (OLD.name, OLD.text, OLD.edited_by, OLD.deleted_at, OLD.valid_from, NEW.valid_from);
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.ship_change()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    IF TG_OP = 'DELETE' THEN
        PERFORM ship_row(TG_TABLE_NAME, to_jsonb(OLD), 'delete');
    ELSE
        PERFORM ship_row(TG_TABLE_NAME, to_jsonb(NEW), lower(TG_OP));
    END IF;
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.ship_row(shipped_table text, image jsonb, operation text)
 RETURNS void
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE
    declared warehouse_shipped_tables;
    record_key jsonb := '[]';
    key_column text;
BEGIN
    SELECT * INTO declared FROM warehouse_shipped_tables WHERE table_name = shipped_table;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'table % has no row in warehouse_shipped_tables, so its change cannot ship', shipped_table;
    END IF;
    FOREACH key_column IN ARRAY declared.record_key LOOP
        record_key := record_key || jsonb_build_array(image -> key_column);
    END LOOP;
    INSERT INTO warehouse_outbox (event_id, table_name, record_key, operation, "row", actor, changed_at)
    VALUES (
        replace(gen_random_uuid()::text, '-', ''),
        shipped_table,
        record_key::text,
        operation,
        (image - declared.left_out)::text,
        coalesce(image ->> 'recorded_by', image ->> 'edited_by', image ->> 'set_by'),
        to_char(statement_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')
    );
END
$function$;

CREATE OR REPLACE FUNCTION public.ship_snapshot(shipped_table text)
 RETURNS void
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE
    image jsonb;
BEGIN
    FOR image IN EXECUTE format('SELECT to_jsonb(t) FROM %I t', shipped_table) LOOP
        PERFORM ship_row(shipped_table, image, 'snapshot');
    END LOOP;
END
$function$;

CREATE OR REPLACE FUNCTION public.sources_keeps_what_a_delete_removed()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO sources_history (id, block, adapter, command, timeout, lanes, valid_from, valid_to) VALUES (OLD.id, OLD.block, OLD.adapter, OLD.command, OLD.timeout, OLD.lanes, OLD.valid_from, to_char(statement_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'));
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.sources_keeps_what_an_update_replaced()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO sources_history (id, block, adapter, command, timeout, lanes, valid_from, valid_to) VALUES (OLD.id, OLD.block, OLD.adapter, OLD.command, OLD.timeout, OLD.lanes, OLD.valid_from, NEW.valid_from);
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.tracked_week_keeps_what_a_delete_removed()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO tracked_week_history (singleton, hours, taken, habits_inside, budget_minutes, edited_by, valid_from, valid_to) VALUES (OLD.singleton, OLD.hours, OLD.taken, OLD.habits_inside, OLD.budget_minutes, OLD.edited_by, OLD.valid_from, to_char(statement_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'));
    RETURN NULL;
END
$function$;

CREATE OR REPLACE FUNCTION public.tracked_week_keeps_what_an_update_replaced()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN
    INSERT INTO tracked_week_history (singleton, hours, taken, habits_inside, budget_minutes, edited_by, valid_from, valid_to) VALUES (OLD.singleton, OLD.hours, OLD.taken, OLD.habits_inside, OLD.budget_minutes, OLD.edited_by, OLD.valid_from, NEW.valid_from);
    RETURN NULL;
END
$function$;

CREATE TRIGGER desk_nudge_answers_keeps_what_a_delete_removed AFTER DELETE ON public.desk_nudge_answers FOR EACH ROW EXECUTE FUNCTION desk_nudge_answers_keeps_what_a_delete_removed();

CREATE TRIGGER desk_nudge_answers_keeps_what_an_update_replaced AFTER UPDATE ON public.desk_nudge_answers FOR EACH ROW EXECUTE FUNCTION desk_nudge_answers_keeps_what_an_update_replaced();

CREATE TRIGGER desk_nudge_answers_ships_each_change AFTER INSERT OR DELETE OR UPDATE ON public.desk_nudge_answers FOR EACH ROW EXECUTE FUNCTION ship_change();

CREATE TRIGGER documents_keeps_what_a_delete_removed AFTER DELETE ON public.documents FOR EACH ROW EXECUTE FUNCTION documents_keeps_what_a_delete_removed();

CREATE TRIGGER documents_keeps_what_an_update_replaced AFTER UPDATE ON public.documents FOR EACH ROW EXECUTE FUNCTION documents_keeps_what_an_update_replaced();

CREATE TRIGGER documents_ships_each_change AFTER INSERT OR DELETE OR UPDATE ON public.documents FOR EACH ROW EXECUTE FUNCTION ship_change();

CREATE TRIGGER focuses_keeps_what_a_delete_removed AFTER DELETE ON public.focuses FOR EACH ROW EXECUTE FUNCTION focuses_keeps_what_a_delete_removed();

CREATE TRIGGER focuses_keeps_what_an_update_replaced AFTER UPDATE ON public.focuses FOR EACH ROW EXECUTE FUNCTION focuses_keeps_what_an_update_replaced();

CREATE TRIGGER focuses_ships_each_change AFTER INSERT OR DELETE OR UPDATE ON public.focuses FOR EACH ROW EXECUTE FUNCTION ship_change();

CREATE TRIGGER forecast_readings_ships_each_change AFTER INSERT OR DELETE OR UPDATE ON public.forecast_readings FOR EACH ROW EXECUTE FUNCTION ship_change();

CREATE TRIGGER goal_periods_keeps_what_a_delete_removed AFTER DELETE ON public.goal_periods FOR EACH ROW EXECUTE FUNCTION goal_periods_keeps_what_a_delete_removed();

CREATE TRIGGER goal_periods_keeps_what_an_update_replaced AFTER UPDATE ON public.goal_periods FOR EACH ROW EXECUTE FUNCTION goal_periods_keeps_what_an_update_replaced();

CREATE TRIGGER goal_periods_ships_each_change AFTER INSERT OR DELETE OR UPDATE ON public.goal_periods FOR EACH ROW EXECUTE FUNCTION ship_change();

CREATE TRIGGER goals_keeps_what_a_delete_removed AFTER DELETE ON public.goals FOR EACH ROW EXECUTE FUNCTION goals_keeps_what_a_delete_removed();

CREATE TRIGGER goals_keeps_what_an_update_replaced AFTER UPDATE ON public.goals FOR EACH ROW EXECUTE FUNCTION goals_keeps_what_an_update_replaced();

CREATE TRIGGER goals_ships_each_change AFTER INSERT OR DELETE OR UPDATE ON public.goals FOR EACH ROW EXECUTE FUNCTION ship_change();

CREATE TRIGGER journal_events_ships_each_change AFTER INSERT OR DELETE OR UPDATE ON public.journal_events FOR EACH ROW EXECUTE FUNCTION ship_change();

CREATE TRIGGER offer_counts_by_day_ships_each_change AFTER INSERT OR DELETE OR UPDATE ON public.offer_counts_by_day FOR EACH ROW EXECUTE FUNCTION ship_change();

CREATE TRIGGER piles_keeps_what_a_delete_removed AFTER DELETE ON public.piles FOR EACH ROW EXECUTE FUNCTION piles_keeps_what_a_delete_removed();

CREATE TRIGGER piles_keeps_what_an_update_replaced AFTER UPDATE OF settings, edited_by ON public.piles FOR EACH ROW EXECUTE FUNCTION piles_keeps_what_an_update_replaced();

CREATE TRIGGER piles_ships_each_change AFTER INSERT OR DELETE OR UPDATE ON public.piles FOR EACH ROW EXECUTE FUNCTION ship_change();

CREATE TRIGGER pursuit_cycles_keeps_what_a_delete_removed AFTER DELETE ON public.pursuit_cycles FOR EACH ROW EXECUTE FUNCTION pursuit_cycles_keeps_what_a_delete_removed();

CREATE TRIGGER pursuit_cycles_keeps_what_an_update_replaced AFTER UPDATE OF settings, edited_by ON public.pursuit_cycles FOR EACH ROW EXECUTE FUNCTION pursuit_cycles_keeps_what_an_update_replaced();

CREATE TRIGGER pursuit_cycles_ships_each_change AFTER INSERT OR DELETE OR UPDATE ON public.pursuit_cycles FOR EACH ROW EXECUTE FUNCTION ship_change();

CREATE TRIGGER pursuits_keeps_what_a_delete_removed AFTER DELETE ON public.pursuits FOR EACH ROW EXECUTE FUNCTION pursuits_keeps_what_a_delete_removed();

CREATE TRIGGER pursuits_keeps_what_an_update_replaced AFTER UPDATE OF settings, edited_by ON public.pursuits FOR EACH ROW EXECUTE FUNCTION pursuits_keeps_what_an_update_replaced();

CREATE TRIGGER pursuits_ships_each_change AFTER INSERT OR DELETE OR UPDATE ON public.pursuits FOR EACH ROW EXECUTE FUNCTION ship_change();

CREATE TRIGGER review_completions_keeps_what_a_delete_removed AFTER DELETE ON public.review_completions FOR EACH ROW EXECUTE FUNCTION review_completions_keeps_what_a_delete_removed();

CREATE TRIGGER review_completions_keeps_what_an_update_replaced AFTER UPDATE ON public.review_completions FOR EACH ROW EXECUTE FUNCTION review_completions_keeps_what_an_update_replaced();

CREATE TRIGGER review_completions_ships_each_change AFTER INSERT OR DELETE OR UPDATE ON public.review_completions FOR EACH ROW EXECUTE FUNCTION ship_change();

CREATE TRIGGER review_entries_keeps_what_a_delete_removed AFTER DELETE ON public.review_entries FOR EACH ROW EXECUTE FUNCTION review_entries_keeps_what_a_delete_removed();

CREATE TRIGGER review_entries_keeps_what_an_update_replaced AFTER UPDATE ON public.review_entries FOR EACH ROW EXECUTE FUNCTION review_entries_keeps_what_an_update_replaced();

CREATE TRIGGER review_entries_ships_each_change AFTER INSERT OR DELETE OR UPDATE ON public.review_entries FOR EACH ROW EXECUTE FUNCTION ship_change();

CREATE TRIGGER scenarios_keeps_what_a_delete_removed AFTER DELETE ON public.scenarios FOR EACH ROW EXECUTE FUNCTION scenarios_keeps_what_a_delete_removed();

CREATE TRIGGER scenarios_keeps_what_an_update_replaced AFTER UPDATE ON public.scenarios FOR EACH ROW EXECUTE FUNCTION scenarios_keeps_what_an_update_replaced();

CREATE TRIGGER scenarios_ships_each_change AFTER INSERT OR DELETE OR UPDATE ON public.scenarios FOR EACH ROW EXECUTE FUNCTION ship_change();

CREATE TRIGGER sources_keeps_what_a_delete_removed AFTER DELETE ON public.sources FOR EACH ROW EXECUTE FUNCTION sources_keeps_what_a_delete_removed();

CREATE TRIGGER sources_keeps_what_an_update_replaced AFTER UPDATE ON public.sources FOR EACH ROW EXECUTE FUNCTION sources_keeps_what_an_update_replaced();

CREATE TRIGGER sources_ships_each_change AFTER INSERT OR DELETE OR UPDATE ON public.sources FOR EACH ROW EXECUTE FUNCTION ship_change();

CREATE TRIGGER tracked_week_keeps_what_a_delete_removed AFTER DELETE ON public.tracked_week FOR EACH ROW EXECUTE FUNCTION tracked_week_keeps_what_a_delete_removed();

CREATE TRIGGER tracked_week_keeps_what_an_update_replaced AFTER UPDATE ON public.tracked_week FOR EACH ROW EXECUTE FUNCTION tracked_week_keeps_what_an_update_replaced();

CREATE TRIGGER tracked_week_ships_each_change AFTER INSERT OR DELETE OR UPDATE ON public.tracked_week FOR EACH ROW EXECUTE FUNCTION ship_change();
