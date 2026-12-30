"""A goal's periods close as they end, read their done live until the review freezes it, and carry nothing on."""

import datetime as dt
import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx2
import pytest
from jsonschema import Draft7Validator
from life_books import owned_books
from stand_ins import client_for
from stand_ins import stand_in

EST = dt.timezone(dt.timedelta(hours=-5))
READ = {'description': 'Read', 'weekly_minutes': 480}
PAINT = {'description': 'Paint', 'cadence': '7d'}
READ_EIGHT_HOURS = {'statement': 'Read eight hours a week', 'measure': 'pursuit', 'measure_of': 'read', 'period': '1w', 'amount': 480}


class Clock:
    """A clock a test moves, a millisecond on at each read, so no two writes share a moment."""

    def __init__(self, at: dt.datetime) -> None:
        self.at = at

    def __call__(self) -> dt.datetime:
        self.at += dt.timedelta(milliseconds=1)
        return self.at


def on(day: str, hour: int = 10) -> dt.datetime:
    return dt.datetime.combine(dt.date.fromisoformat(day), dt.time(hour), EST)


def logged(client, minutes: int, at: dt.datetime) -> None:
    answer = client.post('/api/v1/journal/done', json={'pursuit': 'read', 'duration_minutes': minutes, 'occurred_at': at.isoformat()})
    assert answer.status_code == 201, answer.text


def periods_held(store) -> list[tuple]:
    return [(row['goal'], row['starts_on'], row['review'], row['done']) for row in store.goal_periods()]


def test_a_period_closes_and_counts_a_late_mark_until_its_review(store):
    """On records shaped like the week of 2026-12-07, eight hours a week of read reads an hour done by Saturday evening."""
    clock = Clock(on('2026-12-12', 20))
    client = client_for(store, clock=clock)
    client.post('/api/v1/pursuits', json={'name': 'read', 'settings': READ})
    logged(client, 30, on('2026-12-11', 19))
    logged(client, 30, on('2026-12-12', 19))
    set_once = client.put('/api/v1/goals/read-weekly', json={'settings': READ_EIGHT_HOURS, 'version': ''})
    shown = client.get('/api/v1/goals/read-weekly').json()

    clock.at = on('2026-12-14', 9)
    start = threading.Barrier(2)

    def read_goals(_) -> int:
        start.wait()
        return client.get('/api/v1/goals').status_code

    with ThreadPoolExecutor(2) as pool:
        both = list(pool.map(read_goals, range(2)))
    closed = periods_held(store)
    logged(client, 60, on('2026-12-13', 15))
    waiting = client.get('/api/v1/goals/periods').json()['periods']
    version = client.get('/api/v1/goals/read-weekly').json()['goal']['version']
    renewed = client.post('/api/v1/goals/read-weekly/periods/2026-12-07', json={'answer': 'renew', 'version': version})
    logged(client, 60, on('2026-12-13', 16))

    assert set_once.status_code == 200, set_once.text
    assert shown['goal']['current']['done_text'] == '1h 00m of 8h · 7h 00m left'
    assert both == [200, 200]
    assert closed == [('read-weekly', '2026-12-07', 'pending', None)]
    assert [(period['starts_on'], period['done_text']) for period in waiting] == [('2026-12-07', '2h 00m of 8h · 6h 00m short')]
    assert waiting[0]['choices_text'] == 'renew at 8h · change the amount · end the goal'
    assert renewed.status_code == 200, renewed.text
    assert periods_held(store) == [('read-weekly', '2026-12-07', 'renewed', 120.0)]
    assert client.get('/api/v1/goals/read-weekly').json()['goal']['current']['amount'] == 480


