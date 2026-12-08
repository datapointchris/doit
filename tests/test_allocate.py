"""Tests for doit.allocate — the balance and the due date. The score is tested through the order, in test_pursuits."""

import math

from doit import allocate


def test_one_checkoff_an_interval_is_exactly_current():
    assert allocate.balance(elapsed=3.0, interval=3.0, size=1.0, done=1.0) == 0.0
    assert allocate.balance(elapsed=7.0, interval=7.0, size=45.0, done=45.0) == 0.0


def test_a_burst_counts_for_every_checkoff_it_was():
    # Three chores in one evening is three days of cover at a daily interval, and
    # nothing caps how far forward that reaches.
    assert allocate.balance(elapsed=0.0, interval=1.0, size=1.0, done=3.0) == -3.0


def test_partial_time_rolls_over_rather_than_stranding():
    # 20 minutes against a 45-minute checkoff pays 20 minutes off the balance.
    # The fragment is not rounded away and is not held aside as a remainder.
    assert allocate.balance(elapsed=1.0, interval=1.0, size=45.0, done=20.0) == 25.0
    assert allocate.balance(elapsed=1.0, interval=1.0, size=45.0, done=45.0) == 0.0


def test_four_fragments_and_one_sitting_pay_the_same_amount():
    fragments = allocate.balance(elapsed=1.0, interval=1.0, size=45.0, done=15.0 * 4)
    sitting = allocate.balance(elapsed=1.0, interval=1.0, size=45.0, done=60.0)
    assert fragments == sitting


def test_a_week_of_minutes_accrues_evenly_across_the_week():
    # A goal in minutes a week asks for its weekly amount once per week, so two
    # days into one it has asked for two sevenths.
    assert allocate.balance(elapsed=2.0, interval=allocate.WEEK_DAYS, size=1200.0, done=0.0) == 2.0 / 7.0 * 1200.0


def test_a_fortnight_away_is_owed_in_full():
    assert allocate.balance(elapsed=14.0, interval=1.0, size=1.0, done=0.0) == 14.0


def test_being_far_ahead_is_not_forgiven_either():
    assert allocate.balance(elapsed=1.0, interval=1.0, size=1.0, done=20.0) == -19.0


def test_a_pursuit_with_no_schedule_owes_nothing():
    assert allocate.balance(3.0, math.inf, 1.0, 0.0) == 0.0


def test_the_due_date_is_the_balance_on_the_one_axis_both_units_share():
    """One checkoff owed is due now, and each further checkoff is one more interval.

    Minutes and whole checkoffs cannot be read against each other, so neither is
    ever the number on screen. Days are what both convert to.
    """
    assert allocate.days_until_due(1.0, 3.0, 1.0) == 0.0
    assert allocate.days_until_due(3.0, 3.0, 1.0) == -6.0
    assert allocate.days_until_due(0.0, 3.0, 1.0) == 3.0
    assert allocate.days_until_due(90.0, 4.0, 45.0) == -4.0


def test_the_due_date_keeps_the_order_the_balance_had():
    """A rescaling, so the pursuit further behind in its own unit is further behind in days."""
    worse = allocate.days_until_due(4.0, 3.0, 1.0)
    better = allocate.days_until_due(2.0, 3.0, 1.0)

    assert worse is not None and better is not None
    assert worse < better < 0


def test_a_pursuit_with_no_schedule_is_due_at_no_time():
    assert allocate.days_until_due(1.0, 0.0, 1.0) is None
    assert allocate.days_until_due(1.0, math.inf, 1.0) is None
    assert allocate.days_until_due(1.0, 3.0, 0.0) is None
