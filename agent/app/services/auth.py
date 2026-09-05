"""
Sign-in with an Ethereum wallet.

There are no passwords. The user proves they control an address by signing a
one-time challenge, and gets a session token back. This matches how people already use
the app — the wallet is connected before anything else happens — and it means Mezoir
never stores a credential that could leak.

What the challenge has to pin down, and why each part is load-bearing:

- a **nonce**, single-use, so a captured signature cannot be replayed into a new session
- an **expiry**, so a signature scraped from a log has a short window
- the **address**, so a signature for one wallet cannot open a session for another
- the **chain id** and **domain**, so a signature collected by another site, or for
  another network, is not valid here

Sessions are JWTs signed with `AUTH_SECRET`. There is deliberately no default secret:
a shipped constant would let anyone mint a token for any address, which is a total
authentication bypass. When it is unset a random one is generated at startup, so
development works and sessions simply do not survive a restart.

Challenges are stored in the database (`auth_challenges` via `DATABASE_URL`) so every
worker and replica shares the same pending nonces.
"""

import os
import secrets
import time
from dataclasses import dataclass
from typing import Any, Optional

import jwt
from eth_account import Account
from eth_account.messages import encode_defunct

from app.services import network, users

SESSION_TTL_SECONDS = int(os.getenv("AUTH_SESSION_TTL_SECONDS", str(7 * 24 * 3600)))
NONCE_TTL_SECONDS = int(os.getenv("AUTH_NONCE_TTL_SECONDS", "300"))
AUTH_DOMAIN = os.getenv("AUTH_DOMAIN", "mezoir").strip() or "mezoir"
_ALGORITHM = "HS256"


class AuthError(Exception):
    """Sign-in failed. The message is safe to show a user."""


def _secret() -> str:
    configured = os.getenv("AUTH_SECRET", "").strip()
    if configured:
        return configured
    # No fixed fallback: a shipped default secret is an authentication bypass, since
    # anyone holding it can mint a session for any address.
    global _ephemeral_secret
    if _ephemeral_secret is None:
        _ephemeral_secret = secrets.token_hex(32)
        print(
            "AUTH_SECRET is not set; generated an ephemeral one. Sessions will not "
            "survive a restart. Set AUTH_SECRET in production."
        )
    return _ephemeral_secret


_ephemeral_secret: Optional[str] = None


@dataclass(frozen=True)
class Challenge:
    address: str
    nonce: str
    issued_at: int
    expires_at: int
    message: str


# /auth/nonce needs no credentials and an address is just 20 random bytes, so without
# a ceiling a caller can mint entries until the process is killed. Expired challenges
# are swept on every issue, and the cap bounds the worst case regardless.
MAX_PENDING_CHALLENGES = int(os.getenv("AUTH_MAX_PENDING_CHALLENGES", "10000"))


def build_message(address: str, nonce: str, issued_at: int, expires_at: int) -> str:
    """
    The exact text the wallet signs.

    Written to be readable in a wallet prompt: someone approving this should be able to
    see what they are agreeing to, which is the point of the format.
    """
    chain_id = network.get_network().chain_id
    return (
        f"{AUTH_DOMAIN} wants you to sign in with your Ethereum account:\n"
        f"{address}\n\n"
        "Sign in to Mezoir. This request will not trigger a transaction or cost any "
        "fees.\n\n"
        f"Chain ID: {chain_id}\n"
        f"Nonce: {nonce}\n"
        f"Issued At: {issued_at}\n"
        f"Expires At: {expires_at}"
    )


def _row_to_challenge(row: dict[str, Any], checksum: str) -> Challenge:
    return Challenge(
        address=checksum,
        nonce=row["nonce"],
        issued_at=row["issued_at"],
        expires_at=row["expires_at"],
        message=row["message"],
    )


def create_challenge(address: str) -> Challenge:
    """Issue a single-use challenge for this address."""
    checksum = _require_address(address)
    purge_expired()
    while pending_count() >= MAX_PENDING_CHALLENGES:
        # Drop the oldest rather than refuse: a full table would otherwise let an
        # attacker lock every legitimate user out of signing in.
        users.evict_oldest_auth_challenge()
    now = int(time.time())
    nonce = secrets.token_hex(16)
    expires_at = now + NONCE_TTL_SECONDS
    message = build_message(checksum, nonce, now, expires_at)
    users.put_auth_challenge(
        checksum,
        nonce=nonce,
        issued_at=now,
        expires_at=expires_at,
        message=message,
    )
    return Challenge(
        address=checksum,
        nonce=nonce,
        issued_at=now,
        expires_at=expires_at,
        message=message,
    )


def _require_address(address: str) -> str:
    from app.services import accounts

    checksum = accounts.normalize(address)
    if checksum is None:
        raise AuthError(f"not a valid address: {address}")
    return checksum


def verify_signature(address: str, signature: str) -> dict[str, Any]:
    """
    Check a signed challenge and return the signed-in user.

    Consumes the nonce whether or not verification succeeds, so a failed attempt cannot
    be retried against the same challenge.
    """
    checksum = _require_address(address)
    row = users.consume_auth_challenge(checksum)
    if row is None:
        raise AuthError("no sign-in request is pending for this address; request a new one")

    challenge = _row_to_challenge(row, checksum)

    if int(time.time()) > challenge.expires_at:
        raise AuthError("this sign-in request has expired; request a new one")

    try:
        recovered = Account.recover_message(
            encode_defunct(text=challenge.message), signature=signature
        )
    except Exception as e:
        raise AuthError(f"could not verify that signature: {e}") from e

    # Compare case-insensitively: recover_message returns checksummed, and clients vary.
    if recovered.lower() != checksum.lower():
        raise AuthError("that signature was produced by a different wallet")

    if users.is_disabled(checksum):
        raise AuthError("this account has been disabled")

    return users.upsert_on_sign_in(checksum)


def issue_token(address: str) -> str:
    checksum = _require_address(address)
    now = int(time.time())
    return jwt.encode(
        {
            "sub": checksum.lower(),
            "iat": now,
            "exp": now + SESSION_TTL_SECONDS,
            "iss": AUTH_DOMAIN,
        },
        _secret(),
        algorithm=_ALGORITHM,
    )


def read_token(token: str) -> str:
    """
    The address a session token belongs to.

    Raises AuthError for anything untrusted -- expired, tampered, wrong issuer, or
    signed with a different secret.
    """
    try:
        payload = jwt.decode(
            token,
            _secret(),
            algorithms=[_ALGORITHM],
            issuer=AUTH_DOMAIN,
            options={"require": ["exp", "sub", "iss"]},
        )
    except jwt.ExpiredSignatureError as e:
        raise AuthError("session expired; sign in again") from e
    except Exception as e:
        raise AuthError("invalid session") from e

    subject = payload.get("sub")
    if not subject:
        raise AuthError("invalid session")

    # Checked on every request, not just at sign-in: disabling an account has to take
    # effect immediately rather than whenever the token happens to expire.
    if users.is_disabled(subject):
        raise AuthError("this account has been disabled")

    return subject


def pending_count() -> int:
    """Outstanding challenges, for tests and diagnostics."""
    return users.count_auth_challenges()


def purge_expired() -> int:
    """Drop challenges nobody completed. Returns how many were removed."""
    return users.purge_auth_challenges_expired()
