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

- **There are two execution paths, and they differ in who owns the result.** The v0.1
  path (`/agent/execute_stream`) signs everything with `AGENT_OPERATOR_PRIVATE_KEY`, so
  positions belong to the shared operator wallet; it still runs the deployed demo. The
  v0.2 path (`/agent/plan`) only *plans* — the user's wallet signs and owns the veNFT,
  and the agent votes as a delegated manager. The UI toggle in `intent-picker.tsx`
  picks between them. Adding a feature usually means touching both.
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
gauge integration, per the Stack table). **User-owned execution is built end to end;
cross-chain onboarding and real gauge integration are not started.** The shape:

- `POST /agent/plan` decides what to do and returns **unsigned** calldata for the
  user's wallet to sign. It touches no keys and sends nothing on-chain.
- The user's wallet owns the veNFT. **Authorisation is ERC721 `approve` of a
  RESTRICTED EXECUTOR CONTRACT — never of the agent's key.** The escrow uses one
  `isApprovedOrOwner` check for *everything*, so an approved address can also
  `transferFrom` the lock away and `withdraw` it once expired. Verified by simulation
  on Matsnet: an address approved on veMEZO #798 could `transferFrom` it to an
  arbitrary address and call `lockPermanent`. `transactions.build_approve_nft` now
  refuses any target without contract code, and `/agent/plan_boost` returns **no
  approval at all** when `AGENT_EXECUTOR_ADDRESS` is unset — the user votes for
  themselves via `/agent/plan_vote`, which needs no authorisation.
- `setAllowedManager` was never a delegation path. `0xee3675d4` is `NotGovernor()`,
  and the setter only controls who may call `createManagedLockFor` (pooled managed
  veNFTs). It succeeds only for `IBaseVoter(ve.voter()).governor()`. On Matsnet
  `team`, `allowedManager` and `governor` are all the same address, which is what made
  it look like a team check; on mainnet `allowedManager` is unset (`0x0`).
- **The approve cannot be in the initial plan**: it needs the token id, which only the
  lock receipt reveals. It comes from `POST /agent/plan_boost` afterwards, on both
  networks.
- `services/transactions.py` builds those payloads. It must never see a private key.
- `services/locks.py` holds the duration maths for both assets, shared by the planner
  and the executor. **If those two ever compute differently, the UI promises a duration
  the chain won't honour** — that's why it's one module.
- Reads are address-scoped via `services/accounts.py`. The `operator_*` snapshot keys
  are historical names kept for wire compatibility; they hold whichever owner was read,
  and `is_operator` says which.

- `POST /agent/execute_delegated` is the other half of the flow: after the user has
  signed the lock and the authorisation, the agent casts the gauge vote with its own
  key. **It checks `ownerOf` before voting** — without that check any caller could
  make the operator spend gas voting with a stranger's position. On mainnet it also
  checks ERC721 approval.

The full user-owned run is: approve token → `createLock` (BTC then MEZO) → on mainnet
`createBoostGauge` if the veBTC gauge is still zero → ERC721 `approve(agent,
veMezoTokenId)` on both networks → agent `vote` → `pokeBoost(veBtcTokenId)` →
`poke(veBtcTokenId)` on the legacy veBTC voter if that position already has votes.
`web/src/components/agent-plan.tsx` drives it, signing one transaction at a time and
stopping the queue on the first failure, since every later step depends on an earlier
one.

The v0.1 operator-signed path (`/agent/execute_stream`) is untouched and still runs the
deployed demo.

## Accounts and sign-in

Mezoir is multi-tenant now: every user signs in, sees their own dashboard, and exists
as an account. Before this the app had exactly one identity — the shared operator
wallet — and served its positions to whoever loaded the page.

Sign-in is a wallet signature, not a password (`services/auth.py`). The agent issues a
single-use challenge; the wallet signs it; the agent returns a JWT. The challenge pins
the nonce, an expiry, the address and the chain id, so a signature cannot be replayed,
reused for another wallet, or accepted from another site or network.

**A verified token beats any address in a request body.** The body is a claim the
caller typed; the token is proof. Signed in, `/agent/dashboard` ignores `?address=`
entirely. `REQUIRE_AUTH` (default off) closes the body-address fallback — turn it on
once the frontend's sign-in has shipped everywhere.

- **`AUTH_SECRET` has no default on purpose.** A shipped constant lets anyone mint a
  session for any address. Unset means a random per-process secret: development works,
  and sessions simply do not survive a restart.
- A missing `Authorization` header is anonymous; a header that is present and invalid
  is a 401. Do not collapse those two — treating an expired token as anonymous served
  the operator's positions to a user whose session had lapsed.
- Disabled accounts are checked on **every** request, not only at sign-in, or a ban
  waits out a week-long token.
- Addresses are stored lowercase. Checksum casing is presentational, and storing it as
  given lets one wallet hold two accounts.
- **Challenges are stored in `auth_challenges` via `DATABASE_URL`,** so sign-in works
  across replicas as long as every worker shares the same database. Postgres on Render
  is the production path; SQLite is fine for single-process dev.
- Accounts live behind `DATABASE_URL`, defaulting to SQLite. On a container with an
  ephemeral filesystem that loses every account on redeploy — use Postgres in
  production.

`users.stats()` is the first real usage data the product has, including repeat visits.
Every figure before this came from one operator wallet.

## Network selection (testnet / mainnet)

