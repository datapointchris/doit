"""What to do now, from the pace you declared, what falling behind costs, and what you said matters now. Invoked as `doit next`.

The one place in doit that holds an opinion, and the opinion is yours. Every other
view is a renderer: `doit dashboard` shows independent lanes and deliberately
refuses to rank across them, because an ordering it invented over unlike things
would be meaningless. This ranks across everything — legitimately, because it is
not inventing the ordering. You declare what falling behind on each pursuit
costs, and a focus says what matters for a while.

A *pursuit* is a named strand of life you want to spend attention on. Its
**pace** is how much of it you want: one occurrence every so many days
(`cadence: 3d`), or so many minutes a week (`weekly_minutes: 240`). Its
**delay cost** is what falling behind on it costs against the others, 1 where it
declares none. An owed row scores its days overdue times its delay cost times
the focus's emphasis on it, and the owed rows are shown highest score first. The
rows not owed fill the rest of the screen soonest due first. Neither the delay
cost nor the focus moves a pace, so whether a pursuit is getting enough is
answered by its own two numbers alone.

A pursuit declaring no pace is *tracked*. It asks for nothing, so it is never
due and never offered, and it takes no delay cost. Its logs and evidence are
still read, so `doit today` and `drift` show where the time went.

Standing is one balance in the pursuit's own unit: what its pace asked for since
the pursuit's zero point, less what was done since. Positive is owed. Nothing
ages out of it, so a debt stands until it is paid or a reset forgives it, and a
burst stays credited the same way.

A goal that paces a pursuit replaces its pace while a period runs. The pursuit
then keeps no balance. Its days behind even pace in the period are its days
overdue, and `covered` in the state holds where it stands. Once the goal stops
pacing it, the pursuit's zero point is no earlier than the goal's end. Its own
pace asks from there. So neither the goal's span nor a debt from before the
goal is billed. A reset after the goal's end moves the zero point past it.

That balance is never the number on screen. Two units on one screen cannot be read
against each other, and a signed number carries its whole meaning in the one
character a reader skips. Every view states standing as a date instead, built by
`allocate.projected_days_until_due`. The raw balance stays in `--json` and in
every journal entry.

doit's service keeps the register, the append-only journal, and how many times
each pursuit was offered each day, so `drift` can tell "never comes up" apart from
"comes up and is ignored". The functions here compute every number from those,
and the service runs them. The commands here ask the service and render what it
answers.

The offered list is called the draw, as the list drawn up. It is ordered fresh
on each read once it lapses, and it stands for 15 minutes, because running
`doit next` three times while deciding must not reorder the list underneath you.
The standing draw also carries which concrete item each pursuit resolved to,
which is what lets `doit pursuits log` write through to the CLI that owns it.

What a pursuit resolves to is never doit's business. The service reads it from
whichever app owns that domain, exactly as the dashboard delegates its lanes.
"""

import datetime as dt
import math
import re
from collections.abc import Callable
from collections.abc import Iterable
from collections.abc import Mapping
from typing import NamedTuple

import yaml

from doit import allocate
from doit import evidence
from doit import focus
from doit import journal
from doit import piles as pile_rules
from doit.actor import machine_name
from doit.allocate import WEEK_DAYS
from doit.allocate import balance
from doit.allocate import projected_days_until_due
from doit.cadence import parse_cadence
from doit.journal import checkoff_equivalent
from doit.journal import days_since
from doit.journal import latest_occurrence
from doit.journal import new_id
from doit.render import first_sentence
from doit.render import join_context
from doit.render import span_text
from doit.window import Bounds
from doit.window import Refused
from doit.window import first_instant
from doit.window import span_or_refuse

# The loader for every document a person edits: libyaml's where PyYAML was built
# with it, as its wheels are, because the service parses each document on every
# view and the pure-Python loader is several times slower.
try:
    from yaml import CSafeLoader as SafeLoader
except ImportError:
    from yaml import SafeLoader  # type: ignore[assignment]

# How many of its own intervals a pursuit goes quiet for before it reads as dormant.
DORMANT_INTERVALS = 3

# How far ahead a countdown is named above the draw.
CONTEXT_COUNTDOWN_DAYS = 14

DRAW_SIZE = 5

# The note on a reset doit wrote itself the first time it read a pursuit, which
# tells it apart from one someone ran.
FIRST_SEEN = 'first seen'

# The note on a reset doit wrote because a pursuit moved between counting
# occurrences and counting minutes, where no balance carries across.
UNIT_CHANGED = 'unit changed'

# How many names the one-line standing summary spells out before counting the
# rest. It is a glance rather than a report, and a line that wraps is one nobody
# reads to the end.
STANDING_NAMES = 4

# A counted pursuit's pace is whole days and nothing else. A week or a month
# reads naturally and invites `1w2d` and `3.5d`, which no reader checks twice.
DAYS_CADENCE = re.compile(r'[1-9]\d*d')

# How many of a resolve's rows a pursuit offers where it declares no
# `choices_shown` — enough to choose between, few enough that five pursuits stay one screen.
CANDIDATE_ROWS = 3

# The window `pursuits drift` reads when given neither --since nor --until.
DRIFT_SINCE = '90d'

# Fields a pursuit may declare. Anything else is a typo, and a typo in this
# file fails silently, allocating attention by a number nobody wrote.
KNOWN_FIELDS = {
    'description',
    'delay_cost',
    'reason',
    'cadence',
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
    'weekly_minutes',
    'groups',
    'notes',
}

# Fields an item under a heading's `groups` may declare. An item carries no pace, because the
# heading's one pace says when something is due and any item done pays it.
HEADING_ITEM_FIELDS = {'description', 'command', 'evidence', 'evidence_time', 'evidence_items', 'evidence_where'}

# Fields a heading refuses. Its choices are its items, so it resolves nothing and acts on
# nothing, and each item reads its own evidence. An app reports days and never how long, so a
# heading counts occurrences.
HEADING_REFUSES = (
    'resolve',
    'resolve_where',
    'label',
    'id',
    'items',
    'context',
    'detail',
    'view',
    'on_log',
    'evidence',
    'evidence_time',
    'evidence_items',
    'evidence_where',
    'weekly_minutes',
)

# How many of a heading's items `doit next` shows where it declares no `choices_shown`: the one
# offered, the item of the group done longest ago that was done longest ago.
HEADING_SHOWN = 1

# What a heading's choices are read from, as a resolve's backend names its app.
HEADING_BACKEND = 'groups'

READ_KEYS = {'app', 'path', 'query'}
READ_FORM = '{app: <name>, path: /<route>, query: {<parameter>: <value>}}'

# The register an edit opens where none is held. A comment above an entry is
# kept as that entry's notes, and `doit pursuits create --help` says what each
# field means.
TEMPLATE = """\
pursuits:
  # One task off the list every three days, completed in life as it is logged.
  chores:
    description: The next thing on the task list
    cadence: 3d
    resolve: {app: life, path: /tasks, query: {limit: 3}}
    label: name
    id: id
    context: category
    view: life tasks show {id}
    on_log: life tasks complete {id}
    evidence: {app: life, path: /tasks, query: {status: completed}}
    evidence_time: complete_date

  # Two hours a week of whichever book is being read.
  read-library:
    description: A book already on the shelf
    weekly_minutes: 120
    resolve: {app: life, path: /books, query: {progress: reading}}
    label: title
    context: author

  # Three hours a week, and falling behind costs half again what the rest do.
  study-computer-science:
    description: The current section of the CS track
    delay_cost: 1.5
    weekly_minutes: 180
    resolve: {app: learning, path: /overview}
    items: in_progress_resources
    label: title
    detail: notes
"""


class RegisterError(Exception):
    """A pursuits file that cannot be trusted to allocate attention correctly."""


def parse_register(text: str, where: object) -> dict:
    """The register's YAML as a mapping, refused with ``where`` named where it is not one."""
    try:
        document = yaml.load(text, Loader=SafeLoader) or {}
    except yaml.YAMLError as error:
        mark = getattr(error, 'problem_mark', None)
        at = f' at line {mark.line + 1}, column {mark.column + 1}' if mark is not None else ''
        raise RegisterError(f'{where}: not valid YAML{at}: {getattr(error, "problem", None) or error}') from error
    if not isinstance(document, dict):
        raise RegisterError(f'{where}: must be a mapping with a `pursuits` key, not {type(document).__name__}')
    return document


def read_fault(declaration: object) -> str:
    """What stops the service making a `resolve` or `evidence` read, or '' where nothing does."""
    if isinstance(declaration, str):
        return 'is a read the service makes, not a command'
    if not isinstance(declaration, dict) or not declaration.get('app') or not str(declaration.get('path', '')).startswith('/'):
        return 'must name an app and a path starting with /'
    unknown = set(declaration) - READ_KEYS
    if unknown:
        return f'has unknown key(s) {", ".join(sorted(unknown))}'
    if not isinstance(declaration.get('query') or {}, dict):
        return 'has a query that is not a mapping of parameter to value'
    return ''


def pursuits_from_document(document: dict, where: object) -> dict:
    """The `pursuits:` block of a parsed register, validated. Raises rather than guessing at a malformed entry.

    Every failure here is silent misallocation if it were tolerated: a delay
    cost of 0 would drop a pursuit from the order with nobody told, a misspelled
    field would be ignored, and either way the tool would confidently offer the
    wrong things for months. The register has to be right or refuse to run.
    """
    pursuits = document.get('pursuits') or {}
    if not isinstance(pursuits, dict):
        raise RegisterError(f'{where}: `pursuits` must be a mapping of name to settings')

    for name, config in pursuits.items():
        if not isinstance(config, dict):
            raise RegisterError(f'{name}: must be a mapping of settings, not {type(config).__name__}')
        if 'weight' in config:
            raise RegisterError(
                f'{name}: weight is replaced by delay_cost, what falling behind on this costs against the rest. '
                'It is a number above 0, and 1 where it is left out'
            )
        unknown = set(config) - KNOWN_FIELDS
        if unknown:
            # The accepted set is named because this is the one error a register
            # written against an older schema hits, and every pursuits command
            # goes dark until the file is edited. A reader who can see
            # `weekly_minutes` in the list can fix `minutes` without leaving the
            # terminal; one told only what is wrong cannot.
            raise RegisterError(f'{name}: unknown field(s) {", ".join(sorted(unknown))}. Accepted: {", ".join(sorted(KNOWN_FIELDS))}')
        for read in ('resolve', 'evidence'):
            if config.get(read) and (fault := read_fault(config[read])):
                raise RegisterError(f'{name}: {read} {fault}. Write it as {READ_FORM}')
        cadence = config.get('cadence')
        minutes = config.get('weekly_minutes')
        if cadence is not None and minutes is not None:
            raise RegisterError(f'{name}: declare cadence or weekly_minutes, not both — a pace is one or the other')
        if not paced(config) and config.get('delay_cost') is not None:
            # A forgotten pace leaves exactly this shape. Read as tracked, the
            # pursuit would leave the order and nothing would say so.
            raise RegisterError(
                f'{name}: with no pace this is tracked and never offered, so it takes no delay_cost. '
                'Add a pace (cadence: 3d or weekly_minutes: 120), or remove the delay_cost'
            )
        cost = config.get('delay_cost')
        if cost is not None and (not isinstance(cost, int | float) or isinstance(cost, bool) or not math.isfinite(cost) or cost <= 0):
            raise RegisterError(f'{name}: delay_cost must be a number above 0; a pursuit wanted out of the order is paused')
        for text in ('reason', 'notes'):
            if config.get(text) is not None and not isinstance(config[text], str):
                raise RegisterError(f'{name}: {text} must be text')
        if cadence is not None and not DAYS_CADENCE.fullmatch(str(cadence).strip()):
            raise RegisterError(f'{name}: cadence is a whole number of days, like 3d or 9d')
        if minutes is not None and (not isinstance(minutes, int) or isinstance(minutes, bool) or minutes <= 0):
            raise RegisterError(f'{name}: weekly_minutes must be a positive whole number')
        shown = config.get('choices_shown')
        if shown is not None and (not isinstance(shown, int) or isinstance(shown, bool) or shown <= 0):
            raise RegisterError(f'{name}: choices_shown must be a positive whole number')
        if shown is not None and not config.get('resolve') and not config.get('groups'):
            raise RegisterError(f'{name}: choices_shown needs resolve or groups — there are no choices to show without one')
        if 'groups' in config:
            heading_fault(name, config)
        if minutes is not None and config.get('evidence'):
            raise RegisterError(
                f'{name}: weekly_minutes is paid by `doit pursuits log --minutes` only — an app reports days, never how long'
            )
        if config.get('until') and not isinstance(config['until'], dt.date):
            raise RegisterError(f'{name}: until must be a date (YYYY-MM-DD)')
        if config.get('on_log') and not config.get('resolve'):
            raise RegisterError(f'{name}: on_log needs resolve — there is no item to act on without it')
        if (config.get('context') or config.get('detail')) and not config.get('label'):
            raise RegisterError(f'{name}: context and detail read fields off the resolved row, so they need label')
        if config.get('view') and not config.get('resolve'):
            raise RegisterError(f'{name}: view needs resolve — there is no item to look at without it')
    return pursuits


