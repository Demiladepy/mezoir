#!/usr/bin/env python3
"""
Live audit for the v0.2 delegated vote path.

Usage (from agent/ with .env configured):
  python scripts/live_delegated_check.py
  python scripts/live_delegated_check.py --vote --user 0xYourWallet

Checks configuration, builds a mezo_heavy plan, and optionally dry-runs gauge
selection for a wallet. Does not sign transactions or broadcast votes unless
you also run the web UI flow.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

# Allow `python scripts/live_delegated_check.py` from agent/
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv

load_dotenv()

from app.services import delegated, vebtc, voter  # noqa: E402
from app.services.intent import parse_intent_llm  # noqa: E402
from app.services.strategy import select_actions_with_decisions  # noqa: E402
from app.services import transactions  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit delegated vote readiness")
    parser.add_argument(
        "--vote",
        action="store_true",
        help="Include vote-broadcast checks (operator private key)",
    )
    parser.add_argument(
        "--user",
        default=os.getenv("AGENT_OPERATOR_ADDRESS", ""),
        help="Wallet address for plan/snapshot preview",
    )
    args = parser.parse_args()

    print("=== Delegated path readiness ===")
    status = delegated.readiness(require_vote=args.vote)
    print(json.dumps(status, indent=2))
    if not status["ready"]:
        print("\nFAIL: fix the issues above before a live run.")
        return 1

    if not args.user:
        print("\nWARN: pass --user 0x... to preview a plan for a specific wallet.")
        return 0

    print(f"\n=== Plan preview for {args.user} ===")
    intent = parse_intent_llm("I'm MEZO-heavy, optimize voting returns")
    snapshot = vebtc.read_chain_snapshot(args.user)
    ts = snapshot.get("block_timestamp")
    if not isinstance(ts, int):
        print("FAIL: could not read chain timestamp from RPC")
        return 1

    pack = select_actions_with_decisions(intent, 0.001, snapshot)
    actions = pack["actions"]
    plan = transactions.build_plan(actions, ts)
    print("Actions:", [a["type"] for a in actions])
    print("Plan signers:", [(s["action"], s["signer"]) for s in plan])
    user_tx_count = sum(len(s["transactions"]) for s in plan if s["signer"] == "user")
    print(f"User must sign {user_tx_count} transaction(s)")

    if any(a["type"] == "vote_gauge" for a in actions):
        choice = voter.select_gauge(args.user)
        print("\n=== Gauge selection ===")
        print(json.dumps(choice, indent=2, default=str))
        if not choice.get("gauge"):
            print("\nWARN: no gauge selected. Set MEZO_TARGET_GAUGE_ADDRESS before live vote.")
            return 1

    print("\nOK: ready for live delegated vote on testnet.")
    print("Next: web UI → My wallet → MEZO-heavy intent → Build plan → Sign transactions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
