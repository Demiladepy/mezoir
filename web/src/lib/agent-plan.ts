import { authHeaders } from "@/lib/auth";
import { AGENT_URL } from "@/lib/agent-url";

/** One transaction for the connected wallet to sign. Mirrors agent transactions.py. */
export interface UnsignedTx {
  to: `0x${string}`;
  data: `0x${string}`;
  value: `0x${string}`;
  chainId: number;
  label: string;
  description: string;
}

export interface PlanStep {
  action: string;
  rationale: string;
  /** "user" steps need a wallet signature; "agent" steps run under the delegation. */
  signer: "user" | "agent";
  transactions: UnsignedTx[];
}

export interface PlanDecisionOption {
  id: string;
  label: string;
  pros: string[];
  cons: string[];
  score: number;
}

export interface PlanDecision {
  step: string;
  options: PlanDecisionOption[];
  chosen: { id: string; label: string };
  rationale: string;
}

export interface PlanResponse {
  intent_parsed: { raw: string; profile: string; priority: string };
  chain_snapshot: {
    block_number: number | null;
    operator_address: string | null;
    operator_position_count: number | null;
    operator_total_locked_btc: number | null;
    operator_newest_token_id?: number | null;
    mezo_position_count: number | null;
    mezo_total_locked: number | null;
    is_operator?: boolean;
  };
  decisions: PlanDecision[];
  plan: PlanStep[];
  manager_address: string | null;
  explanation: string;
}

export interface DelegatedReady {
  ready: boolean;
  network: string;
  chain_id: number;
  rpc_block_number?: number | null;
  vebtc_proxy: string | null;
  vemezo_proxy: string | null;
  operator_address: string | null;
  voter_address: string;
  gauge_strategy: string;
  target_gauge: string | null;
  gauge_preview?: {
    gauge: string | null;
    reason: string;
    strategy: string;
    considered: number;
  } | null;
  vote_broadcast_ready: boolean | null;
  issues: string[];
}

export async function fetchDelegatedReady(
  options: { vote?: boolean; userAddress?: string; signal?: AbortSignal } = {},
): Promise<DelegatedReady> {
  const params = new URLSearchParams();
  if (options.vote) params.set("vote", "true");
  if (options.userAddress) params.set("user", options.userAddress);
  const qs = params.toString();
  const res = await fetch(
    `${AGENT_URL}/agent/ready/delegated${qs ? `?${qs}` : ""}`,
    { signal: options.signal, headers: authHeaders() },
  );
  if (!res.ok) {
    throw new Error(`readiness check failed (${res.status})`);
  }
  return (await res.json()) as DelegatedReady;
}

export async function fetchPlan(params: {
  intent: string;
  amountBtc: number;
  amountMezo?: number;
  userAddress: string;
  signal?: AbortSignal;
}): Promise<PlanResponse> {
  const res = await fetch(`${AGENT_URL}/agent/plan`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders() },
    body: JSON.stringify({
      intent: params.intent,
      amount_btc: params.amountBtc,
      ...(params.amountMezo != null ? { amount_mezo: params.amountMezo } : {}),
      user_address: params.userAddress,
    }),
    signal: params.signal,
  });

  if (!res.ok) {
    let detail = `plan failed (${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      // Non-JSON error body; keep the status-code message.
    }
    throw new Error(detail);
  }

  return (await res.json()) as PlanResponse;
}

export interface DelegatedVoteResult {
  token_id: number;
  ve_btc_token_id?: number | null;
  weight_wei: string;
  gauge_name: string | null;
  gauge_address?: string | null;
  gauge_reason?: string | null;
  poke_only?: boolean;
  tx_hash: string;
  poke_tx_hash?: string | null;
  poke_boost_tx_hash?: string | null;
  poke_error?: string | null;
  block_number: number | null;
  explorer_url: string;
}

/**
 * Ask the agent to cast the gauge vote now that the user has signed the lock and
 * authorisation (setAllowedManager on testnet, ERC721 approve on mainnet).
 */
export async function executeDelegated(params: {
  userAddress: string;
  /**
   * The veMEZO token the lock actually minted. Omitting it makes the agent fall back
   * to the caller's newest position, which is only the same token when nothing else
   * ran concurrently.
   */
  tokenId?: number;
  /** veBTC token to pokeBoost on mainnet. */
  veBtcTokenId?: number;
  /** Retry poke after vote landed but boost did not apply. */
  pokeOnly?: boolean;
  signal?: AbortSignal;
}): Promise<DelegatedVoteResult> {
  const res = await fetch(`${AGENT_URL}/agent/execute_delegated`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders() },
    body: JSON.stringify({
      user_address: params.userAddress,
      ...(params.tokenId != null ? { token_id: params.tokenId } : {}),
      ...(params.veBtcTokenId != null ? { ve_btc_token_id: params.veBtcTokenId } : {}),
      ...(params.pokeOnly ? { poke_only: true } : {}),
    }),
    signal: params.signal,
  });

  if (!res.ok) {
    let detail = `delegated vote failed (${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      // Non-JSON error body; keep the status-code message.
    }
    throw new Error(detail);
  }

  return (await res.json()) as DelegatedVoteResult;
}

export async function fetchUserVotePlan(params: {
  userAddress: string;
  tokenId: number;
  veBtcTokenId?: number;
  signal?: AbortSignal;
}): Promise<{
  token_id: number;
  ve_btc_token_id?: number | null;
  gauge: string;
  gauge_reason?: string;
  weight_wei: string;
  transactions: UnsignedTx[];
}> {
  const res = await fetch(`${AGENT_URL}/agent/plan_vote`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders() },
    body: JSON.stringify({
      user_address: params.userAddress,
      token_id: params.tokenId,
      ...(params.veBtcTokenId != null ? { ve_btc_token_id: params.veBtcTokenId } : {}),
    }),
    signal: params.signal,
  });
  if (!res.ok) {
    let detail = `vote plan failed (${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      // keep status-code message
    }
    throw new Error(detail);
  }
  return await res.json();
}

export async function fetchPlanBoost(params: {
  userAddress: string;
  veBtcTokenId: number;
  veMezoTokenId: number;
  signal?: AbortSignal;
}): Promise<{
  ve_btc_token_id: number;
  ve_mezo_token_id: number;
  gauge: string | null;
  needs_create_boost_gauge: boolean;
  transactions: UnsignedTx[];
}> {
  const res = await fetch(`${AGENT_URL}/agent/plan_boost`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders() },
    body: JSON.stringify({
      user_address: params.userAddress,
      ve_btc_token_id: params.veBtcTokenId,
      ve_mezo_token_id: params.veMezoTokenId,
    }),
    signal: params.signal,
  });
  if (!res.ok) {
    let detail = `boost plan failed (${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      // keep status-code message
    }
    throw new Error(detail);
  }
  return await res.json();
}

/**
 * Flatten the plan into the ordered list of transactions the user must sign.
 * Agent-signed steps carry no transactions and are skipped here.
 */
export function signableTransactions(
  plan: PlanStep[],
): Array<{ tx: UnsignedTx; step: PlanStep }> {
  return plan.flatMap((step) =>
    step.signer === "user" ? step.transactions.map((tx) => ({ tx, step })) : [],
  );
}

/** True when the plan ends with an agent vote step (full delegated flow). */
export function planIncludesDelegatedVote(plan: PlanStep[]): boolean {
  return plan.some((s) => s.action === "vote_gauge" && s.signer === "agent");
}