def heading_fault(name: str, config: dict) -> None:
    """Refuse a heading whose `groups` would offer something nobody declared.

    An item id is what `doit pursuits log --item` names and what the journal
    records, so one id names one item across every group.
    """
    groups = config['groups']
    if not isinstance(groups, dict) or not groups:
        raise RegisterError(f'{name}: groups must be a mapping of group name to its items')
    if config.get('cadence') is None:
        raise RegisterError(f'{name}: a heading needs a cadence, its one pace, which any item done pays')
    if refused := [field for field in HEADING_REFUSES if config.get(field) is not None]:
        raise RegisterError(
            f'{name}: a heading takes no {", ".join(refused)}; its choices are its items, and each item reads its own evidence'
        )
    seen: dict[str, str] = {}
    for group, items in groups.items():
        if not isinstance(items, dict) or not items:
            raise RegisterError(f'{name}: group {group} must be a mapping of item id to its settings')
        for item_id, item in items.items():
            where = f'{name}: {group}.{item_id}'
            if item_id in seen:
                raise RegisterError(f'{where}: {seen[item_id]} already declares the item {item_id}, and --item names one item')
            seen[item_id] = str(group)
            if not isinstance(item, dict):
                raise RegisterError(f'{where}: must be a mapping of settings, not {type(item).__name__}')
            unknown = set(item) - HEADING_ITEM_FIELDS
            if unknown:
                raise RegisterError(
                    f'{where}: unknown field(s) {", ".join(sorted(unknown))}. Accepted: {", ".join(sorted(HEADING_ITEM_FIELDS))}'
                )
            for text in ('description', 'command'):
                if item.get(text) is not None and not isinstance(item[text], str):
                    raise RegisterError(f'{where}: {text} must be text')
            if not item.get('description'):
                raise RegisterError(f'{where}: description is required, the line `doit next` shows')
            if item.get('evidence') and (fault := read_fault(item['evidence'])):
                raise RegisterError(f'{where}: evidence {fault}. Write it as {READ_FORM}')
            if item.get('evidence') and not item.get('evidence_time'):
                raise RegisterError(f'{where}: evidence needs evidence_time, the field saying when each row happened')


def refuse_forecast_block(text: str, tracked_budget: int | None) -> None:
    """Refuse a save of the register whose text declares a `forecast` block, naming the block's lines.

    The tracked week holds the forecast's day, so nothing reads the block. A
    read of the register passes it, because a register saved before the
    tracked week still holds one, and PyYAML keeps no comments to rewrite that
    text with. A save is where the person is editing the text, so the save
    names the lines to delete.

    ``tracked_budget`` is the tracked week's `budget_minutes`. Where it holds
    one, the refusal states it, because a `doit tracked-week set` since the
    migration may have moved it past the block's value. Only where it holds
    none does the refusal offer the block's value to set.
    """
    try:
        node = yaml.compose(text, Loader=SafeLoader)
    except yaml.YAMLError:
        return
    if not isinstance(node, yaml.MappingNode):
        return
    for key, value in node.value:
        if isinstance(key, yaml.ScalarNode) and key.value == 'forecast':
            first, last = key.start_mark.line + 1, last_line_of(value)
            lines, them = (f'line {first}', 'it') if first == last else (f'lines {first} to {last}', 'them')
            block = parse_register(text, 'pursuits').get('forecast')
            declared = block.get('budget_minutes') if isinstance(block, dict) else None
            refused = f"the forecast block at {lines} declares the forecast's day, which the tracked week holds. Delete {them}."
            if tracked_budget is not None:
                raise RegisterError(
                    f'{refused} The tracked week takes {tracked_budget} minutes a day as free, '
                    'and `doit tracked-week set --budget-minutes <minutes>` changes it'
                )
            if isinstance(declared, int) and not isinstance(declared, bool) and declared > 0:
                raise RegisterError(
                    f'{refused} The tracked week states no budget, so a forecast takes the default. '
                    f"To take the block's {declared} minutes, run `doit tracked-week set --budget-minutes {declared}`"
                )
            raise RegisterError(
                f'{refused} The tracked week states no budget, so a forecast takes the default, '
                'and `doit tracked-week set --budget-minutes <minutes>` sets one'
            )


def last_line_of(node: yaml.Node) -> int:
    """The line, counted from 1, that a YAML node's last character sits on."""
    while isinstance(node, yaml.MappingNode | yaml.SequenceNode) and node.value:
        last = node.value[-1]
        node = last[1] if isinstance(last, tuple) else last
    end = node.end_mark
    return end.line + (1 if end.column else 0)


def piles_from_document(document: dict, pursuits: dict, where: object) -> dict:
    """The register's `piles:` block, validated: each pile names an adapter the service reads, and a limit of rows.

    A skip and a focus name a pile as they name a pursuit, so a name that both
    blocks declare is refused. An adapter with no read in the service is
    refused here, so a document naming one is never saved.
    """
    piles = document.get('piles') or {}
    if not isinstance(piles, dict):
        raise RegisterError(f'{where}: `piles` must be a mapping of name to settings')
    for name, config in piles.items():
        if not isinstance(config, dict):
            raise RegisterError(f'pile {name}: must be a mapping of settings, not {type(config).__name__}')
        unknown = set(config) - pile_rules.FIELDS
        if unknown:
            raise RegisterError(
                f'pile {name}: unknown field(s) {", ".join(sorted(unknown))}. Accepted: {", ".join(sorted(pile_rules.FIELDS))}'
            )
        if name in pursuits:
            raise RegisterError(f'pile {name}: a pursuit has the same name, and a skip or a focus names one row')
        adapter = config.get('adapter')
        if not adapter:
            raise RegisterError(f'pile {name}: adapter is required, one of {", ".join(pile_rules.ADAPTERS)}')
        if adapter not in pile_rules.ADAPTERS:
            raise RegisterError(
                f'pile {name}: the service has no read for the {adapter} adapter; it reads {", ".join(pile_rules.ADAPTERS)}'
            )
        limit = config.get('limit')
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 0:
            raise RegisterError(f'pile {name}: limit is how many rows may wait before the pile is owed, a whole number 0 or more')
        cost = config.get('delay_cost')
        if cost is not None and (not isinstance(cost, int | float) or isinstance(cost, bool) or not math.isfinite(cost) or cost <= 0):
            raise RegisterError(f'pile {name}: delay_cost must be a number above 0; a pile wanted out of the order is skipped')
        for text in ('description', 'command', 'notes'):
            if config.get(text) is not None and not isinstance(config[text], str):
                raise RegisterError(f'pile {name}: {text} must be text')
    return piles


# Keys a cycle may declare. Refused otherwise, for the reason a pursuit's are.
CYCLE_FIELDS = {'name', 'until', 'cadence', 'notes'}


class Cycle(NamedTuple):
    """A stretch of time that holds some pursuits to a tighter cadence, through its last day."""

    name: str
    until: dt.date
    cadence: dict[str, str]


def cycles_from_document(document: dict, pursuits: dict, where: object) -> list[Cycle]:
    """The register's `cycles:` list, validated against the pursuits it names.

    A cycle tightens cadences until its `until` date, then lapses by itself.
    Nothing in `pursuits:` is edited to start one or put back to end one, so the
    base register stands throughout. It carries no target and no count against
    one.

    A cadence override needs a pursuit that already counts occurrences. Moving a
    timed pursuit onto a cadence changes its unit, and that restarts its balance.
    A `multiply` is refused, and the refusal names `doit focus set`, which sets
    an emphasis for a while.
    """
    declared = document.get('cycles') or []
    if not isinstance(declared, list):
        raise RegisterError(f'{where}: `cycles` must be a list, each entry with a name and an until date')
    cycles: list[Cycle] = []
    for entry in declared:
        if not isinstance(entry, dict) or not isinstance(entry.get('name'), str) or not entry['name']:
            raise RegisterError(f'{where}: every cycle is a mapping with a name')
        name = entry['name']
        if any(cycle.name == name for cycle in cycles):
            raise RegisterError(f'cycle {name}: another cycle has the same name, and each is a record kept by its name')
        if entry.get('notes') is not None and not isinstance(entry['notes'], str):
            raise RegisterError(f'cycle {name}: notes must be text')
        if 'multiply' in entry:
            raise RegisterError(f'cycle {name}: a cycle takes no multiply; a focus sets each emphasis with `{focus.SET_USAGE}`')
        unknown = set(entry) - CYCLE_FIELDS
        if unknown:
            raise RegisterError(f'cycle {name}: unknown key(s) {", ".join(sorted(unknown))}. Accepted: {", ".join(sorted(CYCLE_FIELDS))}')
        until = entry.get('until')
        if not isinstance(until, dt.date) or isinstance(until, dt.datetime):
            raise RegisterError(f'cycle {name}: until must be a date (YYYY-MM-DD), the last day the cycle runs')
        cadence = entry.get('cadence') or {}
        if not isinstance(cadence, dict):
            raise RegisterError(f'cycle {name}: cadence is a mapping of pursuit to value')
        for pursuit, days in cadence.items():
            if pursuit not in pursuits:
                raise RegisterError(f'cycle {name}: {pursuit} is not a pursuit in the register')
            if pursuits[pursuit].get('cadence') is None:
                raise RegisterError(f'cycle {name}: cadence.{pursuit} overrides a cadence, and {pursuit} declares none')
            if not DAYS_CADENCE.fullmatch(str(days).strip()):
                raise RegisterError(f'cycle {name}: cadence.{pursuit} is a whole number of days, like 3d or 9d')
        cycles.append(Cycle(name, until, {pursuit: str(days).strip() for pursuit, days in cadence.items()}))
    return cycles


def checked_register(document: dict, where: object) -> tuple[dict, dict, list[Cycle]]:
    """A register's pursuits, piles and cycles, each validated against the others, or a RegisterError naming the first fault.

    Every write of a pursuit, pile or cycle checks the whole register it would
    leave, because a cycle names its pursuits and a pile may not share a
    pursuit's name.
    """
    found = pursuits_from_document(document, where)
    piles, cycles = piles_from_document(document, found, where), cycles_from_document(document, found, where)
    for label, names in (('', found), ('pile ', piles), ('cycle ', [cycle.name for cycle in cycles])):
        if slashed := next((name for name in names if '/' in str(name)), None):
            raise RegisterError(f'{label}{slashed}: a name holds no /, because each record is set and removed at a path ending in its name')
    return found, piles, cycles


def register_from_records(pursuits: dict[str, dict], piles: dict[str, dict], cycles: dict[str, dict]) -> dict:
    """The register that the records hold, in the register's order, typed as a YAML read of its text types it.

    Each record's settings are JSON, so an `until` arrives as its ISO text and
    goes back to a date. A cycle's name is its record's key, and its entry
    carries it, as the register's `cycles:` list does.
    """
    return {
        'pursuits': {name: typed(settings) for name, settings in pursuits.items()},
        'piles': {name: dict(settings) for name, settings in piles.items()},
        'cycles': [{'name': name, **typed(settings)} for name, settings in cycles.items()],
    }


def typed(settings: dict) -> dict:
    """A record's settings with an ISO `until` read back as a date. Any other `until` stays, for the check to refuse."""
    until = settings.get('until')
    if not isinstance(until, str):
        return dict(settings)
    try:
        return {**settings, 'until': dt.date.fromisoformat(until)}
    except ValueError:
        return dict(settings)


def running_cycles(cycles: list[Cycle], today: dt.date) -> list[Cycle]:
    """The cycles in force on ``today``, which includes each one's `until` day."""
    return [cycle for cycle in cycles if today <= cycle.until]


def delay_cost(config: dict) -> float:
    """What falling behind on a pursuit costs against the others: its declared delay cost, or 1."""
    return float(config.get('delay_cost') or 1.0)


def cycle_paced(name: str, config: dict, running: list[Cycle]) -> dict:
    """A pursuit's config with the shortest cadence any running cycle holds it to.

    The shortest, because each override is a floor somebody asked for, and only
    the tightest meets every one of them.
    """
    overrides = [cycle.cadence[name] for cycle in running if name in cycle.cadence]
    if not overrides:
        return config
    return {**config, 'cadence': min(overrides, key=parse_cadence)}


def term_ended(config: dict, today: dt.date) -> bool:
    """Whether a time-boxed pursuit is past its `until` date.

    A date as YAML reads it, or the ISO text the service sends the register in.
    """
    until = config.get('until')
    if not until:
        return False
    if isinstance(until, str):
        until = dt.date.fromisoformat(until)
    return bool(until < today)


def is_active(config: dict, today: dt.date) -> bool:
    """A paced pursuit, unpaused and in its term. Paused, term-ended and tracked ones stay in the file but out of the order."""
    return paced(config) and not config.get('paused') and not term_ended(config, today)


def paced(config: dict) -> bool:
    """Whether a pursuit declares a pace. One that does not is tracked."""
    return config.get('cadence') is not None or config.get('weekly_minutes') is not None


def is_tracked(config: dict, today: dt.date) -> bool:
    """A pursuit with no pace, unpaused and in its term: read and shown as done, never due or offered."""
    return not paced(config) and not config.get('paused') and not term_ended(config, today)


def watched(pursuits: dict, today: dt.date) -> dict:
    """Every pursuit whose app is asked and whose done is shown: the active ones and the tracked ones.

    Decided here and nowhere else, so the state build and `doit pursuits evidence`
    ask the same apps and show the same pursuits.
    """
    return {name: config for name, config in pursuits.items() if is_active(config, today) or is_tracked(config, today)}


def is_timed(config: dict) -> bool:
    """Whether a pursuit is measured in minutes. Declaring weekly minutes is the only thing that makes it so."""
    return bool(config.get('weekly_minutes'))


def writes_through(config: dict) -> bool:
    """Whether a pursuit's log completes one of its choices in another app, so a log is about one specific choice."""
    return bool(config.get('resolve') and config.get('on_log'))


def is_heading(config: dict) -> bool:
    """Whether a pursuit is a heading: one pace over the items its `groups` declare, which any item done pays."""
    return bool(config.get('groups'))


def heading_done_at(name: str, config: dict, records: list[dict], seen: dict[str, dt.datetime]) -> dict[str, dt.datetime]:
    """When each of a heading's items was last done: the later of the newest log naming it and its app's newest row."""
    typed: dict[str, dt.datetime] = {}
    for record in records:
        named = record.get('item') if record.get('event') == journal.Event.DONE else None
        item_id = named.get('id') if isinstance(named, dict) else None
        when = journal.occurred(record)
        if item_id and when is not None and (item_id not in typed or when > typed[item_id]):
            typed[item_id] = when
    observed = {item_id: seen[key] for item_id in evidence.heading_items(config) if (key := evidence.item_key(name, item_id)) in seen}
    return evidence.merged(typed, observed)


def heading_last_done(name: str, config: dict, seen: dict[str, dt.datetime]) -> dt.datetime | None:
    """The newest row any of a heading's items' apps reported, or None where none did or it is no heading."""
    found = [seen[key] for item_id in evidence.heading_items(config) if (key := evidence.item_key(name, item_id)) in seen]
    return max(found, default=None)


