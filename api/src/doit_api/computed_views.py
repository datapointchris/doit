"""Every view the service answers, computed from the store and the apps by doit's own functions.

Each method here answers one route: it reads the documents, the journal and the
apps, calls the root package's function for the view, and returns the document
that the CLI's `--json` prints. Nothing here re-derives a balance, a due date or
a lane, so there is one copy of each rule.

Writes go through the same functions. A journal entry is built by
`pursuits.done_record` and its siblings, and the sightings and paces a build
finds are appended to the store through `build_state`'s `append`.
"""

from __future__ import annotations

import dataclasses as dc
import datetime as dt
import json
import logging
from collections.abc import Callable
from collections.abc import Collection
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import sqlalchemy as sa

from doit import actor
from doit import change_history
from doit import dashboard
from doit import desk_nudge
from doit import desk_panel
from doit import evidence
from doit import fit
from doit import focus
from doit import forecast
from doit import goals
from doit import happened
from doit import journal
from doit import lanes
from doit import long_run
from doit import measures
from doit import piles as pile_rules
from doit import pursuits
from doit import quota
from doit import review
from doit import scenarios
from doit import sources
from doit import today
from doit import tracked_week
from doit import window
from doit.tracked_week import TrackedWeek
from doit.window import Bounds

from . import documents
from .errors import BadRequest
from .errors import Conflict
from .errors import NotFound
from .errors import RequestFailed
from .errors import Unavailable
from .goal_answers import MeasureReads
from .goal_answers import PeriodFreeze
from .goal_answers import goal_of_row
from .goal_answers import goal_record
from .goal_answers import goal_version
from .goal_answers import history_changes
from .goal_answers import period_answer
from .goal_answers import position_answer
from .goal_answers import reading_rows
from .goal_answers import span_of
from .readers import ingestion
from .readers import life
from .readers.apps import AppFailed
from .readers.apps import ReadFailed
from .readers.declared_reads import Gone
from .readers.declared_reads import Readers
from .readers.declared_reads import source_failed
from .settings import DEFAULT_DRAW_LIFETIME
from .settings import MACHINE
from .store import Record
from .store import Store
from .store import settings_text
from .store import stamp
from .store import stored_settings

log = logging.getLogger(__name__)

# How far past the service's clock a client's instant may run before it reads as the future.
FUTURE_SKEW = dt.timedelta(minutes=1)

# The zone furthest ahead of UTC. A client's day reads as the future only past its
# date there, because a desk in any zone may already be on it.
FURTHEST_AHEAD_ZONE = dt.timezone(dt.timedelta(hours=14))

NO_PURSUITS = 'no pursuits yet: `doit pursuits create` adds one, and `doit pursuits edit` writes them all'

# What one record of each block is called in a sentence.
KINDS = {'pursuits': 'pursuit', 'piles': 'pile', 'cycles': 'cycle'}
NO_FOCUS_TO_END = 'No focus is in force, so there is nothing to end'
NOTHING_TO_DRAW = 'nothing to draw: every pursuit is paused, past its term, or tracked'


class ScenarioUnread(ValueError):
    """A scenario's text does not read against the register or the goals, so nothing prices it."""


@dc.dataclass(frozen=True)
class ScenarioRead:
    """One saved scenario read against what is held: each goal read, and what adopting it writes.

    ``basis`` is the version of the scenario, each goal and the tracked week
    the plan was built on, which an adoption checks again inside its write.
    """

    row: dict
    checked: scenarios.Checked
    readings: list[scenarios.Reading]
    plan: scenarios.Adoption
    plan_version: str
    basis: dict

    @property
    def week(self) -> TrackedWeek | None:
        return self.plan.week

    @property
    def version(self) -> str:
        return scenario_version(self.row)


def instant(text: str | None, name: str) -> dt.datetime | None:
    """An ISO 8601 instant with its offset, or a refusal naming the field."""
    if text is None:
        return None
    try:
        parsed = dt.datetime.fromisoformat(text.replace('Z', '+00:00'))
    except ValueError:
        raise BadRequest(f'{name}={text!r} is not an ISO 8601 instant') from None
    if parsed.tzinfo is None:
        raise BadRequest(f'{name}={text!r} carries no offset, so it names no instant')
    return parsed.astimezone()


def occurred_at(body: dict, now: dt.datetime) -> dt.datetime:
    """When a log's entry happened: `ago` back from now, its `occurred_at`, or now."""
    ago, at = body.get('ago'), body.get('occurred_at')
    if ago is not None and at is not None:
        raise BadRequest('ago and occurred_at each say when it happened, so pass one')
    if ago is not None:
        try:
            length = window.span_or_refuse(ago, 'How long ago it happened')
        except window.Refused as error:
            raise BadRequest(str(error)) from error
        return (now - length).astimezone()
    occurred = instant(at, 'occurred_at') or now
    if occurred > now + FUTURE_SKEW:
        raise BadRequest(f'occurred_at={at!r} is later than now, and a log records what has happened')
    return occurred


def completion_day(text: str) -> dt.date:
    """A completion's day, or a refusal naming the field."""
    try:
        return dt.date.fromisoformat(text)
    except ValueError:
        raise BadRequest(f'day={text!r} is not a date (YYYY-MM-DD)') from None


def refusal_of(error: AppFailed) -> RequestFailed:
    """How the service answers the caller when an app refuses or misses a write passed on for them.

    The app's 404 for an item it does not hold stays a 404, and its refusal of a
    value is a 422, so the caller reads either as their own mistake. An app down,
    slow or broken is a 503, which the CLI sends again. An app unconfigured or
    refusing the service's credential is a 409, because a person has to act.
    """
    reason = error.reason
    if error.outcome_unknown:
        reason += '. It may have been recorded, so send the same request again before deciding it another way'
    if error.status == 404:
        return NotFound(reason)
    if error.status in (400, 422):
        return BadRequest(reason)
    if error.transient:
        return Unavailable(reason)
    return Conflict(reason)


def focus_of(row: dict) -> focus.Focus:
    """A focus as the store holds it."""
    return focus.Focus(
        focus_id=row['focus_id'],
        statement=row['statement'],
        until=dt.date.fromisoformat(row['until']),
        emphasis={name: float(factor) for name, factor in row['emphasis'].items()},
        set_by=row['set_by'],
        set_at=row['set_at'],
        ended_at=row['ended_at'],
        end_reason=row['end_reason'],
    )


def focus_row(held: focus.Focus) -> dict:
    """A focus as the store writes it."""
    return {**dc.asdict(held), 'until': held.until.isoformat()}


def registered_entry(config: documents.Config, entry: str) -> bool:
    return any(entry in entries for entries in config.review.values())


def failed_resolves(resolved: dict) -> list[str]:
    """Each pursuit in a draw's resolved map whose app read failed."""
    return [name for name, entry in resolved.items() if isinstance(entry, dict) and entry.get('error')]


def with_repaired(held: dict, failed: list[str], repaired: dict[str, dict]) -> dict:
    """``held`` with each of ``failed`` still failed there replaced by its entry in ``repaired``, or dropped where the read found nothing.

    An entry another request repaired after ``failed`` was read stays as it is.
    """
    resolved = held.get('resolved') or {}
    retried = set(failed) & set(failed_resolves(resolved))
    kept = {name: entry for name, entry in resolved.items() if name not in retried}
    return {**held, 'resolved': {**kept, **{name: entry for name, entry in repaired.items() if name in retried}}}


