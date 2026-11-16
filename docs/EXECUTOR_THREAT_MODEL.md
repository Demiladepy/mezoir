# MezoirExecutor — threat model

`contracts/src/MezoirExecutor.sol`. Immutable, no owner, no proxy.

## What problem it solves

Mezoir's agent needs to vote with a user's veMEZO position every epoch. The obvious
way to allow that is for the user to `approve` the agent's key on the veNFT.

That is custody. The Mezo escrows run one `isApprovedOrOwner` check for **every**
privileged action, not only voting, so an approved key can also:

- `transferFrom` the position to any address;
- `withdraw` an expired, non-permanent lock, paying the BTC to the caller rather than
  the owner;
- `merge`, `split`, `lockPermanent`, extend, and delegate.

Verified by simulation on Matsnet against veMEZO #798, from an address its owner had
approved:

```
transferFrom(owner, attacker, 798)   WOULD SUCCEED
lockPermanent(798)                   WOULD SUCCEED
from an unrelated address            reverts NotApprovedOrOwner (0xe433766c)
```

Mezoir shipped that approval on 21 October 2026 and described it as non-custodial.
That description was wrong. This contract is the fix: the user approves **it**, never
a key.

## What the contract can do

Five calls, each forwarding to a voter address fixed at construction, each callable
only by the agent:

| Function | Forwards to | Effect |
|---|---|---|
| `vote(tokenId, gauges, weights)` | BoostVoter | Casts the position's weight |
| `reset(tokenId)` | BoostVoter | Clears the current vote |
| `pokeBoost(veBtcTokenId)` | BoostVoter | Refreshes a veBTC position's boost |
| `poke(veBtcTokenId)` | legacy VeBTCVoter | Carries the boost into pool votes |
| `claimBribes(bribes, tokens, tokenId)` | BoostVoter | Claims incentives |

## What it cannot do

There is no `transferFrom`, no `withdraw`, no `merge`, no arbitrary `call` or
`delegatecall`, no fallback, no `receive`, no owner, no setter and no upgrade path.
`test_NoCustodyEntryPointsExist` and `test_NoSetterCanRepointTheAgent` fail if anyone
adds one.

## Residual risk

**A leaked agent key can move voting weight.** It can call `vote` or `reset` on any
position approved to this executor, redirecting that user's voting power — and so
their share of incentives — to a gauge they did not choose. It cannot take the
position or the BTC, and `claimBribes` pays the NFT's owner regardless of who calls
it, so rewards cannot be redirected to the attacker.

**Blast radius is every position approved to this executor**, not one. A user revokes
with `approve(address(0), tokenId)` on the escrow; `setApprovalForAll` would cover
every lock they hold, now and in future, so Mezoir only ever requests per-token
approval.

**Key rotation means redeployment.** There is deliberately no mutable `agent`: a
setter would hand whoever controls it the ability to repoint the executor at an
arbitrary address, which is the trust this contract exists to remove. Rotating means
deploying a new executor and asking users to approve it.

**Wrong constructor arguments are permanent.** A mistyped voter address produces an
executor that forwards into nothing. Check the deploy log against the addresses in
`script/DeployMezoirExecutor.s.sol` before pointing `AGENT_EXECUTOR_ADDRESS` at it.

**It is unaudited.** Reviewed by its author and covered by 11 Foundry tests including
a 256-run fuzz over callers. That is not an audit.

## Out of scope

The executor does not protect against a compromised **Mezo** voter contract, a
malicious gauge, or the user approving some other address directly. It also does not
constrain *which* gauges the agent may vote for — a leaked key can vote for any live
gauge. Restricting the gauge set would reduce the residual risk further at the cost of
needing a redeploy whenever the set changes; it was judged not worth the rigidity
while gauges are still being created.

## Deployments

| Network | Address | Verified |
|---|---|---|
| Matsnet (31611) | `0x0cF19E5Ac62B7A02EE7eAC21d62a017f94b98Df4` | 27 Oct 2026 |
| Mezo mainnet (31612) | `0xA58A24a7Cdc10b60ca683d2f11B99436a0A94B19` | 16 Nov 2026, source verified |

Checked against the live Matsnet bytecode (3,947 bytes) on 27 Oct 2026:

```
agent()        0xf9eeeb6d…8424     boostVoter()  0x21d7bdf5…bfd1
                                   veBtcVoter()  0x263f1fd5…5f0d

transferFrom / safeTransferFrom / withdraw / merge / execute / setAgent
                                   all absent (revert)

reset() from a stranger            reverts 0x0d9ab13f  NotAgent()
reset() from the agent             reverts 0xe433766c  NotApprovedOrOwner()
```

The last two lines are the gate working in both directions: the stranger never gets
past the executor, while the agent does and is then refused by the Voter itself,
because no position has been approved to this executor yet.

## Exercised in use

Deployed-but-unused is not evidence, so the whole path was run on Matsnet on
27 Oct 2026 with veMEZO #798:

```
approve(executor, 798)  by the owner    status 1   getApproved -> 0x0cF19E5A…98Df4
executor.vote(798, [gauge], [10000])    status 1   block 16399539
votes(798, gauge)                       390,511,538,134,206
```

The owner approved the **executor**, never the agent's key, and the agent then voted
through it. veMEZO #778 reverts `0x669567ea` — `ZeroBalance()`, its voting power has
decayed to zero — which is a property of that position, not of the executor.

## Owner is not the agent

The first run used veMEZO #798, which the agent key itself owned, so it proved the
mechanism but not the separation. Matchbox caught that. Re-run on Matsnet 29 Oct 2026
with the position held by a wallet the agent does not control:

```
owner 0xa592C29D…cfF2a        agent 0xF9EeEb6D…78424
transferFrom(agent -> owner)        status 1   ownerOf(798) = owner
approve(executor)  signed by OWNER  status 1   getApproved  = executor
executor.vote(...) signed by AGENT  status 1
ownerOf(798) afterwards             = owner    votes = 389,020,024,859,826
```

The agent holds no ownership at any point and the position never moves. That is the
property the contract exists to provide.

## Source verification

Verified on Matsnet 3 Nov 2026 — `is_verified: true`, solc v0.8.24, constructor args
recorded, and the published ABI is exactly the five actions plus three immutable
getters with no custody surface:

```
agent · boostVoter · claimBribes · poke · pokeBoost · reset · veBtcVoter · vote
```

**The explorer hostnames are not the API hostnames.** `explorer.test.mezo.org` serves
only the frontend and answers every API path with HTML, which is what made this look
impossible at first. Blockscout's API lives on the `api.` subdomain:

| Network | Verifier URL |
|---|---|
| Matsnet | `https://api.explorer.test.mezo.org/api/` |
| Mainnet | `https://api.explorer.mezo.org/api/` |

```bash
forge verify-contract <address> src/MezoirExecutor.sol:MezoirExecutor   --chain-id 31611 --verifier blockscout   --verifier-url https://api.explorer.test.mezo.org/api/   --guess-constructor-args --rpc-url https://rpc.test.mezo.org
```

`--guess-constructor-args` reads them back off the deployment, so they do not have to
be re-encoded by hand and cannot be mistyped.

## Verifying a deployment

```bash
cast code $EXECUTOR --rpc-url $RPC            # matches the built artifact
cast call $EXECUTOR "agent()(address)"        # the agent key, and nothing else
cast call $EXECUTOR "boostVoter()(address)"
cast call $EXECUTOR "veBtcVoter()(address)"
```

Then confirm the user-facing claim directly: with a position approved to the executor,
simulate `transferFrom` from the executor's address and check that it reverts.
