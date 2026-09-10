# Mainnet readiness checklist

## Done in software

- [x] **Mainnet Voter resolved** — `contracts.MAINNET_VOTER`; verified via `GET /agent/ready/mainnet` and `scripts/resolve_mainnet_config.py`.
- [x] **Mainnet subgraph template** — `subgraph.mainnet.yaml` + `npm run deploy:mainnet` in `mezoir-subgraph/`.
- [x] **Network-aware contract defaults** — `app/services/contracts.py` for veBTC, veMEZO, and Voter when env unset.
- [x] **Production audit** — `python scripts/audit.py --base https://mezoir-1.onrender.com` (+ `--verify-mainnet`, `--user`, `--require-gauge`).
- [x] **Mezo team test guide** — `docs/MEZO_TEAM_TEST.md` + `docs/env.mainnet.*.example`.
- [x] **Offline tests** — full pytest suite green.
- [x] **MEZO lock amount** — UI collects MEZO; `/agent/plan` accepts `amount_mezo` (default 0.001).
- [x] **User-paid vote fallback** — `POST /agent/plan_vote` + “Sign vote yourself” when the operator cannot sponsor gas.
- [x] **Gauge discovery** — subgraph `VoteCast` seeds `discover_gauges` before RPC log scan.
- [x] **E2E preflight** — `python scripts/e2e_preflight.py --user 0xYourWallet` (plan + readiness; no signing).
- [x] **Flip readiness** — `python scripts/flip_readiness.py` verifies mainnet RPC and refuses to flip automatically.

## Still human / ops (cannot be done from this repo)

- [ ] **Testnet E2E (wallet)** — Sign in → My wallet → MEZO-heavy → sign all txs → vote+poke → explorer. Run preflight first, then sign in the UI.
- [ ] **Audit with your wallet** — `python scripts/audit.py --base https://mezoir-1.onrender.com --user 0xYourWallet --require-gauge --skip-tests`
- [ ] **Deploy mainnet subgraph** — `cd mezoir-subgraph && npm run deploy:mainnet` (needs Goldsky login), then set `GOLDSKY_SUBGRAPH_URL`.
- [ ] **Flip Render + Vercel together** — only after a mined testnet E2E. Copy `docs/env.mainnet.*.example`. Do not flip one side alone.
- [ ] **One mainnet smoke test** — smallest BTC + MEZO you are willing to lock, same My wallet flow.

## Out of Sep 15 scope

- Cross-chain onboarding (v0.2, not started).
- MEZO Gauges / MUSD pool voting (boost gauges only).
