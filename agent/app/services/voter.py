"""
The real Mezo Earn Voter — replaces MockGauge.

Mezo Earn is a two-token ve(3,3) system. veBTC carries the base voting weight; veMEZO
carries no governance power of its own and exists only to *boost* veBTC positions, up
to 5x. Every veBTC NFT gets its own boost gauge, and veMEZO holders vote on those
gauges. So a veMEZO position votes for a gauge address directly — there is no
pool-to-gauge indirection. BoostVoter enumerates gauges with `gauges(uint256)`. The
legacy VeBTCVoter is a different contract and is only poked after pokeBoost.

On mainnet the vote contract is BoostVoter, not the legacy VeBTCVoter. veMEZO
votes there; `boostableTokenIdToGauge(veBtcTokenId)` maps a position to its gauge
(zero until `createBoostGauge`). After `vote`, the flow is `pokeBoost(veBtcTokenId)`
then `poke(veBtcTokenId)` on the legacy veBTC voter if that position already has
votes. Both pokes are permissionless.

On testnet there is a single Voter and `vote` + `poke(veMezoTokenId)` is still the
unit of work.

Two consequences the old MockGauge code got wrong:

- A vote alone does nothing. Boosted weight only takes effect once the position is
  **poked**. `vote_and_poke` is the honest unit of work.
- Voting is epoch-scoped. Epochs run 7 days from Thursday 00:00 UTC — the same boundary
  `locks.py` snaps lock durations to — and `lastVoted` decides whether a fresh vote is
  even allowed this epoch.
"""

import json
import os
import time
from pathlib import Path
from typing import Any, Optional

from dotenv import load_dotenv
from web3 import Web3

from app.services import contracts, matchbox, network
from app.services.w3_poa import make_http_web3, wait_for_success

load_dotenv()

_NETWORK = network.get_network()
RPC_URL = _NETWORK.rpc_url
CHAIN_ID = _NETWORK.chain_id

def default_voter_address(*, network_name: str | None = None) -> str:
    return contracts.default_voter(network_name=network_name or _NETWORK.name)


VOTER_ADDRESS = os.getenv("MEZO_VOTER_ADDRESS") or default_voter_address()
VEBTC_VOTER_ADDRESS = os.getenv("MEZO_VEBTC_VOTER_ADDRESS") or contracts.default_vebtc_voter(
    network_name=_NETWORK.name
)
BOOST_FACTORY_ADDRESS = (
    os.getenv("MEZO_BOOST_FACTORY_ADDRESS") or contracts.default_boost_factory(
        network_name=_NETWORK.name
    )
    or ""
)
OPERATOR_PK = os.getenv("AGENT_OPERATOR_PRIVATE_KEY", "")


def uses_boost_flow() -> bool:
    """Mainnet BoostVoter: pokeBoost + veBTC poke, and per-position boost gauges."""
    return network.get_network().is_mainnet


# A restricted executor contract the user may safely approve on their veNFT. It must
# expose only vote/reset/poke/pokeBoost/claim and no transfer or withdraw path, so a
# leaked agent key can at worst re-vote.
#
# Approving the agent's own EOA instead is NOT safe, and that is not a theoretical
# objection: simulated against Matsnet veMEZO #798, an approved address can call
# transferFrom and move the lock to an arbitrary address, and lockPermanent. Approval
# is exactly the "approved or owner" boundary the escrow uses for everything, not just
# voting. Mezoir therefore refuses to build an approve to an EOA.
EXECUTOR_ADDRESS = os.getenv("AGENT_EXECUTOR_ADDRESS", "").strip()


def executor_address() -> Optional[str]:
    """The restricted executor to approve, or None when none is deployed."""
    if not EXECUTOR_ADDRESS:
        return None
    try:
        return Web3.to_checksum_address(EXECUTOR_ADDRESS)
    except Exception:
        print(f"AGENT_EXECUTOR_ADDRESS is not a valid address: {EXECUTOR_ADDRESS!r}")
        return None


