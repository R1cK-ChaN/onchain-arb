# Lesson 31: WETH/USDC gaps across three chains

Buying WETH on one chain and selling it on another takes two separate fills.
How often do their prices differ enough to cover both swaps? This lesson
compares one Uniswap V3 pool each on Ethereum, Base and Arbitrum One.

## Run it

Run from the repository root with Python 3.9 or later.

```bash
L=lessons/31-gaps-across-chains
python3 "$L/gaps.py"
```

The default window is November 30, 2026, 05:00–11:00 UTC, inclusive.
To sample another finalized interval, pass `--start`, `--end` (ISO timestamps
with a UTC offset) and `--step` (seconds). The step must divide the window
evenly. A fresh run needs free RPCs that still serve the window's state.
The script uses Ethereum dRPC, Base's public mainnet node and Alchemy's
public Arbitrum endpoint. Arbitrum's official RPC lacked the early state in
this window. The public Alchemy endpoint returned it without an account.

The script caches the block headers it uses and the raw Multicall3 replies in
the ignored `data/` directory. Each reply is keyed by chain, block hash and
call data. It also writes `data/samples-<start>-<end>-<step>.json` with one
row per target time. Start and end in this filename are Unix seconds. A
repeat run reuses completed reads, including after an interruption.

## What it does

