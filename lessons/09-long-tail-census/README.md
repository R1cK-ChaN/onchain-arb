# Lesson 9: a census of the long tail

Lessons 1 and 2 watched one deep pair, WETH/USDC, and found little to take.
What do the smaller pools look like? This lesson takes every pair SushiSwap
has against WETH, finds the same pair on Uniswap V2, and compares their
reserves at one block.

## Run it

```bash
python3 lessons/09-long-tail-census/census.py
```

```bash
RPC_URL=https://eth.drpc.org python3 lessons/09-long-tail-census/census.py --block 26527857
```

The first command selects the latest block. The second selects block
26527857. Both read the header, then use its hash for every contract read
(PF-200). The free public node must support reads by hash and retain the state
of the selected block.

With `--save FILE`, the census records the block, inputs and gross quotes
for pairs above the gas estimate. Run the lesson 10 fork test only if the
file lists candidates. A screen with zero candidates writes the block and
empty arrays, and the workflow ends there. Recomputing the full census
requires the reserves at that block.

## What it does

1. List the SushiSwap factory's pairs (PF-21). For each pair against WETH,
   look up the same two tokens on Uniswap V2 (PF-2).
2. Read both pools' reserves at the pinned block (PF-3). Use their common
   token order (PF-24) to put WETH first. Compare the reserve price ratio
   with the two-swap fee threshold as exact fractions (PF-4). The displayed
   gap and threshold are rounded.
   A failed factory, token-address or reserve read stops the census before
   it reports counts or saves candidates. A failed symbol lookup displays `?`.
   If either Uniswap V2 USDC/WETH reserve is zero, the report shows `?` for
   USDC values and still reports WETH quotes for other pairs.
3. Quote a purchase in the cheaper pool followed by a sale in the other.
   Start at the optimum of the smooth formula from lesson 1, rounded down
   to whole wei. Test this input and its neighbors one wei away. At each
   hop, also find the least starting input that reaches its quoted output
   or one raw unit on either side. Quote every tested input forward,
   rounding down at each swap (PF-4). Keep the largest positive gain found.
   Both the number of positive quotes and the number above the gas estimate
   are lower bounds across possible integer inputs.
4. Screen each quote against the same gas estimate. Lesson 3's WETH/USDC
   control used 156,185 gas inside a fork test at block 26499325. Add 21,000
   and price the resulting 177,185 gas at the census block's base fee.
   The estimate excludes calldata gas and any priority fee. The test trader
   spent its own WETH, and the test had already accessed both pools.
5. Compute the time since each pool's last reserve write (PF-20) and take
   the shorter interval. A `sync()` can write the same balances again
   (PF-5). The interval gives a lower bound on how long the current
   reserve ratio has held.

At block 26527857 the default report, including 15 symbol lookups, used
20,649 contract reads in 73 Multicall3 requests, up to 300 reads per
request (PF-22). Facts and sources are in
[docs/protocol-facts.md](../../docs/protocol-facts.md).

## Endpoint limits observed on 2026-11-26

The default public endpoint counted each call in a JSON-RPC batch. After
roughly 700 to 1,100 calls within half a minute it returned HTTP 429. It
counted one `eth_call` to Multicall3 as one request.

## Observed at block 26527857

Ethereum mainnet, 2026-11-30 11:41:11 UTC. The base fee was 0.176694162
gwei. The Uniswap V2 reserves valued 1 WETH at 1,660.76 USDC (PF-1, PF-3).
All 20,649 contract reads succeeded.

| Measure | Result |
|---|---:|
| SushiSwap pairs | 4,843 |
| Against WETH | 3,426 |
| With the same pair on Uniswap V2 | 1,339 |
| With positive reserves in both pools | 1,264 |
| WETH in the smaller pool | median 0.000003283, 90th percentile 0.1311, 99th percentile 7.0092 |
| Gap between reserve prices | median 954 bps, 90th percentile 10,709,196 bps |
| Outside the fee band (about 60.3 bps) | 939 of 1,264 (74.29%) |
| Positive quote before gas | 764 pairs, 2.439802 WETH (4,051.93 USDC) in total |
| Fixed gas estimate per pair | 31,307,555,093,970 wei (about 0.051994 USDC) |
| Above that estimate | 29 pairs, 2.438393 WETH (4,049.59 USDC) in total after estimated gas |

