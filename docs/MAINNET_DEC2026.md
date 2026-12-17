# Mainnet go-live: December 2026

Written 17 Dec 2026. Replaces "waiting for someone to send MEZO" with a self-funded path.

## Where things stand (checked 17 Dec)

| Item | State |
|---|---|
| Offline agent tests | all pass (`cd agent && python -m pytest`) |
| Web build | passes (`cd web && npm run build`; only a chunk-size warning) |
| MezoirExecutor on mainnet | deployed + verified, `0xA58A24a7Cdc10b60ca683d2f11B99436a0A94B19` (16 Nov) |
| Operator wallet (mainnet) | ~9,836 sats BTC, 0 MEZO (as of 16 Nov commit; re-check) |
| Mainnet subgraph `mezoir/0.1.0-mainnet` | **DELETED by Goldsky on 12 Dec** (paused too long). Must redeploy. |
| Production (Render + Vercel) | still testnet |

## The unblock: buy the MEZO yourself, on Mezo

The flow needs only `0.001` MEZO (`DEFAULT_MEZO_LOCK` in `strategy.py`). MEZO is trading
around $0.0017, so 0.001 MEZO is worth a tiny fraction of a cent. The cost was never the
problem; nobody had sent any. You can swap for it yourself on chain 31612:

- Pool: Tigris v3 **MEZO / BTC 1%**, `0x907d055978943c69cffd5ed969f5603af104acc5` on Mezo mainnet
  (GeckoTerminal: geckoterminal.com/mezo/pools/0x907d055978943c69cffd5ed969f5603af104acc5).
  It holds about $970 of liquidity, so a small swap barely moves the price.
- The pool's MEZO token is `0x7b7C…0001`, which is the same `MEZO_TOKEN_ADDRESS` the agent locks.
- At about 26M MEZO per BTC, **1,000 sats buys about 260 MEZO.** That covers 0.001 MEZO many
  times over, plus every retry you'll need.

Backup routes if the Tigris swap fails: MEZO/MUSD pools on Base (Aerodrome Slipstream), or
MEZO on Kraken (withdrawal minimum is 2 MEZO with a 0.5 MEZO fee). Before using either, check
that it can deliver to chain 31612 and not only to Base or Ethereum.

## Budget (from the 9,836 sats)

| Use | Sats |
|---|---|
| Send to the separate owner wallet (the executor's threat model requires the owner ≠ the agent) | ~5,000 |
| ↳ swap BTC→MEZO on Tigris | ~1,000 |
| ↳ smallest veBTC lock + gas for approve/createLock×2/createBoostGauge/approve | the rest |
| Keep on the operator for vote + pokeBoost + poke gas | ≥ 2,000 |

Matchbox estimated ~600 sats for the whole run, and the executor deploy came in at 133 sats
against a 134 estimate, so this budget leaves plenty of headroom.

## Run order (one session)

1. **Redeploy the mainnet subgraph** (it was deleted):
   `cd mezoir-subgraph && cp subgraph.mainnet.yaml subgraph.yaml && npm i && npm run codegen && npm run build && goldsky subgraph deploy mezoir/0.1.0-mainnet`.
   Then **do not pause it.** Goldsky deletes paused subgraphs after about 7 days.
2. Operator → owner wallet: send ~5,000 sats.
3. Owner wallet: swap ~1,000 sats → MEZO on the Tigris MEZO/BTC pool.
4. `python agent/scripts/audit.py --verify-mainnet --skip-tests` (preflight, no wallet).
5. Owner wallet, via the app on mainnet: approve → createLock (BTC) → createLock (MEZO) →
   createBoostGauge if `boostableTokenIdToGauge` is zero → ERC721 approve **executor** `0xA58A…4B19`.
6. Agent: vote → pokeBoost(veBTC) → poke on legacy voter `0x3A4a…2C1b` if the position already has votes.
7. Record every hash in report Appendix B and in `done.md`.
8. **Flip Render + Vercel together** using `docs/env.mainnet.*.example`, with the new subgraph URL,
   `AGENT_EXECUTOR_ADDRESS=0xA58A24a7Cdc10b60ca683d2f11B99436a0A94B19` and
   `ALLOW_OPERATOR_SIGNING_ON_MAINNET=false`.
9. Before you call accounts production-ready: durable `AUTH_SECRET` + Render Postgres.

## Still worth chasing (it doesn't block go-live)

- The AKINDO "Build with MUSD and MEZO" wave reward. Other builders in the thread also say
  they haven't been paid, and organisers point them to discord.gg/mezo. Post there once, with
  the submission link. Don't let go-live wait on it.