class Views:
    """The store and the apps, and every view computed from them."""

    def __init__(
        self,
        store: Store,
        readers: Readers,
        clock: Callable[[], dt.datetime] | None = None,
        draw_lifetime: dt.timedelta = DEFAULT_DRAW_LIFETIME,
    ) -> None:
        self.store = store
        self.readers = readers
        self.clock = clock or (lambda: dt.datetime.now().astimezone())
        self.draw_lifetime = draw_lifetime

    def now(self) -> dt.datetime:
        return self.clock()

    def config(self) -> documents.Config:
        return documents.config(self.store)

    def observations(self, register: dict, now: dt.datetime, *, force: bool = False, piles: dict | None = None) -> dict:
        """Each watched pursuit's answer from its app, and each pile's newest reading, asked again only where the kept one aged out."""
        watching = pursuits.watched(register, now.date())
        payload = self.store.evidence_cache()
        if evidence.refreshed(
            payload, register, now, self.readers.evidence, force=force, ask=watching, piles=piles or {}, read_pile=self.readers.pile
        ):
            self.store.save_evidence_cache(payload, now)
        return evidence.answered(payload, register, watching)

    def state(self, config: documents.Config, now: dt.datetime, *, force: bool = False) -> dict:
        """The pursuit state, with any sighting or pace it finds appended to the journal.

        Each pursuit a goal covers is asked for its goal's period, as
        `goals.pursuit_pacing` reads the stretches each goal's versions paced.
        """

        def append(found: list[dict]) -> None:
            self.store.append(found, MACHINE, now)

        return pursuits.build_state(
            config.pursuits,
            now,
            self.store.journal_without_state_snapshots(),
            cycles=config.cycles,
            append=append,
            machine=MACHINE,
            observations=self.observations(config.pursuits, now, force=force, piles=config.piles),
            focus_in_force=self.current_focus(),
            piles=config.piles,
            pacing=goals.pursuit_pacing(self.goal_stretches(config.pursuits), config.pursuits, now),
        )

    def goal_stretches(self, register: dict) -> list[goals.Stretch]:
        """Every stretch over which a goal paced a pursuit, read from every version of every goal, ended ones too."""
        versions = [
            (
                goal_of_row({**row, 'settings': json.loads(row['settings'])}),
                dt.datetime.fromisoformat(row['valid_from'].replace('Z', '+00:00')),
            )
            for row in self.store.history('goals')
        ]
        return goals.stretches(versions, register)

    def current_focus(self) -> focus.Focus | None:
        """The latest focus set, where nothing ended it. It holds through its last day, which each reader judges by its own day."""
        held = self.store.focuses()
        latest = focus_of(held[0]) if held else None
        return latest if latest is not None and latest.ended_at is None else None

    def focus_show(self) -> dict:
        """`doit focus show --json`: the focus in force, or null, and the latest focus set, whatever it stands at.

        schemas/focus-standing.schema.json describes it.
        """
        today = self.now().date()
        held = self.store.focuses()
        latest = focus_of(held[0]) if held else None
        in_force = latest if latest is not None and focus.holds_on(latest, today) else None
        return {
            'schema_version': focus.STANDING_SCHEMA_VERSION,
            'in_force': None if in_force is None else focus.to_dict(in_force, today),
            'latest': None if latest is None else focus.to_dict(latest, today),
        }

    def focus_history(self) -> list[dict]:
        """`doit focus list --json`: every focus, the latest set first, each with how it stands today."""
        today = self.now().date()
        return [focus.to_dict(focus_of(row), today) for row in self.store.focuses()]

    def set_focus(self, body: dict, set_by: str) -> dict:
        """Set a focus from now, ending the one in force as replaced, in one transaction.

        Two sets at once queue on the store's write lock, so the later one is in
        force. A set naming what the focus in force already holds writes nothing,
        so a set sent again is stored once.
        """
        config, now = self.config(), self.now()
        today = now.date()
        statement = str(body.get('statement') or '').strip()
        if not statement:
            raise BadRequest('statement is required: where attention should go, in your words')
        try:
            until = focus.checked_until(str(body.get('until') or ''), today)
            emphasis = focus.checked_emphasis(body.get('emphasis') or {}, pursuits.rows_named_by('focus', config.pursuits, config.piles))
        except ValueError as error:
            raise BadRequest(str(error)) from error
        at = stamp(now)
        with self.store.write() as connection:
            held = Store.focuses_in(connection)
            latest = focus_of(held[0]) if held else None
            in_force = latest if latest is not None and focus.holds_on(latest, today) else None
            if in_force is not None and (in_force.statement, in_force.until, in_force.emphasis) == (statement, until, emphasis):
                return {'focus': focus.to_dict(in_force, today), 'ended': None, 'changed': False}
            ended = None
            if in_force is not None:
                ended = dc.replace(in_force, ended_at=at, end_reason=focus.REPLACED)
                Store.put_focus(connection, focus_row(ended), at)
            made = focus.Focus(journal.new_id(now), statement, until, emphasis, set_by, at)
            Store.put_focus(connection, focus_row(made), at)
        self.retire_draw(now)
        return {
            'focus': focus.to_dict(made, today),
            'ended': None if ended is None else focus.to_dict(ended, today),
            'changed': True,
        }

    def end_focus(self, reason: str, ended_by: str) -> dict:
        """End the focus in force now, with why. Refused where none is in force."""
        now = self.now()
        today = now.date()
        why = reason.strip()
        if not why:
            raise BadRequest('reason is required: why the focus ends before its last day')
        at = stamp(now)
        with self.store.write() as connection:
            held = Store.focuses_in(connection)
            latest = focus_of(held[0]) if held else None
            if latest is None or not focus.holds_on(latest, today):
                raise Conflict(NO_FOCUS_TO_END)
            ended = dc.replace(latest, ended_at=at, end_reason=why)
            Store.put_focus(connection, focus_row(ended), at)
        self.retire_draw(now)
        log.info('focus_ended', extra={'focus_id': ended.focus_id, 'ended_by': ended_by})
        return {'focus': focus.to_dict(ended, today)}

    def registered(self) -> documents.Config:
        found = self.config()
        if not found.pursuits:
            raise NotFound(NO_PURSUITS)
        return found

    def pursuit_list(self) -> dict:
        """`doit pursuits list --json`: every pursuit and the state behind it."""
        config, now = self.registered(), self.now()
        state = self.state(config, now)
        payload = pursuits.explain_payload(state)
        return {
            'pursuits': config.pursuits,
            'state': payload,
            'usual_minutes': pursuits.usual_minutes(config.pursuits, state['records']),
            'rows': pursuits.list_rows(pursuits.standing_from(payload, config.pursuits, now), config.pursuits),
            'pile_rows': pursuits.pile_rows(pursuits.standing_from(payload, config.pursuits, now)),
            'records': [record_answer(record) for record in self.store.records()['pursuits']],
        }

    def records(self, block: str) -> dict:
        """`GET /piles` or `GET /cycles`: each record of the block in the register's order, with the version its write names."""
        return {'records': [record_answer(record) for record in self.store.records()[block]]}

    def create_record(self, block: str, name: str, settings: dict, edited_by: str) -> dict:
        """Add one pursuit, pile or cycle at the end of its block, refused where the register it would leave fails its check.

        A create naming a record that already holds these settings writes
        nothing, so a create sent again after its answer was lost is stored once.
        One naming a record that holds other settings is refused with 409.
        """
        now = self.now()
        with self.store.write() as connection:
            held = Store.records_in(connection)
            found = record_named(held[block], name)
            if found is not None and found.settings == settings_text(block, stored_settings(block, settings)):
                return {'record': record_answer(found), 'changed': False}
            if found is not None:
                raise Conflict(f'{KINDS[block]} {name} already exists, so a create would replace it. A set of it changes its fields')
            wanted = documents.wanted_records(documents.with_record(held, block, name, settings))
            documents.write_register(connection, held, wanted, edited_by, stamp(now))
            stored = next(record for record in Store.records_in(connection)[block] if record.name == name)
        self.retire_draw(now)
        return {'record': record_answer(stored), 'changed': True}

    def set_record(self, block: str, name: str, settings: dict, loaded: str, edited_by: str) -> dict:
        """Replace one record's settings whole, built on the version `loaded`, which a version another write moved past refuses with 409.

        A set of the settings already held writes nothing whatever version it
        names, as a document save is.
        """
        now = self.now()
        with self.store.write() as connection:
            held = Store.records_in(connection)
            found = record_named(held[block], name)
            if found is None:
                raise NotFound(f'no {KINDS[block]} named {name}')
            if found.settings == settings_text(block, stored_settings(block, settings)):
                return {'record': record_answer(found), 'changed': False}
            if loaded != documents.record_version(found):
                raise stale_record(block, loaded, found)
            wanted = documents.wanted_records(documents.with_record(held, block, name, settings))
            documents.write_register(connection, held, wanted, edited_by, stamp(now))
            stored = next(record for record in Store.records_in(connection)[block] if record.name == name)
        self.retire_draw(now)
        return {'record': record_answer(stored), 'changed': True}

    def delete_record(self, block: str, name: str, loaded: str, deleted_by: str) -> dict:
        """Delete one record, built on the version `loaded`. Its history keeps it, and a pursuit's journal stays.

        A delete of a record already gone deletes nothing, so a delete sent
        again is answered with `changed: false`. A delete the register refuses,
        such as of a pursuit a cycle holds, is refused with the cycle named.
        """
        now = self.now()
        with self.store.write() as connection:
            held = Store.records_in(connection)
            found = record_named(held[block], name)
            if found is None:
                return {'name': name, 'changed': False}
            if loaded != documents.record_version(found):
                raise stale_record(block, loaded, found)
            wanted = documents.wanted_records(documents.without_record(held, block, name))
            documents.write_register(connection, held, wanted, deleted_by, stamp(now))
        self.retire_draw(now)
        return {'name': name, 'changed': True}

    def matched(self, needle: str, register: dict) -> str:
        matches = pursuits.pursuit_matches(needle, register)
        if len(matches) != 1:
            raise NotFound(pursuits.unmatched(needle, matches))
        return matches[0]

    def row_named(self, needle: str, config: documents.Config, verb: str) -> str:
        """The one row ``needle`` names among those ``verb`` takes, refused where it names a pile that ``verb`` cannot move."""
        taken = pursuits.rows_named_by(verb, config.pursuits, config.piles)
        if not pursuits.pursuit_matches(needle, taken) and len(piles := pursuits.pursuit_matches(needle, config.piles)) == 1:
            raise Conflict(f'{piles[0]} {pile_rules.READ_LIVE}, so there is nothing to {verb}')
        return self.matched(needle, taken)

    def standing_draw(self, now: dt.datetime) -> dict | None:
        """The draw from the last few minutes, or None once it has aged out or nothing is left of it."""
        selection = self.store.newest_draw()
        return selection if pursuits.draw_stands(selection, now, self.draw_lifetime) else None

    def retire_draw(self, now: dt.datetime) -> None:
        standing = self.standing_draw(now)
        if standing is not None:
            self.store.amend_draw(standing['draw_id'], lambda held: {**held, 'retired': True})

    def next(self, machine: str | None, reroll: bool) -> dict:
        """`doit next --json`: what to do now, the state behind the draw, each row the screen prints, and what goes above them.

        Above the rows go today's events and the hours with Claude.
        """
        config, now = self.registered(), self.now()
        self.close_due_periods(now, freeze=False)
        # Neither read touches the store or the draw, so both run beside the draw's own reads.
        with ThreadPoolExecutor(max_workers=2) as pool:
            reading_context = pool.submit(self.context, now)
            reading_hours = pool.submit(self.hours_with_claude, now)
            state = self.state(config, now)
            if not pursuits.ordered_rows(state):
                raise Conflict(NOTHING_TO_DRAW)
            selection = self.drawn(config, state, now, machine, reroll)
            context, context_error = reading_context.result()
            hours, hours_error = reading_hours.result()
        payload = pursuits.explain_payload(state)
        # Priced from the rounded payload rather than the state behind it, so a
        # row never says `due today` beside a `due` of 1.0 in the same answer.
        published = pursuits.standing_from(payload, config.pursuits, now)
        in_force = self.current_focus()
        return {
            **selection,
            'state': payload,
            'focus': focus.to_dict(in_force, now.date()) if in_force is not None and focus.holds_on(in_force, now.date()) else None,
            'offer_rows': pursuits.offer_rows(published, selection),
            'explain_rows': pursuits.explain_rows(published, selection),
            'draw_size': pursuits.DRAW_SIZE,
            'context': context,
            'context_error': context_error,
            'hours_with_claude': hours,
            'hours_with_claude_error': hours_error,
            'pursuits': config.pursuits,
        }

    def drawn(self, config: documents.Config, state: dict, now: dt.datetime, machine: str | None, reroll: bool) -> dict:
        """The standing draw less what is logged, or a new one, saved and counted as offered to `machine`."""
        standing = None if reroll else self.standing_draw(now)
        if standing is not None:
            failed = failed_resolves(standing.get('resolved') or {})
            if failed:
                # The apps are asked before the store's write opens. Only the failed
                # entries are replaced, in the draw as the store holds it then.
                repaired = self.readers.resolve_all(failed, config.pursuits)
                standing = self.store.amend_draw(standing['draw_id'], lambda held: with_repaired(held, failed, repaired))
                if not pursuits.draw_stands(standing, now, self.draw_lifetime):
                    standing = None
        if standing is not None:
            shown = pursuits.without_logged(standing)
            standing = shown if shown['offered'] else None
        if standing is None:
            selection = pursuits.compute_draw(state)
            selection['resolved'] = {
                **self.readers.resolve_all(selection['offered'], config.pursuits),
                **pursuits.heading_entries(state, selection['offered']),
            }
            self.store.save_draw(selection)
            # A pile is offered by its depth, which an offer count cannot explain, so it is counted nowhere.
            offered = [name for name in selection['offered'] if name not in config.piles]
            self.store.bump_offers(actor.canonical_machine(machine or MACHINE), offered, now.date())
            return selection
        return standing

    def register(self) -> dict:
        """The pursuits as declared, which of them are in the draw, and what the standing draw offers, with no app asked."""
        config, now = self.registered(), self.now()
        standing = self.standing_draw(now) or {}
        return {
            'pursuits': config.pursuits,
            'active': sorted(name for name, declared in config.pursuits.items() if pursuits.is_active(declared, now.date())),
            'offered': standing.get('offered', []),
            'draw_id': standing.get('draw_id'),
            'prompt_rows': pursuits.prompt_rows(config.pursuits),
        }

    def context(self, now: dt.datetime) -> tuple[list[str], str | None]:
        """The lines above the draw, and why they could not be read where they could not, so a failed read never passes for a quiet day."""
        try:
            overview = life.overview(self.readers.app('life'))
        except ReadFailed as error:
            source_failed('next-context', 'life', error.reason)
            return [], error.reason
        return pursuits.context_lines(overview, now.date()), None

    def hours_with_claude(self, now: dt.datetime) -> tuple[dict | None, str | None]:
        """The hours with Claude above the order, which nothing ranks by, and why they could not be read where they could not."""
        try:
            return self.readers.hours_with_claude(now), None
        except ReadFailed as error:
            source_failed('next-hours-with-claude', 'clickhouse', error.reason)
            return None, error.reason

    def item(self, needle: str) -> dict:
        """What a pursuit means right now: the standing draw's entry for it, or a fresh resolve."""
        config, now = self.registered(), self.now()
        name = self.matched(needle, config.pursuits)
        standing = self.standing_draw(now) or {}
        entry = (standing.get('resolved') or {}).get(name) or {}
        if entry.get('error') or entry.get('candidates') == 0:
            entry = {}
        if not entry and pursuits.is_heading(config.pursuits[name]):
            entry = pursuits.heading_entry(name, self.state(config, now))
        if not entry:
            entry = self.readers.resolve(name, config.pursuits[name]) or {}
        return {'pursuit': name, 'resolved': entry, 'draw_id': standing.get('draw_id')}

    def log(self, body: dict, recorded_by: str) -> dict:
        """Record having done a pursuit, as `doit pursuits log` records it, and say when it next comes due."""
        config, now = self.registered(), self.now()
        name = self.row_named(str(body['pursuit']), config, 'log')
        minutes = body.get('duration_minutes')
        refusal = pursuits.minutes_refusal(name, config.pursuits[name], minutes)
        occurred = occurred_at(body, now)
        if body.get('check'):
            if refusal and minutes is not None:
                raise BadRequest(refusal)
            checked = self.log_check(name, config, refusal, body.get('item_id'))
            return {**checked, 'occurred_at': occurred.isoformat()}
        if refusal:
            raise BadRequest(refusal)
        state = self.state(config, now)
        standing = self.standing_draw(now)
        entry = pursuits.done_record(
            name,
            state,
            standing or {},
            occurred=occurred,
            note=body.get('note'),
            minutes=minutes,
            item=body.get('item'),
            downstream=body.get('downstream'),
            now=now,
            record_id=self.keyed(body),
            **self.author(body, recorded_by),
        )
        self.store.append([entry], recorded_by, now)
        if standing is not None:
            self.store.amend_draw(standing['draw_id'], lambda held: {**held, 'logged': sorted({*held.get('logged', []), name})})
        days = pursuits.due_with(state, name, entry)
        return {'entry': entry, 'due_in_days': days, 'due': pursuits.due_text_with(state, name, entry, days)}

    def log_check(self, name: str, config: documents.Config, minutes_refusal: str | None, item_id: str | None) -> dict:
        """What a log of `name` would record, checked and written nowhere: the choice it is about, and its on_log.

        `minutes_refusal` is why the log still needs minutes, where it does. A
        heading's log may name any of its items, so its check reads every one.
        """
        declared = config.pursuits[name]
        item = self.item(name)['resolved'] if declared.get('resolve') else {}
        if pursuits.is_heading(declared):
            item = pursuits.heading_entry(name, self.state(config, self.now()), every=True)
        try:
            choices = pursuits.log_choices(name, declared, item, item_id)
        except pursuits.ItemUnreadable as error:
            raise Conflict(str(error)) from error
        except ValueError as error:
            raise BadRequest(str(error)) from error
        return {'pursuit': name, 'on_log': declared.get('on_log') or None, 'minutes_refusal': minutes_refusal, **choices}

    def skip(self, body: dict, recorded_by: str) -> dict:
        """Pass on a pursuit or a pile for a span, as `doit pursuits skip` does."""
        config, now = self.registered(), self.now()
        name = self.row_named(str(body['pursuit']), config, 'skip')
        state = self.state(config, now)
        if refusal := pursuits.outside_draw(state, name):
            raise Conflict(f'{refusal}, so there is nothing to pass')
        try:
            days = pursuits.skip_span(body.get('for'), state['intervals'].get(name))
        except window.Refused as error:
            raise BadRequest(str(error)) from error
        expires = now + dt.timedelta(days=days)
        standing = self.standing_draw(now) or {}
        extra = {'expires_at': expires.isoformat(), 'draw_id': standing.get('draw_id')}
        entry = pursuits.new_record(
            journal.Event.SKIP, name, state, extra, now, record_id=self.keyed(body), **self.author(body, recorded_by)
        )
        self.store.append([entry], recorded_by, now)
        self.retire_draw(now)
        # A pile's skip says so, because its rows keep waiting through it.
        kind = {'kind': pile_rules.KIND} if name in config.piles else {}
        # A skip leaves a covered pursuit's goal period asking what it asks, so the answer says so.
        covered = pursuits.covered_of(state).get(name)
        still = {'period_still_asks': f"goal {covered['goal']}'s period still asks it: {pursuits.left_text(covered)}"} if covered else {}
        return {'entry': entry, 'days': days, 'until': expires.isoformat(), **kind, **still}

    def resume(self, body: dict, recorded_by: str) -> dict:
        """End a standing skip now, for one pursuit or pile, or every skipped one."""
        config, now = self.registered(), self.now()
        state = self.state(config, now)
        name = self.row_named(str(body['pursuit']), config, 'resume') if body.get('pursuit') else None
        if name and (refusal := pursuits.outside_draw(state, name)):
            raise Conflict(f'{refusal}, so there is nothing to return it to')
        chosen = pursuits.resumed(state, name)
        who = self.author(body, recorded_by)
        entries = [
            pursuits.new_record(journal.Event.SKIP, pursuit, state, {'expires_at': now.isoformat()}, now, **who) for pursuit in chosen
        ]
        self.store.append(entries, recorded_by, now)
        if entries:
            self.retire_draw(now)
        return {'resumed': chosen, 'entries': entries}

    def reset(self, body: dict, recorded_by: str) -> dict:
        """Start balances again from now: the pursuits named, or every one when none is.

        A pursuit a goal covers keeps no balance, so a reset naming one is
        refused. A reset of every pursuit leaves each covered one, and names it
        with its goal.
        """
        config, now = self.registered(), self.now()
        named = body.get('pursuits')
        state = self.state(config, now)
        covered = pursuits.covered_of(state)
        chosen = sorted(config.pursuits) if not named else [self.row_named(str(name), config, 'reset') for name in named]
        if named and (paced := next((name for name in chosen if name in covered), None)):
            goal = covered[paced]['goal']
            raise Conflict(
                f'{paced} is paced by goal {goal}, whose period asks of it in place of a balance, so there is nothing to start again. '
                f'`doit goals periods list` shows its closed periods, and `doit goals end {goal} --reason <why>` returns it to its own pace'
            )
        left = {name: covered[name]['goal'] for name in chosen if name in covered}
        chosen = [name for name in chosen if name not in left]
        entries = pursuits.reset_records(chosen, state, now, **self.author(body, recorded_by))
        self.store.append(entries, recorded_by, now)
        self.retire_draw(now)
        return {'reset': chosen, 'entries': entries, 'paced_by_goals': left}

    @staticmethod
    def author(body: dict, recorded_by: str) -> dict:
        """The machine and actor a write is recorded as: the client's, its machine spelled as a desk spells its own."""
        return {'machine': actor.canonical_machine(str(body.get('machine') or MACHINE)), 'identity': str(body.get('actor') or recorded_by)}

    @staticmethod
    def keyed(body: dict) -> str:
        """The id the client made for this write, so a write sent again is stored once."""
        return str(body['id']) if body.get('id') else ''

    def drift(self, since: str | None, until: str | None) -> dict:
        """`doit pursuits drift --json`: what each goal asked over a window, and what got done."""
        config, now = self.registered(), self.now()
        try:
            start, end = window.window(since or (None if until else pursuits.DRIFT_SINCE), until, now)
        except window.Refused as error:
            raise BadRequest(str(error)) from error
        state = self.state(config, now)
        _, periods = self.goal_rows(now, freeze=False)
        spans = goals.covered_spans(self.goal_stretches(config.pursuits), periods, config.pursuits, now)
        rows = pursuits.drift_rows(config.pursuits, state, start, end, self.store.offers_by_day(), spans)
        return {
            'since': start and start.isoformat(),
            'until': (end or now).isoformat(),
            'rows': rows,
            'printed_rows': pursuits.printed_drift_rows(rows),
        }

    def dormant(self) -> dict:
        """`doit pursuits list --dormant --json`, which `schemas/pursuits-dormant.schema.json` describes."""
        config, now = self.registered(), self.now()
        return {'schema_version': 2, 'dormant': pursuits.dormant_rows(self.state(config, now))}

    def evidence(self) -> dict:
        """`doit pursuits evidence --json`: what each app says was last done, asking every one now."""
        config, now = self.registered(), self.now()
        watching = pursuits.watched(config.pursuits, now.date())
        observations = self.observations(config.pursuits, now, force=True, piles=config.piles)
        watched = [name for name, _ in pursuits.by_delay_cost(watching)]
        observed = evidence.observed(observations)
        errors = evidence.problems(observations)
        for name, declared in watching.items():
            heading = pursuits.heading_last_done(name, declared, observed)
            if heading is not None:
                observed[name] = heading
            if failures := evidence.item_failures(errors, name, declared):
                errors[name] = '; '.join(failures)
        undeclared = {name for name, declared in watching.items() if not evidence.reads_evidence(declared)}
        return {
            'watched': watched,
            'observed': {name: when.isoformat() for name, when in observed.items()},
            'errors': errors,
            'undeclared': sorted(undeclared),
            'rows': pursuits.evidence_rows(watched, observed, errors, undeclared, now),
        }

    def offer_counts(self) -> dict:
        """Offers by the machine that drew them: ever, over drift's default window, and that window's counts no pursuit owns."""
        config, now = self.config(), self.now()
        recent = self.store.offers_since(window.bound(pursuits.DRIFT_SINCE, now, end=False).date())
        stranded: set[str] = set()
        for by_machine in recent.values():
            stranded |= {name for name in by_machine if name not in config.pursuits}
        return {'counts': self.store.offer_counts(), 'recent': recent, 'stranded': sorted(stranded), 'window': pursuits.DRIFT_SINCE}

    def review(self, block: str | None) -> dict:
        """`doit review list --json`: every entry with its derived overdue days, and completions no entry owns."""
        if block is not None and block not in review.BLOCKS:
            raise BadRequest(f'no block named {block}; the blocks are {", ".join(review.BLOCKS)}')
        config, now = self.config(), self.now()
        stamps = self.store.review_stamps()
        owned: set[str] = set()
        for entries in config.review.values():
            owned |= set(entries)
        return {
            'entries': [review.with_status(row) for row in review.statuses_of(config.review, stamps, now.date(), block)],
            'stranded': sorted(entry for entry in stamps if entry not in owned),
            'blocks': review.block_titles(),
        }

    def complete_review(self, entry: str, day: str | None, recorded_by: str) -> dict:
        config, now = self.config(), self.now()
        if not registered_entry(config, entry):
            raise NotFound(f'no review entry named {entry}')
        done_on = day or now.date().isoformat()
        if completion_day(done_on) > now.astimezone(FURTHEST_AHEAD_ZONE).date():
            raise BadRequest(f'day={done_on!r} is later than today anywhere, and a completion records what has happened')
        with self.store.write() as connection:
            added = self.store.add_completion(connection, entry, done_on, recorded_by, stamp(now))
        return {'entry': entry, 'done_on': done_on, 'added': bool(added), 'status': self.review_status(config, entry, now)}

    def review_completions(self, entry: str) -> list[dict]:
        """Every completion an entry holds, oldest day first. An entry the register no longer names keeps its own."""
        held = self.store.review_completions(entry)
        if not held and not registered_entry(self.config(), entry):
            raise NotFound(f'no review entry named {entry}')
        return held

    def take_back_completion(self, entry: str, day: str, removed_by: str) -> dict:
        """Remove one day's completion, and say how the entry reads without it."""
        config, now = self.config(), self.now()
        completion_day(day)
        with self.store.write() as connection:
            removed = self.store.remove_completion(connection, entry, day)
        if removed:
            log.info('review_completion_taken_back', extra={'entry': entry, 'done_on': day, 'removed_by': removed_by})
        return {'entry': entry, 'done_on': day, 'removed': bool(removed), 'status': self.review_status(config, entry, now)}

    def review_status(self, config: documents.Config, entry: str, now: dt.datetime) -> dict | None:
        rows = review.statuses_of(config.review, self.store.review_stamps(), now.date(), None)
        return next((review.with_status(row) for row in rows if row['id'] == entry), None)

    def desk_nudge_interval(self) -> dict:
        """The interval the desk nudge waits, computed from every answer, and how many of each answer were given."""
        given = self.store.desk_nudge_answers()
        return {'interval_minutes': desk_nudge.interval_minutes(given), 'answer_counts': desk_nudge.answer_counts(given)}

    def answer_desk_nudge(self, body: dict, recorded_by: str) -> dict:
        """Store one answer to a nudge, and say the interval that follows. An answer sent again answers the row first stored.

        A timing answer replaces the nudge's other timing answer, which history
        keeps, so a misclicked answer is changed by giving the right one.
        """
        now = self.now()
        instant(body['fired_at'], 'fired_at')
        answered = instant(body.get('answered_at'), 'answered_at') or now
        if answered > now + FUTURE_SKEW:
            raise BadRequest(f'answered_at={body["answered_at"]!r} is later than now, and an answer records what was said')
        row = {
            'nudge_id': str(body['nudge_id']),
            'answer': str(body['answer']),
            'fired_at': body['fired_at'],
            'answered_at': body.get('answered_at') or now.isoformat(),
            'machine': actor.canonical_machine(str(body.get('machine') or MACHINE)),
            'recorded_by': recorded_by,
            'stored_at': stamp(now),
        }
        with self.store.write() as connection:
            stored, added, replaced = self.store.add_desk_nudge_answer(connection, row, desk_nudge.replaced_by(row['answer']))
        return {**self.desk_nudge_interval(), 'stored': stored, 'added': added, 'replaced': replaced}

    def maintenance_lane(self, config: documents.Config, now: dt.datetime) -> lanes.Lane:
        rows = review.statuses_of(config.review, self.store.review_stamps(), now.date())
        return dashboard.build_maintenance_lane({'review': sources.Result(source='local', payload=rows, exit_code=0)}, now.date())

    def kept(self, config: documents.Config, now: dt.datetime) -> happened.Kept:
        """What doit keeps itself: the pursuit state and both review registers."""
        found = happened.Kept()
        if config.pursuits:
            found.state = self.state(config, now)
        stamps = self.store.review_stamps()
        for entry in happened.registers():
            found.registers[entry.name] = review.statuses_of(config.review, stamps, now.date(), entry.block)
        return found

    def dashboard(self, wanted: list[str] | None) -> dict:
        """`doit dashboard --json`: every lane, from one round of every configured source.

        Each lane carries how many of its rows the screen lists and whether the
        screen leaves it out, and `lane_names` names every lane the round built,
        so a client can say which of `wanted` matched none.
        """
        config, now = self.config(), self.now()
        results = self.readers.results(list(config.registry.sources.values()), window.day_of(now), now)
        built = dashboard.arranged([*dashboard.source_lanes(config.registry, results), self.maintenance_lane(config, now)], None)
        collected = dashboard.arranged(built, wanted)
        row_cap = dashboard.FOCUSED_ROW_CAP if wanted else dashboard.ROW_CAP
        return {
            **lanes.to_document(collected, now),
            'lanes': [
                {**lanes.lane_to_dict(lane), 'row_cap': dashboard.cap_for(lane.name, row_cap), 'quiet': dashboard.quiet_lane(lane)}
                for lane in collected
            ],
            'lane_names': [lane.name for lane in built],
            'problems': config.registry.problems,
            'configured': len(config.registry.sources),
            'pursuit_standing': self.pursuit_standing(config, now),
            'goal_periods_waiting': dashboard.waiting_line(self.goal_periods_waiting_named(now)),
        }

    def pursuit_standing(self, config: documents.Config, now: dt.datetime) -> dict | None:
        """The dashboard's footer: which pursuits are behind, or why that could not be read. None when none owes anything."""
        if not config.pursuits:
            return None
        try:
            line = pursuits.standing_line(self.state(config, now))
        except (OSError, ValueError) as error:
            return {'text': f'pursuits unavailable — {error}', 'unavailable': True}
        return {'text': line, 'unavailable': False} if line else None

    def day(self, config: documents.Config, now: dt.datetime) -> tuple[today.Day, dict, happened.Kept]:
        """Today's two lists and figures, from one round of the day's sources, with that round's answers and what doit keeps."""
        bounds = window.day_of(now)
        registry = today.day_registry(config.registry)
        everything = [*registry.sources.values(), *registry.completions.values()]
        # The sources round touches no store, so it runs beside `kept`, whose store writes stay on this thread.
        with ThreadPoolExecutor(max_workers=1) as pool:
            reading = pool.submit(self.readers.results, everything, bounds, now)
            kept = self.kept(config, now)
            results = reading.result()
        built = dashboard.arranged([*dashboard.source_lanes(registry, results), self.maintenance_lane(config, now)], None)
        return today.assemble(registry, results, built, kept, bounds, now), results, kept

    def today(self) -> dict:
        """`doit today --json`: what today still wants, with how many rows of each group the screen lists, and what it has had."""
        config, now = self.config(), self.now()
        self.close_due_periods(now, freeze=False)
        day, _, _ = self.day(config, now)
        return {
            'schema_version': lanes.SCHEMA_VERSION,
            'generated_at': lanes.timestamp(now),
            'done': [lanes.lane_to_dict(lane) for lane in day.done],
            'due': [{**lanes.lane_to_dict(lane), 'row_cap': today.due_row_cap(lane.name)} for lane in day.due],
            'quota': None if day.figures is None else quota.to_dict(day.figures),
            'problems': config.registry.problems,
        }

    def desk_panel_view(self, machine: str | None, draw: bool, shows_piles: bool = False, version: int = desk_panel.WHOLE_VERSION) -> dict:
        """The desk panel view at `version`, which `schemas/desk-panel-view.schema.json` describes for 2.

        A watch released before version 2 asks for none, and reads 1. With
        `draw` it draws as `/next` does, so a draw that aged out is replaced,
        saved and counted as offered to `machine`. Without it, it reads the
        standing draw, and saves no draw and counts no offer. A pile is
        suggested only where `shows_piles` asks for one. A version the view
        does not come in is refused before anything is read or drawn.
        """
        try:
            desk_panel.checked_version(version)
        except ValueError as error:
            raise BadRequest(str(error)) from error
        config, now = self.config(), self.now()
        day, results, kept = self.day(config, now)
        piles = (kept.state or {}).get('piles') or {}
        selection, reason = self.panel_draw(config, kept.state, now, machine, draw)
        selection = desk_panel.shown_draw(selection, piles, shows_piles)
        suggested = ((selection or {}).get('offered') or [])[:1]
        items = self.choices(list(dict.fromkeys([*desk_panel.item_pursuits(day, config.pursuits), *suggested])), config, selection)
        life_source = next((source.id for source in config.registry.sources.values() if source.adapter == 'life'), None)
        return desk_panel.view(
            version=version,
            now=now,
            register=config.pursuits,
            piles=piles,
            usual=pursuits.usual_minutes(config.pursuits, kept.state['records']) if kept.state else {},
            day=day,
            selection=selection,
            suggestion_reason=reason,
            items=items,
            life=results.get(life_source) if life_source else None,
            problems=config.registry.problems,
        )

    def panel_draw(
        self, config: documents.Config, state: dict | None, now: dt.datetime, machine: str | None, draw: bool
    ) -> tuple[dict | None, str | None]:
        """The suggestion's draw, or None and why there is none. Only `draw` saves a draw or counts an offer."""
        if not config.pursuits or state is None:
            return None, NO_PURSUITS
        if draw:
            if not pursuits.ordered_rows(state):
                return None, NOTHING_TO_DRAW
            return self.drawn(config, state, now, machine, reroll=False), None
        standing = self.standing_draw(now)
        if standing is None:
            minutes = round(self.draw_lifetime.total_seconds() / 60)
            return None, f'no draw from the last {minutes} minutes stands, and this read did not ask for one'
        return pursuits.without_logged(standing), None

    def choices(self, names: list[str], config: documents.Config, selection: dict | None) -> dict[str, dict]:
        """Each named pursuit's resolve: the draw's entry where it answered, else a fresh read. Nothing is saved."""
        held = (selection or {}).get('resolved') or {}
        answered = {
            name: held[name]
            for name in names
            if isinstance(held.get(name), dict) and not held[name].get('error') and held[name].get('candidates')
        }
        return {**answered, **self.readers.resolve_all([name for name in names if name not in answered], config.pursuits)}

    def happened(self, since: str | None, until: str | None) -> dict:
        """`doit happened --json`: what every record says happened over a window."""
        config, now = self.config(), self.now()
        if since is None and until is None:
            since = happened.DEFAULT_SINCE
        try:
            start, stop = window.window(since, until, now)
        except window.Refused as error:
            raise BadRequest(str(error)) from error
        bounds = Bounds(start or happened.EARLIEST, stop or now)
        if bounds.start >= bounds.stop:
            end = f'its end at {until}' if until else 'now'
            raise BadRequest(f'the window starts at {since or "the earliest record"}, which is not before {end}.')
        results = self.readers.results(list(config.registry.completions.values()), bounds, now)
        groups = happened.fold(config.registry, results, self.kept(config, now), bounds, now)
        return {
            'schema_version': lanes.SCHEMA_VERSION,
            'generated_at': lanes.timestamp(now),
            'since': bounds.start.isoformat(timespec='seconds'),
            'until': bounds.stop.isoformat(timespec='seconds'),
            'days': bounds.days(),
            'asked': [lane.name for lane in groups],
            'unavailable': [lane.name for lane in groups if not lane.available],
            'partial': [lane.name for lane in groups if lane.available and lane.reason],
            'recorded_by': happened.groups_with_an_actor(groups),
            'unknown_actors': happened.unknown_actors(groups),
            'groups': [lanes.lane_to_dict(lane) for lane in groups],
            'problems': config.registry.problems,
        }

    def sources(self) -> dict:
        """`doit sources list --json`: every configured source, and whether it answers."""
        config, now = self.config(), self.now()
        bounds = window.day_of(now)
        everything = [*config.registry.sources.values(), *config.registry.completions.values()]
        results = self.readers.results(everything, bounds, now)
        return {
            'answers': [
                *(sources.answer('outstanding', source, results[source.id]) for source in config.registry.sources.values()),
                *(sources.answer('happened', source, results[source.id]) for source in config.registry.completions.values()),
            ],
            'problems': config.registry.problems,
        }

    def decide_ingestion_item(self, verb: str, key: str, body: dict, login: str) -> object:
        """Pass a person's placement or drop of an item on to ingestion, which records it as theirs, and answer the decisions it made."""
        sent = {name: value for name, value in body.items() if value is not None}
        try:
            return ingestion.decide(self.readers.app('ingestion'), verb, key, {**sent, 'login': login})
        except AppFailed as error:
            raise refusal_of(error) from error

    def take_forecast(self, budget: int | None = None) -> dict:
        """Take a forecast from the register, the focus and the tracked week as they stand, and store it.

        The day is ``budget`` where one is asked, and otherwise `forecast.daily_budget`'s:
        where the tracked week states hours, those hours less each fit row naming no pursuit, else its budget.
        """
        config, now = self.registered(), self.now()
        budget_from = self.daily_budget(config, now, budget)
        live = self.state(config, now)
        reading = forecast.forecast_from(
            config.pursuits,
            now,
            float(budget_from.minutes),
            live,
            self.store.journal_without_state_snapshots(),
            config.cycles,
            self.current_focus(),
            machine=MACHINE,
            stretches=self.goal_stretches(config.pursuits),
            budget_from=budget_from,
        )
        with self.store.write() as connection:
            self.store.add_reading(connection, dc.asdict(reading), stamp(now))
        return forecast.answered(reading)

    def readings(self) -> list[forecast.Reading]:
        return [forecast.reading_from(held) for held in self.store.readings()]

    def forecast_list(self, summaries: bool = False) -> list[dict]:
        answer = forecast.summarized if summaries else forecast.answered
        return [answer(reading) for reading in self.readings()]

    def forecast_show(self, handle: str) -> dict:
        held = self.store.newest_reading(handle)
        if held is None:
            raise NotFound('no forecast stored yet' if not handle else f'no forecast taken at {handle}')
        return forecast.answered(forecast.reading_from(held))

    def forecast_trend(self, days: int) -> dict:
        """The matured readings graded at one horizon, with the row `doit forecast trend` prints for each verdict."""
        if days not in forecast.HORIZONS:
            raise BadRequest(f'days must be one of {", ".join(str(horizon) for horizon in forecast.HORIZONS)}')
        stored = self.readings()
        verdicts = forecast.grade(stored, self.store.journal_without_state_snapshots(), self.now(), days, self.config().pursuits)
        return {
            'days': days,
            'readings': len(forecast.matured(stored, self.now(), days)),
            'verdicts': [dc.asdict(verdict) for verdict in verdicts],
            'rows': forecast.trend_rows(verdicts),
        }

    def tracked_week(self) -> dict:
        """`doit tracked-week show --json`: the tracked week, the version a set of it names, and the forecast's day.

        schemas/tracked-week.schema.json describes it. With none set, each field
        states nothing, and the version is the one a first set names.
        """
        config, now = self.config(), self.now()
        held = self.store.tracked_week()
        return tracked_week_answer(held, config.pursuits, self.daily_budget(config, now))

    def daily_budget(self, config: documents.Config, now: dt.datetime, asked: int | None = None) -> forecast.DailyBudget:
        """The forecast's day, from the fit where the tracked week states hours and nothing is ``asked``."""
        week = tracked_week.week_of(self.store.tracked_week())
        found = self.fit_of(config, now)[0] if asked is None and week is not None and week.hours is not None else None
        return forecast.daily_budget(week, found, asked)

    def fleet_hours(self, now: dt.datetime) -> fit.FleetHours | fit.Failed:
        """The fleet's hours with Claude in each whole Monday week the fit's row is the mean of, or why they could not be read."""
        try:
            found = self.readers.hours_with_claude_by_week(now, fit.FLEET_WEEKS)
        except ReadFailed as error:
            source_failed('fit-hours-with-claude', fit.FLEET_SOURCE, error.reason)
            return fit.Failed(fit.FLEET_SOURCE, error.reason)
        return fit.FleetHours([(dt.date.fromisoformat(week['starts_on']), float(week['hours'])) for week in found['weeks']])

    def current_habits(self) -> list[fit.Habit] | fit.Failed:
        """Every current habit in life with its minutes a day, or why they could not be read."""
        try:
            try:
                return fit.habits_of(self.readers.habits())
            except ValueError as error:
                raise ReadFailed(str(error)) from error
        except ReadFailed as error:
            source_failed('fit-habits', fit.HABITS_SOURCE, error.reason)
            return fit.Failed(fit.HABITS_SOURCE, error.reason)

    def in_force(self, now: dt.datetime, *, freeze: bool = False) -> list[goals.Goal]:
        """Each goal whose period holds today, the first set first, once due periods are closed."""
        held, _ = self.goal_rows(now, freeze=freeze)
        found = [goal_of_row(row) for row in held]
        return [goal for goal in found if goals.current_span(goal, now.date()) is not None]

    def fit_reads(self, now: dt.datetime) -> tuple[fit.FleetHours | fit.Failed, list[fit.Habit] | fit.Failed]:
        """The fleet's hours and life's habits that the fit prices, read side by side."""
        with ThreadPoolExecutor(max_workers=2) as pool:
            fleet_read = pool.submit(self.fleet_hours, now)
            habits_read = pool.submit(self.current_habits)
            return fleet_read.result(), habits_read.result()

    def fit_of(
        self,
        config: documents.Config,
        now: dt.datetime,
        proposed: dict[str, float] | None = None,
        priced: ScenarioRead | None = None,
        app_reads: tuple[fit.FleetHours | fit.Failed, list[fit.Habit] | fit.Failed] | None = None,
    ) -> tuple[fit.Fit, list[fit.Habit] | fit.Failed]:
        """The week's fit, and the habits life answered for it, read from the tracked week, the goals, the register, life and the warehouse.

        With ``priced``, the fit prices that scenario in force: its goals and
        its week, as `scenarios.priced_set` hands them. ``app_reads`` are the
        warehouse's and life's answers, read here where none are handed in.
        """
        week, covered, sittings = self.fit_inputs(config, now)
        in_force = self.in_force(now)
        fleet, habits = app_reads if app_reads is not None else self.fit_reads(now)
        unread: list[fit.Row] = []
        if priced is not None:
            in_force, covered = scenarios.priced_set(in_force, covered, priced.plan, priced.readings, config.pursuits)
            week = priced.week or TrackedWeek()
            unread = scenarios.unread_rows(priced.readings)
        try:
            found = fit.week_fit(week, config.pursuits, config.cycles, in_force, covered, sittings, habits, fleet, now, proposed, unread)
        except ValueError as error:
            raise BadRequest(str(error)) from error
        return found, habits

    def fit_inputs(self, config: documents.Config, now: dt.datetime) -> tuple[TrackedWeek, dict[str, str], dict[str, tuple[float, str]]]:
        """What the fit and the week view price each pursuit from: the tracked week, each covered pursuit's goal, and each sitting."""
        week = tracked_week.week_of(self.store.tracked_week()) or TrackedWeek()
        pacing = goals.pursuit_pacing(self.goal_stretches(config.pursuits), config.pursuits, now)
        return week, {name: ask.goal for name, ask in pacing.asks.items()}, self.sittings(config)

    def week_fit(self, amounts: list[str], scenario: str | None = None) -> dict:
        """`doit fit --json`: every row that takes time in this week, priced against the tracked week's hours.

        Each of ``amounts`` names a goal's amount as `<goal>=<n>`, which the fit
        prices in place of the goal's own, writing nothing. ``scenario`` prices
        that scenario's goals and week as an adoption would put them in force.
        """
        try:
            proposed = fit.proposed_amounts(amounts)
        except ValueError as error:
            raise BadRequest(str(error)) from error
        config, now = self.config(), self.now()
        priced = None
        if scenario is not None:
            row = self.listed_scenario(scenario)
            held_rows, periods = self.goal_rows(now)
            priced = self.priced_scenario(row, config, now, held_rows, periods, self.measure_reads(config, now))
        found, habits = self.fit_of(config, now, proposed, priced)
        return fit.answered(found, habits, now, scenario)

    def week(self) -> dict:
        """`doit week --json`: what each goal's period and each uncovered pursuit's week has left, with the days that carried it.

        It reads neither the warehouse nor life's habits, which the fit reads, so neither holds it up.
        """
        config, now = self.config(), self.now()
        in_force = self.in_force(now, freeze=True)
        week, covered, sittings = self.fit_inputs(config, now)
        asked = fit.pursuit_rows(week, config.pursuits, config.cycles, covered, sittings, now.date())
        reads = self.measure_reads(config, now)

        today = now.date()
        spans = {goal.name: span for goal in in_force if (span := goals.current_span(goal, today)) is not None}

        def position(goal: goals.Goal) -> tuple[fit.Done, fit.Done | None]:
            bounds = spans[goal.name].bounds()
            done, error = self.read_done(reads, goal, bounds)
            minutes = None
            if goal.measure != measures.PURSUIT and goal.minutes_per_unit is not None and goal.pursuit in config.pursuits:
                try:
                    logged = reads.logged_minutes(goal.pursuit, bounds)
                    minutes = None if logged is None else fit.Done(logged, None)
                except ReadFailed as failed:
                    minutes = fit.Done(None, failed.reason)
            return fit.Done(done, error), minutes

        with ThreadPoolExecutor(max_workers=max(len(in_force), 1)) as pool:
            positions = dict(zip((goal.name for goal in in_force), pool.map(position, in_force), strict=True))
        goal_done = {name: found_position for name, (found_position, _) in positions.items()}
        pursuit_minutes = {name: minutes for name, (_, minutes) in positions.items() if minutes is not None}
        state = reads.state() if config.pursuits else {}
        return fit.week_view(asked, in_force, goal_done, pursuit_minutes, state, config.pursuits, now)

    def set_tracked_week(self, body: dict, loaded: str, edited_by: str) -> dict:
        """Replace the tracked week, built on the version `loaded`, which a version another set moved past refuses with 409.

        A set naming what the week already holds writes nothing whatever version
        it names. So a set sent again after its answer was lost is answered with
        `changed: false`, as a document save is. A `habits_inside` row is
        checked against the register only where the set adds or changes it.
        """
        config, now = self.config(), self.now()
        declared = config.pursuits
        at = stamp(now)
        with self.store.write() as connection:
            held = Store.tracked_week_in(connection)
            week = tracked_week.week_of(held)
            try:
                asked = tracked_week.checked(body, declared, week)
            except ValueError as error:
                raise BadRequest(str(error)) from error
            changed = week != asked
            if changed:
                holds = documents.NOTHING_SAVED if week is None else documents.week_version(week)
                if loaded != holds:
                    raise stale_tracked_week(loaded, holds, held)
                Store.put_tracked_week(connection, {**dc.asdict(asked), 'edited_by': edited_by}, at)
                held = Store.tracked_week_in(connection)
        # The day reads the fit, which closes goal periods and asks apps, so it runs once the write lock is let go.
        return {'tracked_week': tracked_week_answer(held, declared, self.daily_budget(config, now)), 'changed': changed}

    def measure_reads(self, config: documents.Config, now: dt.datetime) -> MeasureReads:
        return MeasureReads(
            self.readers,
            config.pursuits,
            lambda: self.state(config, now),
            now,
            lambda: [goal_of_row(row) for row in self.store.goals()],
        )

    def due_closes(self, now: dt.datetime) -> list[tuple[goals.Goal, goals.Due, dict[str, dict]]]:
        """Each goal with a period to close or turn unreviewed, read on a read connection, so most reads stop here."""
        with self.store.connect() as connection:
            held = Store.goals_in(connection)
            rows = Store.goal_periods_in(connection)
        by_goal: dict[str, list[dict]] = {}
        for row in rows:
            by_goal.setdefault(row['goal'], []).append(row)
        found = []
        for row in held:
            goal = goal_of_row(row)
            closing = goals.due(goal, by_goal.get(goal.name, []), now)
            if closing.new or closing.turning:
                found.append((goal, closing, {period['starts_on']: period for period in by_goal.get(goal.name, [])}))
        return found

    def close_due_periods(self, now: dt.datetime, *, freeze: bool = True) -> bool:
        """Close each period that has ended, writing it at the amount in force, and say whether this wrote.

        With ``freeze``, the goal's older pending period turns
        `renewed_unreviewed`, its done frozen then. Each turning period's done
        is read before the write lock, the reads side by side, and one whose
        measure fails to read stays pending, its source logged. Without it,
        nothing is read, so `next`, `today` and the dashboard wait on no app,
        and the next goal read turns what is owed. Two closes at once write one
        row. The standing draw is retired only where this wrote.
        """
        due = self.due_closes(now)
        if not due:
            return False
        frozen: dict[tuple[str, str], float] = {}
        if freeze:
            reads = self.measure_reads(self.config(), now)
            asked = []
            for goal, closing, rows in due:
                new = {span.starts_on: span for span in closing.new}
                asked += [(goal, starts_on, new.get(starts_on) or span_of(rows[starts_on.isoformat()])) for starts_on in closing.turning]
            with ThreadPoolExecutor(max_workers=max(len(asked), 1)) as pool:
                found = list(pool.map(lambda turning: self.read_done(reads, turning[0], turning[2].bounds())[0], asked))
            frozen = {
                (goal.name, starts_on.isoformat()): done
                for (goal, starts_on, _), done in zip(asked, found, strict=True)
                if done is not None
            }
        at = stamp(now)
        wrote = False
        with self.store.write() as connection:
            for goal, closing, _ in due:
                new_starts = {span.starts_on for span in closing.new}
                for span in closing.new:
                    done = frozen.get((goal.name, span.starts_on.isoformat()))
                    turned = span.starts_on in closing.turning and done is not None
                    row = {
                        'goal': goal.name,
                        'starts_on': span.starts_on.isoformat(),
                        'ends_on': span.ends_on.isoformat(),
                        'amount': goal.amount,
                        'done': done if turned else None,
                        'closed_at': at,
                        'frozen_at': at if turned else None,
                        'review': goals.UNREVIEWED if turned else goals.PENDING,
                        'reviewed_at': at if turned else None,
                    }
                    wrote |= Store.insert_period(connection, row, at)
                for starts_on in closing.turning:
                    done = frozen.get((goal.name, starts_on.isoformat()))
                    if starts_on not in new_starts and done is not None:
                        wrote |= Store.freeze_period(connection, goal.name, starts_on.isoformat(), done, goals.UNREVIEWED, None, at)
        if wrote:
            self.retire_draw(now)
        return wrote

    def goal_rows(self, now: dt.datetime, *, freeze: bool = True) -> tuple[list[dict], dict[str, list[dict]]]:
        """Every goal, and each goal's closed periods, oldest first, once each period that has ended is closed.

        Every read of a goal's periods comes through here, so none reads them
        before the close. ``freeze`` is `close_due_periods`'s.
        """
        self.close_due_periods(now, freeze=freeze)
        periods: dict[str, list[dict]] = {}
        for row in self.store.goal_periods():
            periods.setdefault(row['goal'], []).append(row)
        return self.store.goals(), periods

    def read_done(self, reads: MeasureReads, goal: goals.Goal, bounds: Bounds) -> tuple[float | None, str | None]:
        """What the goal's measure counts inside ``bounds``, or None and why it could not be read."""
        try:
            return reads.done(goal, bounds), None
        except ReadFailed as error:
            return None, error.reason

    def done_toward_target(self, reads: MeasureReads, goal: goals.Goal, now: dt.datetime) -> float:
        """What counts toward the goal's target since it started: 0 before its start. ReadFailed where its measure cannot be read."""
        if goal.target is None or now.date() < goal.starts_on:
            return 0.0
        return reads.done(goal, Bounds(window.first_instant(goal.starts_on), now))

    def measured_rate(self, reads: MeasureReads, goal: goals.Goal, closed: list[dict]) -> float | None:
        """The minutes the paced pursuit logged for each unit finished over the closed periods, or None where nothing measures one."""
        if goal.measure == measures.PURSUIT or not closed:
            return None
        bounds = Bounds(window.first_instant(dt.date.fromisoformat(closed[0]['starts_on'])), span_of(closed[-1]).bounds().stop)
        minutes = reads.logged_minutes(goal.pursuit, bounds)
        if minutes is None:
            return None
        return goals.measured_minutes_per_unit(minutes, reads.done(goal, bounds))

    def goal_answer(self, row: dict, closed: list[dict], reads: MeasureReads, now: dt.datetime, *, priced: bool = False) -> dict:
        """One goal as the list and show answer it: its record, the period it stands in now, and the period that waits.

        ``priced`` adds what the waiting period's review weighs, which reads the measure again.
        """
        goal, today = goal_of_row(row), now.date()
        span = goals.current_span(goal, today)
        current = None
        if span is not None:
            done, error = self.read_done(reads, goal, span.bounds())
            current = position_answer(goal, span, done, error, now)
        waiting_row = goals.waiting(goal, closed)
        waiting = None
        if waiting_row is not None:
            live, error = self.read_done(reads, goal, span_of(waiting_row).bounds())
            waiting = period_answer(goal, waiting_row, live, error, self.review_prices(reads, goal, closed, now) if priced else {})
        return {**goal_record(row, today), 'current': current, 'waiting': waiting}

    def written_goal(self, row: dict, now: dt.datetime) -> dict:
        """A goal as a write answers it, standing as the list shows it, so the writer sees where it stands.

        It reads the goal's measure and may build the pursuits' state, which
        writes, so it runs after the write lock is let go, never inside it.
        """
        return self.goal_answer(row, self.store.goal_periods(row['name']), self.measure_reads(self.config(), now), now)

    def review_prices(self, reads: MeasureReads, goal: goals.Goal, closed: list[dict], now: dt.datetime) -> dict:
        """What a waiting period's review weighs: the amount `recalculate` sets, the measured rate, and the finish date at this pace."""
        prices: dict[str, Any] = {'proposed_amount': None, 'measured_minutes_per_unit': None, 'finish_on': None}
        try:
            toward = self.done_toward_target(reads, goal, now)
            prices['proposed_amount'] = goals.proposed_amount(goal, toward, now.date())
            finish = goals.finish_on(goal, toward, goal.amount, now.date())
            prices['finish_on'] = None if finish is None else finish.isoformat()
            prices['measured_minutes_per_unit'] = self.measured_rate(reads, goal, closed)
        except ReadFailed:
            pass
        return prices

    def goals_list(self) -> dict:
        """`doit goals list --json`: every goal, the period each stands in now, each period that waits, and each running goal's long run.

        Every goal's answer and every long-run row are read at once, so the
        slowest app sets how long the list takes, and one app failing costs
        only its own rows.
        """
        now = self.now()
        held, periods = self.goal_rows(now)
        reads = self.measure_reads(self.config(), now)
        running = [row for row in held if row['ended_at'] is None]
        with ThreadPoolExecutor(max_workers=max(len(held) + len(running), 1)) as pool:
            answering = [pool.submit(self.goal_answer, row, periods.get(row['name'], []), reads, now) for row in held]
            reading = [pool.submit(self.long_run_row, goal_of_row(row), reads, now) for row in running]
            answers = [found.result() for found in answering]
            rows = [found.result() for found in reading]
        return {
            'schema_version': goals.SCHEMA_VERSION,
            'goals': answers,
            'waiting': sum(1 for found in answers if found['waiting']),
            'long_run': rows,
        }

    def long_run_row(self, goal: goals.Goal, reads: MeasureReads, now: dt.datetime) -> dict:
        """One goal's long-run row, as `doit.long_run` reads it, or a row that shows no figure and says why its read failed.

        Its reads log under a source of their own. The goal's period reads the
        same measure in the same list, so one failure of the app logs once under each.
        """
        source = long_run.source_of(goal)
        try:
            basis = long_run.basis_of(goal)
            if basis == long_run.APP_TOTAL:
                found = reads.held(goal, source)
                return long_run.total_row(goal, found, self.minutes_on_pursuit(reads, goal, now, source), now)
            if basis == long_run.TARGET:
                if now.date() < goal.starts_on:
                    toward, per_year = 0.0, reads.done(goal, goals.last_year(now), source)
                else:
                    spans = [Bounds(window.first_instant(goal.starts_on), now), goals.last_year(now)]
                    toward, per_year = reads.done_within(goal, spans, source)
                return long_run.target_row(goal, toward, per_year, self.minutes_on_pursuit(reads, goal, now, source), now)
            return long_run.rate_row(goal, reads.done_within(goal, long_run.rate_weeks(now), source))
        except ReadFailed as error:
            return long_run.failed_row(goal, error.reason)
        except Exception as error:
            # A reader's own fault costs its row, never the list the other goals are in.
            reason = f'the long-run read of goal {goal.name} failed: {type(error).__name__}: {error}'
            source_failed(source, measures.read_of(goal.measure), reason, exc_info=True)
            return long_run.failed_row(goal, reason)

    @staticmethod
    def minutes_on_pursuit(reads: MeasureReads, goal: goals.Goal, now: dt.datetime, source: str) -> float | None:
        """Every minute logged on the timed pursuit an app measure's goal paces, or None where it paces none."""
        if goal.measure == measures.PURSUIT:
            return None
        try:
            return reads.logged_minutes(goal.pursuit, long_run.ever(now))
        except ReadFailed as error:
            source_failed(source, 'journal', error.reason)
            raise

    def goal_show(self, name: str, what_ifs: list[float]) -> dict:
        """`doit goals show --json`: one goal both ways, as a count by a date divided down and each amount rolled up to a date.

        Its rows are the last year's rate, each amount in ``what_ifs``, the line
        through the target, and the amount in force.
        """
        if any(amount <= 0 for amount in what_ifs):
            raise BadRequest('an amount to price is a number above 0')
        now = self.now()
        held, periods = self.goal_rows(now)
        row = next((found for found in held if found['name'] == name), None)
        if row is None:
            raise NotFound(f'no goal named {name}; `doit goals list` names each one')
        config = self.config()
        reads = self.measure_reads(config, now)
        closed = periods.get(name, [])
        answer = self.goal_answer(row, closed, reads, now, priced=True)
        goal = goal_of_row(row)
        timed = pursuits.is_timed(config.pursuits[goal.pursuit]) if goal.pursuit in config.pursuits else None
        today = now.date()
        measured, measured_error = self.read_done(reads, goal, goals.last_year(now))
        try:
            toward, toward_error = self.done_toward_target(reads, goal, now), None
        except ReadFailed as error:
            toward, toward_error = 0.0, error.reason
        return {
            'schema_version': goals.SCHEMA_VERSION,
            'goal': answer,
            'readings': reading_rows(goal, measured, what_ifs, toward, today, 'the last year'),
            'done_toward_target': None if toward_error else toward,
            'readings_errors': [error for error in (measured_error, toward_error) if error],
            'rate_line': goals.rate_line(
                goal, goal.amount, timed, reads.sitting(goal.pursuit) if goal.measure == measures.PURSUIT else None
            ),
            'periods': [period_answer(goal, period, None, None, {}) for period in closed],
        }

    def goal_periods_waiting(self) -> dict:
        """`doit goals periods list --json`: each closed period that waits for review, with what each answer would set."""
        listed = self.goals_list_priced()
        return {'schema_version': goals.SCHEMA_VERSION, 'periods': listed}

    def goals_list_priced(self) -> list[dict]:
        now = self.now()
        held, periods = self.goal_rows(now)
        reads = self.measure_reads(self.config(), now)
        waiting = []
        for row in held:
            closed = periods.get(row['name'], [])
            if goals.waiting(goal_of_row(row), closed) is not None:
                found = self.goal_answer(row, closed, reads, now, priced=True)['waiting']
                if found is not None:
                    waiting.append({**found, 'goal_version': goal_version(row)})
        return waiting

    def goal_periods_waiting_named(self, now: dt.datetime) -> list[tuple[str, str]]:
        """Each goal with a closed period that waits for review, and that period's span, closed without a read."""
        held, periods = self.goal_rows(now, freeze=False)
        named = []
        for row in held:
            goal = goal_of_row(row)
            waiting = goals.waiting(goal, periods.get(row['name'], []))
            if waiting is not None:
                named.append((goal.name, goals.span_text(goal, span_of(waiting))))
        return named

    def goal_history(self, name: str | None) -> dict:
        """`doit goals history --json`: every change to each goal and its periods, by name, oldest first."""
        rows, _ = self.goal_rows(self.now())
        held = {row['name']: row for row in rows}
        if name is not None and name not in held:
            raise NotFound(f'no goal named {name}; `doit goals list` names each one')
        units = {found: row['settings']['unit'] for found, row in held.items()}
        changes = history_changes(self.store.history('goals', name), self.store.goal_period_history(name), units)
        return {'schema_version': goals.SCHEMA_VERSION, 'changes': changes}

    def change_history(self) -> dict:
        """`GET /api/v1/history`: every change of each kind `change_history.KINDS` names, by name, oldest first."""
        now = self.now()
        rows, _ = self.goal_rows(now, freeze=False)
        units = {row['name']: row['settings']['unit'] for row in rows}
        goal_versions = self.store.history('goals')
        goal_changes = history_changes(goal_versions, self.store.goal_period_history(None), units)
        pacing = change_history.pacing_changes(self.goal_stretches(self.config().pursuits), goal_versions, now, stamp)
        changes = change_history.changes(
            change_history.goal_rows(goal_changes),
            pacing,
            change_history.pursuit_changes(self.store.history('pursuits')),
            change_history.tracked_week_changes(self.store.history('tracked_week')),
            change_history.scenario_changes(self.store.history('scenarios')),
        )
        return {'schema_version': 1, 'changes': changes}

    def goal_versions(self, name: str) -> list[dict]:
        """Every saved version of one goal, oldest first, in the shape a record's versions answer, with when and why it ended."""
        return [
            {
                'name': version['name'],
                'settings': json.loads(version['settings']),
                'ended_at': version['ended_at'],
                'end_reason': version['end_reason'],
                'edited_by': version['set_by'],
                'valid_from': version['valid_from'],
                'valid_to': version['valid_to'],
            }
            for version in self.store.history('goals', name)
        ]

    def set_goal(self, name: str, asked: dict, loaded: str, set_by: str, taken: Collection[str] = ()) -> dict:
        """Set a goal from its whole settings, built on the version `loaded`, which another write moved past refuses with 409.

        A goal not yet held is set on NOTHING_SAVED. A set of the settings
        already held writes nothing whatever version it names. An amount left
        out is derived from the target and the end, and `rate_basis: measured`
        with no rate takes the rate its closed periods measured. A habit goal
        asks life for its habit first, so an id life lacks is refused. ``taken``
        names each word a route under /goals takes, which no goal is named.
        """
        now = self.now()
        today = now.date()
        held_rows, held_periods = self.goal_rows(now)
        named = {row['name']: row for row in held_rows}
        held = goal_of_row(named[name]) if name in named else None
        config = self.config()
        try:
            settings = goals.checked(name, asked, config.pursuits, today, held, taken)
        except ValueError as error:
            raise BadRequest(str(error)) from error
        settings = self.prepared_goal(name, settings, held, held_periods.get(name, []), self.measure_reads(config, now), now)
        at = stamp(now)
        with self.store.write() as connection:
            rows = {row['name']: row for row in Store.goals_in(connection)}
            row = rows.get(name)
            # Setting an ended goal would end its end, so it is a change, which the refusal meets.
            changed = row is None or row['ended_at'] is not None or row['settings'] != settings
            if changed:
                beside = [goal_of_row(found) for other, found in rows.items() if other != name]
                self.put_checked_goal(connection, name, settings, row, beside, loaded, set_by, config, today, at)
            stored = next(found for found in Store.goals_in(connection) if found['name'] == name)
        if changed:
            self.retire_draw(now)
        return {'goal': self.written_goal(stored, now), 'changed': changed}

    def prepared_goal(
        self,
        name: str,
        settings: dict,
        held: goals.Goal | None,
        closed: list[dict],
        reads: MeasureReads,
        now: dt.datetime,
        toward: float | None = None,
    ) -> dict:
        """The settings a set of the goal writes, from settings `goals.checked` passed, refused before any write.

        A habit goal asks life for its habit, so an id life lacks is refused.
        An amount left out derives from the target and the end, from
        ``toward`` where it was read already. `rate_basis: measured` with no
        rate takes the rate ``closed`` measured.
        """
        today = now.date()
        draft = goals.goal_of(name, {**settings, 'amount': settings['amount'] or 0.0})
        prepared = dict(settings)
        try:
            if draft.measure == 'life.habit_completions' and (held is None or held.measure_of != draft.measure_of):
                try:
                    self.readers.habit(str(draft.measure_of))
                except Gone as error:
                    raise BadRequest(f'measure_of={draft.measure_of}: life holds no habit {draft.measure_of}') from error
            if prepared['amount'] is None:
                done = self.done_toward_target(reads, draft, now) if toward is None else toward
                prepared['amount'] = goals.proposed_amount(draft, done, today)
                if not prepared['amount']:
                    raise BadRequest(
                        f'goal {name} has met its target of {goals.amount_text(draft.target or 0, draft.unit)}, so no amount derives'
                    )
            if prepared.get('rate_basis') == goals.MEASURED and prepared.get('minutes_per_unit') is None:
                rate = self.measured_rate(reads, draft, closed)
                if rate is None:
                    raise BadRequest(
                        f'goal {name} has no closed period whose paced pursuit logged minutes and finished a unit, '
                        'so no rate is measured yet; give --minutes-per-unit a number'
                    )
                prepared['minutes_per_unit'] = rate
        except ReadFailed as error:
            raise refusal_of(error) from error
        return prepared

    @staticmethod
    def put_checked_goal(
        connection: sa.Connection,
        name: str,
        settings: dict,
        row: dict | None,
        beside: list[goals.Goal],
        loaded: str,
        set_by: str,
        config: documents.Config,
        today: dt.date,
        at: str,
    ) -> None:
        """Write a goal's new settings inside the set's transaction.

        Refused where its version moved, or where `goals.set_refusal` refuses
        it beside ``beside``, every other goal as it stands once the write lands.
        """
        if loaded != goal_version(row):
            raise stale_goal(name, loaded, row)
        held = None if row is None else goal_of_row(row)
        closed = row is not None and bool(Store.goal_periods_in(connection, name))
        refused = goals.set_refusal(name, settings, held, beside, closed, config.pursuits, config.cycles, today)
        if refused is not None:
            raise Conflict(refused)
        Store.put_goal(
            connection, {'name': name, 'settings': settings, 'ended_at': None, 'end_reason': None, 'set_by': set_by, 'set_at': at}, at
        )

    def end_freezes(
        self, goal: goals.Goal, closed: list[dict], answered: str | None, note: str | None, now: dt.datetime
    ) -> list[PeriodFreeze]:
        """How an end freezes each of the goal's pending periods: ``answered``, or the newest, `ended`, and each other unreviewed.

        Each done is read now, side by side. One whose measure fails to read
        freezes with none, its note saying why, so a goal whose measure is gone
        can still end. ``note`` is kept on the period answered.
        """
        pending = goals.pending(closed)
        if not pending:
            return []
        ended = answered or pending[-1]['starts_on']
        reads = self.measure_reads(self.config(), now)
        with ThreadPoolExecutor(max_workers=len(pending)) as pool:
            found = list(pool.map(lambda row: self.read_done(reads, goal, span_of(row).bounds()), pending))
        freezes = []
        for row, (done, error) in zip(pending, found, strict=True):
            mine = row['starts_on'] == ended
            said = [*([note] if mine and note else []), *([f'not counted: {error}'] if error else [])]
            freezes.append(
                PeriodFreeze(row['starts_on'], done, goals.ANSWERS['end'] if mine else goals.UNREVIEWED, '; '.join(said) or None)
            )
        return freezes

    def end_goal(self, name: str, reason: str, loaded: str, ended_by: str) -> dict:
        """End a goal now, built on the version `loaded`. Each of its periods that has not frozen freezes, as `end_freezes` says.

        Ending one already ended writes nothing.
        """
        why = reason.strip()
        if not why:
            raise BadRequest('reason is required: why the goal ends')
        now = self.now()
        held, periods = self.goal_rows(now)
        row = next((found for found in held if found['name'] == name), None)
        if row is None:
            raise NotFound(f'no goal named {name}; `doit goals list` names each one')
        if row['ended_at'] is not None:
            return {'goal': self.written_goal(row, now), 'changed': False}
        freezes = self.end_freezes(goal_of_row(row), periods.get(name, []), None, None, now)
        at = stamp(now)
        with self.store.write() as connection:
            current = next((found for found in Store.goals_in(connection) if found['name'] == name), None)
            if current is None:
                raise NotFound(f'no goal named {name}')
            changed = current['ended_at'] is None
            if changed:
                if loaded != goal_version(current):
                    raise stale_goal(name, loaded, current)
                Store.put_goal(connection, {**current, 'ended_at': at, 'end_reason': why, 'set_by': ended_by, 'set_at': at}, at)
                for freeze in freezes:
                    Store.freeze_period(connection, name, freeze.starts_on, freeze.done, freeze.review, freeze.note, at)
            stored = next(found for found in Store.goals_in(connection) if found['name'] == name)
        if changed:
            self.retire_draw(now)
        return {'goal': self.written_goal(stored, now), 'changed': changed}

    def answer_period(self, name: str, starts_on: str, body: dict, answered_by: str) -> dict:
        """Answer the review of a closed period: renew, recalculate, change or end, its done frozen and the goal set in one write.

        An answer to a period that no longer waits is refused with 409, naming
        its state, except the same answer sent again after it landed, which
        writes nothing. The period's done is read first, and a measure that
        fails to read refuses each answer but `end`, naming the source. An `end`
        freezes as `end_goal` does, so it lands whatever reads.
        """
        verb = str(body['answer'])
        review = goals.ANSWERS[verb]
        amount = body.get('amount')
        if verb == 'change' and amount is None:
            raise BadRequest('change sets the amount, so give one')
        if verb != 'change' and amount is not None:
            raise BadRequest(f'{verb} sets no amount of its own; change sets the one given')
        now = self.now()
        today = now.date()
        held, periods = self.goal_rows(now)
        row = next((found for found in held if found['name'] == name), None)
        period = next((found for found in periods.get(name, []) if found['starts_on'] == starts_on), None)
        if row is None or period is None:
            raise NotFound(f'goal {name} has no closed period from {starts_on}; `doit goals periods list` names each that waits')
        goal = goal_of_row(row)
        if period['review'] != goals.PENDING:
            if period['review'] == review and (verb != 'change' or (amount is not None and goal.amount == float(amount))):
                return {'goal': self.written_goal(row, now), 'period': period_answer(goal, period, None, None, {}), 'changed': False}
            raise Conflict(no_longer_waits(name, period))
        freezes: list[PeriodFreeze] = []
        if verb == 'end':
            freezes = self.end_freezes(goal, periods.get(name, []), starts_on, body.get('note'), now)
        else:
            reads = self.measure_reads(self.config(), now)
            try:
                freezes = [PeriodFreeze(starts_on, reads.done(goal, span_of(period).bounds()), review, body.get('note'))]
                if verb == 'recalculate':
                    amount = goals.proposed_amount(goal, self.done_toward_target(reads, goal, now), today)
                    if amount is None:
                        raise BadRequest(
                            f'goal {name} has no target and end to divide down, or no period left, '
                            'so nothing recalculates; change sets an amount'
                        )
            except ReadFailed as error:
                raise refusal_of(error) from error
        if amount is not None:
            try:
                amount = goals.checked_number(amount, 'amount')
            except ValueError as error:
                raise BadRequest(str(error)) from error
        at = stamp(now)
        with self.store.write() as connection:
            current = next((found for found in Store.goals_in(connection) if found['name'] == name), None)
            if current is None:
                raise NotFound(f'no goal named {name}')
            if str(body.get('version')) != goal_version(current):
                raise stale_goal(name, str(body.get('version')), current)
            for freeze in freezes:
                if not Store.freeze_period(connection, name, freeze.starts_on, freeze.done, freeze.review, freeze.note, at) and (
                    freeze.starts_on == starts_on
                ):
                    held_period = next(found for found in Store.goal_periods_in(connection, name) if found['starts_on'] == starts_on)
                    raise Conflict(no_longer_waits(name, held_period))
            if verb == 'end':
                Store.put_goal(
                    connection,
                    {
                        **current,
                        'ended_at': at,
                        'end_reason': f'ended at the review of the period from {starts_on}',
                        'set_by': answered_by,
                        'set_at': at,
                    },
                    at,
                )
            elif amount is not None and amount != current['settings']['amount']:
                Store.put_goal(
                    connection, {**current, 'settings': {**current['settings'], 'amount': amount}, 'set_by': answered_by, 'set_at': at}, at
                )
            stored = next(found for found in Store.goals_in(connection) if found['name'] == name)
            answered = next(found for found in Store.goal_periods_in(connection, name) if found['starts_on'] == starts_on)
        self.retire_draw(now)
        return {
            'goal': self.written_goal(stored, now),
            'period': period_answer(goal_of_row(stored), answered, None, None, {}),
            'changed': True,
        }

    def sittings(self, config: documents.Config) -> dict[str, tuple[float, str]]:
        """Each pursuit's usual sitting in minutes, and where the figure comes from."""
        return {
            name: (found.minutes, found.source)
            for name, found in forecast.durations(config.pursuits, self.store.journal_without_state_snapshots()).items()
        }

    def listed_scenario(self, name: str) -> dict:
        """The scenario saved by ``name``, refused with 404 where none is or it was deleted."""
        row = next((found for found in self.store.scenarios() if found['name'] == name), None)
        if row is None or row['deleted_at'] is not None:
            raise NotFound(f'no scenario named {name}; `doit scenarios list` names each one')
        return row

    def scenario_list(self) -> dict:
        """`doit scenarios list --json`: every saved scenario, newest edit first, and the text the goals in force make."""
        now = self.now()
        today = now.date()
        held_rows, _ = self.goal_rows(now, freeze=False)
        running = [(row['name'], row['settings']) for row in held_rows if goals.runs(goal_of_row(row), today)]
        from_goals = scenarios.text_from_goals(running, tracked_week.week_of(self.store.tracked_week()), today)
        rows = [row for row in self.store.scenarios() if row['deleted_at'] is None]
        return scenarios.listed_answer(rows, documents.version_of, from_goals)

    def scenario_read(
        self,
        row: dict,
        config: documents.Config,
        now: dt.datetime,
        held_rows: list[dict],
        periods: dict[str, list[dict]],
        reads: MeasureReads,
        goal_routes: Collection[str] = (),
    ) -> ScenarioRead:
        """``row`` read against the register and the goals held: each goal's figures, and what adopting it writes.

        Its goals are checked as a read checks them, so one whose first period
        has passed still reads, and the plan carries the refusal a set would
        meet. Each goal's done toward its target and its preparation, as a set
        prepares it, read side by side. A text that does not read raises
        ScenarioUnread.
        """
        today, name = now.date(), row['name']
        held = {found['name']: goal_of_row(found) for found in held_rows}
        try:
            found = scenarios.parsed(row['text'])
            checked = scenarios.checked(found, config.pursuits, today, held, goal_routes, starts_any_period=True)
        except ValueError as error:
            raise ScenarioUnread(f'scenario {name} does not read: {error}. `doit scenarios edit {name}` mends it') from error
        try:
            scenarios.checked(found, config.pursuits, today, held, goal_routes)
            strict = None
        except ValueError as error:
            strict = str(error)

        def prepare(item: tuple[str, dict]) -> tuple[scenarios.Toward, dict | None, str | None]:
            goal_name, settings = item
            draft = goals.goal_of(goal_name, {**settings, 'amount': settings['amount'] or 0.0})
            try:
                toward = scenarios.Toward(self.done_toward_target(reads, draft, now))
            except ReadFailed as error:
                toward = scenarios.Toward(None, error.reason)
            if toward.done is None and settings['amount'] is None:
                return toward, None, f'its amount derives from what is done toward its target, which failed to read: {toward.failed}'
            closed = periods.get(goal_name, [])
            try:
                return toward, self.prepared_goal(goal_name, settings, held.get(goal_name), closed, reads, now, toward.done), None
            except RequestFailed as error:
                return toward, None, str(error)

        items = list(checked.goals.items())
        with ThreadPoolExecutor(max_workers=max(len(items), 1)) as pool:
            prepared = dict(zip((goal_name for goal_name, _ in items), pool.map(prepare, items), strict=True))
        toward = {goal_name: found[0] for goal_name, found in prepared.items()}
        wanted = {goal_name: found[1] for goal_name, found in prepared.items() if found[1] is not None}
        failed = {goal_name: found[2] for goal_name, found in prepared.items() if found[2] is not None}
        readings = scenarios.readings(checked, toward, config.pursuits, self.sittings(config), today, wanted)
        week = tracked_week.week_of(self.store.tracked_week())
        plan = scenarios.adoption(
            name,
            checked,
            wanted,
            failed,
            list(held.values()),
            {found['name']: found['settings'] for found in held_rows},
            {goal_name for goal_name, closed in periods.items() if closed},
            week,
            config.pursuits,
            config.cycles,
            today,
        )
        if strict is not None:
            plan = dc.replace(plan, refused=strict)
        basis = adoption_basis(row, held_rows, week)
        plan_version = documents.version_of(
            json.dumps({'plan': scenarios.adoption_answer(plan), 'basis': basis}, sort_keys=True, default=str)
        )
        return ScenarioRead(row, checked, readings, plan, plan_version, basis)

    def priced_scenario(
        self,
        row: dict,
        config: documents.Config,
        now: dt.datetime,
        held_rows: list[dict],
        periods: dict[str, list[dict]],
        reads: MeasureReads,
        goal_routes: Collection[str] = (),
    ) -> ScenarioRead:
        """`scenario_read`, refused with 409 where the text does not read, because such a scenario prices nothing."""
        try:
            return self.scenario_read(row, config, now, held_rows, periods, reads, goal_routes)
        except ScenarioUnread as error:
            raise Conflict(str(error)) from error

    def scenario_show(self, name: str, goal_routes: Collection[str] = ()) -> dict:
        """`doit scenarios show --json`: one scenario's text, each goal read every way, its months, and what adopting it writes.

        schemas/scenario.schema.json describes it. A text that does not read
        still answers its text and version, so an edit can mend it, with
        `read_failed` saying why and nothing read.
        """
        config, now = self.config(), self.now()
        row = self.listed_scenario(name)
        held_rows, periods = self.goal_rows(now)
        answer = {'schema_version': scenarios.SCHEMA_VERSION, **scenario_record(row), 'text': row['text']}
        try:
            read = self.scenario_read(row, config, now, held_rows, periods, self.measure_reads(config, now), goal_routes)
        except ScenarioUnread as error:
            return {
                **answer,
                'read_failed': str(error),
                'note': None,
                'week_hours': None,
                'taken': None,
                'goals': [],
                'months': [],
                'adoption': None,
            }
        return {
            **answer,
            'read_failed': None,
            'note': read.checked.note,
            'week_hours': read.checked.week_hours,
            'taken': read.checked.taken,
            'goals': [scenarios.reading_answer(reading) for reading in read.readings],
            'months': scenarios.months(read.readings, now.date()),
            'adoption': {'plan_version': read.plan_version, **scenarios.adoption_answer(read.plan)},
        }

    def scenario_compare(self, names: list[str]) -> dict:
        """`doit scenarios compare --json`: the scenarios named, side by side, each fit priced as adopting it would put it in force.

        schemas/scenario-compare.schema.json describes it. The warehouse and
        life are read once for every scenario's fit, beside the scenarios' own reads.
        """
        if not names:
            raise BadRequest('name each scenario to compare, as `doit scenarios compare <name> <name>`')
        repeated = sorted({name for name in names if names.count(name) > 1})
        if repeated:
            raise BadRequest(f'{", ".join(repeated)}: named twice; name each scenario once')
        config, now = self.config(), self.now()
        rows = [self.listed_scenario(name) for name in names]
        held_rows, periods = self.goal_rows(now)
        reads = self.measure_reads(config, now)
        with ThreadPoolExecutor(max_workers=len(rows) + 1) as pool:
            app_reading = pool.submit(self.fit_reads, now)
            reading = [pool.submit(self.priced_scenario, row, config, now, held_rows, periods, reads) for row in rows]
            app_reads = app_reading.result()
            found = [read.result() for read in reading]
        current, _ = self.fit_of(config, now, app_reads=app_reads)
        columns = [
            scenarios.Column(
                read.row['name'],
                read.checked.note,
                read.version,
                read.week,
                read.readings,
                self.fit_of(config, now, priced=read, app_reads=app_reads)[0],
                scenarios.months(read.readings, now.date()),
            )
            for read in found
        ]
        return scenarios.compare_answer(columns, current)

    def scenario_history(self, name: str) -> dict:
        """`doit scenarios history --json`: every saved version of one scenario, deletes among them, oldest first."""
        versions = self.store.history('scenarios', name)
        if not versions:
            raise NotFound(f'no scenario was ever named {name}; `doit scenarios list` names each one')
        return {
            'schema_version': scenarios.SCHEMA_VERSION,
            'name': name,
            'versions': [
                {
                    'number': number,
                    'text': version['text'],
                    'version': documents.version_of(version['text']),
                    'deleted_at': version['deleted_at'],
                    'edited_by': version['edited_by'],
                    'valid_from': version['valid_from'],
                    'valid_to': version['valid_to'],
                }
                for number, version in scenarios.numbered_versions(versions)
            ],
        }

    def save_scenario(
        self, name: str, text: str, loaded: str, edited_by: str, routes: Collection[str] = (), goal_routes: Collection[str] = ()
    ) -> dict:
        """Save a scenario's text, built on the version ``loaded``, which a save that moved past it refuses with 409.

        A scenario not yet saved, or deleted, is saved on NOTHING_SAVED. A save
        of the text already held writes nothing whatever version it names. The
        text is checked as a read checks it, so a scenario whose first period
        has passed still saves, and its adoption says what a set would refuse.
        ``routes`` names each word a route under /scenarios takes, which no
        scenario is named, and ``goal_routes`` each under /goals.
        """
        try:
            scenarios.checked_name(name, routes)
        except ValueError as error:
            raise BadRequest(str(error)) from error
        config, now = self.config(), self.now()
        held_rows, _ = self.goal_rows(now, freeze=False)
        held = {row['name']: goal_of_row(row) for row in held_rows}
        try:
            scenarios.checked(scenarios.parsed(text), config.pursuits, now.date(), held, goal_routes, starts_any_period=True)
        except ValueError as error:
            raise BadRequest(f'scenario {name}: {error}') from error
        at = stamp(now)
        with self.store.write() as connection:
            row = next((found for found in Store.scenarios_in(connection) if found['name'] == name), None)
            changed = row is None or row['deleted_at'] is not None or row['text'] != text
            if changed:
                if loaded != scenario_version(row):
                    raise stale_scenario(name, loaded, row)
                Store.put_scenario(connection, {'name': name, 'text': text, 'edited_by': edited_by, 'deleted_at': None}, at)
            stored = next(found for found in Store.scenarios_in(connection) if found['name'] == name)
        return {'scenario': scenario_record(stored), 'changed': changed}

    def delete_scenario(self, name: str, loaded: str, deleted_by: str) -> dict:
        """Delete a scenario, built on the version ``loaded``, its history keeping every version.

        Deleting one already deleted writes nothing.
        """
        at = stamp(self.now())
        with self.store.write() as connection:
            row = next((found for found in Store.scenarios_in(connection) if found['name'] == name), None)
            if row is None:
                raise NotFound(f'no scenario named {name}; `doit scenarios list` names each one')
            changed = row['deleted_at'] is None
            if changed:
                if loaded != scenario_version(row):
                    raise stale_scenario(name, loaded, row)
                Store.put_scenario(connection, {**row, 'edited_by': deleted_by, 'deleted_at': at}, at)
            stored = next(found for found in Store.scenarios_in(connection) if found['name'] == name)
        return {'scenario': scenario_record(stored), 'changed': changed}

    def adopt_scenario(self, name: str, loaded: str, plan_loaded: str, adopted_by: str, goal_routes: Collection[str] = ()) -> dict:
        """Put a scenario in force: end each goal it replaces, set each of its goals, and set the tracked week, in one write.

        ``loaded`` is the scenario's version and ``plan_loaded`` its plan's, as
        the show read answered them, so what is written is what was shown. A
        plan that changes nothing writes nothing whatever versions it names, so
        an adoption sent again after its answer was lost answers `changed:
        false`. A refused plan, a version that moved, or a goal, the week or the
        scenario moving while the plan was read, writes nothing and answers 409.
        """
        config, now = self.config(), self.now()
        today = now.date()
        row = self.listed_scenario(name)
        held_rows, periods = self.goal_rows(now)
        read = self.priced_scenario(row, config, now, held_rows, periods, self.measure_reads(config, now), goal_routes)
        plan = read.plan
        answer = {'schema_version': scenarios.SCHEMA_VERSION, 'scenario': name}
        adoption = {'plan_version': read.plan_version, **scenarios.adoption_answer(plan)}
        if plan.changes_nothing:
            return {**answer, 'adoption': adoption, 'changed': False}
        if loaded != read.version:
            raise stale_scenario(name, loaded, row)
        if plan.refused is not None:
            raise Conflict(f'scenario {name} cannot be adopted, so nothing is written: {plan.refused}')
        if plan_loaded != read.plan_version:
            named = f'plan version {plan_loaded}' if plan_loaded else 'no plan version'
            raise Conflict(
                f'what adopting scenario {name} writes moved since it was read: the adoption names {named}, '
                f'and it now reads {read.plan_version}. `doit scenarios show {name}` reads the plan again'
            )
        named_rows = {found['name']: found for found in held_rows}
        freezes = {goal: self.end_freezes(goal_of_row(named_rows[goal]), periods.get(goal, []), None, None, now) for goal, _ in plan.ended}
        at = stamp(now)
        with self.store.write() as connection:
            rows = {found['name']: found for found in Store.goals_in(connection)}
            scenario_row = next((found for found in Store.scenarios_in(connection) if found['name'] == name), None)
            if adoption_basis(scenario_row, list(rows.values()), tracked_week.week_of(Store.tracked_week_in(connection))) != read.basis:
                raise Conflict(
                    f'a goal, the tracked week or scenario {name} moved while the adoption read them, so nothing is written. '
                    f'`doit scenarios show {name}` reads the plan again'
                )
            for goal, _ in plan.ended:
                Store.put_goal(
                    connection, {**rows[goal], 'ended_at': at, 'end_reason': plan.reason, 'set_by': adopted_by, 'set_at': at}, at
                )
                for freeze in freezes[goal]:
                    Store.freeze_period(connection, goal, freeze.starts_on, freeze.done, freeze.review, freeze.note, at)
            # Each set is checked beside the goals as the whole adoption leaves them, as the plan was, so no write order refuses it.
            written = {**dict(plan.added), **{goal: settings for goal, settings, _ in plan.changed}}
            ending = {goal for goal, _ in plan.ended}
            held = [goal_of_row(found) for found in rows.values()]
            for goal, settings in written.items():
                beside = scenarios.adopted_beside(goal, held, written, ending)
                held_row = rows.get(goal)
                self.put_checked_goal(connection, goal, settings, held_row, beside, goal_version(held_row), adopted_by, config, today, at)
            if plan.week is not None and plan.week != plan.week_was:
                Store.put_tracked_week(connection, {**dc.asdict(plan.week), 'edited_by': adopted_by}, at)
        self.retire_draw(now)
        return {**answer, 'adoption': adoption, 'changed': True}