def test_a_review_is_answered_answered_again_and_left_unreviewed(store):
    """A recalculate divides what is left over the periods left, and an unanswered period turns once the next one closes.

    Once life drops the habit, the goal still ends, each period it leaves frozen with no done and the reason.
    """
    completions = [{'habit_id': 7, 'complete_date': day} for day in ('2026-12-08', '2026-12-10', '2026-12-15')]
    habits: dict[str, object] = {'/habits/7': {'id': 7, 'name': 'Stretch'}}
    life = stand_in(
        'life',
        {
            '/habits/completed': lambda request: completions,
            '/habits/7': lambda request: (
                habits.get('/habits/7') or httpx2.Response(404, json={'error': 'Not Found', 'message': 'no habit 7'})
            ),
        },
    )
    clock = Clock(on('2026-12-07'))
    client = client_for(store, {'life': life}, clock=clock)
    stretch = {'statement': 'Stretch twelve times by the new year', 'measure': 'life.habit_completions', 'measure_of': '7'}
    set_once = client.put(
        '/api/v1/goals/stretch', json={'settings': {**stretch, 'period': '1w', 'target': 12, 'ends_on': '2027-01-03'}, 'version': ''}
    )
    mistyped = client.put(
        '/api/v1/goals/typo', json={'settings': {**stretch, 'measure_of': '9', 'period': '1w', 'amount': 1}, 'version': ''}
    )

    clock.at = on('2026-12-14')
    waiting = client.get('/api/v1/goals/periods').json()['periods']
    version = client.get('/api/v1/goals/stretch').json()['goal']['version']
    recalculated = client.post('/api/v1/goals/stretch/periods/2026-12-07', json={'answer': 'recalculate', 'version': version})
    version = recalculated.json()['goal']['version']
    again = client.post('/api/v1/goals/stretch/periods/2026-12-07', json={'answer': 'recalculate', 'version': version})
    changed = client.post('/api/v1/goals/stretch/periods/2026-12-07', json={'answer': 'change', 'amount': 5, 'version': version})

    clock.at = on('2026-12-21')
    client.get('/api/v1/goals')
    clock.at = on('2026-12-28')
    client.get('/api/v1/goals')
    late = client.post('/api/v1/goals/stretch/periods/2026-12-14', json={'answer': 'renew', 'version': version})
    habits.clear()
    clock.at = on('2027-01-04')
    gone = client.get('/api/v1/goals/periods').json()['periods']
    counted = client.get('/api/v1/dashboard').json()['goal_periods_waiting']
    ended = client.post('/api/v1/goals/stretch/end', json={'reason': 'the habit left life', 'version': version})

    assert set_once.json()['goal']['settings']['amount'] == 3
    assert (mistyped.status_code, mistyped.json()['message']) == (422, 'measure_of=9: life holds no habit 9')
    assert [(period['starts_on'], period['done'], period['proposed_amount']) for period in waiting] == [
        ('2026-12-07', 2, pytest.approx(10 / 3))
    ]
    assert recalculated.status_code == 200, recalculated.text
    assert recalculated.json()['goal']['settings']['amount'] == pytest.approx(10 / 3)
    assert (again.status_code, again.json()['changed']) == (200, False)
    assert changed.status_code == 409
    assert 'recalculated' in changed.json()['message']
    assert late.status_code == 409
    unread = 'habit 7 is gone from life, so its completions cannot be counted'
    assert [(period['starts_on'], period['error']) for period in gone] == [('2026-12-28', unread)]
    assert counted == "waits for review · stretch's week of Mon 28 Dec  ·  doit goals periods list"
    assert ended.status_code == 200, ended.text
    assert [(*held, row['note']) for held, row in zip(periods_held(store), store.goal_periods(), strict=True)] == [
        ('stretch', '2026-12-07', 'recalculated', 2.0, None),
        ('stretch', '2026-12-14', 'renewed_unreviewed', 1.0, None),
        ('stretch', '2026-12-21', 'renewed_unreviewed', None, f'not counted: {unread}'),
        ('stretch', '2026-12-28', 'ended', None, f'not counted: {unread}'),
    ]


