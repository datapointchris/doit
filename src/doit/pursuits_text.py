"""The pursuits, piles and cycles as one YAML text, the form `doit pursuits edit` opens them in.

Each pursuit, pile and cycle is a record, and the records are the authority.
This module renders them as one text for an editor, and reads an edited text
back. PyYAML keeps no comments, so the read takes them from PyYAML's scanner:
whatever lies between two tokens is whitespace and comments, and a `#` inside a
quoted string or a block scalar sits inside a token.

Each comment is kept as the `notes` of one entry:

- A comment between an entry's first line and its last is that entry's.
- Any other comment belongs to the first entry below it, past any block's key,
  so a comment above `piles:` lands on the first pile.
- A comment below the last entry is the last entry's.

A comment that belongs to a top-level block no record holds, such as the
`forecast` block the tracked week replaced, is that block's. The rendered text
writes each entry's notes as comments above it, so a text read back and rendered
again holds the same notes.

Nothing here reads a store. The service hands each function the text or the records.
"""

import re
from typing import NamedTuple

import yaml

from doit import pursuits

# The blocks whose entries are records, in the order the text renders them.
BLOCKS = ('pursuits', 'piles', 'cycles')

# The order an entry's fields render in. A field missing here follows them, by name.
FIELD_ORDER = {
    'pursuits': (
        'description',
        'reason',
        'delay_cost',
        'cadence',
        'weekly_minutes',
        'until',
        'paused',
        'resolve',
        'resolve_where',
        'choices_shown',
        'items',
        'label',
        'id',
        'context',
        'detail',
        'view',
        'on_log',
        'evidence',
        'evidence_time',
        'evidence_items',
        'evidence_where',
        'groups',
    ),
    'piles': ('description', 'adapter', 'limit', 'delay_cost', 'command'),
    'cycles': ('name', 'until', 'cadence'),
}

# A rendered line is never folded, because a folded command reads as two.
NEVER_FOLDED = 4096

COMMENT = re.compile(r'#[^\n]*')


class Comment(NamedTuple):
    """One comment: its line, counted from 1, its column, and its words without the `#` and the one space after it."""

    line: int
    column: int
    words: str


class Parsed(NamedTuple):
    """An edited text, read back.

    `document` is the text's mapping, each entry's comments in its `notes`.
    `unkept` is each comment no entry keeps: the header, where the read was told
    the header is no entry's, and any comment in a text that declares no entry.
    `blocks` is each top-level block no record holds, with its comments.
    `twice` names each entry declared twice, of which YAML keeps the last.
    """

    document: dict
    unkept: list[Comment]
    blocks: dict[str, list[Comment]]
    twice: list[str]


class Entry(NamedTuple):
    """Where one entry sits in the text: its block, its key, its first and last lines, and the column its fields start at."""

    block: str
    key: str | int
    first: int
    last: int
    inside: int


def comments_of(text: str) -> list[Comment]:
    """Each comment in a YAML text, in the order it is written."""
    found: list[Comment] = []
    at = 0
    for token in yaml.scan(text, Loader=yaml.SafeLoader):
        found.extend(comments_between(text, at, token.start_mark.index))
        at = max(at, token.end_mark.index)
    found.extend(comments_between(text, at, len(text)))
    return found


def comments_between(text: str, start: int, end: int) -> list[Comment]:
    found = []
    for match in COMMENT.finditer(text, start, end):
        words = match.group()[1:]
        line_start = text.rfind('\n', 0, match.start()) + 1
        found.append(
            Comment(
                text.count('\n', 0, match.start()) + 1,
                match.start() - line_start,
                (words[1:] if words.startswith(' ') else words).rstrip(),
            )
        )
    return found


def parsed(text: str, where: object, *, header_is_notes: bool) -> Parsed:
    """An edited text's mapping, each comment kept in the notes of the entry it belongs to.

    ``header_is_notes`` says whether a comment above the first top-level key
    belongs to the first entry, as every other comment above an entry does.
    A text saved before the records held the template's instructions there.
    A refusal names the first fault YAML finds.
    """
    document = pursuits.parse_register(text, where)
    root = yaml.compose(text, Loader=yaml.SafeLoader)
    entries, spans, twice = entries_of(root)
    notes: dict[tuple[str, str | int], list[Comment]] = {}
    unkept: list[Comment] = []
    blocks: dict[str, list[Comment]] = {name: [] for name, _, _ in spans if name not in BLOCKS}
    first_key = min((first for _, first, _ in spans), default=None)
    for comment in comments_of(text):
        owner = None if not header_is_notes and first_key is not None and comment.line < first_key else owner_of(comment, entries, spans)
        if isinstance(owner, str):
            blocks[owner].append(comment)
        elif owner is None:
            unkept.append(comment)
        else:
            notes.setdefault((owner.block, owner.key), []).append(comment)
    lines = text.splitlines()
    for (block, key), kept in notes.items():
        attach_notes(document, block, key, notes_of(kept, lines))
    return Parsed(document, unkept, blocks, twice)


