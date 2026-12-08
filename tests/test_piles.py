"""A pile's days over its limit, and where an owed pile with no score stands in the order."""

import datetime as dt

import pytest

from doit import dashboard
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
    assert 'kind' not in rows['walk']


@pytest.mark.parametrize(
    ('answer', 'refusal', 'lane_refuses'),
    [
        pytest.param({'schema_version': 99, 'items': []}, 'schema v99 is newer than this doit reads', True, id='a newer schema'),
        pytest.param({'schema_version': 4}, 'in a shape this doit does not read', True, id='no items'),
        # The lane draws an item with no start. The pile cannot place its arrival.
        pytest.param({'schema_version': 4, 'items': [{'id': 'a'}]}, 'with no waiting_since_ts', False, id='an item with no start'),
    ],
)
def test_the_ingestion_pile_counts_no_answer_the_review_lane_refuses(answer, refusal, lane_refuses):
    with pytest.raises(dashboard.UnreadableReview, match=refusal):
        dashboard.review_pile(answer)
    [lane] = dashboard.ingestion_review_adapter(sources.Result('ingestion-review', payload=answer))
    assert (not lane.available and refusal in lane.reason) == lane_refuses
