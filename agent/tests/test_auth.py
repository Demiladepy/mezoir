"""
Wallet sign-in.

The attack cases carry the weight here: a wrong answer means one user acting as
another, so most of these are about what must be *refused*.
"""

import time

import pytest
from eth_account import Account
from eth_account.messages import encode_defunct
from fastapi.testclient import TestClient

from app.main import app
from app.services import auth, users

client = TestClient(app)

# Deterministic throwaway keys. Never used on any chain.
ALICE = Account.from_key("0x" + "11" * 32)
BOB = Account.from_key("0x" + "22" * 32)


@pytest.fixture(autouse=True)
def _clean_state(monkeypatch):
    monkeypatch.setenv("AUTH_SECRET", "test-secret-not-a-real-one")
    users.reset_for_tests()
    yield
    users.reset_for_tests()


def _sign(account, message: str) -> str:
    return account.sign_message(encode_defunct(text=message)).signature.hex()


def _sign_in(account) -> str:
    """Full handshake; returns the session token."""
    nonce = client.post("/auth/nonce", json={"address": account.address})
    assert nonce.status_code == 200, nonce.text
    message = nonce.json()["message"]
    res = client.post(
        "/auth/verify",
        json={"address": account.address, "signature": _sign(account, message)},
    )
    assert res.status_code == 200, res.text
    return res.json()["token"]


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# ---- the happy path -----------------------------------------------------------


def test_signing_the_challenge_creates_an_account_and_a_session():
    token = _sign_in(ALICE)
    me = client.get("/auth/me", headers=_bearer(token))
    assert me.status_code == 200
    assert me.json()["address"] == ALICE.address.lower()
    assert me.json()["sign_in_count"] == 1


def test_the_challenge_says_what_it_is_for():
    """Someone approving a wallet prompt must be able to read what they are agreeing to."""
    body = client.post("/auth/nonce", json={"address": ALICE.address}).json()
    message = body["message"]
    assert ALICE.address in message
    assert body["nonce"] in message
    assert "will not trigger a transaction" in message
    assert "Chain ID:" in message


def test_signing_in_twice_counts_both_and_keeps_one_account():
    _sign_in(ALICE)
    token = _sign_in(ALICE)
    assert client.get("/auth/me", headers=_bearer(token)).json()["sign_in_count"] == 2
    assert users.count_users() == 1


def test_address_case_does_not_create_a_second_account():
    """Checksum casing is presentational; two spellings are one wallet."""
    _sign_in(ALICE)
    lower = Account.from_key(ALICE.key)  # same key, address requested lowercased
    nonce = client.post("/auth/nonce", json={"address": ALICE.address.lower()}).json()
    client.post(
        "/auth/verify",
        json={
            "address": ALICE.address.lower(),
            "signature": _sign(lower, nonce["message"]),
        },
    )
    assert users.count_users() == 1


# ---- what must be refused -----------------------------------------------------


def test_a_signature_from_another_wallet_is_refused():
    """The core property: Bob must not be able to open a session as Alice."""
    nonce = client.post("/auth/nonce", json={"address": ALICE.address}).json()
    res = client.post(
        "/auth/verify",
        json={"address": ALICE.address, "signature": _sign(BOB, nonce["message"])},
    )
    assert res.status_code == 401
    assert "different wallet" in res.json()["detail"]


def test_a_nonce_cannot_be_replayed():
    """A captured signature must not open a second session."""
    nonce = client.post("/auth/nonce", json={"address": ALICE.address}).json()
    signature = _sign(ALICE, nonce["message"])
    body = {"address": ALICE.address, "signature": signature}
    assert client.post("/auth/verify", json=body).status_code == 200
    replay = client.post("/auth/verify", json=body)
    assert replay.status_code == 401
    assert "no sign-in request is pending" in replay.json()["detail"]


def test_a_failed_attempt_consumes_the_challenge():
    """Otherwise a wrong signature could be retried against the same nonce forever."""
    nonce = client.post("/auth/nonce", json={"address": ALICE.address}).json()
    client.post(
        "/auth/verify",
        json={"address": ALICE.address, "signature": _sign(BOB, nonce["message"])},
    )
    assert auth.pending_count() == 0