def is_contract(address: str) -> bool:
    """Whether `address` holds code. An EOA approval would hand over custody."""
    try:
        return len(_w3().eth.get_code(Web3.to_checksum_address(address))) > 0
    except Exception as e:
        print(f"is_contract({address}) failed: {e}")
        return False


def uses_nft_approval() -> bool:
    """
    How a user authorises the agent to vote with their position: always ERC721 approve.

    This used to be mainnet-only, on the belief that `setAllowedManager` worked on
    testnet. It does not. That setter is team-only on *both* networks -- verified on
    Matsnet, where `veBTC.team()` and `allowedManager()` are both the Mezo team address
    and the call reverts with 0xee3675d4 from anyone else. A user-signed plan
    containing setAllowedManager therefore always reverts, which is what a real
    end-to-end run finally showed.

    ERC721 approve is sufficient: with it, `isApprovedOrOwner` is true for the agent
    and the Voter accepts the vote. Confirmed against the testnet Voter.
    """
    return True


ABI_PATH = Path(__file__).parent.parent / "abis" / "voter.json"
with open(ABI_PATH) as f:
    VOTER_ABI = json.load(f)

# Full weight for a single-gauge vote. The Voter treats weights as relative shares, so
# a lone entry gets the position's entire voting power whatever the number.
FULL_WEIGHT = 10_000


class NotAGauge(ValueError):
    """The target is not a live gauge on this Voter."""


class VoterUnavailable(RuntimeError):
    """A Voter read failed. Distinct from a definitive answer -- an RPC hiccup must
    not be reported as "that is not a gauge", which sends the operator to debug an
    address that was never wrong."""


class AlreadyVotedThisEpoch(RuntimeError):
    """This position already voted in the current epoch; the Voter allows one."""


class VotingWindowClosed(RuntimeError):
    """
    The Voter rejects votes right now for a reason the clock already knows.

    Thursday 00:00-01:00 UTC is the distribution window (DistributeWindow()), and the
    hour before an epoch rolls is whitelist-only (NotWhitelistedNFT()). Both are
    predictable, so an autonomous run should wait rather than pay gas to find out.
    """


_w3_client: Optional[Web3] = None


def _w3() -> Web3:
    """
    One shared client.

    Every read helper calls this, and scoring a slate of gauges makes dozens of them.
    Building a fresh HTTPProvider each time meant a new TCP connection per read, which
    took selection past 280 seconds and made it unusable in a request path.
    """
    global _w3_client
    if _w3_client is None:
        _w3_client = make_http_web3(RPC_URL)
    return _w3_client


def _contract(w3: Web3):
    return w3.eth.contract(
        address=Web3.to_checksum_address(VOTER_ADDRESS), abi=VOTER_ABI
    )


def _vebtc_voter_contract(w3: Web3):
    return w3.eth.contract(
        address=Web3.to_checksum_address(VEBTC_VOTER_ADDRESS), abi=VOTER_ABI
    )


def _is_zero(address: str | None) -> bool:
    if not address:
        return True
    return Web3.to_checksum_address(address) == Web3.to_checksum_address(
        contracts.ZERO_ADDRESS
    )


def _account(w3: Web3):
    if not OPERATOR_PK:
        raise RuntimeError("AGENT_OPERATOR_PRIVATE_KEY is not set")
    return w3.eth.account.from_key(OPERATOR_PK)


# ---- Reads -------------------------------------------------------------------


def is_gauge(address: str) -> bool:
    """Whether the Voter recognises this address as a gauge at all."""
    try:
        w3 = _w3()
        return bool(
            _contract(w3).functions.isGauge(Web3.to_checksum_address(address)).call()
        )
    except Exception as e:
        print(f"is_gauge({address}) failed: {e}")
        return False


