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
python3 lessons/09-long-tail-census/census.py --block 26527251
```

The first command selects the latest block and pins every read to it. The
second reproduces the observation below while the endpoint keeps that
block's state. Both use read-only calls to a free public Ethereum node.

## What it does

1. List the SushiSwap factory's pairs (PF-21). For each pair against WETH,
   look up the same two tokens on Uniswap V2 (PF-2).
2. Read both pools' reserves at the pinned block (PF-3). Use their common
   token order (PF-24) to put WETH first. Compare the reserve price ratio
   with the two-swap fee threshold as exact fractions (PF-4). The displayed
   gap and threshold are rounded.
3. Quote a purchase in the cheaper pool followed by a sale in the other.
   Start at the optimum of the smooth formula from lesson 1, rounded down
   to whole wei. Test this input and its neighbors one wei away. At each
   hop, also find the least starting input that reaches its quoted output
   or one raw unit on either side. Quote every tested input forward,
   rounding down at each swap (PF-4). Keep the largest positive gain found.
   The counts are lower bounds across possible integer inputs.
4. Screen each quote against the same gas estimate. Lesson 3's WETH/USDC
   control used 156,185 gas inside a fork test at block 26499325. Add 21,000
   and price the resulting 177,185 gas at the census block's base fee.
   The estimate excludes calldata gas and any priority fee. The control
   used its own tokens and had already accessed the pools.
5. Record the time since the later of the two reserve writes (PF-5, PF-20).
   A `sync()` can write the same balances again. The elapsed time gives a
   lower bound on how long the current reserve ratio has held.

At block 26527251 the default report, including 15 symbol lookups, used
20,649 contract reads in 73 Multicall3 requests, up to 300 reads per
request (PF-22). Facts and sources are in
[docs/protocol-facts.md](../../docs/protocol-facts.md).

## Endpoint limits observed on 2026-11-26

The default public endpoint counted each call in a JSON-RPC batch. After
roughly 700 to 1,100 calls within half a minute it returned HTTP 429. It
counted one `eth_call` to Multicall3 as one request.

## Observed at block 26527251

Ethereum mainnet, 2026-11-30 09:39:35 UTC. The base fee was 0.201063089
gwei. The Uniswap V2 reserves valued 1 WETH at 1,654.47 USDC (PF-1, PF-3).

| Measure | Result |
|---|---:|
| SushiSwap pairs | 4,843 |
| Against WETH | 3,426 |
| With the same pair on Uniswap V2 | 1,339 |
| With positive reserves in both pools | 1,264 |
| WETH in the smaller pool | median 0.000003283, 90th percentile 0.1311, 99th percentile 6.9980 |
| Gap between reserve prices | median 951 bps, 90th percentile 10,709,196 bps |
| Outside the fee band (about 60.3 bps) | 935 of 1,264 (73.97%) |
| Positive quote before gas | 760 pairs, 2.439751 WETH (4,036.49 USDC) in total |
| Fixed gas estimate per pair | 35,625,363,424,465 wei (about 0.058941 USDC) |
| Above that estimate | 29 pairs, 2.438268 WETH (4,034.04 USDC) in total after estimated gas |

The age groups below use the most recent reserve write in either pool.
Each measured pair appears in one row.

| Time since last write | All measured | Positive before gas | Above gas estimate |
|---|---:|---:|---:|
| In this block | 0 | 0 | 0 |
| 1 second to <1 minute | 3 | 1 | 0 |
| 1 minute to <1 hour | 75 | 41 | 0 |
| 1 hour to <1 day | 220 | 140 | 2 |
| 1 day to <30 days | 408 | 300 | 5 |
| 30 days or more | 558 | 278 | 22 |
| Total | 1,264 | 760 | 29 |

![At block 26527251, 182 pairs with a reserve write in the past day had a positive quote and 2 exceeded the gas estimate. For pairs with no write in 30 days, the counts were 278 and 22.](figures/gains-by-age.svg)

The table shows the three largest quotes after estimated gas at this block.

| Token | SushiSwap WETH | Uniswap V2 WETH | Gain after estimated gas | Time since last write |
|---|---:|---:|---:|---:|
| `0x9ea3b5b4ec044b70375236a281986106457b20ef` | 1,269.030 | 0.494 | 3,749.37 USDC | 4 h |
| `0xdada00a9c23390112d08a1377cc59f7d03d9df55` | 0.264 | 0.000231 | 198.05 USDC | 32 d |
| `0x368335dff7107a8de1c7e8ca8fd7490c56b187d1` | 0.020 | 0.000101 | 32.53 USDC | 745 d |

## Reading the result

At block 26527251 nearly three quarters of the measured pairs were outside
the fee band. Yet in half the pairs the smaller pool held at most about
0.000003283 WETH, worth less than 0.01 USDC. Of the 760 positive quotes, 731
failed to cover the estimate. Those 731 gains added up to 0.74405 USDC
before gas. All comparisons used the full charge in wei.

Testing more inputs matters most for these small gains. At block 26527251
the single input from the smooth formula found 722 positive quotes. The
additional inputs found 38 more, with the same 29 above the estimate.
Replaying the earlier block 26499575 raised the count from 706 to 742,
with the same 28 above that block's estimate. That block's estimate was
about 0.04466835 USDC. One of the 678 excluded gains at the original input
was 0.04143304 USDC.

At block 26499575, 306 measured pairs had a reserve write in the preceding
day. The original input gave a positive quote on 186 of them, and none
exceeded the estimate. At block 26527251 the corresponding counts with the
revised search were 298, 182 and 2. One of those two had the largest quote
in the census. A recent reserve write alone tells us little about whether a
quote will cover gas.

## What this lesson cannot tell

- **Actual proceeds and costs.** The quotes assume each token delivers the
  full output of the first pool to the second. This census neither executed
  the swaps nor measured gas per pair or the cost of transaction ordering.
  `--save FILE` writes the block, inputs and gross quotes above the estimate
  for a local fork test. Lesson 10 reports its test at block 26499575.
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
