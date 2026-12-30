"""What the owning apps say you already did, asked of the party that knows.

:mod:`doit.journal` records what you typed. This records what the apps observed.
Both answer one question — when did this pursuit last happen — and the later of
the two wins, because a pursuit satisfied in its own app is satisfied whether or
not you also told doit about it. Without this the ceiling on what the draw can
know is exactly what you remembered to retype, and a pursuit you do constantly
through its own CLI reads as never done.

A pursuit declares its evidence the same way it declares `resolve`, and for the
same reason: doit must not know which app holds a pursuit's evidence, so the
pursuit names it. `evidence` is the read,
`evidence_time` names the timestamp field on each row, `evidence_items` names the
key holding the rows when they are nested, and `evidence_where` filters rows to
the ones that count. That last one is what makes a habit usable — twenty of them
come back from one call and only one of them is the pursuit.

Every read is a call to a remote API, so answers are cached and refreshed on a
TTL rather than gathered per render. The service keeps the cache and makes the
reads. A refresh that fails leaves the previous answer standing: evidence an
hour stale costs a slightly worse draw, evidence missing costs a wrong one.

Each answer keeps the dates it was built from as well as the latest of them, so a
reader asking how often a pursuit happens has something to ask.

Each pile's newest reading sits beside the pursuits' answers, under `piles`. It
refreshes on the same TTL and in the same pool, so a view waits once for both.
A failed read keeps the previous reading, as a pursuit's failed read keeps its
dates.

A heading's items each declare their own evidence, because each is recorded by
a different app. Each item's answer is cached under its item key,
`<heading>/<item>`, beside the pursuits' answers. The heading reads its items'
answers, and has none of its own.
"""

import datetime as dt
import json
from collections.abc import Callable
from collections.abc import Collection
from concurrent.futures import ThreadPoolExecutor

from doit import piles as pile_rules
from doit.journal import parse_time

SCHEMA_VERSION = 1

# Long enough that a burst of commands makes one round of calls, short enough
# that something finished over lunch is accounted for by the afternoon.
REFRESH_TTL_SECONDS = 1800.0

MAX_WORKERS = 6


def answerable(config: dict) -> bool:
    """Whether a pursuit declared something that can say when it last happened.

    A read without `evidence_time` cannot answer when, so it is not evidence and is
    skipped rather than guessed at.
    """
    return bool(config.get('evidence') and config.get('evidence_time'))


def heading_items(config: dict) -> dict[str, tuple[str, dict]]:
    """Each item a heading's `groups` declares, by its id, with its group, in the order the register declares them."""
    groups = config.get('groups') or {}
    found: dict[str, tuple[str, dict]] = {}
    for group, items in groups.items():
        for item_id, item in (items or {}).items():
            found[item_id] = (group, item)
    return found


def item_key(name: str, item_id: str) -> str:
    """The key a heading's item is cached under, beside the pursuits' own answers."""
    return f'{name}/{item_id}'


def declared(pursuits: dict) -> dict[str, dict]:
    """The pursuits and heading items that declared evidence doit can actually read, each item under its item key."""
    found = {}
    for name, config in pursuits.items():
        if answerable(config):
            found[name] = config
        for item_id, (_, item) in heading_items(config).items():
            if answerable(item):
                found[item_key(name, item_id)] = item
    return found


def reads_evidence(config: dict) -> bool:
    """Whether a pursuit declares evidence doit can read, itself or through one of its heading's items."""
    return answerable(config) or any(answerable(item) for _, item in heading_items(config).values())


def item_failures(errors: dict[str, str], name: str, config: dict) -> list[str]:
    """Each heading item whose last read failed, as `<item>: <why>`, in the register's order."""
    return [f'{item_id}: {errors[key]}' for item_id in heading_items(config) if (key := item_key(name, item_id)) in errors]


def keys_of(pursuits: dict, names: Collection[str]) -> set[str]:
    """The cache keys that ``names`` own: each name, and the item key of each item of a heading among them."""
    keys = set(names)
    for name in names:
        keys.update(item_key(name, item_id) for item_id in heading_items(pursuits.get(name) or {}))
    return keys


ANSWER_FIELDS = ('evidence', 'evidence_items', 'evidence_time', 'evidence_where')


