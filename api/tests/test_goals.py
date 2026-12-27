"""A goal's periods close as they end, read their done live until the review freezes it, and carry nothing on."""

import datetime as dt
import threading
from concurrent.futures import ThreadPoolExecutor

import httpx2
import pytest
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
    assert counted == '1 goal period closed and waits for review: `doit goals periods list`'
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
    unread = client.put(
        '/api/v1/goals/steps', json={'settings': {**READ_EIGHT_HOURS, 'measure': 'producer.steps_done', 'measure_of': None}, 'version': ''}
    )

    assert (second.status_code, 'read-weekly' in second.json()['message']) == (409, True)
    assert (deleted.status_code, 'read by goal read-weekly' in deleted.json()['message']) == (422, True)
    assert (untimed.status_code, 'counted in minutes by goal read-weekly' in untimed.json()['message']) == (422, True)
    assert (renamed.status_code, 'read by goal read-weekly' in renamed.json()['message']) == (422, True)
    assert reserved.status_code == 422
    assert (unread.status_code, 'producer.steps_done' in unread.json()['message']) == (422, True)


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
