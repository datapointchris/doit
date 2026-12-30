"""A scenario: a goal set and a tracked week saved as text, projected over five years and set beside others.

A scenario is YAML that a person types, kept as typed, comments and all:

    note: Read the shelf in five years
    week_hours: 84
    taken: {job: 10}
    goals:
      read-the-shelf: {statement: Read the shelf, measure: life.books_finished, pursuit: read,
                       target: 258, starts_on: 2027-01-01, ends_on: 2031-12-31, period: 1mo, minutes_per_unit: 480}

Each goal takes a goal record's own settings, which `goals.checked` checks, so
an adoption writes them as they stand. `week_hours` and `taken` stand in for the
tracked week's own, which stands wherever either is left out.

`readings` reads each goal a year, a month, a week and a day through
`goals.readings`, the day its target is met at that pace through
`goals.finish_on`, and its minutes a week through `goals.weekly_minutes`, as
the fit prices a goal. `months` reads the five years month by month. The window
opens on the month holding today, or on the first goal's first month where
every goal starts later. Each month asks each goal's amount a month, cut to the
days the goal runs, until its target is met. A goal on a measure counted inside
a fit row, as the fleet's hours are, adds no hours of its own.

`adoption` is what putting a scenario in force writes: each goal it adds or
changes, each running goal it ends because that goal covers a pursuit a
scenario goal paces, and the tracked week's hours and taken rows. `priced_set`
hands the fit the goals that would then be in force, each scenario goal among
them whatever its start, so the fit prices the whole scenario in this week.

Nothing here reads a store, an app or a clock, and nothing samples, so no
projection is kept.
"""

from __future__ import annotations

import dataclasses as dc
import datetime as dt
from collections.abc import Collection
from collections.abc import Iterable
from collections.abc import Mapping
from collections.abc import Sequence
from typing import Any
from typing import NamedTuple

import yaml

from doit import fit
from doit import goals
from doit import measures
from doit import pursuits
from doit import tracked_week
from doit.tracked_week import TrackedWeek

# The shape of each scenario read, which the schemas/scenario*.schema.json files describe.
SCHEMA_VERSION = 1

# The months a projection reads, five years of them.
MONTHS = 60
KEYS = ('note', 'week_hours', 'taken', 'goals')
NO_SCENARIOS = 'No scenario is saved. `doit scenarios create <name> --from-goals` saves the goals in force as one.'
HEADER = (
    '# note says what the scenario is for. week_hours and taken stand in for the',
    "# tracked week's own, and the tracked week's stand where either is left out.",
    '# Each goal takes the settings `doit goals set` takes, and `doit scenarios adopt`',
    '# ends each goal in force that covers a pursuit one of these goals paces.',
)


@dc.dataclass(frozen=True)
class Scenario:
    """A scenario's text as it reads: its note, the week it states, and each goal's settings as typed."""

    note: str | None
    week_hours: object
    taken: dict[str, object] | None
    goals: dict[str, dict[str, Any]]


@dc.dataclass(frozen=True)
class Checked:
    """A scenario whose week and every goal passed their checks.

    ``goals`` holds each goal's settings as `goals.checked` writes them, with
    `amount` None where a target and an end derive it.
    """

    note: str | None
    week_hours: float | None
    taken: dict[str, float] | None
    goals: dict[str, dict[str, Any]]

    def week_from(self, held: TrackedWeek | None) -> TrackedWeek | None:
        """The tracked week the scenario puts in force: its hours and taken rows over ``held``, or None where neither names anything."""
        if held is None and self.week_hours is None and self.taken is None:
            return None
        base = held or TrackedWeek()
        return dc.replace(
            base,
            hours=base.hours if self.week_hours is None else self.week_hours,
            taken=dict(base.taken) if self.taken is None else dict(self.taken),
        )