def declaration(config: dict) -> str:
    """What a pursuit asks its app, as one string an answer can be stamped with.

    An answer read under another declaration answers a different question,
    however recently it was read, so a cached one is only reused while this
    matches.
    """
    return json.dumps({field: config.get(field) for field in ANSWER_FIELDS}, sort_keys=True, default=str)


def matching(rows: list, where: dict | None) -> list:
    """Rows whose named fields all equal what the filter asks for.

    Compared as strings, because a config file has no types and an id that is 14
    in YAML and "14" in JSON is the same id. Case-insensitively, because the
    value was typed into a config file by hand and the row was written by an app
    — a habit named `read` and a filter saying `Read` are the same habit, and a
    silent miss reads as a pursuit nobody has done. `prompt.OneOf` in `life` folds
    case for the same reason on the way in.
    """
    if not where:
        return rows
    kept = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if all(str(row.get(field, '')).casefold() == str(value).casefold() for field, value in where.items()):
            kept.append(row)
    return kept


def rows_of(document, items_key: str | None) -> list:
    """The rows in whatever shape the backend answered with.

    A backend that already picked one thing returns an object rather than a list
    of one, the same way `resolve` handles it.
    """
    if items_key:
        document = document.get(items_key) if isinstance(document, dict) else None
    if isinstance(document, dict):
        return [document]
    return document if isinstance(document, list) else []


def aware(when: dt.datetime | None, now: dt.datetime) -> dt.datetime | None:
    """A backend's timestamp in a comparable form.

    Some answer with an offset and some without, and a naive one compared against
    an aware `now` raises rather than sorting. An offset-less stamp is read as
    this machine's time, which is what a backend that omits one means.
    """
    if when is None:
        return None
    return when if when.tzinfo is not None else when.replace(tzinfo=now.tzinfo)


def stamps_in(document, config: dict, now: dt.datetime) -> list[dt.datetime]:
    """Every timestamp among the rows that count, comparable.

    One read of the rows feeds both fields an answer records. A second parser
    would drift from this one, and then the latest date and the set of dates
    would disagree about whether a pursuit happened.
    """
    rows = matching(rows_of(document, config.get('evidence_items')), config.get('evidence_where'))
    field = config['evidence_time']
    stamps = [aware(parse_time(str(row.get(field))), now) for row in rows if isinstance(row, dict) and row.get(field)]
    return [stamp for stamp in stamps if stamp is not None]


def dates_of(stamps: list[dt.datetime], now: dt.datetime) -> list[str]:
    """The distinct local dates among `stamps`, oldest first, keeping none later than today."""
    today = now.date()
    days = {stamp.astimezone(now.tzinfo).date() for stamp in stamps}
    return sorted(day.isoformat() for day in days if day <= today)


def answer_from(document: object, config: dict, now: dt.datetime) -> dict:
    """One pursuit's cached answer, from what its app returned: the latest stamp and every day."""
    stamps = stamps_in(document, config, now)
    return {'checked_at': now.isoformat(), 'last': max(stamps).isoformat() if stamps else None, 'dates': dates_of(stamps, now)}


def stale(entry: dict | None, now: dt.datetime, ttl: float) -> bool:
    if not entry:
        return True
    checked = parse_time(entry.get('checked_at'))
    if checked is None:
        return True
    return (now - checked).total_seconds() >= ttl


