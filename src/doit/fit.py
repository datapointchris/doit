"""What the week asks against the hours it holds, and what each goal and pursuit has left of its period.

The fit prices every row that takes time in a week, in hours a week:

- **taken**: the fleet's hours with Claude, measured as the mean of the whole
  Monday weeks before this one, and each row of the tracked week's `taken`.
- **inside fleet**: a goal whose measure names a taken row its hours already
  count inside, as `measures.counted_inside` says, so it adds nothing on top of it.
- **goal**: each goal in force. One that paces its pursuit asks what the
  forecast asks of it, its amount in the pursuit's unit through
  `goals.in_pursuit_unit`, read a week through `goals.readings`. A timed
  pursuit's minutes are hours as they stand, and a counted pursuit's sittings
  are priced at the sitting length that `forecast.durations` measured. A goal
  with no pursuit asks its amount at its `minutes_per_unit`.
- **pursuit**: each paced pursuit that no goal covers, at its own pace. A taken
  row named for a pursuit holds that pursuit, which then has no row of its own.
- **habit**: each current life habit, at its minutes a day. One that
  `habits_inside` names is counted inside its pursuit's row, unless the register
  no longer holds that pursuit.

A goal whose amount converts into nothing in its pursuit's unit paces nothing,
so its pursuit keeps its own pace and its own row, and the goal's row is
unpriced. A row whose read failed shows no figure, and the fit names its source,
so the forecast's day stays off a fit that a failed read left short.

The forecast's day is the stated week less only the priced rows that name no
pursuit, over seven days. The forecast walks every pursuit itself, so a row that
names one, whatever its kind, is time the walk spends rather than time it loses.

The week view reads the same goal and pursuit rows: each goal's period holding
today and each uncovered pursuit's Monday week, done against what it asks, with
the days that carried a sitting.

Nothing here reads a store, an app or a clock. The service hands each function what it read.
"""

from __future__ import annotations

import dataclasses as dc
import datetime as dt
from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from typing import Any
from typing import NamedTuple

from doit import goals
from doit import journal
from doit import measures
from doit import pursuits
from doit import window
from doit.tracked_week import TrackedWeek
from doit.window import Bounds

# The shapes of `GET /fit` and `GET /week`, which schemas/week-fit.schema.json and schemas/week.schema.json describe.
FIT_SCHEMA_VERSION = 1
WEEK_SCHEMA_VERSION = 1

TAKEN = 'taken'
INSIDE_FLEET = 'inside fleet'
GOAL = 'goal'
PURSUIT = 'pursuit'
HABIT = 'habit'

# Each group of rows the fit prints, in order, with the kinds of row it holds.
GROUPS = (
    (TAKEN, 'taken, with no goal', (TAKEN, INSIDE_FLEET)),
    (GOAL, 'goals, at what each period asks', (GOAL,)),
    (PURSUIT, 'pursuits at their own pace', (PURSUIT,)),
    (HABIT, 'habits', (HABIT,)),
)

FLEET_ROW = 'fleet, hours with Claude'
FLEET_SOURCE = 'clickhouse'
HABITS_SOURCE = 'life'
# Whole Monday weeks the fleet's row is the mean of.
FLEET_WEEKS = 4

DAYS_A_WEEK = 7
MINUTES_AN_HOUR = 60

TRACKED_WEEK_HOURS = '`doit tracked-week set --hours <hours>`'
GOAL_SET = '`doit goals set <goal> --statement <words> --measure <measure> --period <1w|2w|1mo> --amount <n>`'


class Failed(NamedTuple):
    """A read the fit needed that failed: the source it asked, and why."""

    source: str
    reason: str


class FleetHours(NamedTuple):
    """The fleet's hours with Claude in each whole Monday week before this one, oldest first."""

    weeks: list[tuple[dt.date, float]]

    def mean(self) -> float:
        return sum(hours for _, hours in self.weeks) / len(self.weeks) if self.weeks else 0.0