def is_alive(address: str) -> bool:
    """A killed gauge still reads as a gauge but must not be voted for."""
    try:
        w3 = _w3()
        return bool(
            _contract(w3).functions.isAlive(Web3.to_checksum_address(address)).call()
        )
    except Exception as e:
        print(f"is_alive({address}) failed: {e}")
        return False


def votes_for(token_id: int, gauge: str) -> int:
    """Weight this token currently has on this gauge."""
    try:
        w3 = _w3()
        return int(
            _contract(w3)
            .functions.votes(int(token_id), Web3.to_checksum_address(gauge))
            .call()
        )
    except Exception as e:
        print(f"votes_for({token_id}, {gauge}) failed: {e}")
        return 0


def used_weight(token_id: int) -> int:
    try:
        w3 = _w3()
        return int(_contract(w3).functions.usedWeights(int(token_id)).call())
    except Exception as e:
        print(f"used_weight({token_id}) failed: {e}")
        return 0


def last_voted(token_id: int) -> int:
    try:
        w3 = _w3()
        return int(_contract(w3).functions.lastVoted(int(token_id)).call())
    except Exception as e:
        print(f"last_voted({token_id}) failed: {e}")
        return 0


def get_voter_state() -> dict[str, Any]:
    """
    Voter-wide snapshot. Per-field failures degrade to None rather than raising, so a
    partially readable snapshot still reaches the UI.
    """
    state: dict[str, Any] = {
        "voter_address": Web3.to_checksum_address(VOTER_ADDRESS),
        "total_weight": None,
        "gauge_count": None,
        "ve_address": None,
    }
    try:
        w3 = _w3()
        c = _contract(w3)
        for key, call in (
            ("total_weight", c.functions.totalWeight()),
            ("gauge_count", c.functions.length()),
            ("ve_address", c.functions.ve()),
        ):
            try:
                state[key] = call.call()
            except Exception as e:
                print(f"get_voter_state {key} failed: {e}")
    except Exception as e:
        print(f"get_voter_state failed: {e}")
    return state


def epoch_vote_end(timestamp: int) -> Optional[int]:
    """When voting closes for the epoch containing `timestamp`."""
    try:
        w3 = _w3()
        return int(_contract(w3).functions.epochVoteEnd(int(timestamp)).call())
    except Exception as e:
        print(f"epoch_vote_end({timestamp}) failed: {e}")
        return None


def has_voted_this_epoch(token_id: int, now: int) -> bool:
    """
    Whether this token already voted in the current epoch.

    Derived from lastVoted against the same Thursday-00:00-UTC week boundary the locks
    use, rather than assumed — voting twice in an epoch reverts on-chain.
    """
    from app.services import locks

    voted_at = last_voted(token_id)
    if voted_at <= 0:
        return False
    return locks.week_start(voted_at) == locks.week_start(now)


def boost_gauge_for_vebtc(token_id: int) -> Optional[str]:
    """
    The boost gauge for this veBTC token on BoostVoter.

    A fresh position returns the zero address until the owner (or an approved operator)
    calls createBoostGauge. None means the read failed or there is no gauge yet.
    """
    try:
        w3 = _w3()
        gauge = _contract(w3).functions.boostableTokenIdToGauge(int(token_id)).call()
        if _is_zero(gauge):
            return None
        return Web3.to_checksum_address(gauge)
    except Exception as e:
        print(f"boost_gauge_for_vebtc({token_id}) failed: {e}")
        return None


