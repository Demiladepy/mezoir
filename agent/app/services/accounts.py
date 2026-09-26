"""
Whose positions are we acting on?

v0.1 read and wrote everything through the single agent operator wallet. v0.2 moves
ownership to the user: the user's wallet owns the veNFT and authorises the operator
(testnet: setAllowedManager; mainnet: ERC721 approve on the voting NFT). Reads therefore
need a subject address that is usually
the connected user, and only falls back to the operator for the demo/legacy path.
"""

import os

from web3 import Web3


def normalize(address: str | None) -> str | None:
    """Checksum an address, or None if it isn't a valid 20-byte hex address."""
    if not address:
        return None
    candidate = address.strip()
    if not candidate:
        return None
    try:
        return Web3.to_checksum_address(candidate)
    except Exception:
        return None


def operator_address() -> str | None:
    """The agent's own wallet — the delegated manager, and the v0.1 position owner."""
    return normalize(os.environ.get("AGENT_OPERATOR_ADDRESS", ""))


def operator_private_key_configured() -> bool:
    return bool(os.environ.get("AGENT_OPERATOR_PRIVATE_KEY", "").strip())


def resolve_owner(address: str | None = None) -> str | None:
    """
    Subject address for a read: the caller's address when supplied and valid,
    otherwise the operator wallet.
    """
    return normalize(address) or operator_address()


def is_operator(address: str | None) -> bool:
    op = operator_address()
    resolved = normalize(address)
    return op is not None and resolved is not None and op == resolved
