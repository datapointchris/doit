"""The fit prices every row of the week in hours against the tracked week, and the forecast takes its day from it."""

import datetime as dt
import json
from collections.abc import Mapping
from pathlib import Path

import httpx2
from jsonschema import Draft7Validator
from stand_ins import client_for
from stand_ins import served
from stand_ins import stand_in
from test_goals import Clock
from test_goals import local

SCHEMAS = Path(__file__).resolve().parents[2] / 'schemas'
FIT_SCHEMA = json.loads((SCHEMAS / 'week-fit.schema.json').read_text())
WEEK_SCHEMA = json.loads((SCHEMAS / 'week.schema.json').read_text())
TRACKED_WEEK_SCHEMA = json.loads((SCHEMAS / 'tracked-week.schema.json').read_text())

# The pursuits of 2026-12-26 that no goal covered, with each counted one's measured sitting.
PITCH_PURSUITS: dict[str, tuple[Mapping[str, object], int | None]] = {
    'read': ({'description': 'Read', 'weekly_minutes': 480}, None),
    'study': ({'description': 'Study', 'weekly_minutes': 480}, None),
    'learn-the-fleet': ({'description': 'Learn the fleet', 'weekly_minutes': 310}, None),
    'tasks': ({'description': 'Tasks', 'cadence': '1d'}, 15),
    'exercise': ({'description': 'Exercise', 'cadence': '3d'}, 41),
    'journal': ({'description': 'Journal', 'cadence': '2d'}, 17),
    'art': ({'description': 'Art', 'cadence': '7d'}, 48),
    'project': ({'description': 'Project', 'cadence': '7d'}, None),
    'chore': ({'description': 'Chore', 'cadence': '7d'}, 36),
    'socialize': ({'description': 'Socialize', 'cadence': '14d'}, 24),
}
# The hours with Claude of the four whole weeks before the week of Mon 21 Dec.
FLEET_WEEKS = {'2026-11-23': 87, '2026-11-30': 47, '2026-12-07': 52, '2026-12-14': 44}
NINE_HABITS = [{'id': index, 'name': f'habit {index}', 'is_current': True, 'minutes': None} for index in range(1, 10)]


# A build on Sat 26 Dec 2026 at 18:00 in the machine's zone, after the four weeks a read on that day asks for.
# The tests read at 20:00 in that zone, so the build sits two hours behind the read wherever they run.
BUILT_MS = int(local('2026-12-26', 18).timestamp() * 1000)
# A build on Tue 01 Dec 2026 at 12:00 UTC, which a read on 26 Dec finds stale: three of its weeks had not ended.
STALE_BUILT_MS = 1796126400000


def hours_by_day(weeks: Mapping[str, float], built_ms: int = BUILT_MS) -> list[str]:
    """ClickHouse's rows for ``weeks``: six days of 6 hours, and the rest of each week on its Monday."""
    lines = []
    for monday, hours in weeks.items():
        start = dt.date.fromisoformat(monday)
        for offset in range(7):
            mean = hours - 36 if offset == 0 else 6.0
            lines.append(
                json.dumps({'day': (start + dt.timedelta(days=offset)).isoformat(), 'mean_hours': mean, 'as_of_ms': str(built_ms)})
            )
    return lines


def warehouse(weeks: Mapping[str, float], asked: list[dict] | None = None, built_ms: int = BUILT_MS) -> httpx2.Client:
    def answer(request: httpx2.Request) -> httpx2.Response:
        if asked is not None:
            asked.append(dict(request.url.params))
        return httpx2.Response(200, text='\n'.join(hours_by_day(weeks, built_ms)) + '\n')

    return served({'/': answer})


def life(habits: list[dict], books: list[dict] | None = None):
    return stand_in('life', {'/habits': lambda request: habits, '/books': lambda request: books or []})


