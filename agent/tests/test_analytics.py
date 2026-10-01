"""
Usage events.

Mezoir could not answer "how many people used this" because nothing counted. These
cover the counting, and the rule that matters more than the numbers: recording must
never break the request it is measuring.
"""

import pytest

from app.services import analytics, users

A = "0xAaAaAaAaAaAaAaAaAaAaAaAaAaAaAaAaAaAaAaAa"
B = "0xBbBbBbBbBbBbBbBbBbBbBbBbBbBbBbBbBbBbBbBb"


@pytest.fixture(autouse=True)
def _fresh():
    users.reset_for_tests()
    yield
    users.reset_for_tests()


def test_an_event_is_recorded_and_counted():
    analytics.record(analytics.PLAN_BUILT, A, profile="btc_heavy")
    assert analytics.counts()[analytics.PLAN_BUILT] == 1


def test_detail_round_trips():
    analytics.record(analytics.VOTE_CAST, A, token_id=798, gauge="0xabc")
    event = analytics.recent(1)[0]
    assert event["detail"]["token_id"] == 798
    assert event["name"] == analytics.VOTE_CAST


def test_addresses_are_normalised_so_one_wallet_counts_once():
    analytics.record(analytics.SIGN_IN, A.lower())
    analytics.record(analytics.SIGN_IN, A.upper().replace("0X", "0x"))
    assert analytics.distinct_wallets(analytics.SIGN_IN) == 1


def test_the_funnel_counts_wallets_not_events():
    """One enthusiastic wallet must not read as traction."""
    for _ in range(5):
        analytics.record(analytics.PLAN_BUILT, A)
    analytics.record(analytics.PLAN_BUILT, B)
    assert analytics.counts()[analytics.PLAN_BUILT] == 6
    assert analytics.funnel()["planned"] == 2


def test_the_funnel_reports_each_stage():
    analytics.record(analytics.SIGN_IN, A)
    analytics.record(analytics.PLAN_BUILT, A)
    analytics.record(analytics.VOTE_CAST, A)
    analytics.record(analytics.SIGN_IN, B)
    f = analytics.funnel()
    assert (f["signed_in"], f["planned"], f["voted"]) == (2, 1, 1)


def test_anonymous_events_are_allowed_and_not_counted_as_wallets():
    analytics.record(analytics.PLAN_BUILT, None)
    assert analytics.counts()[analytics.PLAN_BUILT] == 1
    assert analytics.distinct_wallets() == 0


def test_recording_never_raises(monkeypatch):
    """
    The agent must survive an analytics failure. A counting outage that took down
    locking would be far worse than the missing numbers.
    """
    def _explode():
        raise RuntimeError("database gone")

    monkeypatch.setattr(analytics, "engine", _explode)
    analytics.record(analytics.VOTE_CAST, A)  # must not raise


def test_reads_degrade_rather_than_raise(monkeypatch):
    def _explode():
        raise RuntimeError("database gone")

    monkeypatch.setattr(analytics, "engine", _explode)
    assert analytics.counts() == {}
    assert analytics.distinct_wallets() == 0
    assert analytics.recent() == []


def test_oversized_detail_is_truncated_not_rejected():
    analytics.record(analytics.PLAN_FAILED, A, error="x" * 5000)
    assert analytics.counts()[analytics.PLAN_FAILED] == 1


def test_summary_totals_every_event():
    analytics.record(analytics.SIGN_IN, A)
    analytics.record(analytics.PLAN_BUILT, A)
    s = analytics.summary()
    assert s["total_events"] == 2
    assert s["distinct_wallets"] == 1