1. Find the factory, WETH and QuoterV2 on each chain's Uniswap deployment page.
   Take native USDC from Circle's address list. Ask each factory for the
   WETH/USDC pool at fee tier 500. At every sampled block, check its address,
   token order, fee and decimals. The pool contracts are listed below. The
   fact entries link to the deployment pages and discovery calls.

   | Chain | Selected Uniswap V3 pool | Deployment and lookup |
   |---|---|---|
   | Ethereum | `0x88e6a0c2ddd26feeb64f039a2c41296fcb3f5640` | [PF-55](../../docs/protocol-facts.md#pf-55), [PF-187](../../docs/protocol-facts.md#pf-187) |
   | Base | `0xd0b53d9277642d899df5c87a3966a349a798f224` | [PF-188](../../docs/protocol-facts.md#pf-188) |
   | Arbitrum One | `0xc6962004f452be9203591991d15f6b388e09e8d0` | [PF-190](../../docs/protocol-facts.md#pf-190) |

2. Starting below each chain's finalized head, narrow the search until two
   adjacent headers bracket the target. Check the child's parent hash and
   require `block time <= target < child time`. Ties go to the highest block
   number. Use Base's millisecond field and the header's whole seconds on
   Ethereum and Arbitrum. The three clocks describe recorded block times.
   They do not establish when a trader could have seen or acted on each state.
   [PF-66](../../docs/protocol-facts.md#pf-66) · [PF-190](../../docs/protocol-facts.md#pf-190)

3. Read each pool and its gas inputs in one Multicall3 at the selected block
   hash. Use the pool's square-root price and token order to put both sides
   in USDC per WETH. Let `r` be the higher price divided by the lower price.
   The raw gap is `r − 1`. The marginal return after fees is
   `r × (1 − buy fee) × (1 − sell fee) − 1`. Both use exact fractions.
   A positive return clears the two fees at vanishing size. Count runs of
   consecutive positive samples in the same buy direction. A change of
   direction starts a new run.
   [PF-22](../../docs/protocol-facts.md#pf-22) · [PF-56](../../docs/protocol-facts.md#pf-56) · [PF-187](../../docs/protocol-facts.md#pf-187)

4. Price a fixed trade separately. Ask for the USDC needed to buy exactly
   0.1 WETH on one chain and the USDC returned by selling exactly 0.1 WETH
   on the other. Subtract the buy cost from the sale proceeds. These quotes
   include each pool's fee, integer rounding and price impact. Try both
   directions and keep the larger USDC balance change. Each leg uses its
   own pinned state. [PF-59](../../docs/protocol-facts.md#pf-59) · [PF-187](../../docs/protocol-facts.md#pf-187)

5. Budget 150,000 execution gas per leg at its block's base fee, with prior
   token approvals and zero tip. On Base, add the oracle's L1 fee estimate
   for a 300-byte unsigned transaction and its operator fee. On Arbitrum,
   allow 240 compressed bytes for posting. Gas use and byte lengths are
   scenario inputs. Value each chain's ETH charge at its own WETH/USDC
   midpoint, rounding each cost up to the next micro-USDC when needed.
   [PF-6](../../docs/protocol-facts.md#pf-6) · [PF-189](../../docs/protocol-facts.md#pf-189) · [PF-191](../../docs/protocol-facts.md#pf-191)

## Observed on November 30, 2026, 05:00–11:00 UTC

All three pools returned prices and both size quotes at all 73 targets,
five minutes apart. The largest difference between any two selected block
timestamps was one second. The pool balances below are rounded down to
whole tokens at the first target.

| Chain | First block at 05:00 | Last block at 11:00 | Largest lag behind target | WETH in pool at 05:00 | USDC in pool at 05:00 |
|---|---:|---:|---:|---:|---:|
| Ethereum | 26525855 | 26527651 | 1 s | 33,301 | 12,309,257 |
| Base | 64122122 | 64230122 | 0 s | 3,439 | 1,307,356 |
| Arbitrum One | 528752888 | 528825193 | 0 s | 11,915 | 3,095,240 |

The gap columns give minimum, median, 95th percentile and maximum, in
basis points, over the same 73 targets. The percentiles use nearest rank.
“Above fees” counts a strictly positive marginal return in either direction.

| Chain pair | Raw gap (bp) | After both swap fees (bp) | Above fees | Same-direction positive runs |
|---|---|---|---:|---:|
| Ethereum / Base | 0.032 / 0.978 / 3.297 / 3.639 | −9.965 / −9.021 / −6.704 / −6.362 | 0/73 | 0 |
| Ethereum / Arbitrum | 0.010 / 1.074 / 3.066 / 5.649 | −9.987 / −8.924 / −6.935 / −4.354 | 0/73 | 0 |
| Base / Arbitrum | 0.006 / 0.504 / 2.149 / 2.655 | −9.992 / −9.494 / −7.851 / −7.345 | 0/73 | 0 |

For 0.1 WETH per leg, the table shows the change in USDC across both chains,
in the better direction at each target. It assumes zero bridging cost.

| Chain pair | Median after swap fees, before gas | After gas, worst | After gas, median | After gas, best | Positive after gas |
|---|---:|---:|---:|---:|---:|
| Ethereum / Base | −0.152001 | −0.224698 | −0.197712 | −0.137768 | 0/73 |
| Ethereum / Arbitrum | −0.149947 | −0.227156 | −0.202016 | −0.128951 | 0/73 |
| Base / Arbitrum | −0.160278 | −0.176101 | −0.166562 | −0.129740 | 0/73 |

![For 0.1 WETH per leg, every chain pair showed a modeled loss after gas at all 73 targets. The smallest loss was 0.128951 USDC between Ethereum and Arbitrum.](figures/after-gas.svg)

## Reading the result

The widest gap was also the smallest modeled loss. At 10:50 UTC Ethereum
priced WETH 5.649 bp above Arbitrum. The raw gap needed to break even
at vanishing size was about 10.0075 bp. Buying 0.1 WETH
on Arbitrum at block 528823207 cost 166.171958 USDC. Selling the same size
on Ethereum at block 26527601 returned 166.098480 USDC. The quotes lost
0.073478 USDC before gas. The Arbitrum gas allowance added 0.005074 USDC
and Ethereum added 0.050399 USDC, for a total loss of **0.128951 USDC**.

Depth mattered little at this size. Across the window, the largest
difference between a size quote and its fee-only spot value was under
0.07 bp on either leg in any pool. Each pool still charged its swap fee.
Even the widest observed gap fell short before gas.

![The three chain pairs stay below zero after swap fees at all 73 targets. Ethereum and Arbitrum come closest at 10:50 UTC.](figures/gaps.svg)

The chart shows each target separately. There was no positive sampled
stretch to time. A gap could open and close between the five-minute
observations. When a run does appear, the script reports the time from
its first positive sample to its last. A single positive sample has a
measured span of zero.

## What this lesson cannot tell

Buying on one chain uses USDC and leaves WETH there. Selling on the other
uses WETH and leaves USDC there. The calculation assumes inventory on both
sides and values the two USDC balances at par. Repeating the same direction
uses up that inventory. Returning the proceeds takes time and may incur a
bridge fee or another swap. This lesson measures neither the rebalancing
cost and delay nor the capital cost of holding inventory.

The two fills can occur at different prices, and one leg can fail after the
other has filled. The quotes do not measure that price risk, actual
inclusion times, or the gas a particular route would consume. In a separate
study covering September 2023 through August 2024, Öz et al. found that
66.96% of the cross-chain arbitrages they identified used inventory already
in place. The pool samples here identify no individual trader or fill.
[Öz et al., arXiv:2501.17335](https://arxiv.org/abs/2501.17335)

## Offline checks

Run the tests from the repository root.

```bash
L=lessons/31-gaps-across-chains
python3 -B -m unittest discover -s "$L" -v
```

Run `python3 -B "$L/figures.py"` to regenerate the after-gas figure from the table and the spot-gap figure if the samples are cached.

The tests need no chain data. They cover rightmost time matches, timestamp
ties, Base's subsecond boundary, token order, the exact two-fee break-even
point, run lengths and gas arithmetic. With the default window already
cached, replay the original contract replies and verify the figure.

```bash
python3 -B "$L/gaps.py" --offline
python3 -B "$L/figures.py" --check
```
