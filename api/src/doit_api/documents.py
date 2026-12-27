"""The three documents a person edits, and the configuration every view is computed from.

`pursuits`, `review` and `sources` are each kept as the text they were written
as, comments and layout included, because that text is what a person edits. The
text is the authority: every view parses it with doit's own validators.

Each entry is also a row of its own versioned table, written in the same
transaction as the text. Those tables are what a question about a document over
time reads: when a pursuit's delay cost moved, what the sources were last month. A
document that fails validation is refused whole, and nothing is written.

A document's version is a hash of its saved text, as an HTTP strong ETag is. A
save names the version it loaded, and one that another save has moved past is
refused, so a second writer never overwrites an edit it did not see. This is
optimistic concurrency, as HTTP's `If-Match` does it. A timestamp would not
serve: two saves in one millisecond, or on a test's fixed clock, share one. A
save that sends the text already held writes nothing whatever version it names.
So a client's retry of a save whose answer was lost is answered 200, with the
same `version` and `changed: false`, because the text is already held.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from dataclasses import dataclass
from dataclasses import field

import yaml

from doit import pursuits
from doit import review
from doit import sources
from doit.pursuits import Cycle

from .errors import BadRequest
from .errors import Conflict
from .errors import NotFound
from .store import Store
from .store import stamp

NAMES = ('pursuits', 'review', 'sources')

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


def parse_pursuits(text: str) -> tuple[dict, dict, dict, list[Cycle]]:
    """The pursuits document, its pursuits, its piles and its cycles, or a refusal naming the first fault.

    It reads past a `forecast` block, which a register saved before the tracked
    week holds, so every view still answers from that text.
    """
    try:
        document = pursuits.parse_register(text, 'pursuits')
        found = pursuits.pursuits_from_document(document, 'pursuits')
        return (
            document,
            found,
            pursuits.piles_from_document(document, found, 'pursuits'),
            pursuits.cycles_from_document(document, found, 'pursuits'),
        )
    except pursuits.RegisterError as error:
        raise BadRequest(f'pursuits: {error}') from error


def refuse_saving_a_forecast_block(text: str, tracked_week: dict | None) -> None:
    """Refuse a pursuits save whose text declares a `forecast` block, which the tracked week replaced.

    ``tracked_week`` is the row the store holds, whose budget the refusal states.
    """
    try:
        pursuits.refuse_forecast_block(text, None if tracked_week is None else tracked_week['budget_minutes'])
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
    """Each versioned table a document fills, with the rows it holds, keyed by the table's key."""
    if name == 'pursuits':
        document, found, piles, _ = parse_pursuits(text)
        return {
            'pursuits': {pursuit: {'settings': as_json(config)} for pursuit, config in found.items()},
            'piles': {pile: {'settings': as_json(config)} for pile, config in piles.items()},
            'pursuit_cycles': {entry['name']: {'settings': as_json(entry)} for entry in document.get('cycles') or []},
        }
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
    """Write a document built on the version `loaded`, which a stale version refuses with 409.

    A pursuits text that declares a `forecast` block is refused, even where the
    service already holds that text, so the person deletes the block.
    """
    if name not in NAMES:
        raise NotFound(f'no document named {name}; the documents are {", ".join(NAMES)}')
    if name == 'pursuits':
        refuse_saving_a_forecast_block(text, store.tracked_week())
    projections(name, text)
    with store.write() as connection:
        return write(connection, name, text, edited_by, stamp(now), loaded)


def config(store: Store) -> Config:
    """The configuration every view reads, from the documents as they stand."""
    found = Config()
    held = {name: store.document(name) for name in NAMES}
    if held['pursuits'] is not None:
        _, found.pursuits, found.piles, found.cycles = parse_pursuits(held['pursuits'].text)
    if held['review'] is not None:
        found.review = parse_review(held['review'].text)
    if held['sources'] is not None:
        _, found.registry = parse_sources(held['sources'].text)
    return found
