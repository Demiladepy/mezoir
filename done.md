# Mainnet readiness checklist

Last checked: 2026-10-05. Live agent: https://mezoir-1.onrender.com (**testnet**).  
Mezo-facing write-up: [docs/MEZO_STATUS_OCT2026.md](docs/MEZO_STATUS_OCT2026.md).

## Done

- [x] BoostVoter / mainnet proxies / chain 31612 verified.
- [x] Testnet Goldsky **0.0.3** on Render (votes indexable).
- [ ] Mainnet subgraph **mezoir/0.1.0-mainnet**: was deployed, **deleted by Goldsky 12 Dec 2026** (paused too long). Redeploy.
- [x] MezoirExecutor deployed + verified on mainnet `0xA58A24a7…4B19` (16 Nov).
- [x] First testnet gauge vote+poke (veMEZO #798), chain-verified.
- [x] Stale testnet env override guard; cold-start UX; usage funnel; offline tests.

## Still you (blocks mainnet go-live)

Plan: [docs/MAINNET_DEC2026.md](docs/MAINNET_DEC2026.md). MEZO is self-fundable via the Tigris MEZO/BTC pool on Mezo.

- [ ] **Fund owner wallet + swap ~1,000 sats → MEZO** (no one needs to send anything).

- [ ] **My-wallet mined E2E** — https://mezoir.vercel.app/app → Sign in → My wallet → MEZO-heavy → sign all txs → paste explorer hashes → `python scripts/audit.py --base https://mezoir-1.onrender.com --user 0x… --require-gauge --skip-tests`
- [ ] **Flip Render + Vercel together** — `docs/env.mainnet.agent.example` + `docs/env.mainnet.web.example` (only after E2E hashes).
- [ ] **Mainnet smoke** — vote → pokeBoost → poke; record hashes in report Appendix B.
- [ ] **Push** if local `main` is still ahead of origin (`git push origin main`).

## Out of scope

- Cross-chain onboarding; MUSD pool gauges beyond boost gauges.
