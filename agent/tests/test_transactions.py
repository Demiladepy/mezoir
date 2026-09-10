"""
Unsigned transaction construction for the v0.2 user-owned path.

These payloads go straight to a user's wallet for signing, so the properties that
matter are: correct target, correct function selector, and absolutely no signing
material anywhere in the payload.
"""

import pytest
from web3 import Web3

from app.services import locks, transactions, vebtc, vemezo, voter
from conftest import OPERATOR

BLOCK_TS = 1780531200  # Thursday 00:00 UTC


def selector(signature: str) -> str:
    """4-byte function selector, 0x-prefixed to match encode_abi's output."""
    raw = Web3.keccak(text=signature)[:4].hex()
    return raw if raw.startswith("0x") else "0x" + raw


def assert_wallet_ready(tx: dict):
    """A payload the wallet fills in: no from/nonce/gas, and never a key."""
    assert set(tx) == {"to", "data", "value", "chainId", "label", "description"}
    assert tx["to"].startswith("0x") and len(tx["to"]) == 42
    assert tx["data"].startswith("0x")
    assert tx["chainId"] == vebtc.CHAIN_ID
    for forbidden in ("from", "nonce", "gas", "gasPrice", "privateKey", "key"):
        assert forbidden not in tx


class TestLockBtc:
    def test_emits_approve_then_create_lock(self):
        txs = transactions.build_lock_btc(0.001, 7, BLOCK_TS)
        assert [t["label"] for t in txs] == ["Approve BTC", "Lock BTC"]

    def test_approve_targets_btc_token_and_create_targets_vebtc(self):
        approve, lock = transactions.build_lock_btc(0.001, 7, BLOCK_TS)
        assert approve["to"] == Web3.to_checksum_address(vebtc.BTC_TOKEN_ADDRESS)
        assert lock["to"] == Web3.to_checksum_address(vebtc.VEBTC_PROXY)

    def test_selectors_are_correct(self):
        approve, lock = transactions.build_lock_btc(0.001, 7, BLOCK_TS)
        assert approve["data"].startswith(selector("approve(address,uint256)"))
        assert lock["data"].startswith(selector("createLock(uint256,uint256)"))

    def test_approved_amount_matches_locked_amount(self):
        """Approving less than the lock amount makes createLock revert."""
        approve, lock = transactions.build_lock_btc(0.25, 7, BLOCK_TS)
        expected = hex(int(0.25 * 1e18))[2:].zfill(64)
        assert expected in approve["data"]
        assert expected in lock["data"]

    def test_duration_matches_the_shared_lock_maths(self):
        """The planned duration must equal what the executor would have computed."""
        _, lock = transactions.build_lock_btc(0.001, 90, BLOCK_TS)
        expected = locks.btc_lock_duration_seconds(BLOCK_TS, 90)
        assert hex(expected)[2:].zfill(64) in lock["data"]

    def test_over_long_request_is_clamped_and_described_honestly(self):
        """A 90-day BTC request is really 28 days — the copy must not claim 90."""
        _, lock = transactions.build_lock_btc(0.001, 90, BLOCK_TS)
        assert "28 days" in lock["description"]
        assert "90" not in lock["description"]

    def test_payloads_are_wallet_ready(self):
        for tx in transactions.build_lock_btc(0.001, 7, BLOCK_TS):
            assert_wallet_ready(tx)


class TestLockMezo:
    def test_targets_and_selectors(self):
        approve, lock = transactions.build_lock_mezo(0.001, 730, BLOCK_TS)
        assert approve["to"] == Web3.to_checksum_address(vemezo.MEZO_TOKEN_ADDRESS)
        assert lock["to"] == Web3.to_checksum_address(vemezo.VEMEZO_PROXY)
        assert lock["data"].startswith(selector("createLock(uint256,uint256)"))

    def test_two_year_lock_survives_to_calldata(self):
        _, lock = transactions.build_lock_mezo(0.001, 730, BLOCK_TS)
        expected = locks.mezo_lock_duration_seconds(BLOCK_TS, 730)
        assert hex(expected)[2:].zfill(64) in lock["data"]

    def test_mezo_uses_a_different_token_than_btc(self):
        """Approving the wrong precompile silently locks nothing."""
        btc_approve, _ = transactions.build_lock_btc(0.001, 7, BLOCK_TS)
        mezo_approve, _ = transactions.build_lock_mezo(0.001, 7, BLOCK_TS)
        assert btc_approve["to"] != mezo_approve["to"]


