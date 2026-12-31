import datetime as dt
import json
import logging
from pathlib import Path

import httpx2
import pytest
import sqlalchemy as sa
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jsonschema import Draft7Validator
from stand_ins import NOW
from stand_ins import client_for
from stand_ins import save_document
from stand_ins import served
from stand_ins import stand_in

from doit import long_run
from doit import measures
from doit import sources
from doit_api.readers import clickhouse
from doit_api.readers import projects
from doit_api.readers.declared_reads import Readers
from doit_api.readers.github import GitHub
from doit_api.settings import MACHINE
from doit_api.settings import ClickHouseSettings
from doit_api.settings import GitHubSettings
from doit_api.store import stamp

SOURCES = 'sources:\n  life:\n    adapter: life\n  prs:\n    adapter: prs\n'


def project(id_, position, status='active'):
    return {'id': id_, 'name': id_.title(), 'status': status, 'position': position, 'created_at': '2026-01-01T00:00:00Z'}


def item(id_, *projects, position=0):
    return {
        'id': id_,
        'title': f'Item {id_}',
        'completed': False,
        'archived': False,
        'projects': list(projects),
        'memberships': [{'project_id': found['id'], 'position': position} for found in projects],
        'created_at': '2026-02-01T00:00:00Z',
    }


# The overview life's API composes, cut to what the dashboard's lanes read.
LIFE_OVERVIEW = {
    'schema_version': 6,
    'generated_at': '2026-11-02T12:00:00+00:00',
    'tasks': {'items': [{'id': 1, 'name': 'File taxes', 'category': 'Chores'}], 'total': 1},
    'habits': {'due_today': [{'id': 7, 'name': 'Stretch'}], 'completed_today': [], 'current_total': 1, 'checklists': []},
    'books': {'reading': [], 'next_up': [], 'next_up_total': 0},
    'countdowns': {'items': [], 'total': 0},
    'events': {'items': [], 'total': 0},
    'warnings': [],
}


# Answers in the shapes projects' API publishes, for the two reads its focus makes.
PROJECTS_ROUTES = {
    '/project-items': lambda request: [
        item('b', project('second', 2)),
        item('a', project('first', 1), position=2),
        item('c', project('first', 1), position=1),
        item('d', project('paused', 0, status='paused')),
    ],
    '/project-items/blocked': lambda request: [item('a', project('first', 1))],
}


def test_the_focus_is_the_highest_ranked_active_project_split_into_next_and_blocked():
    document = projects.focus(stand_in('projects', PROJECTS_ROUTES))

    assert document['project']['id'] == 'first'
    assert [found['id'] for found in document['next']] == ['c']
    assert [found['id'] for found in document['blocked']] == ['a']
    assert (document['next_total'], document['blocked_total']) == (1, 1)


def test_a_source_whose_read_fails_degrades_only_its_lanes_and_logs_the_source(store, caplog):
    client = client_for(store, apps={'life': stand_in('life', {'/overview': lambda request: LIFE_OVERVIEW})})
    save_document(client, 'sources', 'sources:\n  life:\n    adapter: life\n  learning:\n    adapter: learning\n')

    with caplog.at_level(logging.ERROR, logger='doit_api'):
        lanes = {lane['name']: lane for lane in client.get('/api/v1/dashboard').json()['lanes']}

    assert lanes['tasks']['status'] == 'ok'
    assert lanes['learning']['status'] == 'unavailable'
    assert (
        lanes['learning']['reason']
        == 'learning is not configured on the service: DOIT_API_LEARNING_URL, DOIT_API_LEARNING_CLIENT_SECRET unset'
    )
    failed = [(record.message, record.source) for record in caplog.records if record.message == 'source_failed']
    assert failed == [('source_failed', 'learning')]


def github_routes(calls):
    def counted(answer):
        def route(request):
            calls.append(request.url.path)
            return answer(request)

        return route

    item = {
        'repository_url': 'https://api.github.com/repos/someone/tool',
        'number': 4,
        'title': 'Add a flag',
        'user': {'login': 'renovate[bot]', 'type': 'Bot'},
        'draft': True,
        'created_at': '2026-10-26T12:00:00Z',
        'html_url': 'https://github.com/someone/tool/pull/4',
    }
    return {
        '/app/installations': counted(lambda request: [{'id': 99, 'account': {'login': 'someone'}}]),
        '/app/installations/99/access_tokens': counted(lambda request: {'token': 'installation-token'}),
        '/search/issues': counted(lambda request: {'total_count': 1, 'items': [item]}),
    }


