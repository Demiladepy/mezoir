"""
The real Voter: gauge validation, the poke that makes a vote count, and epoch rules.

Offline throughout — every chain read is stubbed.
"""

import pytest

from app.services import locks, voter


@pytest.fixture(autouse=True)
def _no_cached_gauge(monkeypatch):
    monkeypatch.setattr(voter, "_default_gauge_cache", None)
    monkeypatch.setattr(voter, "TARGET_GAUGE", "")


GAUGE = "0xE32939daEd7142ddFF0e13535F8A64eC362b14f3"
OTHER = "0x1111111111111111111111111111111111111111"


def _fake_chain(monkeypatch, *, recognised=True, alive=True, voted=False, extra=None):
    """
    Stand in for the Voter's pre-vote reads.

    vote() reads isGauge/isAlive/timestamp through the contract directly rather than
    the tolerant helpers, so that an RPC failure stays distinguishable from a real No.
    """
    class _Fns:
        def isGauge(self, _a):
            return type("R", (), {"call": lambda s: recognised})()

        def isAlive(self, _a):
            return type("R", (), {"call": lambda s: alive})()

        def vote(self, token_id, gauges, weights):
            if extra is not None:
                extra["args"] = (token_id, gauges, weights)
            return "fn"

    w3 = type("W", (), {"eth": type("E", (), {
        "get_block": lambda s, _b: {"timestamp": 1_788_000_000}})()})()
    monkeypatch.setattr(voter, "_w3", lambda: w3)
    monkeypatch.setattr(voter, "_contract", lambda _w3: type("C", (), {"functions": _Fns()})())
    monkeypatch.setattr(voter, "has_voted_this_epoch", lambda t, n: voted)
    monkeypatch.setattr(voter, "_account", lambda w3: object())


def _accept_all(monkeypatch):
    monkeypatch.setattr(voter, "is_gauge", lambda a: True)
    monkeypatch.setattr(voter, "is_alive", lambda a: True)


def test_vote_refuses_an_address_that_is_not_a_gauge(monkeypatch):
    _fake_chain(monkeypatch, recognised=False)
    with pytest.raises(voter.NotAGauge, match="not a gauge"):
        voter.vote(806, OTHER)


def test_vote_refuses_a_killed_gauge(monkeypatch):
    """
    A killed gauge still answers isGauge. Voting for one reverts on-chain, so catch it
    before the fee is spent.
    """
    _fake_chain(monkeypatch, alive=False)
    with pytest.raises(voter.NotAGauge, match="killed"):
        voter.vote(806, GAUGE)


def test_vote_sends_a_single_gauge_ballot(monkeypatch):
    captured = {}
    _fake_chain(monkeypatch, extra=captured)
    monkeypatch.setattr(
        voter, "_send", lambda w3, acct, fn, gas: {"tx_hash": "0xabc", "block_number": 9}
    )

    out = voter.vote(806, GAUGE, weight=10_000)
    token_id, gauges, weights = captured["args"]
    assert token_id == 806
    assert gauges == [voter.Web3.to_checksum_address(GAUGE)]
    assert weights == [10_000]
    assert out["tx_hash"] == "0xabc"
    assert out["gauge"] == voter.Web3.to_checksum_address(GAUGE)


def test_vote_and_poke_reports_both_transactions(monkeypatch):
    monkeypatch.setattr(voter, "vote", lambda t, g, w=voter.FULL_WEIGHT: {"tx_hash": "0xvote"})
    monkeypatch.setattr(voter, "poke", lambda t: {"tx_hash": "0xpoke"})
    out = voter.vote_and_poke(806, GAUGE)
    assert out["tx_hash"] == "0xvote"
    assert out["poke_tx_hash"] == "0xpoke"
    assert out["poke_error"] is None


def test_a_failed_poke_does_not_discard_the_vote(monkeypatch):
    """
    The vote is on-chain and real even when the poke fails; anyone can poke later.
    Reporting the whole run as failed would be wrong and would invite a double vote.
    """
    monkeypatch.setattr(voter, "vote", lambda t, g, w=voter.FULL_WEIGHT: {"tx_hash": "0xvote"})

    def _boom(_):
        raise RuntimeError("poke reverted")

    monkeypatch.setattr(voter, "poke", _boom)
    out = voter.vote_and_poke(806, GAUGE)
    assert out["tx_hash"] == "0xvote"
    assert out["poke_tx_hash"] is None
    assert "poke reverted" in out["poke_error"]


def test_has_voted_this_epoch_uses_the_thursday_boundary(monkeypatch):
    now = 1_788_000_000
    same_epoch = locks.week_start(now) + 60
    monkeypatch.setattr(voter, "last_voted", lambda t: same_epoch)
    assert voter.has_voted_this_epoch(806, now) is True


def test_a_vote_in_the_previous_epoch_does_not_block_this_one(monkeypatch):
    now = 1_788_000_000
    monkeypatch.setattr(voter, "last_voted", lambda t: locks.week_start(now) - 1)
    assert voter.has_voted_this_epoch(806, now) is False


