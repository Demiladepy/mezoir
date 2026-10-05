# Mezoir documentation

Operator and integrator docs live here. The product UI at [mezoir.vercel.app](https://mezoir.vercel.app) is the end-user surface; these files are for people deploying, auditing, or extending Mezoir.

| Doc | Audience | Purpose |
|-----|----------|---------|
| [User guide](./USER-GUIDE.md) | Wallet users | How the two execution paths work, what you sign, what the agent does |
| [Runbook](./RUNBOOK.md) | Operators | Render/Vercel env, live testnet vote, mainnet flip, subgraph deploy |
| [Mezo team test](./MEZO_TEAM_TEST.md) | Mezo + QA | Sep 15 testnet script, feedback template, mainnet flip gates |
| [Status report (Oct 2026)](./MEZO_STATUS_OCT2026.md) | Mezo + stakeholders | Current blockers, first vote, launch remaining |
| E2E preflight | Operators | `python agent/scripts/e2e_preflight.py --user 0x…` |
| Flip readiness | Operators | `python agent/scripts/flip_readiness.py` (never flips env) |
| [System design](../docs/system-design.excalidraw) | Engineers | Architecture diagram (open in Excalidraw) |

**Protocol reference** — veBTC, veMEZO, boost gauges, and voting mechanics are documented by Mezo at [mezo.org/docs](https://mezo.org/docs/). Mezoir docs describe how this app wraps those primitives, not the protocol itself.

**API** — endpoint list and SSE event types are in the root [README](../README.md#api-surface). OpenAPI is not generated yet; add it when the v0.2 surface stabilizes after the first live delegated vote.