def heading_days(name: str, config: dict, seen_days: dict[str, list[dt.date]]) -> list[dt.date]:
    """Every day an app reported one of a heading's items, so each such day pays the heading once."""
    days: set[dt.date] = set()
    for item_id in evidence.heading_items(config):
        days.update(seen_days.get(evidence.item_key(name, item_id), []))
    return sorted(days)


def heading_choices(groups: dict, done_at: dict[str, dt.datetime]) -> list[dict]:
    """The group done longest ago first, then within it the item done longest ago.

    The heading splits its one pace level by level, as Slurm's Fair Tree splits
    shares by usage. An item never done sorts at EARLIEST_INSTANT, and a tie
    keeps the register's declared order, so the first never-done item is offered
    until it is done. The order moves on what was done and never on what was
    offered, because the heading exists to bring back what goes undone.
    """

    def last(items: dict) -> dt.datetime:
        return max((done_at.get(item_id, EARLIEST_INSTANT) for item_id in items), default=EARLIEST_INSTANT)

    ordered = sorted(groups, key=lambda group: last(groups[group]))
    return [
        {
            'id': item_id,
            'group': group,
            'description': groups[group][item_id]['description'],
            'command': groups[group][item_id].get('command'),
            'done_at': done_at[item_id].isoformat() if item_id in done_at else None,
        }
        for group in ordered
        for item_id in sorted(groups[group], key=lambda item_id: done_at.get(item_id, EARLIEST_INSTANT))
    ]


def heading_state(name: str, config: dict, records: list[dict], seen: dict[str, dt.datetime], errors: dict[str, str]) -> dict:
    """A heading as the state carries it: the item offered, and every item in the order offered with its last done and failed read."""
    choices = heading_choices(config['groups'], heading_done_at(name, config, records, seen))
    items = [{**choice, 'error': errors.get(evidence.item_key(name, choice['id']))} for choice in choices]
    return {'offered': items[0]['id'] if items else None, 'items': items}


def heading_entry(name: str, state: dict, *, every: bool = False) -> dict:
    """A heading's items as a resolve's entry, a choice each in the order offered, cut to what `doit next` shows unless ``every``.

    `doit pursuits log --item` and a desk panel pick name a choice of this entry,
    so the log check asks for ``every`` and any item can be logged.
    """
    items = ((state.get('headings') or {}).get(name) or {}).get('items') or []
    choices = [
        {
            'label': item['description'],
            'id': item['id'],
            'context': item.get('command') or '',
            'detail': '',
            'view': '',
            'raw': item,
        }
        for item in items
    ]
    shown = choices if every else choices[: (state['pursuits'].get(name) or {}).get('choices_shown') or HEADING_SHOWN]
    return {'pursuit': name, 'candidates': len(choices), 'backend': HEADING_BACKEND, 'choices': shown}


def heading_entries(state: dict, names: Iterable[str]) -> dict[str, dict]:
    """The entry of each heading among ``names``, built from the state rather than read from an app."""
    return {name: heading_entry(name, state) for name in names if name in (state.get('headings') or {})}


def heading_failures(state: dict, name: str) -> list[str]:
    """Each of a heading's items whose last read failed, as `<item>: <why>`, so its row shows the failure."""
    items = ((state.get('headings') or {}).get(name) or {}).get('items') or []
    return [f'{item["id"]}: {item["error"]}' for item in items if item.get('error')]


def failed_reads(errors: dict, headings: dict, name: str) -> list[str]:
    """Why a pursuit's count is short: the failed read of its evidence in ``errors``, and of each item of its heading."""
    return [*filter(None, [errors.get(name)]), *heading_failures({'headings': headings}, name)]


def declared_minutes(register: dict) -> dict[str, float]:
    """Every timed pursuit's minutes a week, over the whole register rather than the active set.

    `drift` keeps a row for a pursuit paused mid-window, and its history was
    logged in minutes. Scoping this to the active set would report that history
    as a count of entries.
    """
    return {name: float(config['weekly_minutes']) for name, config in register.items() if is_timed(config)}


# Where a record's time does not parse, it sorts before every dated one.
EARLIEST_INSTANT = dt.datetime.min.replace(tzinfo=dt.UTC)


def usual_minutes(register: dict, records: list[dict]) -> dict[str, float | None]:
    """Each timed pursuit's most often logged minutes, the latest breaking a tie, or None where no entry kept minutes.

    None rather than a default, because a default offered and logged would enter
    the journal as a measurement.
    """
    timed = declared_minutes(register)
    done = [record for record in records if record.get('event') == journal.Event.DONE and record.get('pursuit') in timed]
    # Ranked by (times logged, position of the latest), so the newer of two equal counts wins.
    ranked: dict[str, dict[float, tuple[int, int]]] = {name: {} for name in timed}
    for position, record in enumerate(sorted(done, key=lambda record: journal.occurred(record) or EARLIEST_INSTANT)):
        minutes = journal.recorded_minutes(record)
        if minutes is not None:
            amounts = ranked[record['pursuit']]
            amounts[minutes] = (amounts.get(minutes, (0, 0))[0] + 1, position)
    return {name: max(amounts, key=amounts.__getitem__, default=None) for name, amounts in ranked.items()}


def pace(config: dict) -> tuple[float, float]:
    """A pursuit's interval in days and the size of one checkoff, from the pace it declares.

    A timed pursuit asks for its weekly minutes once a week. A counted one asks
    for one occurrence per cadence. One declaring neither has no schedule, which
    every view already renders as owing nothing.
    """
    minutes = config.get('weekly_minutes')
    if minutes:
        return WEEK_DAYS, float(minutes)
    return float(parse_cadence(config.get('cadence') or '')) or math.inf, 1.0


def records_by_pursuit(records: list[dict]) -> dict[str, list[dict]]:
    """The journal indexed by pursuit, so one state build is one pass over it.

    :mod:`doit.forecast` calls :func:`build_state` thousands of times against a
    journal it is growing as it goes, and a scan per pursuit per simulated day is
    what turns a reading into a wait.
    """
    found: dict[str, list[dict]] = {}
    for record in records:
        found.setdefault(str(record.get('pursuit')), []).append(record)
    return found


def first_sightings(active: dict, records: list[dict], intervals: dict[str, float], now: dt.datetime, machine: str) -> list[dict]:
    """A reset for every active pursuit the journal has never zeroed, for the caller to write.

    Without a recorded start the origin is derived from now, moves with the
    clock, and asks for exactly one checkoff on every run — a pursuit that reads
    `due today` forever. The first build to read a pursuit is the earliest moment
    doit can know it exists, so the start is pinned then, one interval back: a
    pursuit was declared because it is wanted, so it opens one checkoff owed.
    """
    zeroed = {record.get('pursuit') for record in records if record.get('event') == journal.Event.RESET}
    found = []
    for name in active:
        if name in zeroed:
            continue
        interval = intervals[name]
        opened = now if math.isinf(interval) else now - dt.timedelta(days=interval)
        extra = {'occurred_at': opened.isoformat(), 'note': FIRST_SEEN}
        found.append(new_record(journal.Event.RESET, name, None, extra, now=now, machine=machine))
    return found


class Pace(NamedTuple):
    """The interval and checkoff size a pace record set, and whether the pursuit counted minutes."""

    interval: float
    size: float
    timed: bool


def pace_of_record(record: dict) -> Pace | None:
    """The pace one record set, or None where the register asked for nothing from then."""
    interval, size = record.get('interval_days'), record.get('checkoff_size')
    if isinstance(interval, bool) or isinstance(size, bool) or not isinstance(interval, int | float) or not isinstance(size, int | float):
        return None
    return Pace(float(interval), float(size), bool(record.get('timed')))


def pace_records(records: list[dict]) -> list[tuple[dt.datetime, dict]]:
    """Every pace record among ``records`` with the moment it took effect, oldest first."""
    stamped = []
    for record in records:
        if record.get('event') != journal.Event.PACE:
            continue
        when = journal.occurred(record)
        if when is not None:
            stamped.append((when, record))
    stamped.sort(key=lambda item: item[0])
    return stamped


def pace_changes(
    pursuits: dict,
    active: dict,
    records: list[dict],
    now: dt.datetime,
    machine: str,
    covered: Iterable[str] = (),
    goal_ends: Mapping[str, dt.datetime] | None = None,
) -> list[dict]:
    """The pace each pursuit asks for wherever the journal last recorded another, for the caller to write.

    A pursuit a goal ``covered`` gets no record, because the goal's period asks
    of it rather than its own pace. Once the goal ends, the first build writes
    its own pace where the journal holds another. That record takes effect at
    the goal's end in ``goal_ends``, where the end is newer than the pursuit's
    newest record. A pace edited while the goal ran is then priced from the
    end, not from whenever doit next reads it.

    The register says only what is asked from now on, so a pace read off it alone
    reprices every day back to the zero point whenever it is edited. Recording
    each pace as doit first reads it keeps every span at the pace that was in
    force over it. A pursuit outside the active set — paused, past its term,
    tracked or gone from the register — is recorded as asking
    nothing, which is what keeps a pause from being billed when it ends.

    A change is written only where the register disagrees with the newest record
    from any machine and with the newest this machine wrote. The second test
    stops two machines whose registers differ from each writing its own pace on
    every run, because each finds its own pace already recorded. A machine reading a
    register that has not synced yet still writes the old pace once, and the
    hours until it catches up are priced at it.

    Moving between counting occurrences and counting minutes also writes a reset.
    A balance in one unit cannot carry into the other.

    ``machine`` is the writer the records will carry, which is what the second
    test reads.
    """
    newest: dict[str, Pace | None] = {}
    newest_at: dict[str, dt.datetime] = {}
    mine: dict[str, Pace | None] = {}
    counted: dict[str, Pace] = {}
    for when, record in pace_records(records):
        name, said = str(record.get('pursuit')), pace_of_record(record)
        newest[name], newest_at[name] = said, when
        if record.get('machine') == machine:
            mine[name] = said
        if said is not None:
            counted[name] = said
    weekly = declared_minutes(pursuits)
    paced_by_goals = set(covered)
    written = []
    for name in sorted(set(pursuits) | set(newest)):
        if name in paced_by_goals:
            continue
        current = None
        if name in active:
            interval, size = pace(active[name])
            current = Pace(interval, size, name in weekly)
        if name not in newest:
            if current is None:
                continue
        elif current == newest[name] or (name in mine and current == mine[name]):
            continue
        ended = (goal_ends or {}).get(name)
        at = ended if ended is not None and newest_at.get(name, EARLIEST_INSTANT) < ended <= now else now
        if current is not None and name in counted and counted[name].timed != current.timed:
            extra = {'occurred_at': at.isoformat(), 'note': UNIT_CHANGED}
            written.append(new_record(journal.Event.RESET, name, None, extra, now=now, machine=machine))
        fields: dict[str, float | bool | None] = {'interval_days': None, 'checkoff_size': None, 'timed': None}
        if current is not None:
            fields = {'interval_days': current.interval, 'checkoff_size': current.size, 'timed': current.timed}
        written.append(new_record(journal.Event.PACE, name, None, {'occurred_at': at.isoformat(), **fields}, now=now, machine=machine))
    return written


def zero_resets(records: list[dict]) -> dict[str, dt.datetime]:
    """Each pursuit's zero point as the journal states it.

    The newest reset someone ran wins. A first sighting stands only where there is
    no such reset, and then the earliest one does. A machine behind on sync
    writes its own sighting on its first read, later than one already merged, and
    taking the newer would drop every payment made between the two.
    """
    ran = latest_occurrence([record for record in records if record.get('note') != FIRST_SEEN], journal.Event.RESET)
    seen: dict[str, dt.datetime] = {}
    for record in records:
        if record.get('event') != journal.Event.RESET or record.get('note') != FIRST_SEEN:
            continue
        name = record.get('pursuit')
        when = journal.occurred(record)
        if name and when is not None and (name not in seen or when < seen[name]):
            seen[name] = when
    return {**seen, **ran}


def zero_point(reset: dt.datetime | None, now: dt.datetime, interval: float) -> dt.datetime:
    """When a pursuit's balance starts counting: its last reset.

    A reset sets it, either `doit pursuits reset` or the one
    :func:`record_first_sightings` writes. Records handed in without one — a
    forecast replaying a journal, a test — fall back to a single interval back,
    which is one checkoff owed at every moment it is asked.

    Nothing about a payment may move this. Deriving the origin from the oldest
    thing on record does exactly that, and in the wrong direction — a backdated
    log drags the origin behind itself, so the schedule bills for the whole span
    it opened up and the entry credits one checkoff against it. Recording that
    you did the thing then increases what you owe.
    """
    return reset if reset is not None else now - dt.timedelta(days=0.0 if math.isinf(interval) else interval)


def zero_point_after_goals(own: dt.datetime, goal_end: dt.datetime | None) -> dt.datetime:
    """A pursuit's zero point with its goals counted: ``own``, or its latest goal's end where that is later.

    ``own`` is where the journal's reset puts it. ``goal_end`` is when the
    pursuit's latest goal stopped pacing it, as :class:`PursuitPacing` holds it.
    A goal's end is the one other thing that moves a zero point. It writes
    nothing to the journal, so a goal that lapses and one that is ended move it
    alike. A reset after the end still wins.
    """
    return own if goal_end is None else max(own, goal_end)


def completed_since(records: list[dict], app_days: list[dt.date], now: dt.datetime, origin: dt.datetime, minutes: float | None) -> float:
    """Everything done since ``origin``, in the pursuit's own unit.

    A typed entry contributes the duration it carries on a timed pursuit, and one
    whole checkoff on a counted one — so an hour typed as four fragments and an
    hour typed once pay the same amount off the balance, and no fragment can
    strand.

    A day an app reports is one occurrence whatever happened inside it, which is
    what keeps a backend emitting a row per task from outrunning one emitting a
    row per session. An app day the journal carries is one act reported by both
    records, so it counts once, even where the typed entry is dated before
    ``origin``. A timed pursuit takes no app days: an app says which day, never
    how long, and the loader refuses one that declares evidence.
    """
    size = minutes or 1.0
    typed = [record for record in records if record.get('event') == journal.Event.DONE]
    typed_days = {journal.local_day(record, now) for record in typed} if app_days else set()
    paid = 0.0
    for record in typed:
        when = journal.occurred(record)
        if when is not None and when >= origin:
            paid += checkoff_equivalent(record, minutes) * size
    opened = origin.astimezone(now.tzinfo).date()
    return paid + sum(1.0 for day in app_days if day >= opened and day not in typed_days)


