"""What the register would actually have you do, simulated forward a month at a time.

`doit pursuits drift` answers this backwards — each goal against what you did.
It can only speak about days that already happened, and it needs a season of them
before it says anything. This answers it forwards, from the register as it stands
right now, which is what makes a goal or a delay cost arguable *before* a month
is spent proving it wrong.

**It runs the real order, never a model of it.** Every simulated day calls
:func:`doit.pursuits.build_state` and :func:`doit.pursuits.compute_draw` against a
journal the simulation is building as it goes. A reimplementation would be easier
to read and would start disagreeing with the allocator the first time either
moved, at which point the forecast becomes a confident description of a tool that
no longer exists. The injection points on ``build_state`` exist for this.

**The competition for a day is the thing worth simulating, and it is why a
spreadsheet cannot do this.** Every goal is declared on its own, but a day's
budget is shared. What is owed comes first, highest score first, so a costly
pursuit falling behind takes the head of the list, and whatever it pushes off the
end of a short day falls behind in turn. Whether a register's goals fit in its budget
cannot be read off the page.

Two inputs it cannot derive and does not pretend to:

**How long a sitting takes.** Measured from ``duration_minutes`` in the journal
once :data:`MEASURED_MINIMUM` logs carry one, and :data:`FALLBACK_MINUTES` until
then. A goal in minutes a week says how much, never how long one sitting is, so
the register has no estimate to offer. Which of the two answered is recorded per
pursuit and printed, because a forecast resting on eight defaults is a different
claim from one resting on eight measurements, and nothing else on screen would
say which you are reading.

**What a day holds.** Where the tracked week states its hours, the week less
each row `doit fit` prices that names no pursuit, over seven days: the fleet,
each taken row that holds no pursuit, each habit on its own row, and each goal
with no pursuit. The walk spends the rest on the pursuits, so a pursuit's own
row stays in the day. It is 0 where those rows ask the whole week or more. Where the week states no
hours, or a read the fit needs failed, it is the tracked week's
``budget_minutes``, set with ``doit tracked-week set --budget-minutes``, and
:data:`DEFAULT_BUDGET_MINUTES` where the week states none. :func:`daily_budget`
picks it, and the reading records which one it took and each read that failed.

The behavioral model is one rule: walk the offered list from the top, do what
fits in what is left, stop when nothing left fits. What that order is belongs to
`pursuits.offered_order`, which puts what is owed first, highest score first — so
the budget goes to the costliest debt, and the tail of the list is what a short
day never reaches.

Nothing in the order is sampled, and durations are point estimates rather than
draws from an invented spread, so one walk is the whole forecast. Each simulated
day applies the focus in force that day, so a focus lapses inside the walk on
the day after its last.

The service keeps every reading, because a recompute cannot rebuild one: it
would read a register and a journal that have since moved.
"""

import dataclasses as dc
import datetime as dt
import statistics
from bisect import bisect_left
from collections.abc import Collection
from collections.abc import Sequence
from dataclasses import dataclass
from dataclasses import field
from typing import NamedTuple

from doit import fit
from doit import focus
from doit import goals
from doit import journal
from doit import pursuits
from doit.actor import machine_name
from doit.allocate import balance
from doit.tracked_week import TrackedWeek

# Horizons a reading reports. A week is the shortest span over which a weekly
# goal can express itself at all, and a month is long enough for every cadence a
# real register declares to come round more than once.
HORIZONS = (7, 14, 30)

DEFAULT_BUDGET_MINUTES = 120

# Where a forecast's day came from.
DAY_ASKED = 'asked'
DAY_FROM_FIT = 'fit'
DAY_FROM_BUDGET = 'budget_minutes'
DAY_DEFAULT = 'default'
DAY_SOURCES = (DAY_ASKED, DAY_FROM_FIT, DAY_FROM_BUDGET, DAY_DEFAULT)


class DailyBudget(NamedTuple):
    """The minutes a day a forecast takes as free, where they came from, and each source whose failed read kept them off the fit."""

    minutes: int
    source: str
    failed: tuple[str, ...]
    text: str


