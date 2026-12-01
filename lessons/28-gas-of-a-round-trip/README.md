# Lesson 28: the gas of a round trip

Five contracts put 1 WETH through the same two pools. All five earned
0.134330223977749140 WETH on the fork of block 26,499,325. Changing who
holds the WETH, where the quote is computed, and how the call is encoded
and executed cut the transaction from 152,974 to 142,814 gas.

## Run it

The commands below start at the repository root. They use Python 3,
Foundry and Solidity 0.8.30.

```bash
cd lessons/28-gas-of-a-round-trip
python3 measure.py
python3 fork_cache.py -vv
```

`measure.py` starts a fresh Anvil fork and writes the results to
`data/measurement.json`. Anvil generates the trader and seller accounts.
Before each send, the driver checks that the RPC address is loopback and
that the listener is the Anvil process on its private socket.
`fork_cache.py` runs the Solidity tests. Both scripts read the same pinned
state from the free public dRPC endpoint through `data/fork-26499325.sqlite3`.
The cache serves one upstream read at a time and backs off on HTTP 429.

## What it does

The starting state is Ethereum block 26,499,325, hash
`0xbdc29cf366b22cd48c0105e3629156505b684a2af4f0bb6dad6a009fee34a0f0`.
A made-up seller wraps ETH and sells 5 WETH into the SushiSwap pool, as in
lesson 3. The benchmark reads both pools' reserves in one Multicall3 call
at the resulting local block. It quotes 1 WETH into USDC on Uniswap V2,
then USDC back into WETH on SushiSwap, rounding down at each swap.
Each pool has already received its input when the runner calls `swap`
with empty callback data.
See PF-1, PF-3, PF-4, PF-7, PF-8 and PF-22 in the
[protocol facts](../../docs/protocol-facts.md). Both pool addresses are listed
in [PF-103](../../docs/protocol-facts.md#pf-103).

Each runner starts from the same post-sale snapshot. Its WETH holder starts
with 2 WETH. Deployment, wrapping, funding, approval and the large sale
each finish before measurement. Each trial mines one transaction at local
height 26,499,340, with the same parent, timestamp, base fee and empty
access list. The driver checks the receipt, both pools' ending reserves
and the holder's actual WETH gain before restoring the snapshot.
The recorded run used Foundry 1.10.0, solc 0.8.30, the Prague compiler
target, 200 optimizer runs and Osaka execution rules.
[Lesson 3 baseline](src/TwoPoolArb.sol) · [Four variants](src/Variants.sol)

## Observed on a fork of block 26,499,325

The seller received 7,877.146465 USDC. Each runner sent 1,696.265185 USDC
directly from the first pool to the second. Each received
1.134330223977749140 WETH back. The two columns in WETH value the gas
saved **since the preceding row**. Gas was paid in local ETH. The pinned
base fee was 90,906,079 wei per gas and the tip was zero. The 10× column
reprices the same receipt at 909,060,790 wei per gas (PF-6, PF-113).

| Runner | Input bytes | Receipt gas | Gas saved this step | Gas saved vs. baseline | WETH saved at base fee | WETH saved at 10× |
|---|---:|---:|---:|---:|---:|---:|
| Lesson 3 baseline | 132 | 152,974 | — | — | — | — |
| Holds its own WETH | 132 | 150,936 | 2,038 | 2,038 | 0.000000185266589002 | 0.000001852665890020 |
| Takes a quote in ABI calldata | 228 | 145,029 | 5,907 | 7,945 | 0.000000536982208653 | 0.000005369822086530 |
| Takes the packed quote | 98 | 145,195 | −166 | 7,779 | −0.000000015090409114 | −0.000000150904091140 |
| Executes the packed quote in assembly | 98 | 142,814 | 2,381 | 10,160 | 0.000000216447374099 | 0.000002164473740990 |

![On the fork of block 26,499,325, supplying the ABI quote saved 5,907 gas, the largest single reduction. Packing the quote in Solidity added 166 gas, and executing it in assembly then saved 2,381 gas.](figures/gas-saved-by-step.svg)

Assembly saved 6.64% against the baseline. At this block's base fee, the gas
cost was equivalent to 0.000013906266528946 WETH for the baseline and
0.000012982660766306 WETH for assembly. A gross gain equal to the fee leaves
zero after gas. A larger gain leaves a profit. The difference in fees was
0.000000923605762640 WETH, or 0.000009236057626400 WETH at 10×.

### Where the baseline spent its gas

| Part of the baseline transaction at this fork | Gas |
|---|---:|
| Transaction base | 21,000 |
| Calldata (62 zero bytes, 70 nonzero) | 1,368 |
| Runner, including its call instructions and quote arithmetic | 13,689 |
| Pair calls to read reserves and token addresses | 12,613 |
| WETH from the trader into Uniswap (`transferFrom`) | 15,025 |
| Uniswap swap, including balance reads and reserve updates | 33,696 |
| USDC from Uniswap directly into SushiSwap, including proxy execution | 23,552 |
| SushiSwap swap, including balance reads and reserve updates | 29,569 |
| WETH from SushiSwap back to the trader | 8,062 |
| **Before refunds** | **158,574** |
| Refund applied when the two pairs restored their swap locks | **−5,600** |
| **Gas charged on the receipt** | **152,974** |

The trace assigns each instruction to its own call frame. A swap row
includes the instructions to call its output token. The token's execution
appears once in its transfer row. Storage refunds are taken off at the end
(PF-115). [Baseline trace accounting](breakdown.py)

Cold access accounts for **54,500 gas already inside these rows**. The
trace shows five cold accounts (12,500 extra gas), 21 slots first touched
by a read (42,000 extra), and no slots first touched by a write. These
figures measure the premium over an already warm access (PF-114). Removing
the runner's reserve reads leaves the pools to touch some of those same
slots during their swaps. This is why moving the quote off chain saves
less than the whole 12,613-gas read row.

## Reading the result

- **Holding WETH saves the allowance lookup.** The baseline uses the
  trader's standing maximum allowance. The second runner calls
  `transfer` and receives the proceeds itself. It keeps the baseline's
  reserve reads and also checks that the supplied addresses match this
  route. The measured saving includes that check. Capital and profit now
  sit inside the runner. These lesson contracts have no withdrawal method.
- **Supplying the quote saves the most in one step.** The caller supplies
  the input, both outputs and all four reserves. The runner knows the
  pairs and token order. It checks that amounts fit the supplied reserves
  and that WETH back exceeds WETH in. It trusts the caller's reserve
  snapshot. In the stale-quote test only SushiSwap moves. Its invariant
  rejects the old output, undoing even the first swap. A move in the
  trader's favor can still fill the quoted amounts and leave a better
  price unused.
- **Packing saves bytes and costs execution gas in Solidity.** The fallback
  takes seven 14-byte integers, in the quoted ABI's field order, without a
  selector. The caller must encode that format exactly. The calldata charge
  falls from 1,536 to 968 gas. Execution costs 734 more gas with the slice
  decoder at these compiler settings, leaving the packed version 166 gas
  more expensive overall.
- **Assembly keeps the 98-byte input.** It loads the fields directly and
  reuses one memory buffer for the token transfer and both swap calls. It
  omits the compiler's code-existence checks on the two fixed pair addresses.
  The author must get the selectors, field offsets, return lengths and error
  handling right. This version still checks payload length, quote bounds,
  positive profit, WETH's return value and the success of both swaps.

All five pay the transaction base and the charge for the bytes they send.
On this route all five also need to move the input, the intermediate USDC
and the WETH output. Both deployed pairs still run their own balance
checks, enforce the swap invariant and update their reserves (PF-7).
Changing the runner can trim its own work. It cannot remove those
operations while executing the same two swaps.

## What this lesson cannot tell

These receipts cover one trade size, one pair of deployed pools and one
post-sale state. They exclude deployment, inventory funding, withdrawals,
failed transaction fees, priority tips and builder payments. The profitable
gap was created locally. Lesson 3 used another input size and measured
`gasleft()` inside a test call. Its reported gas has a different measurement
boundary.

On 2026-12-01 UTC we reran all five trials at local height 26,499,340.
We saved the pinned block number and hash, the fork reads, and the send
hash, raw receipt and local block header for all 19 transactions. We
matched each receipt to its send and block. The baseline receipt matched
on both reads. Replaying the saved baseline trace reproduced every row
of the gas breakdown. The five gas totals, the other published values
and the figure all matched. These receipts measure local execution using
historical state from one provider. Its cache keeps successful reads.
Retry headers and rejected replies are unavailable for inspection.

## Offline checks

From the lesson directory, run `python3 figures.py` to regenerate the figure.

After `python3 measure.py`, the compressed file `data/local-26499325.jsonl.gz`
holds the deployment bytecode and local RPC requests and replies in order.
The offline measurement reads this file alone. It uses Python's standard
library to repeat the checks and print a fresh report. The fork tests
use Foundry, solc and the SQLite cache filled by the two online commands.

```bash
# From lessons/28-gas-of-a-round-trip
python3 -m unittest discover -v
python3 measure.py --offline > data/replay.json
cmp data/measurement.json data/replay.json
python3 fork_cache.py --offline -vv
~/.foundry/bin/forge fmt --check
```

The fork tests check the returned profit, the beneficiary's WETH gain and
both pools' reserves. All five runners must revert on a loss or when the WETH
returned equals the input, before gas. The three runners that accept a quote
must reject an output equal to either pool's reported output reserve. They
must also reject a quote if adding the input to either pool's reported
input reserve exceeds the 112-bit limit by one. Other tests cover stale
quotes after an adverse price move and malformed packed input.