def record_named(records: list[Record], name: str) -> Record | None:
    return next((record for record in records if record.name == name), None)


def record_answer(record: Record) -> dict:
    """One record as its kind's read answers it, as schemas/<kind>-records.schema.json describes."""
    return {
        'name': record.name,
        'settings': json.loads(record.settings),
        'version': documents.record_version(record),
        'edited_by': record.edited_by,
        'valid_from': record.valid_from,
    }


def stale_record(block: str, loaded: str, held: Record) -> Conflict:
    named = f'version {loaded}' if loaded else 'no saved version'
    return Conflict(
        f'{KINDS[block]} {held.name} moved since this write loaded it: the write names {named}, and the service holds '
        f'version {documents.record_version(held)}, set by {held.edited_by} at {held.valid_from}. '
        'Read it again and make the change on what it holds.'
    )


def stale_goal(name: str, loaded: str, held: dict | None) -> Conflict:
    named = f'version {loaded}' if loaded else 'no saved version'
    holding = f'version {goal_version(held)}, set by {held["set_by"]} at {held["valid_from"]}' if held else 'no saved version'
    return Conflict(
        f'goal {name} moved since this write loaded it: the write names {named}, and the service holds {holding}. '
        'Read it again and make the change on what it holds.'
    )


def no_longer_waits(name: str, period: dict) -> str:
    """Why a closed period takes no answer: it was answered, or turned unreviewed when the next one closed."""
    how = period['review'].replace('_', ' ')
    return f'the period of goal {name} from {period["starts_on"]} no longer waits for review: it was {how} at {period["reviewed_at"]}'


