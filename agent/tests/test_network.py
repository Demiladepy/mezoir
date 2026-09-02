"""
Network selection, and the guards that stand between a config typo and real money.
"""

import pytest

from app.services import network


@pytest.fixture(autouse=True)
def _clear_network_env(monkeypatch):
    for var in (
        "MEZO_NETWORK",
        "MEZO_TESTNET_CHAIN_ID",
        "MEZO_TESTNET_RPC_URL",
        "MEZO_TESTNET_EXPLORER_URL",
        "MEZO_MAINNET_CHAIN_ID",
        "MEZO_MAINNET_RPC_URL",
        "MEZO_MAINNET_EXPLORER_URL",
        "ALLOW_OPERATOR_SIGNING_ON_MAINNET",
    ):
        monkeypatch.setenv(var, "")


def test_defaults_to_testnet_with_matsnet_values():
    """Unset config must behave exactly as the app did before it was configurable."""
    net = network.get_network()
    assert net.name == "testnet"
    assert net.chain_id == 31611
    assert net.explorer_base == "https://explorer.test.mezo.org"
    assert net.is_mainnet is False


def test_testnet_chain_id_override_is_honoured(monkeypatch):
    monkeypatch.setenv("MEZO_TESTNET_CHAIN_ID", "31612")
    assert network.get_network().chain_id == 31612


def test_mainnet_refuses_to_guess_missing_values(monkeypatch):
    """
    A default mainnet chain id would be a silent way to sign for the wrong chain.
    Selecting mainnet without config must fail, and name what is missing.
    """
    monkeypatch.setenv("MEZO_NETWORK", "mainnet")
    with pytest.raises(network.NetworkConfigError) as excinfo:
        network.get_network()
    message = str(excinfo.value)
    assert "MEZO_MAINNET_CHAIN_ID" in message
    assert "MEZO_MAINNET_RPC_URL" in message
    assert "MEZO_MAINNET_EXPLORER_URL" in message


def test_mainnet_config_resolves_when_supplied(monkeypatch):
    monkeypatch.setenv("MEZO_NETWORK", "mainnet")
    monkeypatch.setenv("MEZO_MAINNET_CHAIN_ID", "31612")
    monkeypatch.setenv("MEZO_MAINNET_RPC_URL", "https://rpc.mezo.org")
    monkeypatch.setenv("MEZO_MAINNET_EXPLORER_URL", "https://explorer.mezo.org/")

    net = network.get_network()
    assert net.is_mainnet is True
    assert net.chain_id == 31612
    # Trailing slash trimmed so explorer URLs don't come out doubled.
    assert net.explorer_base == "https://explorer.mezo.org"
    assert net.explorer_tx_url("abc") == "https://explorer.mezo.org/tx/0xabc"


def test_unknown_network_name_is_rejected(monkeypatch):
    monkeypatch.setenv("MEZO_NETWORK", "staging")
    with pytest.raises(network.NetworkConfigError):
        network.get_network()


def test_non_integer_chain_id_is_rejected(monkeypatch):
    monkeypatch.setenv("MEZO_TESTNET_CHAIN_ID", "not-a-number")
    with pytest.raises(network.NetworkConfigError):
        network.get_network()


@pytest.mark.parametrize(
    "tx_hash, expected",
    [
        ("0xdead", "https://explorer.test.mezo.org/tx/0xdead"),
        # Receipts hand back bare hashes; the link must not lose the 0x.
        ("dead", "https://explorer.test.mezo.org/tx/0xdead"),
    ],
)
def test_explorer_tx_url_normalises_prefix(tx_hash, expected):
    assert network.explorer_tx_url(tx_hash) == expected


def test_operator_signing_allowed_on_testnet():
    assert network.operator_signing_allowed() is True


def test_operator_signing_blocked_on_mainnet_by_default(monkeypatch):
    """
    The v0.1 path spends one shared key. On mainnet that is real BTC any caller could
    make the agent spend, so it must be off until someone opts in.
    """
    monkeypatch.setenv("MEZO_NETWORK", "mainnet")
    assert network.operator_signing_allowed() is False


@pytest.mark.parametrize("value", ["true", "TRUE", "1", "yes"])
def test_operator_signing_opt_in_on_mainnet(monkeypatch, value):
    monkeypatch.setenv("MEZO_NETWORK", "mainnet")
    monkeypatch.setenv("ALLOW_OPERATOR_SIGNING_ON_MAINNET", value)
    assert network.operator_signing_allowed() is True


def test_operator_signing_opt_in_ignores_other_values(monkeypatch):
    monkeypatch.setenv("MEZO_NETWORK", "mainnet")
    monkeypatch.setenv("ALLOW_OPERATOR_SIGNING_ON_MAINNET", "maybe")
    assert network.operator_signing_allowed() is False
