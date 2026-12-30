"""A pile's days over its limit, and where an owed pile with no score stands in the order."""

import datetime as dt

import pytest

from doit import dashboard
from doit import evidence
from doit import piles
from doit import pursuits
from doit import sources

NOW = dt.datetime(2026, 12, 8, 12, 0, tzinfo=dt.UTC)


def waiting(*days_ago: float) -> list[dt.datetime]:
    return [NOW - dt.timedelta(days=days) for days in days_ago]


@pytest.mark.parametrize(
    ('rows', 'limit', 'expected'),
    [
        pytest.param(waiting(1, 2, 3), 5, -2.0, id='under its limit, as rows of room'),
        pytest.param(waiting(1, 2, 3), 3, 0.0, id='at its limit'),
        # Two rows over, and 4 of 6 arrived in 28 days: 2 / (4 / 28).
        pytest.param(waiting(1, 5, 20, 27.9, 28, 40), 4, 14.0, id='over its limit, by its arrivals'),
        pytest.param(waiting(30, 40, 90), 1, None, id='over with no arrival in 28 days'),
    ],
)
def test_rows_over_the_limit_read_as_days_of_arrivals(rows, limit, expected):
    assert piles.days_over(rows, limit, NOW) == expected


REGISTER = {'walk': {'cadence': '1d'}}
PILES = {
    'old-inbox': {'adapter': piles.FLEET_INBOX, 'limit': 1, 'command': 'claude /answer-waiting'},
    'unread-review': {'adapter': piles.INGESTION_REVIEW, 'limit': 20},
}


def test_a_pile_with_no_arrivals_stays_owed_and_unpriced():
    """Its rows all began waiting before the window, so no rate prices it. It stays owed and follows every scored row."""
    walked = [pursuits.new_record('reset', 'walk', None, {}, NOW - dt.timedelta(days=5))]
    observations = {
        'pursuits': {},
        'piles': {
            'old-inbox': piles.reading(waiting(30, 40, 90), NOW),
            'unread-review': {'checked_at': NOW.isoformat(), 'error': 'ingestion answered 503 to GET /review'},
        },
    }

    state = pursuits.build_state(REGISTER, NOW, walked, observations=observations, piles=PILES)
    selection = pursuits.compute_draw(state)
    rows = {row['name']: row for row in pursuits.offer_rows(state, selection)}

    assert selection['pinned'] == ['walk', 'old-inbox', 'unread-review']
    assert (rows['old-inbox']['due'], rows['old-inbox']['score'], rows['old-inbox']['goal']) == ('over, unpriced', '', '3 waiting, limit 1')
    assert 'old-inbox' not in state['scores']
    unread = rows['unread-review']
    assert (unread['due'], unread['score'], unread['failed']) == ('not read', '', True)
    assert unread['choices'] == ['ingestion-review: ingestion answered 503 to GET /review']


def test_a_pile_drops_behind_the_owed_pursuits_once_rows_leave_it_and_climbs_back_while_none_do():
    """Its days overdue run from the read that last found a row gone, so working it hands the top to what else is owed."""
    inbox = {'old-inbox': PILES['old-inbox']}
    rows = waiting(11, 12, 13)
    payload: dict = {}

    def unused(name: str, config: dict, now: dt.datetime) -> tuple[str, dict]:
        raise AssertionError('walk declares no evidence')

    def read_then_order(found: list[dt.datetime], at: dt.datetime) -> tuple[float, list[str]]:
        def reads(name: str, config: dict, now: dt.datetime) -> tuple[str, dict]:
            return name, piles.reading(found, now)

        evidence.refreshed(payload, REGISTER, at, unused, force=True, piles=inbox, read_pile=reads)
        walked = [pursuits.new_record('reset', 'walk', None, {}, at - dt.timedelta(days=3))]
        state = pursuits.build_state(REGISTER, at, walked, observations={'pursuits': {}, 'piles': payload['piles']}, piles=inbox)
        return state['days_overdue']['old-inbox'], pursuits.compute_draw(state)['pinned']

    assert read_then_order(rows, NOW - dt.timedelta(days=10))[1] == ['walk', 'old-inbox']
    unworked, order = read_then_order(rows, NOW)
    assert (unworked, order) == (pytest.approx(10.0), ['old-inbox', 'walk'])
    unworked, order = read_then_order(rows[:2], NOW + dt.timedelta(hours=1))
    assert (unworked, order) == (0.0, ['walk', 'old-inbox'])
    unworked, order = read_then_order(rows[:2], NOW + dt.timedelta(days=5, hours=1))
    assert (unworked, order) == (pytest.approx(5.0), ['old-inbox', 'walk'])


@pytest.mark.parametrize(
    ('answer', 'lane_refuses'),
    [
        pytest.param({'schema_version': 99, 'items': []}, True, id='a newer schema'),
        pytest.param({'schema_version': 4}, True, id='no items'),
        # The lane draws an item with no start. The pile cannot place its arrival.
        pytest.param({'schema_version': 4, 'items': [{'id': 'a'}]}, False, id='an item with no start'),
    ],
)
def test_the_ingestion_pile_counts_no_answer_the_review_lane_refuses(answer, lane_refuses):
    with pytest.raises(dashboard.UnreadableReview):
        dashboard.review_pile(answer)
    [lane] = dashboard.ingestion_review_adapter(sources.Result('ingestion-review', payload=answer))
    assert lane.available is not lane_refuses