def test_a_pursuit_takes_one_goal_and_stays_while_the_goal_paces_it(store):
    """A second goal on a paced pursuit is refused, and so are a delete, a rename and a move off its unit, by a verb or in the text."""
    client = client_for(store, clock=Clock(on('2026-12-12', 20)))
    for name, settings in (('read', READ), ('paint', PAINT)):
        client.post('/api/v1/pursuits', json={'name': name, 'settings': settings})
    client.put('/api/v1/goals/read-weekly', json={'settings': READ_EIGHT_HOURS, 'version': ''})
    second = client.put('/api/v1/goals/read-more', json={'settings': READ_EIGHT_HOURS, 'version': ''})
    version = client.get('/api/v1/pursuits').json()['records'][0]['version']
    deleted = client.delete('/api/v1/pursuits/read', params={'version': version})
    untimed = client.put('/api/v1/pursuits/read', json={'settings': {'description': 'Read', 'cadence': '2d'}, 'version': version})
    edit = client.get('/api/v1/documents/pursuits').json()
    renamed = client.put(
        '/api/v1/documents/pursuits', json={'text': edit['text'].replace('  read:\n', '  reading:\n'), 'version': edit['version']}
    )
    reserved = client.put('/api/v1/goals/history', json={'settings': {**READ_EIGHT_HOURS, 'measure_of': 'paint'}, 'version': ''})

    assert (second.status_code, 'read-weekly' in second.json()['message']) == (409, True)
    assert (deleted.status_code, 'read by goal read-weekly' in deleted.json()['message']) == (422, True)
    assert (untimed.status_code, 'counted in minutes by goal read-weekly' in untimed.json()['message']) == (422, True)
    assert (renamed.status_code, 'read by goal read-weekly' in renamed.json()['message']) == (422, True)
    assert reserved.status_code == 422


def test_a_set_sent_again_answers_while_a_failed_evidence_read_leaves_the_count_unread(store):
    """A pursuit whose evidence app answers 503 reads as unread rather than none, and the same set sent two hours on answers."""
    life = stand_in('life', {'/paint/sessions': lambda request: httpx2.Response(503, json={'error': 'down', 'message': 'down'})})
    clock = Clock(on('2026-12-09'))
    client = client_for(store, {'life': life}, clock=clock)
    evidence = {'evidence': {'app': 'life', 'path': '/paint/sessions'}, 'evidence_items': 'sessions', 'evidence_time': 'painted_at'}
    client.post('/api/v1/pursuits', json={'name': 'paint', 'settings': {**PAINT, **evidence}})
    paint = {'statement': 'Paint once a week', 'measure': 'pursuit', 'measure_of': 'paint', 'period': '1w', 'amount': 1}
    first = client.put('/api/v1/goals/paint-weekly', json={'settings': paint, 'version': ''})
    clock.at += dt.timedelta(hours=2)
    pool = ThreadPoolExecutor(1)
    again = pool.submit(client.put, '/api/v1/goals/paint-weekly', json={'settings': paint, 'version': first.json()['goal']['version']})
    answered = again.result(timeout=20)
    pool.shutdown(wait=False)

    assert first.status_code == 200, first.text
    assert first.json()['goal']['current']['done'] is None
    assert first.json()['goal']['current']['error'].startswith('pursuit paint has evidence that failed to read')
    assert (answered.status_code, answered.json()['changed']) == (200, False)


def test_a_share_goal_reads_the_mean_of_each_habit_and_pursuit_goal_and_holds_at_any_span(store):
    """Teeth on 6 of 7 days, pills on 1, and 4h of an 8h read goal read 50 percent, the same a week as a year."""
    completions = [{'habit_id': 1, 'complete_date': f'2026-12-{day:02d}'} for day in range(7, 13)]
    completions.append({'habit_id': 2, 'complete_date': '2026-12-08'})
    current = [{'id': 1, 'name': 'Brush Teeth', 'is_current': True}, {'id': 2, 'name': 'Pills', 'is_current': True}]
    life = stand_in('life', {'/habits/completed': lambda request: completions, '/habits': lambda request: current})
    client = client_for(store, {'life': life}, clock=Clock(on('2026-12-12', 20)))
    client.post('/api/v1/pursuits', json={'name': 'read', 'settings': READ})
    logged(client, 240, on('2026-12-10', 19))
    client.put('/api/v1/goals/read-weekly', json={'settings': READ_EIGHT_HOURS, 'version': ''})
    half = {'statement': 'Do half of the dailies', 'measure': 'doit.share_done', 'period': '1w', 'amount': 50}

    set_once = client.put('/api/v1/goals/half', json={'settings': half, 'version': ''})
    shown = client.get('/api/v1/goals/half').json()
    long_run = next(row for row in client.get('/api/v1/goals').json()['long_run'] if row['goal'] == 'half')

    assert set_once.status_code == 200, set_once.text
    assert shown['goal']['current']['done'] == pytest.approx(50.0)
    in_force = next(row for row in shown['readings'] if row['in_force'])
    assert (in_force['per_year'], in_force['per_week']) == (50.0, 50.0)
    assert long_run['text'].endswith('percent a week on average, over 13 weeks')


