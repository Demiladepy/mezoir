# Mezoir

Intent-based agent for Mezo's ve-economy. User states a goal → agent reads chain state →
scores options → executes on Mezo testnet (Matsnet) → explains why.

Won 1st place, MEZO track, Mezo Hackathon 2026. Now being built out as a product.

## Layout

| Path | What | Run |
|---|---|---|
| `agent/` | FastAPI + web3.py service — **the only thing that signs transactions** | `uvicorn app.main:app --port 8001` |
| `web/` | Vite + React frontend (Vercel) | `npm run dev` → :5173 |
| `contracts/` | Foundry. `MockGauge` is live; `MockVeBTC`/`MockVeMEZO` are local-dev parity only | `./tools/foundry/forge.exe build` |
| `mezoir-subgraph/` | Goldsky subgraph (Deposit + Voted events) | Goldsky CLI |

## Architecture facts that aren't obvious from the code

- **The agent service is the source of truth.** The frontend never builds or signs a tx;
  it calls the agent, which signs with `AGENT_OPERATOR_PRIVATE_KEY`. The connected
  browser wallet is currently **display-only** — the user's address is never sent to the
  agent, and every user's actions execute from the one shared operator wallet. Moving to
  user-owned execution is the v0.2 roadmap item, and it touches nearly every layer.
- **`web/` is Vite + React, not Next.js.** The stray `.next/`, `next.svg`, and
  `vercel.svg` are leftovers from a migration. Client env vars are `VITE_*` on
  `import.meta.env` (see `web/AGENTS.md`).
- **veBTC and veMEZO have very different lock ceilings**: veBTC caps at 4 weeks
  (28 days); veMEZO goes to 4 years. `PROFILE_PARAMS` in `agent/app/services/strategy.py`
  encodes this — `btc_days` never exceeds 28, `mezo_days` goes up to 1460.
- **Locks snap to week boundaries** (Thursday 00:00 UTC, from the Unix epoch) before the
  duration is clamped. Requested days and effective days differ; don't "fix" this.
- **Enumerate positions with `ownerToNFTokenIdList(owner, i)`, not
  `tokenOfOwnerByIndex`** — the latter reverts on the canonical contracts. A `0` return
  is the past-the-end sentinel.
- **Dashboard reads Goldsky first, falls back to RPC.** `/agent/dashboard` returns the
  same shape either way; the RPC path costs ~10 `eth_call`s.
- Chain reads are wrapped so per-field failures become `None` rather than raising. Keep
  that — a partially-readable snapshot is more useful than a 500.

## The SSE contract

`GET /agent/execute_stream` is the main surface. Event types:
`log` · `parsed_intent` · `chain_snapshot` · `decision_options` · `decision_made` ·
`action_start` · `action_result` · `vote_cast` · `explanation` · `done`

The frontend (`web/src/components/intent-picker.tsx`) switches on `type`. **Adding a
field is safe; renaming or removing one breaks the UI silently** — the handler ignores
unknown types and leaves the panel half-rendered.

`done` must always be emitted. If the stream ends without it the UI hangs on
"streaming" with no error. Anything after the action loop belongs in a `try`.

## Conventions

- Blocking web3 calls inside the SSE generator go through `asyncio.to_thread` — the
  generator is async and a bare `.call()` stalls the whole event loop.
- LLM calls are always optional. `llm.is_available()` gates every one, and each has a
  deterministic non-LLM fallback. Never make a code path require `ANTHROPIC_API_KEY`.
- LLM copy is user-facing: give word limits in the system prompt *and* enough
  `max_tokens` headroom, or answers truncate mid-sentence in the UI.
- Model is configurable via `LLM_MODEL`; default lives in `agent/app/services/llm.py`.
- `.env` files are gitignored and must stay that way — `AGENT_OPERATOR_PRIVATE_KEY`
  is a real key with testnet funds.

## Tests

```bash
cd agent && python -m pytest
```

`pytest.ini` disables globally-installed LLM-tracing plugins (`opik` pulls nltk →
sklearn and crashes on import in some envs); it has nothing to do with this project.

**`tests/conftest.py` sets every secret to an explicit empty string — never change
those to `pop()`.** The services call `load_dotenv()` at import time, and `load_dotenv`
fills in vars that are *absent*, so deleting one hands the real `.env` value straight
back. When that regressed, the suite silently made billed Anthropic calls and ran in
48s instead of 2s, with nothing failing. `tests/test_env_isolation.py` guards it.

The whole suite runs offline: no chain, no subgraph, no LLM.

## v0.2 — user-owned execution

Roadmap v0.2 is "cross-chain onboarding, user-owned operator keys" (plus real Mezo
gauge integration, per the Stack table). The shape being built:

- `POST /agent/plan` decides what to do and returns **unsigned** calldata for the
  user's wallet to sign. It touches no keys and sends nothing on-chain.
- The user's wallet owns the veNFT; the agent is authorised via `setAllowedManager` so
  it can vote and rebalance without ever having custody.
- `services/transactions.py` builds those payloads. It must never see a private key.
- `services/locks.py` holds the duration maths for both assets, shared by the planner
  and the executor. **If those two ever compute differently, the UI promises a duration
  the chain won't honour** — that's why it's one module.
- Reads are address-scoped via `services/accounts.py`. The `operator_*` snapshot keys
  are historical names kept for wire compatibility; they hold whichever owner was read,
  and `is_operator` says which.

The v0.1 operator-signed path (`/agent/execute_stream`) is untouched and still runs the
deployed demo.

## Known gaps

- **`increaseUnlockTime` is in neither ABI** (`app/abis/vebtc.json`, `vemezo.json`), so
  no extend is executable. Option generation is gated on `supports_extend()` — before
  re-enabling it, confirm the deployed contract's real signature: canonical veNFT takes
  a *duration*, while `extend_unlock()` currently passes an absolute unlock time.
- Single shared operator wallet on the v0.1 path — also a concurrency hazard: two
  simultaneous runs build txs from the same `get_transaction_count` and collide on
  nonce. The v0.2 plan path sidesteps this entirely.
- MEZO lock amount is hardcoded to `0.001` in `strategy.py`; the UI only collects a BTC
  amount.
- Frontend still calls `/agent/execute_stream`; wiring it to `/agent/plan` + wagmi
  signing is the next step.
- `contracts/tools/foundry/*.exe` and `foundry.zip` (~260 MB) are committed, plus
  `mezo_video.mp4` twice. This is most of the 202 MB `.git`.