def discover_gauges(limit: int = 25, lookback_blocks: int = 8_000) -> list[str]:
    """
    Live gauge addresses, newest activity first.

    BoostVoter enumerates with gauges(uint256). Fall back to Goldsky then Voted logs
    when that getter is missing (testnet Voter) or empty.
    """
    found: list[str] = []
    seen: set[str] = set()

    try:
        w3 = _w3()
        c = _contract(w3)
        n = int(c.functions.length().call())
        for i in range(min(max(n, 0), limit)):
            try:
                gauge = c.functions.gauges(i).call()
            except Exception:
                break
            if _is_zero(gauge):
                continue
            key = Web3.to_checksum_address(gauge)
            if key in seen:
                continue
            if is_alive(key):
                seen.add(key)
                found.append(key)
                if len(found) >= limit:
                    return found
    except Exception as e:
        print(f"discover_gauges gauges(uint256) failed: {e}")

    try:
        from app.services import goldsky

        for gauge in goldsky.recent_gauges(limit=limit):
            key = Web3.to_checksum_address(gauge)
            if key in seen:
                continue
            if is_alive(key):
                seen.add(key)
                found.append(key)
                if len(found) >= limit:
                    return found
    except Exception as e:
        print(f"discover_gauges subgraph seed failed: {e}")

    try:
        w3 = _w3()
        c = _contract(w3)
        latest = w3.eth.block_number
        start = max(0, latest - lookback_blocks)
        span = 2_000
        block = latest
        while block > start and len(found) < limit:
            frm = max(start, block - span)
            try:
                logs = c.events.Voted().get_logs(from_block=frm, to_block=block)
            except Exception as e:
                print(f"discover_gauges log window {frm}-{block} failed: {e}")
                break
            for entry in reversed(logs):
                gauge = entry["args"].get("gauge")
                if not gauge:
                    continue
                key = Web3.to_checksum_address(gauge)
                if key in seen:
                    continue
                seen.add(key)
                if is_alive(key):
                    found.append(key)
                    if len(found) >= limit:
                        break
            block = frm
    except Exception as e:
        print(f"discover_gauges failed: {e}")
    return found


# ---- Writes ------------------------------------------------------------------


class PreflightFailed(RuntimeError):
    """The call reverts when simulated, so broadcasting it would only burn gas."""


def _preflight(fn, sender: str) -> None:
    """
    Simulate before broadcasting.

    Not every position can vote — an expired lock reverts with a bare custom error and
    consumes the whole gas limit. eth_call costs nothing and turns that into a message
    the caller can act on.
    """
    try:
        fn.call({"from": sender})
    except Exception as e:
        raise PreflightFailed(
            f"simulation reverted, not broadcasting: {e}"
        ) from e


def _send(w3: Web3, account, fn, gas: int) -> dict[str, Any]:
    _preflight(fn, account.address)
    tx = fn.build_transaction(
        {
            "from": account.address,
            "nonce": w3.eth.get_transaction_count(account.address),
            "chainId": CHAIN_ID,
            "gas": gas,
            "gasPrice": w3.eth.gas_price,
        }
    )
    signed = account.sign_transaction(tx)
    tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
    receipt = wait_for_success(w3, tx_hash, timeout=180)
    return {"tx_hash": tx_hash.hex(), "block_number": receipt["blockNumber"]}


def vote(token_id: int, gauge: str, weight: int = FULL_WEIGHT) -> dict[str, Any]:
    """
    Cast this veMEZO position's weight at one veBTC boost gauge.

    Refuses a target the Voter doesn't recognise or has killed: the chain would revert
    anyway, and a clear message beats an opaque out-of-gas after the fee is spent.
    """
    target = Web3.to_checksum_address(gauge)
    w3 = _w3()

    # Read both flags here rather than via the tolerant helpers: those return False on
    # any error, which would turn a transient RPC failure into "not a gauge".
    try:
        c = _contract(w3)
        recognised = bool(c.functions.isGauge(target).call())
        alive = bool(c.functions.isAlive(target).call())
        now = int(w3.eth.get_block("latest")["timestamp"])
    except Exception as e:
        raise VoterUnavailable(f"could not verify gauge {target}: {e}") from e

    if not recognised:
        raise NotAGauge(f"{target} is not a gauge on Voter {VOTER_ADDRESS}")
    if not alive:
        raise NotAGauge(f"gauge {target} has been killed and cannot receive votes")

    # Both windows are a function of the clock, so check before spending anything.
    from app.services import locks as _locks

    blocked = _locks.voting_blocked_reason(now)
    if blocked:
        raise VotingWindowClosed(blocked)

    # The Voter allows one vote per position per epoch. Say so plainly instead of
    # letting the simulation fail with a bare custom error.
    if has_voted_this_epoch(token_id, now):
        closes = epoch_vote_end(now)
        raise AlreadyVotedThisEpoch(
            f"veMEZO #{token_id} already voted in this epoch"
            + (f"; the next one opens after {closes}" if closes else "")
        )

    account = _account(w3)
    fn = _contract(w3).functions.vote(int(token_id), [target], [int(weight)])
    result = _send(w3, account, fn, gas=1_200_000)
    result.update({"token_id": int(token_id), "gauge": target, "weight": int(weight)})
    return result


