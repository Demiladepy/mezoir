#!/usr/bin/env python3
"""
Resolve and verify mainnet contract addresses and subgraph start blocks.

  cd agent
  python scripts/resolve_mainnet_config.py
  python scripts/resolve_mainnet_config.py --rpc https://mezo-mainnet.boar.network
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services import mainnet_config

DEFAULT_RPC = "https://mezo-mainnet.boar.network"


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify mainnet Mezo config")
    parser.add_argument("--rpc", default=DEFAULT_RPC, help="Mainnet JSON-RPC URL")
    args = parser.parse_args()

    out = mainnet_config.verify(rpc_url=args.rpc)
    print(json.dumps(out, indent=2))
    if not out.get("verified"):
        print("\nFAIL: mainnet config not verified", file=sys.stderr)
        for issue in out.get("issues") or []:
            print(f"  - {issue}", file=sys.stderr)
        return 1
    print(
        "\nNext: cd mezoir-subgraph && npm run deploy:mainnet",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