def daily_budget(week: TrackedWeek | None, found: fit.Fit | None, asked: int | None = None) -> DailyBudget:
    """The forecast's day: ``asked`` first, then the fit where the week states hours, then the budget.

    ``found`` is the fit, read only where the week states hours. Its day is the
    week less the priced rows that name no pursuit, because the walk spends the
    rest on the pursuits itself. A failed read in it leaves the day on the
    budget, naming the source. Where those rows ask the whole week, the day is
    0, and its text says that no time is left for the pursuits.
    """
    if asked is not None:
        return DailyBudget(asked, DAY_ASKED, (), 'the budget this forecast was asked for')
    per_day = None if found is None else found.forecast_day_minutes
    if week is not None and week.hours is not None and found is not None and per_day is not None:
        outside = found.hours_outside_pursuits
        if outside >= week.hours:
            text = f'the rows naming no pursuit ask {outside:.1f}h of {week.hours:g}h, so no time is left for the pursuits'
            return DailyBudget(0, DAY_FROM_FIT, (), text)
        return DailyBudget(
            round(per_day), DAY_FROM_FIT, (), f'{week.hours:g}h less the {outside:.1f}h that rows naming no pursuit ask, over 7 days'
        )
    failed = tuple(failure.source for failure in found.failed) if found is not None and week is not None and week.hours is not None else ()
    why = f', as the {" and ".join(failed)} read the fit needs failed' if failed else ''
    if week is not None and week.budget_minutes is not None:
        return DailyBudget(week.budget_minutes, DAY_FROM_BUDGET, failed, f'the budget the tracked week states{why}')
    return DailyBudget(DEFAULT_BUDGET_MINUTES, DAY_DEFAULT, failed, f'the default, as the tracked week states no budget{why}')


# Walks per reading. Nothing is sampled, so one walk is the whole reading.
# `replicates` stays on a reading because stored readings hold other counts.
WALKS = 1

# Logs carrying a duration before the journal outranks the register's estimate.
# Below this a single unusual evening moves the median more than the estimate is
# wrong by.
MEASURED_MINIMUM = 3

# What a pursuit declaring nothing is assumed to cost. Deliberately close to the
# median of a register that has been filled in, so an unestimated pursuit is not
# silently free and not silently ruinous.
FALLBACK_MINUTES = 45

# Below this there is no point starting anything, so the evening is over. Real
# registers put nothing under a quarter of an hour.
MINIMUM_SLICE_MINUTES = 10


@dataclass(frozen=True)
class Duration:
    """What one occasion of a pursuit is assumed to cost, and where that came from."""

    minutes: float
    source: str  # 'measured' | 'default'
    samples: int


@dataclass(frozen=True)
class Prediction:
    """One pursuit's share of one horizon, beside what its goal asks over the same span.

    ``asked`` is in the pursuit's own unit — minutes where it declares
    `weekly_minutes`, occurrences where it declares a cadence — so it is read
    against ``minutes`` for one and ``occasions`` for the other.
    """

    occasions: float
    minutes: float
    occasions_low: float
    occasions_high: float
    asked: float
    unit: str  # 'minutes' | 'checkoffs'


@dataclass(frozen=True)
class Reading:
    """One forecast, beside every input it was taken from.

    The inputs are stored because a prediction is only interpretable against them:
    the same register forecasts differently under one hour a day and under two,
    and a reading that recorded only its output could not later be told apart
    from one taken under a goal nobody holds any more.
    """

    generated: str
    machine: str
    budget_minutes: int
    replicates: int
    delay_costs: dict[str, float] = field(default_factory=dict)
    # Each pursuit's emphasis on the day the reading was taken, and the focus that set it.
    emphasis: dict[str, float] = field(default_factory=dict)
    focus_id: str | None = None
    goals: dict[str, str] = field(default_factory=dict)
    durations: dict[str, dict] = field(default_factory=dict)
    horizons: dict[str, dict[str, dict]] = field(default_factory=dict)
    unspent_minutes_per_day: float = 0.0
    # Where the day came from, one of DAY_SOURCES, each source whose failed read kept it off the fit, and why.
    # A reading taken before the fit holds none of them.
    day_source: str = ''
    day_failed: list[str] = field(default_factory=list)
    day_text: str = ''


def durations(register: dict, records: list[dict]) -> dict[str, Duration]:
    """How long one sitting of each pursuit takes, measured where the journal can say.

    The median rather than the mean, because one evening that ran long is exactly
    the shape of outlier a small journal will hold and exactly the one a mean
    cannot survive.
    """
    logged: dict[str, list[float]] = {}
    for record in records:
        if record.get('event') != journal.Event.DONE:
            continue
        minutes = journal.recorded_minutes(record)
        if minutes is not None:
            logged.setdefault(str(record.get('pursuit')), []).append(minutes)

    answer: dict[str, Duration] = {}
    for name in register:
        samples = logged.get(name, [])
        if len(samples) >= MEASURED_MINIMUM:
            answer[name] = Duration(statistics.median(samples), 'measured', len(samples))
        else:
            answer[name] = Duration(float(FALLBACK_MINUTES), 'default', len(samples))
    return answer