def paces_of(client, pursuit: str) -> list[tuple[str, float]]:
    """Each pace record the journal holds for ``pursuit``, as when it took effect and the minutes or checkoff it asks."""
    held = client.get('/api/v1/journal', params={'pursuit': pursuit}).json()
    return [(local_text(record['occurred_at']), record['checkoff_size']) for record in held if record['event'] == 'pace']


def local(day: str, hour: int = 10) -> dt.datetime:
    """An hour of a day in the machine's zone, which a period's first instant is built in."""
    return dt.datetime.combine(dt.date.fromisoformat(day), dt.time(hour)).astimezone()


def local_text(stamp: str) -> str:
    return dt.datetime.fromisoformat(stamp).astimezone().isoformat()[:19]


def test_a_covered_pursuit_asks_its_period_and_returns_to_its_own_pace_after_the_goal_ends(store):
    """On records shaped like 2026-12-26, a goal of seven hours a week on read takes read off its own pace.

    Today prints read's period apart from the ask, the behind and the catch-up, and next orders it by its days behind
    even pace. A reset, a pause and a term are refused, and so is a goal over a running cycle. Once the goal ends,
    read asks its own pace again from the goal's end, at the pace edited while the goal ran. Its zero point moves to
    the end, so neither the goal's span nor the week read owed before the goal is billed.
    """
    clock = Clock(local('2026-12-21', 9))
    client = client_for(store, clock=clock)
    for name, settings in (('read', READ), ('write', {'description': 'Write', 'weekly_minutes': 120}), ('paint', PAINT)):
        client.post('/api/v1/pursuits', json={'name': name, 'settings': settings})
    client.get('/api/v1/today')
    seven_hours = {**READ_EIGHT_HOURS, 'statement': 'Read seven hours a week', 'amount': 420}
    client.put('/api/v1/goals/read-weekly', json={'settings': seven_hours, 'version': ''})
    clock.at = local('2026-12-26', 20)
    logged(client, 60, local('2026-12-21', 19))

    quota = client.get('/api/v1/today').json()['quota']
    due = next(lane for lane in client.get('/api/v1/today').json()['due'] if lane['name'] == 'pursuits')
    state = client.get('/api/v1/next').json()['state']
    listed = {row['name']: row for row in client.get('/api/v1/pursuits').json()['rows']}
    drift = {row['pursuit']: row for row in client.get('/api/v1/pursuits/drift', params={'since': '2026-12-21'}).json()['rows']}
    forecast = client.post('/api/v1/forecasts', json={'budget_minutes': 120}).json()
    skipped = client.post('/api/v1/journal/skip', json={'pursuit': 'read', 'for': '1d'}).json()
    client.post('/api/v1/journal/resume', json={'pursuit': 'read'})
    reset_read = client.post('/api/v1/journal/reset', json={'pursuits': ['read']})
    reset_all = client.post('/api/v1/journal/reset', json={}).json()
    version = client.get('/api/v1/pursuits').json()['records'][0]['version']
    paused = client.put('/api/v1/pursuits/read', json={'settings': {**READ, 'paused': True}, 'version': version})
    termed = client.put('/api/v1/pursuits/read', json={'settings': {**READ, 'until': '2027-01-31'}, 'version': version})
    client.post('/api/v1/cycles', json={'name': 'paint-week', 'settings': {'cadence': {'paint': '3d'}, 'until': '2027-01-10'}})
    paint_weekly = {'statement': 'Paint once a week', 'measure': 'pursuit', 'measure_of': 'paint', 'period': '1w', 'amount': 1}
    held_by_cycle = client.put('/api/v1/goals/paint-weekly', json={'settings': paint_weekly, 'version': ''})
    lowered = client.put('/api/v1/pursuits/read', json={'settings': {**READ, 'weekly_minutes': 300}, 'version': version})
    client.get('/api/v1/today')
    paces_while_covered = paces_of(client, 'read')

    clock.at = local('2026-12-26', 21)
    goal = client.get('/api/v1/goals/read-weekly').json()['goal']
    ended = client.post('/api/v1/goals/read-weekly/end', json={'reason': 'the shelf is read', 'version': goal['version']})
    clock.at = local('2026-12-27', 21)
    after = client.get('/api/v1/next').json()['state']
    quota_after = client.get('/api/v1/today').json()['quota']
    drift_after = {row['pursuit']: row for row in client.get('/api/v1/pursuits/drift', params={'since': '2026-12-14'}).json()['rows']}

    assert [day['name'] for day in quota['pursuits']] == ['write', 'paint']
    assert quota['minutes']['asked_of'] == 1
    assert [period['text'] for period in quota['periods']] == ['read 6h left of 7h this week · read-weekly']
    assert {row['label']: row['note'] for row in due['rows']}['read'] == '6h left this week'
    assert state['covered']['read'] == {
        'goal': 'read-weekly',
        'starts_on': '2026-12-21',
        'ends_on': '2026-12-27',
        'since': local('2026-12-21', 0).isoformat(),
        'period': 'week',
        'unit': 'minutes',
        'amount': 420.0,
        'done': 60.0,
        'left': 360.0,
        'days_behind': 4.83,
        'asks': '7h a week',
        'unread': None,
    }
    assert (state['days_overdue']['read'], state['scores']['read'], 'read' in state['balance']) == (4.83, 4.83, False)
    assert (listed['read']['goal'], listed['read']['due']) == ('7h a week · read-weekly', '6h left this week')
    assert drift['read']['periods'] == [
        {'goal': 'read-weekly', 'starts_on': '2026-12-21', 'ends_on': '2026-12-27', 'asked': 350.0, 'done': 60.0}
    ]
    assert (forecast['goals']['read'], forecast['horizons']['7']['read']['asked']) == ('7h a week · read-weekly', 420.0)
    assert 'read-weekly' in skipped['period_still_asks'] and '6h left this week' in skipped['period_still_asks']
    assert (reset_read.status_code, 'goal read-weekly' in reset_read.json()['message']) == (409, True)
    assert (reset_all['reset'], reset_all['paced_by_goals']) == (['paint', 'write'], {'read': 'read-weekly'})
    for refused in (paused, termed):
        assert (refused.status_code, 'goal read-weekly paces read' in refused.json()['message']) == (422, True), refused.text
    assert (held_by_cycle.status_code, 'cycle paint-week' in held_by_cycle.json()['message']) == (409, True)
    assert lowered.status_code == 200, lowered.text
    assert paces_while_covered == [('2026-12-21T09:00:00', 480.0)]

    assert ended.status_code == 200, ended.text
    assert (after['covered'], quota_after['periods']) == ({}, [])
    # Read owed most of a week before the goal began. Its own pace asks only the day after the goal's end.
    assert local_text(after['zero_points']['read']) == '2026-12-26T21:00:00'
    assert (after['asked']['read'], after['done']['read']) == (pytest.approx(300 / 7, abs=0.01), 0)
    assert after['balance']['read'] == pytest.approx(300 / 7, abs=0.01)
    assert paces_of(client, 'read') == [('2026-12-21T09:00:00', 480.0), ('2026-12-26T21:00:00', 300.0)]
    assert {day['name']: day['behind'] for day in quota_after['pursuits']}['read'] == round(300 / 7 * 3 / 24, 1)
    # Drift's row adds the goal's period, cut at its end, to the day since. The week before the goal is not in it.
    read_drift = drift_after['read']
    period_asked = 420 * ((local('2026-12-26', 21) - local('2026-12-21', 0)) / dt.timedelta(days=7))
    assert (local_text(read_drift['since']), read_drift['done']) == ('2026-12-21T00:00:00', 60)
    assert read_drift['asked'] == round(period_asked + 300 / 7, 1)
    assert [(period['starts_on'], period['asked'], period['done']) for period in read_drift['periods']] == [('2026-12-21', 352.5, 60.0)]


