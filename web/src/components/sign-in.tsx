import { useCallback, useEffect, useState } from "react";
import { useAccount, useSignMessage } from "wagmi";

import {
  fetchMe,
  requestChallenge,
  signOut,
  storeToken,
  verifySignature,
  type SessionUser,
} from "@/lib/auth";

/**
 * Sign-in state, shared by anything that needs to know who the user is.
 *
 * Connecting a wallet is not signing in: connection proves nothing to the agent, and
 * the agent has to know whose positions to serve. This is the step that turns a
 * connected address into an account.
 */
export function useSession() {
  const { address, isConnected } = useAccount();
  const { signMessageAsync } = useSignMessage();

  const [user, setUser] = useState<SessionUser | null>(null);
  const [busy, setBusy] = useState(false);
  const [checked, setChecked] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchMe()
      .then((me) => {
        if (!cancelled) setUser(me);
      })
      .finally(() => {
        if (!cancelled) setChecked(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // A session belongs to one address. Switching wallets must not leave the previous
  // user's session in place, or the app shows one wallet another wallet's data.
  useEffect(() => {
    if (user && address && user.address.toLowerCase() !== address.toLowerCase()) {
      signOut();
      setUser(null);
    }
  }, [address, user]);

  const start = useCallback(async () => {
    if (!address) return;
    setBusy(true);
    setError(null);
    try {
      const message = await requestChallenge(address);
      const signature = await signMessageAsync({ message });
      const { token, user: signedIn } = await verifySignature(address, signature);
      storeToken(token);
      setUser(signedIn);
    } catch (e) {
      const message = e instanceof Error ? e.message : "sign-in failed";
      // Rejecting the wallet prompt is a choice, not a fault worth shouting about.
      setError(/user rejected|denied/i.test(message) ? null : message);
    } finally {
      setBusy(false);
    }
  }, [address, signMessageAsync]);

  const end = useCallback(() => {
    signOut();
    setUser(null);
  }, []);

  return { user, busy, checked, error, isConnected, address, start, end };
}

export function SignInPanel() {
  const { user, busy, checked, error, isConnected, start, end } = useSession();

  if (!checked) return null;

  if (!isConnected) {
    return (
      <p className="text-sm text-[#737373]">
        Connect a wallet to sign in and see your own positions.
      </p>
    );
  }

  if (user) {
    return (
      <div className="flex flex-wrap items-center gap-3">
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
          onClick={start}
          disabled={busy}
          className="rounded-2xl bg-black px-5 py-2.5 text-sm font-medium text-white disabled:opacity-50"
        >
          {busy ? "Check your wallet…" : "Sign in"}
        </button>
        <span className="text-sm text-[#737373]">
          One signature. No transaction, no fee.
        </span>
      </div>
      {error && (
        <p className="text-sm text-red-600">{error}</p>
      )}
    </div>
  );
}
