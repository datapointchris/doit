"""How the service answers each goal read: a goal's record, its periods, its readings and its history.

Every figure comes from `doit.goals` and `doit.measures`, so nothing here prices
an amount, dates a period or counts a measure by a rule of its own. A measure is
read through `MeasureReads`, which logs each failed read as `source_failed` with
the goal's name as its source, so the alert on that line fires for a goal too.
"""

from __future__ import annotations

import datetime as dt
import json
import threading
from collections.abc import Callable
from collections.abc import Mapping
from typing import Any
from typing import NamedTuple

from doit import fit
from doit import forecast
from doit import goals
from doit import happened
from doit import long_run
from doit import measures
from doit import pursuits
from doit.window import Bounds

from . import documents
from .readers.apps import ReadFailed
from .readers.declared_reads import Readers
from .readers.declared_reads import source_failed


class PeriodFreeze(NamedTuple):
    """How a write freezes one pending period: its first day, its done or None where unread, its review and its note."""

    starts_on: str
    done: float | None
    review: str
    note: str | None


def goal_of_row(row: Mapping[str, Any]) -> goals.Goal:
    """A goal as the store holds it."""
    return goals.goal_of(row['name'], row['settings'], row['ended_at'], row['end_reason'])


def goal_version(row: Mapping[str, Any] | None) -> str:
    """The version a write of a goal names: a hash of its settings and its end, or NOTHING_SAVED where none is held."""
    if row is None:
        return documents.NOTHING_SAVED
    return documents.version_of(json.dumps({'settings': row['settings'], 'ended_at': row['ended_at']}, sort_keys=True))


def span_of(row: Mapping[str, Any]) -> goals.Span:
    return goals.Span(dt.date.fromisoformat(row['starts_on']), dt.date.fromisoformat(row['ends_on']))


def goal_record(row: Mapping[str, Any], today: dt.date) -> dict:
    """A goal's record as every read answers it, as schemas/goal-records.schema.json describes it."""
    goal = goal_of_row(row)
    return {
        'name': row['name'],
        'settings': row['settings'],
        'unit': goal.unit,
        'measure_words': measures.words(goal.measure, goal.measure_of),
        'asks_text': goals.asks_text(goal, goal.amount),
        'in_force': goals.current_span(goal, today) is not None,
        'ended_at': row['ended_at'],
        'end_reason': row['end_reason'],
        'set_by': row['set_by'],
        'set_at': row['set_at'],
        'valid_from': row['valid_from'],
        'version': goal_version(row),
    }