def log(client, pursuit: str, minutes: int | None, at: dt.datetime) -> None:
    answer = client.post('/api/v1/journal/done', json={'pursuit': pursuit, 'duration_minutes': minutes, 'occurred_at': at.isoformat()})
    assert answer.status_code == 201, answer.text


def registered(client, pursuits: Mapping[str, tuple[Mapping[str, object], int | None]]) -> None:
    """Each pursuit in the register, a counted one with three November sittings logged before it was paced.

    A paced counted pursuit's log carries no minutes, so a measured sitting comes from the logs it kept before.
    """
    for name, (settings, sitting) in pursuits.items():
        if sitting is None:
            client.post('/api/v1/pursuits', json={'name': name, 'settings': settings}).raise_for_status()
            continue
        client.post('/api/v1/pursuits', json={'name': name, 'settings': {'description': settings['description']}}).raise_for_status()
        for day in ('2026-11-16', '2026-11-17', '2026-11-18'):
            log(client, name, sitting, local(day, 9))
        version = by_name(client.get('/api/v1/pursuits').json()['records'])[name]['version']
        client.put(f'/api/v1/pursuits/{name}', json={'settings': settings, 'version': version}).raise_for_status()


def set_week(client, **week) -> dict:
    held = client.get('/api/v1/tracked-week').json()
    body = {'hours': None, 'taken': {}, 'habits_inside': {}, 'budget_minutes': None, **week, 'version': held['version']}
    answer = client.put('/api/v1/tracked-week', json=body)
    assert answer.status_code == 200, answer.text
    return answer.json()['tracked_week']


def set_goal(client, name: str, **settings) -> None:
    answer = client.put(f'/api/v1/goals/{name}', json={'settings': {'statement': name, 'period': '1w', **settings}, 'version': ''})
    assert answer.status_code == 200, answer.text


def by_name(rows: list[dict]) -> dict[str, dict]:
    return {row['name']: row for row in rows}


