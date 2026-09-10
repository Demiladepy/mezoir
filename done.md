# Mainnet readiness checklist

## Done (Mar 2026)

- [x] **Mainnet Voter resolved** — `0x3A4a6919F70e5b0aA32401747C471eCfe2322C1b` (VeBTCVoter; `ve()` → mainnet veBTC). See Mezo docs + `scripts/resolve_mainnet_config.py`.
- [x] **Mainnet subgraph template** — `subgraph.mainnet.yaml` with voter + start blocks (2234487 / 5184093 / 2234599).
- [x] **Network-aware voter default** — agent picks testnet vs mainnet Voter when `MEZO_VOTER_ADDRESS` unset.
- [x] **Production audit** — `python scripts/audit.py --base https://mezoir-1.onrender.com` → AUDIT PASSED (testnet).
- [x] **Mezo team test guide** — `docs/MEZO_TEAM_TEST.md` + mainnet env examples in `docs/env.mainnet.*.example`.
- [x] **Offline tests** — full pytest suite green.

## Must complete before mainnet flip

- [ ] **Testnet E2E (human)** — Sign in → My wallet → MEZO-heavy → sign all txs → agent vote+poke → explorer confirms. **No documented mined run yet.**
- [ ] **Audit with user wallet** — `python scripts/audit.py --base <agent> --user 0xYourWallet` (gauge preview non-null).
- [ ] **Deploy mainnet subgraph** — Goldsky CLI: `goldsky subgraph deploy mezoir/0.1.0-mainnet`, set `GOLDSKY_SUBGRAPH_URL`.
- [ ] **Flip Render + Vercel env together** — copy from `docs/env.mainnet.agent.example` / `docs/env.mainnet.web.example`.
- [ ] **One mainnet smoke test** — small BTC + 0.001 MEZO, same My wallet flow.

## Known gaps (not blocking Sep 15 testnet review)

- Operator pays gas for delegated votes.
- MEZO lock hardcoded to 0.001; UI only collects BTC.
- Boost gauge discovery empty on fresh mainnet (`length=0`) until votes exist — use `MEZO_TARGET_GAUGE_ADDRESS`.
- Cross-chain onboarding not started.
- MEZO Gauges (MUSD pools) not implemented — boost gauges only.
