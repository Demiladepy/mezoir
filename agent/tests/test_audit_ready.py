"""Unified GET /agent/ready audit."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import audit as audit_service, delegated, goldsky


@pytest.fixture
def client():
    return TestClient(app)


def test_full_ready_endpoint(client, monkeypatch):
    monkeypatch.setattr(
        delegated,
        "readiness",
        lambda require_vote=False, user_address=None: {
            "ready": True,
            "issues": [],
            "gauge_preview": None,
        },
    )
    monkeypatch.setattr(
        goldsky,
        "subgraph_health",
        lambda: {
            "configured": True,
            "reachable": True,
            "block_number": 100,
            "has_indexing_errors": False,
            "version_issue": None,
            "error": None,
        },
    )

    body = client.get("/agent/ready").json()
    assert body["ready"] is True
    assert body["health"]["status"] == "ok"
    assert body["subgraph"]["ready"] is True


def test_full_ready_fails_when_subgraph_cannot_see_votes(client, monkeypatch):
    """
    0.0.2 is reachable and answers queries, but has no Voter data source.
    /agent/ready must agree with /agent/ready/subgraph — not report AUDIT PASSED.
    """
    monkeypatch.setattr(
        delegated,
        "readiness",
        lambda require_vote=False, user_address=None: {
            "ready": True,
            "issues": [],
            "gauge_preview": None,
        },
    )
    monkeypatch.setattr(
        goldsky,
        "subgraph_health",
        lambda: {
            "configured": True,
            "reachable": True,
            "block_number": 100,
            "has_indexing_errors": False,
            "version": "0.0.2",
            "version_issue": (
                "GOLDSKY_SUBGRAPH_URL points at subgraph 0.0.2, which has no "
                "Voter data source."
            ),
            "error": None,
        },
    )

    body = client.get("/agent/ready").json()
    assert body["ready"] is False
    assert body["subgraph"]["ready"] is False
    assert any("0.0.2" in i or "Voter" in i for i in body["issues"])


def test_full_ready_collects_issues(client, monkeypatch):
    monkeypatch.setattr(
        delegated,
        "readiness",
        lambda require_vote=False, user_address=None: {
            "ready": False,
            "issues": ["operator key missing"],
            "gauge_preview": None,
        },
    )
    monkeypatch.setattr(
        goldsky,
        "subgraph_health",
        lambda: {
            "configured": False,
            "reachable": False,
            "block_number": None,
            "has_indexing_errors": None,
            "error": "GOLDSKY_SUBGRAPH_URL is not set",
        },
    )

    body = client.get("/agent/ready").json()
    assert body["ready"] is False
    assert any("operator" in i for i in body["issues"])
    assert any("GOLDSKY" in i for i in body["issues"])


def test_full_readiness_service_gauge_warning(monkeypatch):
    monkeypatch.setattr(
        delegated,
        "readiness",
        lambda require_vote=False, user_address=None: {
            "ready": True,
            "issues": [],
            "gauge_preview": {"gauge": None, "reason": "none found"},
        },
    )
    monkeypatch.setattr(
        goldsky,
        "subgraph_health",
        lambda: {
            "configured": True,
            "reachable": True,
            "block_number": 1,
            "has_indexing_errors": False,
            "version_issue": None,
            "error": None,
        },
    )

    body = audit_service.full_readiness(user_address="0x" + "11" * 20)
    assert body["ready"] is False
    assert any("boost gauge" in i for i in body["issues"])


def test_mainnet_ready_endpoint(client, monkeypatch):
    from app.services import mainnet_config

    monkeypatch.setattr(
        mainnet_config,
        "verify",
        lambda rpc_url=None: {"verified": True, "contracts": {}, "issues": []},
    )
    body = client.get("/agent/ready/mainnet").json()
    assert body["verified"] is True
