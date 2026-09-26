import pytest
import os
import sys
from pathlib import Path

# Import `app.*` the same way uvicorn does, without installing the package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Never let a developer's real .env leak into a test run.
#
# The services call load_dotenv() at import time, and load_dotenv only fills in vars
# that are *absent* — so deleting a var here would hand the real .env value straight
# back. Every secret must therefore be set to an explicit empty string, not popped:
# an empty ANTHROPIC_API_KEY makes llm.is_available() False (billed API calls in a
# test run), and an empty operator key makes every signing path raise instead of
# broadcasting to a live chain.
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["AGENT_OPERATOR_PRIVATE_KEY"] = ""
os.environ["DEPLOYER_PRIVATE_KEY"] = ""
os.environ["GOLDSKY_SUBGRAPH_URL"] = ""
os.environ["MEZO_NETWORK"] = "testnet"
os.environ["MEZO_TESTNET_RPC_URL"] = "http://127.0.0.1:0/offline-in-tests"
os.environ["MEZO_TESTNET_CHAIN_ID"] = "31611"
os.environ["VEBTC_PROXY_ADDRESS"] = "0x" + "11" * 20
os.environ["VEMEZO_PROXY_ADDRESS"] = "0x" + "22" * 20
os.environ["MEZO_VOTER_ADDRESS"] = ""
os.environ["MEZO_VEBTC_VOTER_ADDRESS"] = ""
os.environ["MEZO_BOOST_FACTORY_ADDRESS"] = ""
os.environ["GAUGE_ADDRESS"] = "0x" + "55" * 20
os.environ["AGENT_OPERATOR_ADDRESS"] = "0x" + "33" * 20


OPERATOR = "0x" + "33" * 20
USER = "0x" + "44" * 20


@pytest.fixture(autouse=True)
def _no_gauge_discovery(monkeypatch):
    """
    Keep gauge discovery off the network.

    discover_gauges walks ~30 block windows per call. Against the unreachable test RPC
    each window still costs connection attempts, which took the suite from 61s to over
    8 minutes the moment the real Voter was wired in. Tests that care about discovery
    stub it themselves; everything else gets "no gauges found", which callers already
    have to handle.
    """
    from app.services import voter

    monkeypatch.setattr(voter, "discover_gauges", lambda **kwargs: [])
    monkeypatch.setattr(voter, "_default_gauge_cache", None)


@pytest.fixture(autouse=True)
def _clear_voter_caches():
    """
    Selection is cached for 5 minutes in production; tests must not inherit a decision
    from a previous test.
    """
    from app.services import voter

    voter._selection_cache.clear()
    yield
    voter._selection_cache.clear()