def spend_a_day(offered: list[str], cost: dict[str, Duration], budget: float) -> list[tuple[str, float]]:
    """Walk the offered list from the top, taking what fits in what is left.

    The whole behavior of a simulated day, and the one place a reader should argue
    with it. What order the list arrives in is the other half and lives in
    `pursuits.offered_order`. Top-down is what makes the head of that list
    expensive: a five-row draw that only ever reaches its third row spends the
    budget on the three things furthest past due.

    Something that does not fit is stepped over rather than ending the day — a
    short row further down is still doable — but nothing is ever done in part.
    """
    spent: list[tuple[str, float]] = []
    left = budget
    for name in offered:
        if left < MINIMUM_SLICE_MINUTES:
            break
        minutes = cost[name].minutes if name in cost else float(FALLBACK_MINUTES)
        if minutes <= left:
            spent.append((name, minutes))
            left -= minutes
    return spent


def simulate(
    register: dict,
    seed_records: list[dict],
    observed: dict[str, dt.datetime],
    cost: dict[str, Duration],
    start: dt.datetime,
    days: int,
    budget: float,
    evidence_days: dict[str, list[dt.date]] | None = None,
    cycles: list[pursuits.Cycle] | None = None,
    focus_in_force: focus.Focus | None = None,
    stretches: Sequence[goals.Stretch] = (),
) -> list[tuple[int, str, float]]:
    """The real order, run forward a day at a time against its own journal.

    ``observed`` and ``evidence_days`` are frozen at the moment of the forecast.
    Evidence would otherwise have to be invented for a future the backends cannot
    be asked about, and an invented one would decide the answer — a pursuit whose
    backend keeps reporting it as freshly done never comes up at all. Frozen
    rather than dropped, so day one reads a pursuit paid through its app exactly
    as `doit next` does.

    ``cycles`` and ``focus_in_force`` are read once by the caller and judged
    against each simulated day's date, so a cycle or a focus lapses inside the
    run on the day it would live. ``stretches`` are judged the same way, so a
    pursuit a goal covers is asked for its goal's period on each simulated day,
    and a goal that lapses inside the run hands its pursuit back to its own pace.
    """
    records = list(seed_records)
    done: list[tuple[int, str, float]] = []
    for day in range(days):
        when = start + dt.timedelta(days=day)
        state = pursuits.build_state(
            register,
            when,
            records=records,
            observed=observed,
            evidence_days=evidence_days,
            cycles=cycles,
            focus_in_force=focus_in_force,
            pacing=goals.pursuit_pacing(stretches, register, when),
        )
        selection = pursuits.compute_draw(state)
        for name, minutes in spend_a_day(selection['offered'], cost, budget):
            done.append((day, name, minutes))
            records.append(
                {
                    'pursuit': name,
                    'event': journal.Event.DONE,
                    'occurred_at': when.isoformat(),
                    'duration_minutes': minutes,
                }
            )
    return done


def percentile(values: list[float], fraction: float) -> float:
    """Nearest-rank percentile, which needs no interpolation and no numpy."""
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(fraction * (len(ordered) - 1))))
    return ordered[index]


