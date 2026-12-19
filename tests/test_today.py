"""Tests for doit.today — the due list, the screen, and the day composed from the fold.

The done list is `doit.happened`'s fold over the day, tested there. What is
tested here is what today adds: what is still owed, and how the two lists sit
together.

`assemble` runs here on a round already answered, as the service hands it one.
"""

import datetime as dt
import json
from types import SimpleNamespace

import pytest

from doit import allocate
from doit import dashboard
from doit import evidence
from doit import happened
from doit import journal
from doit import lanes
from doit import sources
from doit import today
from doit import window
from doit.lanes import GridCell
from doit.lanes import Row
from doit.lanes import Urgency

# Noon, so a test can move a stamp several hours either way without crossing
# midnight and silently changing which day it lands on.
NOW = dt.datetime(2026, 7, 24, 12, 0, 0).astimezone()
TODAY = NOW.date()
DAY = window.day_of(NOW)


def done(text: str, done_at: str = '') -> GridCell:
    return GridCell(text, True, done_at=done_at)


# --- a day set ---------------------------------------------------------------


def lane_view(name, cells, meta='', hints=()):
    return dashboard.LaneView(name=name, title=name.upper(), meta=meta, grid=list(cells), hints=list(hints))


def habits_view():
    return lane_view(
        'habits',
        [GridCell('Floss', False, '2'), GridCell('Water', True, done_at='2026-07-24T13:00:00Z'), GridCell('Walk', False, '5')],
        hints=['life habits complete <id>'],
    )


def test_a_habit_left_carries_the_command_that_completes_it():
    """The dashboard prints the bare id beside a hint holding `<id>`. A due row
    has one handle column, so the two arrive joined."""
    [left] = today.set_lanes([habits_view()], [])

    assert [(row.label, row.handle) for row in left.rows] == [('Floss', 'life habits complete 2'), ('Walk', 'life habits complete 5')]


def test_a_grid_is_a_day_set_only_when_it_is_named_as_one():
    """A grid says "the whole set", not "due today". A weekly set emitted as one
    would otherwise land here as a week of work owed this afternoon."""
    assert today.set_lanes([lane_view('chores', [GridCell('Vacuum', False)])], []) == []


def test_a_day_set_that_could_not_be_read_is_reported_where_it_is_owed():
    """Found by having a grid, a failed lane has none and would leave the due list without a word."""
    [left] = today.set_lanes([lanes.unavailable('habits', 'HABITS', 'life: not logged in')], [])

    assert (left.name, left.available) == ('habits', False)


# --- appointments ------------------------------------------------------------


def upcoming_view(*rows):
    return dashboard.LaneView(name='upcoming', title='UPCOMING', rows=list(rows), hints=['life countdowns list', 'life events list'])


DENTIST = Row('today', 'Dentist', '24 Jul 2026', Urgency.DUE, 'life events show 8')


def test_only_todays_rows_come_from_a_row_based_lane():
    """`urgency != NONE` means "wants attention", not "is today".

    Learning marks DUE a fortnight out and PRs at three days, so a generic
    filter would put next week on a screen about this afternoon.
    """
    upcoming = upcoming_view(DENTIST, Row('in 9d', 'Passport expires', '02 Aug 2026', Urgency.NONE, 'life countdowns show 2'))
    learning = dashboard.LaneView(
        name='learning', title='LEARNING', rows=[Row('unit', 'Channels', 'in 11d', Urgency.DUE, 'learning show 4')]
    )

    [lane] = today.appointment_lanes([upcoming, learning])

    assert lane.name == 'upcoming'
    assert [row.text for row in lane.rows] == ['Dentist']


def test_an_appointment_says_how_late_in_its_note():
    """On the dashboard the gutter answers "how far away". Here every row is
    today or past, so that word is the note."""
    [lane] = today.appointment_lanes(
        [upcoming_view(Row('3d ago', 'Renew permit', '21 Jul 2026', Urgency.OVERDUE, 'life countdowns show 4'))]
    )

    assert lane.rows == [Row('', 'Renew permit', '3d ago', Urgency.OVERDUE, 'life countdowns show 4')]


# --- the registers -----------------------------------------------------------


def owed(review_rows=()):
    """`maintenance_lanes` over the given statuses, so each test reaches the real table of how an item is described and acted on."""
    kept = happened.Kept(registers={'review': list(review_rows), 'practice': []})
    return today.maintenance_lanes(kept, DAY, NOW)