def test_a_goal_moved_to_another_pursuit_leaves_each_stretch_with_the_pursuit_it_paced(store):
    """`doit goals set <goal> --pursuit write` moves a running goal off read, as the refusals of a rename and a delete advise.

    Read's zero point moves to the move, so neither the weeks the goal paced it nor the week before is billed, and
    drift keeps those periods on read. Write is asked only the period's share from the move on.
    """
    clock = Clock(local('2026-12-14', 9))
    client = client_for(store, clock=clock)
    for name, settings in (('read', READ), ('write', {'description': 'Write', 'weekly_minutes': 120})):
        client.post('/api/v1/pursuits', json={'name': name, 'settings': settings})
    client.get('/api/v1/today')
    books = {'statement': 'A book a week', 'measure': 'life.books_finished', 'pursuit': 'read', 'period': '1w', 'amount': 1}
    first = client.put('/api/v1/goals/books', json={'settings': {**books, 'minutes_per_unit': 180}, 'version': ''})
    clock.at = local('2026-12-24', 9)
    logged(client, 180, local('2026-12-15', 19))
    version = client.get('/api/v1/goals/books').json()['goal']['version']
    moved = client.put('/api/v1/goals/books', json={'settings': {**books, 'minutes_per_unit': 180, 'pursuit': 'write'}, 'version': version})
    clock.at = local('2026-12-24', 10)
    state = client.get('/api/v1/next').json()['state']
    drift = {row['pursuit']: row for row in client.get('/api/v1/pursuits/drift', params={'since': '2026-12-14'}).json()['rows']}

    assert (first.status_code, moved.status_code) == (200, 200), moved.text
    assert local_text(state['zero_points']['read']) == '2026-12-24T09:00:00'
    assert state['asked']['read'] == pytest.approx(480 / 7 / 24, abs=0.01)
    assert state['done']['read'] == 0
    assert local_text(state['covered']['write']['since']) == '2026-12-24T09:00:00'
    rest_of_the_week = (local('2026-12-28', 0) - local('2026-12-24', 9)) / (local('2026-12-28', 0) - local('2026-12-21', 0))
    assert state['covered']['write']['amount'] == pytest.approx(180 * rest_of_the_week, abs=0.01)
    assert [(period['starts_on'], period['done']) for period in drift['read']['periods']] == [('2026-12-14', 180.0), ('2026-12-21', 0.0)]
    assert [period['starts_on'] for period in drift['write']['periods']] == ['2026-12-21']