def tracked_week_answer(row: dict | None, declared: Collection[str], day: forecast.DailyBudget) -> dict:
    """The tracked week as the service answers it, from the row the store holds, or None where none was ever set.

    ``declared`` is the register's pursuits, which name each `habits_inside` row
    whose pursuit a save renamed or removed. ``day`` is the forecast's day, as
    `forecast.daily_budget` picks it.
    """
    week = tracked_week.week_of(row)
    shown = week or tracked_week.TrackedWeek()
    return {
        'schema_version': tracked_week.SCHEMA_VERSION,
        'hours': shown.hours,
        'taken': shown.taken,
        'habits_inside': shown.habits_inside,
        'habits_inside_missing_pursuit': tracked_week.missing_pursuit(week, declared),
        'budget_minutes': shown.budget_minutes,
        'forecast_day_minutes': day.minutes,
        'forecast_day_source': day.source,
        'forecast_day_failed': list(day.failed),
        'forecast_day_text': day.text,
        'edited_by': None if row is None else row['edited_by'],
        'valid_from': None if row is None else row['valid_from'],
        'version': documents.NOTHING_SAVED if week is None else documents.week_version(week),
    }


def scenario_version(row: dict | None) -> str:
    """The version a write of a scenario names: a hash of its text, or NOTHING_SAVED where none is saved or it was deleted."""
    if row is None or row['deleted_at'] is not None:
        return documents.NOTHING_SAVED
    return documents.version_of(row['text'])