`MEZO_NETWORK` picks the network for the agent, `VITE_MEZO_NETWORK` for the web app.
Both default to `testnet`, so nothing changes for existing deployments. Chain id, RPC
and explorer host all come from `services/network.py` (`lib/network.ts` on the web
side) — they used to be hardcoded in three services and four components.

**Mainnet values are not defaulted, and that is deliberate.** `MEZO_MAINNET_CHAIN_ID`,
`_RPC_URL` and `_EXPLORER_URL` must be set explicitly or startup fails with a message
naming what is missing. A guessed chain id is the worst failure mode available here:
the wallet signs something invalid, or valid on a chain the user never intended.

The two networks must agree. If the agent is on mainnet and the UI on testnet, the
plan comes back with a mainnet `chainId` and the wallet is asked to sign for a chain
it is not connected to.

**On mainnet the v0.1 operator-signed endpoints (`/agent/lock_btc`, `/agent/lock_mezo`,
`/agent/execute`, `/agent/execute_stream`) return 403** unless
`ALLOW_OPERATOR_SIGNING_ON_MAINNET=true`. They spend from one shared key, so on mainnet
an open endpoint is an open wallet — `/agent/execute_stream` takes the amount straight
off the query string. `/agent/plan` and `/agent/execute_delegated` stay open: the first
holds no keys, and the second only votes with positions the caller already owns.

## Mainnet readiness

Done: network config, the mainnet gate, user-owned execution (code), address-scoped
reads, BoostVoter alignment, ~309 offline tests, CI. **A real testnet gauge vote has
landed** (veMEZO #798, vote+poke `status=1`, chain-verified). Production agent is on
Render on **testnet** with Goldsky **0.0.3** (votes indexable). Mainnet subgraph
**mezoir/0.1.0-mainnet** is deployed on Goldsky (`network: mezo`) but not wired into
production until the env flip.

Still blocking for mainnet go-live:

0. **The operator wallet holds 0 BTC on mainnet** (checked 21 Oct, chain 31612). No
   mainnet transaction is possible until it is funded — this gates items 1 and 4.
1. **No mainnet vote broadcast yet.** Testnet: Voter `0x21d7…` vote + `poke(veMezo)`.
   Mainnet: BoostVoter `0x2Ba614a598…` (`ve()` → veMEZO); `boostableTokenIdToGauge`;
   `createBoostGauge` when zero; after vote `pokeBoost` then legacy `poke` on
   `0x3A4a6919…` if the veBTC position already has votes.
2. ~~My-wallet mined E2E on testnet~~ — **lock half done**: a real wallet signed
   approve + `createLock` and owns veBTC #1703. That run is what exposed the
   `setAllowedManager` revert, now fixed. Remaining: re-run the full flow through the
   corrected approve step and the agent vote.
3. **Flip Render + Vercel together** — `docs/env.mainnet.*.example` (BoostVoter, factory,
   legacy voter, mainnet subgraph URL). Never flip one side alone.
4. **One mainnet smoke** — smallest BTC + MEZO; vote → pokeBoost → poke.
5. **Durable AUTH_SECRET + Postgres** on Render (optional but needed before treating
   accounts as production).

Status write-up for Mezo: `docs/MEZO_STATUS_OCT2026.md`.

## Known gaps

- ~~Transaction receipts are never checked for revert.~~ **Fixed.** `w3_poa.wait_for_success`
  requires `status == 1` and raises `TransactionReverted` otherwise; a test asserts no
  service calls `wait_for_transaction_receipt` directly. This had hidden four months of
  reverted gauge votes reported as successes with explorer links.
- **`MockGauge.vote()` reverts with empty data** even though the operator owns the token
  and the weight is non-zero, so it is not one of the contract's own `require`s. The
  deployed bytecode is 2230 bytes and `gaugeName()` reverts, so the deployed contract
  does not match `contracts/src/MockGauge.sol` — do not assume the repo source is what
  is live at `GAUGE_ADDRESS`.
- **`MEZO_TESTNET_RPC_URL` is the public `rpc.test.mezo.org`,** not the Validation Cloud
  endpoint the README claims as a sponsor integration.

- **`increaseUnlockTime` is in neither ABI** (`app/abis/vebtc.json`, `vemezo.json`), so
  no extend is executable. Option generation is gated on `supports_extend()` — before
  re-enabling it, confirm the deployed contract's real signature: canonical veNFT takes
  a *duration*, while `extend_unlock()` currently passes an absolute unlock time.
- Single shared operator wallet on the v0.1 path — also a concurrency hazard: two
  simultaneous runs build txs from the same `get_transaction_count` and collide on
  nonce. The v0.2 plan path sidesteps this entirely.
- MEZO lock amount is hardcoded to `0.001` in `strategy.py`; the UI only collects a BTC
  amount.
- Cross-chain onboarding is unstarted (v0.2 scope). MockGauge is retired — see the
  Voter notes above.
- `/agent/execute_delegated` spends operator gas on request. Ownership is checked and a
  per-address cooldown throttles repeats, but the cooldown is in-process — it resets on
  restart and isn't shared across replicas. The real fix is for the vote to be paid for
  by whoever asked for it.
- The delegated vote prefers the `tokenId` the frontend reads from the lock receipt's
  `Deposit` log, and falls back to "newest veMEZO position" when that log can't be
  parsed. The fallback is still wrong under concurrent runs for one wallet.
- `contracts/tools/foundry/*.exe` and `foundry.zip` (~260 MB) are committed, plus
  `mezo_video.mp4` twice. This is most of the 202 MB `.git`.
