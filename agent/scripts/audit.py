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
import time
import urllib.error
import urllib.parse

try:
    import requests
except ImportError:
    requests = None  # type: ignore

DEFAULT_BASE = os.getenv("AGENT_URL", "https://mezoir-1.onrender.com")
DEFAULT_RETRIES = 3
RETRY_SLEEP_SECONDS = 20


def _get_json(url: str, *, timeout: int = 120, retries: int = DEFAULT_RETRIES) -> dict:
    """GET JSON with retries for Render cold starts."""
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            if requests is not None:
                resp = requests.get(
                    url,
                    timeout=timeout,
                    headers={"Accept": "application/json"},
                )
                resp.raise_for_status()
                return resp.json()
            import urllib.request

            req = urllib.request.Request(url, headers={"Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode())
        except Exception as e:
            last_error = e
            if attempt < retries - 1:
                print(
                    f"  attempt {attempt + 1}/{retries} failed ({e}); "
                    f"retrying in {RETRY_SLEEP_SECONDS}s…"
                )
                time.sleep(RETRY_SLEEP_SECONDS)
    assert last_error is not None
    raise last_error


def _subgraph_probe(url: str) -> dict:
    if requests is None:
        raise RuntimeError("requests is required for subgraph probe")
    resp = requests.post(
        url,
        json={"query": "{ _meta { block { number } hasIndexingErrors } }"},
        timeout=30,
        headers={"Content-Type": "application/json"},
    )
    resp.raise_for_status()
    meta = (resp.json().get("data") or {}).get("_meta") or {}
    return {
        "block_number": (meta.get("block") or {}).get("number"),
        "has_indexing_errors": meta.get("hasIndexingErrors"),
    }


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
    parser.add_argument(
        "--retries",
        type=int,
        default=DEFAULT_RETRIES,
        help=f"HTTP retries for cold-start hosts (default: {DEFAULT_RETRIES})",
    )
    parser.add_argument(
        "--verify-mainnet",
        action="store_true",
        help="Verify mainnet Voter + subgraph start blocks against live mainnet RPC",
    )
    parser.add_argument(
        "--require-gauge",
        action="store_true",
        help="Fail when --user is set and gauge_preview.gauge is null",
    )
    args = parser.parse_args()
    base = args.base.rstrip("/")
    failed = False

    if args.verify_mainnet:
        print("=== Mainnet config (live RPC) ===")
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from app.services import mainnet_config

        mainnet = mainnet_config.verify()
        print(json.dumps(mainnet, indent=2, default=str))
        if not mainnet.get("verified"):
            print("\nFAIL: mainnet config verification")
            for issue in mainnet.get("issues") or []:
                print(f"  - {issue}")
            return 1
        print("\nOK: mainnet config verified\n")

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
        health = _get_json(f"{base}/health", retries=args.retries)
        print(json.dumps(health, indent=2))
        if health.get("status") != "ok":
            failed = True
            print("\nFAIL: health status not ok")
        else:
            print("\nOK: health")
    except Exception as e:
        print(f"FAIL: health check: {e}")
        return 1

    print("\n=== Full readiness (/agent/ready) ===")
    params: dict[str, str] = {}
    if args.user:
        params["user"] = args.user
    ready_url = f"{base}/agent/ready"
    if params:
        ready_url += "?" + urllib.parse.urlencode(params)
    try:
        ready = _get_json(ready_url, retries=1)
    except Exception as first_err:
        # Older deployments only expose delegated + subgraph endpoints.
        if "404" not in str(first_err):
            print(f"FAIL: full readiness: {first_err}")
            return 1
        print("  /agent/ready not deployed yet; falling back to split checks")
        ready = None

    if ready is not None:
        print(json.dumps(ready, indent=2, default=str))
        if not ready.get("ready"):
            failed = True
            print("\nFAIL: full readiness check")
            for issue in ready.get("issues") or []:
                print(f"  - {issue}")
        else:
            print("\nOK: full readiness")
        preview = (ready.get("delegated") or {}).get("gauge_preview") or {}
        if args.require_gauge and args.user and not preview.get("gauge"):
            failed = True
            print("\nFAIL: --require-gauge and no boost gauge for this wallet")
    else:
        del_params = {"vote": "true", **params}
        delegated_url = (
            f"{base}/agent/ready/delegated?{urllib.parse.urlencode(del_params)}"
        )
        try:
            delegated_body = _get_json(delegated_url, retries=args.retries)
            print("delegated:", json.dumps(delegated_body, indent=2, default=str))
            if not delegated_body.get("ready"):
                failed = True
                print("\nFAIL: delegated path not ready")
            else:
                print("\nOK: delegated path ready")
        except Exception as e:
            print(f"FAIL: delegated readiness: {e}")
            return 1

        try:
            subgraph_body = _get_json(
                f"{base}/agent/ready/subgraph", retries=args.retries
            )
            print("subgraph:", json.dumps(subgraph_body, indent=2, default=str))
            if subgraph_body.get("configured") and not subgraph_body.get("ready"):
                failed = True
                print("\nFAIL: subgraph not healthy on agent")
            elif subgraph_body.get("ready"):
                print("\nOK: subgraph healthy on agent")
            else:
                print("\nWARN: subgraph not configured on agent")
        except Exception as e:
            if "404" in str(e):
                print("WARN: /agent/ready/subgraph not deployed; use direct probe below")
            else:
                print(f"WARN: subgraph agent check: {e}")

    print("\n=== Subgraph direct probe ===")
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
            meta = _subgraph_probe(subgraph_url)
            print(json.dumps(meta, indent=2))
            if meta.get("has_indexing_errors") is True:
                failed = True
                print("\nFAIL: subgraph indexing errors")
            else:
                print("\nOK: subgraph direct probe")
        except Exception as e:
            failed = True
            print(f"FAIL: subgraph direct probe: {e}")
    else:
        print("SKIP: GOLDSKY_SUBGRAPH_URL unset locally (agent subgraph check above)")

    print("\n=== Summary ===")
    if failed:
        print("AUDIT FAILED — fix issues above before live users")
        return 1
    print("AUDIT PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