def forecast_from(
    register: dict,
    now: dt.datetime,
    budget: float,
    live: dict,
    records: list[dict],
    cycles: list[pursuits.Cycle],
    focus_in_force: focus.Focus | None = None,
    machine: str = '',
    stretches: Sequence[goals.Stretch] = (),
    budget_from: DailyBudget | None = None,
) -> Reading:
    """One walk of the order, read at each horizon, taken as ``machine``.

    ``budget_from`` says where ``budget`` came from, which the reading keeps.

    A pursuit a goal covers at ``now`` is asked for its goal's amount in its own
    unit, at the goal's rate a day, as `goals.readings` reads one: a week's
    amount over seven days, and a month's at twelve months to 52 weeks. That
    runs until the goal stops pacing it, and each day after asks the pursuit's
    own pace, as the walk does.

    ``records`` is the journal read after ``live`` was built. Building the state
    writes a first sighting for any pursuit the journal has never zeroed. Seeded
    without one, every simulated day would put that pursuit's start one interval
    back from the day itself.

    The piles stay out. Nothing predicts a pile's depth, so each simulated day
    is built from the pursuits alone, and the reading keeps no pile's factors.
    """
    active = live['active']
    cost = durations(active, records)
    horizon = max(HORIZONS)
    units = {name: 'minutes' if name in live['weekly_minutes'] else 'checkoffs' for name in active}

    runs = [
        simulate(register, records, live['observed'], cost, now, horizon, budget, live['evidence_days'], cycles, focus_in_force, stretches)
    ]
    covered = pursuits.covered_of(live)
    running = {stretch.pursuit: stretch for stretch in stretches if stretch.runs_at(now)}

    def asked(name: str, days: int) -> float:
        own = live['intervals'][name], live['checkoff_size'][name]
        stretch = running.get(name)
        if name not in covered or stretch is None:
            return balance(days, *own, 0.0)
        paced = days if stretch.stop is None else min(days, max((stretch.stop - now).total_seconds() / 86400.0, 0.0))
        rate = goals.in_pursuit_unit(stretch.goal, stretch.goal.amount, pursuits.is_timed(register[name])) or 0.0
        per_day = goals.readings(stretch.goal, rate).per_day
        return per_day * paced + balance(days - paced, *own, 0.0)

    horizons: dict[str, dict[str, dict]] = {}
    for days in HORIZONS:
        counts: dict[str, list[float]] = {name: [] for name in active}
        minutes: dict[str, list[float]] = {name: [] for name in active}
        for run in runs:
            per_run_count = dict.fromkeys(active, 0.0)
            per_run_minutes = dict.fromkeys(active, 0.0)
            for day, name, spent in run:
                if day < days and name in per_run_count:
                    per_run_count[name] += 1
                    per_run_minutes[name] += spent
            for name in active:
                counts[name].append(per_run_count[name])
                minutes[name].append(per_run_minutes[name])
        horizons[str(days)] = {
            name: dc.asdict(
                Prediction(
                    round(statistics.mean(counts[name]), 2),
                    round(statistics.mean(minutes[name]), 1),
                    percentile(counts[name], 0.1),
                    percentile(counts[name], 0.9),
                    round(asked(name, days), 1),
                    units[name],
                )
            )
            for name in active
        }

    spent_per_day = statistics.mean(sum(minutes for _, _, minutes in run) / horizon for run in runs)
    return Reading(
        generated=now.isoformat(),
        machine=machine or machine_name(),
        budget_minutes=int(budget),
        replicates=WALKS,
        delay_costs={name: live['delay_costs'][name] for name in active},
        emphasis={name: live['emphasis'][name] for name in active},
        focus_id=live['focus_id'],
        goals={name: pursuits.asks_text(live, name) for name in active},
        durations={name: dc.asdict(value) for name, value in cost.items()},
        horizons=horizons,
        unspent_minutes_per_day=round(budget - spent_per_day, 1),
        day_source='' if budget_from is None else budget_from.source,
        day_failed=[] if budget_from is None else list(budget_from.failed),
        day_text='' if budget_from is None else budget_from.text,
    )


def reading_from(held: dict) -> Reading:
    """A stored reading, ignoring any field a later version added."""
    names = {entry.name for entry in dc.fields(Reading)}
    return Reading(**{key: value for key, value in held.items() if key in names})


@dataclass(frozen=True)
class Verdict:
    """One pursuit's prediction against what the journal went on to record."""

    pursuit: str
    predicted: float
    actual: float
    readings: int

    @property
    def error(self) -> float:
        return self.actual - self.predicted


def done_times(records: list[dict]) -> dict[str, list[dt.datetime]]:
    """When each pursuit was done, earliest first, so a window's count is two searches rather than a scan of the journal."""
    times: dict[str, list[dt.datetime]] = {}
    for record in records:
        if record.get('event') != journal.Event.DONE:
            continue
        when = journal.occurred(record)
        if when is not None:
            times.setdefault(str(record.get('pursuit')), []).append(when)
    for found in times.values():
        found.sort()
    return times


def matured(stored: list[Reading], now: dt.datetime, days: int) -> list[Reading]:
    """Readings old enough that their `days`-horizon prediction can be graded.

    A prediction cannot be wrong yet if the window it named has not closed, so
    grading one early would report every pursuit as under-done and the error would
    be the calendar rather than the model.
    """
    ready = []
    for reading in stored:
        when = journal.parse_time(reading.generated)
        if when is not None and (now - when) >= dt.timedelta(days=days):
            ready.append(reading)
    return ready


