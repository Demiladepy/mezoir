import asyncio
import json
import os
import time
from datetime import datetime, timezone
from typing import TypedDict

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from langgraph.graph import END, StateGraph
from pydantic import BaseModel, Field

from app.services import (
    accounts,
    analytics,
    audit as audit_service,
    auth,
    delegated,
    goldsky,
    mainnet_config,
    network,
    strategy,
    transactions,
    vebtc,
    users,
    vemezo,
    voter,
)
from app.services.context import build_action_context
from app.services.intent import parse_intent_llm
from app.services.strategy import (
    DEFAULT_MEZO_LOCK,
    DEFAULT_VOTE_WEIGHT_WEI,
    explain_plan,
    generate_rationale_llm,
    select_actions,
    select_actions_with_decisions,
)

load_dotenv()

app = FastAPI(title="Mezoir Agent Service")

_DEFAULT_CORS_ORIGINS = [
    "http://localhost:3000",
    "http://localhost:5173",
    "https://mezoir.vercel.app",
]

# CORS_ORIGINS: comma-separated extra browser origins (e.g. Vercel preview URLs).
_extra_origins = [
    o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_DEFAULT_CORS_ORIGINS + _extra_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    """Return JSON (with CORS headers) instead of a plain-text 500 the browser blocks."""
    if isinstance(exc, HTTPException):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
    return JSONResponse(status_code=500, content={"detail": str(exc)})


def _explorer_tx_url(tx_hash: str) -> str:
    return network.explorer_tx_url(tx_hash)


class EchoState(TypedDict):
    text: str
    response: str


class DelegatedVoteRequest(BaseModel):
    user_address: str = Field(..., min_length=1)
    token_id: int | None = Field(
        None, description="veMEZO token to vote with; defaults to the newest one"
    )
    ve_btc_token_id: int | None = Field(
        None,
        description="veBTC token to pokeBoost on mainnet; ignored on testnet",
        gt=0,
    )
    weight_wei: int | None = Field(None, gt=0)
    poke_only: bool = Field(
        False,
        description="Only poke an existing vote; skips vote broadcast and cooldown",
    )


class LockBtcRequest(BaseModel):
    amount_btc: float = Field(..., gt=0, description="Amount of BTC to lock")
    duration_days: int = Field(
        ..., gt=0, le=4 * 365, description="Lock duration in days"
    )


class LockBtcResponse(BaseModel):
    tx_hash: str
    token_id: int | None
    block_number: int
    explorer_url: str


class LockMezoRequest(BaseModel):
    amount_mezo: float = Field(..., gt=0, description="Amount of MEZO to lock")
    duration_days: int = Field(
        ..., gt=0, le=4 * 365, description="Lock duration in days"
    )


class LockMezoResponse(BaseModel):
    tx_hash: str
    token_id: int | None
    block_number: int
    explorer_url: str


class SetAllowedManagerRequest(BaseModel):
    manager_address: str = Field(..., min_length=1)


class SetAllowedManagerResponse(BaseModel):
    tx_hash: str
    block_number: int
    explorer_url: str


class ExecuteRequest(BaseModel):
    intent: str = Field(..., min_length=1)
    amount_btc: float = Field(..., gt=0)
    amount_mezo: float | None = Field(
        default=None,
        gt=0,
        description="MEZO to lock when the plan chooses veMEZO. Defaults to 0.001.",
    )
    # Connected wallet, when there is one. Reads are scoped to it; execution still
    # signs with the operator key until user-side signing lands.
    user_address: str | None = Field(default=None)


class PlanVoteRequest(BaseModel):
    user_address: str | None = Field(default=None)
    token_id: int = Field(..., gt=0)
    ve_btc_token_id: int | None = Field(default=None, gt=0)
    gauge: str | None = Field(default=None)
    weight_wei: int | None = Field(default=None, gt=0)


class PlanBoostRequest(BaseModel):
    user_address: str | None = Field(default=None)
    ve_btc_token_id: int = Field(..., gt=0)
    ve_mezo_token_id: int = Field(..., gt=0)


def echo_node(state: EchoState) -> EchoState:
    return {"text": state["text"], "response": state["text"]}


graph = StateGraph(EchoState)
graph.add_node("echo", echo_node)
graph.set_entry_point("echo")
graph.add_edge("echo", END)
echo_flow = graph.compile()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/agent/ready")
def full_ready(user: str | None = None) -> dict:
    """
    Full production audit: delegated vote path + subgraph sync.

    Optional `?user=0x...` previews gauge selection for that wallet.
    """
    return audit_service.full_readiness(user_address=user)


@app.get("/agent/ready/delegated")
def delegated_ready(vote: bool = False, user: str | None = None) -> dict:
    """
    Configuration audit for the v0.2 path.

    `?vote=true` includes checks needed before the agent can broadcast a vote.
    `?user=0x...` previews boost-gauge selection for that wallet.
    """
    return delegated.readiness(require_vote=vote, user_address=user)


@app.get("/agent/ready/subgraph")
def subgraph_ready() -> dict:
    """Goldsky subgraph sync health for dashboard and activity feeds."""
    status = goldsky.subgraph_health()
    status["ready"] = goldsky.is_subgraph_ready(status)
    return status


@app.get("/agent/ready/mainnet")
def mainnet_contract_ready() -> dict:
    """
    Verify mainnet Voter + ve proxy addresses against live mainnet RPC.

    Use before flipping MEZO_NETWORK=mainnet or deploying the mainnet subgraph.
    """
    rpc = os.getenv("MEZO_MAINNET_RPC_URL", "").strip() or "https://mezo-mainnet.boar.network"
    return mainnet_config.verify(rpc_url=rpc)


@app.post("/echo")
def echo(payload: dict[str, str]) -> dict[str, str]:
    text = payload.get("text", "")
    result = echo_flow.invoke({"text": text, "response": ""})
    return {"response": result["response"]}


def _require_operator_signing() -> None:
    """
    Guard the v0.1 custody paths. They sign with one shared key, so on mainnet any
    caller could spend real BTC from it. Off unless deliberately enabled.
    """
    if not network.operator_signing_allowed():
        raise HTTPException(
            status_code=403,
            detail=(
                "Operator-signed execution is disabled on mainnet. Use POST /agent/plan "
                "and sign with your own wallet, or set ALLOW_OPERATOR_SIGNING_ON_MAINNET=true "
                "to re-enable the shared-key demo path."
            ),
        )


@app.post("/agent/lock_btc", response_model=LockBtcResponse)
def lock_btc_endpoint(req: LockBtcRequest):
    """
    First end-to-end action.
    Locks BTC into veBTC on Mezo testnet via the agent's operator wallet.
    """
    _require_operator_signing()
    try:
        result = vebtc.lock_btc(req.amount_btc, req.duration_days)
        return LockBtcResponse(
            tx_hash=result["tx_hash"],
            token_id=result["token_id"],
            block_number=result["block_number"],
            explorer_url=_explorer_tx_url(result['tx_hash']),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/agent/lock_mezo", response_model=LockMezoResponse)
def lock_mezo_endpoint(req: LockMezoRequest):
    _require_operator_signing()
    try:
        result = vemezo.lock_mezo(req.amount_mezo, req.duration_days)
        return LockMezoResponse(
            tx_hash=result["tx_hash"],
            token_id=result["token_id"],
            block_number=result["block_number"],
            explorer_url=_explorer_tx_url(result['tx_hash']),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/agent/balance/{address}")
def balance_endpoint(address: str):
    return {"address": address, "vebtc_count": vebtc.get_balance(address)}


@app.post("/agent/set_allowed_manager", response_model=SetAllowedManagerResponse)
def set_allowed_manager_endpoint(req: SetAllowedManagerRequest):
    try:
        result = vebtc.set_allowed_manager(req.manager_address)
        return SetAllowedManagerResponse(
            tx_hash=result["tx_hash"],
            block_number=result["block_number"],
            explorer_url=_explorer_tx_url(result["tx_hash"]),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/agent/lock/{token_id}")
def lock_info_endpoint(token_id: int):
    try:
        return vebtc.get_lock_info(token_id)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.get("/agent/lock_mezo/{token_id}")
def lock_info_mezo_endpoint(token_id: int):
    return vemezo.get_lock_info_mezo(token_id)


# ---- Authentication ----------------------------------------------------------
#
# Mezoir had one identity until now -- the shared operator wallet -- and served its
# positions to whoever loaded the page. Sign-in makes every request answerable to a
# user. Wallets sign a challenge; there are no passwords to store or leak.


class NonceRequest(BaseModel):
    address: str = Field(..., min_length=1)


class VerifyRequest(BaseModel):
    address: str = Field(..., min_length=1)
    signature: str = Field(..., min_length=1)


class DisplayNameRequest(BaseModel):
    display_name: str | None = Field(default=None, max_length=64)


def current_user(authorization: str | None = Header(default=None)) -> str:
    """
    The signed-in address, or 401.

    Use as a dependency on anything that acts for a user. Reading the address from a
    verified token rather than the request body is the whole point: a body field is a
    claim, a token is proof.
    """
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="sign in to continue")
    token = authorization.split(" ", 1)[1].strip()
    try:
        return auth.read_token(token)
    except auth.AuthError as e:
        raise HTTPException(status_code=401, detail=str(e)) from e


def optional_user(authorization: str | None = Header(default=None)) -> str | None:
    """
    Signed-in address when there is one, else None. For endpoints that still serve
    anonymous callers during the migration.

    A *missing* header is anonymous; a header that is present but invalid is an error.
    Treating an expired token as anonymous would quietly serve the operator's positions
    to a user whose session lapsed, and never tell the client to sign in again.
    """
    if not authorization:
        return None
    return current_user(authorization)


REQUIRE_AUTH = os.getenv("REQUIRE_AUTH", "").strip().lower() in {"1", "true", "yes"}


def resolve_caller(signed_in: str | None, claimed: str | None) -> str | None:
    """
    Which address a request acts for.

    A verified token beats anything in the body: the body is a claim the caller typed,
    the token is proof they hold the key. While REQUIRE_AUTH is off the claim is still
    honoured so the existing UI keeps working; turning it on makes sign-in mandatory.
    """
    if signed_in:
        return signed_in
    if REQUIRE_AUTH:
        raise HTTPException(status_code=401, detail="sign in to continue")
    return claimed



@app.post("/auth/nonce")
def auth_nonce(body: NonceRequest):
    """Issue a challenge for this wallet to sign."""
    try:
        challenge = auth.create_challenge(body.address)
    except auth.AuthError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {
        "address": challenge.address,
        "nonce": challenge.nonce,
        "message": challenge.message,
        "expires_at": challenge.expires_at,
    }


@app.post("/auth/verify")
def auth_verify(body: VerifyRequest):
    """Exchange a signed challenge for a session token."""
    try:
        user = auth.verify_signature(body.address, body.signature)
        token = auth.issue_token(body.address)
    except auth.AuthError as e:
        raise HTTPException(status_code=401, detail=str(e)) from e
    analytics.record(analytics.SIGN_IN, body.address, returning=user.get("sign_in_count", 0) > 1)
    return {
        "token": token,
        "expires_in": auth.SESSION_TTL_SECONDS,
        "user": user,
    }


@app.get("/auth/me")
def auth_me(address: str = Depends(current_user)):
    user = users.get_user(address)
    if user is None:
        raise HTTPException(status_code=404, detail="no such account")
    return user


@app.patch("/auth/me")
def auth_update_me(body: DisplayNameRequest, address: str = Depends(current_user)):
    updated = users.set_display_name(address, body.display_name)
    if updated is None:
        raise HTTPException(status_code=404, detail="no such account")
    return updated


ADMIN_SECRET = os.getenv("ADMIN_SECRET", "").strip()


def _require_admin(x_admin_key: str | None = Header(default=None)) -> bool:
    if not ADMIN_SECRET or x_admin_key != ADMIN_SECRET:
        raise HTTPException(status_code=404, detail="not found")
    return True


@app.get("/admin/stats")
def admin_stats(_: bool = Depends(_require_admin)):
    """
    Headline usage numbers. Requires `X-Admin-Key: ADMIN_SECRET`. Hidden when unset.

    The funnel counts distinct wallets per stage, not events: counting events alone
    lets one enthusiastic wallet look like traction.
    """
    stats = users.stats()
    stats["usage"] = analytics.summary()
    return stats


@app.get("/admin/events")
def admin_events(limit: int = 20, _: bool = Depends(_require_admin)):
    """Recent usage events, newest first."""
    return {"events": analytics.recent(limit)}


@app.get("/agent/dashboard")
async def get_dashboard(
    address: str | None = None, signed_in: str | None = Depends(optional_user)
):
    """
    Live positions.

    A signed-in caller always sees their own positions and `address` is ignored, so
    one account cannot read another's. Anonymously, `address` selects the wallet and
    omitting it falls back to the agent operator's.
    """
    if address is not None and accounts.normalize(address) is None:
        raise HTTPException(status_code=400, detail=f"invalid address: {address}")
    # A signed-in user sees their own positions, never whichever address was asked for.
    subject = signed_in or address
    try:
        return await _build_dashboard(subject)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.get("/agent/activity")
async def get_activity():
    return await asyncio.to_thread(goldsky.get_recent_activity, 5)


async def _build_dashboard(owner_address: str | None = None) -> dict:
    operator = accounts.resolve_owner(owner_address) or ""
    if operator:
        try:
            dash = await asyncio.to_thread(goldsky.try_dashboard_from_subgraph, operator)
            if dash is not None:
                gauge_state = await asyncio.to_thread(voter.get_voter_state)
                dash["gauge_total_votes_wei"] = str(gauge_state.get("total_weight") or 0)
                for v in dash["active_votes"]:
                    # Each vote names its own gauge; voter-wide state has no such field.
                    v["gauge_name"] = voter.gauge_label(v.get("gauge"))
                dash["is_operator"] = accounts.is_operator(operator)
                print("dashboard via goldsky")
                return dash
        except Exception as e:
            print(f"dashboard goldsky failed: {e}")

    print("dashboard via rpc fallback")
    snapshot = await asyncio.to_thread(vebtc.read_chain_snapshot, operator or None)
    gauge_state = await asyncio.to_thread(voter.get_voter_state)

    operator_votes: list[dict] = []
    mezo_count = snapshot.get("mezo_position_count", 0) or 0
    if mezo_count > 0:
        newest_id = snapshot.get("mezo_newest_token_id")
        if newest_id is not None:
            try:
                # usedWeights covers every gauge this position backs, so the panel
                # reports a real vote without needing to know which gauge it went to.
                vote_weight = await asyncio.to_thread(voter.used_weight, int(newest_id))
                if vote_weight > 0:
                    target = await asyncio.to_thread(voter.default_gauge)
                    operator_votes.append(
                        {
                            "token_id": int(newest_id),
                            "weight_wei": str(vote_weight),
                            "gauge_name": voter.gauge_label(target),
                        }
                    )
            except Exception:
                pass

    return {
        "btc_positions": snapshot.get("operator_position_count", 0),
        "btc_total_locked": snapshot.get("operator_total_locked_btc", 0),
        "mezo_positions": snapshot.get("mezo_position_count", 0),
        "mezo_total_locked": snapshot.get("mezo_total_locked", 0),
        "active_votes": operator_votes,
        "gauge_total_votes_wei": str(gauge_state.get("total_weight") or 0),
        "operator_address": snapshot.get("operator_address"),
        "block_number": snapshot.get("block_number"),
        "is_operator": snapshot.get("is_operator", True),
    }


@app.post("/agent/plan")
async def plan_endpoint(
    body: ExecuteRequest, signed_in: str | None = Depends(optional_user)
):
    """
    v0.2 user-owned path: decide what to do and return unsigned transactions for the
    user's own wallet to sign. Touches no keys and sends nothing on-chain.

    The resulting veNFTs are owned by the user; the agent is authorised as
    a restricted executor contract so it can vote and rebalance without custody.
    Approving the agent's own key would NOT be custody-free: the escrow's single
    approved-or-owner check also permits transferFrom and withdraw.
    """
    if body.user_address is not None and accounts.normalize(body.user_address) is None:
        raise HTTPException(
            status_code=400, detail=f"invalid address: {body.user_address}"
        )
    # Plan for whoever is signed in; the body address is only a fallback.
    body.user_address = resolve_caller(signed_in, body.user_address)

    try:
        await asyncio.to_thread(delegated.assert_plan_ready)
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e

    parsed = await asyncio.to_thread(parse_intent_llm, body.intent)
    snapshot = await asyncio.to_thread(vebtc.read_chain_snapshot, body.user_address)

    block_timestamp = snapshot.get("block_timestamp")
    if not isinstance(block_timestamp, int):
        raise HTTPException(
            status_code=503,
            detail="could not read chain timestamp; cannot build lock durations",
        )

    decision_pack = await asyncio.to_thread(
        select_actions_with_decisions,
        parsed,
        body.amount_btc,
        snapshot,
        body.amount_mezo,
    )
    actions = decision_pack["actions"]

    try:
        plan = transactions.build_plan(actions, block_timestamp)
    except ValueError as e:
        analytics.record(analytics.PLAN_FAILED, body.user_address, error=str(e)[:200])
        raise HTTPException(status_code=500, detail=str(e)) from e

    analytics.record(
        analytics.PLAN_BUILT,
        body.user_address,
        profile=parsed.profile,
        steps=len(plan),
        amount_btc=body.amount_btc,
    )

    return {
        "intent_parsed": parsed.model_dump(),
        "chain_snapshot": snapshot,
        "decisions": decision_pack["decisions"],
        "plan": plan,
        "manager_address": accounts.operator_address(),
        "explanation": explain_plan(actions, parsed),
    }


@app.post("/agent/plan_vote")
async def plan_vote_endpoint(
    body: PlanVoteRequest, signed_in: str | None = Depends(optional_user)
):
    """
    Unsigned vote + poke for the user's wallet to sign and pay gas.

    Used when the operator cannot (or should not) sponsor the delegated vote.
    Touches no keys and sends nothing on-chain.
    """
    user_address = resolve_caller(signed_in, body.user_address)
    if not user_address:
        raise HTTPException(status_code=400, detail="user_address is required")

    try:
        await asyncio.to_thread(delegated.assert_plan_ready)
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e

    choice = await asyncio.to_thread(voter.select_gauge, user_address)
    target = body.gauge or choice.get("gauge")
    if not target:
        raise HTTPException(
            status_code=409,
            detail=choice.get("reason") or "no boost gauge could be selected",
        )

    weight = body.weight_wei or DEFAULT_VOTE_WEIGHT_WEI
    txs = transactions.build_vote_and_poke(
        body.token_id,
        target,
        weight,
        ve_btc_token_id=body.ve_btc_token_id,
    )
    return {
        "token_id": body.token_id,
        "ve_btc_token_id": body.ve_btc_token_id,
        "gauge": target,
        "gauge_reason": choice.get("reason"),
        "weight_wei": str(weight),
        "signer": "user",
        "transactions": txs,
    }


@app.post("/agent/plan_boost")
async def plan_boost_endpoint(
    body: PlanBoostRequest, signed_in: str | None = Depends(optional_user)
):
    """
    Unsigned authorisation for the agent, after lock receipts reveal token ids.

    Both networks end with an ERC721 approve of the veMEZO position, because
    setAllowedManager is team-only everywhere. Mainnet additionally mints the veBTC
    position's boost gauge when it does not exist yet. Touches no keys and sends
    nothing on-chain.
    """
    user_address = resolve_caller(signed_in, body.user_address)
    if not user_address:
        raise HTTPException(status_code=400, detail="user_address is required")

    # Approve the restricted executor, never the agent's own key: the escrow's single
    # "approved or owner" check means an approved EOA can also transfer the lock away.
    executor = voter.executor_address()

    mapped = await asyncio.to_thread(
        voter.boost_gauge_for_vebtc, body.ve_btc_token_id
    )

    if executor is None:
        # No executor deployed yet. Hand back no approval at all rather than a
        # custodial one; the user signs their own vote via POST /agent/plan_vote,
        # which needs no authorisation because they are the owner.
        return {
            "ve_btc_token_id": body.ve_btc_token_id,
            "ve_mezo_token_id": body.ve_mezo_token_id,
            "gauge": mapped,
            "needs_create_boost_gauge": voter.uses_boost_flow() and mapped is None,
            "signer": "user",
            "transactions": [],
            "authorisation": "none",
            "reason": (
                "No restricted executor is deployed (AGENT_EXECUTOR_ADDRESS unset). "
                "Approving the agent's key would also allow it to transfer and "
                "withdraw this position, so no approval is offered. Vote with your "
                "own wallet via /agent/plan_vote instead."
            ),
        }

    try:
        txs = transactions.build_approve_nft(
            executor, body.ve_mezo_token_id, is_mezo=True
        )
        if voter.uses_boost_flow() and mapped is None:
            txs = transactions.build_create_boost_gauge(body.ve_btc_token_id) + txs
    except ValueError as e:
        raise HTTPException(status_code=500, detail=str(e)) from e
    return {
        "ve_btc_token_id": body.ve_btc_token_id,
        "ve_mezo_token_id": body.ve_mezo_token_id,
        "gauge": mapped,
        "needs_create_boost_gauge": voter.uses_boost_flow() and mapped is None,
        "signer": "user",
        "transactions": txs,
        "authorisation": "executor",
        "reason": f"Approving restricted executor {executor}, which cannot transfer or withdraw.",
    }


# Per-address cooldown for the one v0.2 endpoint that spends operator gas. In-process
# only: it resets on restart and is not shared across replicas, so it throttles honest
# repeat-clicking rather than a determined attacker. Real protection needs the vote to
# be paid for by whoever asked for it.
DELEGATED_VOTE_COOLDOWN_SECONDS = int(
    os.getenv("DELEGATED_VOTE_COOLDOWN_SECONDS", "30")
)


@app.post("/agent/execute_delegated")
async def execute_delegated_endpoint(
    body: DelegatedVoteRequest, signed_in: str | None = Depends(optional_user)
):
    """
    Cast the gauge vote the plan promised, on a position the user owns.

    This is the other half of the v0.2 flow: the user signs the lock and
    authorisation (setAllowedManager on testnet, ERC721 approve on mainnet), then
    the agent votes with its own key. The position never leaves the user's wallet.
    """
    user_address = accounts.normalize(
        resolve_caller(signed_in, body.user_address)
    )
    if user_address is None:
        raise HTTPException(
            status_code=400, detail=f"invalid address: {body.user_address}"
        )

    token_id = body.token_id
    if token_id is None:
        positions = await asyncio.to_thread(
            vemezo.list_operator_positions_mezo, user_address
        )
        if not positions:
            raise HTTPException(
                status_code=404,
                detail=f"no veMEZO position found for {user_address}",
            )
        token_id = int(positions[-1]["token_id"])

    # The chain enforces the manager rights, but check ownership here so a caller
    # cannot spend the operator's gas voting with someone else's position.
    owner = await asyncio.to_thread(vemezo.owner_of_mezo, token_id)
    if owner is None:
        raise HTTPException(
            status_code=502, detail=f"could not read owner of veMEZO #{token_id}"
        )
    if owner != user_address:
        raise HTTPException(
            status_code=403,
            detail=f"veMEZO #{token_id} is not owned by {user_address}",
        )

    if voter.uses_boost_flow():
        approved = await asyncio.to_thread(
            vemezo.is_operator_approved, token_id, accounts.operator_address()
        )
        if approved is None:
            raise HTTPException(
                status_code=502,
                detail=f"could not read approval of veMEZO #{token_id}",
            )
        if not approved:
            raise HTTPException(
                status_code=403,
                detail=(
                    f"veMEZO #{token_id} is not approved for the agent; "
                    "sign ERC721 approve first"
                ),
            )

    try:
        await asyncio.to_thread(delegated.assert_vote_ready)
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e

    if body.poke_only:
        try:
            if voter.uses_boost_flow() and body.ve_btc_token_id:
                details = await asyncio.to_thread(
                    voter.apply_boost, body.ve_btc_token_id
                )
            else:
                details = await asyncio.to_thread(voter.poke, token_id)
        except Exception as e:
            raise HTTPException(status_code=502, detail=f"poke failed: {e}") from e
        poke_hash = details.get("poke_boost_tx_hash") or details["tx_hash"]
        return {
            "token_id": token_id,
            "ve_btc_token_id": body.ve_btc_token_id,
            "weight_wei": str(body.weight_wei or strategy.DEFAULT_VOTE_WEIGHT_WEI),
            "gauge_name": None,
            "gauge_address": None,
            "gauge_reason": "poke-only retry",
            "gauge_strategy": voter.GAUGE_STRATEGY,
            "poke_only": True,
            "poke_tx_hash": details.get("poke_tx_hash") or details.get("tx_hash"),
            "poke_boost_tx_hash": details.get("poke_boost_tx_hash"),
            "poke_error": details.get("poke_error"),
            "tx_hash": poke_hash,
            "block_number": details.get("block_number"),
            "explorer_url": _explorer_tx_url(poke_hash),
        }

    remaining = users.delegated_vote_seconds_remaining(
        user_address, DELEGATED_VOTE_COOLDOWN_SECONDS
    )
    if remaining is not None:
        raise HTTPException(
            status_code=429,
            detail=(
                f"a vote for {user_address} was just cast; retry in {remaining}s"
            ),
        )
    # Recorded before the send, so a slow or hanging broadcast cannot be retried into
    # a second vote while the first is still in flight.
    users.record_delegated_vote(user_address)

    weight = int(body.weight_wei or strategy.DEFAULT_VOTE_WEIGHT_WEI)
    choice = await asyncio.to_thread(voter.select_gauge, user_address)
    target = choice["gauge"]
    if not target:
        raise HTTPException(
            status_code=503,
            detail=f"no gauge to vote for: {choice['reason']}",
        )
    try:
        if body.ve_btc_token_id:
            details = await asyncio.to_thread(
                voter.vote_and_poke,
                token_id,
                target,
                weight,
                ve_btc_token_id=body.ve_btc_token_id,
            )
        else:
            details = await asyncio.to_thread(
                voter.vote_and_poke, token_id, target, weight
            )
    except Exception as e:
        users.clear_delegated_vote_cooldown(user_address)
        analytics.record(analytics.VOTE_FAILED, user_address, error=str(e)[:200])
        raise HTTPException(status_code=502, detail=f"vote failed: {e}") from e

    analytics.record(
        analytics.VOTE_CAST,
        user_address,
        token_id=token_id,
        gauge=target,
        tx_hash=details.get("tx_hash"),
    )
    summary = await asyncio.to_thread(voter.gauge_summary, target)
    return {
        "token_id": token_id,
        "ve_btc_token_id": body.ve_btc_token_id,
        "weight_wei": str(weight),
        "gauge_name": summary.get("gauge_name"),
        "gauge_address": summary.get("gauge_address"),
        "gauge_reason": choice["reason"],
        "gauge_strategy": choice["strategy"],
        "poke_only": False,
        "poke_tx_hash": details.get("poke_tx_hash"),
        "poke_boost_tx_hash": details.get("poke_boost_tx_hash"),
        "poke_error": details.get("poke_error"),
        "tx_hash": details["tx_hash"],
        "block_number": details.get("block_number"),
        "explorer_url": _explorer_tx_url(details["tx_hash"]),
    }


@app.post("/agent/execute")
def execute_endpoint(body: ExecuteRequest):
    _require_operator_signing()
    parsed = parse_intent_llm(body.intent)
    chain_snapshot = vebtc.read_chain_snapshot(body.user_address)
    decision_pack = select_actions_with_decisions(
        parsed, body.amount_btc, chain_snapshot, body.amount_mezo
    )
    actions = decision_pack["actions"]
    decisions = decision_pack["decisions"]
    results: list[dict] = []
    last_mezo_token_id = None
    for action in actions:
        atype = action["type"]
        rationale = action["rationale"]
        try:
            if atype == "lock_btc":
                p = action["params"]
                details = vebtc.lock_btc(
                    p["amount_btc"],
                    p["duration_days"],
                )
            elif atype == "extend_unlock":
                p = action["params"]
                try:
                    details = vebtc.extend_unlock(
                        p["token_id"],
                        p["new_unlock_time"],
                    )
                except Exception:
                    fallback = select_actions(parsed, body.amount_btc)[0]
                    fp = fallback["params"]
                    details = vebtc.lock_btc(
                        fp["amount_btc"],
                        fp["duration_days"],
                    )
            elif atype == "lock_mezo":
                p = action["params"]
                details = vemezo.lock_mezo(
                    p["amount_mezo"],
                    p["duration_days"],
                )
                last_mezo_token_id = details.get("token_id")
            elif atype == "set_allowed_manager_mezo":
                p = action["params"]
                details = vemezo.set_allowed_manager_mezo(p["manager_address"])
            elif atype == "extend_unlock_mezo":
                p = action["params"]
                try:
                    details = vemezo.extend_unlock_mezo(
                        p["token_id"],
                        p["new_unlock_time"],
                    )
                except Exception:
                    details = vemezo.lock_mezo(DEFAULT_MEZO_LOCK, 365)
                last_mezo_token_id = details.get("token_id", p.get("token_id"))
            elif atype == "vote_gauge":
                p = dict(action["params"])
                if p.get("token_id") == "__POST_LOCK_MEZO__":
                    if last_mezo_token_id is None:
                        continue
                    p["token_id"] = last_mezo_token_id
                choice = voter.select_gauge(body.user_address)
                target = choice["gauge"]
                if not target:
                    raise RuntimeError(f"no gauge to vote for: {choice['reason']}")
                details = voter.vote_and_poke(int(p["token_id"]), target, int(p["weight"]))
                details["gauge_name"] = voter.gauge_label(target)
                details["gauge_reason"] = choice["reason"]
                details["token_id"] = int(p["token_id"])
                details["weight"] = int(p["weight"])
            elif atype == "set_allowed_manager":
                p = action["params"]
                details = vebtc.set_allowed_manager(p["manager_address"])
            else:
                continue
            tx_hash = details["tx_hash"]
            explorer_url = _explorer_tx_url(tx_hash)
            entry: dict = {
                "action": atype,
                "success": True,
                "tx_hash": tx_hash,
                "explorer_url": explorer_url,
                "rationale": rationale,
                "details": details,
            }
            try:
                ctx = build_action_context(action, parsed.model_dump(), chain_snapshot)
                ctx["tx_hash"] = details.get("tx_hash")
                ctx["execution"] = {"block_number": details.get("block_number")}
                enriched = generate_rationale_llm(action, parsed, ctx)
                if enriched:
                    entry["rationale"] = enriched
            except Exception:
                pass
            results.append(entry)
        except Exception as e:
            fail_entry: dict = {
                "action": atype,
                "success": False,
                "error": str(e),
                "rationale": rationale,
            }
            try:
                ctx = build_action_context(action, parsed.model_dump(), chain_snapshot)
                ctx["execution"] = {
                    "tx_hash": None,
                    "block_number": None,
                    "error": str(e),
                }
                enriched = generate_rationale_llm(
                    action,
                    parsed,
                    ctx,
                )
                if enriched:
                    fail_entry["rationale"] = enriched
            except Exception:
                pass
            results.append(fail_entry)
    explanation = explain_plan(actions, parsed)
    return {
        "intent_parsed": parsed.model_dump(),
        "chain_snapshot": chain_snapshot,
        "actions_taken": results,
        "decisions": decisions,
        "explanation": explanation,
    }


@app.get("/agent/execute_stream")
async def execute_stream_endpoint(
    intent: str,
    amount_btc: float,
    amount_mezo: float | None = None,
    user_address: str | None = None,
):
    _require_operator_signing()
    if user_address is not None and accounts.normalize(user_address) is None:
        raise HTTPException(status_code=400, detail=f"invalid address: {user_address}")
    req = ExecuteRequest(
        intent=intent,
        amount_btc=amount_btc,
        amount_mezo=amount_mezo,
        user_address=user_address,
    )

    def _sse(payload: dict) -> str:
        return f"data: {json.dumps(payload)}\n\n"

    def _ts() -> str:
        return datetime.now(timezone.utc).isoformat()

    async def stream():
        last_mezo_token_id = None
        yield _sse(
            {"type": "log", "timestamp": _ts(), "message": "Parsing intent..."}
        )
        await asyncio.sleep(0)

        parsed = parse_intent_llm(req.intent)
        yield _sse(
            {
                "type": "parsed_intent",
                "intent_parsed": parsed.model_dump(),
            }
        )
        await asyncio.sleep(0)

        yield _sse(
            {
                "type": "log",
                "timestamp": _ts(),
                "message": (
                    f"Classified as {parsed.profile} with {parsed.priority} priority"
                ),
            }
        )
        await asyncio.sleep(0)

        yield _sse(
            {"type": "log", "timestamp": _ts(), "message": "Reading chain state..."}
        )
        await asyncio.sleep(0)

        yield _sse(
            {
                "type": "log",
                "timestamp": _ts(),
                "message": "Reading on-chain positions...",
            }
        )
        await asyncio.sleep(0)

        snapshot = await asyncio.to_thread(vebtc.read_chain_snapshot, req.user_address)
        yield _sse({"type": "chain_snapshot", "snapshot": snapshot})
        await asyncio.sleep(0)

        pos_count = snapshot.get("operator_position_count")
        total_locked = snapshot.get("operator_total_locked_btc")
        try:
            pos_text = int(pos_count if pos_count is not None else 0)
        except Exception:
            pos_text = 0
        try:
            total_text = float(total_locked if total_locked is not None else 0.0)
        except Exception:
            total_text = 0.0
        yield _sse(
            {
                "type": "log",
                "timestamp": _ts(),
                "message": (
                    f"Found {pos_text} existing positions, {total_text:.4f} BTC locked total"
                ),
            }
        )
        await asyncio.sleep(0)

        w3 = await asyncio.to_thread(vebtc._w3)
        latest_block = await asyncio.to_thread(w3.eth.get_block, "latest")
        owner = snapshot.get("operator_address") or "not set"
        owner_label = "operator" if snapshot.get("is_operator", True) else "wallet"
        yield _sse(
            {
                "type": "log",
                "timestamp": _ts(),
                "message": (
                    f"Connected to Mezo testnet, block {latest_block['number']} "
                    f"({owner_label} {owner})"
                ),
            }
        )
        await asyncio.sleep(0)

        yield _sse(
            {
                "type": "log",
                "timestamp": _ts(),
                "message": "Considering action options...",
            }
        )
        await asyncio.sleep(0)

        decision_pack = select_actions_with_decisions(
            parsed, req.amount_btc, snapshot, req.amount_mezo
        )
        decisions = decision_pack["decisions"]
        for d in decisions:
            options = d["options"]
            chosen = d["chosen"]
            rationale_d = d["rationale"]
            yield _sse(
                {
                    "type": "decision_options",
                    "step": d["step"],
                    "options": options,
                }
            )
            await asyncio.sleep(0)
            # Log every option, not just the first two — the agent regularly picks
            # option C or D, and a two-line log makes the choice look unexplained.
            for idx, option in enumerate(options):
                letter = chr(ord("A") + idx) if idx < 26 else str(idx + 1)
                yield _sse(
                    {
                        "type": "log",
                        "timestamp": _ts(),
                        "message": (
                            f"Option {letter}: {option['label']} "
                            f"(score {option['score']:.2f})"
                        ),
                    }
                )
                await asyncio.sleep(0)
            await asyncio.sleep(0.4)
            yield _sse(
                {
                    "type": "decision_made",
                    "step": d["step"],
                    "chosen_id": chosen["id"],
                    "rationale": rationale_d,
                    "scores": {o["id"]: o["score"] for o in options},
                }
            )
            await asyncio.sleep(0)
            yield _sse(
                {
                    "type": "log",
                    "timestamp": _ts(),
                    "message": f"Decision: {chosen['label']} ({rationale_d})",
                }
            )
            await asyncio.sleep(0)

        yield _sse(
            {
                "type": "log",
                "timestamp": _ts(),
                "message": f"Selecting actions for {parsed.profile} profile...",
            }
        )
        await asyncio.sleep(0)

        actions = decision_pack["actions"]
        yield _sse(
            {
                "type": "log",
                "timestamp": _ts(),
                "message": f"Plan: {len(actions)} actions to execute",
            }
        )
        await asyncio.sleep(0)

        for action in actions:
            atype = action["type"]
            rationale = action.get("rationale", "")

            yield _sse(
                {
                    "type": "action_start",
                    "action": atype,
                    "rationale": rationale,
                }
            )
            await asyncio.sleep(0)

            yield _sse(
                {
                    "type": "log",
                    "timestamp": _ts(),
                    "message": f"Executing {atype}...",
                }
            )
            await asyncio.sleep(0)

            try:
                if atype == "lock_btc":
                    p = action["params"]
                    details = vebtc.lock_btc(
                        amount_btc=p["amount_btc"],
                        duration_days=p["duration_days"],
                    )
                elif atype == "extend_unlock":
                    p = action["params"]
                    try:
                        details = vebtc.extend_unlock(
                            p["token_id"],
                            p["new_unlock_time"],
                        )
                    except Exception:
                        yield _sse(
                            {
                                "type": "log",
                                "timestamp": _ts(),
                                "message": "Extend not supported on mock; falling back to lock_new",
                            }
                        )
                        await asyncio.sleep(0)
                        fallback = select_actions(parsed, req.amount_btc)[0]
                        fp = fallback["params"]
                        details = vebtc.lock_btc(
                            amount_btc=fp["amount_btc"],
                            duration_days=fp["duration_days"],
                        )
                elif atype == "lock_mezo":
                    p = action["params"]
                    details = vemezo.lock_mezo(
                        amount_mezo=p["amount_mezo"],
                        duration_days=p["duration_days"],
                    )
                    last_mezo_token_id = details.get("token_id")
                elif atype == "set_allowed_manager_mezo":
                    p = action["params"]
                    details = vemezo.set_allowed_manager_mezo(p["manager_address"])
                elif atype == "extend_unlock_mezo":
                    p = action["params"]
                    try:
                        details = vemezo.extend_unlock_mezo(
                            p["token_id"],
                            p["new_unlock_time"],
                        )
                    except Exception:
                        yield _sse(
                            {
                                "type": "log",
                                "timestamp": _ts(),
                                "message": "Extend not supported on mock; falling back to lock_mezo",
                            }
                        )
                        await asyncio.sleep(0)
                        details = vemezo.lock_mezo(
                            amount_mezo=DEFAULT_MEZO_LOCK, duration_days=365
                        )
                    last_mezo_token_id = details.get("token_id", p.get("token_id"))
                elif atype == "vote_gauge":
                    p = dict(action["params"])
                    if p.get("token_id") == "__POST_LOCK_MEZO__":
                        if last_mezo_token_id is None:
                            yield _sse(
                                {
                                    "type": "log",
                                    "timestamp": _ts(),
                                    "message": "No veMEZO position available to vote; skipping",
                                }
                            )
                            await asyncio.sleep(0)
                            continue
                        p["token_id"] = last_mezo_token_id
                    yield _sse(
                        {
                            "type": "log",
                            "timestamp": _ts(),
                            "message": f"Casting vote with veMEZO #{p['token_id']}...",
                        }
                    )
                    await asyncio.sleep(0)
                    choice = await asyncio.to_thread(voter.select_gauge, req.user_address)
                    target = choice["gauge"]
                    if not target:
                        raise RuntimeError(f"no gauge to vote for: {choice['reason']}")
                    yield _sse(
                        {
                            "type": "log",
                            "timestamp": _ts(),
                            "message": (
                                f"Chose gauge {voter.gauge_label(target)}: {choice['reason']}"
                            ),
                        }
                    )
                    await asyncio.sleep(0)
                    details = await asyncio.to_thread(
                        voter.vote_and_poke, int(p["token_id"]), target, int(p["weight"])
                    )
                    details["gauge_name"] = voter.gauge_label(target)
                    details["gauge_reason"] = choice["reason"]
                    details["token_id"] = int(p["token_id"])
                    details["weight"] = int(p["weight"])
                    yield _sse(
                        {
                            "type": "vote_cast",
                            "token_id": details["token_id"],
                            "weight": details["weight"],
                            "tx_hash": details["tx_hash"],
                            "explorer_url": _explorer_tx_url(details["tx_hash"]),
                            "gauge_name": details["gauge_name"],
                            "poke_tx_hash": details.get("poke_tx_hash"),
                            "poke_error": details.get("poke_error"),
                        }
                    )
                    await asyncio.sleep(0)
                elif atype == "set_allowed_manager":
                    p = action["params"]
                    details = vebtc.set_allowed_manager(p["manager_address"])
                else:
                    continue

                block_number = details.get("block_number")
                yield _sse(
                    {
                        "type": "log",
                        "timestamp": _ts(),
                        "message": f"Tx confirmed in block {block_number}",
                    }
                )
                await asyncio.sleep(0)

                tx_hash = details["tx_hash"]
                explorer_url = _explorer_tx_url(tx_hash)
                rationale_out = rationale
                try:
                    ctx = build_action_context(action, parsed.model_dump(), snapshot)
                    ctx["tx_hash"] = tx_hash
                    ctx["execution"] = {"block_number": block_number}
                    enriched = generate_rationale_llm(action, parsed, ctx)
                    if enriched:
                        rationale_out = enriched
                except Exception:
                    pass
                yield _sse(
                    {
                        "type": "action_result",
                        "action": atype,
                        "success": True,
                        "tx_hash": tx_hash,
                        "explorer_url": explorer_url,
                        "rationale": rationale_out,
                    }
                )
                await asyncio.sleep(0)
            except Exception as e:
                err = str(e)
                yield _sse(
                    {
                        "type": "log",
                        "timestamp": _ts(),
                        "message": f"Action failed: {err}",
                    }
                )
                await asyncio.sleep(0)
                rationale_out = rationale
                try:
                    ctx = build_action_context(action, parsed.model_dump(), snapshot)
                    ctx["execution"] = {"tx_hash": None, "block_number": None, "error": err}
                    enriched = generate_rationale_llm(action, parsed, ctx)
                    if enriched:
                        rationale_out = enriched
                except Exception:
                    pass
                yield _sse(
                    {
                        "type": "action_result",
                        "action": atype,
                        "success": False,
                        "error": err,
                        "rationale": rationale_out,
                    }
                )
                await asyncio.sleep(0)

        # Never let a summary failure swallow the terminal `done` event — the UI
        # stays stuck on "streaming" if the stream ends without it.
        try:
            explanation = explain_plan(actions, parsed)
        except Exception as e:
            print(f"explain_plan failed: {e}")
            explanation = (
                f"Plan complete for your {parsed.profile.replace('_', ' ')} intent. "
                f"{len(actions)} action(s) executed. See the action log above for details."
            )
        yield _sse({"type": "explanation", "text": explanation})
        await asyncio.sleep(0)
        yield _sse({"type": "done"})

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
