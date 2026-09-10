"""
The real Voter: gauge validation, the poke that makes a vote count, and epoch rules.

Offline throughout — every chain read is stubbed.
"""

import pytest

from app.services import locks, network, voter


@pytest.fixture(autouse=True)
def _no_cached_gauge(monkeypatch):
    monkeypatch.setattr(voter, "_default_gauge_cache", None)
    monkeypatch.setattr(voter, "TARGET_GAUGE", "")


GAUGE = "0xe32939daEd7142ddFF0e13535F8A64eC362b14f3"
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


# ---- gauge selection ----------------------------------------------------------

OWNER = "0x2222222222222222222222222222222222222222"


def test_selection_refuses_to_guess_when_nothing_is_live(monkeypatch):
    """
    Voting for an arbitrary gauge hands someone else the boost the user paid for, so
    "no gauge" must reach the caller as a refusal, not a fallback.
    """
    monkeypatch.setattr(voter, "discover_gauges", lambda **kw: [])
    out = voter.select_gauge(OWNER)
    assert out["gauge"] is None
    assert "no live gauge" in out["reason"]


def test_configured_target_wins_over_every_strategy(monkeypatch):
    monkeypatch.setattr(voter, "TARGET_GAUGE", GAUGE)
    _accept_all(monkeypatch)
    monkeypatch.setattr(voter, "discover_gauges", lambda **kw: pytest.fail("no discovery"))
    out = voter.select_gauge(OWNER, strategy="least_crowded")
    assert out["gauge"] == voter.Web3.to_checksum_address(GAUGE)
    assert out["strategy"] == "configured"


def test_self_strategy_prefers_the_callers_own_gauge(monkeypatch):
    mine = "0x3333333333333333333333333333333333333333"
    monkeypatch.setattr(voter, "discover_gauges", lambda **kw: [GAUGE, mine])
    monkeypatch.setattr(voter, "owns_gauge", lambda g, o: g == mine)
    out = voter.select_gauge(OWNER, strategy="self")
    assert out["gauge"] == mine
    assert "own veBTC boost gauge" in out["reason"]


def test_self_falls_back_and_says_so_when_no_owned_gauge_is_found(monkeypatch):
    """
    A gauge nobody has voted on can't be discovered, so self-boost often can't be
    resolved. The fallback must be explicit rather than silent.
    """
    monkeypatch.setattr(voter, "discover_gauges", lambda **kw: [GAUGE, OTHER])
    monkeypatch.setattr(voter, "owns_gauge", lambda g, o: False)
    monkeypatch.setattr(voter, "gauge_weight", lambda g: 500 if g == GAUGE else 10)
    out = voter.select_gauge(OWNER, strategy="self")
    assert out["gauge"] == OTHER
    assert "could not be identified" in out["reason"]


def test_least_crowded_picks_the_lowest_weight(monkeypatch):
    monkeypatch.setattr(voter, "discover_gauges", lambda **kw: [GAUGE, OTHER])
    monkeypatch.setattr(voter, "gauge_weight", lambda g: 900 if g == GAUGE else 3)
    out = voter.select_gauge(None, strategy="least_crowded")
    assert out["gauge"] == OTHER
    assert "least crowded" in out["reason"]


def test_most_active_picks_the_highest_weight(monkeypatch):
    monkeypatch.setattr(voter, "discover_gauges", lambda **kw: [GAUGE, OTHER])
    monkeypatch.setattr(voter, "gauge_weight", lambda g: 900 if g == GAUGE else 3)
    out = voter.select_gauge(None, strategy="most_active")
    assert out["gauge"] == GAUGE
    assert "most weight" in out["reason"]


def test_unreadable_weights_still_yield_a_choice(monkeypatch):
    monkeypatch.setattr(voter, "discover_gauges", lambda **kw: [GAUGE, OTHER])
    monkeypatch.setattr(voter, "gauge_weight", lambda g: None)
    out = voter.select_gauge(None, strategy="least_crowded")
    assert out["gauge"] == GAUGE
    assert "unreadable" in out["reason"]