# 65 of 330 owned books finished.
OWNED_BOOKS = owned_books(330)
# 6 of 157 plan steps checked, under horizon sentences that have no box.
PLAN = {
    'version': 41,
    'lines': [{'id': 900 + n, 'horizon': n % 7, 'heading': 'Horizon', 'text': 'A sentence', 'is_step': False} for n in range(7)]
    + [
        {'id': n, 'horizon': n % 7, 'heading': 'Horizon', 'text': f'Step {n}', 'is_step': True, 'created_at': '2026-09-01T12:00:00Z'}
        | ({'done_at': f'2026-{9 + n % 3:02d}-0{1 + n}T20:00:00Z'} if n < 6 else {})
        for n in range(157)
    ],
}
TRACKS = [('CS Fundamentals', 7, 60), ('Data Engineering', 4, 76), ('Job Readiness', 7, 102), ('Craft and Systems', 2, 13)]
LEARNING_TRACKS: list[dict] = [
    {'id': n, 'name': name.lower().replace(' ', '_'), 'display_name': name, 'progress': {'total_items': total, 'completed_items': done}}
    for n, (name, done, total) in enumerate(TRACKS)
]
LEARNING_OVERVIEW = {'schema_version': 2, 'plan_head': [], 'tracks': LEARNING_TRACKS, 'warnings': []}
LEARNING_DONE = [
    {'id': n, 'title': f'Item {n}', 'source': 'track', 'completed_at': f'2026-{1 + n % 11:02d}-20T21:00:00Z', 'track_name': name}
    for n, name in enumerate(name for name, done, _ in TRACKS for _ in range(done))
]


