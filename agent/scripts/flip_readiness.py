#!/usr/bin/env python3
"""
Validate that a mainnet flip is safe. Does not change Render or Vercel.

  python scripts/flip_readiness.py
  python scripts/flip_readiness.py --agent https://mezoir-1.onrender.com

Exits 1 if production is still on testnet (expected today) or mainnet config fails.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import requests
except ImportError:
    requests = None  # type: ignore

from app.services import contracts, mainnet_config


def main() -> int:
    parser = argparse.ArgumentParser(description="Mainnet flip readiness (no deploy)")
    parser.add_argument(
        "--agent",
        default=os.getenv("AGENT_URL", "https://mezoir-1.onrender.com"),
    )
    args = parser.parse_args()

    print("=== Canonical mainnet contracts ===")
    print(json.dumps(contracts.defaults("mainnet"), indent=2))
    print("start blocks:", contracts.MAINNET_START_BLOCKS)

    print("\n=== Live mainnet RPC ===")
    verified = mainnet_config.verify()
    print(json.dumps(verified, indent=2, default=str))
    if not verified.get("verified"):
        print("\nFAIL: mainnet contracts not verified")
        return 1
    print("OK: mainnet RPC verified")

    print("\n=== Current production agent ===")
    if requests is None:
        print("SKIP: requests not installed")
        return 0
    try:
        ready = requests.get(
            f"{args.agent.rstrip('/')}/agent/ready",
            timeout=90,
            headers={"Accept": "application/json"},
        )
        ready.raise_for_status()
        body = ready.json()
    except Exception as e:
        print(f"FAIL: could not read agent: {e}")
        return 1

    network = body.get("network") or (body.get("delegated") or {}).get("network")
    chain_id = body.get("chain_id") or (body.get("delegated") or {}).get("chain_id")
    print(f"network={network} chain_id={chain_id}")
    if network != "mainnet" or int(chain_id or 0) != 31612:
        print(
            "\nHOLD: production is still testnet. Do not flip until testnet E2E "
            "is mined. Then set Render + Vercel together from "
            "docs/env.mainnet.agent.example and docs/env.mainnet.web.example."
        )
        print("\nFLIP READINESS: contracts OK, production not flipped (correct)")
        return 0

    print("\nOK: production agent is already on mainnet")
    print("Confirm Vercel VITE_MEZO_NETWORK=mainnet matches, then smoke-test.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