def test_an_expired_challenge_is_refused(monkeypatch):
    monkeypatch.setattr(auth, "NONCE_TTL_SECONDS", -1)
    challenge = auth.create_challenge(ALICE.address)
    with pytest.raises(auth.AuthError, match="expired"):
        auth.verify_signature(ALICE.address, _sign(ALICE, challenge.message))


def test_signing_a_message_we_never_issued_is_refused():
    client.post("/auth/nonce", json={"address": ALICE.address})
    forged = auth.build_message(ALICE.address, "attacker-chosen-nonce", 1, 2**31)
    res = client.post(
        "/auth/verify",
        json={"address": ALICE.address, "signature": _sign(ALICE, forged)},
    )
    assert res.status_code == 401


def test_requests_without_a_token_are_unauthorised():
    assert client.get("/auth/me").status_code == 401


def test_a_tampered_token_is_rejected():
    token = _sign_in(ALICE)
    assert client.get("/auth/me", headers=_bearer(token + "x")).status_code == 401


def test_a_token_signed_with_another_secret_is_rejected(monkeypatch):
    """The check that makes AUTH_SECRET meaningful."""
    import jwt

    forged = jwt.encode(
        {"sub": ALICE.address.lower(), "exp": int(time.time()) + 999, "iss": "mezoir"},
        "a-different-secret",
        algorithm="HS256",
    )
    assert client.get("/auth/me", headers=_bearer(forged)).status_code == 401


def test_an_expired_token_is_rejected(monkeypatch):
    monkeypatch.setattr(auth, "SESSION_TTL_SECONDS", -1)
    token = auth.issue_token(ALICE.address)
    with pytest.raises(auth.AuthError, match="expired"):
        auth.read_token(token)


def test_there_is_no_default_secret(monkeypatch):
    """
    A shipped constant would let anyone mint a session for any address. Unset must mean
    a random per-process secret, not a known one.
    """
    monkeypatch.setenv("AUTH_SECRET", "")
    monkeypatch.setattr(auth, "_ephemeral_secret", None)
    first = auth._secret()
    monkeypatch.setattr(auth, "_ephemeral_secret", None)
    second = auth._secret()
    assert first != second
    assert len(first) >= 32


def test_a_disabled_account_cannot_sign_in():
    _sign_in(ALICE)
    users.set_disabled(ALICE.address, True)
    nonce = client.post("/auth/nonce", json={"address": ALICE.address}).json()
    res = client.post(
        "/auth/verify",
        json={"address": ALICE.address, "signature": _sign(ALICE, nonce["message"])},
    )
    assert res.status_code == 401
    assert "disabled" in res.json()["detail"]


def test_disabling_an_account_invalidates_its_live_session():
    """
    Checked per request, not just at sign-in -- otherwise a banned user keeps working
    until their token happens to expire, which can be a week.
    """
    token = _sign_in(ALICE)
    assert client.get("/auth/me", headers=_bearer(token)).status_code == 200
    users.set_disabled(ALICE.address, True)
    assert client.get("/auth/me", headers=_bearer(token)).status_code == 401


def test_a_garbage_address_is_rejected():
    assert client.post("/auth/nonce", json={"address": "not-an-address"}).status_code == 400


# ---- scoping ------------------------------------------------------------------


def test_a_signed_in_user_sees_their_own_positions_not_a_requested_one(monkeypatch):
    """
    The dashboard takes ?address=. Once signed in, that parameter must not be able to
    show one user another user's positions.
    """
    seen = {}

    async def _fake(owner=None):
        seen["owner"] = owner
        return {"btc_positions": 0}

    monkeypatch.setattr("app.main._build_dashboard", _fake)
    token = _sign_in(ALICE)
    client.get(f"/agent/dashboard?address={BOB.address}", headers=_bearer(token))
    assert seen["owner"] == ALICE.address.lower()


