#!/usr/bin/env python3
"""
Resolve and verify mainnet contract addresses and subgraph start blocks.

  cd agent
  python scripts/resolve_mainnet_config.py
  python scripts/resolve_mainnet_config.py --rpc https://mezo-mainnet.boar.network

Outputs JSON suitable for subgraph.mainnet.yaml and Render env. The Voter address
comes from Mezo docs (VeBTCVoter); ve() on that contract must return the mainnet
veBTC proxy because veMEZO.voter() reverts on the minimal proxy.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from web3 import Web3

from app.services.w3_poa import make_http_web3

MAINNET_RPC = "https://mezo-mainnet.boar.network"
CHAIN_ID = 31612
EXPLORER = "https://explorer.mezo.org"

VEBTC = "0x7D807e9CE1ef73048FEe9A4214e75e894ea25914"
VEMEZO = "0xb90fdAd3DFD180458D62Cc6acedc983D78E20122"
VOTER = "0x3A4a6919F70e5b0aA32401747C471eCfe2322C1b"


def _deploy_block(w3: Web3, address: str) -> int:
    latest = w3.eth.block_number
    cs = Web3.to_checksum_address(address)
    if len(w3.eth.get_code(cs, block_identifier=latest)) <= 2:
        raise RuntimeError(f"{address} has no bytecode at latest block {latest}")
    lo, hi = 0, latest
    while lo < hi:
        mid = (lo + hi) // 2
        code = w3.eth.get_code(cs, block_identifier=mid)
        if len(code) > 2:
            hi = mid
        else:
            lo = mid + 1
    return lo


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify mainnet Mezo config")
    parser.add_argument("--rpc", default=MAINNET_RPC, help="Mainnet JSON-RPC URL")
    args = parser.parse_args()

    w3 = make_http_web3(args.rpc)
    chain_id = w3.eth.chain_id
    if chain_id != CHAIN_ID:
        print(f"WARN: expected chain id {CHAIN_ID}, got {chain_id}", file=sys.stderr)

    with open(
        os.path.join(os.path.dirname(__file__), "..", "app", "abis", "voter.json")
    ) as f:
        voter_abi = json.load(f)
    voter = w3.eth.contract(address=Web3.to_checksum_address(VOTER), abi=voter_abi)
    ve_from_voter = voter.functions.ve().call()
    if Web3.to_checksum_address(ve_from_voter) != Web3.to_checksum_address(VEBTC):
        print(
            f"FAIL: Voter.ve()={ve_from_voter} != veBTC {VEBTC}",
            file=sys.stderr,
        )
        return 1

    blocks = {
        "VeBTC": _deploy_block(w3, VEBTC),
        "VeMEZO": _deploy_block(w3, VEMEZO),
        "Voter": _deploy_block(w3, VOTER),
    }

    out = {
        "network": "mainnet",
        "chain_id": chain_id,
        "rpc_url": args.rpc,
        "explorer_url": EXPLORER,
        "contracts": {
            "VEBTC_PROXY_ADDRESS": VEBTC,
            "VEMEZO_PROXY_ADDRESS": VEMEZO,
            "MEZO_VOTER_ADDRESS": VOTER,
        },
        "subgraph_start_blocks": blocks,
        "voter_state": {
            "ve": ve_from_voter,
            "length": voter.functions.length().call(),
            "totalWeight": str(voter.functions.totalWeight().call()),
        },
        "verified": True,
    }
    print(json.dumps(out, indent=2))
    print(
        "\nNext: copy subgraph.mainnet.yaml → subgraph.yaml, deploy with "
        "goldsky subgraph deploy mezoir/0.1.0-mainnet",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