def parsed(text: str) -> Scenario:
    """The scenario ``text`` holds, refused with a ValueError naming the first fault of its shape."""
    try:
        document = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise ValueError(f'the scenario does not read as YAML: {error}') from None
    if document is None:
        document = {}
    if not isinstance(document, dict):
        raise ValueError(f'a scenario is a mapping of {", ".join(KEYS)}')
    unknown = sorted(str(key) for key in document if key not in KEYS)
    if unknown:
        raise ValueError(f'{", ".join(unknown)}: not a scenario key; a scenario holds {", ".join(KEYS)}')
    note = document.get('note')
    taken = document.get('taken')
    if taken is not None and not isinstance(taken, dict):
        raise ValueError('taken: hours a week by a name of your own, as a mapping such as {job: 10}')
    held_goals = document.get('goals') or {}
    if not isinstance(held_goals, dict):
        raise ValueError('goals: each goal by its name, as a mapping of its settings')
    found: dict[str, dict[str, Any]] = {}
    for name, settings in held_goals.items():
        if not isinstance(settings, dict):
            raise ValueError(f'goal {name}: its settings, as a mapping such as {{measure: pursuit, measure_of: read, ...}}')
        found[str(name)] = {str(key): value for key, value in settings.items()}
    return Scenario(
        note=None if note is None else str(note).strip() or None,
        week_hours=document.get('week_hours'),
        taken=None if taken is None else {str(key): value for key, value in taken.items()},
        goals=found,
    )


def checked(
    found: Scenario,
    register: Mapping[str, dict],
    today: dt.date,
    held: Mapping[str, goals.Goal],
    goal_routes: Collection[str] = (),
    *,
    starts_any_period: bool = False,
) -> Checked:
    """``found`` with its week and each goal checked, refused with a ValueError naming the first fault.

    Each goal passes `goals.checked` as a set of it would, beside the goal of
    its name in ``held``. ``starts_any_period`` reads a goal whose first period
    has passed, as a read of a scenario saved before it began does. Two goals
    pacing one pursuit are refused, because a pursuit takes one goal at a time.
    """
    hours = None if found.week_hours is None else tracked_week.checked_hours(found.week_hours, 'week_hours')
    taken = None
    if found.taken is not None:
        taken = tracked_week.checked({'taken': found.taken}, register).taken
    settings: dict[str, dict[str, Any]] = {}
    paced_by: dict[str, str] = {}
    for name, asked in found.goals.items():
        try:
            settings[name] = goals.checked(name, asked, register, today, held.get(name), goal_routes, starts_any_period=starts_any_period)
        except ValueError as error:
            raise ValueError(f'goal {name}: {error}') from None
        pursuit = settings[name].get('pursuit')
        if pursuit is not None:
            if pursuit in paced_by:
                raise ValueError(f'goals {paced_by[pursuit]} and {name} both pace {pursuit}, and a pursuit takes one goal at a time')
            paced_by[pursuit] = name
    return Checked(found.note, hours, taken, settings)


def checked_name(name: str, routes: Collection[str]) -> str:
    """A scenario's name, refused with a ValueError where no route could reach it.

    That is a name that is blank, holds a `/` or outer space, is `.` or `..`,
    which a URL resolves away, or is a word in ``routes``.
    """
    if not name.strip() or '/' in name or name != name.strip() or name in goals.DOT_SEGMENTS:
        raise ValueError(f'{name!r}: a scenario is named by a word or two, such as shelf-in-five-years')
    if name in routes:
        raise ValueError(f'{name}: a route under /scenarios is named so, so no scenario can be; name it another way')
    return name


class Toward(NamedTuple):
    """What counts toward a goal's target so far, or why it failed to read."""

    done: float | None
    failed: str | None = None


def needs_toward(settings: Mapping[str, Any], today: dt.date) -> bool:
    """Whether a goal's figures need what is done toward its target: it has a target, and its first period starts by today."""
    return settings.get('target') is not None and dt.date.fromisoformat(str(settings['starts_on'])) <= today


def drafted(name: str, settings: Mapping[str, Any], toward: Toward, today: dt.date) -> tuple[goals.Goal | None, str | None]:
    """The goal ``settings`` make, its amount derived from its target where left out, or None and why none derives."""
    amount = settings.get('amount')
    if amount is None:
        if toward.done is None:
            return None, f'its amount derives from what is done toward its target, which failed to read: {toward.failed}'
        draft = goals.goal_of(name, {**settings, 'amount': 0.0})
        amount = goals.proposed_amount(draft, toward.done, today)
        if not amount:
            met = goals.amount_text(draft.target or 0.0, draft.unit)
            return None, f'its target of {met} is met or its end has passed, so no amount derives'
    return goals.goal_of(name, {**settings, 'amount': float(amount)}), None