def test_open_pull_requests_come_from_one_search_per_installation_and_are_kept_five_minutes(store, tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    calls: list[str] = []
    clock = iter([1000.0, 1000.0, 1100.0, 1100.0])
    github = GitHub(GitHubSettings('Iv1.client', pem), client=served(github_routes(calls)), clock=lambda: next(clock))
    client = client_for(store, github=github)
    save_document(client, 'sources', SOURCES)

    first = {lane['name']: lane for lane in client.get('/api/v1/dashboard').json()['lanes']}['prs']
    client.get('/api/v1/dashboard')

    assert first['rows'] == [{'label': 'tool', 'text': 'Add a flag (draft)', 'note': '7d', 'urgency': 'overdue', 'handle': 'prs'}]
    assert calls == ['/app/installations', '/app/installations/99/access_tokens', '/search/issues']


def test_a_logged_pursuit_counts_toward_its_standing_and_names_who_logged_it(store):
    client = client_for(store)
    register = 'pursuits:\n  walk:\n    description: Walk\n    cadence: 1d\n'
    register += '  run:\n    description: Run\n    weekly_minutes: 60\n'
    save_document(client, 'pursuits', register)

    logged = client.post('/api/v1/journal/done', json={'pursuit': 'wa', 'note': 'around the block', 'machine': 'Desk.local'})
    unmeasured = client.post('/api/v1/journal/done', json={'pursuit': 'run'})
    ahead = client.post('/api/v1/journal/done', json={'pursuit': 'walk', 'occurred_at': '2030-01-01T00:00:00Z'})
    unread = client.post('/api/v1/journal/done', json={'pursuit': 'walk', 'ago': '3x'})
    checked = client.post('/api/v1/journal/done', json={'pursuit': 'walk', 'ago': '2d', 'check': True})
    earlier = client.post('/api/v1/journal/done', json={'pursuit': 'walk', 'ago': '3h'})

    assert logged.status_code == 201
    entry = logged.json()['entry']
    assert (entry['pursuit'], entry['machine'], entry['actor'], entry['note']) == ('walk', 'desk', 'chris', 'around the block')
    assert (unmeasured.status_code, ahead.status_code, unread.status_code) == (422, 422, 422)
    assert dt.datetime.fromisoformat(checked.json()['occurred_at']) == NOW - dt.timedelta(days=2)
    assert dt.datetime.fromisoformat(earlier.json()['entry']['occurred_at']) == NOW - dt.timedelta(hours=3)
    assert client.get('/api/v1/pursuits').json()['state']['done']['walk'] == 2
    assert [record['event'] for record in store.journal()].count('done') == 2


def test_the_standing_draw_retries_a_failed_resolve_and_drops_each_logged_pursuit_until_none_is_left(store):
    """The draw holds still for its window, so a recovered app and a log both have to show through it."""
    down = [True]
    answer = [{'name': 'Trim the Hedge', 'id': 4}]
    tasks = stand_in('life', {'/tasks': lambda request: httpx2.Response(500, json={'message': 'down'}) if down[0] else answer})
    client = client_for(store, apps={'life': tasks})
    register = 'pursuits:\n  chores:\n    cadence: 1d\n    resolve: {app: life, path: /tasks}\n    label: name\n    id: id\n'
    register += '  walk:\n    cadence: 1d\n'
    save_document(client, 'pursuits', register)

    first = client.get('/api/v1/next').json()
    down[0] = False
    again = client.get('/api/v1/next').json()
    logged = client.post('/api/v1/journal/done', json={'pursuit': 'chores'}).json()['entry']
    after = client.get('/api/v1/next').json()
    client.post('/api/v1/journal/done', json={'pursuit': 'walk'})
    spent = client.get('/api/v1/next').json()

    assert first['resolved']['chores']['error']
    assert again['draw_id'] == first['draw_id']
    assert again['resolved']['chores']['choices'][0]['label'] == 'Trim the Hedge'
    assert (logged['draw_id'], logged['was_offered'], logged['rank_offered']) == (
        first['draw_id'],
        True,
        first['offered'].index('chores') + 1,
    )
    assert (after['draw_id'], after['offered']) == (first['draw_id'], ['walk'])
    assert spent['draw_id'] != first['draw_id'], 'a draw with every pursuit logged is drawn again rather than shown empty'


def test_a_log_recorded_while_next_retries_a_failed_resolve_stays_out_of_the_standing_draw(store):
    """The retry waits on the app, so a log from another desk can commit before the retry writes the draw."""
    down = [True]
    logged_meanwhile: list[int] = []

    def tasks_route(request):
        if down[0]:
            return httpx2.Response(500, json={'message': 'down'})
        if not logged_meanwhile:
            logged_meanwhile.append(client.post('/api/v1/journal/done', json={'pursuit': 'walk'}).status_code)
        return [{'name': 'Trim the Hedge', 'id': 4}]

    client = client_for(store, apps={'life': stand_in('life', {'/tasks': tasks_route})})
    register = 'pursuits:\n  chores:\n    cadence: 1d\n    resolve: {app: life, path: /tasks}\n    label: name\n    id: id\n'
    register += '  walk:\n    cadence: 1d\n'
    save_document(client, 'pursuits', register)

    first = client.get('/api/v1/next').json()
    down[0] = False
    client.get('/api/v1/next')
    after = client.get('/api/v1/next').json()

    assert sorted(first['offered']) == ['chores', 'walk']
    assert logged_meanwhile == [201]
    assert (after['draw_id'], after['offered']) == (first['draw_id'], ['chores'])


def test_a_log_check_resolves_again_past_a_draw_whose_read_failed(store):
    """A cached failure carries no id, so on_log would complete nothing and nothing on screen would say so."""
    down = [True]

    def tasks(request):
        return httpx2.Response(500, json={'message': 'down'}) if down[0] else [{'name': 'Water the plants', 'id': 501}]

    client = client_for(store, apps={'life': stand_in('life', {'/tasks': tasks})})
    register = 'pursuits:\n  chores:\n    cadence: 3d\n    resolve: {app: life, path: /tasks}\n'
    register += '    label: name\n    id: id\n    on_log: tick {id}\n'
    save_document(client, 'pursuits', register).raise_for_status()
    client.get('/api/v1/next').raise_for_status()
    down[0] = False

    check = client.post('/api/v1/journal/done', json={'pursuit': 'chores', 'check': True}).json()

    assert (check['chosen']['id'], check['chosen']['label'], check['on_log']) == ('501', 'Water the plants', 'tick {id}')
    assert [record for record in store.journal() if record['event'] == 'done'] == [], 'a check logs nothing'


def test_a_review_completion_taken_back_stays_in_history(store):
    client = client_for(store)
    save_document(client, 'review', 'items:\n  stretch:\n    description: Stretch\n    cadence: 1w\n').raise_for_status()
    for day in ('2026-10-20', '2026-10-30'):
        client.post('/api/v1/review/stretch/completions', json={'day': day}).raise_for_status()
        client.delete(f'/api/v1/review/stretch/completions/{day}').raise_for_status()

    history = client.get('/api/v1/history/review_completions', params={'key': 'stretch'}).json()
    assert sorted(row['done_on'] for row in history) == ['2026-10-20', '2026-10-30']
    assert all(row['valid_to'] for row in history)


@pytest.mark.parametrize(
    'statement',
    [
        "UPDATE review_completions_history SET done_on = '2026-01-01'",
        'DELETE FROM review_completions_history',
        'UPDATE warehouse_outbox SET actor = NULL',
    ],
)
def test_the_service_login_from_secret_postgres_app_cannot_rewrite_history_or_the_outbox(store, statement):
    with pytest.raises(sa.exc.ProgrammingError, match='permission denied'), store.connect() as connection:
        connection.execute(sa.text(statement))


def test_a_reason_reaches_every_read_of_a_pursuit_and_a_tracked_one_has_no_delay_cost_or_due_date(api):
    reason = 'It keeps the [house] standing, per chores.md'
    register = f'pursuits:\n  build:\n    description: Engineering\n  chores:\n    cadence: 3d\n    reason: {reason}\n'
    save_document(api, 'pursuits', register).raise_for_status()

    rows = {row['name']: row for row in api.get('/api/v1/pursuits').json()['rows']}
    assert (rows['chores']['reason'], rows['build']['reason']) == (reason, '')
    assert (rows['build']['paced'], rows['build']['delay_cost'], rows['build']['due']) == (False, '', '')
    drift = api.get('/api/v1/pursuits/drift').json()
    assert [row['reason'] for row in drift['printed_rows'] if row['pursuit'] == 'chores'] == [reason]
    assert [row['reason'] for row in api.get('/api/v1/pursuits/dormant').json()['dormant'] if row['pursuit'] == 'chores'] == [reason]
    explained = api.get('/api/v1/next').json()['explain_rows']
    assert [row['reason'] for row in explained if row['name'] == 'chores'] == [reason]


def test_an_offer_count_whose_pursuit_left_the_register_is_stranded_until_it_ages_out(store):
    """Counts are keyed by name, so a rename strands counts that drift, which walks the register, never shows again."""
    moments = [NOW]
    client = client_for(store, clock=lambda: moments[0])
    save_document(client, 'pursuits', 'pursuits:\n  walk:\n    cadence: 1d\n')
    client.get('/api/v1/next', params={'machine': 'desk'})
    save_document(client, 'pursuits', 'pursuits:\n  run:\n    cadence: 1d\n')

    offers = client.get('/api/v1/pursuits/offers').json()
    assert (offers['counts'], offers['recent'], offers['stranded']) == ({'desk': {'walk': 1}}, {'desk': {'walk': 1}}, ['walk'])

    moments[0] = NOW + dt.timedelta(days=91)
    offers = client.get('/api/v1/pursuits/offers').json()
    assert (offers['counts'], offers['recent'], offers['stranded']) == ({'desk': {'walk': 1}}, {}, [])


def test_drift_counts_only_the_offers_inside_its_window(store):
    moments = [NOW - dt.timedelta(days=30)]
    client = client_for(store, clock=lambda: moments[0])
    save_document(client, 'pursuits', 'pursuits:\n  walk:\n    cadence: 1d\n')
    client.get('/api/v1/next', params={'machine': 'desk'})
    moments[0] = NOW - dt.timedelta(days=1)
    client.get('/api/v1/next', params={'machine': 'laptop'})
    moments[0] = NOW

    def offered(**over: str) -> int:
        return client.get('/api/v1/pursuits/drift', params=over).json()['rows'][0]['offered']

    assert offered() == 2
    assert offered(since='7d') == 1
    assert offered(since='60d', until='7d') == 1


def test_only_happened_asks_for_closed_issues(store):
    asked = []

    def closed(request):
        asked.append((request.url.path, request.headers['accept']))
        status = {'state': 'completed', 'closed_ts': '2026-11-02T09:00:00-05:00', 'closed_by': 'ada@laptop'}
        return {'items': [{'kind': 'issue', 'name': 'slate/records/7', 'spec': {'title': 'closed it'}, 'status': status}]}

    client = client_for(store, {'slate': stand_in('slate', {'/issues': closed})})
    save_document(client, 'sources', 'completions:\n  slate-issues:\n    adapter: slate-issues\n').raise_for_status()

    day = client.get('/api/v1/today').json()
    assert 'issues' not in [lane['name'] for lane in day['done']]
    assert asked == []

    held = client.get('/api/v1/happened').json()
    [issues] = [lane for lane in held['groups'] if lane['name'] == 'issues']
    assert [(cell['text'], cell['actor']) for cell in issues['grid']] == [('closed it', 'ada@laptop')]
    assert asked == [('/api/v1/issues', 'application/vnd.fleet.resource+json')]


def test_a_tracked_pursuit_cannot_be_passed_or_returned_to_and_a_paced_one_can(store):
    """A skip on a pursuit with no pace would read in drift as `passed 1` against a draw it never had."""
    client = client_for(store)
    register = 'pursuits:\n  build:\n    description: Engineering\n  chores:\n    cadence: 3d\n'
    save_document(client, 'pursuits', register).raise_for_status()

    refused = [client.post(f'/api/v1/journal/{verb}', json={'pursuit': 'build'}).status_code for verb in ('skip', 'resume')]
    passed = client.post('/api/v1/journal/skip', json={'pursuit': 'chores'})

    assert (refused, passed.status_code) == ([409, 409], 201)
    assert [record['pursuit'] for record in store.journal() if record['event'] == 'skip'] == ['chores']


def test_every_adapter_doit_registers_has_a_read():
    readers = Readers({}, GitHub(GitHubSettings()), ClickHouseSettings())

    assert set(sources.ADAPTERS) == set(readers.adapter_reads)
    declared = {found.whole_set.read for found in measures.MEASURES.values() if found.whole_set is not None}
    assert declared == set(readers.whole_set_reads) == set(long_run.HELD), 'every whole set a measure declares has a read and a parser'
    own = {found.read for found in measures.MEASURES.values() if found.read is not None}
    assert own == set(readers.measure_reads), 'every read a measure names is registered'


def test_the_desk_check_lane_names_only_the_machines_with_a_failing_check():
    """A lane where every row passes teaches you to stop reading it, so a clean machine is only counted."""
    rows = [
        {'machine': 'desk', 'check_key': 'packages', 'outcome': 'pass', 'summary': '', 'reported_ms': ''},
        {'machine': 'laptop', 'check_key': 'packages', 'outcome': 'fail', 'summary': '2 unconverged', 'reported_ms': ''},
    ]

    lane = clickhouse.desk_checks_lane(rows, NOW)

    assert lane.meta == '1 of 2 need a look'
    assert [(row.label, row.text) for row in lane.rows] == [('laptop', 'packages: 2 unconverged')]


FOCUS_REGISTER = 'pursuits:\n  work:\n    cadence: 1d\n  exercise:\n    cadence: 3d\n'


def test_setting_a_focus_ends_the_one_before(store):
    """One focus is in force. A set ends it as replaced, the same set again writes nothing, and every focus stays listed."""
    client = client_for(store)
    save_document(client, 'pursuits', FOCUS_REGISTER).raise_for_status()
    first = {'statement': 'Work first', 'until': '2026-11-30', 'emphasis': {'work': 1.5}}

    once = client.put('/api/v1/focus', json=first).json()
    again = client.put('/api/v1/focus', json=first).json()
    second = client.put(
        '/api/v1/focus', json={'statement': 'Exercise too', 'until': '2026-12-31', 'emphasis': {'work': 1.5, 'exercise': 2}}
    )
    refused = [
        client.put('/api/v1/focus', json={**first, **change}).status_code
        for change in ({'emphasis': {'nope': 2}}, {'emphasis': {'work': 0}}, {'until': '2026-11-01'})
    ]
    ended = client.post('/api/v1/focus/end', json={'reason': 'the project shipped'})
    nothing = client.post('/api/v1/focus/end', json={'reason': 'again'})
    listed = client.get('/api/v1/focus/history').json()

    assert (once['changed'], again['changed'], again['focus']['focus_id']) == (True, False, once['focus']['focus_id'])
    assert (second.json()['ended']['focus_id'], second.json()['ended']['end_reason']) == (once['focus']['focus_id'], 'replaced')
    assert refused == [422, 422, 422]
    assert (ended.status_code, nothing.status_code) == (200, 409)
    assert [(row['statement'], row['standing'], row['end_reason'], row['set_by']) for row in listed] == [
        ('Exercise too', 'ended', 'the project shipped', 'chris'),
        ('Work first', 'ended', 'replaced', 'chris'),
    ]
    assert len(store.history('focuses')) == 4, 'each end keeps the version it replaced'


def test_next_read_again_inside_the_draws_lifetime_follows_a_focus_set_or_ended_or_a_delay_cost_saved(store):
    """`doit next`, then `doit focus set`, `focus end` or `pursuits edit`, then `doit next` within the draw's lifetime."""
    days = [NOW]
    client = client_for(store, clock=lambda: days[0])
    save_document(client, 'pursuits', FOCUS_REGISTER).raise_for_status()

    def leading() -> str:
        return client.get('/api/v1/next').json()['offered'][0]

    leading()
    days[0] = NOW + dt.timedelta(days=5)
    before = leading()
    client.put(
        '/api/v1/focus', json={'statement': 'Exercise first', 'until': '2026-12-31', 'emphasis': {'exercise': 10}}
    ).raise_for_status()
    focused = leading()
    client.post('/api/v1/focus/end', json={'reason': 'back to normal'}).raise_for_status()
    ended = leading()
    costlier = FOCUS_REGISTER.replace('cadence: 3d', 'cadence: 3d\n    delay_cost: 10')
    save_document(client, 'pursuits', costlier).raise_for_status()

    assert (before, focused, ended, leading()) == ('work', 'exercise', 'work', 'exercise')


def test_focus_show_and_list_with_none_in_force_and_one_lapsed(store):
    """With nothing set, show and list say so.

    Past its last day a focus lapses with nothing written, and next scores with every emphasis at 1.
    """
    days = [NOW]
    client = client_for(store, clock=lambda: days[0])
    save_document(client, 'pursuits', FOCUS_REGISTER).raise_for_status()

    empty = (client.get('/api/v1/focus').json(), client.get('/api/v1/focus/history').json())
    client.put('/api/v1/focus', json={'statement': 'Work first', 'until': '2026-11-03', 'emphasis': {'work': 4}}).raise_for_status()
    holding = (client.get('/api/v1/focus').json(), client.get('/api/v1/next').json())
    days[0] = NOW + dt.timedelta(days=2)
    lapsed = (client.get('/api/v1/focus').json(), client.get('/api/v1/next').json())

    assert empty == ({'schema_version': 1, 'in_force': None, 'latest': None}, [])
    assert (holding[0]['in_force']['statement'], holding[1]['focus']['until'], holding[1]['state']['emphasis']) == (
        'Work first',
        '2026-11-03',
        {'work': 4.0, 'exercise': 1.0},
    )
    assert (lapsed[0]['in_force'], lapsed[0]['latest']['standing'], lapsed[1]['focus']) == (None, 'lapsed', None)
    assert lapsed[1]['state']['emphasis'] == {'work': 1.0, 'exercise': 1.0}
    assert [row['standing'] for row in client.get('/api/v1/focus/history').json()] == ['lapsed']


def test_a_forecast_is_shown_by_a_prefix_of_its_time_or_the_newest_without_one(store):
    """The newest is by instant, not by text: the reading at 23:30 -05:00 is later than the one at 01:00 UTC the next day."""
    readings = {
        '2026-10-30T12:00:00-05:00': 'desk',
        '2026-11-01T01:00:00+00:00': MACHINE,
        '2026-10-31T23:30:00-05:00': MACHINE,
    }
    with store.write() as connection:
        for generated, machine in readings.items():
            store.add_reading(connection, {'generated': generated, 'machine': machine, 'budget_minutes': 60, 'replicates': 1}, stamp(NOW))
    client = client_for(store)

    shown = {handle: client.get(f'/api/v1/forecasts/{handle}') for handle in ('latest', '2026-10', '2026-10-30', '2026-11', '%25')}

    assert {handle: answer.json().get('generated') for handle, answer in shown.items()} == {
        'latest': '2026-10-31T23:30:00-05:00',
        '2026-10': '2026-10-31T23:30:00-05:00',
        '2026-10-30': '2026-10-30T12:00:00-05:00',
        '2026-11': '2026-11-01T01:00:00+00:00',
        '%25': None,
    }
    assert shown['%25'].status_code == 404
    assert store.newest_reading_time(MACHINE) == '2026-10-31T23:30:00-05:00'


def test_a_request_from_another_release_is_refused_with_a_code_that_a_mistake_lacks(store):
    """The CLI reads the code to report both versions, and a refusal without one as a mistake in what was typed."""
    client = client_for(store)
    refused = [
        client.post('/api/v1/forecasts', json={'budget_minutes': 45, 'new': 1}),
        client.get('/api/v1/new'),
        client.delete('/api/v1/forecasts'),
        client.post('/api/v1/forecasts', json={'budget_minutes': 0}),
        client.get('/api/v1/forecasts/2026'),
    ]

    assert [(answer.status_code, answer.json().get('code')) for answer in refused] == [
        (422, 'unknown_field'),
        (404, 'unknown_route'),
        (405, 'unknown_route'),
        (422, None),
        (404, None),
    ]


def test_forecasts_are_listed_whole_unless_summaries_are_asked_for(store):
    """A released CLI refuses a listed forecast that lacks its rows."""
    client = client_for(store)
    save_document(client, 'pursuits', FOCUS_REGISTER).raise_for_status()
    taken = client.post('/api/v1/forecasts', json={'budget_minutes': 45}).json()

    assert client.get('/api/v1/forecasts').json() == [taken]
    summary = {name: taken[name] for name in ('generated', 'machine', 'budget_minutes', 'estimates')}
    assert client.get('/api/v1/forecasts', params={'summaries': True}).json() == [summary]


def test_a_forecast_takes_its_day_from_the_tracked_week_and_a_set_names_the_version_it_loaded(store):
    """A set sent again after its answer was lost names the version before it, and is answered 200 with `changed: false`."""
    client = client_for(store)
    save_document(client, 'pursuits', FOCUS_REGISTER).raise_for_status()
    unset = client.get('/api/v1/tracked-week').json()
    week = {'hours': 84, 'taken': {'job': 10}, 'habits_inside': {}, 'budget_minutes': 90}

    first = client.put('/api/v1/tracked-week', json={**week, 'version': unset['version']})
    sent_again = client.put('/api/v1/tracked-week', json={**week, 'version': unset['version']})
    unnamed = client.put('/api/v1/tracked-week', json={**week, 'hours': 80})
    unknown_pursuit = client.put('/api/v1/tracked-week', json={**week, 'habits_inside': {'7': 'nothing'}, 'version': 'x'})
    taken = client.post('/api/v1/forecasts', json={}).json()

    assert (unset['version'], unset['budget_minutes'], unset['forecast_day_minutes']) == ('', None, 120)
    assert (first.status_code, first.json()['changed'], first.json()['tracked_week']['taken']) == (200, True, {'job': 10.0})
    assert (sent_again.status_code, sent_again.json()['changed']) == (200, False)
    assert unnamed.status_code == 428
    assert unknown_pursuit.status_code == 422
    assert taken['budget_minutes'] == 90


def test_a_pursuits_save_that_removes_a_pursuit_a_habit_row_names_leaves_the_next_set_unrefused(store):
    """`--habit-inside 7=exercise`, a pursuits save without exercise, then a set of the budget alone.

    The set carries the row unrefused, and the read names it.
    """
    client = client_for(store)
    save_document(client, 'pursuits', FOCUS_REGISTER).raise_for_status()
    week = {'hours': None, 'taken': {}, 'habits_inside': {'7': 'exercise'}, 'budget_minutes': None}
    counted = client.put('/api/v1/tracked-week', json={**week, 'version': ''}).json()['tracked_week']
    save_document(client, 'pursuits', 'pursuits:\n  work:\n    cadence: 1d\n').raise_for_status()

    budget_only = client.put('/api/v1/tracked-week', json={**week, 'budget_minutes': 60, 'version': counted['version']})
    moved_to_nothing = client.put('/api/v1/tracked-week', json={**week, 'habits_inside': {'7': 'nothing'}, 'version': 'x'})

    assert counted['habits_inside_missing_pursuit'] == []
    assert budget_only.status_code == 200
    assert budget_only.json()['tracked_week']['habits_inside_missing_pursuit'] == ['7']
    assert client.get('/api/v1/tracked-week').json()['habits_inside_missing_pursuit'] == ['7']
    assert moved_to_nothing.status_code == 422


HOURS_SCHEMA = json.loads((Path(__file__).resolve().parents[2] / 'schemas' / 'hours-with-claude.schema.json').read_text())


def hours_row(day: str, mean: float) -> str:
    readings = {'prompts_joined_60m_hours': mean, 'desk_present_hours': mean, 'typed_session_active_hours': mean, 'mean_hours': mean}
    return json.dumps({'day': day, **readings, 'as_of_ms': '1762102800000'})


def test_next_shows_hours_with_claude_above_the_order(store, caplog):
    """The mean over the 7 days before today, a day with no row as 0, and today so far, or why ClickHouse could not answer."""
    asked = []
    refused = [False]

    def answer(request: httpx2.Request) -> httpx2.Response:
        asked.append((request.content.decode(), dict(request.url.params)))
        if refused[0]:
            return httpx2.Response(403, text='Code: 497. DB::Exception: doit: Not enough privileges.\n')
        # 26 Oct through 1 Nov are the 7 days before 2 Nov, and 27 and 29 to 31 Oct have no row.
        lines = [hours_row('2026-10-26', 9.0), hours_row('2026-10-28', 5.0), hours_row('2026-11-01', 7.0), hours_row('2026-11-02', 2.4)]
        return httpx2.Response(200, text='\n'.join(lines) + '\n')

    client = client_for(store, clickhouse=served({'/': answer}))
    save_document(client, 'pursuits', FOCUS_REGISTER).raise_for_status()

    read = client.get('/api/v1/next').json()
    refused[0] = True
    with caplog.at_level(logging.ERROR):
        failed = client.get('/api/v1/next').json()

    hours = read['hours_with_claude']
    Draft7Validator(HOURS_SCHEMA).validate(hours)
    assert (hours['today'], hours['mean_hours_per_day_over_last_7_days'], hours['today_hours']) == ('2026-11-02', 3.0, 2.4)
    assert [day['day'] for day in hours['days']] == ['2026-10-26', '2026-10-28', '2026-11-01', '2026-11-02']
    assert read['hours_with_claude_error'] is None
    assert 'FROM gold.hours_with_claude_by_day' in asked[0][0] and asked[0][1] == {'param_since': '2026-10-26'}
    assert failed['hours_with_claude'] is None
    assert (
        failed['hours_with_claude_error']
        == 'ClickHouse answered 403 to the hours with Claude read: Code: 497. DB::Exception: doit: Not enough privileges.'
    )
    failures = [record.source for record in caplog.records if record.getMessage() == 'source_failed']
    assert failures.count('next-hours-with-claude') == 1, 'only the refused read is logged'


PILE_FIXTURES = Path(__file__).resolve().parents[2] / 'tests' / 'fixtures' / 'piles'
# fleet's status counts and ingestion's review as each answered on 8 Dec, keys and titles taken out.
FLEET_COUNTS = json.loads((PILE_FIXTURES / 'fleet-status-counts-waits-on-person.json').read_text())
INGESTION_REVIEW = json.loads((PILE_FIXTURES / 'ingestion-review.json').read_text())
# Late enough that the inbox's oldest rows began waiting before the 28-day window.
PILE_NOW = dt.datetime(2026, 12, 23, tzinfo=dt.UTC)
PILES_REGISTER = """pursuits:
  walk:
    description: Walk
    cadence: 1d
piles:
  clear-the-inbox:
    description: Answer what waits on you in the fleet inbox
    adapter: fleet-inbox
    limit: 100
    delay_cost: 1.5
    command: claude /answer-waiting
  clear-ingestion:
    adapter: ingestion-review
    limit: 20
    command: doit tui
"""


def pile_client(store, fleet, clock=lambda: PILE_NOW):
    ingestion = stand_in('ingestion', {'/review': lambda request: INGESTION_REVIEW})
    client = client_for(store, apps={'fleet': stand_in('fleet', {'/inbox/status-counts': fleet}), 'ingestion': ingestion}, clock=clock)
    save_document(client, 'pursuits', PILES_REGISTER).raise_for_status()
    return client


def row_named(answer: dict, name: str) -> dict:
    return next(row for row in answer['offer_rows'] if row['name'] == name)


def test_next_ranks_the_inbox_from_the_rows_waiting_on_the_person(store):
    """The saved answers of fleet and ingestion give each pile's days over its limit, and a pile nobody works climbs the order."""
    asked = []

    def counts(request):
        asked.append(dict(request.url.params))
        return FLEET_COUNTS

    times = [PILE_NOW - dt.timedelta(days=3)]
    client = pile_client(store, counts, clock=lambda: times[0])
    client.get('/api/v1/next').raise_for_status()
    times[0] = PILE_NOW

    answer = client.get('/api/v1/next').json()

    # By hand: 394 rows wait on the person, and 322 of them began waiting after 25 Nov, inside the 28 days before
    # 23 Dec. 36 items wait in ingestion's review, every one since 28 Nov.
    assert answer['state']['piles']['clear-the-inbox']['days_over'] == pytest.approx((394 - 100) / (322 / 28), abs=0.01)
    assert answer['state']['piles']['clear-ingestion']['days_over'] == pytest.approx((36 - 20) / (36 / 28), abs=0.01)
    # Both reads found the same rows, so each pile has gone unworked since the first, three days back.
    assert answer['state']['days_overdue']['clear-the-inbox'] == pytest.approx(3.0)
    assert answer['state']['days_overdue']['clear-ingestion'] == pytest.approx(3.0)
    assert answer['offered'][0] == 'clear-the-inbox'
    inbox = row_named(answer, 'clear-the-inbox')
    assert (inbox['kind'], inbox['command'], inbox['goal'], inbox['due'], inbox['score'], inbox['choices']) == (
        'pile',
        'claude /answer-waiting',
        '394 waiting, limit 100',
        '4w over',
        '4.5',
        ['claude /answer-waiting'],
    )
    assert answer['state']['scores']['clear-the-inbox'] == pytest.approx(1.5 * 3.0)
    assert asked == [{'rows': 'waits-on-person'}] * 2


def test_a_failed_pile_read_keeps_its_newest_reading(store, caplog):
    """An app down at the next refresh leaves the pile at its newest depth, naming the failure and the reading's age."""
    down = [False]
    clock = [PILE_NOW]
    client = pile_client(
        store,
        lambda request: httpx2.Response(503, json={'message': 'restarting'}) if down[0] else FLEET_COUNTS,
        clock=lambda: clock[0],
    )
    client.get('/api/v1/next').raise_for_status()
    down[0], clock[0] = True, PILE_NOW + dt.timedelta(hours=2)

    with caplog.at_level(logging.ERROR):
        answer = client.get('/api/v1/next', params={'reroll': 'true'}).json()

    pile = answer['state']['piles']['clear-the-inbox']
    assert (pile['waiting'], pile['read_at']) == (394, PILE_NOW.isoformat())
    assert pile['error'].startswith('fleet answered 503')
    inbox = row_named(answer, 'clear-the-inbox')
    assert (inbox['failed'], inbox['due'], inbox['choices'][0]) == (False, '4w over', 'claude /answer-waiting')
    assert inbox['choices'][1] == f'fleet-inbox: {pile["error"]} · read 2h ago'
    failed = [record.source for record in caplog.records if record.getMessage() == 'source_failed']
    assert [source for source in failed if source.startswith('pile:')] == ['pile:clear-the-inbox']


def test_a_fleet_that_ignored_the_filter_reads_as_a_failed_read(store):
    """A fleet released before `rows=waits-on-person` answers no rows, which must not read as a pile under its limit."""
    client = pile_client(store, lambda request: {**FLEET_COUNTS, 'rows': []})

    answer = client.get('/api/v1/next').json()

    pile = answer['state']['piles']['clear-the-inbox']
    assert pile['waiting'] is None
    inbox = row_named(answer, 'clear-the-inbox')
    assert (inbox['failed'], inbox['due'], inbox['score']) == (True, 'not read', '')
    assert '0 rows' in inbox['choices'][0] and '394' in inbox['choices'][0], 'the refusal names both counts'
    assert 'clear-the-inbox' not in answer['state']['scores']
    owed = answer['pinned']
    assert owed.index('clear-the-inbox') > owed.index('clear-ingestion'), 'a pile never read follows every scored owed row'


def test_a_pile_is_refused_by_log_reset_drift_and_dormant(store):
    """A pile's depth is read live, so only a skip and a resume take one."""
    clock = [PILE_NOW]
    client = pile_client(store, lambda request: FLEET_COUNTS, clock=lambda: clock[0])

    logged = client.post('/api/v1/journal/done', json={'pursuit': 'clear-the-inbox'})
    checked = client.post('/api/v1/journal/done', json={'pursuit': 'clear-the', 'check': True})
    reset = client.post('/api/v1/journal/reset', json={'pursuits': ['clear-the-inbox']})
    drift = client.get('/api/v1/pursuits/drift').json()
    dormant = client.get('/api/v1/pursuits/dormant').json()
    skipped = client.post('/api/v1/journal/skip', json={'pursuit': 'clear-the-inbox', 'for': '2d'})
    while_skipped = client.get('/api/v1/next', params={'reroll': 'true'}).json()
    clock[0] = PILE_NOW + dt.timedelta(minutes=1)
    resumed = client.post('/api/v1/journal/resume', json={'pursuit': 'clear-the-inbox'})
    after = client.get('/api/v1/next', params={'reroll': 'true'}).json()

    assert (logged.status_code, checked.status_code, reset.status_code) == (409, 409, 409)
    assert [row['pursuit'] for row in drift['rows']] == ['walk']
    assert all(row['pursuit'] == 'walk' for row in dormant['dormant'])
    assert skipped.status_code == 201
    assert 'clear-the-inbox' not in while_skipped['offered']
    assert row_named(while_skipped, 'clear-the-inbox')['due'] == 'skipped'
    assert resumed.json()['resumed'] == ['clear-the-inbox']
    assert 'clear-the-inbox' in after['offered']
    assert [record['event'] for record in store.journal() if record['pursuit'] == 'clear-the-inbox'] == ['skip', 'skip']


HEADING_FIXTURES = Path(__file__).resolve().parents[2] / 'tests' / 'fixtures' / 'heading'
# fleet's skill runs as its routes answered on 8 Dec, with the login in paths written as "person". The quiz route
# answered no answers that day, so its one row is built from fleet's QuizAnswer schema with its text left blank.
QUIZ_ANSWERS = json.loads((HEADING_FIXTURES / 'fleet-quiz-answers.json').read_text())
RETRO_RUNS = json.loads((HEADING_FIXTURES / 'fleet-skill-runs-every-run.json').read_text())
NO_RUNS = json.loads((HEADING_FIXTURES / 'fleet-skill-runs-none.json').read_text())
RETRO_SUMMARY_ONLY = json.loads((HEADING_FIXTURES / 'fleet-skill-runs-without-every-run.json').read_text())
HEADING_NOW = dt.datetime(2026, 11, 16, 12, tzinfo=dt.UTC)
HEADING_REGISTER = """pursuits:
  learn-the-fleet:
    description: One thing that keeps the fleet known
    cadence: 1d
    groups:
      know-the-fleet:
        quiz-question:
          description: A quiz question
          evidence: {app: fleet, path: /quiz/answers/}
          evidence_items: answers
          evidence_time: answered_at
        sweep-repos-for-drift:
          description: Sweep the repos for drift
          evidence: {app: fleet, path: /warehouse/skill-runs, query: {skill: sweep-repos-for-drift, started_by: person, every_run: true}}
          evidence_items: runs
          evidence_time: started_at
      review-what-was-built:
        initiative-retro:
          description: Look back at an initiative
          evidence: {app: fleet, path: /warehouse/skill-runs, query: {skill: initiative-retro, started_by: person, every_run: true}}
          evidence_items: runs
          evidence_time: started_at
      practice-tools:
        awk-fields: {description: Read fields with awk, command: howto labs show awk-fields}
"""


def heading_client(store, retro_answer: dict, asked: list[dict] | None = None):
    """The service over a fleet answering the quiz and each skill's runs, as its routes answered."""

    def skill_runs(request):
        params = dict(request.url.params)
        if asked is not None:
            asked.append(params)
        return retro_answer if params.get('skill') == 'initiative-retro' else NO_RUNS

    fleet = stand_in('fleet', {'/quiz/answers/': lambda request: QUIZ_ANSWERS, '/warehouse/skill-runs': skill_runs})
    client = client_for(store, apps={'fleet': fleet}, clock=lambda: HEADING_NOW)
    save_document(client, 'pursuits', HEADING_REGISTER).raise_for_status()
    return client


def heading_items(answer: dict) -> dict[str, dict]:
    return {item['id']: item for item in answer['state']['headings']['learn-the-fleet']['items']}


def test_a_quiz_answer_or_a_skill_run_pays_the_heading(store, new_store):
    """Each item reads its own app, and a fleet that ignores `every_run` answers no runs, which reads as a failed read."""
    asked: list[dict] = []
    client = heading_client(store, RETRO_RUNS, asked)

    answer = client.get('/api/v1/next').json()
    evidence = client.get('/api/v1/pursuits/evidence').json()

    items = heading_items(answer)
    assert {name: item['done_at'] for name, item in items.items()} == {
        'awk-fields': None,
        'sweep-repos-for-drift': None,
        'quiz-question': '2026-11-14T15:00:00+00:00',
        'initiative-retro': '2026-11-15T01:35:28.373000+00:00',
    }
    assert list(items) == ['awk-fields', 'sweep-repos-for-drift', 'quiz-question', 'initiative-retro']
    assert row_named(answer, 'learn-the-fleet')['choices'] == ['Read fields with awk · howto labs show awk-fields']
    assert evidence['observed']['learn-the-fleet'] == '2026-11-15T01:35:28.373000+00:00'
    assert (evidence['errors'], evidence['undeclared']) == ({}, [])
    assert {'skill': 'initiative-retro', 'started_by': 'person', 'every_run': 'true'} in asked

    older = heading_client(new_store(), RETRO_SUMMARY_ONLY).get('/api/v1/next').json()

    failed = heading_items(older)['initiative-retro']
    assert (failed['done_at'], 'runs' in failed['error']) == (None, True)
    assert heading_items(older)['quiz-question']['done_at'] == '2026-11-14T15:00:00+00:00'
    row = row_named(older, 'learn-the-fleet')
    assert row['failed'] is True
    assert row['choices'][1] == f'initiative-retro: {failed["error"]}'


def test_log_learn_the_fleet_names_its_item(store):
    """A log without an item asks which; a named item is the one recorded, and it moves the offer to another group."""
    client = heading_client(store, NO_RUNS)
    before = client.get('/api/v1/next').json()

    unnamed = client.post('/api/v1/journal/done', json={'pursuit': 'learn', 'check': True}).json()
    unknown = client.post('/api/v1/journal/done', json={'pursuit': 'learn-the-fleet', 'check': True, 'item_id': 'nope'})
    named = client.post('/api/v1/journal/done', json={'pursuit': 'learn-the-fleet', 'check': True, 'item_id': 'initiative-retro'}).json()
    logged = client.post('/api/v1/journal/done', json={'pursuit': 'learn-the-fleet', 'item': named['chosen']})
    after = client.get('/api/v1/next', params={'reroll': 'true'}).json()

    assert before['state']['headings']['learn-the-fleet']['offered'] == 'initiative-retro'
    assert (unnamed['ask'], unnamed['chosen'], len(unnamed['choices'])) == (True, None, 4)
    assert unknown.status_code == 422
    assert (named['chosen']['id'], named['chosen']['backend'], named['names_chosen']) == ('initiative-retro', 'groups', True)
    assert logged.json()['entry']['item']['id'] == 'initiative-retro'
    assert heading_items(after)['initiative-retro']['done_at'] == HEADING_NOW.isoformat()
    assert after['state']['headings']['learn-the-fleet']['offered'] == 'awk-fields'