class Habit(NamedTuple):
    """A current life habit: its id, its name, and its minutes a day, or None where life holds none."""

    id: str
    name: str
    minutes: int | None


@dc.dataclass(frozen=True)
class Row:
    """One row of the fit: what takes time in the week, its hours a week, and how they were reached.

    ``hours`` is None where the row is unpriced, its read failed, or another row
    holds its time, as a habit counted inside a pursuit. ``per_week`` is what
    the row asks a week in ``unit``, the unit its pursuit or goal counts in.
    """

    name: str
    kind: str
    hours: float | None
    basis: str
    unpriced: str | None = None
    failed: Failed | None = None
    pursuit: str | None = None
    goal: str | None = None
    habit_id: str | None = None
    amount: float | None = None
    proposed: bool = False
    per_week: float | None = None
    unit: str | None = None

    @property
    def group(self) -> str:
        return next(group for group, _, kinds in GROUPS if self.kind in kinds)


@dc.dataclass(frozen=True)
class Fit:
    """The week's rows, priced against the hours the tracked week states."""

    week_starts_on: dt.date
    stated: float | None
    rows: list[Row]
    # Each read that failed: the fleet's hours, or life's habits.
    failed: list[Failed]
    proposed: dict[str, float]

    @property
    def priced_hours(self) -> float:
        return sum(row.hours for row in self.rows if row.hours is not None)

    @property
    def unpriced(self) -> list[Row]:
        return [row for row in self.rows if row.hours is None and row.unpriced is not None]

    @property
    def free_hours(self) -> float | None:
        """The stated week less every priced row, below 0 where the rows ask more, or None where no hours are stated."""
        return None if self.stated is None else self.stated - self.priced_hours

    @property
    def hours_outside_pursuits(self) -> float:
        """What the priced rows naming no pursuit ask: the fleet, each taken row holding none, each habit, and each goal with no pursuit."""
        return sum(row.hours for row in self.rows if row.hours is not None and row.pursuit is None)

    @property
    def forecast_day_minutes(self) -> float | None:
        """The forecast's day: the stated week less `hours_outside_pursuits`, over 7 days in minutes, and 0 where none are left.

        The forecast walks every pursuit itself, so a row that names a pursuit
        stays in the day. None where no hours are stated or a read failed.
        """
        if self.stated is None or self.failed:
            return None
        return max(self.stated - self.hours_outside_pursuits, 0.0) * MINUTES_AN_HOUR / DAYS_A_WEEK


def monday_of(day: dt.date) -> dt.date:
    return day - dt.timedelta(days=day.weekday())


def week_bounds(now: dt.datetime) -> Bounds:
    """The Monday week holding ``now``, in the service's zone."""
    start = monday_of(now.date())
    return Bounds(window.first_instant(start), window.first_instant(start + dt.timedelta(weeks=1)))


def hours_text(hours: float | None) -> str:
    return '—' if hours is None else f'{hours:.1f}h'


def sitting_text(sitting: tuple[float, str]) -> str:
    minutes, source = sitting
    shown = 'a measured' if source == 'measured' else 'an assumed'
    return f'{shown} {goals.duration_text(minutes).removesuffix(" 00m")} a sitting'


def count_text(amount: float) -> str:
    return f'{round(amount, 2):g}'


def proposed_amounts(texts: Sequence[str]) -> dict[str, float]:
    """Each `<goal>=<n>` an `--amount` names, refused with a ValueError naming the first that does not read."""
    found: dict[str, float] = {}
    for text in texts:
        name, ok, said = str(text).partition('=')
        name = name.strip()
        try:
            amount = float(said)
        except ValueError:
            amount = None
        if not ok or not name or amount is None or not amount > 0 or amount == float('inf'):
            raise ValueError(f'amount={text!r}: give it as <goal>=<n>, an amount above 0 a period, such as read-the-shelf=3')
        if name in found:
            raise ValueError(f'amount names goal {name} twice')
        found[name] = amount
    return found


