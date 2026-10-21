"""
User accounts.

Until now Mezoir had exactly one identity — the shared operator wallet — and every read
was scoped to it, so the dashboard showed one wallet's positions to whoever loaded the
page. This is the store that makes "which user is this?" answerable.

A user *is* a wallet address. There are no passwords: the address is the primary key,
proven by signature (see `auth.py`). Addresses are stored lowercase because checksum
casing is presentational — the same wallet must never be able to create two accounts by
varying case.

`DATABASE_URL` picks the backend and defaults to a local SQLite file, so Postgres in
production is a config flip rather than a code change. On a container with an ephemeral
filesystem the SQLite default will lose accounts on redeploy, which `configured_backend`
exists to let the caller warn about.
"""

import os
import time
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    Integer,
    String,
    create_engine,
    func,
    select,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

DATABASE_URL = os.getenv("DATABASE_URL", "").strip() or "sqlite:///./mezoir.db"


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    address: Mapped[str] = mapped_column(String(42), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Sign-in count is the one usage number that needs no analytics vendor, and the
    # product currently has no way at all to answer "how many people used this".
    sign_in_count: Mapped[int] = mapped_column(Integer, default=0)
    display_name: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    # Disabled users keep their history and positions; they just cannot obtain a
    # session. Deleting a row would not remove anything on-chain anyway.
    disabled: Mapped[bool] = mapped_column(Boolean, default=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "address": self.address,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "last_seen_at": (
                self.last_seen_at.isoformat() if self.last_seen_at else None
            ),
            "sign_in_count": self.sign_in_count,
            "display_name": self.display_name,
            "disabled": self.disabled,
        }


class AuthChallenge(Base):
    """Single-use sign-in challenge. Shared via DATABASE_URL so every worker sees it."""

    __tablename__ = "auth_challenges"

    address: Mapped[str] = mapped_column(String(42), primary_key=True)
    nonce: Mapped[str] = mapped_column(String(64))
    issued_at: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[int] = mapped_column(Integer)
    message: Mapped[str] = mapped_column(String(1024))


class DelegatedVoteCooldown(Base):
    """Per-user throttle for /agent/execute_delegated. Shared across replicas."""

    __tablename__ = "delegated_vote_cooldowns"

    address: Mapped[str] = mapped_column(String(42), primary_key=True)
    voted_at: Mapped[float] = mapped_column(Float)


_engine = None


def engine():
    global _engine
    if _engine is None:
        kwargs: dict[str, Any] = {"future": True}
        if DATABASE_URL.startswith("sqlite"):
            # FastAPI serves requests on a threadpool; the default SQLite connection
            # refuses use from another thread.
            kwargs["connect_args"] = {"check_same_thread": False}
        _engine = create_engine(DATABASE_URL, **kwargs)
        Base.metadata.create_all(_engine)
    return _engine


def configured_backend() -> str:
    """`sqlite` or `postgresql` etc., for a startup warning about durability."""
    return DATABASE_URL.split(":", 1)[0].split("+", 1)[0]


def normalize(address: str) -> str:
    """
    Storage form of an address: lowercase.

    Checksum casing is presentational. Storing it as given would let the same wallet
    hold two accounts depending on how the client happened to format it.
    """
    return address.strip().lower()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def get_user(address: str) -> Optional[dict[str, Any]]:
    key = normalize(address)
    with Session(engine()) as session:
        user = session.get(User, key)
        return user.to_dict() if user else None


def upsert_on_sign_in(address: str) -> dict[str, Any]:
    """
    Record a successful sign-in, creating the account on first sight.

    Called only after a signature has been verified — this function trusts its caller
    about identity and does no verification of its own.
    """
    key = normalize(address)
    now = _now()
    for attempt in (1, 2):
        with Session(engine()) as session:
            user = session.get(User, key)
            if user is None:
                session.add(
                    User(
                        address=key,
                        created_at=now,
                        last_seen_at=now,
                        sign_in_count=1,
                        disabled=False,
                    )
                )
            else:
                user.last_seen_at = now
                user.sign_in_count = (user.sign_in_count or 0) + 1
            try:
                session.commit()
            except IntegrityError:
                # Two first sign-ins for one address raced -- two tabs, or a
                # double-click. The row now exists, so re-read and count it rather
                # than failing a sign-in whose signature was perfectly valid.
                session.rollback()
                if attempt == 1:
                    continue
                raise
            return session.get(User, key).to_dict()
    raise RuntimeError("unreachable")


def touch(address: str) -> None:
    """Update last_seen_at without counting another sign-in."""
    key = normalize(address)
    with Session(engine()) as session:
        user = session.get(User, key)
        if user is not None:
            user.last_seen_at = _now()
            session.commit()


def is_disabled(address: str) -> bool:
    user = get_user(address)
    return bool(user and user["disabled"])


def set_disabled(address: str, disabled: bool) -> Optional[dict[str, Any]]:
    key = normalize(address)
    with Session(engine()) as session:
        user = session.get(User, key)
        if user is None:
            return None
        user.disabled = disabled
        session.commit()
        return user.to_dict()


def set_display_name(address: str, name: Optional[str]) -> Optional[dict[str, Any]]:
    key = normalize(address)
    with Session(engine()) as session:
        user = session.get(User, key)
        if user is None:
            return None
        user.display_name = (name or "").strip()[:64] or None
        session.commit()
        return user.to_dict()


def list_users(limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
    """Most recently active first."""
    with Session(engine()) as session:
        rows = session.scalars(
            select(User)
            # Address breaks ties: two sign-ins inside one clock tick are common on
            # Windows (~15ms resolution) and an arbitrary order makes paging drop or
            # repeat rows between requests.
            .order_by(User.last_seen_at.desc(), User.address.asc())
            .limit(max(1, min(limit, 200)))
            .offset(max(0, offset))
        ).all()
        return [row.to_dict() for row in rows]


def count_users() -> int:
    with Session(engine()) as session:
        return int(session.scalar(select(func.count()).select_from(User)) or 0)


def stats() -> dict[str, Any]:
    """
    Headline usage. This is the first real answer Mezoir has to "how many people used
    it" — every number to date came from one operator wallet.
    """
    with Session(engine()) as session:
        total = int(session.scalar(select(func.count()).select_from(User)) or 0)
        disabled = int(
            session.scalar(
                select(func.count()).select_from(User).where(User.disabled.is_(True))
            )
            or 0
        )
        sign_ins = int(session.scalar(select(func.sum(User.sign_in_count))) or 0)
        returning = int(
            session.scalar(
                select(func.count())
                .select_from(User)
                .where(User.sign_in_count > 1)
            )
            or 0
        )
    return {
        "total_users": total,
        "disabled_users": disabled,
        "total_sign_ins": sign_ins,
        "returning_users": returning,
        "backend": configured_backend(),
    }


def count_auth_challenges() -> int:
    with Session(engine()) as session:
        return int(session.scalar(select(func.count()).select_from(AuthChallenge)) or 0)


def purge_auth_challenges_expired() -> int:
    now = int(time.time())
    with Session(engine()) as session:
        stale = session.scalars(
            select(AuthChallenge).where(AuthChallenge.expires_at < now)
        ).all()
        for row in stale:
            session.delete(row)
        session.commit()
        return len(stale)


def evict_oldest_auth_challenge() -> None:
    with Session(engine()) as session:
        row = session.scalar(
            select(AuthChallenge).order_by(AuthChallenge.issued_at.asc()).limit(1)
        )
        if row is not None:
            session.delete(row)
            session.commit()


def put_auth_challenge(
    address: str,
    *,
    nonce: str,
    issued_at: int,
    expires_at: int,
    message: str,
) -> None:
    key = normalize(address)
    with Session(engine()) as session:
        row = session.get(AuthChallenge, key)
        if row is None:
            session.add(
                AuthChallenge(
                    address=key,
                    nonce=nonce,
                    issued_at=issued_at,
                    expires_at=expires_at,
                    message=message,
                )
            )
        else:
            row.nonce = nonce
            row.issued_at = issued_at
            row.expires_at = expires_at
            row.message = message
        session.commit()


def consume_auth_challenge(address: str) -> Optional[dict[str, Any]]:
    """Remove and return the pending challenge for this address, if any."""
    key = normalize(address)
    with Session(engine()) as session:
        row = session.get(AuthChallenge, key)
        if row is None:
            return None
        data = {
            "address": row.address,
            "nonce": row.nonce,
            "issued_at": row.issued_at,
            "expires_at": row.expires_at,
            "message": row.message,
        }
        session.delete(row)
        session.commit()
        return data


def delegated_vote_seconds_remaining(
    address: str, cooldown_seconds: int
) -> Optional[int]:
    """
    Seconds left before another delegated vote is allowed, or None if clear.

    Expired rows are deleted on read so the table does not grow without bound.
    """
    if cooldown_seconds <= 0:
        return None
    key = normalize(address)
    now = time.time()
    with Session(engine()) as session:
        row = session.get(DelegatedVoteCooldown, key)
        if row is None:
            return None
        remaining = cooldown_seconds - int(now - row.voted_at)
        if remaining <= 0:
            session.delete(row)
            session.commit()
            return None
        return remaining


def record_delegated_vote(address: str) -> None:
    """Mark a delegated vote as in-flight. Recorded before broadcast."""
    key = normalize(address)
    now = time.time()
    with Session(engine()) as session:
        row = session.get(DelegatedVoteCooldown, key)
        if row is None:
            session.add(DelegatedVoteCooldown(address=key, voted_at=now))
        else:
            row.voted_at = now
        session.commit()


def clear_delegated_vote_cooldown(address: str) -> None:
    """Drop cooldown after a failed vote so the caller can retry."""
    key = normalize(address)
    with Session(engine()) as session:
        row = session.get(DelegatedVoteCooldown, key)
        if row is not None:
            session.delete(row)
            session.commit()


def reset_for_tests() -> None:
    """Drop and recreate every table. Only for tests."""
    Base.metadata.drop_all(engine())
    Base.metadata.create_all(engine())