def done_within(records: list[dict], app_days: list[dt.date], bounds: Bounds, minutes: float | None, now: dt.datetime) -> float:
    """What a pursuit's own records hold as done inside ``bounds``, in its unit: minutes, or checkoffs.

    This is the same count as the pursuit's standing, cut to the window. So a
    late mark counts in the window its `occurred_at` falls in, and a day an app
    reports beside a typed entry counts once.
    """
    before = [record for record in records if (when := journal.occurred(record)) is not None and when < bounds.stop]
    stop_day = bounds.stop.astimezone(now.tzinfo).date()
    days = [day for day in app_days if day < stop_day]
    return completed_since(before, days, now, bounds.start, minutes)


class Standing(NamedTuple):
    """One pursuit's standing since its zero point: both sides of the balance, and when it next comes due."""

    asked: float
    done: float
    balance: float
    due: float | None


def standing(
    records: list[dict],
    app_days: list[dt.date],
    now: dt.datetime,
    origin: dt.datetime,
    pace_of: tuple[float, float],
    minutes: float | None,
) -> Standing:
    """What the pace asked for since ``origin`` less what was paid, and the day it next comes due.

    The one place standing is computed. :func:`build_state` calls it for every
    pursuit and :func:`restated_balance` calls it again with a new entry added,
    so the line a log prints is the line the next command shows.

    The clock stops for the span a skip covers, so passing on something is never
    a way to owe more of it later. A skip still running holds the due date until
    it ends, as :func:`allocate.projected_days_until_due` describes.
    """
    interval, size = pace_of
    periods = skip_periods(records, origin)
    done = completed_since(records, app_days, now, origin, minutes)
    asked = asked_since(records, origin, now, pace_of)
    owed = asked - done

    def ahead(moment: dt.datetime) -> float:
        return (moment - now).total_seconds() / 86400.0

    holding = [(max(ahead(start), 0.0), ahead(finish)) for start, finish in periods if finish > now]
    return Standing(asked, done, owed, projected_days_until_due(owed, interval, size, holding))


def asked_since(
    records: list[dict],
    origin: dt.datetime,
    now: dt.datetime,
    pace_of: tuple[float, float],
    without: Iterable[tuple[dt.datetime, dt.datetime]] = (),
) -> float:
    """What the schedule asked for from ``origin`` to ``now``, each span at the pace in force over it.

    The pace records say when each pace took effect, and the earliest one stands
    back to ``origin``, since nothing records what came before it. Records handed
    in with none, as a forecast replay or a test does, are priced at ``pace_of``
    throughout. A span recorded as asking nothing asks nothing, and neither does
    a day a skip took out of the schedule. Each span in ``without`` asks nothing
    either, which is how a span a goal paced is left to the goal.
    """
    changes = [(when, pace_of_record(record)) for when, record in pace_records(records)]
    if not changes:
        changes = [(origin, Pace(pace_of[0], pace_of[1], False))]
    starts = [origin] + [when for when, _ in changes[1:]]
    ends = starts[1:] + [now]
    skips = merged_spans([*skip_spans(records, now, origin), *without])
    asked = 0.0
    for start, end, (_, said) in zip(starts, ends, changes, strict=True):
        start, end = max(start, origin), min(end, now)
        if said is None or end <= start:
            continue
        held = sum(max((min(finish, end) - max(begin, start)).total_seconds(), 0.0) for begin, finish in skips) / 86400.0
        asked += balance((end - start).total_seconds() / 86400.0 - held, said.interval, said.size, 0.0)
    return asked


def merged_spans(spans: list[tuple[dt.datetime, dt.datetime]]) -> list[tuple[dt.datetime, dt.datetime]]:
    """A set of possibly overlapping spans as disjoint ones, in order.

    Renewing a skip before the last one expires is the ordinary case, and adding
    the two lengths would take the same fortnight off the clock twice.
    """
    merged: list[tuple[dt.datetime, dt.datetime]] = []
    for start, finish in sorted(spans):
        if finish <= start:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], finish))
        else:
            merged.append((start, finish))
    return merged


def skip_spans(records: list[dict], now: dt.datetime, origin: dt.datetime) -> list[tuple[dt.datetime, dt.datetime]]:
    """The spans from ``origin`` up to now that a skip took out of the schedule."""
    return merged_spans([(start, min(finish, now)) for start, finish in skip_periods(records, origin)])


def skip_periods(records: list[dict], origin: dt.datetime) -> list[tuple[dt.datetime, dt.datetime]]:
    """Every span from ``origin`` on that a skip takes out of the schedule, merged.

    A pass is a decision not to do the thing, never a decision to owe it later, so
    the clock stops for as long as the skip runs. A later skip ends an earlier one
    where it starts, the way :func:`skip_expiry` reads them, so a resume is a skip
    that stops the one before it. A skip carrying no expiry states nothing about
    a span and takes nothing out.
    """
    stated = []
    for record in records:
        if record.get('event') != journal.Event.SKIP:
            continue
        start = journal.occurred(record)
        finish = journal.parse_time(record.get('expires_at'))
        if start is not None and finish is not None:
            stated.append((start, finish))
    stated.sort()
    ended = [
        (start, min(finish, stated[index + 1][0]) if index + 1 < len(stated) else finish) for index, (start, finish) in enumerate(stated)
    ]
    return merged_spans([(max(start, origin), finish) for start, finish in ended])


def skip_expiry(records: list[dict]) -> dt.datetime | None:
    """When the newest skip on record runs out, or None where none does.

    The newest rather than the one reaching furthest, so a later skip can shorten
    an earlier one and `doit pursuits resume` can end one outright. Taking the
    maximum expiry instead makes a mistyped `--for 52w` unreachable by any command
    the tool ships, on an append-only file that is never rewritten.
    """
    newest: dt.datetime | None = None
    expires: dt.datetime | None = None
    for record in records:
        if record.get('event') != journal.Event.SKIP:
            continue
        when = journal.occurred(record)
        finish = journal.parse_time(record.get('expires_at'))
        if when is None or finish is None:
            continue
        if newest is None or when >= newest:
            newest, expires = when, finish
    return expires


class PeriodAsk(NamedTuple):
    """What the goal period holding today asks of the pursuit its goal paces, in the pursuit's own unit.

    ``start`` is the period's first instant, or the later moment the goal began
    pacing this pursuit, as when it moved here from another. ``amount`` is the
    period's share from ``start`` on, and ``rate`` the whole period's amount.
    """

    goal: str
    starts_on: dt.date
    ends_on: dt.date
    # The period as a sentence names it: `week`, `2 weeks` or `month`.
    period: str
    amount: float
    rate: float
    timed: bool
    start: dt.datetime

    def bounds(self) -> Bounds:
        return Bounds(self.start, first_instant(self.ends_on + dt.timedelta(days=1)))


class PursuitPacing(NamedTuple):
    """What the goals ask of the pursuits they pace at one moment, as `goals.pursuit_pacing` reads them.

    ``asks`` holds each pursuit a goal covers. ``ends`` holds when each
    pursuit's latest goal stopped pacing it. That pursuit's zero point is no
    earlier than its end, so no stretch a goal paced it over is billed.
    """

    asks: dict[str, PeriodAsk]
    ends: dict[str, dt.datetime]


class CoveredSpan(NamedTuple):
    """The part of one goal period that its goal paced a pursuit over, and the period's amount in the pursuit's unit."""

    goal: str
    starts_on: dt.date
    ends_on: dt.date
    start: dt.datetime
    stop: dt.datetime
    amount: float

    def period_bounds(self) -> Bounds:
        return Bounds(first_instant(self.starts_on), first_instant(self.ends_on + dt.timedelta(days=1)))


def build_state(
    pursuits: dict,
    now: dt.datetime,
    records: list[dict] | None = None,
    observed: dict[str, dt.datetime] | None = None,
    evidence_days: dict[str, list[dt.date]] | None = None,
    cycles: list[Cycle] | None = None,
    *,
    append: Callable[[list[dict]], None] | None = None,
    machine: str = '',
    observations: dict | None = None,
    focus_in_force: focus.Focus | None = None,
    piles: dict | None = None,
    pacing: PursuitPacing | None = None,
) -> dict:
    """Everything the order and every view need: intervals, balances, delay costs, emphases and scores.

    Assembled in one place and passed around, because the same numbers are what
    gets ordered on, what gets displayed by `--explain`, and what gets recorded
    into the journal as the state at the moment of a log. Recomputing them per
    view is how those three drift apart. A renderer that reaches past this to the
    register reads a file a simulated day was never running against.

    Every interval and size comes from the pursuit's own declared pace, and
    nothing here reads one pursuit's numbers to set another's. Logging a long
    week of one thing moves that one balance and no other. A tracked pursuit
    declares no pace, so its app is asked and its last occurrence found, and it
    gets no interval, balance or score.

    ``records`` is the journal. ``append`` writes the start of any pursuit it has
    never zeroed, through :func:`first_sightings`, and any pace it has not
    recorded, through :func:`pace_changes`, as ``machine``. Without ``append``
    nothing is written, which is how :mod:`doit.forecast` runs a simulated day
    through this function rather than a second copy of the model — a copy is the
    only way the forecast could come to disagree with the order it claims to
    predict.

    ``observations`` is an evidence refresh the caller already made.
    ``observed`` and ``evidence_days`` stand in for one, as the days each app
    reported, which keeps a thirty-day simulation from asking any app at all.

    ``cycles`` are the register's `cycles:` list. Those running on ``now``'s date
    hold cadences tighter. The held cadence is what gets journaled as the pace, so
    the days a cycle runs are priced at it and the days after at the register's
    own.

    ``focus_in_force`` is the focus the store holds as current. Through its last
    day it sets the emphasis on each pursuit it names, and every other emphasis
    is 1. From the day after, every emphasis is 1, so a forecast walking past that
    day sees the focus lapse.

    ``piles`` are the register's `piles:` block. Each stands on its newest
    reading under ``observations['piles']``, and sits in `piles` rather than
    `active`, so no loop over the pursuits' balances meets one. Its delay cost,
    emphasis, days overdue and score join the pursuits', because the order
    reads both from one place. Over its limit, its days overdue are the days
    since rows last left it, from :func:`piles.days_overdue`. A pile over its limit with no arrivals in
    the window has no score, and neither has one never read.

    ``pacing`` is what the goals ask of the pursuits they pace, from
    `goals.pursuit_pacing` at ``now``. A pursuit a goal covers keeps no
    standing. Its goal's period asks of it instead, and `covered` holds where
    it stands there: its days behind even pace are its days overdue, and it
    owes once it is a whole day behind. Every other pursuit's zero point is no
    earlier than its latest goal's end, through :func:`zero_point_after_goals`.
    So a goal bills neither its span nor a debt from before it.
    """
    today = now.date()
    active = {name: config for name, config in pursuits.items() if is_active(config, today)}
    watching = watched(pursuits, today)
    tracked = {name: config for name, config in watching.items() if name not in active}
    running = running_cycles(cycles or [], today)
    delay_costs = {name: delay_cost(config) for name, config in active.items()}
    named = focus.emphasis_on(focus_in_force, today)
    emphasis = {name: named.get(name, 1.0) for name in active}
    weekly_minutes = declared_minutes(pursuits)
    held = {name: cycle_paced(name, config, running) for name, config in active.items()}
    paces = {name: pace(config) for name, config in held.items()}
    intervals = {name: interval for name, (interval, _) in paces.items()}
    sizes = {name: size for name, (_, size) in paces.items()}
    asks = {} if pacing is None else {name: ask for name, ask in pacing.asks.items() if name in active}
    goal_ends = {} if pacing is None else pacing.ends

    records = records or []
    if append is not None:
        sightings = first_sightings(active, records, intervals, now, machine)
        append(sightings)
        records = [*records, *sightings]
        changed = pace_changes(pursuits, held, records, now, machine, covered=asks, goal_ends=goal_ends)
        append(changed)
        records = [*records, *changed]

    # The apps are asked before anything is scored, so a pursuit satisfied in its
    # own CLI stops being offered without anyone retyping it here.
    observations = observations or {}
    seen = dict(evidence.observed(observations) if observed is None else observed)
    seen_days = dict(evidence.occurrences(observations) if observed is None else (evidence_days or {}))
    errors = evidence.problems(observations)
    mine = records_by_pursuit(records)
    # A heading has no app of its own. Every day an app reported one of its
    # items pays it, as a pursuit's own evidence day would.
    headings = {}
    for name, config in watching.items():
        if is_heading(config):
            headings[name] = heading_state(name, config, mine.get(name, []), seen, errors)
            seen_days[name] = sorted({*seen_days.get(name, []), *heading_days(name, config, seen_days)})
            newest = heading_last_done(name, config, seen)
            if newest is not None and (name not in seen or newest > seen[name]):
                seen[name] = newest
    last_done = evidence.merged(latest_occurrence(records, journal.Event.DONE), seen)
    elapsed = days_since(last_done, list(watching), now)

    # Both records feed the balance. A journal-only reading made `tasks` overdue
    # on a day eight of them were completed inside `life`, so a pursuit with a
    # backend has to count what that backend saw as well as what got retyped.
    reset_at = zero_resets(records)
    origins = {
        name: zero_point_after_goals(zero_point(reset_at.get(name), now, intervals[name]), goal_ends.get(name))
        for name in active
        if name not in asks
    }
    standings: dict[str, Standing] = {}
    covered: dict[str, dict] = {}
    suppressed: set[str] = set()
    for name in active:
        own = mine.get(name, [])
        if name in asks:
            done = done_within(own, seen_days.get(name, []), asks[name].bounds(), weekly_minutes.get(name), now)
            covered[name] = covered_entry(asks[name], done, now, '; '.join(failed_reads(errors, headings, name)) or None)
        else:
            standings[name] = standing(own, seen_days.get(name, []), now, origins[name], paces[name], weekly_minutes.get(name))
        expires = skip_expiry(own)
        if expires is not None and expires > now:
            suppressed.add(name)

    balances = {name: found.balance for name, found in standings.items()}
    # Scored here rather than at the renderer, so `--explain` and every journal
    # entry report the score the order ran on.
    days_overdue = {name: None if found.due is None else -found.due for name, found in standings.items()}
    due = {name: found.due for name, found in standings.items()}
    for name, entry in covered.items():
        days_overdue[name] = entry['days_behind']
        due[name] = 1.0 - entry['days_behind']
    scores = {name: allocate.score(days_overdue[name], delay_costs[name], emphasis[name]) for name in active}

    readings = observations.get('piles') or {}
    pile_state = {}
    for name, config in (piles or {}).items():
        found_pile = pile_rules.standing_of(config, readings.get(name), now)
        pile_state[name] = pile_rules.state_entry(config, found_pile)
        delay_costs[name] = delay_cost(config)
        emphasis[name] = named.get(name, 1.0)
        days_overdue[name] = pile_rules.days_overdue(found_pile, now)
        if found_pile.waiting is not None and found_pile.days_over is not None:
            scores[name] = allocate.score(days_overdue[name], delay_costs[name], emphasis[name])
        expires = skip_expiry(mine.get(name, []))
        if expires is not None and expires > now:
            suppressed.add(name)

    return {
        'now': now,
        'today': today,
        'pursuits': pursuits,
        'active': active,
        'term_ended': [name for name, config in pursuits.items() if term_ended(config, today)],
        # Read for what got done and never priced, so no view that ranks or
        # dates walks them.
        'tracked': tracked,
        'watched': watching,
        'cycles': [cycle.name for cycle in running],
        'focus_id': focus_in_force.focus_id if focus_in_force is not None and focus.holds_on(focus_in_force, today) else None,
        'delay_costs': delay_costs,
        'emphasis': emphasis,
        'days_overdue': days_overdue,
        'scores': scores,
        'intervals': intervals,
        'days_since': elapsed,
        'balance': balances,
        'asked': {name: found.asked for name, found in standings.items()},
        'done': {name: found.done for name, found in standings.items()},
        'due': due,
        # Each pursuit a goal covers, as `covered_entry` gives it.
        'covered': covered,
        # When each pursuit's latest goal stopped pacing it, which drift's zero point reads too.
        'goal_ends': goal_ends,
        'checkoff_size': sizes,
        'weekly_minutes': weekly_minutes,
        'origins': origins,
        'suppressed': sorted(suppressed),
        'last_done': {name: when.isoformat() for name, when in last_done.items()},
        'records': records,
        'observed': seen,
        # Taken from the refresh above rather than re-read, so `drift` and the
        # order can never disagree about which days an app reported.
        'evidence_days': seen_days,
        'evidence_errors': evidence.problems(observations),
        # Each pile as `piles.state_entry` gives it: what it declares and its newest reading.
        'piles': pile_state,
        # Each heading as `heading_state` gives it: the item offered, and each item's last done and failed read.
        'headings': headings,
    }


