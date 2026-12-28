"""The page's history tab reads how the goals, the pursuits, the tracked week and the scenarios moved, each by name."""

import datetime as dt
import json
from pathlib import Path

from jsonschema import Draft7Validator
from stand_ins import client_for

from doit import change_history
from doit import measures

SCHEMAS = Path(__file__).resolve().parents[2] / 'schemas'
EST = dt.timezone(dt.timedelta(hours=-5))


class Clock:
    def __init__(self, at: dt.datetime) -> None:
        self.at = at

    def __call__(self) -> dt.datetime:
        self.at += dt.timedelta(milliseconds=1)
        return self.at


def on(day: str, hour: int = 10) -> dt.datetime:
    return dt.datetime.combine(dt.date.fromisoformat(day), dt.time(hour), EST)


def test_the_history_names_each_goal_pursuit_tracked_week_and_scenario_change(store):
    """On invented records of the week of 2026-11-30, a goal's set and review read beside its pursuit's pacing, the week's hours
    and a scenario's saves and delete.
    """
    clock = Clock(on('2026-11-30'))
    client = client_for(store, clock=clock)
    client.post('/api/v1/pursuits', json={'name': 'read', 'settings': {'description': 'Read', 'weekly_minutes': 300}}).raise_for_status()
    held = client.get('/api/v1/pursuits').json()['records'][0]
    client.put('/api/v1/pursuits/read', json={'settings': {'description': 'Read', 'weekly_minutes': 480}, 'version': held['version']})
    study = {'description': 'Study', 'weekly_minutes': 300}
    added = client.post('/api/v1/pursuits', json={'name': 'study', 'settings': study}).json()
    client.delete('/api/v1/pursuits/study', params={'version': added['record']['version']}).raise_for_status()
    client.post('/api/v1/pursuits', json={'name': 'study', 'settings': {**study, 'weekly_minutes': 480}}).raise_for_status()
    week = {'hours': 84, 'taken': {'job': 10}, 'habits_inside': {}, 'budget_minutes': None}
    client.put('/api/v1/tracked-week', json={**week, 'version': ''}).raise_for_status()
    loaded = client.get('/api/v1/tracked-week').json()['version']
    client.put('/api/v1/tracked-week', json={**week, 'hours': 80, 'version': loaded}).raise_for_status()
    saved = client.put('/api/v1/scenarios/longer-week', json={'text': 'week_hours: 90\n', 'version': ''}).json()
    edited = client.put('/api/v1/scenarios/longer-week', json={'text': 'week_hours: 96\n', 'version': saved['scenario']['version']}).json()
    client.delete('/api/v1/scenarios/longer-week', params={'version': edited['scenario']['version']}).raise_for_status()
    goal = {
        'statement': 'Read eight hours a week',
        'measure': 'pursuit',
        'measure_of': 'read',
        'pursuit': 'read',
        'period': '1w',
        'amount': 480,
    }
    client.put('/api/v1/goals/read-weekly', json={'settings': goal, 'version': ''}).raise_for_status()

    clock.at = on('2026-12-08')
    version = client.get('/api/v1/goals/read-weekly').json()['goal']['version']
    answered = client.post('/api/v1/goals/read-weekly/periods/2026-11-30', json={'answer': 'change', 'amount': 420, 'version': version})
    history = client.get('/api/v1/history').json()
    versions = client.get('/api/v1/goals/read-weekly/versions').json()
    scenario_versions = client.get('/api/v1/scenarios/longer-week/history').json()['versions']
    schema = json.loads((SCHEMAS / 'change-history.schema.json').read_text())

    assert answered.status_code == 200, answered.text
    Draft7Validator(schema).validate(history)
    assert schema['properties']['changes']['items']['properties']['kind']['examples'] == list(change_history.KINDS)
    assert [(version['number'], version['deleted_at'] is None) for version in scenario_versions] == [(1, True), (2, True), (3, False)]
    # The goal paces read from its first period's first day. A delete closes its version on the store's own clock, after the test's.
    assert [(change['kind'], change['name'], change['change']) for change in history['changes']] == [
        ('pursuit', 'read', 'paced by goal read-weekly'),
        ('pursuit', 'read', 'added: 5h a week'),
        ('pursuit', 'read', 'weekly_minutes 5h → 8h'),
        ('pursuit', 'study', 'added: 5h a week'),
        ('pursuit', 'study', 'added: 8h a week'),
        ('tracked week', None, 'hours 84, taken job 10'),
        ('tracked week', None, 'hours 84 → 80'),
        ('scenario', 'longer-week', 'version 1 saved'),
        ('scenario', 'longer-week', 'version 2 saved'),
        ('scenario', 'longer-week', 'deleted'),
        ('goal', 'read-weekly', 'set: 8h a week'),
        ('goal', 'read-weekly', 'period from 2026-11-30 closed, asking 8h'),
        ('goal', 'read-weekly', 'amount 8h → 7h'),
        ('goal', 'read-weekly', 'period from 2026-11-30 changed, 0h 00m of 8h'),
        ('pursuit', 'study', 'removed'),
    ]
    assert [version['settings']['amount'] for version in versions] == [480, 420]


def test_the_goal_form_offers_every_measure_the_service_reads():
    """The page offers a goal's measures from the schema's examples, so they stay the measures that have a reader."""
    schema = json.loads((SCHEMAS / 'goal-records.schema.json').read_text())
    assert schema['definitions']['settings']['properties']['measure']['examples'] == list(measures.MEASURES)
