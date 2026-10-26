"""
Unsigned transaction construction for user-owned execution (v0.2).

v0.1 signs everything with the operator key, so the user's veNFTs are owned by the
agent. Here the agent stays a planner: it decides *what* should happen and hands back
calldata that the user's own wallet signs, so the position is owned by the user from
the moment it is created.

The agent then becomes authorised to vote — on testnet via `setAllowedManager`, on
mainnet via ERC721 `approve` of the veMEZO NFT (`setAllowedManager` is governor-only
there and creates managed locks). Approval also allows transfers; the UI copy says so.

These payloads are EIP-1193 shaped: `to` / `data` / `value` / `chainId`, with no
`from`, `nonce`, or gas. The wallet fills those in. Never put a private key or a
signature anywhere near this module.
"""

from typing import Any, TypedDict

from web3 import Web3

from app.services import accounts, locks, vebtc, vemezo, voter

_ERC20_APPROVE_ABI = [
    {
        "inputs": [
            {"internalType": "address", "name": "spender", "type": "address"},
            {"internalType": "uint256", "name": "amount", "type": "uint256"},
        ],
        "name": "approve",
        "outputs": [{"internalType": "bool", "name": "", "type": "bool"}],
        "stateMutability": "nonpayable",
        "type": "function",
    }
]


class UnsignedTx(TypedDict):
    to: str
    data: str
    value: str
    chainId: int
    label: str
    description: str


def _encode(address: str, abi: list, fn: str, args: list) -> tuple[str, str]:
    contract = Web3().eth.contract(
        address=Web3.to_checksum_address(address), abi=abi
    )
    return (
        Web3.to_checksum_address(address),
        contract.encode_abi(abi_element_identifier=fn, args=args),
    )


def _tx(to: str, data: str, label: str, description: str) -> UnsignedTx:
    return UnsignedTx(
        to=to,
        data=data,
        value="0x0",
        chainId=vebtc.CHAIN_ID,
        label=label,
        description=description,
    )


def _approve(token: str, spender: str, amount_wei: int, symbol: str) -> UnsignedTx:
    to, data = _encode(token, _ERC20_APPROVE_ABI, "approve", [
        Web3.to_checksum_address(spender),
        int(amount_wei),
    ])
    return _tx(
        to,
        data,
        f"Approve {symbol}",
        f"Allow the ve{symbol} contract to pull {amount_wei / 1e18:.6f} {symbol}.",
    )


def build_lock_btc(amount_btc: float, duration_days: int, block_timestamp: int) -> list[UnsignedTx]:
    amount_wei = int(round(float(amount_btc) * 1e18))
    duration = locks.btc_lock_duration_seconds(block_timestamp, duration_days)
    to, data = _encode(
        vebtc.VEBTC_PROXY, vebtc.VEBTC_ABI, "createLock", [amount_wei, duration]
    )
    return [
        _approve(vebtc.BTC_TOKEN_ADDRESS, vebtc.VEBTC_PROXY, amount_wei, "BTC"),
        _tx(
            to,
            data,
            "Lock BTC",
            f"Lock {amount_btc:.6f} BTC into veBTC for "
            f"{locks.effective_days(duration):.0f} days. The veBTC NFT is minted to "
            f"your wallet.",
        ),
    ]


def build_lock_mezo(amount_mezo: float, duration_days: int, block_timestamp: int) -> list[UnsignedTx]:
    amount_wei = int(round(float(amount_mezo) * 1e18))
    duration = locks.mezo_lock_duration_seconds(block_timestamp, duration_days)
    to, data = _encode(
        vemezo.VEMEZO_PROXY, vemezo.VEMEZO_ABI, "createLock", [amount_wei, duration]
    )
    return [
        _approve(vemezo.MEZO_TOKEN_ADDRESS, vemezo.VEMEZO_PROXY, amount_wei, "MEZO"),
        _tx(
            to,
            data,
            "Lock MEZO",
            f"Lock {amount_mezo:.6f} MEZO into veMEZO for "
            f"{locks.effective_days(duration):.0f} days. The veMEZO NFT is minted to "
            f"your wallet.",
        ),
    ]


def build_extend_unlock(token_id: int, new_unlock_time: int, is_mezo: bool) -> list[UnsignedTx]:
    proxy = vemezo.VEMEZO_PROXY if is_mezo else vebtc.VEBTC_PROXY
    abi = vemezo.VEMEZO_ABI if is_mezo else vebtc.VEBTC_ABI
    symbol = "veMEZO" if is_mezo else "veBTC"
    to, data = _encode(
        proxy, abi, "increaseUnlockTime", [int(token_id), int(new_unlock_time)]
    )
    return [
        _tx(
            to,
            data,
            f"Extend {symbol} #{token_id}",
            f"Push the unlock time on your {symbol} position #{token_id} further out.",
        )
    ]


