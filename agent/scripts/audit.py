#!/usr/bin/env python3
"""
Full Mezoir audit: offline tests + live agent readiness.

  python scripts/audit.py
  python scripts/audit.py --base https://mezoir-1.onrender.com --user 0xYourWallet
  python scripts/audit.py --skip-tests
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

try:
    import requests
except ImportError:
    requests = None  # type: ignore

DEFAULT_BASE = os.getenv("AGENT_URL", "https://mezoir-1.onrender.com")


def _get(url: str) -> dict:
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as resp:
        return json.loads(resp.read().decode())


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit Mezoir (tests + live readiness)")
    parser.add_argument(
        "--base",
        default=DEFAULT_BASE,
        help=f"Agent base URL (default: {DEFAULT_BASE})",
    )
    parser.add_argument(
        "--user",
        default="",
        help="Wallet address for gauge preview on readiness check",
    )
    parser.add_argument(
        "--skip-tests",
        action="store_true",
        help="Skip offline pytest (live checks only)",
    )
    args = parser.parse_args()
    base = args.base.rstrip("/")
    failed = False

    if not args.skip_tests:
        print("=== Offline tests ===")
        agent_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "--tb=line"],
            cwd=agent_root,
        )
        if result.returncode != 0:
            print("\nFAIL: pytest")
            return result.returncode
        print("OK: pytest passed\n")

    print("=== Live health ===")
    try:
        health = _get(f"{base}/health")
        print(json.dumps(health, indent=2))
        if health.get("status") != "ok":
            failed = True
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
        print(f"FAIL: health check: {e}")
        return 1

    print("\n=== Delegated readiness (vote=true) ===")
    params: dict[str, str] = {"vote": "true"}
    if args.user:
        params["user"] = args.user
    ready_url = f"{base}/agent/ready/delegated?{urllib.parse.urlencode(params)}"
    try:
        ready = _get(ready_url)
        print(json.dumps(ready, indent=2, default=str))
        if not ready.get("ready"):
            failed = True
            print("\nFAIL: delegated path not ready")
        else:
            print("\nOK: delegated path ready")
            preview = ready.get("gauge_preview")
            if args.user and preview and not preview.get("gauge"):
                print(
                    "WARN: no gauge selected for user; set MEZO_TARGET_GAUGE_ADDRESS "
                    "before live vote"
                )
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
        print(f"FAIL: readiness check: {e}")
        return 1

    print("\n=== Subgraph health ===")
    subgraph_url = os.getenv("GOLDSKY_SUBGRAPH_URL", "").strip()
    if not subgraph_url:
        try:
            from dotenv import load_dotenv

            load_dotenv(
                os.path.join(
                    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    ".env",
                )
            )
            subgraph_url = os.getenv("GOLDSKY_SUBGRAPH_URL", "").strip()
        except ImportError:
            pass

    if subgraph_url and requests is not None:
        try:
            resp = requests.post(
                subgraph_url,
                json={"query": "{ _meta { block { number } hasIndexingErrors } }"},
                timeout=20,
                headers={"Content-Type": "application/json"},
            )
            resp.raise_for_status()
            meta = (resp.json().get("data") or {}).get("_meta") or {}
            block = (meta.get("block") or {}).get("number")
            indexing_errors = meta.get("hasIndexingErrors")
            print(json.dumps({"block_number": block, "has_indexing_errors": indexing_errors}, indent=2))
            if indexing_errors is True:
                failed = True
                print("\nFAIL: subgraph reports indexing errors")
            else:
                print("\nOK: subgraph reachable")
        except Exception as e:
            failed = True
            print(f"FAIL: subgraph query: {e}")
    else:
        try:
            remote = _get(f"{base}/agent/ready/subgraph")
            print(json.dumps(remote, indent=2, default=str))
            if remote.get("configured") and not remote.get("ready"):
                failed = True
                print("\nFAIL: subgraph not healthy on agent")
            elif remote.get("ready"):
                print("\nOK: subgraph healthy on agent")
            else:
                print("\nWARN: subgraph not configured on agent (RPC fallback only)")
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            print(f"WARN: could not query agent subgraph endpoint: {e}")

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