The age groups below use the most recent reserve write in either pool.
Each measured pair appears in one row.

| Time since last write | All measured | Positive before gas | Above gas estimate |
|---|---:|---:|---:|
| In this block | 0 | 0 | 0 |
| 1 second to <1 minute | 4 | 2 | 0 |
| 1 minute to <1 hour | 61 | 32 | 0 |
| 1 hour to <1 day | 225 | 148 | 2 |
| 1 day to <30 days | 416 | 304 | 5 |
| 30 days or more | 558 | 278 | 22 |
| Total | 1,264 | 764 | 29 |

![At block 26527857, 182 pairs with a reserve write in the past day had a positive quote and 2 exceeded the gas estimate. For pairs with no write in 30 days, the counts were 278 and 22.](figures/gains-by-age.svg)

The table shows the three largest quotes after estimated gas at this block.

| Token | SushiSwap WETH | Uniswap V2 WETH | Gain after estimated gas | Time since last write |
|---|---:|---:|---:|---:|
| `0x9ea3b5b4ec044b70375236a281986106457b20ef` | 1,269.030266 | 0.494250 | 3,763.64 USDC | 6 h |
| `0xdada00a9c23390112d08a1377cc59f7d03d9df55` | 0.263811 | 0.000231 | 198.81 USDC | 32 d |
| `0x368335dff7107a8de1c7e8ca8fd7490c56b187d1` | 0.020000 | 0.000101 | 32.66 USDC | 745 d |

## Reading the result

At block 26527857 nearly three quarters of the measured pairs were outside
the fee band. Yet in half the pairs the smaller pool held at most about
0.000003283 WETH, worth less than 0.01 USDC. Of the 764 positive quotes, 735
failed to cover the estimate. Those 735 gains added up to 0.83131 USDC
before gas. All comparisons used the full charge in wei.

At block 26527857 the single input from the smooth formula found 726
positive quotes. The additional inputs found 38 more, with the same 29
above the estimate.
An earlier replay at block 26499575 raised the count from 706 to 742,
with the same 28 above that block's estimate. That block's estimate was
about 0.04466835 USDC. One of the 678 excluded gains at the original input
was 0.04143304 USDC.

At block 26527857, 2 of the 290 pairs with a reserve write in the preceding
day cleared the estimate (0.69%). The other 288 did not. For pairs whose
latest write was at least a day old, 27 of 974 cleared it (2.77%). The
largest quote came from the first group. These rates describe this block.
At block 26499575 the original single-input search found positive quotes
for 186 of the 306 pairs written in the preceding day. None cleared that
block's estimate.

## What this lesson cannot tell

- **Original RPC replies.** The run at block 26527857 selected state by
  block number. The published pool counts account for all 20,649 reads in
  73 batches. Only the summaries are available here. They cannot show whether every
  batch saw the same block hash, or whether a short batch was offset by an
  oversized one. The raw bytes are unavailable for checking payload lengths,
  address padding or pairs with identical token addresses. Response IDs,
  HTTP headers and retry timings were not recorded. A JSON-RPC error would
  have stopped the original run.
- **Actual proceeds and costs.** The quotes assume each token delivers the
  full output of the first pool to the second. This census neither executed
  the swaps nor measured gas per pair or the cost of transaction ordering.
  Lesson 10 reports its fork test at block 26499575.
- **The best integer input.** Other sizes may return more or make a pair
  profitable. One quote per pair enters the totals.
- **The history of a gap.** The reserve timestamps do not identify when the
  price gap formed, who traded or why it persisted.
- **Other venues and times.** This is one block of WETH pairs shared by two
  exchanges. Other tokens as the starting asset, longer routes, other
  venues and other chains were outside the census.

## Offline checks

Regenerate the figure with `python3 lessons/09-long-tail-census/figures.py`.

```bash
python3 -m unittest discover -s lessons/09-long-tail-census
```
