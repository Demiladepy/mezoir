# Mezoir · Status report for the Mezo team

**As of 5 Oct 2026.** Production app is still on **testnet**; mainnet contracts and subgraph are ready to flip. This updates the 1–2 Oct draft after subgraph deploy/repoint and BoostVoter wiring.

| | |
|---|---|
| Period | 2 Sep – 5 Oct 2026 |
| Offline tests | ~309, full suite green |
| First vote (testnet) | [`0xf40b2964…`](https://explorer.test.mezo.org/tx/0xf40b2964e1840cb920ec79171a3047403a80184f4a2e26480f7d27374d887114) |
| First poke (testnet) | [`0x0ed07821…`](https://explorer.test.mezo.org/tx/0x0ed07821078838af3a1948b2655f0408b35e146bf0a7aca7ef3baa675676e1f4) |
| Mainnet chain | 31612 (`0x7b7c`) |
| Live agent | https://mezoir-1.onrender.com — `MEZO_NETWORK=testnet` |
| Repo tip (local) | `73bdd05` (push if still ahead of origin) |

---

## 1 · The headline

### Blockers from September — current state

| September blocker | Now | Evidence |
|---|---|---|
| Real gauge / Voter address | **Resolved** | BoostVoter `0x2Ba614a598Cffa5a19d683cDCA97bac3a49313d1`; `ve()` → mainnet veMEZO |
| Mainnet chain id, RPC, explorer | **Resolved** | chain 31612; `https://mezo-mainnet.boar.network`; explorer.mezo.org |
| veBTC / veMEZO mainnet proxies | **Resolved** | `0x7D807e9C…5914` / `0xb90fdAd3…0122`, bytecode present on 31612 |
| Goldsky subgraph (testnet votes) | **Resolved (3–5 Oct)** | Render points at **mezoir/0.0.3**; `/agent/ready/subgraph` ready; votes indexable |
| Goldsky subgraph (mainnet) | **Deployed** | **mezoir/0.1.0-mainnet** on Goldsky (`network: mezo`), synced; not yet wired into production (still testnet) |
| Never exercised on a real chain | **Partially resolved** | Operator path: veMEZO #798 vote+poke `status=1` on Matsnet, chain-verified. **My-wallet user-signed E2E still outstanding** |

### Found while preparing the earlier draft — still true

Flipping to mainnet with unscoped Matsnet `VEBTC_PROXY_ADDRESS` / `VEMEZO_PROXY_ADDRESS` would have targeted addresses with **0 bytes of code** on 31612 while `/agent/ready` looked fine. Fixed: cross-network overrides are refused; readiness checks bytecode on the active chain.

### Protocol answers from Mezo (wired in product)

- Mainnet vote surface is **BoostVoter**, not legacy VeBTCVoter (`0x3A4a6919…` is poke-after-pokeBoost only).
- Gauge mapping: `boostableTokenIdToGauge(veBtcTokenId)`; create with `createBoostGauge(factory, tokenId, [], [])`.
- After vote: `pokeBoost(veBtcTokenId)` then `poke(veBtcTokenId)` on the legacy veBTC voter if that position already has votes.
- Agent auth on mainnet: ERC-721 `approve` / `setApprovalForAll` (approval can transfer). `setAllowedManager` is governor-only there.

---

## 2 · The month (condensed)

| Window | What shipped |
|---|---|
| 2–5 Sep | Network config flip; operator signing gated on mainnet; real Voter + poke; receipt verification; wallet sign-in / accounts |
| 6–10 Sep | Mainnet contracts + audit tooling; subgraph Voter indexing + health; delegated vote hardening; Mezo team test guide |
| 11–25 Sep | Commit gap — primary reason mid-September target slipped |
| 26 Sep – 5 Oct | BoostVoter / pokeBoost / ERC-721 approve path; stale-address guard; cold-start UX; usage funnel; **0.0.3 live**; **0.1.0-mainnet deployed** |

---

## 3 · Hosting

Render free tier still **sleeps** after ~15 minutes idle (~70s cold start). UI copy now says “Waking…” for the first ~90s instead of a hard outage. Paid instance or an external pinger remains an operator choice (~$7/mo).

Vercel frontend remains fast once the agent is awake.

---

## 4 · First vote that worked (testnet)

```
vote  0xf40b2964e1840cb920ec79171a3047403a80184f4a2e26480f7d27374d887114
poke  0x0ed07821078838af3a1948b2655f0408b35e146bf0a7aca7ef3baa675676e1f4
veMEZO #798 — votes / usedWeights non-zero after months at zero (chain read, not agent return)
```

**Proves:** selection → auth → broadcast → receipt check → poke on Matsnet.  
**Does not prove:** mainnet BoostVoter path (different auth + pokeBoost), or the full **My wallet** user-signed plan queue.

**Subgraph note (historical):** On 1 Oct the live URL was still **0.0.2** (vote-blind). That was an account/config lag, not a bad repo manifest. **0.0.3 is live on Render now**; obsolete 0.0.2 was deleted after repoint.

---

## 5 · To launch (honest remaining)

### Ours / operator (days)

1. **My-wallet mined E2E on testnet** — Sign in → My wallet → MEZO-heavy → sign locks + `setAllowedManager` → delegated vote+poke → explorer. Operator vote ≠ this path.
2. **Flip Render + Vercel together** — copy [`env.mainnet.agent.example`](./env.mainnet.agent.example) + [`env.mainnet.web.example`](./env.mainnet.web.example). Keep `ALLOW_OPERATOR_SIGNING_ON_MAINNET=false`. Production must show `network=mainnet`, chain 31612, subgraph `0.1.0-mainnet`.
3. **Smallest mainnet smoke** — vote → pokeBoost → poke on explorer.
4. **Render secrets** — durable `AUTH_SECRET` + Postgres `DATABASE_URL` (SQLite on ephemeral disk loses accounts).
5. **Operator gas on mainnet** — fund the agent key for delegated vote gas only.

### Optional asks for Mezo (not blockers)

- Matchbox / incentive APIs for yield-aware gauge choice (structural self-boost works via `boostableTokenIdToGauge`).
- Expected `createBoostGauge` gas / failure modes on mainnet.
- **Prize / grant timing** — please confirm whether hackathon payout is independent of mainnet go-live or gated on a milestone. We are shipping either way; we need a clear answer for planning.

### Schedule

Mainnet smoke is **days of ops**, not weeks of product work, once My-wallet E2E hashes exist. Mid-October remains achievable if flip + smoke land in the same week as E2E.

---

## 6 · Corrections (on the record)

1. The Voter was discoverable on-chain; waiting on Mezo for the address was not required.
2. Hackathon-era “successful” votes had reverted; receipt verification fixed that class of silent success.
3. README Validation Cloud claim does not match current `MEZO_TESTNET_RPC_URL` (public Matsnet RPC).

---

## Appendix A — Mainnet subgraph URL (ready; not yet production)

```
https://api.goldsky.com/api/public/project_cmp2yui5905ct01we90crcu19/subgraphs/mezoir/0.1.0-mainnet/gn
```

Goldsky network slug for mainnet is **`mezo`** (testnet is `mezo-testnet`).

## Appendix B — Launch evidence (fill after ops)

| Step | Status | Evidence |
|---|---|---|
| My-wallet locks | pending | tx hashes |
| My-wallet vote + poke | pending | tx hashes |
| `audit.py --user` | pending | AUDIT PASSED |
| Render+Vercel mainnet flip | pending | `/agent/ready` JSON |
| Mainnet smoke vote / pokeBoost / poke | pending | explorer links |

Figures from Mezo Matsnet, Mezo mainnet (31612), Goldsky, and this repository. Nothing projected except the labelled schedule.
