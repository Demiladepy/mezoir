# Operator runbook

Deploy, verify, and run Mezoir on Mezo testnet or mainnet.

## Services

| Service | Host | Repo path |
|---------|------|-----------|
| Web | Vercel | `web/` |
| Agent | Render | `agent/` |
| Subgraph | Goldsky | `mezoir-subgraph/` |

Agent and web **must agree on network** (`MEZO_NETWORK` / `VITE_MEZO_NETWORK`).

---

## Testnet (current production shape)

### Agent (Render)

```
MEZO_NETWORK=testnet
MEZO_TESTNET_RPC_URL=https://rpc.test.mezo.org
MEZO_TESTNET_CHAIN_ID=31611
MEZO_TESTNET_EXPLORER_URL=https://explorer.test.mezo.org

VEBTC_PROXY_ADDRESS=0x38E35d92E6Bfc6787272A62345856B13eA12130a
VEMEZO_PROXY_ADDRESS=0xaCE816CA2bcc9b12C59799dcC5A959Fb9b98111b
MEZO_VOTER_ADDRESS=0x21d7bDF5a5929AD179F8cA0c9014A0B62ae6Bfd1

AGENT_OPERATOR_PRIVATE_KEY=<testnet key with gas>
AGENT_OPERATOR_ADDRESS=<matching address>

GOLDSKY_SUBGRAPH_URL=https://api.goldsky.com/api/public/project_cmp2yui5905ct01we90crcu19/subgraphs/mezoir/0.0.3/gn

AUTH_SECRET=<openssl rand -hex 32>
DATABASE_URL=<Render Postgres URL>

MEZO_GAUGE_STRATEGY=self
MEZO_TARGET_GAUGE_ADDRESS=<optional, for self-boost when discovery fails>

CORS_ORIGINS=https://mezoir.vercel.app
ANTHROPIC_API_KEY=<optional, LLM copy>
```

### Web (Vercel)

```
VITE_AGENT_URL=https://mezoir-1.onrender.com
VITE_MEZO_NETWORK=testnet
VITE_WALLETCONNECT_PROJECT_ID=<Reown Cloud>
```

### Readiness check

```bash
curl -s "https://mezoir-1.onrender.com/agent/ready"
curl -s "https://mezoir-1.onrender.com/agent/ready?user=0xYourWallet"
```

Full audit (offline tests + live checks, retries Render cold starts):

```bash
cd agent
python scripts/audit.py
python scripts/audit.py --base https://mezoir-1.onrender.com --user 0xYourWallet --retries 4
```

Expect `"ready": true` and `AUDIT PASSED` before inviting users to the delegated path.

Mainnet preflight (live RPC, no wallet):

```bash
curl -s "https://mezoir-1.onrender.com/agent/ready/mainnet"
python scripts/audit.py --verify-mainnet --skip-tests
```

### Live delegated vote audit

```bash
cd agent
python scripts/live_delegated_check.py --base https://mezoir-1.onrender.com --user 0xYourWallet
python scripts/live_delegated_check.py --base https://mezoir-1.onrender.com --user 0xYourWallet --vote
```

User wallet needs ≥0.001 MEZO + gas. Operator wallet needs gas for the vote+poke txs.

---

## Mainnet flip

Official network values ([Mezo configure-environment](https://mezo.org/docs/developers/getting-started/configure-environment/)):

| Parameter | Value |
|-----------|-------|
| Chain ID | 31612 |
| RPC | `https://mezo-mainnet.boar.network` (or Validation Cloud, Imperator, dRPC) |
| Explorer | `https://explorer.mezo.org` |

### Agent

```
MEZO_NETWORK=mainnet
MEZO_MAINNET_RPC_URL=https://mezo-mainnet.boar.network
MEZO_MAINNET_CHAIN_ID=31612
MEZO_MAINNET_EXPLORER_URL=https://explorer.mezo.org

VEBTC_PROXY_ADDRESS=0x7D807e9CE1ef73048FEe9A4214e75e894ea25914
VEMEZO_PROXY_ADDRESS=0xb90fdAd3DFD180458D62Cc6acedc983D78E20122
MEZO_VOTER_ADDRESS=0x2Ba614a598Cffa5a19d683cDCA97bac3a49313d1
MEZO_VEBTC_VOTER_ADDRESS=0x3A4a6919F70e5b0aA32401747C471eCfe2322C1b
MEZO_BOOST_FACTORY_ADDRESS=0x4150DcE1c6d013fa7EBaf4fFCd879D08daA0CCAd

ALLOW_OPERATOR_SIGNING_ON_MAINNET=false

GOLDSKY_SUBGRAPH_URL=<mainnet subgraph URL after deploy>
```

v0.1 operator-signed endpoints return **403** on mainnet unless `ALLOW_OPERATOR_SIGNING_ON_MAINNET=true`. Keep that **false** in production.

### Web

```
VITE_MEZO_NETWORK=mainnet
VITE_MEZO_MAINNET_CHAIN_ID=31612
VITE_MEZO_MAINNET_EXPLORER_URL=https://explorer.mezo.org
```

Redeploy both services after env changes.

---

## Subgraph

### Testnet (deployed)

```bash
cd mezoir-subgraph
npm install
npm run codegen && npm run build
goldsky subgraph deploy mezoir/0.0.3
goldsky subgraph status mezoir
```

Uses `network: mezo-testnet` in `subgraph.yaml`.

### Mainnet (ready to deploy)

Voter and start blocks are filled in `subgraph.mainnet.yaml`. Re-verify anytime:

```bash
cd agent
python scripts/resolve_mainnet_config.py
```

Deploy:

```bash
cd mezoir-subgraph
cp subgraph.mainnet.yaml subgraph.yaml
npm install
npm run codegen && npm run build
goldsky subgraph deploy mezoir/0.1.0-mainnet
```

Set `GOLDSKY_SUBGRAPH_URL` on Render to the new public GraphQL endpoint.

Goldsky network name for mainnet is **`mezo`** (testnet is `mezo-testnet`). Omit the MockGauge data source on mainnet.

Monitor:

```bash
goldsky subgraph status mezoir
goldsky subgraph logs mezoir
```

---

## Tests (offline)

```bash
cd agent
python -m pytest
```

No chain, subgraph, or LLM required. Full suite should pass before deploy.

---

## Security notes

- `AUTH_SECRET` — no default shipped; generate per environment.
- `AGENT_OPERATOR_PRIVATE_KEY` — real funds on mainnet; never commit.
- `REQUIRE_AUTH=true` — optional gate to reject body-supplied addresses; enable after sign-in is verified in prod.
- Delegated vote cooldown is per-user in the database (shared across Render replicas).
