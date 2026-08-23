"""
Lock duration maths. These run against no chain, so they pin the exact behaviour the
planner and the executor must agree on.
"""

import pytest

from app.services import locks

WEEK = locks.WEEK
# A Thursday 00:00 UTC, i.e. exactly on an epoch boundary.
EPOCH_BOUNDARY = 1780531200


def test_week_constant():
    assert WEEK == 604800


@pytest.mark.parametrize("days", [1, 7, 14, 21, 28])
def test_btc_never_exceeds_four_weeks(days):
    d = locks.btc_lock_duration_seconds(EPOCH_BOUNDARY, days)
    assert d <= locks.VEBTC_MAX_WEEKS * WEEK


@pytest.mark.parametrize("days", [29, 90, 365, 1460])
def test_btc_clamps_long_requests_to_ceiling(days):
    """veBTC caps at 28 days no matter what the profile asks for."""
    assert locks.btc_lock_duration_seconds(EPOCH_BOUNDARY, days) == 4 * WEEK


def test_btc_rounds_up_to_week_boundary():
    """A 1-day request still lands on the next week boundary, never mid-week."""
    ts = EPOCH_BOUNDARY + 3 * 86400  # midweek
    d = locks.btc_lock_duration_seconds(ts, 1)
    assert (ts + d) % WEEK == 0
    assert d > 0


def test_btc_duration_is_positive_across_a_full_week_of_start_times():
    for offset in range(0, WEEK, 3600 * 6):
        d = locks.btc_lock_duration_seconds(EPOCH_BOUNDARY + offset, 7)
        assert d > 0, offset
        assert d <= 4 * WEEK


def test_mezo_snaps_to_epoch_boundary():
    ts = EPOCH_BOUNDARY + 12345
    d = locks.mezo_lock_duration_seconds(ts, 7)
    assert (ts + d) % WEEK == 0


@pytest.mark.parametrize(
    "days,expected_epochs",
    [(7, 1), (14, 2), (30, 4), (365, 52), (730, 104)],
)
def test_mezo_holds_requested_number_of_epochs(days, expected_epochs):
    ts = EPOCH_BOUNDARY + 1
    d = locks.mezo_lock_duration_seconds(ts, days)
    next_epoch = ts + (WEEK - (ts % WEEK))
    assert ts + d == next_epoch + (expected_epochs - 1) * WEEK


def test_mezo_clamps_to_208_epochs():
    """4 years is the ceiling; 1460 days is right at it and must not overshoot."""
    d = locks.mezo_lock_duration_seconds(EPOCH_BOUNDARY + 1, 100_000)
    assert d <= locks.VEMEZO_MAX_EPOCHS * WEEK


def test_mezo_minimum_is_one_epoch():
    """A sub-week request must still produce a valid, non-zero lock."""
    d = locks.mezo_lock_duration_seconds(EPOCH_BOUNDARY + 1, 1)
    assert d > 0


def test_effective_days_reports_what_chain_honours():
    assert locks.effective_days(4 * WEEK) == 28.0
    # A 90-day BTC request is really 28 days — the UI must be able to say so.
    d = locks.btc_lock_duration_seconds(EPOCH_BOUNDARY, 90)
    assert locks.effective_days(d) == 28.0
