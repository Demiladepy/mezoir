# Mezo team test guide (Sep 15)

Use this script on **testnet (Matsnet)** before we flip production to mainnet. Feedback from this run drives the final hardening pass.

**Production URLs (testnet today)**

| Service | URL |
|---------|-----|
| Web | https://mezoir.vercel.app |
| Agent | https://mezoir-1.onrender.com |
| Explorer | https://explorer.test.mezo.org |

---

## Prerequisites

1. **Wallet** connected to Mezo testnet (chain id **31611**).
2. **Testnet BTC** for the veBTC leg (amount you enter in the UI).
3. **≥ 0.001 MEZO** for the veMEZO lock (hardcoded in the agent planner).
4. **Native gas** on Matsnet for your txs and for the agent’s delegated vote+poke.

---

## Operator preflight (run before sharing the link)

From a machine with Python and repo checkout:

```bash
cd agent
python -m pytest -q
python scripts/audit.py --base https://mezoir-1.onrender.com
python scripts/audit.py --base https://mezoir-1.onrender.com --user 0xYourWallet
python scripts/audit.py --verify-mainnet --skip-tests
python scripts/e2e_preflight.py --base https://mezoir-1.onrender.com --user 0xYourWallet
python scripts/live_delegated_check.py --base https://mezoir-1.onrender.com --user 0xYourWallet --vote
curl -s https://mezoir-1.onrender.com/agent/ready/mainnet
```

Expect **`AUDIT PASSED`** and delegated **`ready: true`**.

If `gauge_preview.gauge` is null for your wallet, set `MEZO_TARGET_GAUGE_ADDRESS` on Render (self-boost strategy) or vote once in the Mezo app so a boost gauge exists.

---

## Test flow (v0.2 — My wallet)

This is the path we ship for mainnet: **you sign locks and delegation; the agent votes and pokes.**

1. Open https://mezoir.vercel.app/app
2. **Connect wallet** (top right).
3. **Sign in** — wallet signature challenge (required for My wallet).
4. Open **Dashboard** — confirm it shows *your* address, not a shared operator wallet.
5. Go to **Agent** / intent flow.
6. Toggle **My wallet** (not the legacy operator demo).
7. Choose intent **MEZO-heavy** (or similar MEZO-boost profile).
8. Enter a small **BTC amount** and a **MEZO amount** (default 0.001).
9. **Build plan** — review unsigned steps:
   - Approve BTC (if needed)
   - `createLock` veBTC
   - Approve MEZO (if needed)
   - `createLock` veMEZO (0.001 MEZO)
   - `setAllowedManager` (agent operator address)
10. **Sign each transaction** in order. Stop if any reverts.
11. After delegation confirms, the UI calls **`/agent/execute_delegated`** — agent broadcasts **vote + poke**.
12. **Explorer** — open each tx hash from the UI on https://explorer.test.mezo.org and confirm:
    - Lock txs: `status = success`
    - Vote tx: success on Voter `0x21d7…`
    - Poke tx: success (required for boost to apply)

13. Return to **Dashboard** — positions and activity should refresh (Goldsky subgraph, ~30s lag).

---

## What to report back

Copy this template into Slack/email:

```
Wallet: 0x…
Network: testnet
Intent: MEZO-heavy
BTC amount: …

Sign-in: OK / FAIL — …
Plan built: OK / FAIL — …
User txs (count): … — all success? Y/N
Delegated vote+poke: OK / FAIL — tx hashes: …
Dashboard shows positions: Y/N
Audit (--user): PASSED / FAILED

Blockers:
UX confusion:
Suggestions:
```

---

## Known limitations (please confirm or challenge)

| Topic | Expected behaviour |
|-------|-------------------|
| MEZO lock size | UI collects MEZO (default 0.001); planner uses the value you enter |
| Agent vote gas | Agent pays by default. If that fails, **Sign vote yourself** |
| Boost gauge | Self-boost from recent `Voted` logs; may need `MEZO_TARGET_GAUGE_ADDRESS` |
| Operator gas | Agent pays gas for vote+poke today |
| Legacy path | “Operator demo” SSE path still exists on testnet; not for mainnet |
| Extend lock | Disabled — `increaseUnlockTime` not in ABIs |

---

## Mainnet flip (after testnet sign-off)

Do **not** flip until testnet E2E above passes once with a real wallet.

1. Deploy mainnet subgraph (see [RUNBOOK.md](./RUNBOOK.md)).
2. Set Render + Vercel env from [env.mainnet.agent.example](./env.mainnet.agent.example) and [env.mainnet.web.example](./env.mainnet.web.example) **together**.
3. Verify: `python scripts/resolve_mainnet_config.py` (BoostVoter `0x2Ba614a598…`, `ve()` → veMEZO, chain 31612).
4. Run audit against mainnet agent URL with `--user`.
5. **One mainnet smoke test** — smallest practical BTC + 0.001 MEZO, same flow as above on https://explorer.mezo.org.

Mainnet BoostVoter: **`0x2Ba614a598Cffa5a19d683cDCA97bac3a49313d1`** (`ve()` → veMEZO). Legacy VeBTCVoter `0x3A4a6919…` is only for `poke` after `pokeBoost`. Gauge mapping: `boostableTokenIdToGauge(veBtcTokenId)`; create with `createBoostGauge(factory, tokenId, [], [])` on factory `0x4150DcE1…`. Agent voting uses ERC721 `approve`, not `setAllowedManager`.
