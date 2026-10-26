import pytest
"""
Mainnet BoostVoter path: gauge mapping, pokeBoost, NFT approve, no setAllowedManager.

Offline — every chain read is stubbed.
"""

from fastapi.testclient import TestClient
from web3 import Web3

from app.main import app
from app.services import contracts, strategy, transactions, vebtc, vemezo, voter
from app.services.intent import Intent
from conftest import OPERATOR, USER
from test_transactions import BLOCK_TS, assert_wallet_ready, selector

GAUGE = "0x449b06b9b6c9b649b610105d1a5e337e1d6d3d1e"
MINE = 6033


def test_mainnet_voter_is_boost_voter_not_legacy():
    assert contracts.MAINNET_VOTER == "0x2Ba614a598Cffa5a19d683cDCA97bac3a49313d1"
    assert contracts.MAINNET_VEBTC_VOTER == "0x3A4a6919F70e5b0aA32401747C471eCfe2322C1b"
    assert contracts.MAINNET_VOTER != contracts.MAINNET_VEBTC_VOTER
    assert voter.default_voter_address(network_name="mainnet") == contracts.MAINNET_VOTER


# Stands in for the restricted executor contract.
EXECUTOR = "0x" + "ee" * 20


def test_create_boost_gauge_selector_and_factory(monkeypatch):
    monkeypatch.setattr(voter, "BOOST_FACTORY_ADDRESS", contracts.MAINNET_BOOST_FACTORY)
    monkeypatch.setattr(voter, "VOTER_ADDRESS", contracts.MAINNET_VOTER)
    (tx,) = transactions.build_create_boost_gauge(MINE)
    assert_wallet_ready(tx)
    assert tx["to"] == Web3.to_checksum_address(contracts.MAINNET_VOTER)
    assert tx["data"].startswith(
        selector("createBoostGauge(address,uint256,address[],bytes[])")
    )
    assert contracts.MAINNET_BOOST_FACTORY[2:].lower() in tx["data"].lower()


def test_approve_nft_is_erc721_approve_not_set_allowed_manager(monkeypatch):
    monkeypatch.setattr(voter, "is_contract", lambda a: True)
    (tx,) = transactions.build_approve_nft(EXECUTOR, 42, is_mezo=True)
    assert_wallet_ready(tx)
    assert tx["data"].startswith(selector("approve(address,uint256)"))
    assert not tx["data"].startswith(selector("setAllowedManager(address)"))
    assert "transfer" in tx["description"].lower()


def test_approve_refuses_an_eoa(monkeypatch):
    """
    The escrow uses one approved-or-owner check for everything, so approving a plain
    key also permits transferFrom and withdraw. Simulated on Matsnet: an approved
    address could move veMEZO #798 to an arbitrary address. Refuse to build it.
    """
    monkeypatch.setattr(voter, "is_contract", lambda a: False)
    with pytest.raises(transactions.UnsafeApprovalTarget, match="no contract code"):
        transactions.build_approve_nft(OPERATOR, 42, is_mezo=True)


def test_vote_and_poke_unsigned_uses_pokeboost_on_boost_flow(monkeypatch):
    monkeypatch.setattr(voter, "uses_boost_flow", lambda: True)
    monkeypatch.setattr(voter, "VOTER_ADDRESS", contracts.MAINNET_VOTER)
    monkeypatch.setattr(voter, "VEBTC_VOTER_ADDRESS", contracts.MAINNET_VEBTC_VOTER)
    txs = transactions.build_vote_and_poke(7, GAUGE, 10**15, ve_btc_token_id=MINE)
    assert [t["label"] for t in txs] == [
        "Vote on boost gauge",
        "PokeBoost (apply boost)",
        "Poke veBTC (refresh votes)",
    ]
    assert txs[0]["to"] == Web3.to_checksum_address(contracts.MAINNET_VOTER)
    assert txs[1]["to"] == Web3.to_checksum_address(contracts.MAINNET_VOTER)
    assert txs[2]["to"] == Web3.to_checksum_address(contracts.MAINNET_VEBTC_VOTER)
    assert txs[1]["data"].startswith(selector("pokeBoost(uint256)"))
    assert txs[2]["data"].startswith(selector("poke(uint256)"))


