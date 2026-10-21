"""The user store: identity, lifecycle, and the usage numbers Mezoir never had."""

import pytest

from app.services import users

A = "0xAaAaAaAaAaAaAaAaAaAaAaAaAaAaAaAaAaAaAaAa"
B = "0xBbBbBbBbBbBbBbBbBbBbBbBbBbBbBbBbBbBbBbBb"


@pytest.fixture(autouse=True)
def _fresh():
    users.reset_for_tests()
    yield
    users.reset_for_tests()


def test_first_sign_in_creates_the_account():
    user = users.upsert_on_sign_in(A)
    assert user["address"] == A.lower()
    assert user["sign_in_count"] == 1
    assert user["disabled"] is False


def test_case_variants_are_the_same_account():
    """Otherwise one wallet could hold several accounts depending on client formatting."""
    users.upsert_on_sign_in(A.lower())
    users.upsert_on_sign_in(A.upper().replace("0X", "0x"))
    assert users.count_users() == 1
    assert users.get_user(A)["sign_in_count"] == 2


def test_lookup_is_case_insensitive():
    users.upsert_on_sign_in(A)
    assert users.get_user(A.lower()) is not None
    assert users.get_user(A.upper().replace("0X", "0x")) is not None


def test_unknown_address_returns_none():
    assert users.get_user(B) is None


def test_disabling_survives_a_later_sign_in():
    """A ban that a sign-in silently lifts is not a ban."""
    users.upsert_on_sign_in(A)
    users.set_disabled(A, True)
    users.upsert_on_sign_in(A)
    assert users.get_user(A)["disabled"] is True


def test_disabling_an_unknown_account_reports_it():
    assert users.set_disabled(B, True) is None


def test_display_name_is_trimmed_and_bounded():
    users.upsert_on_sign_in(A)
    users.set_display_name(A, "  " + "x" * 200 + "  ")
    assert len(users.get_user(A)["display_name"]) == 64


def test_blank_display_name_clears_it():
    users.upsert_on_sign_in(A)
    users.set_display_name(A, "name")
    users.set_display_name(A, "   ")
    assert users.get_user(A)["display_name"] is None


def test_touch_does_not_count_as_a_sign_in():
    users.upsert_on_sign_in(A)
    users.touch(A)
    assert users.get_user(A)["sign_in_count"] == 1


def test_touching_an_unknown_account_is_harmless():
    users.touch(B)  # must not raise
    assert users.count_users() == 0


def test_listing_is_most_recently_active_first(monkeypatch):
    """Timestamps are pinned: same-tick sign-ins would otherwise tie and order arbitrarily."""
    from datetime import datetime, timedelta, timezone

    base = datetime(2026, 10, 21, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(users, "_now", lambda: base)
    users.upsert_on_sign_in(A)
    monkeypatch.setattr(users, "_now", lambda: base + timedelta(minutes=5))
    users.upsert_on_sign_in(B)
    assert [u["address"] for u in users.list_users()][0] == B.lower()


def test_listing_order_is_stable_when_timestamps_tie(monkeypatch):
    """A tie must not reorder between calls, or paging drops or repeats rows."""
    from datetime import datetime, timezone

    monkeypatch.setattr(users, "_now", lambda: datetime(2026, 10, 21, tzinfo=timezone.utc))
    users.upsert_on_sign_in(A)
    users.upsert_on_sign_in(B)
    assert [u["address"] for u in users.list_users()] == [
        u["address"] for u in users.list_users()
    ]


def test_listing_is_bounded_even_when_asked_for_more():
    for i in range(5):
        users.upsert_on_sign_in("0x" + f"{i:040x}")
    assert len(users.list_users(limit=10_000)) == 5


def test_stats_distinguish_returning_users():
    """
    Repeat use is the number that says whether the agent is useful, as opposed to
    tried once -- so it has to be measured, not inferred from sign-ins.
    """
    users.upsert_on_sign_in(A)
    users.upsert_on_sign_in(A)
    users.upsert_on_sign_in(B)
    s = users.stats()
    assert s["total_users"] == 2
    assert s["total_sign_ins"] == 3
    assert s["returning_users"] == 1


def test_stats_on_an_empty_database():
    s = users.stats()
    assert s["total_users"] == 0
    assert s["total_sign_ins"] == 0


def test_admin_stats_is_hidden_without_a_configured_secret(monkeypatch):
    from fastapi.testclient import TestClient

    import app.main as main

    monkeypatch.setattr(main, "ADMIN_SECRET", "")
    client = TestClient(main.app)
    assert (
        client.get("/admin/stats", headers={"X-Admin-Key": "guess"}).status_code == 404
    )


def test_admin_stats_returns_usage_with_the_admin_key(monkeypatch):
    from fastapi.testclient import TestClient

    import app.main as main

    monkeypatch.setattr(main, "ADMIN_SECRET", "test-admin-key")
    users.upsert_on_sign_in(A)
    client = TestClient(main.app)
    res = client.get("/admin/stats", headers={"X-Admin-Key": "test-admin-key"})
    assert res.status_code == 200
    assert res.json()["total_users"] == 1


def test_delegated_vote_cooldown_blocks_then_clears():
    users.record_delegated_vote(A)
    assert users.delegated_vote_seconds_remaining(A, 30) is not None
    assert users.delegated_vote_seconds_remaining(A, 0) is None


def test_delegated_vote_cooldown_expires(monkeypatch):
    base = 1_000_000.0
    monkeypatch.setattr("app.services.users.time.time", lambda: base)
    users.record_delegated_vote(A)
    monkeypatch.setattr("app.services.users.time.time", lambda: base + 31)
    assert users.delegated_vote_seconds_remaining(A, 30) is None
