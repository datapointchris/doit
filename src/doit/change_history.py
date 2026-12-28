"""How the goals, the pursuits, the tracked week and the scenarios moved, each change named as a person knows it.

`GET /api/v1/history` answers these rows, and the page's history tab draws them.
Each row names a goal, a pursuit or a scenario by its name, or the tracked week,
and never a table or a key. A goal's own changes and its periods' arrive already
worded, as `doit goals history` prints them.
"""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Callable
from collections.abc import Iterable
from collections.abc import Mapping
from typing import Any

from . import goals

GOAL = 'goal'
PURSUIT = 'pursuit'
TRACKED_WEEK = 'tracked week'
SCENARIO = 'scenario'

# A setting's text longer than this reads as changed, rather than quoted whole.
LONGEST_QUOTED = 40


def row(at: str, kind: str, name: str | None, change: str, by: str | None) -> dict:
    return {'at': at, 'kind': kind, 'name': name, 'change': change, 'by': by}


def shown(key: str, value: Any) -> str:
    """One setting's value as a change shows it: `—` for none, minutes as `8h`, a number without a trailing `.0`."""
    if value is None:
        return '—'
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, int | float):
        return goals.amount_text(value, 'minutes') if key == 'weekly_minutes' else f'{value:g}'
    return str(value)


def quotable(value: Any) -> bool:
    return value is None or isinstance(value, bool | int | float) or (isinstance(value, str) and len(value) <= LONGEST_QUOTED)


def moved(before: Mapping[str, Any], after: Mapping[str, Any]) -> list[str]:
    """Each setting that moved, in the order the later version holds them, then each it dropped."""
    keys = [*after, *(key for key in before if key not in after)]
    said = []
    for key in keys:
        old, new = before.get(key), after.get(key)
        if old == new:
            continue
        said.append(f'{key} {shown(key, old)} → {shown(key, new)}' if quotable(old) and quotable(new) else f'{key} changed')
    return said


def pace_of(settings: Mapping[str, Any]) -> str | None:
    if settings.get('weekly_minutes') is not None:
        return f'{goals.amount_text(settings["weekly_minutes"], "minutes")} a week'
    if settings.get('cadence') is not None:
        return f'every {settings["cadence"]}'
    return None


def pursuit_changes(versions: Iterable[Mapping[str, Any]]) -> list[dict]:
    """Each pursuit added, each setting a later version moved, and each removal, from the pursuits' versions oldest first."""
    changes = []
    last: dict[str, Mapping[str, Any]] = {}
    for version in versions:
        name = version['name']
        settings = json.loads(version['settings'])
        before = last.get(name)
        # An update closes a version where the next begins, and a delete leaves a gap before the name is added again.
        if before is not None and before['valid_to'] != version['valid_from']:
            changes.append(row(before['valid_to'], PURSUIT, name, 'removed', None))
            before = None
        if before is None:
            pace = pace_of(settings)
            change = f'added: {pace}' if pace else 'added'
        else:
            change = '; '.join(moved(json.loads(before['settings']), settings)) or 'set again'
        changes.append(row(version['valid_from'], PURSUIT, name, change, version['edited_by']))
        last[name] = version
    # A removed pursuit's last version closed with nothing current after it. The removal keeps no login.
    changes += [
        row(version['valid_to'], PURSUIT, name, 'removed', None) for name, version in last.items() if version['valid_to'] is not None
    ]
    return changes


def week_values(version: Mapping[str, Any]) -> dict[str, Any]:
    """The tracked week's values by the words a change names them in: `hours`, `taken job`, `habit 7 inside`."""
    taken = json.loads(version['taken']) if isinstance(version['taken'], str) else version['taken']
    inside = json.loads(version['habits_inside']) if isinstance(version['habits_inside'], str) else version['habits_inside']
    return {
        'hours': version['hours'],
        **{f'taken {name}': hours for name, hours in taken.items()},
        **{f'habit {habit} inside': pursuit for habit, pursuit in inside.items()},
        'budget_minutes': version['budget_minutes'],
    }