def poke(token_id: int) -> dict[str, Any]:
    """
    Refresh the position so a cast vote actually applies.

    On testnet this pokes the veMEZO token on the same Voter. On mainnet, call
    apply_boost(ve_btc_token_id) instead — pokeBoost then poke on VeBTCVoter.
    """
    w3 = _w3()
    account = _account(w3)
    fn = _contract(w3).functions.poke(int(token_id))
    result = _send(w3, account, fn, gas=900_000)
    result["token_id"] = int(token_id)
    return result


def poke_boost(ve_btc_token_id: int) -> dict[str, Any]:
    """Apply the veMEZO boost to this veBTC position. Permissionless."""
    w3 = _w3()
    account = _account(w3)
    fn = _contract(w3).functions.pokeBoost(int(ve_btc_token_id))
    result = _send(w3, account, fn, gas=900_000)
    result["token_id"] = int(ve_btc_token_id)
    return result


def poke_vebtc(ve_btc_token_id: int) -> dict[str, Any]:
    """Refresh existing veBTC votes with the updated (boosted) voting power."""
    w3 = _w3()
    account = _account(w3)
    fn = _vebtc_voter_contract(w3).functions.poke(int(ve_btc_token_id))
    result = _send(w3, account, fn, gas=900_000)
    result["token_id"] = int(ve_btc_token_id)
    return result


def vebtc_used_weight(ve_btc_token_id: int) -> int:
    try:
        w3 = _w3()
        return int(
            _vebtc_voter_contract(w3).functions.usedWeights(int(ve_btc_token_id)).call()
        )
    except Exception as e:
        print(f"vebtc_used_weight({ve_btc_token_id}) failed: {e}")
        return 0


def apply_boost(ve_btc_token_id: int) -> dict[str, Any]:
    """
    pokeBoost, then poke on the veBTC voter if that position already has votes.

    Both calls are permissionless. A failed second poke is reported, not a discarded
    boost — pokeBoost already applied.
    """
    boosted = poke_boost(ve_btc_token_id)
    out = dict(boosted)
    out["poke_boost_tx_hash"] = boosted["tx_hash"]
    out["poke_tx_hash"] = None
    out["poke_error"] = None
    try:
        if vebtc_used_weight(ve_btc_token_id) > 0:
            out["poke_tx_hash"] = poke_vebtc(ve_btc_token_id)["tx_hash"]
    except Exception as e:
        out["poke_error"] = str(e)
        print(f"apply_boost: pokeBoost landed but veBTC poke failed for {ve_btc_token_id}: {e}")
    return out