class TestSetAllowedManager:
    def test_delegates_to_the_operator(self):
        (tx,) = transactions.build_set_allowed_manager(OPERATOR, is_mezo=False)
        assert tx["data"].startswith(selector("setAllowedManager(address)"))
        assert OPERATOR[2:].lower() in tx["data"].lower()

    def test_btc_and_mezo_target_different_contracts(self):
        (btc,) = transactions.build_set_allowed_manager(OPERATOR, is_mezo=False)
        (mezo,) = transactions.build_set_allowed_manager(OPERATOR, is_mezo=True)
        assert btc["to"] != mezo["to"]

    def test_description_states_the_custody_limit(self):
        (tx,) = transactions.build_set_allowed_manager(OPERATOR, is_mezo=False)
        assert "never withdraw" in tx["description"]


class TestBuildForAction:
    def test_vote_gauge_is_agent_signed_not_user_signed(self):
        action = {"type": "vote_gauge", "params": {"token_id": 1, "weight": 10}}
        assert transactions.build_for_action(action, BLOCK_TS) == []

    def test_unknown_action_raises_rather_than_dropping_a_step(self):
        with pytest.raises(ValueError, match="no user-signed transaction form"):
            transactions.build_for_action({"type": "withdraw_everything"}, BLOCK_TS)

    def test_set_allowed_manager_falls_back_to_operator_env(self):
        action = {"type": "set_allowed_manager", "params": {}}
        (tx,) = transactions.build_for_action(action, BLOCK_TS)
        assert OPERATOR[2:].lower() in tx["data"].lower()


class TestVoteAndPoke:
    def test_emits_vote_then_poke_on_voter(self):
        txs = transactions.build_vote_and_poke(42, "0x" + "e3" * 20, 10**15)
        assert [t["label"] for t in txs] == ["Vote on boost gauge", "Poke (apply boost)"]
        for tx in txs:
            assert_wallet_ready(tx)
            assert tx["to"] == Web3.to_checksum_address(voter.VOTER_ADDRESS)
        assert txs[0]["data"].startswith(selector("vote(uint256,address[],uint256[])"))
        assert txs[1]["data"].startswith(selector("poke(uint256)"))


class TestBuildPlan:
    def test_labels_each_step_with_its_signer(self):
        actions = [
            {"type": "lock_mezo", "params": {"amount_mezo": 0.001, "duration_days": 730},
             "rationale": "governance weight"},
            {"type": "set_allowed_manager_mezo", "params": {"manager_address": OPERATOR},
             "rationale": "delegate"},
            {"type": "vote_gauge", "params": {"token_id": 1, "weight": 10},
             "rationale": "direct emissions"},
        ]
        plan = transactions.build_plan(actions, BLOCK_TS)
        assert [s["signer"] for s in plan] == ["user", "user", "agent"]

    def test_agent_signed_step_carries_no_transactions(self):
        actions = [{"type": "vote_gauge", "params": {}, "rationale": "r"}]
        (step,) = transactions.build_plan(actions, BLOCK_TS)
        assert step["transactions"] == []
        assert step["signer"] == "agent"

    def test_preserves_action_order_and_rationale(self):
        actions = [
            {"type": "lock_btc", "params": {"amount_btc": 0.001, "duration_days": 7},
             "rationale": "first"},
            {"type": "set_allowed_manager", "params": {"manager_address": OPERATOR},
             "rationale": "second"},
        ]
        plan = transactions.build_plan(actions, BLOCK_TS)
        assert [s["rationale"] for s in plan] == ["first", "second"]
        assert [s["action"] for s in plan] == ["lock_btc", "set_allowed_manager"]

    def test_every_user_transaction_is_wallet_ready(self):
        actions = [
            {"type": "lock_btc", "params": {"amount_btc": 0.001, "duration_days": 7}},
            {"type": "set_allowed_manager", "params": {"manager_address": OPERATOR}},
        ]
        for step in transactions.build_plan(actions, BLOCK_TS):
            for tx in step["transactions"]:
                assert_wallet_ready(tx)