class MeasureReads:
    """The reads of each goal's measure that one request makes, building the pursuits' state at most once.

    ``state_of`` builds the state that a goal on the pursuit measure counts
    from, the journal and each app's evidence days. ``goals_of`` lists every
    goal held, which a share reads its items from.
    """

    def __init__(
        self,
        readers: Readers,
        register: dict,
        state_of: Callable[[], dict],
        now: dt.datetime,
        goals_of: Callable[[], list[goals.Goal]] = list,
    ) -> None:
        self.readers = readers
        self.register = register
        self.state_of = state_of
        self.now = now
        self.goals_of = goals_of
        self.building = threading.Lock()
        self.built: dict | None = None

    def state(self) -> dict:
        with self.building:
            if self.built is None:
                self.built = self.state_of()
            return self.built

    def done(self, goal: goals.Goal, bounds: Bounds, source: str | None = None) -> float:
        """What the goal's measure counts inside ``bounds``, or ReadFailed naming why, logged as ``source`` or the goal."""
        return self.done_within(goal, [bounds], source)[0]

    def done_within(self, goal: goals.Goal, spans: list[Bounds], source: str | None = None) -> list[float]:
        """What the goal's measure counts inside each of ``spans``, its rows read once over them all.

        ReadFailed names why where they cannot be read, logged as ``source``, or
        as the goal where it names none. A measure with a read of its own is
        read through `Readers.measure_reads`. One with no completions adapter
        counts its whole set's rows.
        """
        found = measures.MEASURES[goal.measure]
        try:
            if goal.measure == measures.PURSUIT:
                return [self.pursuit_done(str(goal.measure_of), bounds) for bounds in spans]
            if goal.measure == measures.SHARE_DONE:
                return self.shares_done(goal, spans, source or f'goal:{goal.name}')
            if goal.measure == 'life.habit_completions':
                self.readers.habit(str(goal.measure_of))
            whole = Bounds(min(bounds.start for bounds in spans), max(bounds.stop for bounds in spans))
            if found.read is not None:
                rows = self.readers.measure_reads[found.read](goal.measure_of, whole, self.now)
            elif found.adapter is None:
                if found.whole_set is None:
                    raise ReadFailed(f'{goal.measure} has no reader in this release of doit')
                rows = self.readers.whole_set(found.whole_set.read, goal.measure_of)
            else:
                rows = self.readers.completions_rows(found.adapter, whole, self.now)
            try:
                return [measures.counted(goal.measure, goal.measure_of, rows, bounds, self.now) for bounds in spans]
            except ValueError as error:
                raise ReadFailed(str(error)) from error
        except ReadFailed as error:
            source_failed(source or f'goal:{goal.name}', measures.read_of(goal.measure), error.reason)
            raise

    def held(self, goal: goals.Goal, source: str) -> long_run.Held:
        """Everything the goal's app holds of its measure, or ReadFailed naming why, logged as ``source``.

        A whole set whose answer dates none of its done ones is dated by the
        measure's completions over every day.
        """
        found = measures.MEASURES[goal.measure]
        whole = found.whole_set
        if whole is None:
            raise ReadFailed(f'{goal.measure} has no whole set to read goal {goal.name} against')
        try:
            answer = self.readers.whole_set(whole.read, goal.measure_of)
            rows = None if whole.dated else self.readers.completions_rows(str(found.adapter), long_run.ever(self.now), self.now)
            try:
                return long_run.held(whole.read, goal.measure_of, answer, rows, self.now)
            except (ValueError, TypeError) as error:
                raise ReadFailed(str(error)) from error
        except ReadFailed as error:
            source_failed(source, whole.read, error.reason)
            raise

    def pursuit_done(self, name: str, bounds: Bounds) -> float:
        """A pursuit's done inside ``bounds``, in its own unit.

        ReadFailed where the register no longer holds it, or where its evidence
        or a heading item's failed its last read, since the days kept from
        before that read would count less than was done.
        """
        declared = self.register.get(name)
        if declared is None:
            raise ReadFailed(f'pursuit {name} is gone from the register, so what it did cannot be counted')
        state = self.state()
        failed = pursuits.failed_reads(state.get('evidence_errors') or {}, state.get('headings') or {}, name)
        if failed:
            raise ReadFailed(f'pursuit {name} has evidence that failed to read, so what it did cannot be counted: {"; ".join(failed)}')
        own = [record for record in state['records'] if record.get('pursuit') == name]
        minutes = float(declared['weekly_minutes']) if pursuits.is_timed(declared) else None
        return pursuits.done_within(own, (state.get('evidence_days') or {}).get(name, []), bounds, minutes, self.now)

    def shares_done(self, goal: goals.Goal, spans: list[Bounds], source: str) -> list[float]:
        """The share of the habits and pursuit goals done inside each of ``spans``, as `measures.share_of` takes it.

        A read that fails leaves its items out, logged as ``source``, because a
        mean over the items that read still says how much of the rest got done,
        where a count missing rows would say less. ReadFailed where nothing read.
        """
        items: list[list[measures.ShareItem]] = [[] for _ in spans]
        failed: list[str] = []
        try:
            habits = fit.habits_of(self.readers.habits())
            whole = Bounds(min(bounds.start for bounds in spans), max(bounds.stop for bounds in spans))
            rows = self.readers.completions_rows('life-habits', whole, self.now)
            if not isinstance(rows, list):
                raise ReadFailed(f'life-habits answered {type(rows).__name__}, where a list of rows was asked for')
            for index, bounds in enumerate(spans):
                within = happened.rows_within(rows, 'complete_date', bounds, self.now)
                for habit in habits:
                    days = {str(row['complete_date'])[:10] for row in within if str(row.get('habit_id')) == habit.id}
                    items[index].append(measures.ShareItem(len(days), bounds.days()))
        except (ReadFailed, ValueError) as error:
            reason = error.reason if isinstance(error, ReadFailed) else str(error)
            source_failed(source, 'life-habits', reason)
            failed.append(reason)
        for other in self.goals_of():
            if other.measure != measures.PURSUIT:
                continue
            for index, bounds in enumerate(spans):
                asked = goals.asked_within(other, bounds)
                held = goals.held_within(other, bounds)
                if asked <= 0 or held is None:
                    continue
                try:
                    items[index].append(measures.ShareItem(self.pursuit_done(str(other.measure_of), held), asked))
                except ReadFailed as error:
                    source_failed(source, f'pursuit:{other.measure_of}', error.reason)
                    failed.append(error.reason)
        if failed and not any(items):
            raise ReadFailed('; '.join(dict.fromkeys(failed)))
        return [measures.share_of(found) for found in items]

    def logged_minutes(self, name: str | None, bounds: Bounds) -> float | None:
        """The minutes a timed pursuit logged inside ``bounds``, or None where the goal paces no timed pursuit."""
        if name is None or not pursuits.is_timed(self.register.get(name) or {}):
            return None
        return self.pursuit_done(name, bounds)

    def sitting(self, name: str | None) -> tuple[float, str] | None:
        """How long a sitting of the pursuit takes, from `forecast.durations`, and whether it was measured."""
        if name is None or name not in self.register:
            return None
        found = forecast.durations({name: self.register[name]}, self.state()['records'])[name]
        return found.minutes, found.source


