"""The three documents a person edits, and the configuration every view is computed from.

`review` and `sources` are each kept as the text they were written as, comments
and layout included, because that text is what a person edits. The text is the
authority: every view parses it with doit's own validators. Each entry is also a
row of its own versioned table, written in the same transaction as the text.

`pursuits` is rendered rather than kept. Each pursuit, pile and cycle is a
record of its own versioned table, and the records are the authority.
`doit pursuits create`, `set` and `delete` write one record. The text that
`GET /documents/pursuits` answers is rendered from the records by
`doit.pursuits_text`, each record's notes as comments above it. Its `PUT`
parses an edited text back into the records, each comment kept in the notes of
the entry it belongs to, and creates, sets and deletes them in one transaction.
`documents_history` keeps every text saved before the records held them.

Those tables are what a question about a document over time reads: when a
pursuit's delay cost moved, what the sources were last month. A document that
fails validation is refused whole, and nothing is written.

A document's version is a hash of its saved text, as an HTTP strong ETag is. A
save names the version it loaded, and one that another save has moved past is
refused, so a second writer never overwrites an edit it did not see. This is
optimistic concurrency, as HTTP's `If-Match` does it. A timestamp would not
serve: two saves in one millisecond, or on a test's fixed clock, share one. A
save that sends the text already held writes nothing whatever version it names.
So a client's retry of a save whose answer was lost is answered 200, with the
same `version` and `changed: false`, because the text is already held.

The pursuits document's version is the whole set's: a hash of every pursuit,
pile and cycle in order, and of the tracked week. A save of the text is refused
where any of them was created, changed or deleted since its load. A single
record's version is a hash of its settings, which its own write names.
"""

from __future__ import annotations

import dataclasses as dc
import datetime as dt
import hashlib
import json
from dataclasses import dataclass
from dataclasses import field

import yaml

from doit import goals
from doit import measures
from doit import pursuits
from doit import pursuits_text
from doit import review
from doit import sources
from doit import tracked_week
from doit.pursuits import Cycle

from .errors import BadRequest
from .errors import Conflict
from .errors import NotFound
from .store import Record
from .store import Store
from .store import records_of
from .store import register_of
from .store import stamp

NAMES = ('pursuits', 'review', 'sources')

# The documents kept as their text. The pursuits document is rendered from its records.
KEPT_AS_TEXT = ('review', 'sources')

# The version of text built on nothing saved, such as a template, which a save names to write a document's first text.
NOTHING_SAVED = ''


def version_of(text: str) -> str:
    """The version of a document whose saved text is `text`."""
    return hashlib.sha256(text.encode()).hexdigest()[:16]


# Each document's annotated starting text, which an edit opens where none is written yet.
TEMPLATES = {'pursuits': pursuits.TEMPLATE, 'review': review.TEMPLATE, 'sources': sources.TEMPLATE}


@dataclass
class Config:
    """Everything the documents configure, parsed and validated."""

    pursuits: dict = field(default_factory=dict)
    piles: dict = field(default_factory=dict)
    cycles: list[Cycle] = field(default_factory=list)
    review: dict[str, dict] = field(default_factory=dict)
    registry: sources.Registry = field(default_factory=sources.Registry)


def loaded(text: str, name: str) -> dict:
    try:
        document = yaml.load(text, Loader=pursuits.SafeLoader) or {}
    except yaml.YAMLError as error:
        raise BadRequest(f'{name} is not YAML: {error}') from error
    if not isinstance(document, dict):
        raise BadRequest(f'{name} must be a mapping at the top, not {type(document).__name__}')
    return document


def checked(document: dict) -> tuple[dict, dict, list[Cycle]]:
    """A register's pursuits, piles and cycles, each checked against the others, or a refusal naming the first fault."""
    try:
        return pursuits.checked_register(document, 'pursuits')
    except pursuits.RegisterError as error:
        raise BadRequest(f'pursuits: {error}') from error


def edited_text(text: str) -> dict:
    """An edited pursuits text as a register, each comment in its entry's notes, or a refusal of what no record can hold."""
    try:
        read = pursuits_text.parsed(text, 'pursuits', header_is_notes=True)
    except pursuits.RegisterError as error:
        raise BadRequest(f'pursuits: {error}') from error
    if read.twice:
        raise BadRequest(f'pursuits: {", ".join(read.twice)} declared twice, and YAML keeps only the last. Keep one')
    if read.blocks:
        raise BadRequest(
            f'pursuits: {", ".join(sorted(read.blocks))} is not a block of the register, which holds pursuits, piles and cycles'
        )
    if read.unkept:
        raise BadRequest(
            f'pursuits: the comment on line {read.unkept[0].line} has no pursuit, pile or cycle to keep it as notes, '
            'because the text declares none'
        )
    return read.document


