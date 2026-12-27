"""The tracked week: every hour a week the person tracks, the hours that carry no goal, and each habit a pursuit already counts.

One record holds it, and `doit tracked-week set` writes it. The forecast takes
its day from `budget_minutes`, through :func:`doit.forecast.day_minutes`.

`taken` names hours a week spent on something no goal paces, such as a job, by
a name of the person's own. `habits_inside` names each life habit, by its id,
whose time a pursuit's own logs already hold, so the habit is not counted
twice beside the pursuit.

Nothing here reads a store or a clock. The service hands each function what it read.
"""

import math
from collections.abc import Collection
from collections.abc import Mapping
from dataclasses import dataclass
from dataclasses import field
from typing import Any

# The shape of `GET /tracked-week`, which schemas/tracked-week.schema.json describes.
SCHEMA_VERSION = 1

SET_USAGE = (
    'doit tracked-week set [--hours <hours>] [--taken <name>=<hours>]... '
    '[--habit-inside <habit id>=<pursuit>]... [--budget-minutes <minutes>]'
)

HOURS_IN_A_WEEK = 168
MINUTES_IN_A_DAY = 1440


@dataclass(frozen=True)
class TrackedWeek:
    """The tracked week as the store keeps it. Each field left out states nothing."""

    hours: float | None = None
    taken: dict[str, float] = field(default_factory=dict)
    habits_inside: dict[str, str] = field(default_factory=dict)
    budget_minutes: int | None = None


def checked(asked: Mapping[str, Any], pursuits: Collection[str]) -> TrackedWeek:
    """The tracked week that ``asked`` states, refused with a ValueError naming the first fault.

    A habit is counted inside a pursuit that ``pursuits`` names, so a name no
    pursuit carries is refused rather than kept for a pursuit that never logs.
    """
    hours = asked.get('hours')
    if hours is not None:
        hours = checked_hours(hours, 'hours')
    taken = {}
    for name, value in (asked.get('taken') or {}).items():
        named = str(name).strip()
        if not named:
            raise ValueError('taken: a row has no name; give each as <name>=<hours>, such as job=10')
        taken[named] = checked_hours(value, f'taken {named}')
    habits_inside = {}
    for habit, pursuit in (asked.get('habits_inside') or {}).items():
        if not str(habit).isdigit():
            raise ValueError(f'habits_inside {habit}: a habit is named by its id in life, a whole number such as 7')
        if pursuit not in pursuits:
            raise ValueError(
                f'habits_inside {habit}={pursuit}: not a pursuit in the register; `doit pursuits list` names them, '
                f'and `--habit-inside {habit}=` counts the habit on its own again'
            )
        habits_inside[str(int(habit))] = str(pursuit)
    budget = asked.get('budget_minutes')
    if budget is not None and (not isinstance(budget, int) or isinstance(budget, bool) or not 0 < budget <= MINUTES_IN_A_DAY):
        raise ValueError(
            f'budget_minutes={budget}: the minutes a day the forecast takes as free, a whole number from 1 to {MINUTES_IN_A_DAY}'
        )
    return TrackedWeek(hours=hours, taken=taken, habits_inside=habits_inside, budget_minutes=budget)


def checked_hours(value: object, name: str) -> float:
    """Hours a week, refused where they are not a number above 0 that a week can hold."""
    if not isinstance(value, int | float) or isinstance(value, bool) or not math.isfinite(value) or not 0 < value <= HOURS_IN_A_WEEK:
        raise ValueError(f'{name}={value}: hours a week, a number above 0 and at most {HOURS_IN_A_WEEK}')
    return float(value)


def week_of(row: Mapping[str, Any] | None) -> TrackedWeek | None:
    """The tracked week a stored row holds, or None where none was ever set."""
    if row is None:
        return None
    return TrackedWeek(
        hours=row['hours'],
        taken={str(name): float(hours) for name, hours in row['taken'].items()},
        habits_inside={str(habit): str(pursuit) for habit, pursuit in row['habits_inside'].items()},
        budget_minutes=row['budget_minutes'],
    )