def entries_of(root: yaml.Node | None) -> tuple[list[Entry], list[tuple[str, int, int]], list[str]]:
    """Each entry of a composed register, each top-level key's span of lines, and each entry or block declared twice."""
    entries: list[Entry] = []
    spans: list[tuple[str, int, int]] = []
    twice: list[str] = []
    if not isinstance(root, yaml.MappingNode):
        return entries, spans, twice
    for key, value in root.value:
        name = str(key.value)
        if any(held == name for held, _, _ in spans):
            twice.append(name)
        spans.append((name, key.start_mark.line + 1, pursuits.last_line_of(value)))
        if name in ('pursuits', 'piles') and isinstance(value, yaml.MappingNode):
            seen: set[str] = set()
            for entry_key, entry in value.value:
                if entry_key.value in seen:
                    twice.append(f'{name} {entry_key.value}')
                seen.add(entry_key.value)
                first, last = entry_key.start_mark.line + 1, pursuits.last_line_of(entry)
                entries.append(Entry(name, entry_key.value, first, last, entry_key.start_mark.column + 1))
        if name == 'cycles' and isinstance(value, yaml.SequenceNode):
            for index, entry in enumerate(value.value):
                first, last = entry.start_mark.line + 1, pursuits.last_line_of(entry)
                entries.append(Entry(name, index, first, last, entry.start_mark.column))
    return entries, spans, twice


def owner_of(comment: Comment, entries: list[Entry], spans: list[tuple[str, int, int]]) -> Entry | str | None:
    """The entry, or the name of the block no record holds, that ``comment`` belongs to. None where nothing does.

    A comment below an entry's last line, indented as its fields are, is still
    that entry's, so a note typed under the last field stays with it.
    """
    line = comment.line
    for entry in entries:
        if entry.first <= line <= entry.last:
            return entry
    for name, first, last in spans:
        if name not in BLOCKS and first <= line <= last:
            return name
    starts = [entry.first for entry in entries] + [first for _, first, _ in spans]
    ended = [entry for entry in entries if entry.last < line]
    if ended:
        above = max(ended, key=lambda entry: entry.last)
        if comment.column >= above.inside and not any(above.last < start <= line for start in starts):
            return above
    below: list[tuple[int, Entry | str]] = [(entry.first, entry) for entry in entries if entry.first > line]
    below += [(first, name) for name, first, _ in spans if name not in BLOCKS and first > line]
    if below:
        return min(below, key=lambda found: found[0])[1]
    return max(entries, key=lambda entry: entry.last, default=None)


def notes_of(comments: list[Comment], lines: list[str]) -> str:
    """One entry's comments as its notes, a blank line kept where only blank lines part two of them."""
    kept: list[str] = []
    for before, comment in zip([None, *comments], comments, strict=False):
        if (
            before is not None
            and comment.line > before.line + 1
            and all(not line.strip() for line in lines[before.line : comment.line - 1])
        ):
            kept.append('')
        kept.append(comment.words)
    return '\n'.join(kept).strip('\n')


def attach_notes(document: dict, block: str, key: str | int, notes: str) -> None:
    """Put ``notes`` into the entry ``key`` names, after any `notes` its settings already declare."""
    if block == 'cycles':
        declared = document.get('cycles')
        entry = declared[key] if isinstance(declared, list) and isinstance(key, int) and key < len(declared) else None
    else:
        declared = document.get(block)
        held = {str(name): name for name in declared} if isinstance(declared, dict) else {}
        entry = declared[held[str(key)]] if isinstance(declared, dict) and str(key) in held else None
    if not isinstance(entry, dict) or not notes:
        return
    written = entry.get('notes')
    entry['notes'] = f'{written.rstrip()}\n{notes}' if isinstance(written, str) and written.strip() else notes


