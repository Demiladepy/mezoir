"""
Matchbox incentive data, and the yield-aware gauge choice it enables.

The rule that matters most: selection must keep working with no key, a dead API, or a
malformed response. Falling back to a structural choice is worse than following yield;
raising would stop the product.
"""

import pytest

from app.services import matchbox, voter

GAUGE_A = "0x" + "aa" * 20
GAUGE_B = "0x" + "bb" * 20
OWNER = "0x" + "cc" * 20


@pytest.fixture(autouse=True)
def _clear(monkeypatch):
    matchbox._cache.clear()
    voter._selection_cache.clear()
    yield
    matchbox._cache.clear()
    voter._selection_cache.clear()


class _Response:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


def _serve(monkeypatch, payload, status=200):
    monkeypatch.setattr(matchbox, "API_KEY", "test-key")
    monkeypatch.setattr(
        matchbox.requests, "get", lambda *a, **k: _Response(payload, status)
    )


# ---- reading incentives -------------------------------------------------------


def test_aprs_are_read_per_gauge(monkeypatch):
    _serve(monkeypatch, {"data": [
        {"gauge": GAUGE_A, "aprPercent": 12.5},
        {"gauge": GAUGE_B, "aprPercent": 3.0},
    ]})
    assert matchbox.apr_by_gauge() == {GAUGE_A.lower(): 12.5, GAUGE_B.lower(): 3.0}
    assert matchbox.gauge_apr(GAUGE_A) == 12.5


def test_an_unpriced_gauge_is_omitted_not_zeroed(monkeypatch):
    """usd: null means unknown. Treating it as 0% would rank it as the worst gauge."""
    _serve(monkeypatch, {"data": [
        {"gauge": GAUGE_A, "aprPercent": None},
        {"gauge": GAUGE_B, "aprPercent": 4.0},
    ]})
    aprs = matchbox.apr_by_gauge()
    assert GAUGE_A.lower() not in aprs
    assert aprs[GAUGE_B.lower()] == 4.0


def test_no_key_means_no_calls(monkeypatch):
    monkeypatch.setattr(matchbox, "API_KEY", "")
    monkeypatch.setattr(
        matchbox.requests, "get", lambda *a, **k: pytest.fail("must not call the API")
    )
    assert matchbox.incentives() == []
    assert matchbox.is_configured() is False


def test_a_dead_api_degrades_quietly(monkeypatch):
    monkeypatch.setattr(matchbox, "API_KEY", "test-key")

    def _boom(*a, **k):
        raise RuntimeError("connection reset")

    monkeypatch.setattr(matchbox.requests, "get", _boom)
    assert matchbox.incentives() == []
    assert matchbox.apr_by_gauge() == {}
    assert matchbox.gauge_apr(GAUGE_A) is None


def test_a_malformed_body_does_not_raise(monkeypatch):
    _serve(monkeypatch, ["not", "a", "dict"])
    assert matchbox.incentives() == []


def test_404_on_a_gauge_lookup_means_no_gauge(monkeypatch):
    _serve(monkeypatch, {"detail": "not found"}, status=404)
    assert matchbox.boost_gauge_for_vebtc(1703) is None


def test_responses_are_cached(monkeypatch):
    calls = []
    monkeypatch.setattr(matchbox, "API_KEY", "test-key")

    def _counted(*a, **k):
        calls.append(1)
        return _Response({"data": [{"gauge": GAUGE_A, "aprPercent": 1.0}]})

    monkeypatch.setattr(matchbox.requests, "get", _counted)
    matchbox.incentives()
    matchbox.incentives()
    assert len(calls) == 1, "upstream snapshots every 5 minutes; polling it is waste"


# ---- the choice it drives -----------------------------------------------------


def test_selection_follows_yield_when_prices_are_available(monkeypatch):
    monkeypatch.setattr(voter, "discover_gauges", lambda **kw: [GAUGE_A, GAUGE_B])
    # B is the least crowded, so the structural rule would pick it.
    monkeypatch.setattr(voter, "gauge_weight", lambda g: 999 if g == GAUGE_A else 1)
    monkeypatch.setattr(voter, "owns_gauge", lambda g, o: False)
    monkeypatch.setattr(
        matchbox, "apr_by_gauge", lambda: {GAUGE_A.lower(): 20.0, GAUGE_B.lower(): 2.0}
    )

    out = voter.select_gauge(OWNER, strategy="best_yield")
    assert out["gauge"] == GAUGE_A, "yield should beat 'least crowded'"
    assert out["apr_percent"] == 20.0
    assert "indicative" in out["reason"]