def grade(stored: list[Reading], records: list[dict], now: dt.datetime, days: int, declared: Collection[str]) -> list[Verdict]:
    """Every matured reading's prediction at one horizon, against the journal.

    Averaged across readings rather than reported per reading: several forecasts
    taken hours apart are near-identical predictions of overlapping windows, so
    listing them separately would present one measurement as many.

    Only declared pursuits are graded, because stored readings keep their
    predictions for pursuits the register has since retired.
    """
    ready = matured(stored, now, days)
    if not ready:
        return []
    times = done_times(records)
    predicted: dict[str, list[float]] = {}
    happened: dict[str, list[float]] = {}
    for reading in ready:
        opened = journal.parse_time(reading.generated)
        if opened is None:
            continue
        closed = opened + dt.timedelta(days=days)
        for name, prediction in reading.horizons.get(str(days), {}).items():
            if name not in declared:
                continue
            predicted.setdefault(name, []).append(float(prediction['occasions']))
            done = times.get(name, [])
            happened.setdefault(name, []).append(float(bisect_left(done, closed) - bisect_left(done, opened)))
    return sorted(
        (Verdict(name, statistics.mean(values), statistics.mean(happened[name]), len(values)) for name, values in predicted.items()),
        key=lambda verdict: -abs(verdict.error),
    )


def source_summary(reading: Reading) -> str:
    """How much of the forecast rests on measurement rather than on an estimate."""
    tally: dict[str, int] = {}
    for value in reading.durations.values():
        tally[value['source']] = tally.get(value['source'], 0) + 1
    parts = [f'{count} {source}' for source, count in sorted(tally.items(), key=lambda row: -row[1])]
    return ' · '.join(parts)


def goal_met(prediction: dict) -> float | None:
    """How much of its goal a pursuit's horizon reaches, as a percentage.

    Read in the goal's own unit: minutes for a pursuit declaring weekly minutes,
    occasions for one declaring a cadence. A reading taken before goals were
    recorded has nothing to compare against and answers None.
    """
    asked = prediction.get('asked')
    if not asked:
        return None
    did = prediction['minutes'] if prediction.get('unit') == 'minutes' else prediction['occasions']
    return did / asked * 100


def reading_rows(reading: Reading) -> list[dict]:
    """Each pursuit's row of `doit forecast show`, doing most over the month first, each cell as it prints.

    `goal` is None for a reading taken before goals were recorded. A row whose
    month reaches under 90% of its goal is `short_of_goal`.
    """
    month = reading.horizons.get('30', {})
    week = reading.horizons.get('7', {})
    rows = []
    for name in sorted(month, key=lambda row: -month[row]['occasions']):
        met = goal_met(month[name])
        estimate = reading.durations.get(name, {})
        rows.append(
            {
                'name': name,
                'week': f'{week.get(name, {}).get("occasions", 0):.1f}',
                'month': f'{month[name]["occasions"]:.1f}',
                'hours': f'{month[name]["minutes"] / 60:.1f}',
                'goal': reading.goals.get(name),
                'of_goal': '—' if met is None else f'{met:.0f}%',
                'short_of_goal': met is not None and met < 90,
                'estimate': f'{int(estimate.get("minutes", 0))}m {estimate.get("source", "")}',
            }
        )
    return rows


def answered(reading: Reading) -> dict:
    """A reading as the service answers it: as stored, with the rows its screen prints and what its estimates rest on."""
    return {**dc.asdict(reading), 'rows': reading_rows(reading), 'estimates': source_summary(reading)}


def summarized(reading: Reading) -> dict:
    """The part of `answered` that one line of `doit forecast list` prints, with none of what was predicted."""
    return {
        'generated': reading.generated,
        'machine': reading.machine,
        'budget_minutes': reading.budget_minutes,
        'estimates': source_summary(reading),
    }


def trend_rows(verdicts: list[Verdict]) -> list[dict]:
    """Each verdict's row of `doit forecast trend`, each cell as it prints.

    A row whose prediction missed by a whole occasion or more is `missed`.
    """
    return [
        {
            'pursuit': verdict.pursuit,
            'said': f'{verdict.predicted:.1f}',
            'did': f'{verdict.actual:.1f}',
            'error': f'{verdict.error:+.1f}',
            'missed': abs(verdict.error) >= 1,
        }
        for verdict in verdicts
    ]