def pursuit_rows(
    week: TrackedWeek,
    register: Mapping[str, dict],
    cycles: Sequence[pursuits.Cycle],
    covered: Collection[str],
    sittings: Mapping[str, tuple[float, str]],
    today: dt.date,
) -> list[Row]:
    """Each paced pursuit in force that no goal covers and no taken row holds, at its own pace, most hours first.

    A running cycle's cadence stands in for the pursuit's own, as the order reads it.
    """
    running = pursuits.running_cycles(list(cycles), today)
    rows = []
    for name, config in register.items():
        if not pursuits.is_active(config, today) or name in covered or name in week.taken:
            continue
        interval, size = pursuits.pace(pursuits.cycle_paced(name, config, running))
        per_week = size * DAYS_A_WEEK / interval
        if pursuits.is_timed(config):
            rows.append(
                Row(
                    name,
                    PURSUIT,
                    per_week / MINUTES_AN_HOUR,
                    f'{goals.amount_text(per_week, "minutes")} a week',
                    pursuit=name,
                    per_week=per_week,
                    unit='minutes',
                )
            )
            continue
        sitting = sittings.get(name)
        said = f'{count_text(per_week)} sittings a week'
        if sitting is None:
            rows.append(
                Row(name, PURSUIT, None, said, unpriced=f'no sitting length for {name}', pursuit=name, per_week=per_week, unit='sittings')
            )
            continue
        hours = per_week * sitting[0] / MINUTES_AN_HOUR
        rows.append(Row(name, PURSUIT, hours, f'{said} at {sitting_text(sitting)}', pursuit=name, per_week=per_week, unit='sittings'))
    return sorted(rows, key=lambda row: (-(row.hours or 0.0), row.name))


def goal_rows(
    in_force: Sequence[goals.Goal],
    register: Mapping[str, dict],
    covered: Mapping[str, str],
    sittings: Mapping[str, tuple[float, str]],
    proposed: Mapping[str, float],
) -> list[Row]:
    """Each goal in force, priced at its proposed amount where ``proposed`` names it, else at its own.

    ``covered`` maps each pursuit a goal covers now to that goal. A goal paces
    its pursuit only where it is the one covering it.
    """
    unknown = sorted(set(proposed) - {goal.name for goal in in_force})
    if unknown:
        named = ', '.join(goal.name for goal in in_force) or 'none'
        raise ValueError(f'amount names {", ".join(unknown)}, which is no goal in force; the goals in force are {named}')
    rows = []
    for goal in in_force:
        amount = proposed.get(goal.name, goal.amount)
        shown = goal.name in proposed
        asks = goals.asks_text(goal, amount)
        inside = measures.counted_inside(goal.measure)
        if inside is not None:
            said = measures.words(goal.measure, goal.measure_of)
            rows.append(goal_row(goal, amount, shown, INSIDE_FLEET, None, f'{asks}, as {said}, counted inside the {inside} row'))
            continue
        if goal.pursuit is not None and goal.pursuit not in register:
            rows.append(goal_row(goal, amount, shown, GOAL, None, asks, unpriced=f'{goal.pursuit} is not in the register'))
            continue
        timed = None if goal.pursuit is None else pursuits.is_timed(register[goal.pursuit])
        priced = goals.weekly_minutes(goal, amount, timed, None if goal.pursuit is None else sittings.get(goal.pursuit))
        if priced.minutes is None:
            rows.append(goal_row(goal, amount, shown, GOAL, None, asks, unpriced=priced.basis))
            continue
        if goal.pursuit is not None and covered.get(goal.pursuit) != goal.name:
            rows.append(goal_row(goal, amount, shown, GOAL, None, asks, unpriced=f'it paces {goal.pursuit} at no moment now'))
            continue
        hours = priced.minutes / MINUTES_AN_HOUR
        if goal.pursuit is None:
            rows.append(goal_row(goal, amount, shown, GOAL, hours, f'{asks} {priced.basis}', per_week=priced.minutes, unit='minutes'))
        elif timed:
            rows.append(
                goal_row(goal, amount, shown, GOAL, hours, f'{asks}, paces {goal.pursuit}', per_week=priced.minutes, unit='minutes')
            )
        else:
            sittings_a_week = goals.readings(goal, amount).per_week
            basis = f'{asks} of {goal.pursuit}, at {sitting_text(sittings[goal.pursuit])}'
            rows.append(goal_row(goal, amount, shown, GOAL, hours, basis, per_week=sittings_a_week, unit='sittings'))
    return rows


