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

from doit import forecast
from doit import goals
from doit import measures
from doit import pursuits
from doit.window import Bounds

from . import documents
from .readers.apps import ReadFailed
from .readers.declared_reads import Readers
from .readers.declared_reads import source_failed

# What the dashboard's last line and `doit goals periods list` name for the next step.
PERIODS_COMMAND = '`doit goals periods list`'

# The row of `doit goals show` priced at the measure's count over this many days before today.
MEASURED_OVER_DAYS = 365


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


def asks_text(goal: goals.Goal, amount: float) -> str:
    """What each period asks, as a person says it: `8h a week`, `4.3 books a month`, `1 sitting every 2 weeks`."""
    said = goals.amount_text(amount, goal.unit)
    if goal.unit != 'minutes':
        said += ' ' + (measures.one_of(goal.measure, goal.unit) if said == '1' else goal.unit)
    period = goal.period
    return f'{said} a {period.unit}' if period.length == 1 else f'{said} every {period.words()}'


def goal_record(row: Mapping[str, Any], today: dt.date) -> dict:
    """A goal's record as every read answers it, as schemas/goal-records.schema.json describes it."""
    goal = goal_of_row(row)
    return {
        'name': row['name'],
        'settings': row['settings'],
        'unit': goal.unit,
        'measure_words': measures.words(goal.measure, goal.measure_of),
        'asks_text': asks_text(goal, goal.amount),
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
    from, the journal and each app's evidence days.
    """

    def __init__(self, readers: Readers, register: dict, state_of: Callable[[], dict], now: dt.datetime) -> None:
        self.readers = readers
        self.register = register
        self.state_of = state_of
        self.now = now
        self.building = threading.Lock()
        self.built: dict | None = None

    def state(self) -> dict:
        with self.building:
            if self.built is None:
                self.built = self.state_of()
            return self.built

    def done(self, goal: goals.Goal, bounds: Bounds) -> float:
        """What the goal's measure counts inside ``bounds``, or ReadFailed naming why, its source logged."""
        found = measures.MEASURES[goal.measure]
        try:
            if goal.measure == measures.PURSUIT:
                return self.pursuit_done(str(goal.measure_of), bounds)
            if goal.measure == 'life.habit_completions':
                self.readers.habit(str(goal.measure_of))
            rows = self.readers.completions_rows(str(found.adapter), bounds, self.now)
            try:
                return measures.counted(goal.measure, goal.measure_of, rows, bounds, self.now)
            except ValueError as error:
                raise ReadFailed(str(error)) from error
        except ReadFailed as error:
            source_failed(f'goal:{goal.name}', found.adapter or 'journal', error.reason)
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
        failed = [*filter(None, [(state.get('evidence_errors') or {}).get(name)]), *pursuits.heading_failures(state, name)]
        if failed:
            raise ReadFailed(f'pursuit {name} has evidence that failed to read, so what it did cannot be counted: {"; ".join(failed)}')
        own = [record for record in state['records'] if record.get('pursuit') == name]
        minutes = float(declared['weekly_minutes']) if pursuits.is_timed(declared) else None
        return measures.pursuit_done(own, (state.get('evidence_days') or {}).get(name, []), bounds, minutes, self.now)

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


def span_text(goal: goals.Goal, span: goals.Span) -> str:
    """How a period is named: `week of Mon 07 Dec`, `2 weeks from Mon 07 Dec`, `month of Jan 2027`."""
    if goal.period.unit == 'week':
        start = span.starts_on.strftime('%a %d %b')
        return f'week of {start}' if goal.period.length == 1 else f'{goal.period.length} weeks from {start}'
    start = span.starts_on.strftime('%b %Y')
    return f'month of {start}' if goal.period.length == 1 else f'{goal.period.length} months from {start}'


def done_text(done: float, amount: float, unit: str) -> str:
    """Done against the amount: `1h 00m of 8h`, `2 of 4`."""
    shown = goals.duration_text(done) if unit == 'minutes' else goals.amount_text(done, unit)
    return f'{shown} of {goals.amount_text(amount, unit)}'


def left_text(done: float, amount: float, unit: str, undone: str = 'short') -> str:
    """What a period has undone, as `7h 00m short` or `7h 00m left`, or how far past its amount it went."""
    left = amount - done
    if left > 0:
        return f'{goals.duration_text(left) if unit == "minutes" else goals.amount_text(left, unit)} {undone}'
    over = -left
    if over <= 0:
        return 'met'
    return f'met, {goals.duration_text(over) if unit == "minutes" else goals.amount_text(over, unit)} over'


def position_answer(goal: goals.Goal, span: goals.Span, done: float | None, error: str | None, now: dt.datetime) -> dict:
    """The period that asks the goal's amount now, and where it stands, or why its measure could not be read."""
    answer: dict[str, Any] = {
        'starts_on': span.starts_on.isoformat(),
        'ends_on': span.ends_on.isoformat(),
        'span_text': span_text(goal, span),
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
        'done_text': f'{done_text(place.done, place.amount, goal.unit)} · {left_text(place.done, place.amount, goal.unit, "left")}',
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
        'span_text': span_text(goal, span),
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
        'done_text': None if done is None else f'{done_text(done, row["amount"], goal.unit)} · {left_text(done, row["amount"], goal.unit)}',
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


def cells(goal: goals.Goal, each: goals.Readings) -> list[str]:
    """A reading row's year, month and week, as `doit goals show` prints them."""
    if goal.unit == 'minutes':
        return [goals.amount_text(value, goal.unit) for value in (each.per_year, each.per_month, each.per_week)]
    return [f'{each.per_year:.0f}', f'{each.per_month:.1f}', f'{each.per_week:.2f}']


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
        'cells': [*cells(goal, each), '—' if finish is None else str(finish.year)],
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


def waiting_line(waiting: int) -> str | None:
    """The dashboard's line naming each closed period that waits for review, or None where none waits."""
    if not waiting:
        return None
    periods = 'period' if waiting == 1 else 'periods'
    verb = 'waits' if waiting == 1 else 'wait'
    return f'{waiting} goal {periods} closed and {verb} for review: {PERIODS_COMMAND}'


def changed_settings(before: Mapping[str, Any], after: Mapping[str, Any]) -> list[str]:
    """Each setting a write moved, as `amount 8h → 6h`, in the order the settings are written."""

    def shown(key: str, value: Any) -> str:
        if value is None:
            return '—'
        return goals.amount_text(value, str(after.get('unit'))) if key in ('target', 'amount', 'floor') else str(value)

    moved = [key for key in goals.SETTINGS if before.get(key) != after.get(key)]
    return [f'{key} {shown(key, before.get(key))} → {shown(key, after.get(key))}' for key in moved]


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
            change = f'set: {asks_text(goals.goal_of(version["name"], settings), settings["amount"])}'
        elif version['ended_at'] is not None and before['ended_at'] is None:
            change = f'ended: {version["end_reason"]}'
        else:
            change = '; '.join(changed_settings(json.loads(before['settings']), settings)) or 'set again'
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
            done = '' if version['done'] is None else f', {done_text(version["done"], version["amount"], unit)}'
            change = f'period from {version["starts_on"]} {version["review"].replace("_", " ")}{done}'
        seen.add(key)
        changes.append({'at': version['valid_from'], 'goal': version['goal'], 'what': 'period', 'change': change, 'by': None})
    return sorted(changes, key=lambda change: (change['at'], change['goal']))
