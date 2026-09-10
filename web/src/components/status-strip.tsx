import { useEffect, useState } from "react";

import { AGENT_URL } from "@/lib/agent-url";
import { MEZO_NETWORK } from "@/lib/network";
import { useSession } from "@/components/session";

type AgentHealth = "checking" | "ready" | "degraded" | "down";

export function StatusStrip() {
  const { user, isConnected } = useSession();
  const [health, setHealth] = useState<AgentHealth>("checking");

  useEffect(() => {
    let cancelled = false;
    const run = async () => {
      try {
        const res = await fetch(`${AGENT_URL}/agent/ready`, {
          headers: { Accept: "application/json" },
        });
        if (!res.ok) throw new Error(String(res.status));
        const body = (await res.json()) as { ready?: boolean };
        if (!cancelled) setHealth(body.ready ? "ready" : "degraded");
      } catch {
        try {
          const ping = await fetch(`${AGENT_URL}/health`);
          if (!cancelled) setHealth(ping.ok ? "degraded" : "down");
        } catch {
          if (!cancelled) setHealth("down");
        }
      }
    };
    void run();
    const id = window.setInterval(run, 30000);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, []);

  const healthLabel =
    health === "ready"
      ? "Agent ready"
      : health === "degraded"
        ? "Agent degraded"
        : health === "down"
          ? "Agent unreachable"
          : "Checking agent";
  const healthDot =
    health === "ready"
      ? "bg-emerald-500"
      : health === "degraded"
        ? "bg-amber-500"
        : health === "down"
          ? "bg-red-500"
          : "bg-[#d4d4d4] animate-pulse";

  const sessionLabel = user
    ? "Signed in"
    : isConnected
      ? "Wallet connected"
      : "Not signed in";

  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl border border-[#e5e5e5] bg-white px-4 py-3 text-xs text-[#525252]">
      <span className="inline-flex items-center gap-1.5">
        <span className="h-1.5 w-1.5 rounded-full bg-black" aria-hidden />
        Mezo {MEZO_NETWORK.name} · {MEZO_NETWORK.chainId}
      </span>
      <span className="text-[#e5e5e5]">·</span>
      <span className="inline-flex items-center gap-1.5">
        <span className={`h-1.5 w-1.5 rounded-full ${healthDot}`} aria-hidden />
        {healthLabel}
      </span>
      <span className="text-[#e5e5e5]">·</span>
      <span>{sessionLabel}</span>
    </div>
  );
}
