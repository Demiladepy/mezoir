import { useCallback, useEffect, useMemo, useState } from "react";
import { parseAbiItem, parseEventLogs } from "viem";
import { useAccount, useConfig, useSendTransaction, useSwitchChain } from "wagmi";
import { waitForTransactionReceipt } from "wagmi/actions";

import { MEZO_CHAIN_ID, MEZO_NETWORK, explorerTxUrl } from "@/lib/network";
import { notifyPositionsUpdated } from "@/lib/events";
import { useSession } from "@/components/session";
import {
  executeDelegated,
  fetchDelegatedReady,
  fetchPlan,
  fetchPlanBoost,
  fetchUserVotePlan,
  planIncludesDelegatedVote,
  signableTransactions,
  type DelegatedReady,
  type DelegatedVoteResult,
  type PlanResponse,
  type UnsignedTx,
} from "@/lib/agent-plan";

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
      logs: logs as Parameters<typeof parseEventLogs>[0]["logs"],
    });
    const id = parsed[0]?.args?.tokenId;
    return id == null ? undefined : Number(id);
  } catch {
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
  amountMezo,
}: {
  intent: string;
  amountBtc: number;
  amountMezo: number;
}) {
  const { address, isConnected, chain } = useAccount();
  const { user, checked, start, busy: signingIn } = useSession();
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
  const [lastMezoTokenId, setLastMezoTokenId] = useState<number | undefined>();
  const [lastBtcTokenId, setLastBtcTokenId] = useState<number | undefined>();
  const [voteRetrying, setVoteRetrying] = useState(false);
  const [userVoteBusy, setUserVoteBusy] = useState(false);
  const [readiness, setReadiness] = useState<DelegatedReady | null>(null);
  const [readinessError, setReadinessError] = useState<string | null>(null);

  const wrongChain = isConnected && chain?.id !== MEZO_CHAIN_ID;

  useEffect(() => {
    if (!address || wrongChain || !user) {
      setReadiness(null);
      setReadinessError(null);
      return;
    }
    const controller = new AbortController();
    fetchDelegatedReady({
      vote: true,
      userAddress: address,
      signal: controller.signal,
    })
      .then(setReadiness)
      .catch((e) => {
        if (e instanceof Error && e.name !== "AbortError") {
          setReadinessError(e.message);
        }
      });
    return () => controller.abort();
  }, [address, wrongChain, user]);

  const handlePlan = useCallback(async () => {
    if (!address || !user) return;
    setPhase("planning");
    setError(null);
    setPlan(null);
    setVote(null);
    setVoteError(null);
    setLastMezoTokenId(undefined);
    setLastBtcTokenId(undefined);
    try {
      const result = await fetchPlan({
        intent,
        amountBtc,
        amountMezo,
        userAddress: address,
      });
      setPlan(result);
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
  }, [address, intent, amountBtc, amountMezo, user]);

  const update = useCallback((index: number, patch: Partial<TxState>) => {
    setTxs((prev) => prev.map((t, i) => (i === index ? { ...t, ...patch } : t)));
  }, []);

  const castDelegatedVote = useCallback(
    async (mezoTokenId?: number, pokeOnly = false, btcTokenId?: number) => {
      if (!address || !plan) return;
      setVoteRetrying(true);
      setPhase("delegating");
      setVoteError(null);
      try {
        setVote(
          await executeDelegated({
            userAddress: address,
            tokenId: mezoTokenId,
            veBtcTokenId: btcTokenId,
            pokeOnly,
          }),
        );
      } catch (e) {
        setVoteError(e instanceof Error ? e.message : "delegated vote failed");
      } finally {
        setVoteRetrying(false);
      }
      setPhase("done");
      notifyPositionsUpdated();
    },
    [address, plan],
  );

  const signVoteYourself = useCallback(async () => {
    if (!address || lastMezoTokenId == null) return;
    setUserVoteBusy(true);
    setVoteError(null);
    try {
      const votePlan = await fetchUserVotePlan({
        userAddress: address,
        tokenId: lastMezoTokenId,
        veBtcTokenId: lastBtcTokenId,
      });
      const hashes: `0x${string}`[] = [];
      for (const tx of votePlan.transactions) {
        const hash = await sendTransactionAsync({
          chainId: tx.chainId,
          to: tx.to,
          data: tx.data,
          value: BigInt(tx.value),
        });
        const receipt = await waitForTransactionReceipt(config, { hash });
        if (receipt.status === "reverted") {
          throw new Error(`${tx.label} reverted on-chain`);
        }
        hashes.push(hash);
      }
      setVote({
        token_id: votePlan.token_id,
        ve_btc_token_id: votePlan.ve_btc_token_id,
        weight_wei: votePlan.weight_wei,
        gauge_name: null,
        gauge_address: votePlan.gauge,
        gauge_reason: votePlan.gauge_reason,
        tx_hash: hashes[0],
        poke_boost_tx_hash: hashes.length > 2 ? hashes[1] : null,
        poke_tx_hash: hashes.length > 1 ? hashes[hashes.length - 1] : null,
        poke_error: null,
        block_number: null,
        explorer_url: explorerTxUrl(hashes[0]),
      });
    } catch (e) {
      setVoteError(e instanceof Error ? e.message : "user-signed vote failed");
    } finally {
      setUserVoteBusy(false);
      notifyPositionsUpdated();
    }
  }, [address, lastMezoTokenId, lastBtcTokenId, sendTransactionAsync, config]);

  const handleSign = useCallback(async () => {
    setPhase("signing");
    setError(null);

    let mezoTokenId: number | undefined;
    let btcTokenId: number | undefined =
      plan?.chain_snapshot.operator_newest_token_id ?? undefined;

    for (let i = 0; i < txs.length; i += 1) {
      const entry = txs[i];
      try {
        update(i, { status: "signing", error: undefined });
        const hash = await sendTransactionAsync({
          chainId: entry.tx.chainId,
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
        if (entry.action === "lock_btc") {
          btcTokenId = tokenIdFromReceipt(receipt.logs) ?? btcTokenId;
        }
        update(i, { status: "done" });
      } catch (e) {
        const message = e instanceof Error ? e.message : "transaction failed";
        update(i, { status: "failed", error: message });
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

    setLastMezoTokenId(mezoTokenId);
    setLastBtcTokenId(btcTokenId);

    // Both networks need this: the agent is authorised by an ERC721 approve of the
    // veMEZO position, which can only be built once the lock receipt reveals its token
    // id. Gating it to mainnet left testnet users signing a setAllowedManager that
    // always reverted.
    if (address && mezoTokenId != null && btcTokenId != null) {
      try {
        const boost = await fetchPlanBoost({
          userAddress: address,
          veBtcTokenId: btcTokenId,
          veMezoTokenId: mezoTokenId,
        });
        const extras: TxState[] = boost.transactions.map((tx) => ({
          tx,
          action: "boost_setup",
          rationale:
            "Create the boost gauge if missing, then approve the agent to vote.",
          status: "pending",
        }));
        const syncExtras = (next: TxState[]) => {
          setTxs((prev) => [
            ...prev.filter((t) => t.action !== "boost_setup"),
            ...next.map((t) => ({ ...t })),
          ]);
        };
        syncExtras(extras);
        for (let i = 0; i < extras.length; i += 1) {
          extras[i] = { ...extras[i], status: "signing", error: undefined };
          syncExtras(extras);
          try {
            const hash = await sendTransactionAsync({
              chainId: extras[i].tx.chainId,
              to: extras[i].tx.to,
              data: extras[i].tx.data,
              value: BigInt(extras[i].tx.value),
            });
            extras[i] = { ...extras[i], status: "confirming", hash };
            syncExtras(extras);
            const receipt = await waitForTransactionReceipt(config, { hash });
            if (receipt.status === "reverted") {
              throw new Error(`${extras[i].tx.label} reverted on-chain`);
            }
            extras[i] = { ...extras[i], status: "done", hash };
            syncExtras(extras);
          } catch (e) {
            const message = e instanceof Error ? e.message : "transaction failed";
            extras[i] = { ...extras[i], status: "failed", error: message };
            syncExtras(extras);
            setError(message);
            setPhase("review");
            return;
          }
        }
      } catch (e) {
        const message = e instanceof Error ? e.message : "could not build boost setup";
        setError(message);
        setPhase("review");
        return;
      }
    }

    if (planIncludesDelegatedVote(plan?.plan ?? [])) {
      await castDelegatedVote(mezoTokenId, false, btcTokenId);
    } else {
      setPhase("done");
      notifyPositionsUpdated();
    }
  }, [txs, sendTransactionAsync, config, update, plan, castDelegatedVote, address]);

  const agentSteps = useMemo(
    () => plan?.plan.filter((s) => s.signer === "agent") ?? [],
    [plan],
  );

  const includesMezoLock = useMemo(
    () => txs.some((t) => t.action === "lock_mezo"),
    [txs],
  );

  if (!isConnected) {
    return (
      <div className="mezo-card px-8 py-6 text-sm text-[#737373]">
        Connect your wallet to plan a run you sign yourself.
      </div>
    );
  }

  if (!checked) {
    return (
      <div className="mezo-card px-8 py-6 text-sm text-[#737373]">
        Loading session…
      </div>
    );
  }

  if (!user) {
    return (
      <div className="mezo-card px-8 py-6">
        <h3 className="text-base font-semibold text-black">Sign in first</h3>
        <p className="mt-2 text-sm text-[#737373]">
          The user-owned path needs a signed session so the agent knows whose wallet to
          plan for and can cast the delegated vote afterward.
        </p>
        <button
          type="button"
          onClick={() => start()}
          disabled={signingIn}
          className="mt-4 rounded-2xl bg-black px-5 py-2.5 text-sm font-medium text-white disabled:opacity-50"
        >
          {signingIn ? "Check your wallet…" : "Sign in"}
        </button>
      </div>
    );
  }

  const agentNotReady = readiness !== null && !readiness.ready;

  return (
    <div className="mezo-card px-8 py-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold text-black">Sign it yourself</h3>
          <p className="mt-1 text-sm text-[#737373]">
            The agent plans; your wallet signs. Positions are minted to you. On
            testnet the agent is an allowed manager; on mainnet you approve the
            voting NFT so it can vote (that approval can also transfer the NFT).
          </p>
        </div>
        {wrongChain ? (
          <button
            onClick={() => switchChain({ chainId: MEZO_CHAIN_ID })}
            disabled={switching}
            className="rounded-2xl bg-[#e91e63] px-5 py-2.5 text-sm font-medium text-white disabled:opacity-50"
          >
            {switching ? "Switching…" : `Switch to Mezo ${MEZO_NETWORK.name}`}
          </button>
        ) : (
          <button
            onClick={handlePlan}
            disabled={
              phase === "planning" ||
              phase === "signing" ||
              agentNotReady ||
              readiness === null
            }
            className="rounded-2xl bg-black px-5 py-2.5 text-sm font-medium text-white disabled:opacity-50"
            title={
              agentNotReady
                ? "Agent is not ready for delegated votes"
                : readiness === null
                  ? "Checking agent readiness…"
                  : undefined
            }
          >
            {phase === "planning"
              ? "Planning…"
              : readiness === null
                ? "Checking…"
                : plan
                  ? "Re-plan"
                  : "Build plan"}
          </button>
        )}
      </div>

      {readinessError && (
        <div className="mt-4 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          Agent readiness check failed: {readinessError}
        </div>
      )}

      {readiness && !readiness.ready && (
        <div className="mt-4 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          <p className="font-medium">Agent not ready for delegated votes</p>
          <ul className="mt-2 list-inside list-disc text-xs">
            {readiness.issues.map((issue) => (
              <li key={issue}>{issue}</li>
            ))}
          </ul>
        </div>
      )}

      {readiness?.ready && readiness.gauge_preview?.gauge && (
        <p className="mt-4 text-xs text-[#737373]">
          Boost gauge preview: {readiness.gauge_preview.reason}
        </p>
      )}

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

          {includesMezoLock && (
            <p className="mt-3 rounded-2xl bg-[#fafafa] px-4 py-3 text-xs text-[#525252]">
              This plan locks {amountMezo} MEZO. Your wallet needs that balance plus
              gas (BTC on Mezo).
            </p>
          )}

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
                      href={explorerTxUrl(entry.hash)}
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
                    {s.action.replace(/_/g, " ")}: {s.rationale}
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
              {plan.manager_address && !MEZO_NETWORK.isMainnet ? (
                <>
                  , with{" "}
                  <span className="font-mono text-xs">
                    {plan.manager_address.slice(0, 6)}…
                    {plan.manager_address.slice(-4)}
                  </span>{" "}
                  authorised to vote on them.
                </>
              ) : MEZO_NETWORK.isMainnet ? (
                ", with the agent approved to vote (you can revoke that NFT approval anytime)."
              ) : (
                "."
              )}
              {vote && (
                <div className="mt-2 space-y-1">
                  <p>
                    Agent voted with veMEZO #{vote.token_id}
                    {vote.gauge_name ? ` on ${vote.gauge_name}` : ""}.{" "}
                    <a
                      href={vote.explorer_url}
                      target="_blank"
                      rel="noreferrer"
                      className="font-mono text-xs underline"
                    >
                      vote {vote.tx_hash.slice(0, 10)}…{vote.tx_hash.slice(-8)}
                    </a>
                  </p>
                  {vote.poke_boost_tx_hash && (
                    <p>
                      Boost applied (pokeBoost).{" "}
                      <a
                        href={explorerTxUrl(vote.poke_boost_tx_hash as `0x${string}`)}
                        target="_blank"
                        rel="noreferrer"
                        className="font-mono text-xs underline"
                      >
                        pokeBoost {vote.poke_boost_tx_hash.slice(0, 10)}…
                        {vote.poke_boost_tx_hash.slice(-8)}
                      </a>
                    </p>
                  )}
                  {vote.poke_tx_hash && (
                    <p>
                      Votes refreshed (poke).{" "}
                      <a
                        href={explorerTxUrl(vote.poke_tx_hash as `0x${string}`)}
                        target="_blank"
                        rel="noreferrer"
                        className="font-mono text-xs underline"
                      >
                        poke {vote.poke_tx_hash.slice(0, 10)}…
                        {vote.poke_tx_hash.slice(-8)}
                      </a>
                    </p>
                  )}
                  {vote.poke_error && (
                    <p className="text-amber-800">
                      Vote landed but poke failed: {vote.poke_error}
                    </p>
                  )}
                  {vote.poke_error && (
                    <button
                      type="button"
                      onClick={() =>
                        castDelegatedVote(vote.token_id, true, lastBtcTokenId)
                      }
                      disabled={voteRetrying}
                      className="mt-2 rounded-xl bg-amber-900 px-4 py-2 text-xs font-medium text-white disabled:opacity-50"
                    >
                      {voteRetrying ? "Poking…" : "Retry poke (apply boost)"}
                    </button>
                  )}
                </div>
              )}
            </div>
          )}

          {phase === "done" && voteError && (
            <div className="mt-3 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
              <p>
                Your positions are locked, but the agent could not cast the vote:{" "}
                {voteError}
              </p>
              {lastMezoTokenId == null && (
                <p className="mt-2 text-xs">
                  No veMEZO token id was read from the lock receipt. The agent may have
                  picked the wrong position. Retry with the token id from the explorer.
                </p>
              )}
              <div className="mt-3 flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() =>
                    castDelegatedVote(lastMezoTokenId, false, lastBtcTokenId)
                  }
                  disabled={voteRetrying || userVoteBusy}
                  className="rounded-xl bg-amber-900 px-4 py-2 text-xs font-medium text-white disabled:opacity-50"
                >
                  {voteRetrying ? "Retrying vote…" : "Retry agent vote"}
                </button>
                {lastMezoTokenId != null && (
                  <button
                    type="button"
                    onClick={() => void signVoteYourself()}
                    disabled={voteRetrying || userVoteBusy}
                    className="rounded-xl border border-amber-900 px-4 py-2 text-xs font-medium text-amber-900 disabled:opacity-50"
                  >
                    {userVoteBusy ? "Sign in wallet…" : "Sign vote yourself (you pay gas)"}
                  </button>
                )}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
