"""
/agent/execute_delegated — the agent voting under its delegation.

This is the only v0.2 path that signs with the operator key, so the guard that matters
is ownership: the agent must refuse to spend its gas voting with a position the caller
does not own. Chain access is stubbed throughout; this runs offline.
"""

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.main import app
from app.services import strategy, users, vemezo, voter
from conftest import USER

OTHER = "0x00000000000000000000000000000000000000ff"

VOTE_RECEIPT = {"tx_hash": "0xabc123", "block_number": 13274545}


@pytest.fixture
def client(monkeypatch):
    users.reset_for_tests()
    monkeypatch.setattr("app.services.delegated.assert_vote_ready", lambda: None)
    yield TestClient(app)
    users.reset_for_tests()


GAUGE = "0xe32939daEd7142ddFF0e13535F8A64eC362b14f3"


@pytest.fixture
def votes(monkeypatch):
    """Record vote calls instead of broadcasting them."""
    calls: list[tuple[int, int]] = []

    def fake_vote(token_id, gauge_address, weight=voter.FULL_WEIGHT):
        calls.append((int(token_id), int(weight)))
        return dict(VOTE_RECEIPT, poke_tx_hash="0xpoke", poke_error=None)

    monkeypatch.setattr(voter, "vote_and_poke", fake_vote)
    monkeypatch.setattr(
        voter,
        "select_gauge",
        lambda owner=None, strategy=None: {
            "gauge": GAUGE,
            "reason": "stubbed",
            "strategy": "test",
            "considered": 1,
        },
    )
    monkeypatch.setattr(
        voter,
        "gauge_summary",
        lambda g: {"gauge_address": g, "gauge_name": "MUSD/BTC LP", "gauge_weight": 0},
    )
    return calls


def test_votes_with_newest_position_when_token_omitted(client, votes, monkeypatch):
    monkeypatch.setattr(
        vemezo,
        "list_operator_positions_mezo",
        lambda addr=None: [{"token_id": 7}, {"token_id": 9}],
    )
    monkeypatch.setattr(vemezo, "owner_of_mezo", lambda tid: USER)

    res = client.post("/agent/execute_delegated", json={"user_address": USER})

    assert res.status_code == 200
    body = res.json()
    assert body["token_id"] == 9
    assert body["tx_hash"] == "0xabc123"
    assert body["gauge_name"] == "MUSD/BTC LP"
    assert votes == [(9, strategy.DEFAULT_VOTE_WEIGHT_WEI)]


def test_refuses_to_vote_with_a_position_the_caller_does_not_own(
    client, votes, monkeypatch
):
    monkeypatch.setattr(vemezo, "owner_of_mezo", lambda tid: OTHER)

    res = client.post(
        "/agent/execute_delegated", json={"user_address": USER, "token_id": 9}
    )

    assert res.status_code == 403
    assert votes == [], "must not spend operator gas on someone else's position"


def test_404_when_the_user_has_no_position(client, votes, monkeypatch):
    monkeypatch.setattr(vemezo, "list_operator_positions_mezo", lambda addr=None: [])

    res = client.post("/agent/execute_delegated", json={"user_address": USER})

    assert res.status_code == 404
    assert votes == []


def test_rejects_a_malformed_address(client, votes):
    res = client.post("/agent/execute_delegated", json={"user_address": "not-an-address"})

    assert res.status_code == 400
    assert votes == []


def test_unreadable_owner_does_not_vote(client, votes, monkeypatch):
    monkeypatch.setattr(vemezo, "owner_of_mezo", lambda tid: None)

    res = client.post(
        "/agent/execute_delegated", json={"user_address": USER, "token_id": 9}
    )

    assert res.status_code == 502
    assert votes == []


def test_explicit_weight_is_used(client, votes, monkeypatch):
    monkeypatch.setattr(vemezo, "owner_of_mezo", lambda tid: USER)

    res = client.post(
        "/agent/execute_delegated",
        json={"user_address": USER, "token_id": 4, "weight_wei": 5},
    )

    assert res.status_code == 200
    assert res.json()["weight_wei"] == "5"
    assert votes == [(4, 5)]


