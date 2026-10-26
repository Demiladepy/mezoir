// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

/// @notice The subset of the Mezo voters this executor is allowed to reach.
interface IBoostVoter {
    function vote(uint256 tokenId, address[] calldata gauges, uint256[] calldata weights) external;
    function reset(uint256 tokenId) external;
    function pokeBoost(uint256 veBtcTokenId) external;
    function claimBribes(address[] calldata bribes, address[][] calldata tokens, uint256 tokenId) external;
}

interface IVeBtcVoter {
    function poke(uint256 veBtcTokenId) external;
}

/**
 * @title MezoirExecutor
 * @notice A deliberately small, immutable contract that a Mezo Earn user approves on
 *         their veNFT instead of approving an agent's private key.
 *
 * @dev Why this exists.
 *
 * The Mezo escrows run a single `isApprovedOrOwner` check for every privileged action,
 * not just voting. So approving an externally-owned account to vote also lets that
 * account call `transferFrom` and move the position, and `withdraw` it once the lock
 * expires, with the BTC paid to the caller rather than the owner. Verified by
 * simulation on Matsnet: an address approved on veMEZO #798 could `transferFrom` it to
 * an arbitrary address. Approving a key is therefore custody, however it is described.
 *
 * This contract is what the user approves instead. It exposes only the five calls the
 * agent needs to manage a vote, and contains no path — no `transferFrom`, no
 * `withdraw`, no `merge`, no arbitrary `call`, no `delegatecall`, no fallback, no
 * upgrade hook — by which an approved position could leave its owner. The worst a
 * leaked agent key can do is re-vote or reset an existing vote.
 *
 * Immutability is the point. There is no owner, no setter and no proxy: the agent and
 * both voter addresses are fixed at construction and the deployed bytecode is the
 * whole contract. Rotating the agent key means deploying a new executor and asking
 * users to approve it; that is deliberately more work than changing a variable,
 * because a mutable `agent` would reintroduce exactly the trust this removes.
 *
 * Residual risk, stated plainly: a leaked agent key can move a user's voting weight
 * between gauges, which can direct their rewards somewhere they did not choose. It
 * cannot take the position or the BTC. Bribe claims always pay the NFT's owner, so
 * `claimBribes` cannot redirect rewards either. A user revokes everything by calling
 * `approve(address(0), tokenId)` on the escrow.
 */
contract MezoirExecutor {
    /// @notice Voter that veMEZO positions vote through (BoostVoter on both networks).
    address public immutable boostVoter;
    /// @notice Legacy veBTC voter, used only for `poke` after `pokeBoost`.
    address public immutable veBtcVoter;
    /// @notice The only address permitted to drive this executor.
    address public immutable agent;

    error NotAgent();
    error ZeroAddress();

    event Voted(uint256 indexed tokenId, address[] gauges, uint256[] weights);
    event Reset(uint256 indexed tokenId);
    event Poked(uint256 indexed veBtcTokenId, bool boost);
    event BribesClaimed(uint256 indexed tokenId);

    modifier onlyAgent() {
        if (msg.sender != agent) revert NotAgent();
        _;
    }

    constructor(address _boostVoter, address _veBtcVoter, address _agent) {
        if (_boostVoter == address(0) || _veBtcVoter == address(0) || _agent == address(0)) {
            revert ZeroAddress();
        }
        boostVoter = _boostVoter;
        veBtcVoter = _veBtcVoter;
        agent = _agent;
    }

    /// @notice Cast `tokenId`'s weight across `gauges`. One vote per token per epoch.
    function vote(uint256 tokenId, address[] calldata gauges, uint256[] calldata weights)
        external
        onlyAgent
    {
        IBoostVoter(boostVoter).vote(tokenId, gauges, weights);
        emit Voted(tokenId, gauges, weights);
    }

    /// @notice Clear `tokenId`'s current vote, freeing it to vote again next epoch.
    function reset(uint256 tokenId) external onlyAgent {
        IBoostVoter(boostVoter).reset(tokenId);
        emit Reset(tokenId);
    }

    /// @notice Refresh a veBTC position's boost after votes move.
    /// @dev Permissionless on the voter itself; kept here so one key drives everything.
    function pokeBoost(uint256 veBtcTokenId) external onlyAgent {
        IBoostVoter(boostVoter).pokeBoost(veBtcTokenId);
        emit Poked(veBtcTokenId, true);
    }

    /// @notice Carry a refreshed boost into the legacy veBTC voter's pool votes.
    function poke(uint256 veBtcTokenId) external onlyAgent {
        IVeBtcVoter(veBtcVoter).poke(veBtcTokenId);
        emit Poked(veBtcTokenId, false);
    }

    /// @notice Claim this position's bribes. The escrow pays the NFT's owner, not here.
    function claimBribes(address[] calldata bribes, address[][] calldata tokens, uint256 tokenId)
        external
        onlyAgent
    {
        IBoostVoter(boostVoter).claimBribes(bribes, tokens, tokenId);
        emit BribesClaimed(tokenId);
    }
}
