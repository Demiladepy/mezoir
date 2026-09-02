"""
On mainnet the shared-operator-key endpoints must be closed by default.

These assert the guard at the HTTP boundary, not just in the helper: the risk being
covered is a real one -- /agent/execute_stream takes an amount from the query string
and spends the operator's BTC, so on mainnet an open endpoint is an open wallet.
"""

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
# Once the gate is lifted these endpoints reach the chain, which is unreachable
# offline. Surface that as a 500 response instead of an exception, so the test can
# still assert the distinction that matters: not-403.
permissive_client = TestClient(app, raise_server_exceptions=False)

OPERATOR_SIGNED_CALLS = [
    ("post", "/agent/lock_btc", {"amount_btc": 0.001, "duration_days": 7}),
    ("post", "/agent/lock_mezo", {"amount_mezo": 0.001, "duration_days": 7}),
    ("post", "/agent/execute", {"intent": "maximize yield", "amount_btc": 0.001}),
    ("get", "/agent/execute_stream?intent=maximize+yield&amount_btc=0.001", None),
]


@pytest.fixture
def on_mainnet(monkeypatch):
    monkeypatch.setenv("MEZO_NETWORK", "mainnet")
    monkeypatch.setenv("ALLOW_OPERATOR_SIGNING_ON_MAINNET", "")


def _call(method: str, path: str, body, http=client):
    if method == "post":
        return http.post(path, json=body)
    return http.get(path)


@pytest.mark.parametrize("method, path, body", OPERATOR_SIGNED_CALLS)
def test_operator_signed_endpoints_are_closed_on_mainnet(on_mainnet, method, path, body):
    response = _call(method, path, body)
    assert response.status_code == 403
    detail = response.json()["detail"]
    # The error has to point at the path that does work, or it just looks broken.
    assert "/agent/plan" in detail


@pytest.mark.parametrize("method, path, body", OPERATOR_SIGNED_CALLS)
def test_opt_in_reopens_them(monkeypatch, on_mainnet, method, path, body):
    monkeypatch.setenv("ALLOW_OPERATOR_SIGNING_ON_MAINNET", "true")
    response = _call(method, path, body, http=permissive_client)
    # Anything but the 403: these reach the chain, which is unreachable in tests.
    assert response.status_code != 403


def test_planning_still_works_on_mainnet(on_mainnet):
    """
    The user-signed path is the one that should survive the mainnet cutover -- it
    holds no keys, so gating it would disable the product for no safety gain.
    """
    response = client.post(
        "/agent/plan",
        json={
            "intent": "maximize yield",
            "amount_btc": 0.001,
            "user_address": "0x1111111111111111111111111111111111111111",
        },
    )
    assert response.status_code != 403