def covered_entry(ask: PeriodAsk, done: float, now: dt.datetime, unread: str | None = None) -> dict:
    """Where a pursuit that a goal covers stands in the goal's period, in the pursuit's own unit.

    ``unread`` says why part of the done went uncounted, so a short count never
    reads as work left undone.
    """
    unit = 'minutes' if ask.timed else 'checkoffs'
    return {
        'goal': ask.goal,
        'starts_on': ask.starts_on.isoformat(),
        'ends_on': ask.ends_on.isoformat(),
        'since': ask.start.isoformat(),
        'period': ask.period,
        'unit': unit,
        'amount': round(ask.amount, 2),
        **period_standing(ask.amount, done, ask.bounds(), now),
        'asks': f'{amount_in_unit(ask.rate, unit)} a {ask.period}',
        'unread': unread,
    }


def period_standing(amount: float, done: float, bounds: Bounds, now: dt.datetime) -> dict:
    """What a covered pursuit did of ``amount`` over ``bounds``, what is left, and how many days of it the done lags even pace."""
    days = (bounds.stop - bounds.start).total_seconds() / 86400.0
    place = allocate.period_place(amount, done, bounds.share_elapsed(now), days)
    return {'done': round(done, 2), 'left': round(place.left, 2), 'days_behind': round(place.days_behind, 2)}


def covered_bounds(entry: dict) -> Bounds:
    """The span a covered entry's figures run over: from its `since` to the end of its period."""
    return Bounds(dt.datetime.fromisoformat(entry['since']), first_instant(dt.date.fromisoformat(entry['ends_on']) + dt.timedelta(days=1)))


def covered_of(state: dict) -> dict:
    """Each pursuit a goal covers, as `covered_entry` gives it, none in a state built before goals paced pursuits."""
    return state.get('covered') or {}


def amount_in_unit(amount: float, unit: str) -> str:
    """An amount in a pursuit's own unit, with the unit said: `7h 56m`, `3 checkoffs`."""
    if unit == 'minutes':
        return minutes_text(amount)
    shown = f'{round(amount, 1):g}'
    return f'{shown} checkoff' if shown == '1' else f'{shown} checkoffs'


def within_text(entry: dict) -> str:
    """The period a covered pursuit's figures run over: `this week`, `this month`, or `by Sun 10 Jan` for a longer one."""
    if entry['period'] in ('week', 'month'):
        return f'this {entry["period"]}'
    return f'by {dt.date.fromisoformat(entry["ends_on"]):%a %d %b}'


def left_text(entry: dict) -> str:
    """What a covered pursuit's period has left, as `6h 56m left this week` or `met this week`."""
    within = within_text(entry)
    shown = f'met {within}' if entry['left'] <= 0 else f'{amount_in_unit(entry["left"], entry["unit"])} left {within}'
    return f'{shown}, counted without its app' if entry.get('unread') else shown


def period_line(name: str, entry: dict) -> str:
    """A covered pursuit's line under `doit today`'s ask: `read 6h 56m left of 7h 56m this week · read-the-shelf`."""
    within, unit = within_text(entry), entry['unit']
    asked = amount_in_unit(entry['amount'], unit)
    if entry['left'] <= 0:
        line = f'{name} {amount_in_unit(entry["done"], unit)} of {asked} {within}, met · {entry["goal"]}'
    else:
        line = f'{name} {amount_in_unit(entry["left"], unit)} left of {asked} {within} · {entry["goal"]}'
    if entry.get('unread'):
        return f'{line} · counted without its app, which failed to read: {entry["unread"]}'
    return line


def piles_of(state: dict) -> dict:
    """The state's piles, none in a state built before piles joined it."""
    return state.get('piles') or {}


def ordered_rows(state: dict) -> list[str]:
    """Every name the order places: the active pursuits, then the piles."""
    return [*state['active'], *piles_of(state)]


# The verbs that take a pile's name as they take a pursuit's. A pile's depth is read live, so no other verb moves it.
VERBS_NAMING_PILES = frozenset({'skip', 'resume', 'focus'})


def rows_named_by(verb: str, pursuits: dict, piles: dict) -> dict:
    """The register's rows that `verb` takes by name: every pursuit, and every pile where the verb takes one."""
    return {**pursuits, **piles} if verb in VERBS_NAMING_PILES else pursuits


def owes(state: dict, name: str) -> bool:
    """Whether a pursuit owes at least one whole checkoff, or a pile is over its limit or never read.

    A whole checkoff rather than any positive balance, because a balance climbs
    continuously from zero and every pursuit passes through the fraction just
    above it after every checkoff.

    A pursuit a goal covers owes once it is a whole day of its period's amount
    behind even pace, for the same reason.
    """
    if name in piles_of(state):
        return bool(piles_of(state)[name]['owed'])
    if (entry := covered_of(state).get(name)) is not None:
        return entry['days_behind'] >= 1
    found = priced(state, name)
    return found is not None and found[0] >= found[2]


def ahead(state: dict, name: str) -> bool:
    """Whether a pursuit is a whole checkoff or more ahead of its pace, or its goal's period is met or a whole day ahead of even pace."""
    if (entry := covered_of(state).get(name)) is not None:
        return entry['left'] <= 0 or entry['days_behind'] <= -1
    found = priced(state, name)
    return found is not None and found[0] <= -found[2]


def pinned(state: dict) -> list[str]:
    """Every pursuit owing a checkoff and every pile owed, in the order :func:`offered_order` gives them.

    Every one of them rather than a screenful. Capping the list at a screen would
    hide exactly the rows furthest behind on a pursuit that costs little.

    A standing skip keeps a pursuit off this list as it keeps it off the rest of
    the screen. A skip names the span it covers, so honoring it in both halves is
    what makes it a decision rather than a reroll.
    """
    passed = set(state['suppressed'])
    return offered_order(state, [name for name in ordered_rows(state) if name not in passed and owes(state, name)])


def offered_order(state: dict, names: Iterable[str]) -> list[str]:
    """``names`` with what is owed first, highest score first, then the rest soonest due.

    An owed row's score is its days overdue times its delay cost times the
    focus's emphasis on it, so the most overdue stays on top until enough of it
    is done. A pile's days overdue, over its limit, are the days since rows last
    left it, so a pile just worked drops behind the owed pursuits. A
    higher delay cost or emphasis makes a row's score climb faster with each day
    overdue, so it reaches the top sooner. Lateness breaks a tie between equal
    scores, which happens at zero: a row owing exactly one checkoff is due today.
    An owed pile with no score follows the scored rows. What is not owed is
    ordered by when it next comes due, with anything unpriced last, a pile
    under its limit among them.

    The one place the offered list is ordered. Every consumer reads the list this
    produced — the screen, the forecast walking it top-down, and the rank recorded
    against a log — so a second sort anywhere else would be a second answer to the
    question of what was offered first.
    """

    def key(name: str) -> tuple:
        if owes(state, name):
            score = state['scores'].get(name)
            return (0, score is None, -(score or 0.0), -(state['days_overdue'].get(name) or 0.0))
        due = due_in_days(state, name)
        return (1, due is None, due or 0.0)

    return sorted(names, key=key)


def compute_draw(state: dict) -> dict:
    """Every owed row by score, then the soonest due of the rest to fill the screen.

    Nothing is sampled, so the same state always draws up the same list. The rows
    not owed fill what the owed rows leave of :data:`DRAW_SIZE`, soonest due
    first, so the next thing coming due is the next thing shown. A skip keeps a
    pursuit off the list until it lapses.

    **A pursuit a whole checkoff or more ahead fills no row.** That is the thing
    just done, and offering it back reads as the log having gone nowhere. Where
    leaving those out would leave nothing to fill with, they fill, because a
    blank screen says the tool broke rather than that you are done.

    `pinned` rides along as provenance: which of the offered names were owed.
    Nothing reads it for order.
    """
    owed = pinned(state)
    passed = set(state['suppressed'])
    open_rows = [name for name in ordered_rows(state) if name not in passed and name not in owed]
    resting = [name for name in open_rows if not ahead(state, name)]
    rest = offered_order(state, resting or open_rows)
    return {
        'draw_id': new_id(state['now']),
        'created_at': state['now'].isoformat(),
        'pinned': owed,
        'offered': owed + rest[: max(DRAW_SIZE - len(owed), 0)],
    }


def draw_stands(draw: dict | None, now: dt.datetime, lifetime: dt.timedelta) -> bool:
    """Whether a draw still answers `next`: made within ``lifetime``, not retired, and in the shape read here.

    A payload carrying no `offered` list is treated as expired. A shape no longer
    spoken costs one fresh draw, which is cheaper than every reader knowing two.
    """
    if not isinstance(draw, dict) or draw.get('retired') or not isinstance(draw.get('offered'), list):
        return False
    created = journal.parse_time(draw.get('created_at'))
    return created is not None and now - created <= lifetime


def offer_provenance(draw: dict, name: str) -> dict:
    """Where a pursuit sat in the standing draw when it was logged."""
    offered = draw.get('offered', [])
    return {
        'draw_id': draw.get('draw_id'),
        'was_offered': name in offered,
        # Named for the list it indexes: every row that was on screen, the owed
        # rows first and then the rows that fill what they leave.
        'rank_offered': offered.index(name) + 1 if name in offered else None,
    }


def minutes_refusal(name: str, config: dict, minutes: int | None) -> str | None:
    """Why a log's minutes do not fit its pursuit, or None where they do.

    A tracked pursuit is measured against nothing, so it keeps what it is given
    and needs none.
    """
    timed = is_timed(config)
    if minutes is not None and not timed and paced(config):
        return f'{name} is counted in completions, so minutes have nothing to measure'
    if timed and minutes is None:
        return f'{name} is measured in minutes, so its log needs them'
    return None


def done_record(
    name: str,
    state: dict,
    draw: dict,
    *,
    occurred: dt.datetime,
    note: str | None,
    minutes: int | None,
    item: dict | None,
    downstream: dict | None,
    now: dt.datetime | None = None,
    machine: str = '',
    identity: str = '',
    record_id: str = '',
) -> dict:
    """The DONE entry a log writes, carrying the state behind it and where the pursuit sat in the draw."""
    extra = {
        'occurred_at': occurred.isoformat(),
        'note': note or None,
        'duration_minutes': minutes,
        'item': item or None,
        'downstream': downstream,
        **offer_provenance(draw, name),
    }
    return new_record(journal.Event.DONE, name, state, extra, now, machine=machine, identity=identity, record_id=record_id)


def outside_draw(state: dict, name: str) -> str | None:
    """Why a pursuit has no place in the draw to pass or return to, or None where it has one. A pile always has one."""
    if name in state['active'] or name in piles_of(state):
        return None
    return f'{name} is not in the draw ({why_unpriced(state, name)})'


def resumed(state: dict, name: str | None) -> list[str]:
    """The pursuits a resume brings back: the one named where it is skipped, else every skipped one."""
    if name is None:
        return sorted(state['suppressed'])
    return [name] if name in state['suppressed'] else []


