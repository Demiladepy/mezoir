"""
Readiness checks for the v0.2 user-owned delegated vote path.

Planning only needs contract addresses. Broadcasting the vote also needs the
operator key configured and a resolvable gauge target.
"""

import time

from typing import Any, Optional

from web3 import Web3

from app.services import accounts, contracts, network, vebtc, vemezo, voter
from app.services.w3_poa import make_http_web3


def _missing_proxy(name: str, address: str) -> str | None:
    if not address or not address.startswith("0x") or len(address) != 42:
        return f"{name} is not configured"
    return None


def _rpc_reachable() -> tuple[bool, Optional[int], Optional[str]]:
    try:
        net = network.get_network()
        block = make_http_web3(net.rpc_url).eth.block_number
        return True, int(block), None
    except Exception as e:
        return False, None, str(e)


def _voter_reachable() -> tuple[bool, Optional[str]]:
    try:
        state = voter.get_voter_state()
        if state.get("ve_address") is None and state.get("total_weight") is None:
            return False, "voter contract returned no readable fields"
        return True, None
    except Exception as e:
        return False, str(e)


# Contract code at an address does not change, and readiness is called on every
# dashboard load, so probe once per address per network rather than per request --
# without this the offline test suite doubled, from 58s to 119s.
_code_cache: dict[tuple[str, str], tuple[tuple[bool, Optional[str]], float]] = {}
_FAILURE_TTL_SECONDS = 30.0


def _has_code(address: str) -> tuple[bool, Optional[str]]:
    """Whether `address` holds contract code on the active chain."""
    key = (network.get_network().name, address.lower())
    cached = _code_cache.get(key)
    if cached is not None:
        result, cached_at = cached
        # A definite answer never expires -- deployed code does not change. A failure
        # is only held briefly, so a transient RPC outage is retried rather than
        # remembered as fact, while a sustained one stops hammering a dead endpoint.
        if result[1] is None or (time.monotonic() - cached_at) < _FAILURE_TTL_SECONDS:
            return result
    result = _probe_code(address)
    _code_cache[key] = (result, time.monotonic())
    return result


def _probe_code(address: str) -> tuple[bool, Optional[str]]:
    try:
        w3 = vebtc._w3()
        code = w3.eth.get_code(Web3.to_checksum_address(address))
        return len(code) > 0, None
    except Exception as e:
        return False, str(e)[:120]


def readiness(
    *, require_vote: bool = False, user_address: Optional[str] = None
) -> dict[str, Any]:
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

    # A rejected cross-network override is a configuration error worth surfacing, not
    # just a line in the server log nobody reads.
    issues.extend(contracts.rejected_overrides())

    # The proxies must actually be contracts on the chain we are pointed at. A call to
    # a codeless address succeeds and does nothing, so without this a mainnet deploy
    # still carrying testnet addresses would report every lock as a success and create
    # nothing.
    for label, addr in (
        ("veBTC", vebtc.VEBTC_PROXY),
        ("veMEZO", vemezo.VEMEZO_PROXY),
    ):
        if not addr:
            continue
        has_code, code_error = _has_code(addr)
        if code_error:
            # Inconclusive, not negative. An unreachable RPC is reported on its own
            # below when it matters; it must not block planning, which needs no chain.
            continue
        if not has_code:
            issues.append(
                f"{label} {addr} has no contract code on {network.get_network().name} "
                f"(chain {network.get_network().chain_id}) -- calls to it would "
                "silently do nothing"
            )

    operator = accounts.operator_address()
    if not operator:
        issues.append("AGENT_OPERATOR_ADDRESS is not configured")

    net = network.get_network()
    gauge_strategy = voter.GAUGE_STRATEGY
    target_gauge = voter.TARGET_GAUGE or None

    rpc_block: Optional[int] = None
    gauge_preview: dict[str, Any] | None = None

    if require_vote:
        rpc_ok, rpc_block, rpc_error = _rpc_reachable()
        if not rpc_ok:
            issues.append(f"RPC unreachable: {rpc_error}")

        voter_ok, voter_error = _voter_reachable()
        if not voter_ok:
            issues.append(f"Voter unreadable: {voter_error}")

        if user_address:
            normalized = accounts.normalize(user_address)
            if normalized:
                gauge_preview = voter.select_gauge(normalized)
                if not gauge_preview.get("gauge") and not target_gauge:
                    issues.append(
                        "no boost gauge could be selected for this wallet; set "
                        "MEZO_TARGET_GAUGE_ADDRESS or vote once in the Mezo app"
                    )
    elif user_address:
        normalized = accounts.normalize(user_address)
        if normalized:
            gauge_preview = voter.select_gauge(normalized)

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
        "rpc_block_number": rpc_block,
        "vebtc_proxy": vebtc.VEBTC_PROXY or None,
        "vemezo_proxy": vemezo.VEMEZO_PROXY or None,
        "operator_address": operator,
        "voter_address": voter.VOTER_ADDRESS,
        "gauge_strategy": gauge_strategy,
        "target_gauge": target_gauge,
        "gauge_preview": gauge_preview,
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
