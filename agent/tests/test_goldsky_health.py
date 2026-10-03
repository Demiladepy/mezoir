"""Goldsky subgraph health probe."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import goldsky


@pytest.fixture
def client():
    return TestClient(app)


def test_subgraph_health_unconfigured(monkeypatch):
    monkeypatch.setattr(goldsky, "SUBGRAPH_URL", "")
    status = goldsky.subgraph_health()
    assert status["configured"] is False
    assert status["reachable"] is False
    assert "not set" in (status["error"] or "")


def test_subgraph_health_ok(monkeypatch):
    monkeypatch.setattr(goldsky, "SUBGRAPH_URL", "https://example.test/gn")

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "data": {
                    "_meta": {"block": {"number": 42}, "hasIndexingErrors": False}
                }
            }

    monkeypatch.setattr(
        goldsky.requests, "post", lambda *a, **k: FakeResponse()
    )
    status = goldsky.subgraph_health()
    assert status["reachable"] is True
    assert status["block_number"] == 42
    assert status["has_indexing_errors"] is False


def test_subgraph_ready_endpoint(client, monkeypatch):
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
    body = client.get("/agent/ready/subgraph").json()
    assert body["ready"] is True
    assert body["block_number"] == 100


def test_subgraph_ready_endpoint_rejects_vote_blind_version(client, monkeypatch):
    monkeypatch.setattr(
        goldsky,
        "subgraph_health",
        lambda: {
            "configured": True,
            "reachable": True,
            "block_number": 100,
            "has_indexing_errors": False,
            "version": "0.0.2",
            "version_issue": "no Voter data source",
            "error": None,
        },
    )
    body = client.get("/agent/ready/subgraph").json()
    assert body["ready"] is False


def test_is_subgraph_ready_matches_version_gate():
    ok = {
        "configured": True,
        "reachable": True,
        "has_indexing_errors": False,
        "version_issue": None,
    }
    assert goldsky.is_subgraph_ready(ok) is True
    assert goldsky.is_subgraph_ready({**ok, "version_issue": "old"}) is False
