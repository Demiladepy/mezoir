"""
Address resolution — decides whose positions a read is scoped to. Getting this wrong
shows one user another user's portfolio, so the fallback behaviour is pinned here.
"""

import pytest

from app.services import accounts
from conftest import OPERATOR, USER


class TestNormalize:
    def test_checksums_a_lowercase_address(self):
        assert accounts.normalize(USER.lower()) == accounts.normalize(USER.upper().replace("0X", "0x"))

    def test_tolerates_surrounding_whitespace(self):
        assert accounts.normalize(f"  {USER}  ") == accounts.normalize(USER)

    @pytest.mark.parametrize(
        "bad",
        [None, "", "   ", "not-an-address", "0x123", "0x" + "zz" * 20, OPERATOR[:-1]],
    )
    def test_rejects_invalid_input(self, bad):
        assert accounts.normalize(bad) is None


class TestResolveOwner:
    def test_prefers_the_supplied_address(self):
        assert accounts.resolve_owner(USER) == accounts.normalize(USER)

    def test_falls_back_to_operator_when_absent(self):
        assert accounts.resolve_owner(None) == accounts.normalize(OPERATOR)

    def test_falls_back_to_operator_when_invalid(self):
        """A malformed address must not resolve to nothing and read the wrong wallet."""
        assert accounts.resolve_owner("garbage") == accounts.normalize(OPERATOR)


class TestIsOperator:
    def test_true_for_the_operator_in_any_case(self):
        assert accounts.is_operator(OPERATOR.lower())

    def test_false_for_a_user_wallet(self):
        assert not accounts.is_operator(USER)

    def test_false_for_invalid_input(self):
        assert not accounts.is_operator("nonsense")