def reset_records(names: list[str], state: dict, now: dt.datetime | None = None, *, machine: str = '', identity: str = '') -> list[dict]:
    """One RESET per pursuit, the state vector on the first alone.

    The vector describes the register rather than the pursuit being zeroed, so
    one copy per name would write the same payload N times into the journal.
    """
    return [
        new_record(journal.Event.RESET, name, state if index == 0 else None, {}, now, machine=machine, identity=identity)
        for index, name in enumerate(names)
    ]


def dormant_rows(state: dict) -> list[dict]:
    """Pursuits gone quiet for more than DORMANT_INTERVALS of their own intervals, coldest first."""
    rows = []
    for name in state['active']:
        elapsed, interval = state['days_since'][name], state['intervals'][name]
        if not math.isinf(interval) and (elapsed is None or elapsed > interval * DORMANT_INTERVALS):
            config = state['active'][name]
            rows.append(
                {
                    'pursuit': name,
                    'days_since': elapsed,
                    'interval_days': round(interval, 2),
                    'goal': asks_text(state, name),
                    'last': format_elapsed(elapsed),
                    'reason': config.get('reason'),
                }
            )
    return sorted(rows, key=lambda row: -(math.inf if row['days_since'] is None else row['days_since']))


def by_delay_cost(register: dict) -> list[tuple[str, dict]]:
    """The register's pursuits, costliest first, a tracked one after every paced one, each tie in the register's order."""
    return sorted(register.items(), key=lambda row: -delay_cost(row[1]) if paced(row[1]) else 0.0)


def factor_text(value: float | None) -> str:
    """A delay cost or an emphasis as a column prints it: blank at 1, so a factor shows only where it weighs."""
    return '' if value is None or value == 1.0 else f'{value:g}'


def list_rows(state: dict, register: dict) -> list[dict]:
    """Every row `doit pursuits list` prints, costliest first, each cell as it prints.

    ``state`` is what :func:`standing_from` rebuilt from the answered payload, so
    a row's due date agrees with the state beside it. A tracked pursuit has no
    delay cost and no due date. `standing` is why a pursuit sits out of the order.
    """
    rows = []
    for name, config in by_delay_cost(register):
        days = due_in_days(state, name) if paced(config) else None
        due = ''
        if name in covered_of(state):
            due = left_text(covered_of(state)[name])
        elif paced(config):
            due = format_due(days)
        standing = ''
        if config.get('paused'):
            standing = 'paused'
        elif name in state['term_ended']:
            standing = f'term ended {config["until"]}'
        elif name in state['suppressed']:
            standing = 'skipped'
        rows.append(
            {
                'name': name,
                'paced': paced(config),
                'delay_cost': f'{delay_cost(config):g}' if paced(config) else '',
                'goal': asks_text(state, name),
                'last': format_elapsed(state['days_since'].get(name)),
                'due': due,
                'late': late(days),
                'standing': standing,
                'reason': config.get('reason') or '',
            }
        )
    return rows


def pile_rows(state: dict) -> list[dict]:
    """Every pile as `doit pursuits list` prints it under the pursuits, costliest first, with its newest reading."""
    piles = piles_of(state)
    rows = []
    for name in sorted(piles, key=lambda pile: -state['delay_costs'].get(pile, 1.0)):
        entry = piles[name]
        rows.append(
            {
                'name': name,
                'delay_cost': f'{state["delay_costs"].get(name, 1.0):g}',
                'goal': pile_rules.goal_text(entry),
                'due': pile_rules.due_text(entry),
                'late': bool(entry['owed']),
                'read': pile_rules.age_text(entry, state['now']),
                'error': entry['error'] or '',
                'standing': 'skipped' if name in state['suppressed'] else '',
                'command': entry['command'] or '',
            }
        )
    return rows


def prompt_rows(register: dict) -> list[dict]:
    """Each pursuit as a log lists it when asking which, costliest first, with its description's first sentence."""
    return [{'name': name, 'summary': first_sentence(config.get('description', ''))} for name, config in by_delay_cost(register)]


def evidence_rows(
    watching: list[str], observed: dict[str, dt.datetime], errors: dict, undeclared: set[str], now: dt.datetime
) -> list[dict]:
    """Each watched pursuit's row of `doit pursuits evidence`, in the order given, with the cell it prints.

    `kind` is why the row reads as it does: `undeclared`, `failed`, `observed` or
    `unseen`. An observed row's `at` is when the app last saw it, which its cell counts from.
    """
    rows = []
    for name in watching:
        if name in undeclared:
            rows.append({'pursuit': name, 'kind': 'undeclared', 'text': 'no backend — logged by hand', 'at': None})
        elif name in errors:
            rows.append({'pursuit': name, 'kind': 'failed', 'text': str(errors[name]), 'at': None})
        elif name in observed:
            elapsed = (now - observed[name]).total_seconds() / 86400.0
            rows.append({'pursuit': name, 'kind': 'observed', 'text': format_elapsed(elapsed), 'at': observed[name].isoformat()})
        else:
            rows.append({'pursuit': name, 'kind': 'unseen', 'text': 'asked, nothing recorded yet', 'at': None})
    return rows


def context_lines(overview: object, today: dt.date) -> list[str]:
    """Today's events and the countdowns due within CONTEXT_COUNTDOWN_DAYS, from life's overview.

    An event is something happening rather than something to choose, so it sits
    above the draw as one line and takes no part in it.
    """
    if not isinstance(overview, dict):
        return []
    lines = []
    for event in (overview.get('events') or {}).get('items') or []:
        when = journal.parse_time(event.get('date'))
        if when and when.astimezone().date() == today:
            lines.append(f'{event.get("name", "")} · {event.get("venue") or "today"}')
    for countdown in (overview.get('countdowns') or {}).get('items') or []:
        due = countdown.get('due_date')
        if not due:
            continue
        days = (dt.date.fromisoformat(str(due)[:10]) - today).days
        if 0 <= days <= CONTEXT_COUNTDOWN_DAYS:
            lines.append(f'{countdown.get("name", "")} in {days}d')
    return lines


def without_logged(selection: dict) -> dict:
    """The draw as it should be shown: everything already logged taken out.

    A shallow copy sharing the resolved map, so repairing a failed row still
    reaches the rows on screen.
    """
    logged = set(selection.get('logged') or [])
    return {
        **selection,
        'pinned': [name for name in selection.get('pinned', []) if name not in logged],
        'offered': [name for name in selection.get('offered', []) if name not in logged],
    }


def dig(document, path: str):
    """Follow a dotted path into a JSON document, returning None if it dead-ends.

    A numeric key indexes a list, so `projects.0.name` reaches into the array a
    backend returns for a many-to-many membership. Without it the only reachable
    fields are the row's own scalars, which is exactly the context an item does
    not carry — what it belongs to lives one level down.
    """
    current = document
    for key in path.split('.'):
        if isinstance(current, list):
            if not key.isdigit() or int(key) >= len(current):
                return None
            current = current[int(key)]
            continue
        if not isinstance(current, dict) or key not in current:
            return None
        current = current[key]
    return current


def choices_from(name: str, config: dict, document: object, backend: str) -> dict:
    """What a resolve's JSON answer offers, read through the pursuit's `items`, `resolve_where` and `label`."""
    label_field = config['label']
    rows = dig(document, config['items']) if config.get('items') else document
    # A backend that already picked the one thing returns an object, not a list of
    # one — `life overview` does exactly this for the current article. Treating it
    # as a single row keeps the register from needing a wrapper command.
    if isinstance(rows, dict):
        rows = [rows]
    if not isinstance(rows, list) or not rows:
        return nothing_matched(name, backend)
    # The counterpart to `evidence_where`, for the same reason: a backend with no
    # filter for the distinction you are drawing returns everything and only some
    # of it is the pursuit. Narrow the command first where the API can — this is
    # what is left when it cannot.
    rows = evidence.matching(rows, config.get('resolve_where'))
    if not rows:
        return nothing_matched(name, backend)
    return {
        'pursuit': name,
        # How many rows the backend matched, not how many are shown. A resolve
        # narrowed to one thing is a decision the register asked for; three books
        # equally in progress are candidates, and the first is not the answer to
        # anything. Everything downstream reads this before claiming a pick.
        'candidates': len(rows),
        'backend': backend,
        'choices': [one_choice(row, config, label_field) for row in rows[: config.get('choices_shown') or CANDIDATE_ROWS]],
    }


def nothing_matched(name: str, backend: str) -> dict:
    """A resolve that ran cleanly and matched no rows.

    An entry rather than an absence, because an absent entry is what a pursuit
    with no resolve has, and the row would then show the description as though it
    were the item.
    """
    return {'pursuit': name, 'candidates': 0, 'backend': backend, 'choices': []}


def one_choice(row, config: dict, label_field: str) -> dict:
    """One row of a resolve, as the thing you would go and do.

    A backend that returns scalars rather than objects has a title and nothing
    else, so everything but the label is absent rather than guessed at.
    """
    if not isinstance(row, dict):
        return {'label': str(row)}
    identifier = row.get(config['id']) if config.get('id') else None
    return {
        'label': str(row.get(label_field, '')).strip(),
        'id': None if identifier is None else str(identifier),
        'context': row_context(row, config.get('context')),
        'detail': first_sentence(str(dig(row, config['detail']) or '')) if config.get('detail') else '',
        'view': view_command(config.get('view'), identifier),
        'raw': row,
    }


def chosen_item(item: dict, index: int) -> dict:
    """One choice flattened back into the row a log writes through and records.

    The journal entry names a thing that was done, so it carries the choice's own
    fields beside where they came from. Nothing downstream has to know a resolve
    offered more than one.
    """
    choices = item.get('choices') or []
    if not 0 <= index < len(choices):
        return {}
    return {
        'pursuit': item.get('pursuit'),
        'backend': item.get('backend'),
        'candidates': item.get('candidates'),
        **choices[index],
    }


def view_command(template: str | None, identifier) -> str:
    """The command that opens the offered item, with its id filled in.

    Empty when the template wants an id the backend did not give, because a
    command printed with a hole in it reads as something you could run.
    """
    if not template:
        return ''
    if '{id}' in template and identifier is None:
        return ''
    return template.format(id='' if identifier is None else identifier)


def row_context(row: dict, paths) -> str:
    """Where the resolved item lives, from the fields the register names.

    Several paths rather than one: an item is placed by more than one fact, and a
    path that dead-ends drops out rather than contributing an empty segment.
    """
    if isinstance(paths, str):
        paths = [paths]
    return join_context(dig(row, path) for path in paths or [])


def format_elapsed(days: float | None) -> str:
    if days is None:
        return 'never'
    if days < 1:
        return 'today'
    return f'{span_text(days)} ago'


def minutes_text(minutes: float) -> str:
    """Minutes as a person says them: `45m`, `20h`, `1h 30m`."""
    hours, rest = divmod(round(minutes), 60)
    if not hours:
        return f'{rest}m'
    return f'{hours}h {rest}m' if rest else f'{hours}h'


def goal_text(config: dict) -> str:
    """The pace a pursuit declares, as the register states it.

    Read from the register entry rather than from the state, which holds nothing
    for a pursuit the active set drops. A paused pursuit declaring `cadence: 9d`
    still declares it, and the list is the one screen whose job is to show what
    the register says. Days are printed as days, because `9d` is what was
    written and `1w` would be a rounding of it.
    """
    if not paced(config):
        return 'tracked'
    minutes = config.get('weekly_minutes')
    if minutes:
        return f'{minutes_text(minutes)} a week'
    days = parse_cadence(config.get('cadence') or '')
    return f'every {days}d' if days else '—'


def asks_text(state: dict, name: str) -> str:
    """What a pursuit asks, as a row's goal column says it: `7h 56m a week · read-the-shelf` where a goal covers it, else its own pace."""
    if (entry := covered_of(state).get(name)) is not None:
        return f'{entry["asks"]} · {entry["goal"]}'
    config = state['pursuits'].get(name)
    return '—' if config is None else goal_text(config)


def due_text(state: dict, name: str) -> str:
    """When a pursuit next comes due, or what its goal's period has left where a goal covers it."""
    if (entry := covered_of(state).get(name)) is not None:
        return left_text(entry)
    days = due_in_days(state, name)
    return format_due(days) if days is not None else why_unpriced(state, name)


def priced(state: dict, name: str) -> tuple[float, float, float] | None:
    """A pursuit's balance, interval and checkoff size, or None where it has none.

    The draw outlives the register by up to a quarter of an hour, and :func:`list_rows`
    walks the whole register while the state is built from the active set alone.
    Either way a name can reach a renderer with no schedule behind it.
    """
    interval = state['intervals'].get(name)
    size = state['checkoff_size'].get(name)
    owed = state['balance'].get(name)
    if owed is None or size is None or interval is None:
        return None
    return owed, interval, size


def due_in_days(state: dict, name: str) -> float | None:
    """Days until a pursuit next comes due, as :func:`standing` projected it; None where it has no schedule."""
    return state['due'].get(name)


def format_due(days: float | None) -> str:
    """When a pursuit is next due, in words that need no legend.

    A signed number carries its whole meaning in one character, and that
    character is the first thing a reader skips. This says which side of the
    schedule the pursuit is on in the word itself.
    """
    if days is None:
        return '—'
    if days <= -1:
        return f'{span_text(days)} overdue'
    if days < 1:
        return 'due today'
    return f'due in {span_text(days)}'


def why_unpriced(state: dict, name: str) -> str:
    """Why an offered pursuit has no due date, in the words the column would show.

    Several different facts otherwise arrive as one dash. The one worth telling
    apart is a name the register no longer holds: the draw outlives the register
    by up to a quarter of an hour, so a row can name something edited away, and
    a dash renders it identically to a pursuit that is simply unscheduled.
    """
    config = state['pursuits'].get(name)
    if config is None:
        return 'not in register'
    if config.get('paused'):
        return 'paused'
    if name in state['term_ended']:
        return 'term ended'
    if not paced(config):
        return 'tracked'
    return 'not in the order'


def late(days: float | None) -> bool:
    """Whether a pursuit is a day or more past its due date."""
    return days is not None and days <= -1