def test_every_choice_carries_a_reason(monkeypatch):
    """The product's whole claim is that it explains itself; a silent pick breaks it."""
    monkeypatch.setattr(voter, "discover_gauges", lambda **kw: [GAUGE])
    monkeypatch.setattr(voter, "gauge_weight", lambda g: 1)
    monkeypatch.setattr(voter, "owns_gauge", lambda g, o: False)
    for strategy in ("self", "least_crowded", "most_active"):
        out = voter.select_gauge(OWNER, strategy=strategy)
        assert out["reason"], f"{strategy} produced no reason"
        assert out["considered"] >= 1


def test_owns_gauge_is_false_when_the_read_fails(monkeypatch):
    monkeypatch.setattr(voter, "_w3", lambda: (_ for _ in ()).throw(RuntimeError("rpc")))
    assert voter.owns_gauge(GAUGE, OWNER) is False


def test_selection_is_cached_so_a_polled_ui_does_not_rescore(monkeypatch):
    """
    Scoring a slate is dozens of chain reads. Uncached, it timed out entirely when
    first measured against Matsnet.
    """
    calls = []
    monkeypatch.setattr(voter, "discover_gauges", lambda **kw: (calls.append(1), [GAUGE])[1])
    monkeypatch.setattr(voter, "gauge_weight", lambda g: 5)
    monkeypatch.setattr(voter, "owns_gauge", lambda g, o: False)

    first = voter.select_gauge(OWNER, strategy="least_crowded")
    second = voter.select_gauge(OWNER, strategy="least_crowded")
    assert first == second
    assert len(calls) == 1, "a repeated selection must not rescore the slate"


def test_different_owners_get_their_own_decision(monkeypatch):
    """Caching must not hand one wallet another wallet's gauge choice."""
    monkeypatch.setattr(voter, "discover_gauges", lambda **kw: [GAUGE, OTHER])
    monkeypatch.setattr(voter, "gauge_weight", lambda g: 5)
    monkeypatch.setattr(voter, "owns_gauge", lambda g, o: o == OWNER and g == OTHER)

    mine = voter.select_gauge(OWNER, strategy="self")
    theirs = voter.select_gauge("0x9999999999999999999999999999999999999999", strategy="self")
    assert mine["gauge"] == OTHER
    assert theirs["gauge"] != OTHER or theirs["reason"] != mine["reason"]


def test_the_client_is_reused(monkeypatch):
    built = []
    monkeypatch.setattr(voter, "_w3_client", None)
    monkeypatch.setattr(voter, "make_http_web3", lambda url: (built.append(url), object())[1])
    voter._w3()
    voter._w3()
    voter._w3()
    assert len(built) == 1, "each read dialling a new connection is what made this unusable"


def test_scoring_stops_at_the_time_budget(monkeypatch):
    """
    Reads cost 1-2.6s each on the public RPC. Without a budget, a wide slate blocks the
    request; selection must return the best it has instead.
    """
    monkeypatch.setattr(voter, "discover_gauges", lambda **kw: [GAUGE, OTHER, OWNER])
    monkeypatch.setattr(voter, "_SELECTION_BUDGET_SECONDS", 0.0)
    scored = []

    def _slow_weight(g):
        scored.append(g)
        return 7

    monkeypatch.setattr(voter, "gauge_weight", _slow_weight)
    monkeypatch.setattr(voter, "owns_gauge", lambda g, o: False)
    out = voter.select_gauge(OWNER, strategy="least_crowded")
    assert out["gauge"] is not None
    assert len(scored) == 1, "must stop once the budget is spent and one result is in hand"


def test_default_voter_address_per_network():
    assert (
        voter.default_voter_address(network_name=network.TESTNET)
        == "0x21d7bDF5a5929AD179F8cA0c9014A0B62ae6Bfd1"
    )
    assert (
        voter.default_voter_address(network_name=network.MAINNET)
        == "0x3A4a6919F70e5b0aA32401747C471eCfe2322C1b"
    )
