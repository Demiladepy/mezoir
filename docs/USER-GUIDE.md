# User guide

Mezoir turns a goal ("I'm MEZO-heavy, optimize voting returns") into locks, delegation, and gauge votes on Mezo. You always connect your wallet first.

## Two execution paths

| | Demo path (v0.1) | My wallet (v0.2) |
|---|------------------|------------------|
| **Who signs locks** | Shared operator wallet | Your wallet |
| **Who owns the veNFT** | Operator (demo only) | You |
| **Who casts gauge votes** | Operator | Agent, after you delegate |
| **UI toggle** | Default stream | "My wallet" in the intent picker |

Use **My wallet** for anything real. The demo path exists for hackathon-style SSE streaming and is disabled on mainnet unless the operator explicitly re-enables it.

## My wallet flow (recommended)

1. **Connect** — Mezo Passport / WalletConnect on the network shown in the app header (testnet or mainnet).
2. **Sign in** — One signature to prove wallet ownership. Sessions are JWT-based; no password.
3. **Pick intent + amount** — BTC amount is collected in the UI; MEZO lock size is currently fixed at **0.001 MEZO** in the agent strategy.
4. **Review plan** — `POST /agent/plan` returns unsigned transactions: typically approve MEZO, `createLock`, then `setAllowedManager` for the agent operator address.
5. **Sign in order** — Approve → lock → delegate. If any step fails, stop; later steps depend on earlier ones.
6. **Agent vote** — After delegation, the agent calls `vote` + `poke` on the veMEZO Voter with its operator key. You do not sign this step; you authorized it via `setAllowedManager`.
7. **Dashboard** — Positions and votes appear from Goldsky when configured, otherwise from RPC (~10 calls per refresh).

## What veMEZO voting does (and does not do)

Per [Mezo's boost gauge docs](https://mezo.org/docs/):

- veMEZO votes on **boost gauges** (one per veBTC NFT). You earn a share of **incentives posted on that gauge**.
- veMEZO has **no governance weight** of its own.
- Boost voters do **not** receive veBTC trading fees, MUSD revenue, or bridging fees — those go to the veBTC holder.
- A vote alone is not enough; the agent also **pokes** so the boost applies.

Mezoir today targets **boost gauges only**, not MEZO Gauges (MUSD pool emissions on Curve / Uniswap / Aerodrome). That is a separate voter surface on the protocol.

## Self-boost

If you hold both veBTC and veMEZO, the agent tries to vote on **your own** veBTC boost gauge (`MEZO_GAUGE_STRATEGY=self`). Discovery only sees gauges with recent on-chain vote activity. If your gauge has never been voted on, the operator may need to set `MEZO_TARGET_GAUGE_ADDRESS` or you vote once manually in the Mezo app.

## Requirements

- **Gas** — BTC on Mezo pays gas (18 decimals).
- **MEZO** — At least ~0.001 MEZO for the MEZO-heavy path, plus approval gas.
- **Network match** — Agent and web app must target the same chain id or signing fails.

## Troubleshooting

| Symptom | Likely cause |
|---------|----------------|
| Wallet rejects transaction | Wrong network vs app; switch to Mezo testnet/mainnet as shown |
| "No gauge to vote for" | No discoverable boost gauge; set target gauge or vote once in Mezo UI |
| Vote succeeded, poke failed | Vote is on-chain; use **Retry agent vote** or ask operator to poke |
| Dashboard empty | Subgraph lag or unset `GOLDSKY_SUBGRAPH_URL`; RPC fallback still works |
| Session expired | Sign in again; expired tokens are not treated as anonymous |
