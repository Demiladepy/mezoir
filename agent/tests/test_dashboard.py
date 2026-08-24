"""
/agent/dashboard — address scoping.

The dashboard is what tells a user whether their own lock landed, so the address it
was asked about must be the address it reads, and the response must say whose wallet
it is describing. Both the Goldsky path and the RPC fallback are covered: they return
the same shape and the UI cannot tell which one served it.
"""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import gauge, goldsky, vebtc
from conftest import OPERATOR, USER


def _snapshot(owner: str, is_operator: bool) -> dict:
    return {
        "block_number": 13274544,
        "block_timestamp": 1780531200,
        "operator_address": owner,
        "operator_position_count": 2,
        "operator_total_locked_btc": 0.002,
        "operator_oldest_unlock_time": None,
        "operator_newest_unlock_time": None,
        "operator_newest_token_id": None,
        "mezo_position_count": 0,
        "mezo_total_locked": 0.0,
        "mezo_oldest_unlock_time": None,
        "mezo_newest_unlock_time": None,
        "mezo_newest_token_id": None,
        "is_operator": is_operator,
    }


@pytest.fixture
def rpc_only(monkeypatch):
    """Force the RPC fallback and record which address the snapshot was asked for."""
    asked: list[str | None] = []

    def fake_snapshot(addr=None):
        asked.append(addr)
        return _snapshot(addr or OPERATOR, addr in (None, OPERATOR))

    monkeypatch.setattr(goldsky, "try_dashboard_from_subgraph", lambda addr: None)
    monkeypatch.setattr(vebtc, "read_chain_snapshot", fake_snapshot)
    monkeypatch.setattr(
        gauge, "get_gauge_state", lambda: {"gauge_name": "MUSD/BTC LP", "total_votes": 0}
    )
    monkeypatch.setattr(gauge, "get_vote_for_token", lambda tid: 0)
    return asked


def test_reads_the_requested_address(client_app, rpc_only):
    res = client_app.get(f"/agent/dashboard?address={USER}")

    assert res.status_code == 200
    assert rpc_only == [USER], "must read the wallet it was asked about"
    body = res.json()
    assert body["operator_address"] == USER
    assert body["is_operator"] is False


def test_defaults_to_the_operator_when_no_address_given(client_app, rpc_only):
    res = client_app.get("/agent/dashboard")

    assert res.status_code == 200
    assert res.json()["is_operator"] is True


def test_rejects_a_malformed_address_rather_than_silently_showing_the_operator(
    client_app, rpc_only
):
    """
    Falling back to the operator's positions here would show the user someone else's
    balances and let them believe the lock was theirs.
    """
    res = client_app.get("/agent/dashboard?address=0xnothex")

    assert res.status_code == 400
    assert rpc_only == [], "must not read anything for an invalid address"


def test_goldsky_path_also_reports_whose_wallet_it_is(client_app, monkeypatch):
    monkeypatch.setattr(
        goldsky,
        "try_dashboard_from_subgraph",
        lambda addr: {
            "btc_positions": 1,
            "btc_total_locked": 0.001,
            "mezo_positions": 0,
            "mezo_total_locked": 0.0,
            "active_votes": [],
            "gauge_total_votes_wei": "0",
            "operator_address": addr,
            "block_number": 13274544,
        },
    )
    monkeypatch.setattr(
        gauge, "get_gauge_state", lambda: {"gauge_name": "MUSD/BTC LP", "total_votes": 0}
    )

    res = client_app.get(f"/agent/dashboard?address={USER}")

    assert res.status_code == 200
    assert res.json()["is_operator"] is False


@pytest.fixture
def client_app():
    return TestClient(app)