def test_anonymous_dashboard_still_works_during_the_migration(monkeypatch):
    async def _fake(owner=None):
        return {"btc_positions": 0, "owner": owner}

    monkeypatch.setattr("app.main._build_dashboard", _fake)
    assert client.get("/agent/dashboard").status_code == 200


def test_require_auth_closes_the_body_address_fallback(monkeypatch):
    """
    Flipping REQUIRE_AUTH must stop the agent acting on an address the caller merely
    claimed in a request body.
    """
    import app.main as main

    monkeypatch.setattr(main, "REQUIRE_AUTH", True)
    res = client.post(
        "/agent/execute_delegated", json={"user_address": BOB.address}
    )
    assert res.status_code == 401


# ---- audit regressions --------------------------------------------------------


def test_an_invalid_token_is_an_error_not_anonymous():
    """
    Treating a bad token as anonymous served the operator's positions to a user whose
    session had lapsed, with nothing telling the client to sign in again.
    """
    res = client.get("/agent/dashboard", headers=_bearer("clearly-not-a-token"))
    assert res.status_code == 401


def test_an_expired_session_does_not_silently_show_operator_positions(monkeypatch):
    monkeypatch.setattr(auth, "SESSION_TTL_SECONDS", -1)
    stale = auth.issue_token(ALICE.address)
    assert client.get("/agent/dashboard", headers=_bearer(stale)).status_code == 401


def test_expired_challenges_are_swept_as_new_ones_are_issued(monkeypatch):
    """
    /auth/nonce needs no credentials and an address is 20 random bytes, so an
    unswept store is a memory-exhaustion vector.
    """
    monkeypatch.setattr(auth, "NONCE_TTL_SECONDS", -1)
    for i in range(5):
        auth.create_challenge("0x" + f"{i:040x}")
    assert auth.pending_count() <= 1


def test_pending_challenges_are_capped(monkeypatch):
    monkeypatch.setattr(auth, "MAX_PENDING_CHALLENGES", 3)
    for i in range(10):
        auth.create_challenge("0x" + f"{i:040x}")
    assert auth.pending_count() <= 3


def test_a_full_challenge_table_still_lets_someone_sign_in(monkeypatch):
    """Evicting the oldest, rather than refusing, keeps an attacker from locking
    everyone out of sign-in."""
    monkeypatch.setattr(auth, "MAX_PENDING_CHALLENGES", 2)
    for i in range(5):
        auth.create_challenge("0x" + f"{i:040x}")
    challenge = auth.create_challenge(ALICE.address)
    user = auth.verify_signature(ALICE.address, _sign(ALICE, challenge.message))
    assert user["address"] == ALICE.address.lower()


def test_a_raced_first_sign_in_does_not_fail(monkeypatch):
    """
    Two tabs signing in at once both find no row, both insert, and one hits a duplicate
    key. A valid signature must not 500 because of that.
    """
    from sqlalchemy.exc import IntegrityError

    BaseSession = users.Session
    commits = {"n": 0}

    class _LosesTheRaceOnce(BaseSession):
        def commit(self):
            commits["n"] += 1
            super().commit()
            if commits["n"] == 1:
                # The other tab's insert landed first; ours comes back a duplicate.
                raise IntegrityError("duplicate key", None, Exception("race"))

    monkeypatch.setattr(users, "Session", _LosesTheRaceOnce)
    user = users.upsert_on_sign_in(ALICE.address)
    assert user["address"] == ALICE.address.lower()
    assert commits["n"] == 2, "the retry should have run"


def test_a_challenge_issued_on_one_worker_is_verifiable_on_another():
    """
    Challenges are stored in DATABASE_URL, not process memory, so any replica that
    receives /auth/verify can consume the nonce another worker issued.
    """
    challenge = auth.create_challenge(ALICE.address)
    assert users.count_auth_challenges() == 1
    user = auth.verify_signature(ALICE.address, _sign(ALICE, challenge.message))
    assert user["address"] == ALICE.address.lower()
    assert users.count_auth_challenges() == 0