def goal_row(
    goal: goals.Goal,
    amount: float,
    proposed: bool,
    kind: str,
    hours: float | None,
    basis: str,
    *,
    unpriced: str | None = None,
    per_week: float | None = None,
    unit: str | None = None,
) -> Row:
    """A goal's row, naming the goal, its pursuit and the amount it was priced at."""
    return Row(
        goal.name,
        kind,
        hours,
        basis,
        unpriced=unpriced,
        pursuit=goal.pursuit,
        goal=goal.name,
        amount=amount,
        proposed=proposed,
        per_week=per_week,
        unit=unit,
    )


def taken_rows(week: TrackedWeek, register: Mapping[str, dict], fleet: FleetHours | Failed) -> list[Row]:
    """The fleet's measured row, then each row of the tracked week's `taken`, by name."""
    if isinstance(fleet, Failed):
        rows = [Row(FLEET_ROW, TAKEN, None, f'failed to read: {fleet.reason}', failed=fleet)]
    else:
        each = [hours for _, hours in fleet.weeks]
        span = f' ({min(each):.0f} to {max(each):.0f})' if each else ''
        basis = f'measured mean_hours, {len(each)} whole weeks{span}'
        rows = [Row(FLEET_ROW, TAKEN, fleet.mean(), basis, per_week=fleet.mean(), unit='hours')]
    for name in sorted(week.taken):
        holds = name in register
        basis = f"declared, in place of {name}'s own pace" if holds else 'declared'
        rows.append(Row(name, TAKEN, week.taken[name], basis, pursuit=name if holds else None, per_week=week.taken[name], unit='hours'))
    return rows


def habit_rows(week: TrackedWeek, register: Mapping[str, dict], habits: Sequence[Habit]) -> list[Row]:
    """Each current habit: priced at its minutes a day, unpriced where life holds none, or counted inside its pursuit."""
    priced, unpriced, inside = [], [], []
    for habit in habits:
        counted_in = week.habits_inside.get(habit.id)
        if counted_in is not None and counted_in in register:
            inside.append(Row(habit.name, HABIT, None, f'counted inside {counted_in}', pursuit=counted_in, habit_id=habit.id))
        elif habit.minutes is None:
            unpriced.append(
                Row(habit.name, HABIT, None, 'no length in life yet', unpriced='life holds no minutes for it yet', habit_id=habit.id)
            )
        else:
            per_week = habit.minutes * DAYS_A_WEEK
            priced.append(
                Row(
                    habit.name,
                    HABIT,
                    per_week / MINUTES_AN_HOUR,
                    f'{habit.minutes}m a day, from life',
                    habit_id=habit.id,
                    per_week=per_week,
                    unit='minutes',
                )
            )
    priced.sort(key=lambda row: (-(row.hours or 0.0), row.name))
    return [*priced, *sorted(unpriced, key=lambda row: row.name), *sorted(inside, key=lambda row: row.name)]