def initiative(number: int, state: str) -> dict:
    return {
        'kind': 'initiative',
        'metadata': {'identifiers': {'slate-record': number}},
        'spec': {'title': f'Initiative {number}'},
        'status': {'state': state},
    }


# Pursuit 2995 holds four initiatives and one open idea. slate's burn-up first counts a completed issue in three.
INITIATIVES = [initiative(1724, 'active'), initiative(1488, 'active'), initiative(1740, 'someday'), initiative(1486, 'completed')]
FIRST_COMPLETED = {1724: '2026-10-30T12:00:00Z', 1488: '2026-12-02T12:00:00Z', 1486: '2026-08-10T12:00:00Z'}


def initiatives_page(request: httpx2.Request) -> httpx2.Response:
    """The pursuit's initiatives over two pages, the first naming the second in its `Link`, as slate pages a list."""
    if request.url.params.get('page_token') == '2':
        return httpx2.Response(200, json={'items': INITIATIVES[2:]})
    following = request.url.copy_merge_params({'page_token': '2'})
    return httpx2.Response(200, json={'items': INITIATIVES[:2]}, headers={'Link': f'<{following.raw_path.decode()}>; rel="next"'})


def burnups(request: httpx2.Request) -> dict:
    """Each asked initiative's burn-up, its first completed issue counted from the step at FIRST_COMPLETED."""
    asked = [int(number) for number in request.url.params.get_list('initiative')]
    steps = {
        number: [{'ts': '2026-07-01T12:00:00Z', 'scope': 3, 'completed': 0}]
        + ([{'ts': FIRST_COMPLETED[number], 'scope': 3, 'completed': 1}] if number in FIRST_COMPLETED else [])
        for number in asked
    }
    return {'items': [{'initiative': initiative(number, 'active'), 'burnup': steps[number]} for number in asked]}


SLATE_ROUTES = {
    '/initiatives': initiatives_page,
    '/ideas': lambda request: {'items': [{'kind': 'idea', 'metadata': {'identifiers': {'slate-record': 4569}}}]},
    '/initiatives/progress': burnups,
}


GOAL_RECORDS = json.loads((Path(__file__).resolve().parents[2] / 'schemas' / 'goal-records.schema.json').read_text())
LONG_RUN_ROWS = Draft7Validator({'definitions': GOAL_RECORDS['definitions'], 'type': 'array', 'items': {'$ref': '#/definitions/long_run'}})