def test_never_voted_is_not_treated_as_voted(monkeypatch):
    monkeypatch.setattr(voter, "last_voted", lambda t: 0)
    assert voter.has_voted_this_epoch(806, 1_788_000_000) is False


def test_default_gauge_prefers_the_configured_target(monkeypatch):
    monkeypatch.setattr(voter, "TARGET_GAUGE", GAUGE)
    _accept_all(monkeypatch)
    monkeypatch.setattr(
        voter, "discover_gauges", lambda **kw: pytest.fail("should not discover")
    )
    assert voter.default_gauge() == voter.Web3.to_checksum_address(GAUGE)


def test_default_gauge_falls_back_when_the_target_is_dead(monkeypatch):
    monkeypatch.setattr(voter, "TARGET_GAUGE", OTHER)
    monkeypatch.setattr(voter, "is_gauge", lambda a: False)
    monkeypatch.setattr(voter, "is_alive", lambda a: False)
    monkeypatch.setattr(voter, "discover_gauges", lambda **kw: [GAUGE])
    assert voter.default_gauge() == GAUGE


def test_default_gauge_returns_none_when_nothing_is_live(monkeypatch):
    """Callers must be able to refuse to vote rather than invent a target."""
    monkeypatch.setattr(voter, "discover_gauges", lambda **kw: [])
    assert voter.default_gauge() is None


def test_gauge_summary_tolerates_no_gauge():
    assert voter.gauge_summary(None)["gauge_address"] is None


def test_reads_degrade_to_a_default_rather_than_raising(monkeypatch):
    """A partially readable snapshot beats a 500, per the service's read convention."""

    def _explode():
        raise RuntimeError("rpc down")

    monkeypatch.setattr(voter, "_w3", lambda: _explode())
    assert voter.is_gauge(GAUGE) is False
    assert voter.used_weight(806) == 0
    assert voter.last_voted(806) == 0
    assert voter.epoch_vote_end(1) is None


def test_send_simulates_before_broadcasting(monkeypatch):
    """
    An expired veMEZO position reverts with a bare custom error and burns the whole gas
    limit. Simulating first turns that into a message instead of a wasted fee.
    """
    class _Fn:
        def call(self, _opts):
            raise RuntimeError("execution reverted: 0x669567ea")

        def build_transaction(self, _opts):
            pytest.fail("must not build a transaction after a failed simulation")

    account = type("A", (), {"address": OTHER})()
    with pytest.raises(voter.PreflightFailed, match="not broadcasting"):
        voter._send(object(), account, _Fn(), gas=100)


def test_rpc_failure_is_not_reported_as_a_bad_gauge(monkeypatch):
    """
    isGauge returning False on error would make a transient RPC fault look like a wrong
    gauge address, sending the operator to debug something that was never wrong.
    """
    class _Boom:
        def __getattr__(self, _name):
            raise RuntimeError("rpc timeout")

    monkeypatch.setattr(voter, "_w3", lambda: type("W", (), {"eth": _Boom()})())
    monkeypatch.setattr(voter, "_contract", lambda w3: _Boom())
    with pytest.raises(voter.VoterUnavailable, match="could not verify"):
        voter.vote(806, GAUGE)


def test_a_second_vote_in_one_epoch_is_refused_with_a_clear_reason(monkeypatch):
    class _Fns:
        def isGauge(self, _a):
            return type("R", (), {"call": lambda s: True})()

        def isAlive(self, _a):
            return type("R", (), {"call": lambda s: True})()

    w3 = type("W", (), {"eth": type("E", (), {
        "get_block": lambda s, _b: {"timestamp": 1_788_000_000}})()})()
    monkeypatch.setattr(voter, "_w3", lambda: w3)
    monkeypatch.setattr(voter, "_contract", lambda _w3: type("C", (), {"functions": _Fns()})())
    monkeypatch.setattr(voter, "has_voted_this_epoch", lambda t, n: True)
    monkeypatch.setattr(voter, "epoch_vote_end", lambda n: 1_788_994_800)

    with pytest.raises(voter.AlreadyVotedThisEpoch, match="already voted"):
        voter.vote(806, GAUGE)


def test_gauge_label_needs_no_chain_read(monkeypatch):
    monkeypatch.setattr(voter, "_w3", lambda: pytest.fail("must not touch the chain"))
    assert "veBTC boost gauge" in voter.gauge_label(GAUGE)
    assert voter.gauge_label(None) is None


def test_empty_discovery_is_cached_so_polling_does_not_rescan(monkeypatch):
    """The dashboard asks on every refresh; an uncached miss rescans ~30 log windows."""
    calls = []

    def _discover(**kw):
        calls.append(1)
        return []

    monkeypatch.setattr(voter, "discover_gauges", _discover)
    monkeypatch.setattr(voter, "_default_gauge_checked_at", 0.0)
    assert voter.default_gauge() is None
    assert voter.default_gauge() is None
    assert voter.default_gauge() is None
    assert len(calls) == 1, "an empty result must be cached, not rediscovered each call"