def week_fit(
    week: TrackedWeek,
    register: Mapping[str, dict],
    cycles: Sequence[pursuits.Cycle],
    in_force: Sequence[goals.Goal],
    covered: Mapping[str, str],
    sittings: Mapping[str, tuple[float, str]],
    habits: Sequence[Habit] | Failed,
    fleet: FleetHours | Failed,
    now: dt.datetime,
    proposed: Mapping[str, float] | None = None,
    unread_goals: Sequence[Row] = (),
) -> Fit:
    """Every row that takes time in the Monday week holding ``now``, priced against the tracked week's hours.

    ``in_force`` holds each goal whose period holds today, and ``covered`` maps
    each pursuit a goal covers now to that goal. ``sittings`` holds each
    pursuit's sitting length and whether it was measured, from
    `forecast.durations`. ``proposed`` prices a goal at another amount without
    writing it, refused with a ValueError where it names no goal in force.
    ``unread_goals`` are goal rows that read no figure, each naming the read
    that failed, which the fit names beside its own.
    """
    proposed = dict(proposed or {})
    rows = [
        *taken_rows(week, register, fleet),
        *goal_rows(in_force, register, covered, sittings, proposed),
        *unread_goals,
        *pursuit_rows(week, register, cycles, covered, sittings, now.date()),
        *([] if isinstance(habits, Failed) else habit_rows(week, register, habits)),
    ]
    rows.sort(key=lambda row: [group for group, _, _ in GROUPS].index(row.group))
    failed: list[Failed] = []
    for found in (fleet, habits, *(row.failed for row in unread_goals)):
        if isinstance(found, Failed) and found.source not in {failure.source for failure in failed}:
            failed.append(found)
    return Fit(monday_of(now.date()), week.hours, rows, failed, proposed)


def summary_text(found: Fit) -> str:
    """The fit's last line: what the priced rows ask against the stated week, how many rows are unpriced, and which reads failed."""
    asked = f'priced rows ask {found.priced_hours:.1f}h'
    free = found.free_hours
    if free is None:
        said = f'{asked} a week, and the tracked week states no hours to set them against'
    else:
        said = f'{asked} of {found.stated:g}h: {abs(free):.1f}h {"over" if free < 0 else "free"}'
    counts = []
    if found.unpriced:
        counts.append(f'{len(found.unpriced)} {"row" if len(found.unpriced) == 1 else "rows"} unpriced')
    if found.failed:
        sources = ' and '.join(failure.source for failure in found.failed)
        counts.append(f'the {sources} {"read" if len(found.failed) == 1 else "reads"} failed')
    return said + (f', with {" and ".join(counts)}' if counts else '')


def group_answers(found: Fit, habits: Sequence[Habit] | Failed) -> list[dict]:
    """Each group the fit prints: its title, its subtotal and the running sum after it, and a note where it holds one."""
    answers = []
    running = 0.0
    for group, title, _ in GROUPS:
        rows = [row for row in found.rows if row.group == group]
        if group == GOAL and not rows:
            continue
        priced = [row.hours for row in rows if row.hours is not None]
        subtotal = sum(priced) if priced else None
        running += subtotal or 0.0
        of = '' if found.stated is None else f' of {found.stated:g}'
        note, failed = None, None
        if group == HABIT:
            note, failed = habits_note(rows, habits)
        elif group == PURSUIT and not rows:
            note = 'no paced pursuit that no goal covers'
        answers.append(
            {
                'group': group,
                'title': title,
                'rows': len(rows),
                'priced': len(priced),
                'hours': subtotal,
                'hours_text': hours_text(subtotal),
                'running_hours': running,
                'running_text': f'running {running:.1f}{of}',
                'note': note,
                'failed': failed,
            }
        )
    return answers


def habits_note(rows: Sequence[Row], habits: Sequence[Habit] | Failed) -> tuple[str | None, str | None]:
    """What the habits group says beside its rows, and why it holds none where life's read failed."""
    if isinstance(habits, Failed):
        return None, f'failed to read from life: {habits.reason}'
    if not rows:
        return 'no current habit in life', None
    unpriced = sum(1 for row in rows if row.unpriced is not None)
    inside = sum(1 for row in rows if row.pursuit is not None)
    parts = [f'{len(rows)} current']
    if unpriced:
        parts.append('none with a length yet' if unpriced == len(rows) - inside else f'{unpriced} without a length yet')
    if inside:
        parts.append(f'{inside} counted inside a pursuit')
    return ', '.join(parts), None