def refreshed(
    payload: dict,
    register: dict,
    now: dt.datetime,
    read: Callable[[str, dict, dt.datetime], tuple[str, dict]],
    *,
    force: bool = False,
    ttl: float = REFRESH_TTL_SECONDS,
    ask: Collection[str] | None = None,
    piles: dict | None = None,
    read_pile: Callable[[str, dict, dt.datetime], tuple[str, dict]] | None = None,
) -> bool:
    """Bring ``payload`` up to date in place, asking ``read`` for each answer that aged out, and say whether it changed.

    ``register`` is every pursuit, and it alone decides which cached answers
    survive. ``ask`` names the pursuits to bring up to date, every one by
    default, and a heading named brings each of its items. A caller asking
    fewer therefore leaves the others' answers in the cache rather than
    deleting them.

    A failed read keeps the previous `last` and its dates and records why, so
    one logged-out app degrades that pursuit to its journal rather than
    emptying the whole document.

    ``piles`` is the register's `piles:` block, each read by ``read_pile``. A
    pile's reading is stamped with its adapter. So a reading taken through
    another adapter is asked again rather than kept.
    """
    entries = payload.setdefault('pursuits', {})
    readings = payload.setdefault('piles', {})
    declaring = declared(register)
    piles = piles or {}

    # A pursuit that stopped declaring evidence stops carrying an answer, or a
    # register edit would silently keep an old app's verdict alive. Done before the
    # nothing-to-do exit, because dropping one is itself something to do.
    dropped = [name for name in entries if name not in declaring]
    for name in dropped:
        del entries[name]
    dropped_piles = [name for name in readings if name not in piles]
    for name in dropped_piles:
        del readings[name]

    asked = None if ask is None else keys_of(register, ask)
    candidates = declaring if asked is None else {name: config for name, config in declaring.items() if name in asked}
    due = {
        name: config
        for name, config in candidates.items()
        if force or stale(entries.get(name), now, ttl) or (entries.get(name) or {}).get('declaration') != declaration(config)
    }
    due_piles = {
        name: config
        for name, config in piles.items()
        if read_pile is not None
        and (force or stale(readings.get(name), now, ttl) or (readings.get(name) or {}).get('declaration') != config['adapter'])
    }
    if not due and not dropped and not due_piles and not dropped_piles:
        return False

    if due or due_piles:
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
            reads = pool.map(lambda pair: read(pair[0], pair[1], now), due.items())
            pile_reads = pool.map(lambda pair: read_pile(pair[0], pair[1], now), due_piles.items()) if read_pile is not None else []
            answers, pile_answers = list(reads), list(pile_reads)
        for name, entry in pile_answers:
            previous = readings.get(name) or {}
            same = previous.get('declaration') == due_piles[name]['adapter']
            kept = pile_rules.kept_reading(entry, previous if same else {})
            readings[name] = {**pile_rules.worked_reading(kept, previous if same else {}), 'declaration': due_piles[name]['adapter']}
        for name, entry in answers:
            previous = entries.get(name) or {}
            entry['declaration'] = declaration(due[name])
            # An entry cached before entries recorded a declaration has none, and counts as unchanged.
            same = previous.get('declaration') in (None, entry['declaration'])
            if same and 'error' in entry and previous.get('last'):
                entry['last'] = previous['last']
            if same and 'error' in entry and previous.get('dates'):
                entry['dates'] = previous['dates']
            entries[name] = entry

    payload['schema_version'] = SCHEMA_VERSION
    return True


def answered(payload: dict, register: dict, names: Collection[str]) -> dict:
    """The cache as one caller sees it: the answers of the pursuits it asked and of their heading items, and every pile's reading."""
    keys = keys_of(register, names)
    return {**payload, 'pursuits': {name: entry for name, entry in payload['pursuits'].items() if name in keys}}


def observed(payload: dict) -> dict[str, dt.datetime]:
    """Pursuit to when its app last saw it happen."""
    found = {}
    for name, entry in (payload.get('pursuits') or {}).items():
        when = parse_time((entry or {}).get('last'))
        if when is not None:
            found[name] = when
    return found


def occurrences(payload: dict) -> dict[str, list[dt.date]]:
    """Pursuit to the distinct local dates its app reported something on.

    An answer carrying no dates reads as no occurrences rather than as damage,
    and a date that will not parse is dropped rather than raising. The cache is
    derived, so anything missing from it costs a refresh and never an answer.
    """
    found = {}
    for name, entry in (payload.get('pursuits') or {}).items():
        days = (entry or {}).get('dates')
        if not isinstance(days, list):
            continue
        parsed = []
        for value in days:
            try:
                parsed.append(dt.date.fromisoformat(str(value)))
            except ValueError:
                continue
        if parsed:
            found[name] = sorted(parsed)
    return found


def merged(typed: dict[str, dt.datetime], seen: dict[str, dt.datetime]) -> dict[str, dt.datetime]:
    """The later of what you logged and what the app observed, per pursuit.

    Later rather than either alone: logging by hand stays meaningful for the
    pursuits no app can see, and an app's record stays authoritative for the ones
    it owns.
    """
    combined = dict(typed)
    for name, when in seen.items():
        current = combined.get(name)
        if current is None or when > current:
            combined[name] = when
    return combined


def problems(payload: dict) -> dict[str, str]:
    """Pursuits whose last read failed, and what it said."""
    return {name: entry['error'] for name, entry in (payload.get('pursuits') or {}).items() if entry and entry.get('error')}
