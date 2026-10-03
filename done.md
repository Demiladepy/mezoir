# Mainnet readiness checklist

Last checked: 2026-10-03. Live agent: https://mezoir-1.onrender.com (testnet).

## Done in software / ops we could finish

- [x] **Mainnet Voter resolved** — BoostVoter `0x2Ba614a598…` (`ve()` → veMEZO).
- [x] **Testnet Goldsky 0.0.3** — Render `GOLDSKY_SUBGRAPH_URL` points at 0.0.3; `/agent/ready/subgraph` ready.
- [x] **Mainnet subgraph deployed** — `mezoir/0.1.0-mainnet` on Goldsky (`network: mezo`).  
  URL: `https://api.goldsky.com/api/public/project_cmp2yui5905ct01we90crcu19/subgraphs/mezoir/0.1.0-mainnet/gn`
- [x] **Obsolete 0.0.2 deleted** — freed Goldsky slot after Render moved to 0.0.3.
- [x] **Mainnet RPC verified** — `resolve_mainnet_config` / `flip_readiness` contracts OK.
- [x] **E2E preflight (software)** — plan + readiness PASS on live agent (Windows unicode print fixed).
- [x] **Offline tests / BoostVoter path / cold-start UX / usage funnel** — in repo on `main`.

## Still you (wallet + dashboards)

- [ ] **My-wallet mined E2E (Batch 2)** — https://mezoir.vercel.app/app → Sign in → My wallet → MEZO-heavy → sign all txs → vote+poke → paste explorer hashes. Then:  
  `python scripts/audit.py --base https://mezoir-1.onrender.com --user 0xYourWallet --require-gauge --skip-tests`
- [ ] **Flip Render + Vercel together (Batch 3)** — only after My-wallet hashes. Paste [docs/env.mainnet.agent.example](docs/env.mainnet.agent.example) + [docs/env.mainnet.web.example](docs/env.mainnet.web.example). Keep `ALLOW_OPERATOR_SIGNING_ON_MAINNET=false`. Do **not** flip while still on testnet without E2E.
- [ ] **Mainnet smoke** — smallest BTC + MEZO; vote → pokeBoost → poke on explorer.

## Out of scope

- Cross-chain onboarding.
- MUSD pool gauges beyond boost gauges.