def standing_line(state: dict) -> str:
    """The pursuits owing at least one checkoff, latest first, named and no more.

    Names without amounts. Minutes and checkoffs do not add, so a list of them is
    a set of numbers in different units with no total — and this line answers
    which strands are slipping, which the names alone answer. How far behind each
    one is belongs on the row that has a column for it.

    The trailer is the command that shows the rest, never a count of it. A
    remainder is a number to read and nothing to do.
    """
    passed = set(state['suppressed'])
    owing = sorted(
        (name for name in state['active'] if name not in passed and owes(state, name)), key=lambda name: due_in_days(state, name) or 0.0
    )
    if not owing:
        return ''
    named = owing[:STANDING_NAMES]
    trailer = '  ·  doit pursuits list' if len(owing) > len(named) else ''
    return 'behind · ' + ' · '.join(named) + trailer


def tally_text(state: dict, name: str) -> str:
    """What a pursuit did of what its pace asked since its zero point, in its own unit.

    Every tally says its span, because each pursuit counts from its own reset.

    A counted pursuit is asked for the checkoffs that have come due, a whole
    number, so the count agrees with the date beside it. A pursuit a goal
    covers says what it did of its period's amount.
    """
    if (entry := covered_of(state).get(name)) is not None:
        done = amount_in_unit(entry['done'], entry['unit'])
        return f'{done} of {amount_in_unit(entry["amount"], entry["unit"])} {within_text(entry)}'
    if name not in state['asked']:
        return ''
    done, asked = state['done'][name], state['asked'][name]
    if state['weekly_minutes'].get(name):
        text = f'{minutes_text(done)} of {minutes_text(asked)}'
    else:
        text = f'{round(done)} of {math.floor(asked + 1e-9)}'
    days = round((state['now'] - state['origins'][name]).total_seconds() / 86400.0)
    return f'{text} in {days}d'


class Offer(NamedTuple):
    """One pursuit's row on `doit next`: its standing, and what you could do.

    ``choices`` is a line apiece. A pursuit whose backend matched several rows is
    several things you could go and do, and naming one of them picks for you —
    three books equally in progress have no next one. A pursuit the draw did not
    offer has none.
    """

    name: str
    due: str
    late: bool
    choices: list[str]
    failed: bool
    delay_cost: str = ''
    emphasis: str = ''
    score: str = ''
    goal: str = ''
    tally: str = ''
    # A pile's row carries its kind and its command. A pursuit's carries neither.
    kind: str = ''
    command: str = ''


def pile_offer(name: str, state: dict) -> Offer:
    """A pile's row: how far over its limit it is, how many rows wait, and the command that works it down.

    Its newest reading stands where a read failed, and its line names the
    failure and the reading's age. Where no read ever succeeded, the row shows
    the owner's refusal in red and carries no score.
    """
    entry = piles_of(state)[name]
    lines = pile_rules.item_lines(entry, state['now'])
    return Offer(
        name,
        pile_rules.due_text(entry),
        bool(entry['owed']),
        lines,
        entry['waiting'] is None,
        delay_cost=factor_text(state['delay_costs'].get(name)),
        emphasis=factor_text(state['emphasis'].get(name)),
        score=score_text(state, name),
        goal=pile_rules.goal_text(entry),
        kind=pile_rules.KIND,
        command=entry.get('command') or '',
    )


def offer(name: str, state: dict, resolved: dict) -> Offer:
    """What one offered pursuit says: its standing, its score, and what it could be.

    Every read of the state is guarded, because the draw outlives the register by
    up to a quarter of an hour. Pausing an offered pursuit, or an `until` that passes
    at midnight, leaves a cached row naming something outside the active set — and
    a row that cannot be priced still has to render, saying why rather than a dash.
    """
    if name in piles_of(state):
        return pile_offer(name, state)
    config = state['active'].get(name, {})
    days = due_in_days(state, name)
    due = due_text(state, name)
    columns = {
        'delay_cost': factor_text(state['delay_costs'].get(name)),
        'emphasis': factor_text(state['emphasis'].get(name)),
        'score': score_text(state, name),
        'goal': asks_text(state, name),
        'tally': tally_text(state, name),
    }

    detail = resolved.get(name) or {}
    failure = detail.get('error')
    if failure:
        # What the backend said, never a verdict about the backend. A register
        # naming a verb the CLI dropped fails identically to one that is logged
        # out, and only the message it printed tells the two apart.
        return Offer(name, due, late(days), [f'{detail.get("backend") or "resolve"}: {failure}'], True, **columns)
    if detail.get('candidates') == 0:
        flag = f'{detail.get("backend") or "resolve"}: matched nothing'
        # The flag leads, so a narrow pane clips the description rather than it.
        return Offer(name, due, late(days), [join_context([flag, config.get('description')])], True, **columns)

    # Title and place on one line rather than in two columns. A context column is
    # sized by the longest title anywhere on screen, so an eight-character title
    # beside a thirty-five-character one puts its place most of a pane away from
    # the thing it places.
    lines = choice_lines(detail.get('choices') or [])
    # A heading's item whose read failed is named under the item offered, as `<item>: <why>`.
    failures = heading_failures(state, name)
    return Offer(name, due, late(days), [*(lines or [config.get('description') or '']), *failures], bool(failures), **columns)


def score_text(state: dict, name: str) -> str:
    """An owed row's score to a tenth, blank on an unpriced pile, and blank on a row not owed, which is placed by when it comes due."""
    if not owes(state, name) or (name in piles_of(state) and name not in state['scores']):
        return ''
    return f'{state["scores"].get(name, 0.0):.1f}'


def choice_lines(choices: list[dict]) -> list[str]:
    """Each resolved choice as `doit next` shows it: its title, then its place."""
    return [join_context([choice.get('label'), choice.get('context')]) for choice in choices]


def unoffered(name: str, state: dict) -> Offer:
    """A pursuit or pile the draw left out: its standing, and nothing to do.

    A skipped pursuit says so in place of a date. Its clock is stopped, so the
    date it would show is one the skip is holding rather than one coming.
    """
    row = offer(name, state, {})._replace(choices=[], failed=False)
    if name in state['suppressed']:
        return row._replace(due='skipped', late=False)
    return row


def offer_row(row: Offer, offered: bool) -> dict:
    """One row of the `offer_rows` field, each cell the text `doit next` prints.

    A pile's row alone carries `kind` and `command`.
    """
    pile = {'kind': row.kind, 'command': row.command or None} if row.kind else {}
    return {
        'name': row.name,
        'offered': offered,
        'delay_cost': row.delay_cost,
        'emphasis': row.emphasis,
        'score': row.score,
        'goal': row.goal,
        'tally': row.tally,
        'due': row.due,
        'late': row.late,
        'choices': row.choices,
        'failed': row.failed,
        **pile,
    }


def offer_rows(state: dict, selection: dict) -> list[dict]:
    """Every row `doit next` prints: the offered rows in the draw's order, then each other active pursuit and pile, owed first by score.

    The service answers these beside the state, so a client draws the screen
    without ordering or pricing a pursuit itself.
    """
    offered = selection['offered']
    resolved = selection.get('resolved') or {}
    rest = offered_order(state, [name for name in ordered_rows(state) if name not in offered])
    return [
        *(offer_row(offer(name, state, resolved), True) for name in offered),
        *(offer_row(unoffered(name, state), False) for name in rest),
    ]


def explain_rows(state: dict, selection: dict) -> list[dict]:
    """Every row `doit next --explain` prints, owed first by score, with the reason the register gives each."""
    passed = set(state['suppressed'])
    piles = piles_of(state)

    def described(name: str) -> dict:
        if name in piles:
            entry = piles[name]
            return {'goal': pile_rules.goal_text(entry), 'last': '', 'due': pile_rules.due_text(entry), 'reason': ''}
        config = state['active'][name]
        return {
            'goal': asks_text(state, name),
            'last': format_elapsed(state['days_since'][name]),
            'due': due_text(state, name),
            'reason': config.get('reason') or '',
        }

    return [
        {
            'name': name,
            'offered': name in selection['offered'],
            'skipped': name in passed,
            'delay_cost': factor_text(state['delay_costs'].get(name)),
            'emphasis': factor_text(state['emphasis'].get(name)),
            'score': score_text(state, name),
            **described(name),
        }
        for name in offered_order(state, ordered_rows(state))
    ]


def explain_payload(state: dict) -> dict:
    """The full numeric state, the same shape recorded into every journal entry."""
    return {
        # The cadences are already held by these cycles. Naming them beside the
        # intervals lets a past day be read under the cycles in force that day,
        # rather than under whatever the register declares when it is read.
        'cycles': state['cycles'],
        'active': sorted(state['active']),
        # The focus whose emphasis the scores ran on, or None where none held.
        'focus_id': state['focus_id'],
        'delay_costs': state['delay_costs'],
        'emphasis': state['emphasis'],
        'days_overdue': {name: None if value is None else round(value, 2) for name, value in state['days_overdue'].items()},
        'scores': {name: round(value, 2) for name, value in state['scores'].items()},
        'intervals': {name: round(value, 2) for name, value in state['intervals'].items() if not math.isinf(value)},
        'days_since': {name: None if value is None else round(value, 2) for name, value in state['days_since'].items()},
        'balance': {name: round(value, 2) for name, value in state['balance'].items()},
        'asked': {name: round(value, 2) for name, value in state['asked'].items()},
        'done': {name: round(value, 2) for name, value in state['done'].items()},
        # Projected through any skip still running, which the balance beside it
        # does not carry.
        'due': {name: None if value is None else round(value, 2) for name, value in state['due'].items()},
        # One checkoff in the pursuit's own unit: a whole occasion, or so many minutes.
        'checkoff_size': {name: round(value, 2) for name, value in state['checkoff_size'].items() if not math.isinf(value)},
        'weekly_minutes': state['weekly_minutes'],
        # Recorded beside the balance because a balance is only interpretable
        # against the moment it started counting from, and a later reset moves
        # that moment with nothing else in the entry saying so.
        'zero_points': {name: when.isoformat() for name, when in state['origins'].items()},
        'suppressed': state['suppressed'],
        'paused': [name for name, config in state['pursuits'].items() if config.get('paused')],
        'term_ended': state['term_ended'],
        'tracked': sorted(state['tracked']),
        'piles': piles_of(state),
        'headings': state.get('headings') or {},
        # Each pursuit a goal covers, which keeps no balance: where it stands in its goal's period.
        'covered': covered_of(state),
    }


def standing_from(payload: dict, register: dict, now: dt.datetime) -> dict:
    """The state the renderers read, rebuilt from the explain payload the service sent and the register beside it.

    The payload is what :func:`build_state` decided, membership included, so
    nothing here decides which pursuits are active, tracked or ended. An interval
    the payload leaves out is infinite, as :func:`explain_payload` drops it.
    """
    intervals = payload.get('intervals') or {}
    zero_points = payload.get('zero_points') or {}
    return {
        'now': now,
        'pursuits': register,
        'active': {name: register.get(name) or {} for name in payload['active']},
        'term_ended': set(payload['term_ended']),
        'tracked': set(payload.get('tracked') or []),
        'cycles': payload.get('cycles') or [],
        'focus_id': payload.get('focus_id'),
        'delay_costs': payload.get('delay_costs') or {},
        'emphasis': payload.get('emphasis') or {},
        'days_overdue': payload.get('days_overdue') or {},
        'scores': payload.get('scores') or {},
        'intervals': {name: float(intervals.get(name, math.inf)) for name in payload['active']},
        'checkoff_size': payload.get('checkoff_size') or {},
        'days_since': payload.get('days_since') or {},
        'balance': payload.get('balance') or {},
        'asked': payload.get('asked') or {},
        'done': payload.get('done') or {},
        'due': payload.get('due') or {},
        'weekly_minutes': payload.get('weekly_minutes') or {},
        'origins': {name: when for name, text in zero_points.items() if (when := journal.parse_time(text)) is not None},
        'suppressed': payload.get('suppressed') or [],
        'piles': payload.get('piles') or {},
        'headings': payload.get('headings') or {},
        'covered': payload.get('covered') or {},
    }


def pursuit_matches(needle: str, pursuits: dict) -> list[str]:
    """Each pursuit that ``needle`` could name: itself where it is one, else every name it begins, sorted."""
    if needle in pursuits:
        return [needle]
    return sorted(name for name in pursuits if name.startswith(needle))


def unmatched(needle: str, matches: list[str]) -> str:
    """Why a typed name means no one pursuit, naming each it could mean."""
    if matches:
        return f'{needle} is ambiguous: it matches {", ".join(matches)}'
    return f'no pursuit named {needle}'


def settled_choice(choices: list[dict]) -> dict | None:
    """The choice that a pursuit stands for with nobody asked: the only one offered, or None where there are several or none.

    One choice is the answer by itself. Several are a question only you can
    answer, and guessing it is a wrong completion in another app's data.
    """
    return choices[0] if len(choices) == 1 else None


def choice_carrying(choices: list[dict], item_id: str) -> int:
    """The index of the choice whose id is ``item_id``, or -1 where none of the current choices carries it."""
    return next((index for index, choice in enumerate(choices) if choice.get('id') == item_id), -1)


def item_refusal(name: str, item: dict, item_id: str) -> str:
    """Why ``item_id`` names none of the pursuit's current choices, naming the ids it does hold.

    A cached id may be for an item completed elsewhere since, so the refusal
    lists what is there now rather than guessing which one was meant.
    """
    held = [f'{choice["id"]} ({choice.get("label") or "no label"})' for choice in item.get('choices') or [] if choice.get('id')]
    if held:
        return f'{name} holds no item {item_id}. Its items now: {", ".join(held)}'
    return f'{name} holds no item with an id, so --item {item_id} names nothing'


class ItemUnreadable(ValueError):
    """A log names an item of a pursuit whose app could not be read, so the item cannot be checked."""