def build_set_allowed_manager(manager_address: str, is_mezo: bool) -> list[UnsignedTx]:
    proxy = vemezo.VEMEZO_PROXY if is_mezo else vebtc.VEBTC_PROXY
    abi = vemezo.VEMEZO_ABI if is_mezo else vebtc.VEBTC_ABI
    symbol = "veMEZO" if is_mezo else "veBTC"
    manager = Web3.to_checksum_address(manager_address)
    to, data = _encode(proxy, abi, "setAllowedManager", [manager])
    return [
        _tx(
            to,
            data,
            f"Delegate {symbol} to agent",
            f"Authorise {manager} to vote and rebalance your {symbol} positions. "
            f"It can never withdraw or transfer them.",
        )
    ]


class UnsafeApprovalTarget(ValueError):
    """Refusing to build an approve that would hand the position over."""


def build_approve_nft(
    spender: str, token_id: int, *, is_mezo: bool = True
) -> list[UnsignedTx]:
    """
    ERC721 approve, for a *restricted executor contract* only.

    The escrow uses one "approved or owner" check for everything, so an approved
    address can also transferFrom the lock away and withdraw it once expired --
    confirmed by simulation on Matsnet, where an approved address could move veMEZO
    #798 to an arbitrary address. Approving an EOA is therefore custody, whatever the
    UI says, and this refuses to build one.
    """
    target = Web3.to_checksum_address(spender)
    if not voter.is_contract(target):
        raise UnsafeApprovalTarget(
            f"refusing to approve {target}: it has no contract code, so the approval "
            "would also allow transferring and withdrawing the position. Approve a "
            "restricted executor contract (AGENT_EXECUTOR_ADDRESS) instead."
        )
    proxy = vemezo.VEMEZO_PROXY if is_mezo else vebtc.VEBTC_PROXY
    abi = vemezo.VEMEZO_ABI if is_mezo else vebtc.VEBTC_ABI
    symbol = "veMEZO" if is_mezo else "veBTC"
    operator = Web3.to_checksum_address(spender)
    to, data = _encode(proxy, abi, "approve", [operator, int(token_id)])
    return [
        _tx(
            to,
            data,
            f"Approve agent on {symbol} #{token_id}",
            f"Let {operator} vote with your {symbol} #{token_id}. This ERC721 "
            f"approval can also transfer that NFT; revoke it after the vote if you "
            f"want the agent limited to this run.",
        )
    ]


def build_create_boost_gauge(ve_btc_token_id: int) -> list[UnsignedTx]:
    """Create this veBTC position's boost gauge. Owner or approved operator signs."""
    if not voter.BOOST_FACTORY_ADDRESS:
        raise ValueError("MEZO_BOOST_FACTORY_ADDRESS is not configured")
    if not voter.VOTER_ADDRESS:
        raise ValueError("MEZO_VOTER_ADDRESS is not configured")
    factory = Web3.to_checksum_address(voter.BOOST_FACTORY_ADDRESS)
    to, data = _encode(
        voter.VOTER_ADDRESS,
        voter.VOTER_ABI,
        "createBoostGauge",
        [factory, int(ve_btc_token_id), [], []],
    )
    return [
        _tx(
            to,
            data,
            f"Create boost gauge for veBTC #{ve_btc_token_id}",
            f"Mint the per-position gauge for veBTC #{ve_btc_token_id} so veMEZO "
            f"votes can boost it. Fresh locks have no gauge until this runs.",
        )
    ]


def build_post_lock_boost(
    ve_btc_token_id: int,
    ve_mezo_token_id: int,
    manager_address: str,
) -> list[UnsignedTx]:
    """
    Mainnet txs after locks mine: createBoostGauge if missing, then NFT approve.

    Token ids are known only from lock receipts, so this is POST /agent/plan_boost,
    not the initial plan.
    """
    txs: list[UnsignedTx] = []
    mapped = voter.boost_gauge_for_vebtc(int(ve_btc_token_id))
    if mapped is None:
        txs.extend(build_create_boost_gauge(ve_btc_token_id))
    txs.extend(build_approve_nft(manager_address, ve_mezo_token_id, is_mezo=True))
    return txs