def row_answer(row: Row) -> dict:
    return {
        'name': row.name,
        'kind': row.kind,
        'group': row.group,
        'hours': row.hours,
        'hours_text': hours_text(row.hours),
        'basis': row.basis,
        'unpriced': row.unpriced,
        'failed': None if row.failed is None else row.failed.reason,
        'source': None if row.failed is None else row.failed.source,
        'pursuit': row.pursuit,
        'goal': row.goal,
        'habit_id': row.habit_id,
        'amount': row.amount,
        'proposed': row.proposed,
        'per_week': row.per_week,
        'unit': row.unit,
    }


def answered(found: Fit, habits: Sequence[Habit] | Failed, now: dt.datetime, scenario: str | None = None) -> dict:
    """`doit fit --json`, which schemas/week-fit.schema.json describes.

    ``scenario`` names the scenario the fit priced in force, where it priced one.
    """
    free = found.free_hours
    proposed = ', '.join(f'{name} at {count_text(amount)}' for name, amount in found.proposed.items())
    return {
        'schema_version': FIT_SCHEMA_VERSION,
        'generated_at': now.isoformat(timespec='seconds'),
        'week_starts_on': found.week_starts_on.isoformat(),
        'week_text': goals.week_text(found.week_starts_on),
        'stated_hours': found.stated,
        'priced_hours': found.priced_hours,
        'free_hours': free,
        'over_hours': None if free is None else max(-free, 0.0),
        'hours_outside_pursuits': found.hours_outside_pursuits,
        'forecast_day_minutes': found.forecast_day_minutes,
        'unpriced_rows': len(found.unpriced),
        'failed_sources': [failure.source for failure in found.failed],
        'proposed': found.proposed,
        'proposed_text': f'priced with {proposed}, as proposed; nothing is written' if proposed else None,
        'scenario': scenario,
        'scenario_text': None
        if scenario is None
        else f'priced as scenario {scenario} would put its goals and week in force; nothing is written',
        'groups': group_answers(found, habits),
        'rows': [row_answer(row) for row in found.rows],
        'summary_text': summary_text(found),
        'no_hours_text': None if found.stated is not None else f'The tracked week states no hours: {TRACKED_WEEK_HOURS} states them.',
    }


def habits_of(rows: object) -> list[Habit]:
    """The current habits life answered, each with its minutes where life answers them.

    A ValueError names a row that does not read, so the habits read fails rather than miscounting.
    """
    if not isinstance(rows, list):
        raise ValueError(f'life answered {type(rows).__name__} for its habits, where a list was asked for')
    found = []
    for row in rows:
        if not isinstance(row, dict) or 'id' not in row or 'name' not in row:
            raise ValueError(f'life answered a habit without an id and a name: {row!r}')
        if row.get('is_current') is False:
            continue
        minutes = row.get('minutes')
        if minutes is not None and (not isinstance(minutes, int) or isinstance(minutes, bool) or minutes < 1):
            raise ValueError(f'life answered habit {row["id"]} with minutes={minutes!r}, where a whole number from 1 is asked for')
        found.append(Habit(str(row['id']), str(row['name']), minutes))
    return found


class Done(NamedTuple):
    """What one row of the week view read as done in its period, or why it could not be read."""

    done: float | None
    failed: str | None


class Days(NamedTuple):
    """The days of the Monday week that held a row's sittings, or why they could not be read.

    Both are None where the row names no pursuit the register holds.
    """

    days: list[dt.date] | None
    failed: str | None


