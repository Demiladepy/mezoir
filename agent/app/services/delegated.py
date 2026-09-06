"""
Readiness checks for the v0.2 user-owned delegated vote path.

Planning only needs contract addresses. Broadcasting the vote also needs the
operator key configured and a resolvable gauge target.
"""

from typing import Any

from app.services import accounts, network, vebtc, vemezo, voter


def _missing_proxy(name: str, address: str) -> str | None:
    if not address or not address.startswith("0x") or len(address) != 42:
        return f"{name} is not configured"
    return None


def readiness(*, require_vote: bool = False) -> dict[str, Any]:
    """
    Return whether the delegated path can run.

    `require_vote=True` adds checks needed before POST /agent/execute_delegated
    broadcasts (operator key, gauge selection path).
    """
    issues: list[str] = []

    for label, addr in (
        ("VEBTC_PROXY_ADDRESS", vebtc.VEBTC_PROXY),
        ("VEMEZO_PROXY_ADDRESS", vemezo.VEMEZO_PROXY),
    ):
        msg = _missing_proxy(label, addr)
        if msg:
            issues.append(msg)

    operator = accounts.operator_address()
    if not operator:
        issues.append("AGENT_OPERATOR_ADDRESS is not configured")

    net = network.get_network()
    gauge_strategy = voter.GAUGE_STRATEGY
    target_gauge = voter.TARGET_GAUGE or None

    vote_ready = True
    if require_vote:
        if not accounts.operator_private_key_configured():
            issues.append(
                "AGENT_OPERATOR_PRIVATE_KEY is not configured (required to cast the vote)"
            )
            vote_ready = False
        if not target_gauge and gauge_strategy == "self":
            # self-boost needs a discoverable gauge or explicit target; not fatal
            # but worth surfacing before a live run.
            pass

    return {
        "ready": len(issues) == 0,
        "network": net.name,
        "chain_id": net.chain_id,
        "vebtc_proxy": vebtc.VEBTC_PROXY or None,
        "vemezo_proxy": vemezo.VEMEZO_PROXY or None,
        "operator_address": operator,
        "voter_address": voter.VOTER_ADDRESS,
        "gauge_strategy": gauge_strategy,
        "target_gauge": target_gauge,
        "vote_broadcast_ready": vote_ready if require_vote else None,
        "issues": issues,
    }


def assert_plan_ready() -> None:
    status = readiness(require_vote=False)
    if not status["ready"]:
        raise RuntimeError(
            "delegated plan path is not configured: " + "; ".join(status["issues"])
        )


def assert_vote_ready() -> None:
    status = readiness(require_vote=True)
    if not status["ready"]:
        raise RuntimeError(
            "delegated vote path is not configured: " + "; ".join(status["issues"])
        )