def vote_and_poke(
    token_id: int,
    gauge: str,
    weight: int = FULL_WEIGHT,
    *,
    ve_btc_token_id: int | None = None,
) -> dict[str, Any]:
    """
    The honest unit of work: vote, then apply the boost.

    Testnet: poke(veMEZO tokenId) on the same Voter.
    Mainnet: pokeBoost(veBTC tokenId) then poke(veBTC tokenId) on VeBTCVoter if that
    position already has votes.

    A failed poke is reported without discarding the vote — the vote is on-chain and
    real, and poke can be retried by anyone.
    """
    voted = vote(token_id, gauge, weight)
    out = dict(voted)
    out["poke_tx_hash"] = None
    out["poke_boost_tx_hash"] = None
    out["poke_error"] = None
    if uses_boost_flow() and ve_btc_token_id:
        try:
            applied = apply_boost(int(ve_btc_token_id))
            out["poke_boost_tx_hash"] = applied.get("poke_boost_tx_hash")
            out["poke_tx_hash"] = applied.get("poke_tx_hash")
            out["poke_error"] = applied.get("poke_error")
        except Exception as e:
            out["poke_error"] = str(e)
            print(f"vote_and_poke: vote landed but pokeBoost failed for {ve_btc_token_id}: {e}")
        return out
    try:
        out["poke_tx_hash"] = poke(token_id)["tx_hash"]
    except Exception as e:
        out["poke_error"] = str(e)
        print(f"vote_and_poke: vote landed but poke failed for {token_id}: {e}")
    return out


# Explicit target wins; otherwise the agent picks a live gauge it can see. Set this
# once the strategy layer knows which veBTC boost gauge a given user should back.
TARGET_GAUGE = os.getenv("MEZO_TARGET_GAUGE_ADDRESS", "").strip()

_default_gauge_cache: Optional[str] = None
_default_gauge_checked_at: float = 0.0
# Long enough that a polled dashboard doesn't rescan; short enough to pick up a new
# gauge within an epoch.
_DISCOVERY_TTL_SECONDS = 300


def default_gauge(refresh: bool = False) -> Optional[str]:
    """
    The gauge to vote for when the caller doesn't name one.

    Prefers MEZO_TARGET_GAUGE_ADDRESS, and otherwise falls back to the most recently
    active live gauge. The fallback is a stopgap: picking by recent activity is not a
    strategy, and choosing *which* veBTC position to boost is the actual product
    decision still to be made.
    """
    global _default_gauge_cache

    if TARGET_GAUGE:
        target = Web3.to_checksum_address(TARGET_GAUGE)
        if is_gauge(target) and is_alive(target):
            return target
        print(f"MEZO_TARGET_GAUGE_ADDRESS {target} is not a live gauge; discovering instead")

    global _default_gauge_checked_at

    # Cache misses as well as hits: discovery walks ~30 log windows, and the dashboard
    # asks on every refresh. Without this, "no gauges found" re-scans on each poll.
    fresh = (time.time() - _default_gauge_checked_at) < _DISCOVERY_TTL_SECONDS
    if fresh and not refresh:
        return _default_gauge_cache

    discovered = discover_gauges(limit=1)
    _default_gauge_cache = discovered[0] if discovered else None
    _default_gauge_checked_at = time.time()
    return _default_gauge_cache


def gauge_label(gauge: Optional[str]) -> Optional[str]:
    """
    Display name for a gauge, with no chain read.

    These are per-veBTC boost gauges and carry no on-chain name, so the label is
    derived from the address. Kept RPC-free because the dashboard names one gauge per
    vote row and is polled every few seconds.
    """
    if not gauge:
        return None
    target = Web3.to_checksum_address(gauge)
    return f"veBTC boost gauge {target[:6]}…{target[-4:]}"


def gauge_summary(gauge: Optional[str]) -> dict[str, Any]:
    """Display fields for one gauge, for the UI's vote panel."""
    if not gauge:
        return {"gauge_address": None, "gauge_name": None, "gauge_weight": None}
    target = Web3.to_checksum_address(gauge)
    weight = None
    try:
        w3 = _w3()
        weight = int(_contract(w3).functions.weights(target).call())
    except Exception as e:
        print(f"gauge_summary weight failed for {target}: {e}")
    return {
        "gauge_address": target,
        "gauge_name": gauge_label(target),
        "gauge_weight": weight,
    }