def test_the_fit_and_week_reproduce_the_pitch_from_invented_records(store):
    """On records shaped like 2026-12-26's, the fit prints 95.4 of 84, 11.4 over, and the week each goal's period.

    A books goal reads in read's minutes with the count beside it, a monthly goal shows its month, and an amount
    given with --amount prices the change and writes nothing.
    """
    asked: list[dict] = []
    clock = Clock(local('2026-12-26', 20))
    client = client_for(store, apps={'life': life(NINE_HABITS)}, clock=clock, clickhouse=warehouse(FLEET_WEEKS, asked))
    registered(client, PITCH_PURSUITS)
    set_week(client, hours=84, taken={'job': 10})

    found = client.get('/api/v1/fit').json()
    Draft7Validator(FIT_SCHEMA).validate(found)
    groups = by_name([{**group, 'name': group['group']} for group in found['groups']])
    rows = by_name(found['rows'])
    pursuit_rows = [(row['name'], row['hours_text']) for row in found['rows'] if row['kind'] == 'pursuit']

    assert found['summary_text'] == 'priced rows ask 95.4h of 84h: 11.4h over, with 9 rows unpriced'
    assert (found['week_text'], found['hours_outside_pursuits'], found['failed_sources']) == ('week of Mon 21 Dec', 67.5, [])
    assert asked[-1] == {'param_since': '2026-11-23', 'param_until': '2026-12-21'}
    assert (rows['fleet, hours with Claude']['hours'], rows['fleet, hours with Claude']['basis']) == (
        57.5,
        'measured mean_hours, 4 whole weeks (44 to 87)',
    )
    assert (rows['job']['hours_text'], rows['job']['basis']) == ('10.0h', 'declared')
    assert (groups['taken']['hours_text'], groups['taken']['running_text']) == ('67.5h', 'running 67.5 of 84')
    assert pursuit_rows == [
        ('read', '8.0h'),
        ('study', '8.0h'),
        ('learn-the-fleet', '5.2h'),
        ('tasks', '1.8h'),
        ('exercise', '1.6h'),
        ('journal', '1.0h'),
        ('art', '0.8h'),
        ('project', '0.8h'),
        ('chore', '0.6h'),
        ('socialize', '0.2h'),
    ]
    assert (groups['pursuit']['hours_text'], groups['pursuit']['running_text']) == ('27.9h', 'running 95.4 of 84')
    assert (groups['habit']['hours_text'], groups['habit']['note']) == ('—', '9 current, none with a length yet')
    assert 'goal' not in groups

    set_goal(client, 'read-the-shelf', measure='life.books_finished', amount=1, minutes_per_unit=476, rate_basis='assumed', pursuit='read')
    set_goal(client, 'study-weekly', measure='pursuit', measure_of='study', amount=480)
    set_goal(client, 'chore-four', measure='pursuit', measure_of='chore', amount=4)
    set_goal(client, 'exercise-twice', measure='pursuit', measure_of='exercise', amount=2)
    set_goal(client, 'art-monthly', measure='pursuit', measure_of='art', period='1mo', amount=4)
    log(client, 'read', 30, local('2026-12-25', 19))
    log(client, 'read', 30, local('2026-12-26', 10))
    log(client, 'chore', None, local('2026-12-26', 11))
    log(client, 'chore', None, local('2026-12-26', 12))
    log(client, 'art', None, local('2026-12-02', 12))

    week = client.get('/api/v1/week').json()
    Draft7Validator(WEEK_SCHEMA).validate(week)
    shown = {row['goal']: (row['name'], row['done_text'], row['left_text'], row['count_text'], row['period_text']) for row in week['goals']}
    proposed = client.get('/api/v1/fit', params={'amount': ['study-weekly=240']}).json()
    with_goals = client.get('/api/v1/fit').json()

    assert (week['week_text'], week['read_text']) == ('week of Mon 21 Dec', 'read Sat 26 Dec evening')
    assert shown == {
        'read-the-shelf': ('read', '1h 00m of 7h 56m', '6h 56m left', '0 of 1 book', None),
        'study-weekly': ('study', '0h 00m of 8h', '8h 00m left', None, None),
        'chore-four': ('chore', '2 of 4', '2 left', None, None),
        'exercise-twice': ('exercise', '0 of 2', '2 left', None, None),
        'art-monthly': ('art', '1 of 4', '3 left', None, 'month of Dec 2026'),
    }
    assert by_name(week['goals'])['read']['days_done'] == ['2026-12-25', '2026-12-26']
    assert week['no_goals_text'] is None
    assert [row['name'] for row in week['pursuits']] == ['learn-the-fleet', 'tasks', 'journal', 'project', 'socialize']
    assert by_name(with_goals['rows'])['study-weekly']['basis'] == '8h a week, paces study'
    assert round(with_goals['priced_hours'] - proposed['priced_hours'], 6) == 4.0
    assert proposed['proposed_text'] == 'priced with study-weekly at 240, as proposed; nothing is written'
    assert by_name(proposed['rows'])['study-weekly']['proposed'] is True
    assert client.get('/api/v1/goals/study-weekly').json()['goal']['settings']['amount'] == 480