def scenario_record(row: dict) -> dict:
    return {'name': row['name'], 'version': scenario_version(row), 'edited_by': row['edited_by'], 'valid_from': row['valid_from']}


def adoption_basis(scenario: dict | None, goal_rows: Collection[dict], week: TrackedWeek | None) -> dict:
    """The versions an adoption's plan was built on: the scenario's, each goal's and the tracked week's."""
    return {
        'scenario': scenario_version(scenario),
        'goals': {row['name']: goal_version(row) for row in goal_rows},
        'week': documents.NOTHING_SAVED if week is None else documents.week_version(week),
    }


def stale_scenario(name: str, loaded: str, held: dict | None) -> Conflict:
    named = f'version {loaded}' if loaded else 'no saved version'
    if held is None:
        holding = 'no saved version'
    elif held['deleted_at'] is not None:
        holding = f'no saved version, because {held["edited_by"]} deleted it at {held["valid_from"]}'
    else:
        holding = f'version {scenario_version(held)}, saved by {held["edited_by"]} at {held["valid_from"]}'
    return Conflict(
        f'scenario {name} moved since this write loaded it: the write names {named}, and the service holds {holding}. '
        'Read it again and make the change on what it holds.'
    )


def stale_tracked_week(loaded: str, holds: str, held: dict | None) -> Conflict:
    named = f'version {loaded}' if loaded else 'no saved version'
    holding = f'version {holds}, set by {held["edited_by"]} at {held["valid_from"]}' if held else 'no saved version'
    return Conflict(
        f'the tracked week moved since this set loaded it: the set names {named}, and the service holds {holding}. '
        'Read it again and make the set on what it holds.'
    )