def tracked_week_changes(versions: Iterable[Mapping[str, Any]]) -> list[dict]:
    """The tracked week's first set, naming what it states, and each value a later set moved."""
    changes = []
    before: dict[str, Any] | None = None
    for version in versions:
        values = week_values(version)
        if before is None:
            stated = [f'{key} {shown(key, value)}' for key, value in values.items() if value is not None]
            change = ', '.join(stated) or 'set, stating nothing'
        else:
            change = '; '.join(moved(before, values)) or 'set again'
        changes.append(row(version['valid_from'], TRACKED_WEEK, None, change, version['edited_by']))
        before = values
    return changes


def scenario_changes(versions: Iterable[Mapping[str, Any]]) -> list[dict]:
    """Each save and delete of a scenario, from the scenarios' versions oldest first.

    A save is named by its place among the scenario's versions, deletes counted,
    as the scenarios tab numbers its saved versions.
    """
    changes = []
    counted: dict[str, int] = {}
    for version in versions:
        name = version['name']
        counted[name] = counted.get(name, 0) + 1
        change = 'deleted' if version['deleted_at'] is not None else f'version {counted[name]} saved'
        changes.append(row(version['valid_from'], SCENARIO, name, change, version['edited_by']))
    return changes


def instant_of(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text.replace('Z', '+00:00'))


def pacing_changes(
    stretches: Iterable[goals.Stretch],
    goal_versions: Iterable[Mapping[str, Any]],
    now: dt.datetime,
    stamp: Callable[[dt.datetime], str],
) -> list[dict]:
    """Each start and stop of a stretch `goals.stretches` read, up to ``now``, named on the pursuit it paced.

    A row takes the login of the goal's version that began or stopped the
    stretch. A stop that no version made is the goal's last day passing, which
    no login made. ``stamp`` writes an instant as the store writes one.
    """
    held: dict[str, list[tuple[dt.datetime, Mapping[str, Any]]]] = {}
    for version in goal_versions:
        held.setdefault(version['name'], []).append((instant_of(version['valid_from']), version))
    changes = []
    for stretch in stretches:
        name = stretch.goal.name
        versions = sorted(held.get(name, []), key=lambda found: found[0])
        if stretch.start <= now:
            # A goal's first stretch starts on its first period's first day, which may come before the version was set.
            began = [version for set_at, version in versions if set_at <= stretch.start] or [version for _, version in versions[:1]]
            by = began[-1]['set_by'] if began else None
            changes.append(row(stamp(stretch.start), PURSUIT, stretch.pursuit, f'paced by goal {name}', by))
        if stretch.stop is None or stretch.stop > now:
            continue
        stopper = next((version for set_at, version in versions if set_at == stretch.stop), None)
        if stopper is None:
            change, by = f'no longer paced by goal {name}, whose last day passed', None
        elif stopper['ended_at'] is not None:
            change, by = f'no longer paced by goal {name}, which ended', stopper['set_by']
        else:
            change, by = f'no longer paced by goal {name}', stopper['set_by']
        changes.append(row(stamp(stretch.stop), PURSUIT, stretch.pursuit, change, by))
    return changes


def changes(
    goal_changes: Iterable[Mapping[str, Any]],
    pacing: Iterable[dict],
    pursuit_versions: Iterable[Mapping[str, Any]],
    week_versions: Iterable[Mapping[str, Any]],
    scenario_versions: Iterable[Mapping[str, Any]],
) -> list[dict]:
    """Every change to the goals and their periods, the pursuits, the tracked week and the scenarios, oldest first.

    ``goal_changes`` are the goals' and periods' changes as `doit goals history`
    words them, each with its `at`, `goal`, `change` and `by`. ``pacing`` is
    what `pacing_changes` answers.
    """
    joined = [row(change['at'], GOAL, change['goal'], change['change'], change['by']) for change in goal_changes]
    joined += pacing
    joined += pursuit_changes(pursuit_versions)
    joined += tracked_week_changes(week_versions)
    joined += scenario_changes(scenario_versions)
    order = {GOAL: 0, PURSUIT: 1, TRACKED_WEEK: 2, SCENARIO: 3}
    return sorted(joined, key=lambda change: (change['at'], order[change['kind']], change['name'] or ''))
