import { AGENT_URL } from "@/lib/agent-url";

/**
 * Wallet sign-in.
 *
 * The wallet is the identity, so there is no password to store. The agent issues a
 * challenge, the wallet signs it, and the agent returns a session token.
 *
 * The token is kept in localStorage: it is a bearer credential, so this trades some
 * XSS exposure for surviving a page reload. An httpOnly cookie would be stronger, but
 * the agent is on a different origin from the app and third-party cookies are
 * unreliable — worth revisiting if the two ever share a domain.
 */

const TOKEN_KEY = "mezoir.session";

export interface SessionUser {
  address: string;
  created_at: string | null;
  last_seen_at: string | null;
  sign_in_count: number;
  display_name: string | null;
  disabled: boolean;
}

export function storedToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_KEY);
  } catch {
    // Private windows and blocked site data throw on access.
    return null;
  }
}

export function storeToken(token: string | null): void {
  try {
    if (token === null) window.localStorage.removeItem(TOKEN_KEY);
    else window.localStorage.setItem(TOKEN_KEY, token);
  } catch {
    // Sign-in still works for this page load without persistence.
  }
}

export function authHeaders(): Record<string, string> {
  const token = storedToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function readError(res: Response, fallback: string): Promise<string> {
  try {
    const body = await res.json();
    if (body?.detail) return String(body.detail);
  } catch {
    // Non-JSON body; keep the fallback.
  }
  return fallback;
}

/** Ask the agent for a challenge to sign. */
export async function requestChallenge(address: string): Promise<string> {
  const res = await fetch(`${AGENT_URL}/auth/nonce`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ address }),
  });
  if (!res.ok) throw new Error(await readError(res, "could not start sign-in"));
  return (await res.json()).message as string;
}

/** Exchange a signed challenge for a session. */
export async function verifySignature(
  address: string,
  signature: string,
): Promise<{ token: string; user: SessionUser }> {
  const res = await fetch(`${AGENT_URL}/auth/verify`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ address, signature }),
  });
  if (!res.ok) throw new Error(await readError(res, "sign-in failed"));
  const body = await res.json();
  return { token: body.token as string, user: body.user as SessionUser };
}

/**
 * The signed-in user, or null.
 *
 * A rejected token is cleared rather than kept: leaving an expired one in place makes
 * every later request fail in a way that looks like the app is broken.
 */
export async function fetchMe(): Promise<SessionUser | null> {
  const token = storedToken();
  if (!token) return null;
  const res = await fetch(`${AGENT_URL}/auth/me`, { headers: authHeaders() });
  if (res.status === 401) {
    storeToken(null);
    return null;
  }
  if (!res.ok) return null;
  return (await res.json()) as SessionUser;
}

export function signOut(): void {
  storeToken(null);
}