# ---- Gauge selection ---------------------------------------------------------

# "best_yield"     — the gauge paying the most this epoch, per Matchbox incentive data
# "self"           — boost the caller's own veBTC position where it can be identified
# "least_crowded"  — the live gauge carrying the least weight, so this vote is the
#                    largest possible share of whatever that gauge pays out
# "most_active"    — the gauge with the most weight behind it
GAUGE_STRATEGY = os.getenv("MEZO_GAUGE_STRATEGY", "self").strip().lower()

# Small enough to decide inside one request; the slate comes from recent voting
# activity, so the extra candidates add little.
_SELECTION_SLATE = 5
# Measured against the public Matsnet RPC: ~1s for isAlive, ~2.6s for weights, ~1.1s
# for a balance read. Scoring is therefore bounded by wall-clock, not candidate count,
# and returns the best it found rather than blocking a request indefinitely.
_SELECTION_BUDGET_SECONDS = float(os.getenv("MEZO_SELECTION_BUDGET_SECONDS", "20"))
_selection_cache: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}

_BALANCE_ABI = [
    {
        "inputs": [{"name": "account", "type": "address"}],
        "name": "balanceOf",
        "outputs": [{"name": "", "type": "uint256"}],
        "stateMutability": "view",
        "type": "function",
    }
]


def gauge_weight(gauge: str) -> Optional[int]:
    """Total weight currently voted onto this gauge."""
    try:
        w3 = _w3()
        return int(
            _contract(w3).functions.weights(Web3.to_checksum_address(gauge)).call()
        )
    except Exception as e:
        print(f"gauge_weight({gauge}) failed: {e}")
        return None


def owns_gauge(gauge: str, owner: str) -> bool:
    """
    Whether `owner` holds the veBTC position this boost gauge tracks.

    Best effort on testnet, where there is no tokenId-to-gauge getter. On mainnet
    prefer boost_gauge_for_vebtc — that mapping exists even before anyone has voted.
    """
    try:
        w3 = _w3()
        c = w3.eth.contract(
            address=Web3.to_checksum_address(gauge), abi=_BALANCE_ABI
        )
        return int(c.functions.balanceOf(Web3.to_checksum_address(owner)).call()) > 0
    except Exception:
        return False


