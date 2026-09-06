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

    body = client.get("/agent/ready/delegated").json()
    assert body["ready"] is True
    assert body["issues"] == []


def test_delegated_vote_requires_operator_key(client, monkeypatch):
    monkeypatch.setenv("AGENT_OPERATOR_ADDRESS", OPERATOR)
    monkeypatch.delenv("AGENT_OPERATOR_PRIVATE_KEY", raising=False)
    monkeypatch.setattr(accounts, "operator_private_key_configured", lambda: False)
    monkeypatch.setattr(vebtc, "VEBTC_PROXY", "0x38E35d92E6Bfc6787272A62345856B13eA12130a")
    monkeypatch.setattr(vemezo, "VEMEZO_PROXY", "0xaCE816CA2bcc9b12C59799dcC5A959Fb9b98111b")

    plan = delegated.readiness(require_vote=False)
    vote = delegated.readiness(require_vote=True)

    assert plan["ready"] is True
    assert vote["ready"] is False
    assert any("AGENT_OPERATOR_PRIVATE_KEY" in i for i in vote["issues"])
