# Mainnet readiness checklist

Last checked: 2026-10-03. Repo at `origin/main` (clean). Live agent: https://mezoir-1.onrender.com

## Done in software

- [x] **Mainnet Voter resolved** — BoostVoter `0x2Ba614a598…` (`ve()` → veMEZO); legacy VeBTCVoter kept for poke after pokeBoost.
- [x] **Mainnet subgraph template** — `subgraph.mainnet.yaml` + `npm run deploy:mainnet` in `mezoir-subgraph/`.
- [x] **Network-aware contract defaults** — `app/services/contracts.py`; stale testnet env overrides blocked on mainnet.
- [x] **Production audit** — `python scripts/audit.py --base https://mezoir-1.onrender.com` (+ `--verify-mainnet`, `--user`, `--require-gauge`).
- [x] **Mezo team test guide** — `docs/MEZO_TEAM_TEST.md` + `docs/env.mainnet.*.example`.
- [x] **Offline tests** — full pytest suite green (~309+).
- [x] **MEZO lock amount** — UI collects MEZO; `/agent/plan` accepts `amount_mezo` (default 0.001).
- [x] **User-paid vote fallback** — `POST /agent/plan_vote` + “Sign vote yourself” when the operator cannot sponsor gas.
- [x] **Gauge discovery** — subgraph `VoteCast` seeds `discover_gauges` before RPC log scan.
- [x] **E2E preflight** — `python scripts/e2e_preflight.py --user 0xYourWallet` (plan + readiness; no signing).
- [x] **Flip readiness** — `python scripts/flip_readiness.py` verifies mainnet RPC and refuses to flip automatically.
- [x] **First on-chain gauge vote (testnet)** — veMEZO #798 → gauge `0xd243e778`; vote + poke both `status=1` (see commit `9df5d98`). Chain-verified, not receipt-trusted.
- [x] **Cold-start UX** — first ~90s of agent wake shows “Waking…” instead of a hard outage (commit `cce18ce`).
- [x] **Usage funnel** — `usage_events` + `/admin/stats` (admin key); distinct wallets per stage (commit `4162c4c`).
- [x] **Subgraph version gate** — `/agent/ready` and `/agent/ready/subgraph` both refuse vote-blind 0.0.2 (unified via `goldsky.is_subgraph_ready`).

## Still human / ops (cannot be done from this repo)

- [ ] **Point Render at subgraph 0.0.3** — Live URL is still **0.0.2** (no Voter). Deploy if needed: `cd mezoir-subgraph && goldsky subgraph deploy mezoir/0.0.3`, then set `GOLDSKY_SUBGRAPH_URL` to the 0.0.3 endpoint (RUNBOOK has the URL shape). Until then, dashboard votes stay empty even though chain has votes.
- [ ] **User-owned My-wallet E2E** — Sign in → My wallet → MEZO-heavy → sign locks (+ approve / setAllowedManager) → delegated vote+poke → explorer. Operator vote above does **not** replace this path.
- [ ] **Audit with your wallet** — `python scripts/audit.py --base https://mezoir-1.onrender.com --user 0xYourWallet --require-gauge --skip-tests`
- [ ] **Deploy mainnet subgraph** — `cd mezoir-subgraph && npm run deploy:mainnet`, then set mainnet `GOLDSKY_SUBGRAPH_URL` only when flipping.
- [ ] **Flip Render + Vercel together** — only after My-wallet testnet E2E. Copy `docs/env.mainnet.*.example`. Do not flip one side alone.
- [ ] **One mainnet smoke test** — smallest BTC + MEZO; BoostVoter path: vote → pokeBoost → poke.

## Out of early-October product scope

- Cross-chain onboarding (v0.2, not started).
- MEZO Gauges / MUSD pool voting (boost gauges only).