def test_the_fit_names_each_unpriced_row_and_shows_a_failed_warehouse_read_as_failed(store, caplog):
    """A warehouse last built before its weeks ended shows the fleet row failed with no figure, and the day reads budget_minutes.

    A books goal with no minutes a book is unpriced and leaves read at its own pace, a taken row named work holds
    the work pursuit, and a habit counted inside a pursuit the register no longer holds counts on its own row.
    """
    habits = [
        {'id': 3, 'name': 'stretch', 'is_current': True, 'minutes': 10},
        {'id': 7, 'name': 'pushups', 'is_current': True, 'minutes': 5},
        {'id': 8, 'name': 'floss', 'is_current': True, 'minutes': None},
        {'id': 9, 'name': 'old', 'is_current': False, 'minutes': 30},
    ]
    clock = Clock(local('2026-12-26', 20))
    client = client_for(store, apps={'life': life(habits)}, clock=clock, clickhouse=warehouse({'2026-11-23': 84}, built_ms=STALE_BUILT_MS))
    registered(
        client,
        {
            'read': PITCH_PURSUITS['read'],
            'work': ({'description': 'Work', 'weekly_minutes': 600}, None),
            'exercise': PITCH_PURSUITS['exercise'],
            'tasks': PITCH_PURSUITS['tasks'],
        },
    )
    set_week(client, hours=84, taken={'work': 10}, habits_inside={'3': 'exercise', '7': 'tasks'}, budget_minutes=90)
    version = by_name(client.get('/api/v1/pursuits').json()['records'])['tasks']['version']
    client.delete('/api/v1/pursuits/tasks', params={'version': version}).raise_for_status()
    set_goal(client, 'read-the-shelf', measure='life.books_finished', amount=1, pursuit='read')

    found = client.get('/api/v1/fit').json()
    Draft7Validator(FIT_SCHEMA).validate(found)
    rows = by_name(found['rows'])
    tracked = client.get('/api/v1/tracked-week').json()
    reading = client.post('/api/v1/forecasts', json={}).json()

    fleet = rows['fleet, hours with Claude']
    assert (fleet['hours'], fleet['hours_text'], fleet['source']) == (None, '—', 'clickhouse')
    assert fleet['failed'] == (
        'gold.hours_with_claude_by_day was last built Tue 01 Dec 07:00 EST, before its weeks ended on Mon 21 Dec, so they would read short'
    )
    assert (rows['work']['kind'], rows['work']['basis'], rows['work']['pursuit']) == (
        'taken',
        "declared, in place of work's own pace",
        'work',
    )
    assert [row['name'] for row in found['rows'] if row['kind'] == 'pursuit'] == ['read', 'exercise']
    assert (rows['read-the-shelf']['hours'], rows['read-the-shelf']['unpriced']) == (
        None,
        'no minutes a book are set, so read keeps its own pace',
    )
    assert (rows['stretch']['hours'], rows['stretch']['basis'], rows['stretch']['pursuit']) == (None, 'counted inside exercise', 'exercise')
    assert (rows['pushups']['hours_text'], rows['pushups']['basis']) == ('0.6h', '5m a day, from life')
    assert rows['floss']['unpriced'] == 'life holds no minutes for it yet'
    assert 'old' not in rows
    assert (found['failed_sources'], found['forecast_day_minutes'], found['unpriced_rows']) == (['clickhouse'], None, 2)
    assert found['summary_text'] == 'priced rows ask 20.2h of 84h: 63.8h free, with 2 rows unpriced and the clickhouse read failed'
    Draft7Validator(TRACKED_WEEK_SCHEMA).validate(tracked)
    assert (tracked['forecast_day_minutes'], tracked['forecast_day_source'], tracked['forecast_day_failed']) == (
        90,
        'budget_minutes',
        ['clickhouse'],
    )
    assert tracked['forecast_day_text'] == 'the budget the tracked week states, as the clickhouse read the fit needs failed'
    assert (reading['budget_minutes'], reading['day_source'], reading['day_failed']) == (90, 'budget_minutes', ['clickhouse'])
    assert any(record.getMessage() == 'source_failed' and record.source == 'fit-hours-with-claude' for record in caplog.records)