def days_done(records: Sequence[dict], app_days: Sequence[dt.date], bounds: Bounds, now: dt.datetime) -> list[dt.date]:
    """Each day inside ``bounds`` that a typed entry or an app's reported day carried, in order."""
    first, last = bounds.start.astimezone().date(), (bounds.stop - dt.timedelta(microseconds=1)).astimezone().date()
    typed = {
        journal.local_day(record, now)
        for record in records
        if record.get('event') == journal.Event.DONE and (when := journal.occurred(record)) is not None and bounds.holds(when)
    }
    return sorted({day for day in typed | set(app_days) if day is not None and first <= day <= last})


def counted(done: float, amount: float, goal: goals.Goal) -> str:
    """An app measure's done against its amount, with the unit named: `0 of 1 book`, `2 of 4.3 books`."""
    noun = measures.one_of(goal.measure, goal.unit) if amount == 1 else goal.unit
    return f'{count_text(done)} of {count_text(amount)} {noun}'


def week_row(
    name: str,
    kind: str,
    unit: str,
    amount: float,
    bounds: Bounds,
    period_days: float,
    span_text: str,
    read: Done,
    now: dt.datetime,
    days: Days,
    *,
    goal: str | None = None,
    pursuit: str | None = None,
    done_text: str | None = None,
    beside: str | None = None,
    beside_failed: str | None = None,
    own_period: bool = False,
) -> dict:
    """One row of the week view: done in its period against what the period asks, where `goals.position_in` puts it.

    ``unit`` is `minutes` or `count`. ``done_text`` stands in for the done
    against the amount where the row names its unit, as a count of books does.
    ``beside`` is a converted goal's own count, and ``beside_failed`` why it
    could not be read.
    """
    place = None if read.done is None else goals.position_in(bounds, period_days, amount, read.done, now)
    return {
        'name': name,
        'kind': kind,
        'goal': goal,
        'pursuit': pursuit,
        'unit': unit,
        'starts_on': bounds.start.astimezone().date().isoformat(),
        'ends_on': (bounds.stop - dt.timedelta(microseconds=1)).astimezone().date().isoformat(),
        'span_text': span_text,
        'period_text': span_text if own_period else None,
        'amount': amount,
        'done': read.done,
        'left': None if place is None else place.left,
        'days_behind': None if place is None else place.days_behind,
        'share_done': None if place is None or amount <= 0 else min(place.done / amount, 1.0),
        'even_pace': bounds.share_elapsed(now),
        'done_text': None if place is None else done_text or goals.done_text(place.done, amount, unit),
        'left_text': None if place is None else goals.left_text(place.done, amount, unit, 'left'),
        'count_text': beside,
        'count_failed': beside_failed,
        'days_done': None if days.days is None else [day.isoformat() for day in days.days],
        'days_failed': days.failed,
        'failed': read.failed,
    }


