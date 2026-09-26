"""Mainnet config verification (RPC mocked)."""

import pytest

from app.services import contracts, mainnet_config


def test_verify_success_when_voter_ve_matches(monkeypatch):
    voter_addr = contracts.MAINNET_VOTER
    vemezo_addr = contracts.MAINNET_VEMEZO

    class _VoterFns:
        def ve(self):
            return type("R", (), {"call": lambda s: vemezo_addr})()

        def length(self):
            return type("R", (), {"call": lambda s: 0})()

        def totalWeight(self):
            return type("R", (), {"call": lambda s: 0})()

    class _W3:
        eth = type(
            "E",
            (),
            {
                "chain_id": 31612,
                "block_number": 12_000_000,
                "get_code": lambda s, addr, block_identifier=0: b"\x01" * 100,
                "contract": lambda s, address, abi: type(
                    "C", (), {"functions": _VoterFns()}
                )(),
            },
        )()

    monkeypatch.setattr(mainnet_config, "make_http_web3", lambda _rpc: _W3())
    monkeypatch.setattr(
        mainnet_config,
        "_deploy_block",
        lambda w3, addr: contracts.MAINNET_START_BLOCKS[
            {
                contracts.MAINNET_VEBTC.lower(): "VeBTC",
                contracts.MAINNET_VEMEZO.lower(): "VeMEZO",
                contracts.MAINNET_VOTER.lower(): "Voter",
            }[addr.lower()]
        ],
    )

    out = mainnet_config.verify(rpc_url="https://example.invalid")
    assert out["verified"] is True
    assert out["voter_state"]["ve"] == vemezo_addr


def test_verify_fails_when_ve_mismatch(monkeypatch):
    class _VoterFns:
        def ve(self):
            return type("R", (), {"call": lambda s: "0x" + "aa" * 20})()

        def length(self):
            return type("R", (), {"call": lambda s: 0})()

        def totalWeight(self):
            return type("R", (), {"call": lambda s: 0})()

    class _W3:
        eth = type(
            "E",
            (),
            {
                "chain_id": 31612,
                "block_number": 12_000_000,
                "get_code": lambda s, addr, block_identifier=0: b"\x01" * 100,
                "contract": lambda s, address, abi: type(
                    "C", (), {"functions": _VoterFns()}
                )(),
            },
        )()

    monkeypatch.setattr(mainnet_config, "make_http_web3", lambda _rpc: _W3())
    monkeypatch.setattr(
        mainnet_config,
        "_deploy_block",
        lambda w3, addr: contracts.MAINNET_START_BLOCKS[
            {
                contracts.MAINNET_VEBTC.lower(): "VeBTC",
                contracts.MAINNET_VEMEZO.lower(): "VeMEZO",
                contracts.MAINNET_VOTER.lower(): "Voter",
            }[addr.lower()]
        ],
    )

    out = mainnet_config.verify(rpc_url="https://example.invalid")
    assert out["verified"] is False
    assert any("Voter.ve()" in i for i in out["issues"])
