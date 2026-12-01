# Lesson 4: the same trade without supplying swap principal

How can a trader sell USDC on SushiSwap before paying Uniswap for it?
Uniswap sends the USDC first. During its callback, the contract sells that
USDC for WETH, repays Uniswap in WETH and sends the surplus to the trader.
The two swaps and the repayment happen in one call (PF-9).

## Run it

Run from the repository root with Python 3, Foundry and solc 0.8.30 installed.

```bash
python3 -B lessons/04-flash-swap/measure.py --provider https://eth.drpc.org
```

Forge runs the current tests at block 26527219. At block 26499359 it runs
the original funded and flash timers, then repeats both routes with the
smaller input. Starting with an empty `data/` requires Git revision
`2b92c82` in the local history to recover the original tests. Swaps and reverts execute inside
Forge. At each block, one Multicall3 read supplies both pools' reserves
for an independent integer check (PF-22). If interrupted, run the same
command again. It reuses successful reads from this provider in `data/`.

## What it does

1. Check that the flash trader starts with zero ETH, WETH and USDC. On the
   fork, sell 5 WETH into SushiSwap to open a gap. For the return
   trade, estimate the USDC quantity near the peak of the unrounded profit
   curve. Quote two adjacent micro-USDC amounts. For each, round the WETH
   input up to the first wei that buys at least that much USDC. Compare the
   profits after both swaps have rounded down (PF-1, PF-4).
2. Save the post-sale state. Use `vm.prank` to call as the flash trader.
   The callback sells the USDC, repays the first pool and pays the trader. Check the
   received WETH against the quote and both token balances of the contract
   against zero.
3. Restore the snapshot. Give the same trader 50 WETH on the fork and approve
   the self-funded contract from lesson 3. Run the same size, paying Uniswap
   before the swap. Compare the trader's WETH gain and all four final pool
   reserves with the flash run.
4. Exercise the repayment and callback checks separately. The trading contract
   reverts on a loss or an exact break-even. A separate borrower repays too
   little and then tries again in full. The trading contract rejects a callback
   before its first swap and one from the former lending pair after a successful
   swap. During a swap, it rejects an active pair that passes the wrong `sender`.

The funding paths are in [FlashSwapArb.sol](src/FlashSwapArb.sol) and
[FundedRoundTrip.sol](test/FundedRoundTrip.sol). The pool rules are in the
[protocol facts](../../docs/protocol-facts.md).

## Observed on a fork of block 26527219

Both runs started from the same pool reserves after the local sale of 5 WETH.

| | Self-funded | Flash swap |
|---|---|---|
| Trader's WETH before | 50 | 0 |
| WETH paid to Uniswap | 4.406744034496239460 | 4.406744034496239460 |
| USDC from Uniswap | 7,262.568333 | 7,262.568333 |
| WETH from SushiSwap | 4.727696776328325214 | 4.727696776328325214 |
| Trader's WETH gain before gas | 0.320952741832085754 | 0.320952741832085754 |
| Gas measured around the call | 148,634 | 247,339 |

![After the simulated sale of 5 WETH on a local fork of block 26527219, the self-funded call used 148,634 gas and the flash swap call used 247,339 gas. Both earned the same WETH before gas.](figures/funding-and-gas.svg)

Before the local sale, the USDC borrowed against a 1 WETH repayment
would have sold for only 0.978646505254588776 WETH. That call reverted.
In a separate test at the same block, Uniswap sent 1,649.176913 USDC. Repaying 0.99 WETH reverted
with `UniswapV2: K` and rolled back the transfer. Repaying 1 WETH succeeded.

## Reading the result

The first pool received the same WETH for the same USDC in both runs.
Changing when it got paid let the trader keep the same gross profit without
putting up swap principal. The test supplies the caller identity through
`vm.prank`. Sending an ordinary transaction from that address would also
require ETH for gas before the swaps could run (PF-137).

Rounding matters even when the two routes agree. At the earlier fork block
26499359, the published input of 4.411703929376820811 WETH bought
7,479.709944 USDC. An input of 4.411703929230475491 WETH bought the same
amount. The smaller payment raised gross profit by 146,345,320 wei on either
route. The sizing tests verify the maximum gross profit in whole wei for
these two recorded states using an independent upper bound.

At block 26527219 the flash call used 98,705 more gas in this comparison.
The original tests recorded a difference of 91,067 gas at block 26499359.
In the new test both timers surround the contract call. The funded trader
starts with WETH and an approval, and the setup touches different balances
and storage before each timer starts.

## What this lesson cannot tell

The test did not measure fees on standalone transaction receipts, isolate the
gas cost of the callback, supply a gas payer, or test whether a transaction
would be included in a block or where in the block it would execute.
The sizing rule checks two nearby quotes and has no general optimality
guarantee. The contract trusts the pools passed to it. The callback checks
the active pair and the original swap caller (PF-9). The repayment test used
Uniswap as the lender. A third-party flash loan and its terms are outside
this experiment.

## Offline checks

On 2026-12-01 UTC we started with an empty `data/`. The earlier lesson
had saved reserve values and figure inputs. We found no original request
or reply files. PublicNode returned HTTP 403 for the reserve read at
26527219. dRPC supplied the fork state for both blocks. The rerun saved
163 HTTP attempts, including 26 rate-limit replies and the refusal.
The two `fork-*.sqlite3` files keep the block headers and raw response
bodies with their provider, method, parameters, UTC time, attempt number,
HTTP status and `Retry-After`. The four compressed Forge JSON files keep
the test results, gas, logs and call traces. Forge sent no transactions,
so these runs have no send hashes or receipts.

All 40 comparisons matched. At 26527219 they cover both table columns,
the losing quote, both repayments and the 98,705 gas difference. At
26499359 the original timers differed by 91,067 gas, and reducing the
input added 146,345,320 wei on each route. Replaying the saved reads and
traces reproduced the online report and the published SVG byte for byte.

Run these commands from the repository root with the evidence in `data/`.

```bash
L=lessons/04-flash-swap
python3 -B "$L/measure.py" --offline
python3 -B "$L/figures.py" --offline > "$L/data/replayed.svg"
sh "$L/data/replay.sh"
```

Python checks the saved replies and test results, recalculates the quotes
and redraws the figure. The shell script compares both outputs with the
online files. Replay requires no node or network access.

The fixture tests also run on a fresh checkout with Foundry and solc 0.8.30.

```bash
python3 -B -m unittest discover -s lessons/04-flash-swap -v
```

They check integer sizing, figure rendering, request recording and replay.