def build_vote_and_poke(
    token_id: int,
    gauge: str,
    weight_wei: int,
    *,
    ve_btc_token_id: int | None = None,
) -> list[UnsignedTx]:
    """
    Unsigned vote + poke so the user's wallet can pay gas.

    tokenId is known only after createLock mines, so this is built on demand
    (POST /agent/plan_vote), not as part of the initial plan.
    """
    if not voter.VOTER_ADDRESS:
        raise ValueError("MEZO_VOTER_ADDRESS is not configured")
    target = Web3.to_checksum_address(gauge)
    vote_to, vote_data = _encode(
        voter.VOTER_ADDRESS,
        voter.VOTER_ABI,
        "vote",
        [int(token_id), [target], [int(weight_wei)]],
    )
    txs = [
        _tx(
            vote_to,
            vote_data,
            "Vote on boost gauge",
            f"Direct veMEZO #{token_id} at {target[:6]}…{target[-4:]}. Your wallet pays gas.",
        ),
    ]
    if voter.uses_boost_flow() and ve_btc_token_id:
        boost_to, boost_data = _encode(
            voter.VOTER_ADDRESS,
            voter.VOTER_ABI,
            "pokeBoost",
            [int(ve_btc_token_id)],
        )
        txs.append(
            _tx(
                boost_to,
                boost_data,
                "PokeBoost (apply boost)",
                f"Apply the veMEZO boost to veBTC #{ve_btc_token_id}. Permissionless.",
            )
        )
        poke_to, poke_data = _encode(
            voter.VEBTC_VOTER_ADDRESS,
            voter.VOTER_ABI,
            "poke",
            [int(ve_btc_token_id)],
        )
        txs.append(
            _tx(
                poke_to,
                poke_data,
                "Poke veBTC (refresh votes)",
                f"Refresh existing votes on veBTC #{ve_btc_token_id} with the "
                f"updated voting power.",
            )
        )
        return txs

    poke_to, poke_data = _encode(
        voter.VOTER_ADDRESS, voter.VOTER_ABI, "poke", [int(token_id)]
    )
    txs.append(
        _tx(
            poke_to,
            poke_data,
            "Poke (apply boost)",
            f"Refresh boosted weight for veMEZO #{token_id} so the vote takes effect.",
        )
    )
    return txs


# Actions the agent performs itself, as the delegated manager — not user-signed.
# The user-pays fallback is built separately via build_vote_and_poke.
AGENT_SIGNED_ACTIONS = frozenset({"vote_gauge"})


def build_for_action(action: dict, block_timestamp: int) -> list[UnsignedTx]:
    """
    Translate one planner action into the transactions the user must sign.

    Returns [] for actions the agent executes itself under its delegation, and raises
    ValueError for an action type with no user-signed form — silently returning [] for
    an unknown type would drop a step out of the plan without anyone noticing.
    """
    if not vebtc.VEBTC_PROXY:
        raise ValueError("VEBTC_PROXY_ADDRESS is not configured")
    if not vemezo.VEMEZO_PROXY:
        raise ValueError("VEMEZO_PROXY_ADDRESS is not configured")

    atype = action.get("type")
    params: dict[str, Any] = action.get("params", {}) or {}

    if atype in AGENT_SIGNED_ACTIONS:
        return []

    if atype == "lock_btc":
        return build_lock_btc(
            params["amount_btc"], params["duration_days"], block_timestamp
        )
    if atype == "lock_mezo":
        return build_lock_mezo(
            params["amount_mezo"], params["duration_days"], block_timestamp
        )
    if atype == "extend_unlock":
        return build_extend_unlock(
            params["token_id"], params["new_unlock_time"], is_mezo=False
        )
    if atype == "extend_unlock_mezo":
        return build_extend_unlock(
            params["token_id"], params["new_unlock_time"], is_mezo=True
        )
    if atype == "set_allowed_manager":
        return build_set_allowed_manager(
            params.get("manager_address") or accounts.operator_address(), is_mezo=False
        )
    if atype == "set_allowed_manager_mezo":
        return build_set_allowed_manager(
            params.get("manager_address") or accounts.operator_address(), is_mezo=True
        )

    raise ValueError(f"no user-signed transaction form for action type: {atype!r}")


def build_plan(actions: list[dict], block_timestamp: int) -> list[dict]:
    """
    Full signing plan for a set of planner actions, in order.

    Each entry pairs the originating action with its transactions so the UI can show
    the rationale next to the wallet prompt.
    """
    plan: list[dict] = []
    for action in actions:
        txs = build_for_action(action, block_timestamp)
        plan.append(
            {
                "action": action.get("type"),
                "rationale": action.get("rationale", ""),
                "signer": "agent" if action.get("type") in AGENT_SIGNED_ACTIONS else "user",
                "transactions": txs,
            }
        )
    return plan
