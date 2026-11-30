# Lesson 15: Routing by prices

Lesson 11 found profitable cycles that shared a pool. Taking the first cycle
changes the reserves seen by the second. Here both trades are sized together.
At block 26,527,474, the joint route used 20 pools. Its integer replay gained
216,171,870,733 wei more than taking the best remaining simple WETH cycle
each time, before gas.

## Run it

Run this command from the repository root with Python 3 and its standard library.

```bash
python3 lessons/15-routing-by-prices/routing.py --block 26527474
```

The first run reads Ethereum through a free public RPC endpoint. It makes
batches of up to 300 calls through Multicall3 and backs off on HTTP 429.
It rejects a truncated reply before using it to count pools. It checks the
block hash again before saving the raw reserves in
`data/pools-26527474.json`. Subsequent runs with that block use the cache
offline. A fresh download needs an endpoint that still serves the block.

Omit `--block` to sample one finalized block. Add `--show-trades` to print
each integer input and output in funding order. The default checks single
cycles of every length. On a denser graph, `--max-hops N` can limit the two
cycle benchmarks. The price solver always uses the whole retained graph.

## What it does

**Select the graph.** Start with every SushiSwap V2 pair, its Uniswap V2
counterpart if one exists, and the Uniswap V2 WETH pair of every token
encountered. This is lesson 11's universe. Drop empty pools and pools with
no reserve update in the 30 days ending at the block. An update can come
from adding or removing liquidity as well as from a swap. [PF-2, PF-3,
PF-5, PF-20, PF-21, PF-22 and PF-24](../../docs/protocol-facts.md).

A direct WETH pool must hold at least 1 WETH. For any other pool, value
each reserve using the token's qualifying direct pool with the most WETH.
Keep the pool only if both reserves clear 1 WETH at those prices. The
comparison uses integer reserve ratios. This is a depth filter. The solver
chooses its own prices afterward.

**Find a trade for each pool.** Let a price be the value of one raw token
unit in wei, with the WETH price fixed at one. Suppose a pool holds `x`
units of the input token and `y` of the output token. At trial prices
`p_in` and `p_out`, its best trade maximizes the value received less the
value spent. Writing `f` for the fee multiplier in PF-4, the continuous size
comes from setting the marginal value of the output equal to the input price.

```text
k = sqrt(f * p_out * y / (p_in * x))
input = x * (k - 1) / f
output = y * (k - 1) / k
```

