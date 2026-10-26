// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {Script, console} from "forge-std/Script.sol";
import {MezoirExecutor} from "../src/MezoirExecutor.sol";

/**
 * Deploy the restricted executor users approve instead of the agent's key.
 *
 * Everything is immutable once deployed, so the three addresses below are the whole
 * decision. Pass them explicitly rather than defaulting: a wrong voter address here
 * produces an executor that silently votes nowhere.
 *
 * Mezo mainnet (31612)
 *   BOOST_VOTER   0x2Ba614a598Cffa5a19d683cDCA97bac3a49313d1
 *   VEBTC_VOTER   0x3A4a6919F70e5b0aA32401747C471eCfe2322C1b
 * Matsnet (31611)
 *   BOOST_VOTER   0x21d7bDF5a5929AD179F8cA0c9014A0B62ae6Bfd1
 *   VEBTC_VOTER   0x263F1Fd5fB7F866881e1B6cD7d5d6c40Fd985F0D
 *
 * forge script script/DeployMezoirExecutor.s.sol \
 *   --rpc-url $RPC --broadcast
 */
contract DeployMezoirExecutor is Script {
    function run() external returns (address) {
        uint256 deployerKey = vm.envUint("DEPLOYER_PRIVATE_KEY");
        address boostVoter = vm.envAddress("BOOST_VOTER_ADDRESS");
        address veBtcVoter = vm.envAddress("VEBTC_VOTER_ADDRESS");
        // The agent's hot key. It gains no custody: see the contract's notes.
        address agent = vm.envAddress("AGENT_OPERATOR_ADDRESS");

        vm.startBroadcast(deployerKey);
        MezoirExecutor executor = new MezoirExecutor(boostVoter, veBtcVoter, agent);
        vm.stopBroadcast();

        console.log("MezoirExecutor:", address(executor));
        console.log("  boostVoter  :", boostVoter);
        console.log("  veBtcVoter  :", veBtcVoter);
        console.log("  agent       :", agent);
        console.log("Set AGENT_EXECUTOR_ADDRESS to the executor address.");
        return address(executor);
    }
}
