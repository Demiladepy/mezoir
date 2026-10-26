// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {Test} from "forge-std/Test.sol";
import {MezoirExecutor} from "../src/MezoirExecutor.sol";

/// @dev Records what the executor forwards, and stands in for both voters.
contract VoterSpy {
    uint256 public lastTokenId;
    address[] public lastGauges;
    uint256[] public lastWeights;
    uint256 public voteCalls;
    uint256 public resetCalls;
    uint256 public pokeBoostCalls;
    uint256 public pokeCalls;
    uint256 public claimCalls;

    function vote(uint256 tokenId, address[] calldata gauges, uint256[] calldata weights) external {
        lastTokenId = tokenId;
        lastGauges = gauges;
        lastWeights = weights;
        voteCalls++;
    }

    function reset(uint256 tokenId) external {
        lastTokenId = tokenId;
        resetCalls++;
    }

    function pokeBoost(uint256 tokenId) external {
        lastTokenId = tokenId;
        pokeBoostCalls++;
    }

    function poke(uint256 tokenId) external {
        lastTokenId = tokenId;
        pokeCalls++;
    }

    function claimBribes(address[] calldata, address[][] calldata, uint256 tokenId) external {
        lastTokenId = tokenId;
        claimCalls++;
    }
}

contract MezoirExecutorTest is Test {
    MezoirExecutor internal executor;
    VoterSpy internal boostVoter;
    VoterSpy internal veBtcVoter;

    address internal constant AGENT = address(0xA6E7);
    address internal constant STRANGER = address(0x5747);

    function setUp() public {
        boostVoter = new VoterSpy();
        veBtcVoter = new VoterSpy();
        executor = new MezoirExecutor(address(boostVoter), address(veBtcVoter), AGENT);
    }

    // ---- what it must do -----------------------------------------------------

    function test_AgentCanVote() public {
        address[] memory gauges = new address[](1);
        gauges[0] = address(0x6A06E);
        uint256[] memory weights = new uint256[](1);
        weights[0] = 10_000;

        vm.prank(AGENT);
        executor.vote(798, gauges, weights);

        assertEq(boostVoter.voteCalls(), 1);
        assertEq(boostVoter.lastTokenId(), 798);
        assertEq(boostVoter.lastGauges(0), address(0x6A06E));
        assertEq(boostVoter.lastWeights(0), 10_000);
    }

    function test_AgentCanResetPokeBoostAndClaim() public {
        vm.startPrank(AGENT);
        executor.reset(1);
        executor.pokeBoost(2);
        executor.poke(3);
        executor.claimBribes(new address[](0), new address[][](0), 4);
        vm.stopPrank();

        assertEq(boostVoter.resetCalls(), 1);
        assertEq(boostVoter.pokeBoostCalls(), 1);
        assertEq(veBtcVoter.pokeCalls(), 1, "poke must go to the legacy veBTC voter");
        assertEq(boostVoter.claimCalls(), 1);
    }

    function test_PokeGoesToVeBtcVoterNotBoostVoter() public {
        vm.prank(AGENT);
        executor.poke(42);
        assertEq(veBtcVoter.pokeCalls(), 1);
        assertEq(boostVoter.pokeCalls(), 0, "poke on the wrong voter would silently do nothing");
    }

    // ---- what it must refuse -------------------------------------------------

    function test_StrangerCannotVote() public {
        vm.prank(STRANGER);
        vm.expectRevert(MezoirExecutor.NotAgent.selector);
        executor.vote(798, new address[](0), new uint256[](0));
    }

    function test_StrangerCannotCallAnything() public {
        vm.startPrank(STRANGER);
        vm.expectRevert(MezoirExecutor.NotAgent.selector);
        executor.reset(1);
        vm.expectRevert(MezoirExecutor.NotAgent.selector);
        executor.pokeBoost(1);
        vm.expectRevert(MezoirExecutor.NotAgent.selector);
        executor.poke(1);
        vm.expectRevert(MezoirExecutor.NotAgent.selector);
        executor.claimBribes(new address[](0), new address[][](0), 1);
        vm.stopPrank();
    }

    function testFuzz_OnlyTheAgentEverPasses(address caller) public {
        vm.assume(caller != AGENT);
        vm.prank(caller);
        vm.expectRevert(MezoirExecutor.NotAgent.selector);
        executor.reset(1);
    }

    /**
     * The whole claim of this contract: there is no way to move or drain an approved
     * position. If someone later adds a transfer, withdraw or arbitrary-call entry
     * point, this fails.
     */
    function test_NoCustodyEntryPointsExist() public {
        string[6] memory forbidden = [
            "transferFrom(address,address,uint256)",
            "safeTransferFrom(address,address,uint256)",
            "withdraw(uint256)",
            "merge(uint256,uint256)",
            "execute(address,bytes)",
            "call(address,bytes)"
        ];
        for (uint256 i = 0; i < forbidden.length; i++) {
            (bool ok,) = address(executor).call(abi.encodeWithSignature(forbidden[i], 0, 0, 0));
            assertFalse(ok, forbidden[i]);
        }
    }

    /// @dev No fallback or receive: stray calldata and plain transfers must both fail.
    function test_HasNoFallbackOrReceive() public {
        (bool okData,) = address(executor).call(hex"deadbeef");
        assertFalse(okData, "unknown selector must revert, not hit a fallback");

        vm.deal(AGENT, 1 ether);
        vm.prank(AGENT);
        (bool okValue,) = address(executor).call{value: 1 wei}("");
        assertFalse(okValue, "contract must not accept value");
    }

    // ---- immutability --------------------------------------------------------

    function test_AddressesAreFixedAtConstruction() public view {
        assertEq(executor.agent(), AGENT);
        assertEq(executor.boostVoter(), address(boostVoter));
        assertEq(executor.veBtcVoter(), address(veBtcVoter));
    }

    function test_NoSetterCanRepointTheAgent() public {
        string[3] memory setters =
            ["setAgent(address)", "transferOwnership(address)", "upgradeTo(address)"];
        for (uint256 i = 0; i < setters.length; i++) {
            (bool ok,) = address(executor).call(abi.encodeWithSignature(setters[i], STRANGER));
            assertFalse(ok, setters[i]);
        }
        assertEq(executor.agent(), AGENT);
    }

    function test_ConstructorRejectsZeroAddresses() public {
        vm.expectRevert(MezoirExecutor.ZeroAddress.selector);
        new MezoirExecutor(address(0), address(veBtcVoter), AGENT);
        vm.expectRevert(MezoirExecutor.ZeroAddress.selector);
        new MezoirExecutor(address(boostVoter), address(0), AGENT);
        vm.expectRevert(MezoirExecutor.ZeroAddress.selector);
        new MezoirExecutor(address(boostVoter), address(veBtcVoter), address(0));
    }
}