def record_version(record: Record) -> str:
    """The version a write of one record names: a hash of its settings."""
    return version_of(record.settings)


def week_version(week: tracked_week.TrackedWeek) -> str:
    """The version of a tracked week holding `week`: a hash of its values, as a document's version is of its text."""
    return version_of(json.dumps(dc.asdict(week), sort_keys=True))


def register_version(held: dict[str, list[Record]], week_row: dict | None) -> str:
    """The version of the whole set: every pursuit, pile and cycle in order, and the tracked week.

    It is NOTHING_SAVED where no record is held, which the template's save names.
    """
    if not any(held.values()):
        return NOTHING_SAVED
    week = tracked_week.week_of(week_row)
    return version_of(
        json.dumps(
            {
                'records': {block: [[record.name, record.settings] for record in records] for block, records in held.items()},
                'tracked_week': NOTHING_SAVED if week is None else week_version(week),
            },
            sort_keys=True,
        )
    )


def wanted_records(document: dict) -> dict[str, list[tuple[str, str]]]:
    """Each block's records a register asks for, as each name and its settings column, once the register is checked whole."""
    checked(document)
    return records_of(document)


def holds(held: dict[str, list[Record]], wanted: dict[str, list[tuple[str, str]]]) -> bool:
    """Whether the held records are exactly the wanted ones, in the same order."""
    return all([(record.name, record.settings) for record in held[block]] == wanted[block] for block in held)


def with_record(held: dict[str, list[Record]], block: str, name: str, settings: dict) -> dict:
    """The register the records hold, with one record put in its place, or added at the end of its block where none is named so."""
    document = register_of(held)
    entry = pursuits.typed({field: value for field, value in settings.items() if not (block == 'cycles' and field == 'name')})
    if block != 'cycles':
        document[block][name] = entry
        return document
    at = next((index for index, cycle in enumerate(document['cycles']) if cycle['name'] == name), None)
    if at is None:
        document['cycles'].append({'name': name, **entry})
    else:
        document['cycles'][at] = {'name': name, **entry}
    return document


def without_record(held: dict[str, list[Record]], block: str, name: str) -> dict:
    """The register the records hold, less the record ``name`` names."""
    document = register_of(held)
    if block == 'cycles':
        document['cycles'] = [cycle for cycle in document['cycles'] if cycle['name'] != name]
    else:
        document[block].pop(name, None)
    return document


def write_register(
    connection, held: dict[str, list[Record]], wanted: dict[str, list[tuple[str, str]]], edited_by: str, at: str
) -> dict[str, dict[str, list[str]]]:
    """Write the records a checked register asks for, in the transaction that read ``held``.

    Every write of a pursuit, pile or cycle passes through here: a save of the
    text, a create, a set and a delete. A rename in the text is a delete beside
    a create, so a removed name is each one in ``held`` that ``wanted`` lacks.
    Each write that changes the text the records render keeps that text, with
    its writer, as the pursuits document's next version.
    """
    refuse_dropping_a_paced_pursuit(connection, held, wanted, at)
    moved = Store.write_records(connection, held, wanted, edited_by, at)
    text = pursuits_text.rendered(register_of(Store.records_in(connection)))
    newest = Store.newest_pursuits_text(connection)
    if newest is None or newest['text'] != text:
        Store.add_pursuits_text(connection, text, edited_by, at)
    return moved