def rendered(register: dict) -> str:
    """The register as one text, each entry's fields in FIELD_ORDER and its notes as comments above it.

    ``register`` is shaped as `pursuits.register_from_records` returns it. An
    empty block is left out, and `pursuits:` stays where nothing is declared.
    """
    body: dict = {}
    notes: dict[tuple[str, int], str] = {}
    for block in BLOCKS:
        declared = register.get(block) or ({} if block != 'cycles' else [])
        if not declared and block != 'pursuits':
            continue
        entries = list(enumerate(declared)) if isinstance(declared, list) else list(declared.items())
        for position, (_, entry) in enumerate(entries):
            notes[(block, position)] = entry.get('notes') or ''
        if isinstance(declared, list):
            body[block] = [ordered(block, entry) for _, entry in entries]
        else:
            body[block] = {name: ordered(block, entry) for name, entry in entries}
    text = yaml.dump(body, Dumper=Dumper, sort_keys=False, allow_unicode=True, default_flow_style=False, width=NEVER_FOLDED)
    return with_notes(text, notes)


class Flow(dict):
    """A mapping that renders on one line, as a read written `{app: life, path: /tasks}` does."""


class FlowList(list):
    """A list that renders on one line."""


class Dumper(yaml.SafeDumper):
    """PyYAML's safe dumper, rendering each Flow and FlowList on one line, and indenting a list under its key."""

    def increase_indent(self, flow: bool = False, indentless: bool = False) -> None:
        super().increase_indent(flow, False)


Dumper.add_representer(Flow, lambda dumper, value: dumper.represent_mapping('tag:yaml.org,2002:map', value.items(), flow_style=True))
Dumper.add_representer(FlowList, lambda dumper, value: dumper.represent_sequence('tag:yaml.org,2002:seq', value, flow_style=True))


def in_field_order(block: str, entry: dict) -> dict:
    """An entry's fields in FIELD_ORDER, then the rest by name.

    Each value keeps its own order, because a heading tries its groups in it.
    """
    order = FIELD_ORDER[block]
    rest = sorted(field for field in entry if field not in order)
    return {field: entry[field] for field in (*order, *rest) if field in entry}


def ordered(block: str, entry: dict) -> dict:
    """An entry's fields in the order they render, without its notes, each field's value on one line.

    A heading's `groups` renders as blocks down to each item's fields, because
    a heading holds many items.
    """
    shown = {field: one_line(value) for field, value in in_field_order(block, entry).items() if field != 'notes'}
    groups = entry.get('groups')
    if block == 'pursuits' and isinstance(groups, dict):
        shown['groups'] = {
            group: {item: ordered_item(settings) for item, settings in items.items()} if isinstance(items, dict) else one_line(items)
            for group, items in groups.items()
        }
    return shown


def ordered_item(settings: object) -> object:
    """A heading item's fields, each value on one line."""
    if not isinstance(settings, dict):
        return one_line(settings)
    return {field: one_line(value) for field, value in settings.items()}


def one_line(value: object) -> object:
    """A field's value, every mapping and list in it marked to render on one line."""
    if isinstance(value, dict):
        return Flow({key: one_line(inner) for key, inner in value.items()})
    if isinstance(value, list):
        return FlowList(one_line(inner) for inner in value)
    return value


def with_notes(text: str, notes: dict[tuple[str, int], str]) -> str:
    """The dumped register with each entry's notes written above it, and a blank line before each entry and block after the first."""
    lines = text.splitlines()
    root = yaml.compose(text, Loader=yaml.SafeLoader)
    above: dict[int, list[str]] = {}
    for position, (key, value) in enumerate(root.value if isinstance(root, yaml.MappingNode) else []):
        if position:
            above.setdefault(key.start_mark.line, []).append('')
        starts = [entry_key.start_mark.line for entry_key, _ in value.value] if isinstance(value, yaml.MappingNode) else []
        if isinstance(value, yaml.SequenceNode):
            starts = [entry.start_mark.line for entry in value.value]
        for index, start in enumerate(starts):
            indent = ' ' * (len(lines[start]) - len(lines[start].lstrip()))
            written = [f'{indent}# {line}'.rstrip() if line else f'{indent}#' for line in notes.get((key.value, index), '').splitlines()]
            above.setdefault(start, []).extend(([''] if index else []) + written)
    out: list[str] = []
    for number, line in enumerate(lines):
        out.extend(above.get(number, []))
        out.append(line)
    return '\n'.join(out) + '\n'