def log_choices(name: str, config: dict, item: dict, item_id: str | None) -> dict:
    """The choice that a log of the pursuit is about, among its current ones, as the log route's check answers it.

    `chosen` is the choice flattened as the log records it, or None where the log
    is about none yet. `ask` is several choices with none named, of a pursuit
    whose log completes one, which only the person logging can settle. Each of
    `choices` carries its line and the item it records. `names_chosen` says the
    log names its choice whatever on_log does: one was named, or the resolve
    counted one candidate.

    Raises ItemUnreadable where ``item_id`` is named and the app could not be
    read, and ValueError where it names none of the current choices.
    """
    choices = item.get('choices') or []
    ask = False
    if item_id is None:
        index = 0 if settled_choice(choices) is not None else -1
        # A heading's log moves its offer only by the item it names, so the person is asked which.
        ask = index < 0 and bool(choices) and (writes_through(config) or is_heading(config))
    else:
        if item.get('error'):
            raise ItemUnreadable(f'{name} could not be read, so --item {item_id} cannot be checked: {item["error"]}')
        index = choice_carrying(choices, item_id)
        if index < 0:
            raise ValueError(item_refusal(name, item, item_id))
    return {
        'choices': [{'line': line, 'item': chosen_item(item, at)} for at, line in enumerate(choice_lines(choices))],
        'chosen': chosen_item(item, index) or None,
        'ask': ask,
        'names_chosen': item_id is not None or int(item.get('candidates') or 1) == 1 or is_heading(config),
    }


def new_record(
    event: str,
    name: str,
    state: dict | None,
    extra: dict,
    now: dt.datetime | None = None,
    *,
    machine: str = '',
    identity: str = '',
    record_id: str = '',
) -> dict:
    """One journal entry, carrying the state that produced it where there is one, from ``machine`` as ``identity``.

    The state vector is written into a record on purpose. Delay costs and focuses
    change, and once they do there is no way to reconstruct what the numbers were when a thing
    was logged — which is exactly what `drift` needs to be honest about a past
    week. Cheap to write now, impossible to backfill later.

    ``state`` is None where a record carries no numbers of its own to explain: the
    vector describes the whole register, so a run writing several records would
    otherwise put the same payload in each of them.

    ``machine`` defaults to this process's own, so a caller writing on someone
    else's behalf names it. ``identity`` is who did the thing, and a record the
    service derives on its own, such as a first sighting, names nobody.
    ``record_id`` is the id a client made for the write, so the same write sent
    twice is one entry.
    """
    now = now or (state['now'] if state else dt.datetime.now().astimezone())
    record = {
        'id': record_id or new_id(now),
        'pursuit': name,
        'event': event,
        'logged_at': now.isoformat(),
        'occurred_at': extra.pop('occurred_at', now.isoformat()),
        'tz': str(now.tzinfo),
        'machine': machine or machine_name(),
        'actor': identity,
        **extra,
    }
    if state is not None:
        record['state_at_log'] = explain_payload(state)
    return record


def due_with(state: dict, name: str, entry: dict) -> float | None:
    """When a pursuit next comes due with ``entry`` counted, or None where it has no schedule.

    The balance is recomputed from the model rather than by subtracting what was
    logged, because the two disagree exactly where it matters. An entry dated
    before the pursuit's zero point pays nothing off, and subtraction has no way
    to know — it prints a number the next command contradicts.

    An entry the journal already holds by its id is counted once, so a write
    sent again answers what the first one did. A pursuit a goal covers is
    restated against its goal's period.
    """
    own = with_entry(state, name, entry)
    if (restated := covered_with(state, name, own)) is not None:
        return round(1.0 - restated['days_behind'], 2)
    if name not in state['balance']:
        return None
    days = standing(
        own,
        state['evidence_days'].get(name, []),
        state['now'],
        state['origins'][name],
        (state['intervals'][name], state['checkoff_size'][name]),
        state['weekly_minutes'].get(name),
    ).due
    return None if days is None else round(days, 2)


def due_text_with(state: dict, name: str, entry: dict, days: float | None) -> str | None:
    """What a log's answer says comes next: what the goal's period has left with ``entry`` counted, or when ``days`` falls due."""
    if (restated := covered_with(state, name, with_entry(state, name, entry))) is not None:
        return left_text(restated)
    return None if days is None else format_due(days)


def with_entry(state: dict, name: str, entry: dict) -> list[dict]:
    """The pursuit's records with ``entry`` among them, once, though the journal may already hold it by its id."""
    held = [record for record in records_by_pursuit(state['records']).get(name, []) if record.get('id') != entry.get('id')]
    return [*held, entry]


def covered_with(state: dict, name: str, own: list[dict]) -> dict | None:
    """Where a pursuit a goal covers stands in its period on ``own`` records, or None where no goal covers it."""
    entry = covered_of(state).get(name)
    if entry is None:
        return None
    bounds = covered_bounds(entry)
    done = done_within(own, state['evidence_days'].get(name, []), bounds, state['weekly_minutes'].get(name), state['now'])
    return {**entry, **period_standing(entry['amount'], done, bounds, state['now'])}


def skip_span(duration: str | None, interval: float | None) -> int:
    """How many days a pass covers, refusing with :class:`doit.window.Refused` a length it cannot read.

    One interval when nothing is asked for, so a bare skip still means "not this
    time" rather than committing to a length nobody chose. A pursuit with no
    interval gets a day, which is the shortest a pass can be and still be one.
    """
    if duration:
        # A pass is counted in whole days, so a finer unit has nothing to mean here.
        length = span_or_refuse(duration, 'A pass', units='dw')
        if length.days <= 0:
            raise Refused(f'A pass lasts at least a day, not {duration!r}.')
        return length.days
    if interval is None or math.isinf(interval):
        return 1
    return max(round(interval), 1)


def offered_since(days: dict[dt.date, int], start: dt.datetime, now: dt.datetime) -> int:
    """A pursuit's offers on each day from ``start`` on, a day partly inside counting whole because it is all a count keeps."""
    opened = start.astimezone(now.tzinfo).date()
    return sum(count for day, count in days.items() if day >= opened)


def drift_rows(
    pursuits: dict,
    state: dict,
    since: dt.datetime | None,
    until: dt.datetime | None,
    offers: dict[str, dict[dt.date, int]] | None = None,
    covered_spans: dict[str, list[CoveredSpan]] | None = None,
) -> list[dict]:
    """Every pursuit worth a row: what its goal asked for over the window, and what got done.

    The pursuit's own pace asks from the later of the window's start and the
    pursuit's zero point, and a skipped span asks for nothing. A pursuit begun
    inside the window is not asked for the weeks before it existed. The zero
    point is the balance's, through :func:`zero_point_after_goals`. So once a
    goal ends, nothing from before the goal is asked or counted.

    The window's start stands in where the journal records no reset, rather
    than the balance's fallback of one interval before now. That fallback
    answers what is owed this moment. As the start of a report it would shrink
    a 90-day window to a single interval.

    A pursuit paused or retired mid-window keeps a row while it still has activity
    in one. It asks for nothing rather than for zero, because a paused pursuit
    makes no claim to have missed.

    A tracked pursuit keeps a row whatever it did, because showing what got done
    is all it is for. It asks for nothing, and beside its count it carries the
    minutes its logs recorded.

    An ``until`` drops every record and app day after it, so the window reads as
    the journal stood then. ``since`` absent runs from the earliest of either.

    ``offers`` is how often each pursuit was offered on each day, summed over every
    machine. A row sums the days of its own span, the one its asked and done run
    over, so a day with no row counts nothing.

    ``covered_spans`` holds each period a goal paced each pursuit over, from
    `goals.covered_spans`. Inside one, the pursuit's own pace asks nothing, and
    the goal's period asks its amount, its share where the window cuts it. Each
    period in the window since the last reset is a row of `periods`, its own
    asked against its own done. The pursuit's row adds every period's asked
    and done to its own pace's, and runs from the first of them.
    """
    end = until or state['now']
    records = state['records']
    evidence_days = state['evidence_days']
    offers = offers or {}
    if until:
        records = [record for record in records if (when := journal.occurred(record)) is None or when < until]
        evidence_days = {name: [day for day in days if first_instant(day) < until] for name, days in evidence_days.items()}
        offers = {name: {day: count for day, count in days.items() if first_instant(day) < until} for name, days in offers.items()}
    cutoff = since or earliest(records, evidence_days) or end
    weekly = declared_minutes(pursuits)
    tracked = state['tracked']
    mine = records_by_pursuit(records)
    reset_at = zero_resets(records)
    goal_ends = {name: when for name, when in (state.get('goal_ends') or {}).items() if when <= end}
    covered_spans = covered_spans or {}

    rows = []
    for name, _ in by_delay_cost(pursuits):
        own = mine.get(name, [])
        seen = evidence_days.get(name, [])
        since_reset = max(cutoff, reset_at.get(name) or cutoff)
        start = zero_point_after_goals(since_reset, goal_ends.get(name))
        inside = [covered for covered in covered_spans.get(name, []) if covered.stop > since_reset and covered.start < end]
        periods = [period_drift(covered, own, seen, since_reset, end, weekly.get(name)) for covered in inside]
        # What was done since the zero point already holds each period after it.
        before_zero = [period for covered, period in zip(inside, periods, strict=True) if covered.stop <= start]
        done = completed_since(own, seen, end, start, weekly.get(name)) + sum(period['done'] for period in before_zero)
        opened = min([start, *(max(covered.start, since_reset) for covered in inside)])
        logs = sum(1 for record in own if record.get('event') == journal.Event.DONE and in_window(record, opened))
        passes = sum(1 for record in own if is_pass(record) and in_window(record, cutoff))
        if name not in state['watched'] and not done and not passes:
            continue
        asked = None
        if name in state['active']:
            paced_by_goals = [(max(covered.start, start), min(covered.stop, end)) for covered in inside]
            asked = asked_since(own, start, end, (state['intervals'][name], state['checkoff_size'][name]), without=paced_by_goals)
            asked += sum(period['asked'] for period in periods)
        rows.append(
            {
                'pursuit': name,
                'unit': 'minutes' if name in weekly else 'checkoffs',
                'goal': asks_text(state, name) if name in state['active'] else goal_text(pursuits[name]),
                'delay_cost': state['delay_costs'].get(name),
                'reason': pursuits[name].get('reason'),
                'since': opened.isoformat(),
                'asked': None if asked is None else round(asked, 1),
                'done': round(done, 1),
                'minutes': round(logged_minutes(own, opened)) if name in tracked else None,
                'logs': logs,
                'balance': None if name not in state['balance'] else round(state['balance'][name], 1),
                'due_days': None if (due := due_in_days(state, name)) is None else round(due, 1),
                'due': due_text(state, name) if name in covered_of(state) else None,
                'offered': offered_since(offers.get(name, {}), opened, state['now']),
                'skips': passes,
                'periods': [{**period, 'asked': round(period['asked'], 1), 'done': round(period['done'], 1)} for period in periods],
            }
        )
    return rows


def period_drift(
    covered: CoveredSpan, own: list[dict], seen: list[dt.date], start: dt.datetime, end: dt.datetime, minutes: float | None
) -> dict:
    """One goal period's row under a drift row: its share of the period's amount inside the window, and what was done there."""
    full = covered.period_bounds()
    within = Bounds(max(covered.start, start), min(covered.stop, end))
    share = (within.stop - within.start).total_seconds() / (full.stop - full.start).total_seconds()
    return {
        'goal': covered.goal,
        'starts_on': covered.starts_on.isoformat(),
        'ends_on': covered.ends_on.isoformat(),
        'asked': covered.amount * share,
        'done': done_within(own, seen, within, minutes, end),
    }


def is_pass(record: dict) -> bool:
    """Whether a record took its pursuit out of the draw for a while.

    `resume` writes a SKIP that expires the moment it starts, which passes on
    nothing, so only a SKIP running past its own time counts.
    """
    if record.get('event') != journal.Event.SKIP:
        return False
    started = journal.occurred(record)
    expires = journal.parse_time(record.get('expires_at'))
    return started is not None and expires is not None and expires > started


def logged_minutes(records: list[dict], start: dt.datetime) -> float:
    """The minutes typed entries since ``start`` recorded. An entry giving none adds none."""
    total = 0.0
    for record in records:
        if record.get('event') != journal.Event.DONE or not in_window(record, start):
            continue
        total += journal.recorded_minutes(record) or 0.0
    return total


def printed_drift_rows(rows: list[dict]) -> list[dict]:
    """Each of :func:`drift_rows` as `doit pursuits drift` prints it, each cell its text.

    Asked and done read in the pursuit's own unit, and a tracked pursuit's done
    carries the minutes its logs recorded. Under a pursuit stands a row for
    each goal period inside the window, its name blank, its goal and first day
    beside its own asked and done.
    """
    printed = []
    for row in rows:
        printed.append(
            {
                'pursuit': row['pursuit'],
                'goal': row['goal'],
                'since': f'{dt.datetime.fromisoformat(row["since"]):%d %b}',
                'asked': '—' if row['asked'] is None else quantity_text(row['asked'], row['unit']),
                'done': quantity_text(row['done'], row['unit']) + (f' · {minutes_text(row["minutes"])}' if row.get('minutes') else ''),
                'due': row.get('due') or format_due(row['due_days']),
                'offered': str(row['offered']),
                'passed': str(row['skips']),
                'reason': row.get('reason') or '',
            }
        )
        for period in row.get('periods') or []:
            printed.append(
                {
                    'pursuit': '',
                    'goal': period['goal'],
                    'since': f'{dt.date.fromisoformat(period["starts_on"]):%d %b}',
                    'asked': quantity_text(period['asked'], row['unit']),
                    'done': quantity_text(period['done'], row['unit']),
                    'due': '',
                    'offered': '',
                    'passed': '',
                    'reason': '',
                }
            )
    return printed


def quantity_text(amount: float, unit: str) -> str:
    """An amount in a pursuit's own unit: hours and minutes, or a count of checkoffs."""
    return minutes_text(amount) if unit == 'minutes' else f'{round(amount, 1):g}'


def in_window(record: dict, cutoff: dt.datetime) -> bool:
    """Whether a record happened inside the reporting window.

    A record whose timestamp will not parse is outside it, matching
    :func:`completed_since` — one record read two ways inside one report would
    count toward the log tally and not toward the amount.
    """
    when = journal.occurred(record)
    return when is not None and when >= cutoff


def earliest(records: list[dict], evidence_days: dict[str, list[dt.date]]) -> dt.datetime | None:
    """The first instant drift could read: the oldest record or app day."""
    times = [when for record in records if (when := journal.occurred(record))]
    for days in evidence_days.values():
        times += [first_instant(day) for day in days]
    return min(times, default=None)
