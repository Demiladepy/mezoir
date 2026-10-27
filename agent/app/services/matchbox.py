"""
Matchbox API — what each gauge actually pays.

Until now `select_gauge` chose structurally: the caller's own boost gauge when it could
find one, otherwise the least crowded. "Least crowded" is a guess that a thinly-backed
gauge gives a larger share of *something*, which is worthless if that gauge pays
nothing. Matchbox publishes the incentives per gauge per epoch, which turns the choice
into one about yield.

Every function here degrades to None or an empty result rather than raising. Gauge
selection must keep working with no API key, an expired key, or Matchbox down — it
simply falls back to the structural rules, which is worse but not broken.

Their caveat is carried through rather than smoothed over: USD values come from
Matchbox's own registry, unregistered bribe tokens report `usd: null`, and the MEZO
price comes from a thin pool, so veMEZO APRs are indicative. `apr_is_indicative` says
so to anything that renders a number.
"""

import os
import time
from typing import Any, Optional

import requests

from app.services import network

API_BASE = os.getenv("MATCHBOX_API_BASE", "https://api.matchbox.markets").rstrip("/")
API_KEY = os.getenv("MATCHBOX_API_KEY", "").strip()
TIMEOUT_SECONDS = float(os.getenv("MATCHBOX_TIMEOUT_SECONDS", "8"))
# A snapshot is taken every 5 minutes upstream, so asking more often than that only
# costs latency.
CACHE_TTL_SECONDS = float(os.getenv("MATCHBOX_CACHE_TTL_SECONDS", "300"))

_cache: dict[str, tuple[float, Any]] = {}
# When the key was last rejected. Long enough to stop a hot loop, short enough that
# fixing the key takes effect without a restart.
_auth_failed_at: float = 0.0
AUTH_FAILURE_TTL_SECONDS = float(os.getenv("MATCHBOX_AUTH_RETRY_SECONDS", "300"))


def auth_recently_failed() -> bool:
    return bool(_auth_failed_at) and (time.monotonic() - _auth_failed_at) < AUTH_FAILURE_TTL_SECONDS


def is_configured() -> bool:
    return bool(API_KEY)


def network_slug() -> str:
    """Matchbox's name for the active chain."""
    return "mezo" if network.get_network().is_mainnet else "mezo-testnet"


def _get(path: str, params: dict[str, Any] | None = None) -> Optional[dict[str, Any]]:
    """GET one endpoint, or None. Never raises."""
    if not API_KEY or auth_recently_failed():
        return None
    key = f"{path}?{sorted((params or {}).items())}"
    cached = _cache.get(key)
    if cached and (time.monotonic() - cached[0]) < CACHE_TTL_SECONDS:
        return cached[1]
    try:
        response = requests.get(
            f"{API_BASE}{path}",
            params=params or {},
            headers={"Authorization": f"Bearer {API_KEY}"},
            timeout=TIMEOUT_SECONDS,
        )
        if response.status_code == 404:
            _cache[key] = (time.monotonic(), None)
            return None
        if response.status_code in (401, 403):
            # A rejected key is rejected for every endpoint, and retrying it on each
            # gauge selection just floods the log and the API. Remember it for a while
            # and fall back to the structural rules meanwhile.
            global _auth_failed_at
            _auth_failed_at = time.monotonic()
            detail = ""
            try:
                detail = (response.json().get("error") or {}).get("message", "")
            except Exception:
                pass
            print(f"matchbox rejected the API key ({response.status_code}): {detail}")
            return None
        response.raise_for_status()
        body = response.json()
    except Exception as e:
        print(f"matchbox {path} failed: {str(e)[:120]}")
        return None
    _cache[key] = (time.monotonic(), body)
    return body


def incentives(voter: str = "boost") -> list[dict[str, Any]]:
    """
    Every gauge with rewards this epoch, newest snapshot.

    Entries carry `aprPercent`, `totalUsd` and per-token amounts. An empty list means
    "we could not find out", not "nothing pays" — callers must not treat it as zero.
    """
    body = _get("/v1/incentives", {"network": network_slug(), "voter": voter})
    if not isinstance(body, dict):
        return []
    data = body.get("data")
    return data if isinstance(data, list) else []


def gauge_apr(gauge: str) -> Optional[float]:
    """This gauge's APR for the current epoch, or None when unknown."""
    target = gauge.lower()
    for entry in incentives():
        address = entry.get("gauge") or entry.get("address")
        if isinstance(address, str) and address.lower() == target:
            apr = entry.get("aprPercent")
            try:
                return float(apr) if apr is not None else None
            except (TypeError, ValueError):
                return None
    return None


def apr_by_gauge() -> dict[str, float]:
    """Gauge address (lowercased) -> APR, for everything Matchbox could price."""
    out: dict[str, float] = {}
    for entry in incentives():
        address = entry.get("gauge") or entry.get("address")
        apr = entry.get("aprPercent")
        if not isinstance(address, str) or apr is None:
            continue
        try:
            out[address.lower()] = float(apr)
        except (TypeError, ValueError):
            continue
    return out


def boost_gauge_for_vebtc(token_id: int) -> Optional[str]:
    """
    A veBTC position's boost gauge, via Matchbox rather than an RPC round trip.

    404 means the lock has no gauge yet, which is the same answer the on-chain getter
    gives as `0x0`. The chain stays the source of truth; this is the cheaper read.
    """
    body = _get(f"/v1/vebtc/{network_slug()}/{int(token_id)}/gauge")
    if not isinstance(body, dict):
        return None
    data = body.get("data") if isinstance(body.get("data"), dict) else body
    gauge = data.get("gauge") or data.get("address")
    return gauge if isinstance(gauge, str) and gauge.startswith("0x") else None


def current_epoch() -> Optional[dict[str, Any]]:
    """Epoch boundaries and the vote window, as Matchbox sees them."""
    body = _get("/v1/epochs/current", {"network": network_slug()})
    if not isinstance(body, dict):
        return None
    return body.get("data") if isinstance(body.get("data"), dict) else body


def apr_is_indicative() -> bool:
    """
    Whether APRs should be shown with a caveat. Always true, by Matchbox's own note:
    MEZO is priced from a thin pool and unregistered bribe tokens are unpriced.
    """
    return True


def status() -> dict[str, Any]:
    """For /agent/ready — configured, reachable, and how much it can price."""
    if not API_KEY:
        return {
            "configured": False,
            "reachable": False,
            "gauges_priced": 0,
            "note": "MATCHBOX_API_KEY unset; gauge selection falls back to structural rules",
        }
    if auth_recently_failed():
        return {
            "configured": True,
            "reachable": False,
            "gauges_priced": 0,
            "network": network_slug(),
            "note": "MATCHBOX_API_KEY was rejected by the API; check it at developer.matchbox.markets",
        }
    priced = apr_by_gauge()
    return {
        "configured": True,
        "reachable": bool(priced) or bool(incentives()),
        "gauges_priced": len(priced),
        "network": network_slug(),
        "apr_is_indicative": apr_is_indicative(),
    }
