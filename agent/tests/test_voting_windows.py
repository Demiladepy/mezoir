"""
Mezo Earn's voting windows.

Both are a function of the Thursday 00:00 UTC epoch boundary, so an autonomous run can
know in advance that a vote would revert. Without these checks Mezoir fails once a
week, having paid gas to discover a rule the clock already knew.
"""

import pytest

from app.services import locks, voter

WEEK = locks.WEEK
# Any Thursday 00:00 UTC: the Unix epoch began on a Thursday, so this is exact.
EPOCH = (1_792_000_000 // WEEK) * WEEK


@pytest.mark.parametrize("offset", [0, 1, 1800, 3599])
def test_the_first_hour_of_an_epoch_is_closed(offset):
    assert locks.in_distribute_window(EPOCH + offset) is True
    assert "distribution window" in locks.voting_blocked_reason(EPOCH + offset)


@pytest.mark.parametrize("offset", [3600, 7200, WEEK // 2])
def test_voting_is_open_through_the_middle_of_the_epoch(offset):
    ts = EPOCH + offset
    assert locks.in_distribute_window(ts) is False
    assert locks.in_whitelist_window(ts) is False
    assert locks.voting_blocked_reason(ts) is None
    assert locks.seconds_until_votable(ts) == 0


@pytest.mark.parametrize("before_roll", [1, 60, 3599])
def test_the_last_hour_is_whitelist_only(before_roll):
    ts = EPOCH + WEEK - before_roll
    assert locks.in_whitelist_window(ts) is True
    assert "whitelisted" in locks.voting_blocked_reason(ts)


def test_the_two_windows_do_not_overlap():
    """An epoch is a week long; a 1h window at each end must leave the middle open."""
    closed = sum(
        1
        for offset in range(0, WEEK, 60)
        if locks.voting_blocked_reason(EPOCH + offset) is not None
    )
    assert closed == 120, "exactly two one-hour windows, sampled per minute"


def test_wait_time_points_at_the_reopening():
    inside = EPOCH + 600
    assert locks.seconds_until_votable(inside) == 3600 - 600


def test_wait_time_from_the_whitelist_window_skips_the_next_distribute_window():
    """
    The next *votable* moment after the whitelist hour is an hour into the new epoch,
    not the epoch boundary itself -- the distribute window sits in between.
    """
    ts = EPOCH + WEEK - 60
    assert locks.seconds_until_votable(ts) == 60 + 3600


def test_vote_refuses_inside_a_closed_window(monkeypatch):
    class _Fns:
        def isGauge(self, _a):
            return type("R", (), {"call": lambda s: True})()

        def isAlive(self, _a):
            return type("R", (), {"call": lambda s: True})()

    w3 = type("W", (), {"eth": type("E", (), {
        "get_block": lambda s, _b: {"timestamp": EPOCH + 60}})()})()
    monkeypatch.setattr(voter, "_w3", lambda: w3)
    monkeypatch.setattr(voter, "_contract", lambda _w3: type("C", (), {"functions": _Fns()})())
    monkeypatch.setattr(voter, "_account", lambda w3: object())

    with pytest.raises(voter.VotingWindowClosed, match="distribution window"):
        voter.vote(798, "0x" + "ab" * 20)


def test_epoch_start_matches_the_lock_boundary():
    """Votes and locks must share one definition of 'this week', or they drift."""
    for ts in (EPOCH, EPOCH + 1, EPOCH + WEEK - 1):
        assert locks.epoch_start(ts) == locks.week_start(ts)