Use the direction with `k > 1`. When neither direction qualifies, leave
the pool alone. These are fractional sizes for the optimization model.
The replay uses whole raw units. [PF-4](../../docs/protocol-facts.md#pf-4).

**Bring the trades into balance.** At any positive trial prices, adding
the best gain of each pool gives an upper bound. Every portfolio of trades
that ends with only WETH must fit under it. The same bound covers the WETH
gain if some other tokens are left over, since their prices are positive.
If all non-WETH inputs and outputs cancel, the chosen trades attain the bound.

The solver changes one token price at a time to bring that token's net flow
to zero. A surplus calls for a lower price, which gives the pools less
reason to pay out that token. At fixed neighboring prices, each pool has a range where
it stays idle. In the square root of the token price, its gain outside that
range is a quadratic. Sorting the range endpoints lets the solver find the
minimum of their sum in one coordinate. Changing the next price can disturb
an earlier balance, so it repeats the sweep. It stops when the sum of the
absolute non-WETH imbalances, valued at the solved prices, falls below
`10^-8` wei. This implements the price decomposition of Diamandis, Resnick,
Chitra and Angeris, with a coordinate solver for V2 pools. [Paper, §2 and
appendix A](https://arxiv.org/pdf/2302.04938).

**Compare with cycles.** Enumerate directed simple cycles that start and end
in WETH. A token appears once before the return, and parallel pools can form
a two-hop cycle. Fold each path as in lesson 11 to bound its profit over all
sizes. Work backward from the last hop to find the largest starting input
that fits every pool's remaining reserve capacity after integer rounding.
Try inputs near the continuous optimum within that limit, including the
cheapest inputs that buy a given whole unit at an intermediate hop. For close calls, the
code checks the remaining integer range when it is small enough. It reports
any gap between the best integer quote and the bound. Greedy takes the best
quote, credits the full input to each pool, subtracts its integer output,
and sizes every affected cycle again. [PF-23](../../docs/protocol-facts.md#pf-23).

**Round the joint route.** Rounding each pool separately could spend one
more unit of a token than the other pools deliver. Build a tree from WETH
through the active pools. Size the trades outside the tree first, rounding
the more valuable raw unit of each pair. Then work from the leaves back
toward WETH. Each leaf has one pool left to settle its balance. Sell a
surplus, or buy enough to cover a shortage. Replay each swap with PF-4 and
carry its full output into inventory. Integer output can leave a small token
surplus. Only the WETH left after returning the starting inventory counts.

## Observed at block 26527474

Ethereum mainnet, 2026-11-30 10:24:23 UTC. Block hash
`0x5a6abff96178e39c3cd1ca759b1a7788df1a864eb7e98aef18690857152e2e02`.
The reader found 4,843 SushiSwap pairs and read 6,778 distinct pools across
the two venues in 93 Multicall3 batches.

| Result of the filter at this block | Pools |
|---|---:|
| Empty on at least one side | 146 |
| Last reserve update more than 30 days earlier | 4,410 |
| No qualifying WETH reference for at least one token | 375 |
| Below the 1 WETH depth threshold | 1,382 |
| Retained, across 376 tokens | 465 |

| Method at this block | Gross WETH gained | Pools used |
|---|---:|---:|
| Best single cycle, integer hops | 0.000024954763287748 | 3 |
| Greedy cycles, integer hops | 0.000043366379801771 | 20 distinct |
| Joint optimum, continuous estimate | 0.000043582551673969742 | 20 |
| Joint route, integer replay | 0.000043582551672504 | 20 |

There were 3,096 directed simple WETH cycles, from two to ten hops. The
best single cycle started with 0.004223953820444181 WETH. Greedy took eight
cycles and used one pool twice. In every round the chosen profit matched
the integer upper bound for that round. After the eighth round, the profit
bound was zero wei for every simple cycle starting and ending in WETH.

The price solver took 1,037 sweeps. Its non-WETH imbalance was
`9.824 × 10^-9` wei at the solved prices. Evaluating the bound again with
exact price fractions and an integer square root gives an upper limit of
43,582,551,673,970 wei, rounded upward. The integer route finished
**1,466 wei** below that limit. It also left five token balances worth about
1.7340 wei together at the solved prices, excluded from the WETH figure.

![At block 26527474, the joint integer replay gained 216,171,870,733 wei more than greedy before gas and finished 1,466 wei below the upper bound.](figures/route-shortfalls.svg)

## Reading the result

At this block, greedy earned 99.50399% of the joint upper bound. It sold
REVV for WETH twice through the same pool. Its first sale changed the
reserves for its second sale. The joint route sized both purchases together
and used that exit once. One purchase supplied 32,745.666741457936265295
REVV and the other supplied 76,637.585113122889702826 REVV. The route
sold all 109,383.251854580825968121 REVV for 0.004637437274027930 WETH.

The earlier measurement at block 26,527,347 reported a gross advantage of
99,559,320 wei for the joint route. At block 26,527,474 the advantage grew
to 216,171,870,733 wei. The original and corrected cycle benchmarks chose
identical trades on the new snapshot.

A small offline example makes the difference easier to see. One pool holds
1,000,000 W and 2,000,000 A. Two others each hold 1,000,000 A and 1,000,000 W.
The best single cycle gains 56,306 raw W units. Greedy gains 83,851. The
joint replay buys 340,654 A in one trade, sells 170,327 A into each exit,
and keeps 84,416 W. The shared purchase changes the size of both sales.

For the real snapshot, **the 20 swaps admit a balance-funded order**.
A contract starting with 0.005605075055345212 WETH could pay every input
in the printed order and recover that principal. Each pool is used once.
This checks the token balances needed for one atomic transaction under
the reserve model. It would require a contract that holds the starting
WETH or borrows and repays it, transfers each input, and calls the swaps.
Any borrowing fee would reduce the gain. [PF-7 and PF-9](../../docs/protocol-facts.md#pf-7).

Gas is outside the objective. With a fixed charge for using a pool, even
a tiny trade incurs the full charge. Skipping that pool can change the
sizes in several others. Each pool now needs an on/off decision as well
as a trade size. Finding the best subset is a mixed-integer optimization
problem. [Angeris et al., *Optimal Routing for Constant Function Market
Makers*](https://arxiv.org/abs/2204.05238).

## What this lesson cannot tell

The upper bound covers the selected pools and their reserves at this one
block. The depth marks come from those pools, so a distorted direct price
can change which pools pass. The integer replay gives a feasible result
within the stated gap. The exact best integer routing and the minimum
working capital for it were not established. The cycle benchmark did not
check whether profitable cycles remained among tokens other than WETH.

No local fork execution was run. Transfer taxes, transfer restrictions or
balances that change during a swap can break the quoted route. Lessons 10
and 11 observed such failures. Actual token delivery, gas use, borrowing
terms, transaction inclusion and profit after costs remain unchecked here.

## Offline checks

Regenerate the figure with `python3 lessons/15-routing-by-prices/figures.py`.

```bash
python3 -m unittest discover -s lessons/15-routing-by-prices
```

On the fixtures from lessons 1 and 11, the continuous starting input rounded
down matches the formula. The integer replay spends one more raw input unit
on each fixture. In lesson 1 it gains the same 48.111576 USDC. In lesson 11
it gains 0.152225468097665026 WETH, one wei below the cycle walk at the
rounded-down input.

The cycle tests cover full and nearly full input reserves. A four-pool test
gives every simple WETH cycle a zero profit bound while A → B → A still
earns A. Other tests check shared reserves, the split-purchase example,
the filter cutoffs, truncated Multicall3 replies, cache reuse, a changed
block hash and an HTTP 429 response.
