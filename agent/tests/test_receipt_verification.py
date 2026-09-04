"""
A mined transaction is not a successful one.

This is the regression guard for the defect that let the agent report reverted gauge
votes as cast, with an explorer link, for the whole of v0.1: nine receipt waits and no
status check between them.
"""

import pytest

from app.services.w3_poa import TransactionReverted, wait_for_success


class _FakeEth:
    def __init__(self, receipt):
        self._receipt = receipt
        self.waited_with = None

    def wait_for_transaction_receipt(self, tx_hash, timeout=120):
        self.waited_with = (tx_hash, timeout)
        return self._receipt


class _FakeW3:
    def __init__(self, receipt):
        self.eth = _FakeEth(receipt)


def test_successful_receipt_is_returned():
    receipt = {"status": 1, "blockNumber": 15_000_000, "gasUsed": 84_000}
    w3 = _FakeW3(receipt)
    assert wait_for_success(w3, "0xabc") is receipt


def test_reverted_receipt_raises():
    w3 = _FakeW3({"status": 0, "blockNumber": 15_000_000, "gasUsed": 200_000})
    with pytest.raises(TransactionReverted) as excinfo:
        wait_for_success(w3, "0xdeadbeef")
    assert "reverted" in str(excinfo.value)
    assert "0xdeadbeef" in str(excinfo.value)


def test_out_of_gas_is_called_out_specifically():
    """
    gasUsed landing exactly on the limit means out-of-gas, not a require(). The real
    reverted vote looked exactly like this, and the two want different fixes.
    """
    w3 = _FakeW3({"status": 0, "gasUsed": 200_000, "gas": 200_000})
    with pytest.raises(TransactionReverted) as excinfo:
        wait_for_success(w3, "0xabc")
    assert "out of gas" in str(excinfo.value)


def test_require_style_revert_is_not_called_out_as_out_of_gas():
    w3 = _FakeW3({"status": 0, "gasUsed": 41_000, "gas": 200_000})
    with pytest.raises(TransactionReverted) as excinfo:
        wait_for_success(w3, "0xabc")
    assert "out of gas" not in str(excinfo.value)


def test_missing_status_is_treated_as_failure():
    """Absent status must not read as success -- fail closed."""
    w3 = _FakeW3({"blockNumber": 1, "gasUsed": 10})
    with pytest.raises(TransactionReverted):
        wait_for_success(w3, "0xabc")


def test_hash_is_normalised_for_the_message():
    class _Hashable:
        def hex(self):
            return "abc123"  # web3 returns these without the 0x

    w3 = _FakeW3({"status": 0, "gasUsed": 1})
    with pytest.raises(TransactionReverted) as excinfo:
        wait_for_success(w3, _Hashable())
    assert "0xabc123" in str(excinfo.value)


def test_timeout_is_passed_through():
    w3 = _FakeW3({"status": 1})
    wait_for_success(w3, "0xabc", timeout=45)
    assert w3.eth.waited_with[1] == 45


def test_every_signing_service_uses_the_checked_helper():
    """
    The bug was one unchecked call site among many, so assert the property at the
    module level rather than trusting each service to be individually correct.
    """
    from pathlib import Path

    services = Path(__file__).parent.parent / "app" / "services"
    offenders = [
        path.name
        for path in services.glob("*.py")
        if path.name != "w3_poa.py"
        and "wait_for_transaction_receipt" in path.read_text(encoding="utf-8")
    ]
    assert offenders == [], (
        "these call wait_for_transaction_receipt directly and so cannot tell a "
        f"reverted transaction from a successful one: {offenders}"
    )