def test_long_run_rows_read_each_app_and_one_failing_app_shows_no_figure(store, caplog):
    """On answers shaped like 2026-12-26's, each goal reads its app's own count, and learning down costs only its row.

    The shelf reads 65 of 330 owned books, and the plan 6 of 157 steps. Audio-visual counts a record once slate's
    burn-up counts a completed issue in it, and exercise, which has no total, reads as a rate over 13 weeks.
    """
    down: set[str] = set()
    overview = {'answer': LEARNING_OVERVIEW}

    def unless_down(app: str, answer: object):
        return lambda request: httpx2.Response(503, json={'message': f'{app} is down'}) if app in down else answer

    def learning_overview(request: httpx2.Request) -> object:
        return httpx2.Response(503, json={'message': 'learning is down'}) if 'learning' in down else overview['answer']

    apps = {
        'life': stand_in('life', {'/books': unless_down('life', OWNED_BOOKS)}),
        'producer': stand_in('producer', {'/plan': unless_down('producer', PLAN)}),
        'learning': stand_in('learning', {'/overview': learning_overview, '/completed': unless_down('learning', LEARNING_DONE)}),
        'slate': stand_in('slate', SLATE_ROUTES),
    }
    client = client_for(store, apps, clock=Clock(local('2026-12-26', 20)))
    for name, settings in (
        ('read', READ),
        ('music', {'description': 'Music', 'weekly_minutes': 120}),
        ('exercise', {'description': 'Exercise', 'cadence': '3d'}),
    ):
        client.post('/api/v1/pursuits', json={'name': name, 'settings': settings})
    logged(client, 90, local('2026-12-20', 19))
    for day in ('2026-10-06', '2026-10-21', '2026-11-18', '2026-12-23'):
        client.post('/api/v1/journal/done', json={'pursuit': 'exercise', 'occurred_at': local(day, 7).isoformat()}).raise_for_status()
    shelf = {'measure': 'life.books_finished', 'pursuit': 'read', 'starts_on': '2027-01-01', 'target': 258, 'ends_on': '2031-12-31'}
    for name, settings in (
        ('read-the-shelf', {**shelf, 'period': '1mo', 'minutes_per_unit': 480}),
        (
            'album-and-piano',
            {'measure': 'producer.steps_done', 'pursuit': 'music', 'period': '1mo', 'target': 157, 'ends_on': '2031-12-31'},
        ),
        ('learning', {'measure': 'learning.items_done', 'period': '1mo', 'amount': 2}),
        ('audio-visual', {'measure': 'slate.records_started', 'measure_of': '2995', 'period': '1mo', 'target': 5, 'ends_on': '2027-12-31'}),
        ('exercise', {'measure': 'pursuit', 'measure_of': 'exercise', 'period': '1w', 'amount': 2}),
    ):
        answer = client.put(f'/api/v1/goals/{name}', json={'settings': {'statement': name, **settings}, 'version': ''})
        assert answer.status_code == 200, answer.text

    listed = client.get('/api/v1/goals').json()
    down.add('learning')
    with caplog.at_level(logging.ERROR, logger='doit_api'):
        failing = {row['goal']: row for row in client.get('/api/v1/goals').json()['long_run']}
    # learning answers 200 where it failed to count one track, and leaves out that track's progress.
    down.clear()
    partial = [{key: value for key, value in track.items() if key != 'progress' or track['id']} for track in LEARNING_TRACKS]
    overview['answer'] = {**LEARNING_OVERVIEW, 'tracks': partial, 'warnings': [{'section': 'tracks', 'message': 'progress timed out'}]}
    uncounted = next(row for row in client.get('/api/v1/goals').json()['long_run'] if row['goal'] == 'learning')

    rows = {row['goal']: row for row in listed['long_run']}
    for answered in (listed['long_run'], list(failing.values())):
        LONG_RUN_ROWS.validate(answered)
    assert list(rows) == ['read-the-shelf', 'album-and-piano', 'learning', 'audio-visual', 'exercise']
    assert rows['read-the-shelf']['text'] == '65 of 330 owned books read · 1h 30m on read'
    assert rows['read-the-shelf']['by_year'] == [
        {'year': 2023, 'done': 4},
        {'year': 2024, 'done': 34},
        {'year': 2025, 'done': 11},
        {'year': 2026, 'done': 16},
    ]
    assert rows['read-the-shelf']['pace_text'] == 'at 16 a year all 330 are read in 2043; the 265 left by 2031-12-31 ask 53 a year'
    assert rows['album-and-piano']['text'] == '6 of 157 plan steps done · 0h on music'
    assert rows['learning']['text'] == '20 of 251 track items done'
    assert rows['audio-visual']['text'] == '3 of 5 records started · 2 active · 1 completed'
    assert rows['audio-visual']['pace_text'] == 'at 3 a year all 5 are started in 2027; the 2 left by 2027-12-31 ask 1.8 a year'
    assert (rows['exercise']['basis'], rows['exercise']['total']) == ('rate', None)
    assert rows['exercise']['text'] == '4 sittings in 13 weeks · no total exists, so this is a rate'
    assert [week for week in rows['exercise']['weeks'] if week] == [1, 1, 1, 1]
    assert {name: row['error'] is None for name, row in failing.items()} == {name: name != 'learning' for name in failing}
    assert (failing['learning']['total'], failing['learning']['done'], failing['learning']['text']) == (None, None, None)
    assert failing['learning']['error'] == 'learning answered 503 to GET /overview: learning is down'
    assert ('source_failed', 'goal:learning:long-run') in [(record.message, record.source) for record in caplog.records]
    assert failing['read-the-shelf'] == rows['read-the-shelf']
    assert (uncounted['total'], uncounted['error']) == (
        None,
        'learning answered no progress for CS Fundamentals, so its items cannot be counted: progress timed out',
    )