def test_vote_and_poke_testnet_still_pokes_vemezo(monkeypatch):
    monkeypatch.setattr(voter, "uses_boost_flow", lambda: False)
    monkeypatch.setattr(voter, "vote", lambda t, g, w=voter.FULL_WEIGHT: {"tx_hash": "0xvote"})
    monkeypatch.setattr(voter, "poke", lambda t: {"tx_hash": "0xpoke"})
    monkeypatch.setattr(
        voter, "apply_boost", lambda t: (_ for _ in ()).throw(AssertionError("testnet"))
    )
    out = voter.vote_and_poke(806, GAUGE)
    assert out["poke_tx_hash"] == "0xpoke"
    assert out["poke_boost_tx_hash"] is None


def test_vote_and_poke_mainnet_calls_apply_boost(monkeypatch):
    monkeypatch.setattr(voter, "uses_boost_flow", lambda: True)
    monkeypatch.setattr(voter, "vote", lambda t, g, w=voter.FULL_WEIGHT: {"tx_hash": "0xvote"})
    monkeypatch.setattr(
        voter,
        "apply_boost",
        lambda tid: {
            "tx_hash": "0xboost",
            "poke_boost_tx_hash": "0xboost",
            "poke_tx_hash": "0xpoke",
            "poke_error": None,
        },
    )
    monkeypatch.setattr(
        voter, "poke", lambda t: (_ for _ in ()).throw(AssertionError("use pokeBoost"))
    )
    out = voter.vote_and_poke(7, GAUGE, ve_btc_token_id=MINE)
    assert out["tx_hash"] == "0xvote"
    assert out["poke_boost_tx_hash"] == "0xboost"
    assert out["poke_tx_hash"] == "0xpoke"


def test_select_gauge_self_uses_boostable_mapping(monkeypatch):
    monkeypatch.setattr(voter, "uses_boost_flow", lambda: True)
    monkeypatch.setattr(
        vebtc, "list_operator_positions", lambda owner=None: [{"token_id": MINE}]
    )
    monkeypatch.setattr(voter, "boost_gauge_for_vebtc", lambda tid: GAUGE)
    monkeypatch.setattr(voter, "is_alive", lambda a: True)
    monkeypatch.setattr(
        voter, "discover_gauges", lambda **kw: (_ for _ in ()).throw(AssertionError())
    )
    out = voter.select_gauge(USER, strategy="self")
    assert out["gauge"] == Web3.to_checksum_address(GAUGE)
    assert "boostableTokenIdToGauge" in out["reason"]


def test_select_gauge_self_refuses_when_gauge_not_created(monkeypatch):
    monkeypatch.setattr(voter, "uses_boost_flow", lambda: True)
    monkeypatch.setattr(
        vebtc, "list_operator_positions", lambda owner=None: [{"token_id": MINE}]
    )
    monkeypatch.setattr(voter, "boost_gauge_for_vebtc", lambda tid: None)
    out = voter.select_gauge(USER, strategy="self")
    assert out["gauge"] is None
    assert "createBoostGauge" in out["reason"]


def test_plan_skips_set_allowed_manager_on_mainnet(monkeypatch):
    monkeypatch.setattr(voter, "uses_boost_flow", lambda: True)
    monkeypatch.setattr(vebtc, "supports_extend", lambda: False)
    monkeypatch.setattr(vemezo, "supports_extend_mezo", lambda: False)
    pack = strategy.select_actions_with_decisions(
        Intent(raw="mezo please", profile="mezo_heavy", priority="voting_returns"),
        0.001,
        {
            "block_number": 1,
            "block_timestamp": BLOCK_TS,
            "operator_position_count": 0,
            "operator_total_locked_btc": 0,
            "operator_oldest_unlock_time": None,
            "operator_newest_unlock_time": None,
            "operator_newest_token_id": None,
            "mezo_position_count": 0,
            "mezo_total_locked": 0,
            "mezo_oldest_unlock_time": None,
            "mezo_newest_unlock_time": None,
            "mezo_newest_token_id": None,
        },
        0.001,
    )
    types = [a["type"] for a in pack["actions"]]
    assert "set_allowed_manager" not in types
    assert "set_allowed_manager_mezo" not in types
    assert any(t in types for t in ("lock_mezo", "lock_btc"))