def position_answer(goal: goals.Goal, span: goals.Span, done: float | None, error: str | None, now: dt.datetime) -> dict:
    """The period that asks the goal's amount now, and where it stands, or why its measure could not be read."""
    answer: dict[str, Any] = {
        'starts_on': span.starts_on.isoformat(),
        'ends_on': span.ends_on.isoformat(),
        'span_text': goals.span_text(goal, span),
        'amount': goal.amount,
        'done': None,
        'left': None,
        'even_pace': None,
        'days_behind': None,
        'done_text': None,
        'error': error,
    }
    if done is None:
        return answer
    place = goals.position(goal, span, done, now)
    return {
        **answer,
        'done': place.done,
        'left': place.left,
        'even_pace': place.even_pace,
        'days_behind': place.days_behind,
        'done_text': goals.done_text(place.done, place.amount, goal.unit)
        + ' · '
        + goals.left_text(place.done, place.amount, goal.unit, 'left'),
    }


def period_answer(goal: goals.Goal, row: Mapping[str, Any], live: float | None, error: str | None, extras: Mapping[str, Any]) -> dict:
    """A closed period as the periods read answers it: its done, frozen or read live, and the figures a review weighs.

    ``extras`` holds what the waiting period's review is priced by: the
    proposed amount, the measured rate and the finish date at this pace.
    """
    done = row['done'] if row['frozen_at'] is not None else live
    span = span_of(row)
    answer = {
        'goal': row['goal'],
        'starts_on': row['starts_on'],
        'ends_on': row['ends_on'],
        'span_text': goals.span_text(goal, span),
        'amount': row['amount'],
        'unit': goal.unit,
        'done': done,
        'frozen': row['frozen_at'] is not None,
        'closed_at': row['closed_at'],
        'frozen_at': row['frozen_at'],
        'review': row['review'],
        'reviewed_at': row['reviewed_at'],
        'note': row['note'],
        'floor': goal.floor,
        'error': None if row['frozen_at'] is not None else error,
        'done_text': None
        if done is None
        else f'{goals.done_text(done, row["amount"], goal.unit)} · {goals.left_text(done, row["amount"], goal.unit)}',
        'proposed_amount': extras.get('proposed_amount'),
        'measured_minutes_per_unit': extras.get('measured_minutes_per_unit'),
        'finish_on': extras.get('finish_on'),
        'choices_text': None,
    }
    if row['review'] == goals.PENDING:
        proposed = extras.get('proposed_amount')
        choices = [f'renew at {goals.amount_text(goal.amount, goal.unit)}']
        if proposed:
            choices.append(f'recalculate to {goals.amount_text(proposed, goal.unit)}')
        answer['choices_text'] = ' · '.join([*choices, 'change the amount', 'end the goal'])
    return answer


