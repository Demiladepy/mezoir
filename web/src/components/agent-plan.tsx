import { useCallback, useMemo, useState } from "react";
import { parseAbiItem, parseEventLogs } from "viem";
import { useAccount, useConfig, useSendTransaction, useSwitchChain } from "wagmi";
import { waitForTransactionReceipt } from "wagmi/actions";

import {
  executeDelegated,
  fetchPlan,
  signableTransactions,
  type DelegatedVoteResult,
  type PlanResponse,
  type UnsignedTx,
} from "@/lib/agent-plan";

const MEZO_TESTNET_ID = 31611;

/**
 * Emitted by veBTC/veMEZO on createLock. Reading tokenId straight out of the lock
 * receipt is what lets the agent vote with the position this run created, rather than
 * with whatever the caller's newest position happens to be by the time it asks.
 */
const DEPOSIT_EVENT = parseAbiItem(
  "event Deposit(address indexed provider, uint256 indexed tokenId, uint256 value, uint256 locktime, uint8 depositType, uint256 ts)",
);

function tokenIdFromReceipt(logs: readonly unknown[]): number | undefined {
  try {
    const parsed = parseEventLogs({
      abi: [DEPOSIT_EVENT],
      // viem types this as its own Log shape; the receipt's logs satisfy it at runtime.
      logs: logs as Parameters<typeof parseEventLogs>[0]["logs"],
    });
    const id = parsed[0]?.args?.tokenId;
    return id == null ? undefined : Number(id);
  } catch {
    // A missing or unparseable Deposit log is not fatal: the agent falls back to
    // resolving the newest position itself.
    return undefined;
  }
}

type TxStatus = "pending" | "signing" | "confirming" | "done" | "failed" | "skipped";

interface TxState {
  tx: UnsignedTx;
  action: string;
  rationale: string;
  status: TxStatus;
  hash?: `0x${string}`;
  error?: string;
}

function explorerUrl(hash: string): string {
  return `https://explorer.test.mezo.org/tx/${hash}`;
}

