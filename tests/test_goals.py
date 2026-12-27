"""A goal's line: a count by a date divides down into an amount a period, and an amount rolls up into a date."""

import datetime as dt

import pytest

from doit import goals
from doit import window

SHELF = goals.Goal(
    name='read-the-shelf',
    statement='Read the books I own within five years',
    measure='life.books_finished',
    measure_of=None,
    pursuit='read',
    unit='books',
    target=258,
    starts_on=dt.date(2027, 1, 1),
    ends_on=dt.date(2031, 12, 31),
    period=window.period('1mo'),
    amount=4.3,
    minutes_per_unit=480,
    rate_basis='assumed',
)
PAINTING = goals.Goal(
    name='paint-weekly',
    statement='Paint once a week',
    measure='pursuit',
    measure_of='art',
    pursuit='art',
    unit='sittings',
    target=None,
    starts_on=dt.date(2026, 12, 28),
    ends_on=None,
    period=window.period('1w'),
    amount=1,
)
SITTINGS = goals.Goal(
    name='twenty-sittings',
    statement='Twenty sittings in four weeks',
    measure='pursuit',
    measure_of='study',
    pursuit='study',
    unit='sittings',
    target=20,
    starts_on=dt.date(2026, 12, 7),
    ends_on=dt.date(2027, 1, 3),
    period=window.period('1w'),
    amount=5,
)


def shown(goal: goals.Goal, amount: float, today: dt.date) -> tuple[int, float, float, int | None]:
    """One row of `doit goals show`: a year, a month and a week as the screen rounds them, and the year the target is met."""
    each = goals.readings(goal, amount)
    finish = goals.finish_on(goal, 0, amount, today)
    return round(each.per_year), round(each.per_month, 1), round(each.per_week, 2), None if finish is None else finish.year


def test_a_count_by_a_date_divides_down_and_an_amount_rolls_up():
    today = dt.date(2026, 12, 27)
    in_force = goals.proposed_amount(SHELF, 0, today)

    assert in_force == pytest.approx(4.3)
    assert in_force is not None
    assert shown(SHELF, goals.amount_for(SHELF, 16), today) == (16, 1.3, 0.31, 2043)
    assert shown(SHELF, goals.amount_for(SHELF, 20), today) == (20, 1.7, 0.38, 2039)
    assert shown(SHELF, in_force, today) == (52, 4.3, 0.99, 2031)
    assert shown(PAINTING, 1, today) == (52, 4.3, 1.0, None)
    assert goals.rate_line(SHELF, in_force, True) == 'at an assumed 8h a book, 4.3 a month asks 7h 56m a week'

    # Target or rate, week or month, ahead, behind or exact, and the last period.
    third_week = dt.date(2026, 12, 23)
    for goal, done, today_, proposed in (
        (SITTINGS, 5, third_week, 7.5),
        (SITTINGS, 18, third_week, 1.0),
        (SITTINGS, 20, third_week, 0.0),
        (SITTINGS, 17, dt.date(2027, 1, 2), 3.0),
        (SITTINGS, 17, dt.date(2027, 1, 4), None),
        (SHELF, 10, dt.date(2031, 12, 2), 248.0),
        (PAINTING, 3, today, None),
    ):
        assert goals.proposed_amount(goal, done, today_) == proposed, (goal.name, done, today_)
    assert goals.finish_on(SITTINGS, 20, 5, third_week) == third_week
    assert goals.finish_on(SITTINGS, 5, 5, third_week) == dt.date(2027, 1, 10)
    assert goals.finish_on(SITTINGS, 5, 4, third_week) == dt.date(2027, 1, 17)

    # A start never moves before the period holding today, whether the goal is new or held.
    study = {'statement': 'Twenty sittings', 'measure': 'pursuit', 'measure_of': 'study', 'period': '1w', 'amount': 5}
    for held, starts_on, kept in (
        (None, '2026-12-21', '2026-12-21'),
        (None, '2026-12-14', None),
        (SITTINGS, '2026-12-07', '2026-12-07'),
        (SITTINGS, '2026-11-30', None),
        (SITTINGS, None, '2026-12-07'),
    ):
        asked = study if starts_on is None else {**study, 'starts_on': starts_on}
        try:
            found = goals.checked('twenty-sittings', asked, {'study': {'cadence': '2d'}}, third_week, held)['starts_on']
        except ValueError:
            found = None
        assert found == kept, (held and held.name, starts_on)
