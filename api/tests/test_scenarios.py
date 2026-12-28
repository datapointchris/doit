"""A scenario is saved as text, read every way, set beside others, adopted in one write, and deleted with its history kept."""

import json
from pathlib import Path

from jsonschema import Draft7Validator
from referencing import Registry
from referencing import Resource
from stand_ins import client_for
from test_goals import FINISHED
from test_goals import Clock
from test_goals import book
from test_goals import local
from test_week_fit import FLEET_WEEKS
from test_week_fit import NINE_HABITS
from test_week_fit import PITCH_PURSUITS
from test_week_fit import by_name
from test_week_fit import life
from test_week_fit import registered
from test_week_fit import set_goal
from test_week_fit import set_week
from test_week_fit import warehouse

SCHEMA_FILES = [json.loads(path.read_text()) for path in (Path(__file__).resolve().parents[2] / 'schemas').glob('*.schema.json')]
SCHEMAS = Registry().with_resources((schema['$id'], Resource.from_contents(schema)) for schema in SCHEMA_FILES)

# Each scenario's text, by its name: three ways to read the invented catalog's shelf.
BOOK_SCENARIOS = {path.stem: path.read_text() for path in (Path(__file__).parent / 'book-scenarios').glob('*.yml')}

# The 2026-12-26 catalog in shape: 323 owned books, 65 finished, 16 of them in 2026, so 258 wait on the shelf.
CATALOG = [book(number, FINISHED[number] if number < len(FINISHED) else None) for number in range(323)]

# A goal whose first week passed before the week holding Sat 26 Dec, so a read takes it and an adoption refuses it.
STARTED_LAST_MONTH = """\
note: Paint weekly since November
goals:
  paint-weekly: {statement: Paint weekly, measure: pursuit, measure_of: art, pursuit: art, period: 1w, amount: 1, starts_on: 2026-11-02}
"""


def valid(urn: str, answer: dict) -> dict:
    Draft7Validator({'$ref': urn}, registry=SCHEMAS).validate(answer)
    return answer


def saved(client, name: str, text: str, version: str = '') -> dict:
    answer = client.put(f'/api/v1/scenarios/{name}', json={'text': text, 'version': version})
    assert answer.status_code == 200, answer.text
    return valid('urn:doit:scenario-writes:v1#/definitions/saved', answer.json())


def on_the_desk(store):
    """A client on Sat 26 Dec 2026 at 20:00, the register of that day, and a tracked week of 80 hours with 12 taken by the job."""
    client = client_for(
        store, apps={'life': life(NINE_HABITS, CATALOG)}, clock=Clock(local('2026-12-26', 20)), clickhouse=warehouse(FLEET_WEEKS)
    )
    registered(client, PITCH_PURSUITS)
    set_week(client, hours=80, taken={'job': 12})
    return client


def test_three_book_scenarios_compare_to_the_years_the_shelf_is_read_by(store):
    """The pitch's table: 16 a year reads the shelf by 2043, 20 a year by 2039, and the shelf in five years by 2031."""
    assert sum(1 for found in CATALOG if (found['read_finish_date'] or '').startswith('2026')) == 16
    assert sum(1 for found in CATALOG if found['read_finish_date'] is None) == 258
    client = on_the_desk(store)
    for name, text in BOOK_SCENARIOS.items():
        saved(client, name, text)

    names = ['as-2026-went', '20-a-year', 'shelf-in-five-years']
    answer = client.get('/api/v1/scenarios/compare', params=[('scenario', name) for name in names])
    assert answer.status_code == 200, answer.text
    found = valid('urn:doit:scenario-compare:v1', answer.json())
    rows = {(row['group'], row['label']): (row['cells'], row['note']) for row in found['rows']}

    assert [scenario['name'] for scenario in found['scenarios']] == names
    assert rows[('read-the-shelf', 'a year')][0] == ['16', '20', '52']
    assert rows[('read-the-shelf', 'a month')][0] == ['1.3', '1.7', '4.3']
    assert rows[('read-the-shelf', 'a week')][0] == ['0.31', '0.38', '0.99']
    assert rows[('read-the-shelf', '258 books by')][0] == ['2043', '2039', '2031']
    assert rows[('read-the-shelf', 'hours a week')] == (['2.5', '3.1', '7.9'], 'at an assumed 8h a book')
    assert rows[('fit of 84h', 'priced rows')][1] == "read's 8.0h replaced by each"