def reading_row(goal: goals.Goal, label: str, amount: float, done: float, today: dt.date, in_force: bool) -> dict:
    each = goals.readings(goal, amount)
    finish = goals.finish_on(goal, done, amount, today)
    return {
        'label': label,
        'amount': amount,
        'per_year': each.per_year,
        'per_month': each.per_month,
        'per_week': each.per_week,
        'per_day': each.per_day,
        'finish_on': None if finish is None else finish.isoformat(),
        'in_force': in_force,
        'cells': [*goals.reading_cells(goal, each)[:3], '—' if finish is None else str(finish.year)],
    }


def reading_rows(
    goal: goals.Goal, measured: float | None, what_ifs: list[float], done: float, today: dt.date, last_year: str
) -> list[dict]:
    """Each row of `doit goals show`: the last year's rate, each amount asked about, the line through the target, and the amount in force.

    Each reads per year, month and week, and rolls up to the year the target is
    met. ``measured`` is the measure's count over the last year, None where it
    failed to read. ``done`` is what counts toward the target so far.
    """
    rows = []
    if measured is not None:
        rows.append(reading_row(goal, f'as {last_year} went', goals.amount_for(goal, measured), done, today, False))
    period = goal.period.words()
    rows += [reading_row(goal, f'{goals.amount_text(amount, goal.unit)} a {period}', amount, done, today, False) for amount in what_ifs]
    proposed = goals.proposed_amount(goal, done, today)
    if proposed is not None and goal.target is not None and goal.ends_on is not None:
        target = f'{goals.amount_text(goal.target, goal.unit)} by {goal.ends_on.isoformat()}'
        rows.append(reading_row(goal, target, proposed, done, today, round(proposed, 2) == round(goal.amount, 2)))
    if not any(row['in_force'] for row in rows):
        rows.append(reading_row(goal, f'{goals.amount_text(goal.amount, goal.unit)} a {period}', goal.amount, done, today, True))
    return rows


def history_changes(goal_versions: list[dict], period_versions: list[dict], units: Mapping[str, str]) -> list[dict]:
    """Every change to each goal and its periods, oldest first, each named as a person knows it.

    A goal's first version says it was set, and each later one which settings
    it moved or that it ended. A period's first version says it closed, and a
    later one how its review was answered. ``units`` holds each goal's unit.
    """
    changes = []
    last: dict[str, dict] = {}
    for version in goal_versions:
        settings = json.loads(version['settings'])
        before = last.get(version['name'])
        if before is None:
            change = f'set: {goals.asks_text(goals.goal_of(version["name"], settings), settings["amount"])}'
        elif version['ended_at'] is not None and before['ended_at'] is None:
            change = f'ended: {version["end_reason"]}'
        else:
            change = '; '.join(goals.settings_changes(json.loads(before['settings']), settings)) or 'set again'
        last[version['name']] = version
        changes.append({'at': version['valid_from'], 'goal': version['name'], 'what': 'goal', 'change': change, 'by': version['set_by']})
    seen: set[tuple[str, str]] = set()
    for version in period_versions:
        key = (version['goal'], version['starts_on'])
        unit = units.get(version['goal'], '')
        asked = goals.amount_text(version['amount'], unit)
        if key not in seen:
            change = f'period from {version["starts_on"]} closed, asking {asked}'
        else:
            done = '' if version['done'] is None else f', {goals.done_text(version["done"], version["amount"], unit)}'
            change = f'period from {version["starts_on"]} {version["review"].replace("_", " ")}{done}'
        seen.add(key)
        changes.append({'at': version['valid_from'], 'goal': version['goal'], 'what': 'period', 'change': change, 'by': None})
    return sorted(changes, key=lambda change: (change['at'], change['goal']))
