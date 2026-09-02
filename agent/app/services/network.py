"""
Which Mezo network are we pointed at?

Everything used to hardcode Matsnet: chain id 31611 defaulted in three services, and
the explorer host was written out at seven call sites. Going to mainnet meant editing
code. This module makes it configuration, so the same build serves either network.

`MEZO_NETWORK` selects it (`testnet` by default, so existing deployments are
unaffected). Mainnet values are deliberately *not* guessed — an incorrect chain id
produces signatures that are invalid or replayable, so mainnet must be configured
explicitly and fails loudly when it isn't.
"""

import os
from dataclasses import dataclass

TESTNET = "testnet"
MAINNET = "mainnet"


class NetworkConfigError(RuntimeError):
    """Mainnet was selected without the values that only the operator can supply."""


@dataclass(frozen=True)
class NetworkConfig:
    name: str
    chain_id: int
    rpc_url: str
    explorer_base: str

    @property
    def is_mainnet(self) -> bool:
        return self.name == MAINNET

    def explorer_tx_url(self, tx_hash: str) -> str:
        """Explorer link for a hash, with or without the 0x the receipts omit."""
        prefixed = tx_hash if tx_hash.startswith("0x") else f"0x{tx_hash}"
        return f"{self.explorer_base}/tx/{prefixed}"

    def explorer_address_url(self, address: str) -> str:
        return f"{self.explorer_base}/address/{address}"


def selected_network() -> str:
    name = os.getenv("MEZO_NETWORK", TESTNET).strip().lower()
    return name or TESTNET


def _env(name: str) -> str:
    return os.getenv(name, "").strip()


def _testnet_config() -> NetworkConfig:
    # Defaults preserve the pre-existing Matsnet behaviour exactly.
    try:
        chain_id = int(_env("MEZO_TESTNET_CHAIN_ID") or "31611")
    except ValueError as e:
        raise NetworkConfigError(
            f"MEZO_TESTNET_CHAIN_ID must be an integer, got {_env('MEZO_TESTNET_CHAIN_ID')!r}"
        ) from e
    return NetworkConfig(
        name=TESTNET,
        chain_id=chain_id,
        rpc_url=_env("MEZO_TESTNET_RPC_URL") or "https://rpc.test.mezo.org",
        explorer_base=(
            _env("MEZO_TESTNET_EXPLORER_URL") or "https://explorer.test.mezo.org"
        ).rstrip("/"),
    )


def _mainnet_config() -> NetworkConfig:
    raw_chain_id = _env("MEZO_MAINNET_CHAIN_ID")
    rpc_url = _env("MEZO_MAINNET_RPC_URL")
    explorer = _env("MEZO_MAINNET_EXPLORER_URL")

    missing = [
        var
        for var, value in (
            ("MEZO_MAINNET_CHAIN_ID", raw_chain_id),
            ("MEZO_MAINNET_RPC_URL", rpc_url),
            ("MEZO_MAINNET_EXPLORER_URL", explorer),
        )
        if not value
    ]
    if missing:
        raise NetworkConfigError(
            "MEZO_NETWORK=mainnet requires "
            + ", ".join(missing)
            + ". These are not defaulted on purpose: a wrong chain id yields invalid or "
            "replayable signatures, so mainnet values must be set explicitly."
        )

    try:
        chain_id = int(raw_chain_id)
    except ValueError as e:
        raise NetworkConfigError(
            f"MEZO_MAINNET_CHAIN_ID must be an integer, got {raw_chain_id!r}"
        ) from e

    return NetworkConfig(
        name=MAINNET,
        chain_id=chain_id,
        rpc_url=rpc_url,
        explorer_base=explorer.rstrip("/"),
    )


def get_network() -> NetworkConfig:
    """
    Resolve the active network. Read on each call rather than cached at import, so
    tests and a redeploy can change it without reimporting the whole service.
    """
    name = selected_network()
    if name == MAINNET:
        return _mainnet_config()
    if name == TESTNET:
        return _testnet_config()
    raise NetworkConfigError(
        f"MEZO_NETWORK must be {TESTNET!r} or {MAINNET!r}, got {name!r}"
    )


def explorer_tx_url(tx_hash: str) -> str:
    return get_network().explorer_tx_url(tx_hash)


def is_mainnet() -> bool:
    return selected_network() == MAINNET


def operator_signing_allowed() -> bool:
    """
    Whether the agent may sign with AGENT_OPERATOR_PRIVATE_KEY.

    The v0.1 path spends from one shared key. On testnet that is a demo; on mainnet it
    is real BTC that any caller can make the agent spend, so it is off unless someone
    deliberately turns it on.
    """
    if not is_mainnet():
        return True
    return _env("ALLOW_OPERATOR_SIGNING_ON_MAINNET").lower() in {"1", "true", "yes"}