def refuse_dropping_a_paced_pursuit(connection, held: dict[str, list[Record]], wanted: dict[str, list[tuple[str, str]]], at: str) -> None:
    """Refuse a write that drops a pursuit from a goal that reads it, or flips whether a counted one is timed, naming the goal.

    A rename in the text is a delete beside a create, so each pursuit ``held``
    names that ``wanted`` lacks is checked, whichever write it came from. A goal
    reads its pursuit while it paces it, and while a period of a goal that
    counts it has not frozen. A goal on the pursuit measure counts in the unit
    it was set in, so the pursuit keeps or lacks its weekly minutes meanwhile.
    While a goal paces a pursuit, a pause, a term ending before the goal does
    and a cycle in force holding it are refused too, as `goals.pace_conflict`
    names them. Each of those is refused only where the write brings it, so a
    record that already held one saves as it stands. The person ends the goal
    or sets it on another pursuit first.
    """
    gone = {record.name for record in held['pursuits']} - {name for name, _ in wanted['pursuits']}
    kept = {name: json.loads(settings) for name, settings in wanted['pursuits']}
    wanted_pursuits, _, wanted_cycles = checked(
        pursuits.register_from_records(
            *({name: json.loads(settings) for name, settings in wanted[block]} for block in pursuits_text.BLOCKS)
        )
    )
    held_pursuits, _, held_cycles = checked(register_of(held))
    today = dt.datetime.fromisoformat(at.replace('Z', '+00:00')).astimezone().date()
    for row in Store.goals_in(connection):
        reading = goals.goal_of(row['name'], row['settings'], row['ended_at'], row['end_reason'])
        if reading.pursuit is None or not goals.still_counts_its_pursuit(reading, Store.goal_periods_in(connection, reading.name), today):
            continue
        if reading.pursuit in gone:
            raise BadRequest(
                f'pursuits: {reading.pursuit} is read by goal {reading.name}, so it is neither deleted nor renamed. '
                f'End the goal with `doit goals end {reading.name} --reason <why>`, or set it on another pursuit with '
                f'`doit goals set {reading.name} --pursuit <pursuit>`, first'
            )
        if goals.holds_its_pursuit(reading, today) and reading.pursuit in wanted_pursuits:
            conflict = goals.pace_conflict(reading, wanted_pursuits[reading.pursuit], wanted_cycles, today)
            was = (
                goals.pace_conflict(reading, held_pursuits[reading.pursuit], held_cycles, today)
                if reading.pursuit in held_pursuits
                else None
            )
            if conflict is not None and conflict != was:
                raise BadRequest(
                    f'pursuits: {conflict}, and goal {reading.name} paces {reading.pursuit}. '
                    f'End the goal with `doit goals end {reading.name} --reason <why>`, or set it on another pursuit with '
                    f'`doit goals set {reading.name} --pursuit <pursuit>`, first'
                )
        if reading.measure == measures.PURSUIT and reading.pursuit in kept:
            unit = measures.unit_of(measures.PURSUIT, reading.pursuit, kept)
            if unit != reading.unit:
                raise BadRequest(
                    f'pursuits: {reading.pursuit} is counted in {reading.unit} by goal {reading.name}, so its weekly_minutes '
                    f'stay {"declared" if reading.unit == "minutes" else "undeclared"} while the goal counts it. '
                    f'End the goal with `doit goals end {reading.name} --reason <why>` first, and set a new one in {unit}'
                )


def refuse_saving_a_forecast_block(text: str, held_week: dict | None) -> None:
    """Refuse a pursuits save whose text declares a `forecast` block, which the tracked week replaced.

    ``held_week`` is the tracked week's row the store holds, whose budget the refusal states.
    """
    try:
        pursuits.refuse_forecast_block(text, None if held_week is None else held_week['budget_minutes'])
    except pursuits.RegisterError as error:
        raise BadRequest(f'pursuits: {error}') from error


def parse_review(text: str) -> dict[str, dict]:
    try:
        return review.register_from_document(loaded(text, 'review'))
    except review.RegisterError as error:
        raise BadRequest(f'review: {error}') from error


def parse_sources(text: str) -> tuple[dict, sources.Registry]:
    document = loaded(text, 'sources')
    return document, sources.registry_from_document(document)


def as_json(value: object) -> str:
    return json.dumps(value, sort_keys=True, default=str)


def projections(name: str, text: str) -> dict[str, dict[object, dict]]:
    """Each versioned table a document kept as text fills, with the rows it holds, keyed by the table's key."""
    if name == 'review':
        return {
            'review_entries': {
                entry: {
                    'block': block,
                    'description': text_or_none((meta or {}).get('description')),
                    'cadence': text_or_none((meta or {}).get('cadence')),
                    'command': text_or_none((meta or {}).get('command')),
                    'show': text_or_none((meta or {}).get('show')),
                }
                for block, entries in parse_review(text).items()
                for entry, meta in entries.items()
            }
        }
    if name == 'sources':
        document, _ = parse_sources(text)
        rows = {}
        for block in ('sources', 'completions'):
            declared = document.get(block) or {}
            for source, settings in declared.items() if isinstance(declared, dict) else []:
                settings = settings if isinstance(settings, dict) else {}
                rows[source] = {
                    'block': block,
                    'adapter': text_or_none(settings.get('adapter')),
                    'command': None if settings.get('command') is None else as_json(settings['command']),
                    'timeout': settings.get('timeout'),
                    'lanes': None if settings.get('lanes') is None else as_json(settings['lanes']),
                }
        return {'sources': rows}
    raise NotFound(f'no document named {name}; the documents are {", ".join(NAMES)}')