def test_a_scenario_is_created_edited_compared_adopted_and_deleted(store):
    """Adopting ends the goal that covers read before it sets the scenario's goal there, with the week, in one write.

    A refused adoption, by a plan that moved or a goal that a set would refuse, writes nothing.
    """
    client = on_the_desk(store)
    set_goal(client, 'read-eight-hours', measure='pursuit', measure_of='read', pursuit='read', amount=480)

    listed = valid('urn:doit:scenario-list:v1', client.get('/api/v1/scenarios').json())
    assert (listed['scenarios'], listed['no_scenarios_text'] is not None) == ([], True)
    assert '  read-eight-hours: {statement: read-eight-hours, measure: pursuit, measure_of: read' in listed['from_goals_text']

    shelf = BOOK_SCENARIOS['shelf-in-five-years']
    assert client.put('/api/v1/scenarios/shelf', json={'text': shelf}).status_code == 428
    assert client.put('/api/v1/scenarios/compare', json={'text': shelf, 'version': ''}).status_code == 422
    first = saved(client, 'shelf', shelf)
    assert saved(client, 'shelf', shelf, 'a-version-from-before')['changed'] is False
    edited = shelf.replace('note: Read the shelf in five years', 'note: Read the whole shelf by 2031')
    second = saved(client, 'shelf', edited, first['scenario']['version'])
    stale = client.put('/api/v1/scenarios/shelf', json={'text': shelf, 'version': first['scenario']['version']})
    assert (first['changed'], second['changed'], stale.status_code) == (True, True, 409)

    shown = valid('urn:doit:scenario:v1', client.get('/api/v1/scenarios/shelf').json())
    plan = shown['adoption']
    assert (shown['note'], shown['read_failed'], plan['refused']) == ('Read the whole shelf by 2031', None, None)
    assert plan['lines'] == [
        'adds read-the-shelf: 4.3 books a month, paces read, from 2027-01-01 to 2031-12-31',
        'ends read-eight-hours, which paces read: replaced by scenario shelf',
        'tracked week: hours 80h → 84h, taken job 12h → 10h',
    ]
    months = shown['months']
    assert (len(months), months[0]['month'], months[-1]['month'], months[-1]['goals'][0]['target_met']) == (60, '2027-01', '2031-12', True)

    saved(client, '20-a-year', BOOK_SCENARIOS['20-a-year'])
    compared = client.get('/api/v1/scenarios/compare', params=[('scenario', 'shelf'), ('scenario', '20-a-year')])
    assert [scenario['name'] for scenario in valid('urn:doit:scenario-compare:v1', compared.json())['scenarios']] == ['shelf', '20-a-year']
    priced = valid('urn:doit:week-fit:v1', client.get('/api/v1/fit', params={'scenario': 'shelf'}).json())
    goal_rows = [row['name'] for row in priced['rows'] if row['kind'] == 'goal']
    assert (priced['scenario'], priced['stated_hours'], goal_rows) == ('shelf', 84, ['read-the-shelf'])

    def held() -> tuple:
        goals = client.get('/api/v1/goals').json()['goals']
        return [(goal['name'], goal['version']) for goal in goals], client.get('/api/v1/tracked-week').json()['version']

    before = held()
    moved = client.post('/api/v1/scenarios/shelf/adopt', json={'version': shown['version'], 'plan_version': 'a-plan-never-shown'})
    saved(client, 'late', STARTED_LAST_MONTH)
    late = client.get('/api/v1/scenarios/late').json()
    refused = client.post(
        '/api/v1/scenarios/late/adopt', json={'version': late['version'], 'plan_version': late['adoption']['plan_version']}
    )
    assert (moved.status_code, refused.status_code, held()) == (409, 409, before)
    assert late['adoption']['refused'].startswith('goal paint-weekly: ')

    body = {'version': shown['version'], 'plan_version': plan['plan_version']}
    adopted = client.post('/api/v1/scenarios/shelf/adopt', json=body)
    assert adopted.status_code == 200, adopted.text
    valid('urn:doit:scenario-writes:v1#/definitions/adopted', adopted.json())
    goals = by_name(client.get('/api/v1/goals').json()['goals'])
    week = client.get('/api/v1/tracked-week').json()
    assert goals['read-eight-hours']['end_reason'] == 'replaced by scenario shelf'
    assert (goals['read-the-shelf']['settings']['amount'], week['hours'], week['taken']) == (4.3, 84, {'job': 10})
    assert client.post('/api/v1/scenarios/shelf/adopt', json=body).json()['changed'] is False

    assert client.delete('/api/v1/scenarios/shelf').status_code == 428
    deleted = client.delete('/api/v1/scenarios/shelf', params={'version': second['scenario']['version']})
    assert valid('urn:doit:scenario-writes:v1#/definitions/saved', deleted.json())['scenario']['version'] == ''
    assert client.get('/api/v1/scenarios/shelf').status_code == 404
    assert [scenario['name'] for scenario in client.get('/api/v1/scenarios').json()['scenarios']] == ['late', '20-a-year']
    history = valid('urn:doit:scenario-history:v1', client.get('/api/v1/scenarios/shelf/history').json())
    assert [(version['text'] == shelf, version['deleted_at'] is not None) for version in history['versions']] == [
        (True, False),
        (False, False),
        (False, True),
    ]