def test_a_register_owes_what_today_has_not_cleared():
    """An item on a daily cadence done this morning still reports `overdue: 0`,
    so without subtracting what today cleared it is listed as done and owed at once."""
    rows = [
        {'id': 'brew', 'desc': 'Upgrade brew', 'overdue': 0, 'last': TODAY.isoformat()},
        {'id': 'certs', 'desc': 'Renew certs', 'overdue': 3, 'last': '2026-07-01'},
        {'id': 'fresh', 'overdue': -2, 'last': '2026-07-23'},
        {'id': 'never', 'overdue': None, 'last': None},
    ]

    [review, _] = owed(review_rows=rows)

    assert [row.label for row in review.rows] == ['never', 'certs'], 'never run ranks above any number of days late'
    assert [row.note for row in review.rows] == ['never run', '3d overdue']


def test_a_review_item_is_named_by_what_it_is_for_and_carries_its_own_command():
    [review, _] = owed(review_rows=[{'id': 'certs', 'desc': 'Renew certs', 'command': 'certbot renew', 'overdue': 3, 'last': None}])

    completes = lanes.CompletionTarget(lanes.CompletionKind.REVIEW, 'certs')
    assert review.rows == [Row('certs', 'Renew certs', '3d overdue', Urgency.OVERDUE, 'certbot renew', completes)]


def test_an_item_due_today_reads_as_due_rather_than_late():
    [review, _] = owed(review_rows=[{'id': 'brew', 'overdue': 0, 'last': '2026-07-17'}])

    assert review.rows[0].urgency == Urgency.DUE


def test_a_register_that_cannot_be_read_is_reported_where_it_is_owed():
    kept = happened.Kept(registers={'practice': []}, register_errors={'review': 'state.json: permission denied'})

    assert [(lane.name, lane.available) for lane in today.maintenance_lanes(kept, DAY, NOW)] == [('review', False), ('practice', True)]


# --- the pursuits ------------------------------------------------------------


def pursuit_state(balances, touched=()):
    """A minimal `build_state` shaped dict, for the readers that walk one.

    The evidence days come from `evidence.occurrences`, the function
    `build_state` folds them with, so they are the type the real state carries.
    """
    active = {name: {'description': f'do {name}'} for name in balances}
    return {
        'now': NOW,
        'today': TODAY,
        'active': active,
        'tracked': {},
        'watched': active,
        'balance': dict(balances),
        'checkoff_size': dict.fromkeys(balances, 1.0),
        'weekly_minutes': {},
        'intervals': dict.fromkeys(balances, 3.0),
        'due': {name: allocate.days_until_due(owed, 3.0, 1.0) for name, owed in balances.items()},
        'origins': dict.fromkeys(balances, NOW - dt.timedelta(days=30)),
        'done': dict.fromkeys(balances, 0.0),
        'suppressed': [],
        'evidence_days': evidence.occurrences({'pursuits': {name: {'dates': [TODAY.isoformat()]} for name in touched}}),
        'observed': {},
        'records': [],
    }


def done_record(pursuit: str, when: dt.datetime, **extra) -> dict:
    return {'event': journal.Event.DONE, 'pursuit': pursuit, 'occurred_at': when.isoformat(), **extra}


def test_the_pursuits_owed_run_furthest_behind_first_and_carry_a_handle():
    lane = today.pursuits_due(pursuit_state(balances={'chore': 1.0, 'socialize': 4.0}), DAY)

    assert [row.label for row in lane.rows] == ['socialize', 'chore']
    assert lane.rows[0].handle == 'doit pursuits log socialize'


def test_a_pursuit_that_is_current_is_not_owed():
    """`owing` carries why the threshold is a whole checkoff."""
    assert today.pursuits_due(pursuit_state(balances={'chore': 0.4}), DAY).rows == []


def test_a_pursuit_done_today_is_off_the_due_list_while_it_still_owes():
    """Logging it checks it off for the day, from either record. Yesterday's
    log checks off nothing today."""
    state = pursuit_state(balances={'chore': 4.0, 'read': 4.0, 'build': 4.0, 'study': 4.0}, touched=['read'])
    state['records'] = [done_record('chore', NOW), done_record('study', NOW - dt.timedelta(days=1))]

    assert [name for name, _ in today.owing(state)] == ['chore', 'read', 'build', 'study']
    assert [row.label for row in today.pursuits_due(state, DAY).rows] == ['build', 'study']


def test_a_skipped_pursuit_is_not_listed_as_owed():
    """`doit next` says skipped and does not pin it, so this list agrees."""
    state = pursuit_state(balances={'chore': 2.0, 'read': 2.0})
    state['suppressed'] = ['chore']

    assert [name for name, _ in today.owing(state)] == ['read']


