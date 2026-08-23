"""
Guards on the test environment itself.

The services call load_dotenv() at import time, so a developer's real .env will leak
into a test run unless conftest sets each var to an explicit empty value. When that
slipped, the suite made billed Anthropic calls and took 48s instead of 2s — with no
failure to indicate anything was wrong.
"""

import os

from app.services import llm


def test_llm_is_unavailable_so_tests_never_bill_the_api():
    assert not llm.is_available()


def test_operator_key_is_empty_so_nothing_can_be_signed():
    assert os.environ.get("AGENT_OPERATOR_PRIVATE_KEY") == ""


def test_rpc_points_nowhere_real():
    assert "mezo.org" not in os.environ.get("MEZO_TESTNET_RPC_URL", "")


def test_subgraph_is_disabled():
    assert os.environ.get("GOLDSKY_SUBGRAPH_URL") == ""


def test_contract_addresses_are_fixtures_not_live_deployments():
    from app.services import vebtc, vemezo

    assert vebtc.VEBTC_PROXY == "0x" + "11" * 20
    assert vemezo.VEMEZO_PROXY == "0x" + "22" * 20
