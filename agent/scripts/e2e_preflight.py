#!/usr/bin/env python3
"""
Walk the testnet E2E path as far as software can go without a wallet signature.

  python scripts/e2e_preflight.py --user 0xYourWallet
  python scripts/e2e_preflight.py --base https://mezoir-1.onrender.com --user 0xYourWallet

Prints a signed checklist. Human still must: Sign in → My wallet → sign txs → explorer.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.parse

try:
    import requests
except ImportError:
    print("FAIL: pip install requests", file=sys.stderr)
    raise SystemExit(1)

DEFAULT_BASE = os.getenv("AGENT_URL", "https://mezoir-1.onrender.com")


def _get(url: str) -> dict:
    resp = requests.get(url, timeout=90, headers={"Accept": "application/json"})
    resp.raise_for_status()
    return resp.json()


def _post(url: str, body: dict) -> tuple[int, dict]:
    resp = requests.post(
        url,
        json=body,
        timeout=90,
        headers={"Accept": "application/json", "Content-Type": "application/json"},
    )
    try:
        data = resp.json()
    except Exception:
        data = {"detail": resp.text}
    return resp.status_code, data


def main() -> int:
    parser = argparse.ArgumentParser(description="Testnet E2E preflight (no signing)")
    parser.add_argument("--base", default=DEFAULT_BASE)
    parser.add_argument("--user", required=True, help="Wallet that will sign the run")
    parser.add_argument("--amount-btc", type=float, default=0.001)
    parser.add_argument("--amount-mezo", type=float, default=0.001)
    parser.add_argument("--intent", default="MEZO-heavy voting boost")
    args = parser.parse_args()
    base = args.base.rstrip("/")
    failed = False

    print("=== Health ===")
    health = _get(f"{base}/health")
    print(json.dumps(health, indent=2))
    if health.get("status") != "ok":
        print("FAIL: health")
        return 1
    print("OK\n")

    print("=== Readiness (?user=) ===")
    ready = _get(f"{base}/agent/ready?{urllib.parse.urlencode({'user': args.user})}")
    print(json.dumps(ready, indent=2, default=str))
    if not ready.get("ready"):
        failed = True
        print("FAIL: agent not ready")
    preview = (ready.get("delegated") or {}).get("gauge_preview") or {}
    if not preview.get("gauge"):
        print(
            "WARN: no boost gauge for this wallet. Set MEZO_TARGET_GAUGE_ADDRESS "
            "or vote once in the Mezo app."
        )
    else:
        print(f"OK: gauge {preview['gauge']}\n")

    print("=== Plan (unsigned) ===")
    status, plan = _post(
        f"{base}/agent/plan",
        {
            "intent": args.intent,
            "amount_btc": args.amount_btc,
            "amount_mezo": args.amount_mezo,
            "user_address": args.user,
        },
    )
    print(f"HTTP {status}")
    if status != 200:
        failed = True
        print("FAIL:", json.dumps(plan, indent=2, default=str))
    else:
        steps = plan.get("plan") or []
        print("explanation:", plan.get("explanation"))
        for step in steps:
            n = len(step.get("transactions") or [])
            print(f"  {step.get('signer')} {step.get('action')} ({n} txs)")
        user_txs = sum(len(s.get("transactions") or []) for s in steps if s.get("signer") == "user")
        has_vote = any(s.get("action") == "vote_gauge" for s in steps)
        print(f"OK: {user_txs} user txs, delegated vote planned={has_vote}\n")

    print("=== Human remaining ===")
    print("1. Open https://mezoir.vercel.app - Connect wallet - Sign in")
    print("2. Agent -> My wallet -> MEZO-heavy")
    print(f"3. Amounts: {args.amount_btc} BTC, {args.amount_mezo} MEZO")
    print("4. Build plan -> sign every tx in order")
    print("5. Confirm vote + poke on https://explorer.test.mezo.org")
    print("6. If agent vote fails: Sign vote yourself (you pay gas)")

    print("\n=== Summary ===")
    if failed:
        print("E2E PREFLIGHT FAILED")
        return 1
    print("E2E PREFLIGHT PASSED - ready for wallet signatures")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
