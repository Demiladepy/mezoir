"""
First-party usage events.

Mezoir has never been able to answer "how many people used this". Every figure in
every report so far came from one operator wallet, because the frontend carries no
analytics at all. This is the smallest thing that fixes that: an events table in the
database we already run, with no vendor, no account and no third-party script.

Two rules it has to keep:

- **Recording must never break a request.** Every failure here is swallowed. An
  analytics outage that takes down the agent would be a far worse bug than the missing
  numbers it was added to supply.
- **Addresses are the only identifier, and they are already public.** No IPs, no user
  agents, no fingerprints. A wallet address is pseudonymous and the user handed it to
  us; anything beyond that would be collecting more than the product needs.
"""

import json
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import DateTime, Integer, String, Text, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.services.users import Base, engine, normalize

# Named here rather than passed as free strings, so a typo cannot quietly create a
# second event name that splits a funnel in half.
PLAN_BUILT = "plan_built"
PLAN_FAILED = "plan_failed"
VOTE_CAST = "vote_cast"
VOTE_FAILED = "vote_failed"
SIGN_IN = "sign_in"
RUN_STARTED = "run_started"


class Event(Base):
    __tablename__ = "usage_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(48), index=True)
    address: Mapped[Optional[str]] = mapped_column(String(42), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    # Small JSON blob: token ids, gauge, error text. Never credentials.
    detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    def to_dict(self) -> dict[str, Any]:
        parsed: Any = None
        if self.detail:
            try:
                parsed = json.loads(self.detail)
            except ValueError:
                parsed = self.detail
        return {
            "name": self.name,
            "address": self.address,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "detail": parsed,
        }


def record(name: str, address: Optional[str] = None, **detail: Any) -> None:
    """
    Record one event. Never raises.

    Callers sit on request paths that matter; a failure to count something must not
    turn into a failure to do it.
    """
    try:
        payload = json.dumps(detail, default=str)[:2000] if detail else None
        with Session(engine()) as session:
            session.add(
                Event(
                    name=name,
                    address=normalize(address) if address else None,
                    created_at=datetime.now(timezone.utc),
                    detail=payload,
                )
            )
            session.commit()
    except Exception as e:  # noqa: BLE001 - deliberate: analytics must not propagate
        print(f"analytics.record({name}) failed, continuing: {e}")


def counts() -> dict[str, int]:
    """How many of each event, all time."""
    try:
        with Session(engine()) as session:
            rows = session.execute(
                select(Event.name, func.count()).group_by(Event.name)
            ).all()
            return {name: int(n) for name, n in rows}
    except Exception as e:
        print(f"analytics.counts failed: {e}")
        return {}


def distinct_wallets(name: Optional[str] = None) -> int:
    """Distinct addresses, optionally for one event."""
    try:
        with Session(engine()) as session:
            stmt = select(func.count(func.distinct(Event.address))).where(
                Event.address.is_not(None)
            )
            if name:
                stmt = stmt.where(Event.name == name)
            return int(session.scalar(stmt) or 0)
    except Exception as e:
        print(f"analytics.distinct_wallets failed: {e}")
        return 0


def funnel() -> dict[str, Any]:
    """
    Wallets reaching each stage, which is the shape worth reporting.

    Counting events alone would let one enthusiastic wallet look like traction; what a
    grant reviewer should see is how many distinct people got how far.
    """
    return {
        "signed_in": distinct_wallets(SIGN_IN),
        "planned": distinct_wallets(PLAN_BUILT),
        "voted": distinct_wallets(VOTE_CAST),
    }


def recent(limit: int = 20) -> list[dict[str, Any]]:
    try:
        with Session(engine()) as session:
            rows = session.scalars(
                select(Event).order_by(Event.created_at.desc()).limit(max(1, min(limit, 200)))
            ).all()
            return [row.to_dict() for row in rows]
    except Exception as e:
        print(f"analytics.recent failed: {e}")
        return []


def summary() -> dict[str, Any]:
    """Everything the admin endpoint needs in one call."""
    event_counts = counts()
    return {
        "events": event_counts,
        "funnel": funnel(),
        "distinct_wallets": distinct_wallets(),
        "total_events": sum(event_counts.values()),
    }
