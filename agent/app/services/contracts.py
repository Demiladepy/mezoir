"""
Canonical Mezo Earn contract addresses per network.

Public on-chain values — safe to default when env vars are unset. Mainnet voting
uses BoostVoter (ve() → veMEZO). The legacy VeBTCVoter is only for poke() after
pokeBoost when the veBTC position already has votes.
"""

from __future__ import annotations

from app.services import network

TESTNET_VEBTC = "0x38E35d92E6Bfc6787272A62345856B13eA12130a"
TESTNET_VEMEZO = "0xaCE816CA2bcc9b12C59799dcC5A959Fb9b98111b"
TESTNET_VOTER = "0x21d7bDF5a5929AD179F8cA0c9014A0B62ae6Bfd1"

MAINNET_VEBTC = "0x7D807e9CE1ef73048FEe9A4214e75e894ea25914"
MAINNET_VEMEZO = "0xb90fdAd3DFD180458D62Cc6acedc983D78E20122"
# BoostVoter: veMEZO votes here to boost veBTC. The legacy VeBTCVoter is only used
# for poke() after pokeBoost, when the veBTC position already has votes.
MAINNET_VOTER = "0x2Ba614a598Cffa5a19d683cDCA97bac3a49313d1"
MAINNET_VEBTC_VOTER = "0x3A4a6919F70e5b0aA32401747C471eCfe2322C1b"
MAINNET_BOOST_FACTORY = "0x4150DcE1c6d013fa7EBaf4fFCd879D08daA0CCAd"

# Subgraph start blocks (binary search on mainnet RPC).
MAINNET_START_BLOCKS = {
    "VeBTC": 2_234_487,
    "VeMEZO": 5_184_093,
    "Voter": 5_184_186,
}

ZERO_ADDRESS = "0x0000000000000000000000000000000000000000"

_BY_NETWORK: dict[str, dict[str, str]] = {
    network.TESTNET: {
        "VEBTC_PROXY": TESTNET_VEBTC,
        "VEMEZO_PROXY": TESTNET_VEMEZO,
        "VOTER": TESTNET_VOTER,
    },
    network.MAINNET: {
        "VEBTC_PROXY": MAINNET_VEBTC,
        "VEMEZO_PROXY": MAINNET_VEMEZO,
        "VOTER": MAINNET_VOTER,
        "VEBTC_VOTER": MAINNET_VEBTC_VOTER,
        "BOOST_FACTORY": MAINNET_BOOST_FACTORY,
    },
}


def network_name(name: str | None = None) -> str:
    return name or network.get_network().name


def defaults(name: str | None = None) -> dict[str, str]:
    return _BY_NETWORK.get(network_name(name), _BY_NETWORK[network.TESTNET])


def default_vebtc_proxy(*, network_name: str | None = None) -> str:
    return defaults(network_name)["VEBTC_PROXY"]


def default_vemezo_proxy(*, network_name: str | None = None) -> str:
    return defaults(network_name)["VEMEZO_PROXY"]


def default_voter(*, network_name: str | None = None) -> str:
    return defaults(network_name)["VOTER"]


def default_vebtc_voter(*, network_name: str | None = None) -> str:
    """Legacy VeBTC voter. On testnet there is no split, so this is the same Voter."""
    d = defaults(network_name)
    return d.get("VEBTC_VOTER") or d["VOTER"]


def default_boost_factory(*, network_name: str | None = None) -> str | None:
    return defaults(network_name).get("BOOST_FACTORY")