function StatusDot({ status }: { status: TxStatus }) {
  const color =
    status === "done"
      ? "bg-emerald-500"
      : status === "failed"
        ? "bg-red-500"
        : status === "skipped"
          ? "bg-[#d4d4d4]"
          : status === "pending"
            ? "bg-[#d4d4d4]"
            : "bg-[#e91e63] animate-pulse";
  return <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${color}`} />;
}

const STATUS_LABEL: Record<TxStatus, string> = {
  pending: "Waiting",
  signing: "Confirm in wallet…",
  confirming: "Confirming on-chain…",
  done: "Confirmed",
  failed: "Failed",
  skipped: "Not run",
};

export function AgentPlan({
  intent,
  amountBtc,
}: {
  intent: string;
  amountBtc: number;
}) {
  const { address, isConnected, chain } = useAccount();
  const { switchChain, isPending: switching } = useSwitchChain();
  const { sendTransactionAsync } = useSendTransaction();
  const config = useConfig();

  const [plan, setPlan] = useState<PlanResponse | null>(null);
  const [txs, setTxs] = useState<TxState[]>([]);
  const [phase, setPhase] = useState<
    "idle" | "planning" | "review" | "signing" | "delegating" | "done"
  >("idle");
  const [error, setError] = useState<string | null>(null);
  const [vote, setVote] = useState<DelegatedVoteResult | null>(null);
  const [voteError, setVoteError] = useState<string | null>(null);

  const wrongChain = isConnected && chain?.id !== MEZO_TESTNET_ID;

  const handlePlan = useCallback(async () => {
    if (!address) return;
    setPhase("planning");
    setError(null);
    setPlan(null);
    setTxs([]);
    try {
      const result = await fetchPlan({ intent, amountBtc, userAddress: address });
      setPlan(result);
      setVote(null);
      setVoteError(null);
      setTxs(
        signableTransactions(result.plan).map(({ tx, step }) => ({
          tx,
          action: step.action,
          rationale: step.rationale,
          status: "pending" as TxStatus,
        })),
      );
      setPhase("review");
    } catch (e) {
      setError(e instanceof Error ? e.message : "could not build a plan");
      setPhase("idle");
    }
  }, [address, intent, amountBtc]);

  const update = useCallback((index: number, patch: Partial<TxState>) => {
    setTxs((prev) => prev.map((t, i) => (i === index ? { ...t, ...patch } : t)));
  }, []);

  const handleSign = useCallback(async () => {
    setPhase("signing");
    setError(null);

    let mezoTokenId: number | undefined;

    for (let i = 0; i < txs.length; i += 1) {
      const entry = txs[i];
      try {
        update(i, { status: "signing", error: undefined });
        const hash = await sendTransactionAsync({
          to: entry.tx.to,
          data: entry.tx.data,
          value: BigInt(entry.tx.value),
        });
        update(i, { status: "confirming", hash });

        const receipt = await waitForTransactionReceipt(config, { hash });
        if (receipt.status === "reverted") {
          throw new Error("transaction reverted on-chain");
        }
        if (entry.action === "lock_mezo") {
          mezoTokenId = tokenIdFromReceipt(receipt.logs);
        }
        update(i, { status: "done" });
      } catch (e) {
        const message = e instanceof Error ? e.message : "transaction failed";
        update(i, { status: "failed", error: message });
        // Later steps depend on earlier ones (you cannot delegate a position that was
        // never created), so stop rather than prompting for signatures that must fail.
        setTxs((prev) =>
          prev.map((t, idx) =>
            idx > i && t.status === "pending" ? { ...t, status: "skipped" } : t,
          ),
        );
        setError(message);
        setPhase("review");
        return;
      }
    }

    // Delegation is on-chain now, so the agent can vote with the new position.
    const hasAgentStep = plan?.plan.some((s) => s.signer === "agent") ?? false;
    if (hasAgentStep && address) {
      setPhase("delegating");
      try {
        setVote(
          await executeDelegated({ userAddress: address, tokenId: mezoTokenId }),
        );
      } catch (e) {
        // The user's locks are already in place; only the vote failed. Say so
        // without marking the whole run as failed.
        setVoteError(e instanceof Error ? e.message : "delegated vote failed");
      }
    }

    setPhase("done");
  }, [txs, sendTransactionAsync, config, update, plan, address]);

  const agentSteps = useMemo(
    () => plan?.plan.filter((s) => s.signer === "agent") ?? [],
    [plan],
  );

  if (!isConnected) {
    return (
      <div className="mezo-card px-8 py-6 text-sm text-[#737373]">
        Connect your wallet to plan a run you sign yourself.
      </div>
    );
  }

  return (
    <div className="mezo-card px-8 py-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold text-black">Sign it yourself</h3>
          <p className="mt-1 text-sm text-[#737373]">
            The agent plans; your wallet signs. Positions are minted to you — the agent
            is only authorised to vote and rebalance.
          </p>
        </div>
        {wrongChain ? (
          <button
            onClick={() => switchChain({ chainId: MEZO_TESTNET_ID })}
            disabled={switching}
            className="rounded-2xl bg-[#e91e63] px-5 py-2.5 text-sm font-medium text-white disabled:opacity-50"
          >
            {switching ? "Switching…" : "Switch to Mezo testnet"}
          </button>
        ) : (
          <button
            onClick={handlePlan}
            disabled={phase === "planning" || phase === "signing"}
            className="rounded-2xl bg-black px-5 py-2.5 text-sm font-medium text-white disabled:opacity-50"
          >
            {phase === "planning" ? "Planning…" : plan ? "Re-plan" : "Build plan"}
          </button>
        )}
      </div>

      {error && (
        <div className="mt-4 rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {plan && (
        <>
          <p className="mt-5 text-sm leading-relaxed text-[#525252]">
            {plan.explanation}
          </p>

          <ol className="mt-5 space-y-3">
            {txs.map((entry, i) => (
              <li key={`${entry.action}-${i}`} className="flex gap-3">
                <StatusDot status={entry.status} />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <span className="text-sm font-medium text-black">
                      {entry.tx.label}
                    </span>
                    <span className="text-xs text-[#737373]">
                      {STATUS_LABEL[entry.status]}
                    </span>
                  </div>
                  <p className="mt-0.5 text-xs leading-relaxed text-[#737373]">
                    {entry.tx.description}
                  </p>
                  {entry.hash && (
                    <a
                      href={explorerUrl(entry.hash)}
                      target="_blank"
                      rel="noreferrer"
                      className="mt-1 inline-block font-mono text-xs text-[#e91e63] underline"
                    >
                      {entry.hash.slice(0, 10)}…{entry.hash.slice(-8)}
                    </a>
                  )}
                  {entry.error && (
                    <p className="mt-1 text-xs text-red-600">{entry.error}</p>
                  )}
                </div>
              </li>
            ))}
          </ol>

          {agentSteps.length > 0 && (
            <div className="mt-4 rounded-2xl bg-[#fafafa] px-4 py-3">
              <p className="text-xs font-medium text-[#525252]">
                Then the agent does this for you, no signature needed:
              </p>
              <ul className="mt-1 space-y-1">
                {agentSteps.map((s) => (
                  <li key={s.action} className="text-xs text-[#737373]">
                    {s.action.replace(/_/g, " ")} — {s.rationale}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {phase !== "done" && (
            <button
              onClick={handleSign}
              disabled={
                phase === "signing" || phase === "delegating" || txs.length === 0
              }
              className="mt-5 w-full rounded-2xl bg-[#e91e63] px-5 py-3 text-sm font-medium text-white disabled:opacity-50"
            >
              {phase === "signing"
                ? "Signing…"
                : phase === "delegating"
                  ? "Agent is voting…"
                  : `Sign ${txs.length} transaction${txs.length === 1 ? "" : "s"}`}
            </button>
          )}

          {phase === "done" && (
            <div className="mt-5 rounded-2xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
              Done. Your positions are held by your wallet
              {plan.manager_address ? (
                <>
                  , with{" "}
                  <span className="font-mono text-xs">
                    {plan.manager_address.slice(0, 6)}…
                    {plan.manager_address.slice(-4)}
                  </span>{" "}
                  authorised to vote on them.
                </>
              ) : (
                "."
              )}
              {vote && (
                <div className="mt-2">
                  Agent voted with veMEZO #{vote.token_id}
                  {vote.gauge_name ? ` on ${vote.gauge_name}` : ""} —{" "}
                  <a
                    href={vote.explorer_url}
                    target="_blank"
                    rel="noreferrer"
                    className="font-mono text-xs underline"
                  >
                    {vote.tx_hash.slice(0, 10)}…{vote.tx_hash.slice(-8)}
                  </a>
                </div>
              )}
            </div>
          )}

          {phase === "done" && voteError && (
            <div className="mt-3 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
              Your positions are locked and delegated, but the agent could not cast
              the vote: {voteError}
            </div>
          )}
        </>
      )}
    </div>
  );
}
