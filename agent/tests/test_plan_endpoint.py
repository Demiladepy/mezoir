"""
/agent/plan — the v0.2 user-owned path.

The contract under test: it returns signable calldata, it never touches a key, and it
never sends anything on-chain. The chain read is stubbed so this runs offline.
"""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import transactions, vebtc
from conftest import OPERATOR, USER

SNAPSHOT = {
    "block_number": 13274544,
    "block_timestamp": 1780531200,
    "operator_address": USER,
    "operator_position_count": 0,
    "operator_total_locked_btc": 0.0,
    "operator_oldest_unlock_time": None,
    "operator_newest_unlock_time": None,
    "operator_newest_token_id": None,
    "mezo_position_count": 0,
    "mezo_total_locked": 0.0,
    "mezo_oldest_unlock_time": None,
    "mezo_newest_unlock_time": None,
    "mezo_newest_token_id": None,
    "is_operator": False,
}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(vebtc, "read_chain_snapshot", lambda addr=None: dict(SNAPSHOT))
    return TestClient(app)


@pytest.fixture
def no_chain_writes(monkeypatch):
    """Trip a failure if anything in the plan path tries to broadcast."""
    def explode(*_a, **_k):
        raise AssertionError("planning must not send transactions")

    monkeypatch.setattr(vebtc, "lock_btc", explode)
    monkeypatch.setattr(vebtc, "set_allowed_manager", explode)


def post(client, **overrides):
    body = {"intent": "Maximize my BTC yield", "amount_btc": 0.001, "user_address": USER}
    body.update(overrides)
    return client.post("/agent/plan", json=body)


class TestContract:
    def test_returns_a_plan(self, client, no_chain_writes):
        r = post(client)
        assert r.status_code == 200
        body = r.json()
        assert body["plan"]
        assert body["manager_address"] == OPERATOR

    def test_echoes_the_parsed_intent_and_snapshot(self, client, no_chain_writes):
        body = post(client).json()
        assert body["intent_parsed"]["raw"] == "Maximize my BTC yield"
        assert body["chain_snapshot"]["block_number"] == 13274544

    def test_includes_the_deliberation(self, client, no_chain_writes):
        body = post(client).json()
        (decision,) = body["decisions"]
        assert decision["step"] == "lock_choice"
        assert decision["options"]
        assert decision["chosen"]["id"] in {o["id"] for o in decision["options"]}

    def test_explanation_matches_the_chosen_asset(self, client, no_chain_writes):
        body = post(client).json()
        assert "lock your BTC" in body["explanation"]


class TestSignability:
    def test_every_user_step_has_transactions(self, client, no_chain_writes):
        for step in post(client).json()["plan"]:
            if step["signer"] == "user":
                assert step["transactions"], step["action"]

    def test_payloads_carry_no_signing_material(self, client, no_chain_writes):
        for step in post(client).json()["plan"]:
            for tx in step["transactions"]:
                assert set(tx) == {
                    "to", "data", "value", "chainId", "label", "description"
                }

    def test_the_plan_never_asks_for_a_reverting_delegation(
        self, client, no_chain_writes
    ):
        """
        setAllowedManager is team-only on both networks, so a user signing it always
        burns a fee for nothing. A mined end-to-end run is what finally showed this;
        before that the step looked fine in every offline test.
        """
        actions = [s["action"] for s in post(client).json()["plan"]]
        assert "set_allowed_manager" not in actions
        assert "set_allowed_manager_mezo" not in actions

    def test_authorisation_waits_for_the_lock(self, client, no_chain_writes):
        """
        The agent is authorised by approving the minted NFT, and its token id only
        exists once the lock mines -- so the plan ends at the lock and the approve
        comes from POST /agent/plan_boost afterwards.
        """
        actions = [s["action"] for s in post(client).json()["plan"]]
        assert "lock_btc" in actions
        assert not any("approve_nft" in a for a in actions), (
            "an approve cannot be built before the lock reveals the token id"
        )


class TestValidation:
    def test_rejects_a_malformed_address(self, client):
        assert post(client, user_address="0xnope").status_code == 400

    def test_rejects_non_positive_amount(self, client):
        assert post(client, amount_btc=0).status_code == 422

    def test_rejects_empty_intent(self, client):
        assert post(client, intent="").status_code == 422

    def test_address_is_optional(self, client, no_chain_writes):
        body = {"intent": "Maximize my BTC yield", "amount_btc": 0.001}
        assert client.post("/agent/plan", json=body).status_code == 200

    def test_unreadable_chain_returns_503_not_a_bad_plan(self, monkeypatch):
        """Without a block timestamp the durations would be nonsense."""
        broken = dict(SNAPSHOT, block_timestamp=None)
        monkeypatch.setattr(vebtc, "read_chain_snapshot", lambda addr=None: dict(broken))
        r = TestClient(app).post(
            "/agent/plan", json={"intent": "Maximize my BTC yield", "amount_btc": 0.001}
        )
        assert r.status_code == 503

    def test_amount_mezo_is_accepted(self, client, no_chain_writes):
        r = post(client, intent="MEZO-heavy voting boost", amount_mezo=0.05)
        assert r.status_code == 200

    def test_unknown_action_surfaces_as_an_error(self, client, monkeypatch):
        """A plan step with no signable form must not be silently dropped."""
        monkeypatch.setattr(
            transactions, "build_for_action",
            lambda *_a, **_k: (_ for _ in ()).throw(ValueError("no user-signed form")),
        )
        assert post(client).status_code == 500


class TestPlanVote:
    def test_returns_unsigned_vote_and_poke(self, client, monkeypatch):
        from app.services import voter

        monkeypatch.setattr(
            voter,
            "select_gauge",
            lambda *_a, **_k: {
                "gauge": "0x" + "e3" * 20,
                "reason": "test",
                "strategy": "self",
                "considered": 1,
            },
        )
        r = client.post(
            "/agent/plan_vote",
            json={"user_address": USER, "token_id": 7},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["signer"] == "user"
        assert len(body["transactions"]) == 2
        assert body["token_id"] == 7