def test_second_vote_for_the_same_address_is_rate_limited(client, votes, monkeypatch):
    monkeypatch.setattr(vemezo, "owner_of_mezo", lambda tid: USER)
    body = {"user_address": USER, "token_id": 9}

    assert client.post("/agent/execute_delegated", json=body).status_code == 200
    second = client.post("/agent/execute_delegated", json=body)

    assert second.status_code == 429
    assert len(votes) == 1, "cooldown must stop a second vote from being broadcast"


def test_rate_limit_is_per_address(client, votes, monkeypatch):
    monkeypatch.setattr(vemezo, "owner_of_mezo", lambda tid: USER)
    monkeypatch.setattr(main, "DELEGATED_VOTE_COOLDOWN_SECONDS", 3600)
    client.post("/agent/execute_delegated", json={"user_address": USER, "token_id": 9})

    # A different wallet is a different subject and must not inherit the cooldown.
    monkeypatch.setattr(vemezo, "owner_of_mezo", lambda tid: OTHER)
    res = client.post(
        "/agent/execute_delegated", json={"user_address": OTHER, "token_id": 4}
    )

    assert res.status_code == 200
    assert len(votes) == 2


def test_a_failed_vote_clears_cooldown_so_the_caller_can_retry(client, votes, monkeypatch):
    """A vote that never lands should not lock the user out for 30s."""
    monkeypatch.setattr(vemezo, "owner_of_mezo", lambda tid: USER)
    attempts = {"n": 0}

    def flaky(*_a, **_k):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise RuntimeError("simulation reverted")
        return dict(VOTE_RECEIPT, poke_tx_hash="0xpoke", poke_error=None)

    monkeypatch.setattr(voter, "vote_and_poke", flaky)
    body = {"user_address": USER, "token_id": 9}

    assert client.post("/agent/execute_delegated", json=body).status_code == 502
    assert client.post("/agent/execute_delegated", json=body).status_code == 200


def test_rejected_requests_do_not_consume_the_cooldown(client, votes, monkeypatch):
    """A 403 never reaches the chain, so it must not lock the caller out."""
    monkeypatch.setattr(vemezo, "owner_of_mezo", lambda tid: OTHER)
    body = {"user_address": USER, "token_id": 9}
    assert client.post("/agent/execute_delegated", json=body).status_code == 403

    monkeypatch.setattr(vemezo, "owner_of_mezo", lambda tid: USER)
    assert client.post("/agent/execute_delegated", json=body).status_code == 200
    assert votes == [(9, strategy.DEFAULT_VOTE_WEIGHT_WEI)]


def test_ownership_check_is_case_insensitive(client, votes, monkeypatch):
    """A wallet sending a lowercase address still owns its position."""
    monkeypatch.setattr(vemezo, "owner_of_mezo", lambda tid: USER)

    res = client.post(
        "/agent/execute_delegated",
        json={"user_address": USER.lower(), "token_id": 9},
    )

    assert res.status_code == 200
    assert votes == [(9, strategy.DEFAULT_VOTE_WEIGHT_WEI)]


def test_poke_only_skips_vote_and_cooldown(client, monkeypatch):
    """After a vote lands, poke-only retry must not re-vote or hit cooldown."""
    monkeypatch.setattr(vemezo, "owner_of_mezo", lambda tid: USER)
    poke_calls: list[int] = []

    def fake_poke(token_id):
        poke_calls.append(int(token_id))
        return {"tx_hash": "0xpokeonly", "block_number": 99, "token_id": token_id}

    monkeypatch.setattr(voter, "poke", fake_poke)
    monkeypatch.setattr(voter, "vote_and_poke", lambda *a, **k: (_ for _ in ()).throw(
        AssertionError("vote_and_poke must not run for poke_only")
    ))

    body = {"user_address": USER, "token_id": 9, "poke_only": True}
    res = client.post("/agent/execute_delegated", json=body)

    assert res.status_code == 200
    data = res.json()
    assert data["poke_only"] is True
    assert data["tx_hash"] == "0xpokeonly"
    assert poke_calls == [9]