def test_a_pursuit_with_no_interval_is_owed_rather_than_dropped():
    """A pursuit declaring no cadence has an infinite interval and no due date.
    One owing a checkoff is owed whether or not a date can be put on it.

    It sorts last among the owed, because a row with no date cannot be compared
    against one that has a date and guessing an order would be inventing one.
    """
    state = pursuit_state(balances={'chore': 1.0, 'undated': 1.0})
    state['intervals']['undated'] = float('inf')
    state['due']['undated'] = None

    lane = today.pursuits_due(state, DAY)

    assert [row.label for row in lane.rows] == ['chore', 'undated']
    assert lane.rows[1].note == 'due today'


def test_an_empty_register_contributes_nothing_and_is_not_an_error():
    assert today.pursuit_lanes(happened.Kept(), DAY) == []


# --- the row cap the screen draws to ------------------------------------------


@pytest.mark.parametrize('name', today.ROUTINE_GROUPS)
def test_a_routine_group_shows_ten_rows_where_a_backlog_shows_three(name):
    assert (today.due_row_cap(name), today.due_row_cap('practice')) == (10, 3)


# --- the whole document, composed ---------------------------------------------

HABITS_SOURCE = sources.Source(id='life-habits', command=['life'], adapter='life-habits')


@pytest.fixture
def frozen(monkeypatch):
    """The adapters read the wall clock, so it is pinned to the day under test."""
    held = type('Frozen', (dt.datetime,), {'now': classmethod(lambda cls, tz=None: NOW)})
    for module in (today, happened):
        monkeypatch.setattr(module, 'dt', SimpleNamespace(**vars(dt) | {'datetime': held}))


HABITS_REGISTRY = sources.Registry(completions={'life-habits': HABITS_SOURCE})


def assembled(kept: happened.Kept, registry: sources.Registry = HABITS_REGISTRY) -> today.Day:
    """The day from a round in which one habit was done, beside a dashboard holding the habits set and one appointment.

    `assemble` is asserted here and not only its parts. A unit test can satisfy
    the sentence its own name makes while the composition above it breaks that
    same sentence.
    """
    results = {'life-habits': sources.Result('life-habits', [{'name': 'Water', 'complete_date': TODAY.isoformat()}], 0, bounds=DAY)}
    return today.assemble(registry, results, [habits_view(), upcoming_view(DENTIST)], kept, DAY, NOW)


def kept_with(state=None, **registers) -> happened.Kept:
    return happened.Kept(state=state, registers={'review': [], 'practice': [], **registers})


def test_each_list_keeps_its_groups_in_one_order(frozen):
    """`assemble` carries why the due list runs appointments, pursuits, registers,
    then sets. The done list leads with the day sets, so finishing something
    never shuffles the rest."""
    state = pursuit_state(balances={'chore': 1.0})
    state['records'] = [done_record('chore', NOW)]

    day = assembled(kept_with(state))

    assert [lane.name for lane in day.done] == ['habits', 'pursuits', 'review', 'practice']
    assert [lane.name for lane in day.due] == ['upcoming', 'pursuits', 'review', 'practice', 'habits']
    assert [cell.text for cell in day.done[0].grid] == ['Water'], 'the done habits are the fold, not the dashboard grid'


def test_a_sources_yml_without_life_habits_says_so_rather_than_losing_the_habit_done_today(frozen):
    """The set no longer owes a habit ticked today, so with no done half it would sit in neither list."""
    day = assembled(kept_with(), sources.Registry())

    [done_half] = [lane for lane in day.done if lane.name == 'habits']
    assert not done_half.available
    assert 'life-habits' in done_half.reason
    assert [row.label for row in day.due[-1].rows] == ['Floss', 'Walk']
    assert day.figures is not None
    assert [entry.unavailable for entry in day.figures.checklists if entry.name == 'habits'] == [done_half.reason]


def test_a_group_that_could_not_be_read_is_said_once_in_the_due_list(frozen):
    """The fold lists it as unavailable too, and the screen would print the same failure in both lists."""
    day = assembled(happened.Kept(state_error='pursuits.yml: delay_cost must be a number above 0'))

    assert 'pursuits' not in [lane.name for lane in day.done]
    assert [(lane.name, lane.available) for lane in day.due][:2] == [('upcoming', True), ('pursuits', False)]


def test_both_lists_carry_each_lane_in_the_contract_shape(frozen):
    """Two lists, because a record appears in both under one name. Each lane
    reads back through the contract's own parser, so no consumer learns a second
    lane shape."""
    state = pursuit_state(balances={'chore': 1.0})
    state['records'] = [done_record('chore', NOW, actor='ada@laptop')]

    day = assembled(kept_with(state))

    [_, moved, *_] = lanes.from_document(json.loads(json.dumps(lanes.to_document(day.done, NOW))))
    assert [(cell.text, cell.actor, cell.done_on) for cell in moved.grid] == [('chore', 'ada@laptop', TODAY.isoformat())]
    assert dt.datetime.fromisoformat(moved.grid[0].done_at) == NOW