class Reading(NamedTuple):
    """One scenario goal read every way, or why it reads no figure."""

    name: str
    settings: dict[str, Any]
    goal: goals.Goal | None
    failed: str | None
    toward: Toward
    finish_on: dt.date | None
    # What the goal asks a week in minutes, and its basis, or None where it adds nothing of its own.
    weekly: goals.WeeklyMinutes | None
    counted_inside: str | None


def readings(
    found: Checked,
    toward: Mapping[str, Toward],
    register: Mapping[str, dict],
    sittings: Mapping[str, tuple[float, str]],
    today: dt.date,
    prepared: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[Reading]:
    """Each goal of ``found``, read with what is done toward its target in ``toward``, which a goal with none leaves out.

    ``prepared`` holds each goal's settings as a set of it would write them,
    its amount derived and its rate measured. A goal it leaves out is drafted
    from its settings as typed.
    """
    found_readings = []
    for name, settings in found.goals.items():
        so_far = toward.get(name, Toward(0.0))
        goal: goals.Goal | None
        failed: str | None
        if prepared is not None and name in prepared:
            goal, failed = goals.goal_of(name, dict(prepared[name])), None
        else:
            goal, failed = drafted(name, settings, so_far, today)
        inside = measures.counted_inside(str(settings['measure']))
        if goal is None:
            found_readings.append(Reading(name, settings, None, failed, so_far, None, None, inside))
            continue
        finish = None if so_far.done is None else goals.finish_on(goal, so_far.done, goal.amount, today)
        weekly = None if inside is not None else priced_week(goal, register, sittings)
        found_readings.append(Reading(name, settings, goal, None, so_far, finish, weekly, inside))
    return found_readings


def priced_week(goal: goals.Goal, register: Mapping[str, dict], sittings: Mapping[str, tuple[float, str]]) -> goals.WeeklyMinutes:
    """What the goal asks a week in minutes, as `fit.goal_rows` prices it."""
    if goal.pursuit is not None and goal.pursuit not in register:
        return goals.WeeklyMinutes(None, f'{goal.pursuit} is not in the register')
    timed = None if goal.pursuit is None else pursuits.is_timed(register[goal.pursuit])
    return goals.weekly_minutes(goal, goal.amount, timed, None if goal.pursuit is None else sittings.get(goal.pursuit))


def window_start(found: Sequence[Reading], today: dt.date) -> dt.date:
    """The first day of the projection's first month: today's, or the first goal's where every goal starts later."""
    first = min((reading.goal.starts_on for reading in found if reading.goal is not None), default=today)
    return goals.months_after(max(today, first), 0)


def months(found: Sequence[Reading], today: dt.date) -> list[dict]:
    """Each of the five years' months: what each goal asks in it, what it has done by its end, and the hours a week it asks.

    A goal with a target whose done so far failed to read has no done by any
    month's end, and no month says whether its target is met. Its asks are
    then its amount, because nothing caps them at what is left.
    """
    start = window_start(found, today)
    drafts = [reading for reading in found if reading.goal is not None]
    done: dict[str, float | None] = {reading.name: reading.toward.done for reading in drafts}
    answers = []
    for index in range(MONTHS):
        first, stop = goals.months_after(start, index), goals.months_after(start, index + 1)
        rows, hours = [], 0.0
        for reading in drafts:
            goal = reading.goal
            assert goal is not None
            begins = max(first, goal.starts_on)
            ends = stop if goal.ends_on is None else min(stop, goal.ends_on + dt.timedelta(days=1))
            full = goals.readings(goal, goal.amount).per_month
            asks = full * max((ends - begins).days, 0) / (stop - first).days
            so_far = done[reading.name]
            if measures.averaged(goal.measure):
                asks, so_far = (goal.amount if ends > begins else 0.0), None
            elif goal.target is not None and so_far is not None:
                asks = min(asks, max(goal.target - so_far, 0.0))
            if so_far is not None:
                so_far = done[reading.name] = so_far + asks
            priced = None
            if reading.weekly is not None and reading.weekly.minutes is not None:
                priced = reading.weekly.minutes / fit.MINUTES_AN_HOUR * (asks / full if full else 0.0)
                hours += priced
            rows.append(
                {
                    'goal': reading.name,
                    'asks': asks,
                    'done_by_end': so_far,
                    'target_met': None if so_far is None else goal.target is not None and so_far >= goal.target - 1e-9,
                    'hours_a_week': priced,
                }
            )
        answers.append(
            {
                'month': first.strftime('%Y-%m'),
                'starts_on': first.isoformat(),
                'ends_on': (stop - dt.timedelta(days=1)).isoformat(),
                'hours_a_week': hours,
                'goals': rows,
            }
        )
    return answers


def finish_text(reading: Reading) -> str:
    """The year a goal's target is met at its pace, as a compare cell."""
    if reading.goal is None or reading.toward.done is None:
        return 'unread'
    if reading.goal.target is None:
        return 'no target'
    return '—' if reading.finish_on is None else str(reading.finish_on.year)


def reading_answer(reading: Reading) -> dict:
    """One goal of a scenario read, as schemas/scenario.schema.json's goal_reading describes it."""
    settings, goal = reading.settings, reading.goal
    each = None if goal is None else goals.readings(goal, goal.amount)
    weekly = reading.weekly
    basis: str | None
    if reading.counted_inside is not None:
        basis = f'counted inside the {reading.counted_inside} row'
    else:
        basis = None if weekly is None else weekly.basis
    hours = None if weekly is None or weekly.minutes is None else weekly.minutes / fit.MINUTES_AN_HOUR
    return {
        'goal': reading.name,
        'settings': settings,
        'statement': settings['statement'],
        'measure_words': measures.words(str(settings['measure']), settings.get('measure_of')),
        'pursuit': settings.get('pursuit'),
        'unit': settings['unit'],
        'target': settings.get('target'),
        'starts_on': settings['starts_on'],
        'ends_on': settings.get('ends_on'),
        'amount': None if goal is None else goal.amount,
        'amount_derived': settings.get('amount') is None,
        'asks_text': None if goal is None else goals.asks_text(goal, goal.amount),
        'per_year': None if each is None else each.per_year,
        'per_month': None if each is None else each.per_month,
        'per_week': None if each is None else each.per_week,
        'per_day': None if each is None else each.per_day,
        'cells': None if goal is None or each is None else goals.reading_cells(goal, each),
        'done_toward_target': reading.toward.done,
        'toward_failed': reading.toward.failed,
        'finish_on': None if reading.finish_on is None else reading.finish_on.isoformat(),
        'finish_text': finish_text(reading),
        'hours_a_week': hours,
        'hours_basis': basis,
        'counted_inside': reading.counted_inside,
        'failed': reading.failed,
    }


@dc.dataclass(frozen=True)
class Adoption:
    """What putting a scenario in force writes, or why it would be refused before any write."""

    scenario: str
    added: list[tuple[str, dict[str, Any]]]
    changed: list[tuple[str, dict[str, Any], dict[str, Any]]]
    unchanged: list[str]
    # Each running goal the adoption ends, and the pursuit it covers.
    ended: list[tuple[str, str]]
    kept: list[str]
    week: TrackedWeek | None
    week_was: TrackedWeek | None
    refused: str | None

    @property
    def reason(self) -> str:
        return f'replaced by scenario {self.scenario}'

    @property
    def changes_nothing(self) -> bool:
        """Whether the goals and the week already hold the scenario.

        A refused plan never does, because a goal it could not read may be missing.
        """
        return self.refused is None and not (self.added or self.changed or self.ended) and self.week == self.week_was


def adoption(
    scenario: str,
    found: Checked,
    wanted: Mapping[str, dict[str, Any]],
    failed: Mapping[str, str],
    held: Sequence[goals.Goal],
    held_settings: Mapping[str, dict[str, Any]],
    closed: Collection[str],
    week: TrackedWeek | None,
    register: Mapping[str, dict],
    cycles: Sequence[pursuits.Cycle],
    today: dt.date,
) -> Adoption:
    """What adopting ``scenario`` writes, from each goal's settings in ``wanted``, their amounts derived.

    ``failed`` names each goal whose settings could not be made ready, and why.
    ``held`` is every goal the store holds, ended ones too, ``held_settings``
    their settings as stored, and ``closed`` each goal with a closed period. A
    goal held by a scenario goal's name is changed. Every other running goal
    that paces a pursuit a scenario goal names is ended. Each goal the
    adoption writes meets `goals.set_refusal` beside the goals as the whole
    adoption leaves them, as the write checks it, so the order of the writes
    refuses nothing. The refusal names the first fault, so nothing is written
    where any goal would be refused.
    """
    by_name = {goal.name: goal for goal in held}
    paced = {str(settings['pursuit']) for settings in found.goals.values() if settings.get('pursuit') is not None}
    running = [goal for goal in held if goal.name not in found.goals and goals.runs(goal, today)]
    ended = [(goal.name, str(goal.pursuit)) for goal in running if goal.pursuit in paced and goals.holds_its_pursuit(goal, today)]
    ending = {name for name, _ in ended}
    kept = [goal.name for goal in running if goal.name not in ending]
    refusals = [f'goal {name}: {reason}' for name, reason in failed.items()]
    added, changed, unchanged = [], [], []
    for name, settings in wanted.items():
        goal = by_name.get(name)
        if goal is not None and goal.ended_at is None and held_settings[name] == settings:
            unchanged.append(name)
            continue
        beside = adopted_beside(name, held, wanted, ending)
        refused = goals.set_refusal(name, settings, goal, beside, name in closed, register, cycles, today)
        if refused is not None:
            refusals.append(refused)
        if goal is None:
            added.append((name, settings))
        else:
            changed.append((name, settings, held_settings[name]))
    put = found.week_from(week)
    if put is not None:
        try:
            put = tracked_week.checked(
                {'hours': put.hours, 'taken': put.taken, 'habits_inside': put.habits_inside, 'budget_minutes': put.budget_minutes},
                register,
                week,
            )
        except ValueError as error:
            refusals.append(f'the tracked week: {error}')
    return Adoption(
        scenario,
        added,
        changed,
        unchanged,
        [(name, str(pursuit)) for name, pursuit in ended],
        kept,
        put if put is not None else week,
        week,
        refusals[0] if refusals else None,
    )


def adopted_beside(
    name: str, held: Iterable[goals.Goal], wanted: Mapping[str, Mapping[str, Any]], ending: Collection[str]
) -> list[goals.Goal]:
    """Every goal but ``name`` as an adoption leaves it: each held goal it neither ends nor sets, then each goal it sets."""
    kept = [goal for goal in held if goal.name != name and goal.name not in wanted and goal.name not in ending]
    return [*kept, *(goals.goal_of(other, settings) for other, settings in wanted.items() if other != name)]


def week_changes(was: TrackedWeek | None, put: TrackedWeek | None) -> list[str]:
    """Each field of the tracked week an adoption moves, as `hours 80 → 84` and `taken job 12h → 10h`."""
    if put is None or put == was:
        return []
    before = was or TrackedWeek()
    found = []
    if before.hours != put.hours:
        found.append(f'hours {hours_said(before.hours)} → {hours_said(put.hours)}')
    for name in sorted(set(before.taken) | set(put.taken)):
        if before.taken.get(name) != put.taken.get(name):
            found.append(f'taken {name} {hours_said(before.taken.get(name))} → {hours_said(put.taken.get(name))}')
    return found


def hours_said(hours: float | None) -> str:
    return '—' if hours is None else f'{hours:g}h'


def adoption_answer(plan: Adoption) -> dict:
    """The adoption as schemas/scenario.schema.json's adoption describes it, with each line the prompt prints, less its version."""

    def asks(name: str, settings: Mapping[str, Any]) -> str:
        goal = goals.goal_of(name, settings)
        paces = '' if goal.pursuit is None else f', paces {goal.pursuit}'
        until = 'on' if goal.ends_on is None else f'to {goal.ends_on}'
        return f'{goals.asks_text(goal, goal.amount)}{paces}, from {goal.starts_on} {until}'

    week = week_changes(plan.week_was, plan.week)
    said = [('adds', f'adds {name}: {asks(name, settings)}') for name, settings in plan.added]
    said += [('changes', f'changes {name}: {"; ".join(goals.settings_changes(was, settings))}') for name, settings, was in plan.changed]
    said += [
        (
            'ends',
            f'ends {name}, which paces {pursuit}: {plan.reason}. An end is final, so no later set or adoption takes the name {name} again',
        )
        for name, pursuit in plan.ended
    ]
    said += [('keeps', f'keeps {name}') for name in [*plan.unchanged, *plan.kept]]
    said.append(('week', f'tracked week: {", ".join(week)}' if week else 'tracked week: stays as it is'))
    return {
        'refused': plan.refused,
        'changes_nothing': plan.changes_nothing,
        'added': [{'goal': name, 'settings': settings, 'asks_text': asks(name, settings)} for name, settings in plan.added],
        'changed': [
            {'goal': name, 'settings': settings, 'was': was, 'changes': goals.settings_changes(was, settings)}
            for name, settings, was in plan.changed
        ],
        'unchanged': plan.unchanged,
        'ended': [{'goal': name, 'pursuit': pursuit, 'reason': plan.reason} for name, pursuit in plan.ended],
        'kept': plan.kept,
        'week': {
            'hours': None if plan.week is None else plan.week.hours,
            'taken': {} if plan.week is None else plan.week.taken,
            'was_hours': None if plan.week_was is None else plan.week_was.hours,
            'was_taken': {} if plan.week_was is None else plan.week_was.taken,
            'changes': week,
        },
        'lines': [line for _, line in said],
        'line_kinds': [kind for kind, _ in said],
    }


def priced_set(
    in_force: Sequence[goals.Goal],
    covered: Mapping[str, str],
    plan: Adoption,
    found: Sequence[Reading],
    register: Mapping[str, dict],
) -> tuple[list[goals.Goal], dict[str, str]]:
    """The goals the fit prices with the scenario in force, and the goal that would then cover each pursuit.

    Each scenario goal counts as in force whatever its start. A goal in force
    that the adoption ends or replaces leaves, and so does the pursuit it
    covers, which the scenario goal pacing it takes where its amount converts.
    A scenario goal that reads no figure still takes its pursuit, so the fit
    prices no pace in its place. `unread_rows` gives it its row.
    """
    drafts = [reading.goal for reading in found if reading.goal is not None]
    leaving = {name for name, _ in plan.ended} | {reading.name for reading in found}
    priced = [goal for goal in in_force if goal.name not in leaving]
    covering = {name: goal for name, goal in covered.items() if goal not in leaving}
    for reading in found:
        goal = reading.goal or goals.goal_of(reading.name, {**reading.settings, 'amount': reading.settings.get('amount') or 0.0})
        pursuit = goal.pursuit
        if (
            pursuit is not None
            and pursuit in register
            and goals.in_pursuit_unit(goal, goal.amount, pursuits.is_timed(register[pursuit])) is not None
        ):
            covering[pursuit] = goal.name
    return [*priced, *drafts], covering


def unread_rows(found: Sequence[Reading]) -> list[fit.Row]:
    """A fit row for each scenario goal that reads no figure, with no hours.

    Where what is done toward its target failed to read, the row names that
    read as failed, so the fit counts it among its failed reads. Any other
    reason leaves the row unpriced, saying why.
    """
    rows = []
    for reading in found:
        if reading.goal is not None:
            continue
        kind = fit.GOAL if reading.counted_inside is None else fit.INSIDE_FLEET
        pursuit = reading.settings.get('pursuit')
        if reading.toward.done is None:
            failure = fit.Failed(measures.read_of(str(reading.settings['measure'])), str(reading.toward.failed))
            rows.append(
                fit.Row(reading.name, kind, None, f'failed to read: {failure.reason}', failed=failure, pursuit=pursuit, goal=reading.name)
            )
        else:
            said = str(reading.failed)
            rows.append(fit.Row(reading.name, kind, None, said, unpriced=said, pursuit=pursuit, goal=reading.name))
    return rows


def flow(value: Mapping[str, Any]) -> str:
    """A mapping as one line of YAML, as a scenario's goals and taken rows are typed."""
    return yaml.safe_dump(dict(value), default_flow_style=True, sort_keys=False, width=10**6, allow_unicode=True).strip()


def number(value: float) -> float | int:
    return int(value) if float(value).is_integer() else value


def text_from_goals(running: Sequence[tuple[str, Mapping[str, Any]]], week: TrackedWeek | None, today: dt.date) -> str:
    """The goals in force and the tracked week as a scenario's text, as `doit scenarios create --from-goals` saves it.

    Each goal keeps its settings but its unit, which the measure fills, so the
    text adopts back into the goals it was read from while each still runs.
    An end is final, so once an adoption ends one of them, adopting this text
    is refused on that goal's name.
    """
    lines = [f'# The goals in force and the tracked week on {today.isoformat()}, as a scenario.', *HEADER]
    lines.append(f'note: The goals in force on {today.isoformat()}')
    if week is not None and week.hours is not None:
        lines.append(f'week_hours: {number(week.hours)}')
    if week is not None and week.taken:
        lines.append(f'taken: {flow({name: number(hours) for name, hours in week.taken.items()})}')
    if not running:
        lines.append('goals: {}')
    else:
        lines.append('goals:')
    for name, settings in running:
        typed: dict[str, Any] = {}
        for key in goals.SETTINGS:
            value = settings.get(key)
            if key == 'unit' or value is None:
                continue
            if key in ('starts_on', 'ends_on'):
                value = dt.date.fromisoformat(str(value))
            elif isinstance(value, float):
                value = number(value)
            typed[key] = value
        lines.append(f'  {name}: {flow(typed)}')
    return '\n'.join(lines) + '\n'


def listed_answer(rows: Sequence[Mapping[str, Any]], version_of: Any, from_goals: str) -> dict:
    """Every scenario not deleted, newest edit first, as schemas/scenario-list.schema.json describes it.

    A text that does not read shows its name, with its note and goals empty.
    """
    answers = []
    for row in sorted(rows, key=lambda found: str(found['valid_from']), reverse=True):
        try:
            found: Scenario | None = parsed(str(row['text']))
        except ValueError:
            found = None
        answers.append(
            {
                'name': row['name'],
                'note': None if found is None else found.note,
                'week_hours': None if found is None or not isinstance(found.week_hours, int | float) else found.week_hours,
                'goals': [] if found is None else list(found.goals),
                'edited_by': row['edited_by'],
                'valid_from': row['valid_from'],
                'version': version_of(row['text']),
            }
        )
    return {
        'schema_version': SCHEMA_VERSION,
        'scenarios': answers,
        'no_scenarios_text': None if answers else NO_SCENARIOS,
        'from_goals_text': from_goals,
    }


def numbered_versions(versions: Iterable[Mapping[str, Any]]) -> list[tuple[int, Mapping[str, Any]]]:
    """Each version beside its number among its scenario's versions, from versions oldest first, deletes counted.

    A scenario's history answers each version's number, and the change history
    names a save by it.
    """
    counted: dict[str, int] = {}
    numbered = []
    for version in versions:
        counted[version['name']] = counted.get(version['name'], 0) + 1
        numbered.append((counted[version['name']], version))
    return numbered


class Column(NamedTuple):
    """One scenario's part of a compare: its row, its goals read, its fit and its months."""

    name: str
    note: str | None
    version: str
    week: TrackedWeek | None
    readings: list[Reading]
    fit: fit.Fit
    months: list[dict]


def compare_answer(columns: Sequence[Column], current: fit.Fit) -> dict:
    """The scenarios set side by side, as schemas/scenario-compare.schema.json describes it.

    Each goal reads a row a year, a month, a week and a day, the year its
    target is met, and its hours a week. The target's row reads `<target>
    <unit> by` where every scenario that sets the goal a target sets the same
    one, and `target met in` otherwise. A goal one scenario leaves out shows
    `—` there, and one with no target reads `no target`. The fit's rows end
    it, beside the hours of each pursuit's row today that a scenario goal
    takes over, with a `failed reads` row where any scenario's fit lost one.
    """
    names: list[str] = []
    for column in columns:
        names += [reading.name for reading in column.readings if reading.name not in names]
    by_column = [{reading.name: reading for reading in column.readings} for column in columns]
    rows: list[dict] = []
    goal_answers = []
    for name in names:
        found = [held.get(name) for held in by_column]
        present = [reading for reading in found if reading is not None]
        unit = str(present[0].settings['unit'])
        goal_answers.append(
            {'goal': name, 'unit': unit, 'by_scenario': [None if reading is None else reading_answer(reading) for reading in found]}
        )
        for index, label in enumerate(('a year', 'a month', 'a week', 'a day')):
            cells = []
            for reading in found:
                if reading is None:
                    cells.append('—')
                elif reading.goal is None:
                    cells.append('unread')
                else:
                    cells.append(goals.reading_cells(reading.goal, goals.readings(reading.goal, reading.goal.amount))[index])
            rows.append({'group': name, 'label': label, 'cells': cells, 'note': None})
        targets = {float(reading.settings['target']) for reading in present if reading.settings.get('target') is not None}
        label = f'{goals.amount_text(targets.pop(), unit)} {unit} by' if len(targets) == 1 else 'target met in'
        rows.append(
            {'group': name, 'label': label, 'cells': ['—' if reading is None else finish_text(reading) for reading in found], 'note': None}
        )
        bases = {
            reading.weekly.basis
            for reading in present
            if reading.weekly is not None and reading.weekly.minutes is not None and reading.weekly.basis
        }
        rows.append(
            {
                'group': name,
                'label': 'hours a week',
                'cells': [hours_cell(reading) for reading in found],
                'note': bases.pop() if len(bases) == 1 else None,
            }
        )
    stated = {column.fit.stated for column in columns}
    group = f'fit of {stated.pop():g}h' if len(stated) == 1 and None not in stated else 'fit'
    rows.append(
        {
            'group': group,
            'label': 'priced rows',
            'cells': [f'{column.fit.priced_hours:.1f}' for column in columns],
            'note': replaced_text(columns, current),
        }
    )
    rows.append({'group': group, 'label': 'free', 'cells': [free_cell(column.fit) for column in columns], 'note': None})
    if any(column.fit.failed for column in columns):
        cells = [', '.join(failure.source for failure in column.fit.failed) or '—' for column in columns]
        rows.append({'group': group, 'label': 'failed reads', 'cells': cells, 'note': 'each priced figure above leaves these out'})
    return {
        'schema_version': SCHEMA_VERSION,
        'scenarios': [
            {
                'name': column.name,
                'note': column.note,
                'version': column.version,
                'week_hours': None if column.week is None else column.week.hours,
                'taken': {} if column.week is None else column.week.taken,
                'fit': {
                    'stated_hours': column.fit.stated,
                    'priced_hours': column.fit.priced_hours,
                    'free_hours': column.fit.free_hours,
                    'unpriced_rows': len(column.fit.unpriced),
                    'failed_sources': [failure.source for failure in column.fit.failed],
                    'summary_text': fit.summary_text(column.fit),
                },
                'hours_by_month': [{'month': month['month'], 'hours_a_week': month['hours_a_week']} for month in column.months],
            }
            for column in columns
        ],
        'goals': goal_answers,
        'rows': rows,
    }


def hours_cell(reading: Reading | None) -> str:
    if reading is None:
        return '—'
    if reading.counted_inside is not None:
        return 'inside'
    if reading.weekly is None or reading.weekly.minutes is None:
        return 'unpriced' if reading.goal is not None else 'unread'
    return f'{reading.weekly.minutes / fit.MINUTES_AN_HOUR:.1f}'


def free_cell(found: fit.Fit) -> str:
    free = found.free_hours
    if free is None:
        return '—'
    return f'{-free:.1f} over' if free < 0 else f'{free:.1f} free'


def replaced_text(columns: Sequence[Column], current: fit.Fit) -> str | None:
    """Which row of today's fit each scenario's goals take over, as `read's 8.0h replaced by each`.

    A pursuit is replaced by each scenario whose goal pacing it reads a
    figure. Where only some do, the note names them.
    """
    paced: list[str] = []
    for column in columns:
        paced += [
            str(pursuit) for reading in column.readings if (pursuit := reading.settings.get('pursuit')) is not None and pursuit not in paced
        ]
    said = []
    for pursuit in paced:
        row = next(
            (row for row in current.rows if row.pursuit == pursuit and row.kind in (fit.PURSUIT, fit.GOAL) and row.hours is not None), None
        )
        by = [
            column.name
            for column in columns
            if any(reading.goal is not None and reading.settings.get('pursuit') == pursuit for reading in column.readings)
        ]
        if row is not None and by:
            said.append(f"{pursuit}'s {row.hours:.1f}h replaced by {'each' if len(by) == len(columns) else ' and '.join(by)}")
    return '; '.join(said) if said else None
