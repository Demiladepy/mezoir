"""
How a user authorises the agent to vote with their position.

This is the regression guard for a defect that only a mined end-to-end run exposed:
the plan contained `setAllowedManager`, which is team-only on *both* networks, so every
user-signed run ended in a reverted transaction at the last step.

Verified on Matsnet before changing anything:
  veBTC.team()           = 0x6e80164e...b017
  veBTC.allowedManager() = 0x6e80164e...b017
  setAllowedManager from a normal wallet -> reverts 0xee3675d4
  setAllowedManager from the team        -> would succeed
  ERC721 approve -> isApprovedOrOwner true -> Voter accepts the vote
"""

import pytest

from app.services import strategy, voter
from app.services.intent import Intent


@pytest.fixture
def intents():
    return {
        "btc": Intent(raw="max btc", profile="btc_heavy", priority="yield"),
        "mezo": Intent(raw="mezo", profile="mezo_heavy", priority="voting_returns"),
        "balanced": Intent(raw="balanced", profile="balanced", priority="yield"),
    }


def test_nft_approval_is_used_on_every_network():
    """setAllowedManager is team-only everywhere, so approve is the only route."""
    assert voter.uses_nft_approval() is True


def test_the_boost_flow_stays_mainnet_only(monkeypatch):
    """Authorisation and the boost flow are separate questions; only one is mainnet."""
    monkeypatch.setattr(voter.network, "get_network", lambda: _net(mainnet=False))
    assert voter.uses_boost_flow() is False
    assert voter.uses_nft_approval() is True


def _net(mainnet: bool):
    # `is_mainnet` as a property name would shadow the parameter inside the class body.
    class _N:
        name = "mainnet" if mainnet else "testnet"
        chain_id = 31612 if mainnet else 31611
        is_mainnet = mainnet

    return _N()


@pytest.mark.parametrize("key", ["btc", "mezo", "balanced"])
def test_no_plan_contains_the_reverting_step(intents, key):
    """
    The strongest form of the guard: whatever the profile, a user must never be handed
    a transaction that cannot succeed.
    """
    actions = strategy.select_actions(intents[key], 0.001)
    kinds = {a["type"] for a in actions}
    assert "set_allowed_manager" not in kinds
    assert "set_allowed_manager_mezo" not in kinds


def test_decision_path_also_omits_it(intents):
    snapshot = {
        "block_timestamp": 1_790_000_000,
        "operator_position_count": 0,
        "mezo_position_count": 0,
    }
    pack = strategy.select_actions_with_decisions(intents["balanced"], 0.001, snapshot)
    kinds = {a["type"] for a in pack["actions"]}
    assert "set_allowed_manager" not in kinds
    assert "set_allowed_manager_mezo" not in kinds


def test_the_builder_is_kept_for_the_team_key():
    """
    Removing the action does not mean deleting the builder: the team wallet can still
    call it, and keeping it documents what the correct caller is.
    """
    from app.services import transactions

    assert hasattr(transactions, "build_set_allowed_manager")