def week_view(
    asked: Sequence[Row],
    in_force: Sequence[goals.Goal],
    goal_done: Mapping[str, Done],
    pursuit_minutes: Mapping[str, Done],
    state: Mapping[str, Any],
    register: Mapping[str, dict],
    now: dt.datetime,
) -> dict:
    """`doit week --json`, which schemas/week.schema.json describes: each goal's period and each uncovered pursuit's week.

    ``asked`` is the fit's pursuit rows, as `pursuit_rows` gives them, so each
    uncovered pursuit's week asks what the fit prices. ``goal_done`` holds what
    each goal's measure counts in its period holding today. ``pursuit_minutes``
    holds, for each goal on an app measure that converts into its timed
    pursuit's minutes, the minutes that pursuit logged in the period. That
    goal's row reads in the pursuit's minutes, with the count beside it, or why
    the count failed. ``state`` is the pursuits' state, whose records and app
    days give each row's days, and whose failed evidence reads leave them unread.
    """
    bounds = week_bounds(now)
    starts_on = monday_of(now.date())
    records = pursuits.records_by_pursuit(list(state.get('records') or []))
    evidence_days = state.get('evidence_days') or {}

    def failed_reads(name: str) -> list[str]:
        return pursuits.failed_reads(state.get('evidence_errors') or {}, state.get('headings') or {}, name)

    def days_of(name: str | None) -> Days:
        if name is None or name not in register:
            return Days(None, None)
        failed = failed_reads(name)
        if failed:
            return Days(None, '; '.join(failed))
        return Days(days_done(records.get(name, []), evidence_days.get(name, []), bounds, now), None)

    goal_answers = []
    for goal in in_force:
        span = goals.current_span(goal, now.date())
        if span is None:
            continue
        period = span.bounds()
        read = goal_done.get(goal.name, Done(None, 'not read'))
        own_period = period != bounds
        name, days, shown = goal.pursuit or goal.name, days_of(goal.pursuit), goals.span_text(goal, span)
        minutes = pursuit_minutes.get(goal.name)
        if minutes is not None and goal.minutes_per_unit is not None:
            row = week_row(
                name,
                GOAL,
                'minutes',
                goal.amount * goal.minutes_per_unit,
                period,
                span.days(),
                shown,
                minutes,
                now,
                days,
                goal=goal.name,
                pursuit=goal.pursuit,
                beside=None if read.done is None else counted(read.done, goal.amount, goal),
                beside_failed=read.failed,
                own_period=own_period,
            )
        elif goal.measure == measures.PURSUIT:
            row = week_row(
                name,
                GOAL,
                'minutes' if goal.unit == 'minutes' else 'count',
                goal.amount,
                period,
                span.days(),
                shown,
                read,
                now,
                days,
                goal=goal.name,
                pursuit=goal.pursuit,
                own_period=own_period,
            )
        else:
            row = week_row(
                name,
                GOAL,
                'count',
                goal.amount,
                period,
                span.days(),
                shown,
                read,
                now,
                days,
                goal=goal.name,
                pursuit=goal.pursuit,
                done_text=None if read.done is None else counted(read.done, goal.amount, goal),
                own_period=own_period,
            )
        goal_answers.append(row)
    pursuit_answers = []
    for priced in asked:
        if priced.kind != PURSUIT or priced.per_week is None:
            continue
        config = register[priced.name]
        minutes_a_week = float(config['weekly_minutes']) if pursuits.is_timed(config) else None
        done = pursuits.done_within(records.get(priced.name, []), evidence_days.get(priced.name, []), bounds, minutes_a_week, now)
        failed = failed_reads(priced.name)
        read = Done(None, '; '.join(failed)) if failed else Done(done, None)
        unit = 'minutes' if priced.unit == 'minutes' else 'count'
        shown = goals.week_text(starts_on)
        pursuit_answers.append(
            week_row(
                priced.name,
                PURSUIT,
                unit,
                priced.per_week,
                bounds,
                DAYS_A_WEEK,
                shown,
                read,
                now,
                days_of(priced.name),
                pursuit=priced.name,
            )
        )
    return {
        'schema_version': WEEK_SCHEMA_VERSION,
        'generated_at': now.isoformat(timespec='seconds'),
        'week_starts_on': starts_on.isoformat(),
        'week_text': goals.week_text(starts_on),
        'read_text': f'read {now:%a %d %b} {part_of_day(now)}',
        'today': now.date().isoformat(),
        'days': [(starts_on + dt.timedelta(days=offset)).isoformat() for offset in range(DAYS_A_WEEK)],
        'even_pace': bounds.share_elapsed(now),
        'goals': goal_answers,
        'pursuits': pursuit_answers,
        'no_goals_text': None if in_force else f'No goal is in force. {GOAL_SET} sets one.',
    }


def part_of_day(now: dt.datetime) -> str:
    """Morning, afternoon, evening or night, as a person says when they read something."""
    hour = now.hour
    if 5 <= hour < 12:
        return 'morning'
    if 12 <= hour < 17:
        return 'afternoon'
    if 17 <= hour < 22:
        return 'evening'
    return 'night'