def test_plan_boost_offers_no_approval_without_an_executor(monkeypatch):
    """
    With no restricted executor deployed, the only approval available would be to the
    agent's own key -- which is custody. Hand back nothing and say why; the user can
    still vote themselves through /agent/plan_vote.
    """
    monkeypatch.setattr(voter, "uses_boost_flow", lambda: False)
    monkeypatch.setattr(voter, "executor_address", lambda: None)
    client = TestClient(app)
    r = client.post(
        "/agent/plan_boost",
        json={
            "user_address": USER,
            "ve_btc_token_id": MINE,
            "ve_mezo_token_id": 7,
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["transactions"] == []
    assert body["authorisation"] == "none"
    assert "transfer" in body["reason"].lower()
    assert body["needs_create_boost_gauge"] is False


def test_plan_boost_create_then_approve(monkeypatch):
    monkeypatch.setattr(voter, "uses_boost_flow", lambda: True)
    monkeypatch.setattr(voter, "executor_address", lambda: EXECUTOR)
    monkeypatch.setattr(voter, "is_contract", lambda a: True)
    monkeypatch.setattr(voter, "boost_gauge_for_vebtc", lambda tid: None)
    monkeypatch.setattr(voter, "BOOST_FACTORY_ADDRESS", contracts.MAINNET_BOOST_FACTORY)
    monkeypatch.setattr(voter, "VOTER_ADDRESS", contracts.MAINNET_VOTER)
    client = TestClient(app)
    r = client.post(
        "/agent/plan_boost",
        json={
            "user_address": USER,
            "ve_btc_token_id": MINE,
            "ve_mezo_token_id": 7,
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["needs_create_boost_gauge"] is True
    labels = [t["label"] for t in body["transactions"]]
    assert labels[0].startswith("Create boost gauge")
    assert labels[1].startswith("Approve agent")
    assert body["authorisation"] == "executor"
    for tx in body["transactions"]:
        assert_wallet_ready(tx)


def test_execute_delegated_requires_nft_approval_on_mainnet(monkeypatch):
    from app.services import users

    users.reset_for_tests()
    monkeypatch.setattr(voter, "uses_boost_flow", lambda: True)
    monkeypatch.setattr("app.services.delegated.assert_vote_ready", lambda: None)
    monkeypatch.setattr(vemezo, "owner_of_mezo", lambda tid: USER)
    monkeypatch.setattr(vemezo, "is_operator_approved", lambda tid, op=None: False)
    monkeypatch.setattr(
        voter,
        "vote_and_poke",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not vote")),
    )
    client = TestClient(app)
    r = client.post(
        "/agent/execute_delegated",
        json={"user_address": USER, "token_id": 7, "ve_btc_token_id": MINE},
    )
    assert r.status_code == 403
    assert "not approved" in r.json()["detail"]
    users.reset_for_tests()


def test_post_lock_boost_skips_create_when_gauge_exists(monkeypatch):
    monkeypatch.setattr(voter, "boost_gauge_for_vebtc", lambda tid: GAUGE)
    monkeypatch.setattr(voter, "BOOST_FACTORY_ADDRESS", contracts.MAINNET_BOOST_FACTORY)
    monkeypatch.setattr(voter, "is_contract", lambda a: True)
    txs = transactions.build_post_lock_boost(MINE, 7, EXECUTOR)
    assert len(txs) == 1
    assert txs[0]["data"].startswith(selector("approve(address,uint256)"))