def text_or_none(value: object) -> str | None:
    return None if value is None else str(value)


def write(connection, name: str, text: str, edited_by: str, at: str, loaded: str) -> dict:
    """Replace one document and its rows inside an open transaction, and say what moved and the version it stands at.

    A document whose text is unchanged writes nothing, so its history gains no
    version that changed nothing. Any other save is refused where `loaded` is
    not the version held.
    """
    tables = projections(name, text)
    held = connection.execute('SELECT text, edited_by, valid_from FROM documents WHERE name = ?', (name,)).fetchone()
    if held is not None and held['text'] == text:
        return {'document': name, 'changed': False, 'version': version_of(text)}
    if loaded != (NOTHING_SAVED if held is None else version_of(held['text'])):
        raise stale(name, loaded, held)
    Store.put(connection, 'documents', name, {'text': text, 'edited_by': edited_by}, at)
    moved = {table: Store.replace(connection, table, rows, at) for table, rows in tables.items()}
    return {'document': name, 'changed': True, 'version': version_of(text), 'rows': moved}


def stale(name: str, loaded: str, held) -> Conflict:
    named = f'version {loaded}' if loaded else 'no saved version'
    holding = f'version {version_of(held["text"])}, saved by {held["edited_by"]} at {held["valid_from"]}' if held else 'no saved version'
    return Conflict(
        f'{name} moved since this edit loaded it: the edit names {named}, and the service holds {holding}. '
        f'Load {name} again and make the edit on its text.'
    )


def save(store: Store, name: str, text: str, edited_by: str, now: dt.datetime, loaded: str) -> dict:
    """Write a document built on the version `loaded`, which a stale version refuses with 409."""
    if name not in NAMES:
        raise NotFound(f'no document named {name}; the documents are {", ".join(NAMES)}')
    if name == 'pursuits':
        return save_pursuits(store, text, edited_by, now, loaded)
    projections(name, text)
    with store.write() as connection:
        return write(connection, name, text, edited_by, stamp(now), loaded)


def save_pursuits(store: Store, text: str, edited_by: str, now: dt.datetime, loaded: str) -> dict:
    """Make the records hold what an edited text declares, built on the whole set's version `loaded`.

    A text that declares a `forecast` block is refused, so the person deletes
    the block. A text whose records are already held writes nothing whatever
    version it names. Any other save is refused where a pursuit, pile, cycle
    or the tracked week moved since the load.
    """
    refuse_saving_a_forecast_block(text, store.tracked_week())
    wanted = wanted_records(edited_text(text))
    with store.write() as connection:
        held = Store.records_in(connection)
        stands_at = register_version(held, Store.tracked_week_in(connection))
        if holds(held, wanted):
            return {'document': 'pursuits', 'changed': False, 'version': stands_at}
        if loaded != stands_at:
            raise stale_register(loaded, stands_at)
        moved = write_register(connection, held, wanted, edited_by, stamp(now))
        version = register_version(Store.records_in(connection), Store.tracked_week_in(connection))
    return {'document': 'pursuits', 'changed': True, 'version': version, 'rows': moved}


def stale_register(loaded: str, stands_at: str) -> Conflict:
    named = f'version {loaded}' if loaded else 'no saved version'
    return Conflict(
        f'pursuits moved since this edit loaded it: the edit names {named}, and the service holds version {stands_at}, '
        'because a pursuit, a pile, a cycle or the tracked week changed. Load pursuits again and make the edit on its text.'
    )


@dataclass(frozen=True)
class Rendered:
    """The pursuits document as the records render it, with the login and time of the write that left it."""

    text: str
    version: str
    edited_by: str
    valid_from: str


def rendered_pursuits(store: Store) -> Rendered | None:
    """The pursuits document rendered from the records, or None where no pursuit, pile or cycle is held."""
    with store.connect() as connection:
        held = Store.records_in(connection)
        week = Store.tracked_week_in(connection)
        written = Store.newest_pursuits_text(connection)
    if written is None or not any(held.values()):
        return None
    return Rendered(pursuits_text.rendered(register_of(held)), register_version(held, week), written['edited_by'], written['valid_from'])


def config(store: Store) -> Config:
    """The configuration every view reads: the records, and the documents kept as text, as they stand."""
    found = Config()
    found.pursuits, found.piles, found.cycles = checked(register_of(store.records()))
    held = {name: store.document(name) for name in KEPT_AS_TEXT}
    if held['review'] is not None:
        found.review = parse_review(held['review'].text)
    if held['sources'] is not None:
        _, found.registry = parse_sources(held['sources'].text)
    return found