def test_the_forecast_takes_its_day_from_the_fit(store):
    """The day is the week less the rows naming no pursuit, so a week holding read exactly forecasts read, and an asked budget wins."""
    clock = Clock(local('2026-12-26', 20))
    client = client_for(store, apps={'life': life([])}, clock=clock, clickhouse=warehouse(FLEET_WEEKS))
    registered(client, {'read': PITCH_PURSUITS['read']})

    spare = set_week(client, hours=84, taken={'job': 10}, budget_minutes=90)
    exact = set_week(client, hours=75.5, taken={'job': 10}, budget_minutes=90)
    held = client.post('/api/v1/forecasts', json={}).json()
    full = set_week(client, hours=67.5, taken={'job': 10}, budget_minutes=90)
    nothing_left = client.post('/api/v1/forecasts', json={}).json()
    asked = client.post('/api/v1/forecasts', json={'budget_minutes': 45}).json()

    # 84 hours less 57.5 of the fleet and 10 of the job leave 16.5 for read, which is 141.4 minutes a day.
    assert (spare['forecast_day_minutes'], spare['forecast_day_source']) == (141, 'fit')
    assert spare['forecast_day_text'] == '84h less the 67.5h that rows naming no pursuit ask, over 7 days'
    # 75.5 hours hold the fleet, the job and read's 8 exactly, so the walk has read's 8 hours to spend on it.
    assert (exact['forecast_day_minutes'], held['budget_minutes'], held['day_source']) == (69, 69, 'fit')
    assert held['horizons']['7']['read']['minutes'] > 0
    zero = 'the rows naming no pursuit ask 67.5h of 67.5h, so no time is left for the pursuits'
    assert (full['forecast_day_minutes'], full['forecast_day_text']) == (0, zero)
    assert (nothing_left['budget_minutes'], nothing_left['day_text']) == (0, zero)
    assert (asked['budget_minutes'], asked['day_source']) == (45, 'asked')


def test_a_goal_on_hours_in_repos_reads_its_week_and_sits_inside_the_fleet_row(store):
    """A goal on budget and investor reads their typed-session hours each week, and the fit lists it inside the fleet row.

    It adds nothing to the priced hours. A build the warehouse stopped making reads as failed, never as fewer hours.
    """
    asked: list[dict] = []
    built = {'ms': BUILT_MS}

    def answer(request: httpx2.Request) -> httpx2.Response:
        if b'hours_with_claude_by_day_and_repo' not in request.content:
            return httpx2.Response(200, text='\n'.join(hours_by_day(FLEET_WEEKS)) + '\n')
        asked.append(dict(request.url.params))
        days = [['2026-12-21', 1.5], ['2026-12-21', 0.5], ['2026-12-23', 2.0]]
        return httpx2.Response(200, text=json.dumps({'table_rows': 40, 'as_of_ms': str(built['ms']), 'days': days}) + '\n')

    client = client_for(store, apps={'life': life([])}, clock=Clock(local('2026-12-26', 20)), clickhouse=served({'/': answer}))
    set_week(client, hours=84)
    measure = 'warehouse.hours_with_claude_in_repos'
    set_goal(client, 'budget-and-investor-design', measure=measure, measure_of='budget, investor', amount=6)

    found = client.get('/api/v1/fit').json()
    week = client.get('/api/v1/week').json()
    built['ms'] = STALE_BUILT_MS
    stale = client.get('/api/v1/week').json()['goals'][0]

    Draft7Validator(FIT_SCHEMA).validate(found)
    Draft7Validator(WEEK_SCHEMA).validate(week)
    row = by_name(found['rows'])['budget-and-investor-design']
    assert (row['kind'], row['group'], row['hours'], row['basis']) == (
        'inside fleet',
        'taken',
        None,
        '6 hours a week, as typed-session hours in budget and investor, from the warehouse, counted inside the fleet row',
    )
    assert found['summary_text'] == 'priced rows ask 57.5h of 84h: 26.5h free'
    (goal,) = week['goals']
    assert (goal['done'], goal['done_text'], goal['failed']) == (4.0, '4 of 6 hours', None)
    assert asked[0] == {'param_repos': "['budget','investor']", 'param_since': '2026-12-21', 'param_until': '2026-12-28'}
    assert (stale['done'], 'was last built Tue 01 Dec' in str(stale['failed'])) == (None, True)
