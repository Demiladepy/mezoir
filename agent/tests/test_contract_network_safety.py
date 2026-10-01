"""
A contract address from the wrong network must never reach the chain.

The failure this guards is quiet and expensive: calling a function on an address with
no code *succeeds*. A mainnet deployment still carrying the Matsnet proxy addresses
would report every lock as mined and create nothing.
"""

import pytest

from app.services import contracts, network


@pytest.fixture(autouse=True)
def _clear_rejections():
    contracts._rejected_overrides.clear()
    yield
    contracts._rejected_overrides.clear()


def test_a_stale_testnet_override_is_ignored_on_mainnet(monkeypatch):
    monkeypatch.setenv("VEBTC_PROXY_ADDRESS", contracts.TESTNET_VEBTC)
    resolved = contracts.resolve(
        "VEBTC_PROXY_ADDRESS",
        contracts.MAINNET_VEBTC,
        network_name=network.MAINNET,
    )
    assert resolved == contracts.MAINNET_VEBTC


def test_the_rejection_is_reported_not_just_logged(monkeypatch):
    """Readiness has to be able to say why, or the operator sees a silent override."""
    monkeypatch.setenv("VEMEZO_PROXY_ADDRESS", contracts.TESTNET_VEMEZO)
    contracts.resolve(
        "VEMEZO_PROXY_ADDRESS",
        contracts.MAINNET_VEMEZO,
        network_name=network.MAINNET,
    )
    assert any("VEMEZO_PROXY_ADDRESS" in m for m in contracts.rejected_overrides())


def test_a_mainnet_override_is_ignored_on_testnet(monkeypatch):
    """The guard runs in both directions, not just the one that bit us."""
    monkeypatch.setenv("VEBTC_PROXY_ADDRESS", contracts.MAINNET_VEBTC)
    resolved = contracts.resolve(
        "VEBTC_PROXY_ADDRESS",
        contracts.TESTNET_VEBTC,
        network_name=network.TESTNET,
    )
    assert resolved == contracts.TESTNET_VEBTC


def test_the_matching_network_override_still_works(monkeypatch):
    """Existing testnet deployments must keep working exactly as before."""
    monkeypatch.setenv("VEBTC_PROXY_ADDRESS", contracts.TESTNET_VEBTC)
    resolved = contracts.resolve(
        "VEBTC_PROXY_ADDRESS",
        contracts.TESTNET_VEBTC,
        network_name=network.TESTNET,
    )
    assert resolved == contracts.TESTNET_VEBTC
    assert contracts.rejected_overrides() == []


def test_an_unrelated_override_is_honoured(monkeypatch):
    """Only known other-network addresses are refused; a genuine override stands."""
    custom = "0x" + "ab" * 20
    monkeypatch.setenv("VEBTC_PROXY_ADDRESS", custom)
    resolved = contracts.resolve(
        "VEBTC_PROXY_ADDRESS",
        contracts.MAINNET_VEBTC,
        network_name=network.MAINNET,
    )
    assert resolved == custom


def test_a_network_scoped_override_wins(monkeypatch):
    """So one deployment can carry both networks' values without ambiguity."""
    custom = "0x" + "cd" * 20
    monkeypatch.setenv("VEBTC_PROXY_ADDRESS", contracts.TESTNET_VEBTC)
    monkeypatch.setenv("VEBTC_PROXY_ADDRESS_MAINNET", custom)
    resolved = contracts.resolve(
        "VEBTC_PROXY_ADDRESS",
        contracts.MAINNET_VEBTC,
        network_name=network.MAINNET,
    )
    assert resolved == custom


def test_unset_falls_back_to_the_canonical_default(monkeypatch):
    monkeypatch.setenv("VEBTC_PROXY_ADDRESS", "")
    monkeypatch.setenv("VEBTC_PROXY_ADDRESS_MAINNET", "")
    assert (
        contracts.resolve(
            "VEBTC_PROXY_ADDRESS",
            contracts.MAINNET_VEBTC,
            network_name=network.MAINNET,
        )
        == contracts.MAINNET_VEBTC
    )


def test_the_two_networks_share_no_addresses():
    """If they ever collided, the cross-network guard would reject a valid address."""
    testnet = {contracts.TESTNET_VEBTC, contracts.TESTNET_VEMEZO, contracts.TESTNET_VOTER}
    mainnet = {contracts.MAINNET_VEBTC, contracts.MAINNET_VEMEZO, contracts.MAINNET_VOTER}
    assert testnet.isdisjoint(mainnet)
