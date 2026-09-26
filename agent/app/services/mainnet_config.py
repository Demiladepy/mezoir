"""
Verify mainnet contract configuration against live RPC.

Used by operator scripts, /agent/ready/mainnet, and audit --verify-mainnet.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from web3 import Web3

from app.services import contracts, network
from app.services.w3_poa import make_http_web3

DEFAULT_MAINNET_RPC = "https://mezo-mainnet.boar.network"

VOTER_ABI_PATH = Path(__file__).parent.parent / "abis" / "voter.json"


def _deploy_block(w3: Web3, address: str) -> int:
    latest = w3.eth.block_number
    cs = Web3.to_checksum_address(address)
    if len(w3.eth.get_code(cs, block_identifier=latest)) <= 2:
        raise RuntimeError(f"{address} has no bytecode at block {latest}")
    lo, hi = 0, latest
    while lo < hi:
        mid = (lo + hi) // 2
        if len(w3.eth.get_code(cs, block_identifier=mid)) > 2:
            hi = mid
        else:
            lo = mid + 1
    return lo


def verify(*, rpc_url: str | None = None) -> dict[str, Any]:
    """
    Confirm mainnet BoostVoter, ve proxies, and subgraph start blocks against RPC.

    Returns `verified: true` when BoostVoter.ve() matches canonical veMEZO and bytecode exists.
    """
    rpc = (
        rpc_url
        or os.getenv("MEZO_MAINNET_RPC_URL", "").strip()
        or DEFAULT_MAINNET_RPC
    )
    expected = contracts.defaults(network.MAINNET)
    issues: list[str] = []

    out: dict[str, Any] = {
        "network": network.MAINNET,
        "chain_id_expected": 31612,
        "rpc_url": rpc,
        "contracts": expected,
        "subgraph_start_blocks": contracts.MAINNET_START_BLOCKS,
        "verified": False,
        "issues": issues,
    }

    try:
        w3 = make_http_web3(rpc)
    except Exception as e:
        issues.append(f"RPC connect failed: {e}")
        return out

    chain_id = w3.eth.chain_id
    out["chain_id"] = chain_id
    if chain_id != 31612:
        issues.append(f"expected chain id 31612, got {chain_id}")

    voter_addr = expected["VOTER"]
    vemezo_addr = expected["VEMEZO_PROXY"]
    vebtc_addr = expected["VEBTC_PROXY"]

    try:
        with open(VOTER_ABI_PATH) as f:
            voter_abi = json.load(f)
        voter = w3.eth.contract(
            address=Web3.to_checksum_address(voter_addr), abi=voter_abi
        )
        ve_from_voter = voter.functions.ve().call()
        out["voter_state"] = {
            "ve": ve_from_voter,
            "length": voter.functions.length().call(),
            "totalWeight": str(voter.functions.totalWeight().call()),
        }
        if Web3.to_checksum_address(ve_from_voter) != Web3.to_checksum_address(
            vemezo_addr
        ):
            issues.append(f"Voter.ve()={ve_from_voter} != veMEZO {vemezo_addr}")
    except Exception as e:
        issues.append(f"Voter verification failed: {e}")

    blocks: dict[str, int] = {}
    for label, addr in (
        ("VeBTC", vebtc_addr),
        ("VeMEZO", vemezo_addr),
        ("Voter", voter_addr),
    ):
        try:
            blocks[label] = _deploy_block(w3, addr)
        except Exception as e:
            issues.append(f"{label} deploy block: {e}")
    out["deploy_blocks_live"] = blocks

    expected_blocks = contracts.MAINNET_START_BLOCKS
    for label, block in blocks.items():
        if label in expected_blocks and block != expected_blocks[label]:
            issues.append(
                f"{label} start block drift: template {expected_blocks[label]}, "
                f"live {block} — update subgraph.mainnet.yaml"
            )

    out["verified"] = len(issues) == 0
    return out
