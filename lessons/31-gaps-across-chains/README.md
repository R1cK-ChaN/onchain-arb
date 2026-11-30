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

The default window is November 30, 2026, 11:15–12:15 UTC, inclusive.
To sample another finalized interval, pass `--start`, `--end` (ISO timestamps
with a UTC offset) and `--step` (seconds). Use whole seconds for both the
clock and the offset. The step must divide the window evenly.
The script uses Ethereum dRPC, Base's public mainnet node and Alchemy's public
Arbitrum endpoint. All three must serve the selected state and the pool and
quoter contracts at that state. The Base fee estimate also needs a block
from Fjord onward (July 10, 2024, 16:00:01 UTC). [PF-189](../../docs/protocol-facts.md#pf-189)

The script caches the block headers it uses and the raw Multicall3 replies in
the ignored `data/` directory. Each reply is keyed by chain, block hash and
call data. It also writes `data/samples-<start>-<end>-<step>.json` with one
row per target time. Start and end in this filename are Unix seconds. A
repeat run reuses completed reads, including after an interruption. To update
an older samples file that lacks the directional prices, rerun the same window.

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
   number. Use Base's millisecond field from Denim onward. Earlier Base
   headers and the other two chains give whole seconds. The three clocks
   describe recorded block times.
   They do not establish when a trader could have seen or acted on each state.
   [PF-66](../../docs/protocol-facts.md#pf-66) · [PF-190](../../docs/protocol-facts.md#pf-190)

3. Take `baseFeePerGas` from each selected block header. At that same hash,
   one Multicall3 reads the pool, quotes and any rollup fee oracles. Convert
   stored prices to USDC per WETH. The raw gap is the higher stored price
   divided by the lower one, minus one. [PF-22](../../docs/protocol-facts.md#pf-22) · [PF-56](../../docs/protocol-facts.md#pf-56) · [PF-187](../../docs/protocol-facts.md#pf-187)

   For the marginal return, quote one input atom in each direction and read
   the ending price. At a tick boundary, a sale can cross an empty range
   before reaching liquidity. For each route, let `r` be the first liquid sell
   price divided by the first liquid buy price, both in USDC per WETH. Keep
   the larger `r × (1 − buy fee) × (1 − sell fee) − 1`. Use exact fractions.
   Count consecutive positive samples as one run while the buy chain stays
   the same. [PF-290](../../docs/protocol-facts.md#pf-290)

4. Price a fixed trade separately. Ask for the USDC needed to buy exactly
   0.1 WETH on one chain and the USDC returned by selling exactly 0.1 WETH
   on the other. Subtract the buy cost from the sale proceeds. These quotes
   include each pool's fee, integer rounding and price impact. Try both
   directions and keep the larger USDC balance change. Each leg uses its
   own pinned state. [PF-59](../../docs/protocol-facts.md#pf-59) · [PF-187](../../docs/protocol-facts.md#pf-187)

5. Budget 150,000 execution gas per leg at its block's base fee, with prior
   token approvals and zero tip. On Base, add the oracle's L1 fee estimate
   for a 300-byte unsigned transaction. Add the operator fee from Isthmus
   onward. On Arbitrum, allow 240 compressed bytes for posting. Gas use and byte lengths are
   scenario inputs. Value each chain's ETH charge at its own WETH/USDC
   stored price, rounding each cost up to the next micro-USDC when needed.
   [PF-6](../../docs/protocol-facts.md#pf-6) · [PF-189](../../docs/protocol-facts.md#pf-189) · [PF-191](../../docs/protocol-facts.md#pf-191)

## Observed on November 30, 2026, 11:15–12:15 UTC

All three pools returned both directional prices and both size quotes at
all 31 targets, two minutes apart. In all 93 pool states, both probes
returned the stored price. The largest difference between any two selected
block timestamps was one second. The balances are rounded down to whole
tokens at the first target.

| Chain | First block at 11:15 | Last block at 12:15 | Largest lag behind target | WETH in pool at 11:15 | USDC in pool at 11:15 |
|---|---:|---:|---:|---:|---:|
| Ethereum | 26527726 | 26528025 | 1 s | 33,426 | 11,829,500 |
| Base | 64234622 | 64252622 | 0 s | 3,519 | 1,183,866 |
| Arbitrum One | 528828184 | 528840519 | 0 s | 12,054 | 2,860,983 |

The gap columns give minimum, median, 95th percentile and maximum, in
basis points, over the same 31 targets. The percentiles use nearest rank.
“Above fees” counts a strictly positive marginal return in either direction.

| Chain pair | Raw gap (bp) | After both swap fees (bp) | Above fees | Same-direction positive runs |
|---|---|---|---:|---:|
| Ethereum / Base | 0.012 / 1.186 / 4.233 / 4.290 | −9.985 / −8.813 / −5.768 / −5.712 | 0/31 | 0 |
| Ethereum / Arbitrum | 0.016 / 1.082 / 4.208 / 4.953 | −9.981 / −8.916 / −5.794 / −5.050 | 0/31 | 0 |
| Base / Arbitrum | 0.091 / 0.462 / 1.503 / 1.536 | −9.906 / −9.536 / −8.496 / −8.463 | 0/31 | 0 |

For 0.1 WETH per leg, the table shows the change in USDC across both chains,
in the better direction at each target. It assumes zero bridging cost.

| Chain pair | Median after swap fees, before gas | After gas, worst | After gas, median | After gas, best | Positive after gas |
|---|---:|---:|---:|---:|---:|
| Ethereum / Base | −0.147676 | −0.240066 | −0.204184 | −0.149240 | 0/31 |
| Ethereum / Arbitrum | −0.149351 | −0.243250 | −0.208203 | −0.141610 | 0/31 |
| Base / Arbitrum | −0.160016 | −0.171694 | −0.166266 | −0.148802 | 0/31 |

![For 0.1 WETH per leg, every pair lost money after modeled gas at all 31 targets. The smallest loss was 0.141610 USDC between Ethereum and Arbitrum.](figures/after-gas.svg)

## Reading the result

The widest gap and smallest modeled loss both occurred at 11:55 UTC.
Ethereum priced WETH 4.953 bp above Arbitrum. With both fees at 500 ppm,
the sell price would need to exceed the buy price by about 10.0075 bp
to break even at vanishing size.

Buying 0.1 WETH on Arbitrum at block 528836197 cost 165.642045 USDC.
Selling it on Ethereum at block 26527925 returned 165.557200 USDC.
The two quotes lost 0.084845 USDC before gas. Arbitrum added 0.005007 USDC
in modeled gas and Ethereum added 0.051758 USDC, for a loss of
**0.141610 USDC**. The quotes include fees, rounding and price impact.
The table reports their combined result in the better direction.

![The three pairs stay below zero after both swap fees at all 31 targets. Ethereum and Arbitrum come closest at 11:55 UTC.](figures/gaps.svg)

The chart shows each target separately. There was no positive sampled
stretch to time. A gap could open and close between the two-minute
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

The tests need no chain data. They cover time matching, fractional UTC
offsets, hash-pinned pool quotes in both token orders, tick boundaries,
fee thresholds, run lengths and gas across Base upgrades. Run
`python3 -B "$L/figures.py"` to redraw both published figures. The script
includes the plot values, so this also works without cached samples.

The published files and the local cache omit JSON-RPC response IDs and HTTP
headers. Neither can show whether the November 30 run received a reply with
the wrong ID or a 429 with a date in `Retry-After`. A retry changes the wait
between requests. Each pool read still uses the selected block hash.

With the default window cached, replay the original contract replies and
check the figures against the samples.

```bash
python3 -B "$L/gaps.py" --offline
python3 -B "$L/figures.py" --check
```
