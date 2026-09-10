"""
Unified production readiness audit for operators and CI.
"""

from typing import Any, Optional

from app.services import contracts, delegated, goldsky, network


def _subgraph_ready(status: dict[str, Any]) -> bool:
    return bool(
        status.get("configured")
        and status.get("reachable")
        and status.get("has_indexing_errors") is not True
    )


def full_readiness(*, user_address: Optional[str] = None) -> dict[str, Any]:
    """
    Aggregate health checks for the v0.2 product path.

    `user_address` optionally previews boost-gauge selection for a wallet.
    """
    issues: list[str] = []

    delegated_status = delegated.readiness(require_vote=True, user_address=user_address)
    if not delegated_status.get("ready"):
        issues.extend(str(i) for i in delegated_status.get("issues") or [])

    subgraph_status = goldsky.subgraph_health()
    subgraph_status["ready"] = _subgraph_ready(subgraph_status)
    if subgraph_status.get("configured") and not subgraph_status.get("ready"):
        err = subgraph_status.get("error") or "subgraph unhealthy"
        issues.append(f"subgraph: {err}")
    elif not subgraph_status.get("configured"):
        issues.append("GOLDSKY_SUBGRAPH_URL is not set (dashboard uses RPC fallback)")

    preview = delegated_status.get("gauge_preview")
    if user_address and preview and not preview.get("gauge"):
        issues.append(
            "no boost gauge selected for user; set MEZO_TARGET_GAUGE_ADDRESS or "
            "vote once in the Mezo app"
        )

    net = network.get_network()
    canonical = contracts.defaults(net.name)

    return {
        "ready": len(issues) == 0,
        "health": {"status": "ok"},
        "network": net.name,
        "chain_id": net.chain_id,
        "contracts": {
            "vebtc_proxy": delegated_status.get("vebtc_proxy"),
            "vemezo_proxy": delegated_status.get("vemezo_proxy"),
            "voter_address": delegated_status.get("voter_address"),
            "canonical_defaults": canonical,
        },
        "delegated": delegated_status,
        "subgraph": subgraph_status,
        "issues": issues,
    }
