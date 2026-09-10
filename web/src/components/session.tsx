import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { useAccount, useSignMessage } from "wagmi";

import {
  fetchMe,
  requestChallenge,
  signOut,
  storeToken,
  verifySignature,
  type SessionUser,
} from "@/lib/auth";

type SessionValue = {
  user: SessionUser | null;
  busy: boolean;
  checked: boolean;
  error: string | null;
  isConnected: boolean;
  address: `0x${string}` | undefined;
  start: () => Promise<void>;
  end: () => void;
};

const SessionContext = createContext<SessionValue | null>(null);

function useSessionState(): SessionValue {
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
      setError(/user rejected|denied/i.test(message) ? null : message);
    } finally {
      setBusy(false);
    }
  }, [address, signMessageAsync]);

  const end = useCallback(() => {
    signOut();
    setUser(null);
  }, []);

  return useMemo(
    () => ({ user, busy, checked, error, isConnected, address, start, end }),
    [user, busy, checked, error, isConnected, address, start, end],
  );
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const value = useSessionState();
  return (
    <SessionContext.Provider value={value}>{children}</SessionContext.Provider>
  );
}

export function useSession(): SessionValue {
  const ctx = useContext(SessionContext);
  if (!ctx) {
    throw new Error("useSession must be used within SessionProvider");
  }
  return ctx;
}
