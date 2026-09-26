"""Canonical contract defaults per network."""

import pytest

from app.services import contracts, network


@pytest.fixture(autouse=True)
def _clear_network_env(monkeypatch):
    for var in (
        "MEZO_NETWORK",
        "VEBTC_PROXY_ADDRESS",
        "VEMEZO_PROXY_ADDRESS",
        "MEZO_VOTER_ADDRESS",
        "MEZO_MAINNET_CHAIN_ID",
        "MEZO_MAINNET_RPC_URL",
        "MEZO_MAINNET_EXPLORER_URL",
    ):
        monkeypatch.setenv(var, "")


def test_testnet_defaults():
    d = contracts.defaults(network.TESTNET)
    assert d["VEBTC_PROXY"] == contracts.TESTNET_VEBTC
    assert d["VEMEZO_PROXY"] == contracts.TESTNET_VEMEZO
    assert d["VOTER"] == contracts.TESTNET_VOTER


def test_mainnet_defaults():
    d = contracts.defaults(network.MAINNET)
    assert d["VEBTC_PROXY"] == contracts.MAINNET_VEBTC
    assert d["VEMEZO_PROXY"] == contracts.MAINNET_VEMEZO
    assert d["VOTER"] == contracts.MAINNET_VOTER
    assert d["VEBTC_VOTER"] == contracts.MAINNET_VEBTC_VOTER
    assert d["BOOST_FACTORY"] == contracts.MAINNET_BOOST_FACTORY


def test_mainnet_start_blocks_present():
    assert contracts.MAINNET_START_BLOCKS["Voter"] == 5_184_186