def select_gauge(
    owner: Optional[str] = None, strategy: Optional[str] = None
) -> dict[str, Any]:
    """
    Choose a gauge to vote for, and say why.

    Returns {"gauge", "reason", "strategy", "considered"}. `gauge` is None when nothing
    live could be found, which callers must treat as "do not vote" rather than
    substituting a guess — voting for the wrong veBTC position hands someone else the
    boost the user paid for.
    """
    chosen_strategy = (strategy or GAUGE_STRATEGY).lower()

    cache_key = (str(owner or "").lower(), chosen_strategy)
    cached = _selection_cache.get(cache_key)
    if cached and (time.time() - cached[0]) < _DISCOVERY_TTL_SECONDS:
        return cached[1]

    def _remember(result: dict[str, Any]) -> dict[str, Any]:
        _selection_cache[cache_key] = (time.time(), result)
        return result

    if TARGET_GAUGE:
        target = Web3.to_checksum_address(TARGET_GAUGE)
        if is_gauge(target) and is_alive(target):
            return _remember({
                "gauge": target,
                "reason": "explicitly configured via MEZO_TARGET_GAUGE_ADDRESS",
                "strategy": "configured",
                "considered": 1,
            })

    if chosen_strategy == "self" and owner and uses_boost_flow():
        from app.services import vebtc

        positions = vebtc.list_operator_positions(owner)
        for pos in positions:
            mapped = boost_gauge_for_vebtc(int(pos["token_id"]))
            if mapped and is_alive(mapped):
                target = Web3.to_checksum_address(mapped)
                return _remember({
                    "gauge": target,
                    "reason": (
                        f"BoostVoter.boostableTokenIdToGauge maps veBTC "
                        f"#{pos['token_id']} to this gauge, so the vote boosts "
                        "the caller's own position"
                    ),
                    "strategy": "self",
                    "considered": len(positions),
                })
        if positions:
            return _remember({
                "gauge": None,
                "reason": (
                    "this veBTC position has no boost gauge yet; the owner must "
                    "call createBoostGauge on BoostVoter first"
                ),
                "strategy": "self",
                "considered": len(positions),
            })
        return _remember({
            "gauge": None,
            "reason": "no veBTC position to self-boost; lock BTC first",
            "strategy": "self",
            "considered": 0,
        })

    candidates = discover_gauges(limit=_SELECTION_SLATE)
    if not candidates:
        return _remember({
            "gauge": None,
            "reason": "no live gauge could be found in recent voting activity",
            "strategy": chosen_strategy,
            "considered": 0,
        })

    deadline = time.monotonic() + _SELECTION_BUDGET_SECONDS

    if chosen_strategy == "self" and owner:
        for candidate in candidates:
            if time.monotonic() >= deadline:
                break
            if owns_gauge(candidate, owner):
                return _remember({
                    "gauge": candidate,
                    "reason": (
                        "this is the caller's own veBTC boost gauge, so the vote "
                        "boosts their position rather than someone else's"
                    ),
                    "strategy": "self",
                    "considered": len(candidates),
                })

    known: list[tuple[str, int]] = []
    for candidate in candidates:
        if time.monotonic() >= deadline and known:
            # Out of budget with something usable already: decide on what we have
            # rather than make the caller wait on a slow endpoint.
            break
        weight = gauge_weight(candidate)
        if weight is not None:
            known.append((candidate, weight))
    if not known:
        return _remember({
            "gauge": candidates[0],
            "reason": "weights unreadable; fell back to the most recently active gauge",
            "strategy": chosen_strategy,
            "considered": len(candidates),
        })

    # Yield beats structure when we can actually see what a gauge pays. Matchbox
    # publishes per-gauge incentives; without a key this is skipped and the structural
    # rules below still apply.
    if chosen_strategy in ("best_yield", "self", "least_crowded"):
        aprs = matchbox.apr_by_gauge()
        priced = [(c, aprs[c.lower()]) for c, _ in known if c.lower() in aprs]
        if priced:
            pick, apr = max(priced, key=lambda kv: kv[1])
            prefix = ""
            if chosen_strategy == "self":
                prefix = (
                    "the caller's own boost gauge could not be identified on-chain, so "
                )
            return _remember({
                "gauge": pick,
                "reason": (
                    f"{prefix}picked the highest-paying of {len(priced)} priced gauges "
                    f"({apr:.2f}% APR this epoch, per Matchbox; APRs are indicative "
                    "because some bribe tokens are unpriced)"
                ),
                "strategy": "best_yield",
                "considered": len(candidates),
                "apr_percent": apr,
                "apr_is_indicative": True,
            })

    if chosen_strategy == "most_active":
        pick, weight = max(known, key=lambda kv: kv[1])
        why = f"carries the most weight of {len(known)} live gauges ({weight})"
    else:
        # Default for "least_crowded", and where "self" found no owned gauge: a vote
        # on a lightly-backed gauge is a larger share of what that gauge pays out.
        pick, weight = min(known, key=lambda kv: kv[1])
        why = (
            f"least crowded of {len(known)} live gauges ({weight} weight), so this "
            "vote takes the largest share of its rewards"
        )
        if chosen_strategy == "self":
            why = (
                "the caller's own boost gauge could not be identified on-chain, so "
                "picked the " + why
            )

    return _remember({
        "gauge": pick,
        "reason": why,
        "strategy": chosen_strategy,
        "considered": len(candidates),
    })
