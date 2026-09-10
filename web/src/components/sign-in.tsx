import { useSession } from "@/components/session";

export function SignInPanel() {
  const { user, busy, checked, error, isConnected, start, end } = useSession();

  if (!checked) {
    return <p className="text-sm text-[#737373]">Checking session…</p>;
  }

  if (!isConnected) {
    return (
      <p className="text-sm text-[#737373]">
        Connect a wallet, then sign in to load your positions and run the agent.
      </p>
    );
  }

  if (user) {
    return (
      <div className="flex flex-wrap items-center gap-3">
        <span className="inline-flex h-2 w-2 rounded-full bg-emerald-500" aria-hidden />
        <span className="text-sm text-[#525252]">
          Signed in as{" "}
          <span className="font-mono text-xs text-black">
            {user.display_name ??
              `${user.address.slice(0, 6)}…${user.address.slice(-4)}`}
          </span>
        </span>
        {user.sign_in_count > 1 && (
          <span className="rounded-full bg-[#f5f5f5] px-2.5 py-0.5 text-xs text-[#737373]">
            visit {user.sign_in_count}
          </span>
        )}
        <button
          type="button"
          onClick={end}
          className="text-sm text-[#737373] underline hover:text-black"
        >
          Sign out
        </button>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={() => void start()}
          disabled={busy}
          className="mezo-cta-primary px-5 py-2.5 text-sm font-medium disabled:opacity-50"
        >
          {busy ? "Check your wallet…" : "Sign in"}
        </button>
        <span className="text-sm text-[#737373]">
          One signature. No transaction, no fee.
        </span>
      </div>
      {error && <p className="text-sm text-red-600">{error}</p>}
    </div>
  );
}