def test_selection_falls_back_when_nothing_is_priced(monkeypatch):
    monkeypatch.setattr(voter, "discover_gauges", lambda **kw: [GAUGE_A, GAUGE_B])
    monkeypatch.setattr(voter, "gauge_weight", lambda g: 999 if g == GAUGE_A else 1)
    monkeypatch.setattr(voter, "owns_gauge", lambda g, o: False)
    monkeypatch.setattr(matchbox, "apr_by_gauge", dict)

    out = voter.select_gauge(OWNER, strategy="least_crowded")
    assert out["gauge"] == GAUGE_B
    assert "least crowded" in out["reason"]


def test_self_still_wins_over_yield(monkeypatch):
    """Boosting the caller's own position is the point of holding veMEZO."""
    monkeypatch.setattr(voter, "discover_gauges", lambda **kw: [GAUGE_A, GAUGE_B])
    monkeypatch.setattr(voter, "owns_gauge", lambda g, o: g == GAUGE_B)
    monkeypatch.setattr(
        matchbox, "apr_by_gauge", lambda: {GAUGE_A.lower(): 99.0}
    )
    out = voter.select_gauge(OWNER, strategy="self")
    assert out["gauge"] == GAUGE_B
    assert "own veBTC boost gauge" in out["reason"]


def test_every_yield_choice_still_carries_a_reason(monkeypatch):
    monkeypatch.setattr(voter, "discover_gauges", lambda **kw: [GAUGE_A])
    monkeypatch.setattr(voter, "gauge_weight", lambda g: 5)
    monkeypatch.setattr(voter, "owns_gauge", lambda g, o: False)
    monkeypatch.setattr(matchbox, "apr_by_gauge", lambda: {GAUGE_A.lower(): 7.5})
    out = voter.select_gauge(OWNER, strategy="best_yield")
    assert out["reason"]
    assert out["apr_is_indicative"] is True


def test_status_reports_unconfigured_without_a_key(monkeypatch):
    monkeypatch.setattr(matchbox, "API_KEY", "")
    s = matchbox.status()
    assert s["configured"] is False
    assert "falls back" in s["note"]


def test_a_rejected_key_is_not_retried_on_every_call(monkeypatch):
    """
    A malformed or revoked key fails identically on every endpoint. Retrying it per
    gauge selection floods the log and the API for no chance of a different answer.
    """
    calls = []
    monkeypatch.setattr(matchbox, "API_KEY", "mbx_test_broken")
    monkeypatch.setattr(matchbox, "_auth_failed_at", 0.0)

    def _unauthorised(*a, **k):
        calls.append(1)
        return _Response({"error": {"message": "Malformed API key."}}, status=401)

    monkeypatch.setattr(matchbox.requests, "get", _unauthorised)
    matchbox.incentives()
    matchbox.incentives()
    matchbox.current_epoch()
    assert len(calls) == 1, "one rejection is enough to stop asking"


def test_status_distinguishes_a_rejected_key_from_an_unset_one(monkeypatch):
    monkeypatch.setattr(matchbox, "API_KEY", "mbx_test_broken")
    monkeypatch.setattr(matchbox, "_auth_failed_at", 0.0)
    monkeypatch.setattr(
        matchbox.requests,
        "get",
        lambda *a, **k: _Response({"error": {"message": "Malformed API key."}}, status=401),
    )
    matchbox.incentives()
    s = matchbox.status()
    assert s["configured"] is True
    assert s["reachable"] is False
    assert "rejected" in s["note"]


def test_selection_still_works_with_a_rejected_key(monkeypatch):
    """The product must not degrade past 'picks a gauge' because billing lapsed."""
    monkeypatch.setattr(matchbox, "API_KEY", "mbx_test_broken")
    monkeypatch.setattr(matchbox, "_auth_failed_at", 0.0)
    monkeypatch.setattr(
        matchbox.requests,
        "get",
        lambda *a, **k: _Response({"error": {"message": "Malformed API key."}}, status=401),
    )
    monkeypatch.setattr(voter, "discover_gauges", lambda **kw: [GAUGE_A, GAUGE_B])
    monkeypatch.setattr(voter, "gauge_weight", lambda g: 999 if g == GAUGE_A else 1)
    monkeypatch.setattr(voter, "owns_gauge", lambda g, o: False)
    out = voter.select_gauge(OWNER, strategy="least_crowded")
    assert out["gauge"] == GAUGE_B
