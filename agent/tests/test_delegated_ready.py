"""Readiness checks for the v0.2 delegated vote path."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import accounts, delegated, vebtc, vemezo
from conftest import OPERATOR


@pytest.fixture
def client():
    return TestClient(app)


def test_delegated_plan_ready_on_testnet_defaults(client, monkeypatch):
    monkeypatch.setenv("AGENT_OPERATOR_ADDRESS", OPERATOR)
    monkeypatch.setattr(vebtc, "VEBTC_PROXY", "0x38E35d92E6Bfc6787272A62345856B13eA12130a")
    monkeypatch.setattr(vemezo, "VEMEZO_PROXY", "0xaCE816CA2bcc9b12C59799dcC5A959Fb9b98111b")
    monkeypatch.setattr(delegated, "_rpc_reachable", lambda: (True, 123, None))
    monkeypatch.setattr(delegated, "_voter_reachable", lambda: (True, None))

    body = client.get("/agent/ready/delegated").json()
    assert body["ready"] is True
    assert body["issues"] == []
    assert body["rpc_block_number"] is None


def test_delegated_ready_previews_gauge_for_user(client, monkeypatch):
    monkeypatch.setenv("AGENT_OPERATOR_ADDRESS", OPERATOR)
    monkeypatch.setattr(accounts, "operator_private_key_configured", lambda: True)
    monkeypatch.setattr(vebtc, "VEBTC_PROXY", "0x38E35d92E6Bfc6787272A62345856B13eA12130a")
    monkeypatch.setattr(vemezo, "VEMEZO_PROXY", "0xaCE816CA2bcc9b12C59799dcC5A959Fb9b98111b")
    monkeypatch.setattr(delegated, "_rpc_reachable", lambda: (True, 1, None))
    monkeypatch.setattr(delegated, "_voter_reachable", lambda: (True, None))
    monkeypatch.setattr(
        "app.services.voter.select_gauge",
        lambda owner=None, strategy=None: {
            "gauge": "0xe32939daEd7142ddFF0e13535F8A64eC362b14f3",
            "reason": "stub",
            "strategy": "self",
            "considered": 1,
        },
    )

    body = client.get(f"/agent/ready/delegated?vote=true&user={OPERATOR}").json()
    assert body["ready"] is True
    assert body["gauge_preview"]["gauge"].startswith("0x")


def test_delegated_vote_requires_operator_key(client, monkeypatch):
    monkeypatch.setenv("AGENT_OPERATOR_ADDRESS", OPERATOR)
    monkeypatch.delenv("AGENT_OPERATOR_PRIVATE_KEY", raising=False)
    monkeypatch.setattr(accounts, "operator_private_key_configured", lambda: False)
    monkeypatch.setattr(vebtc, "VEBTC_PROXY", "0x38E35d92E6Bfc6787272A62345856B13eA12130a")
    monkeypatch.setattr(vemezo, "VEMEZO_PROXY", "0xaCE816CA2bcc9b12C59799dcC5A959Fb9b98111b")
    monkeypatch.setattr(delegated, "_rpc_reachable", lambda: (True, 1, None))
    monkeypatch.setattr(delegated, "_voter_reachable", lambda: (True, None))

    plan = delegated.readiness(require_vote=False)
    vote = delegated.readiness(require_vote=True)

    assert plan["ready"] is True
    assert vote["ready"] is False
    assert any("AGENT_OPERATOR_PRIVATE_KEY" in i for i in vote["issues"])
