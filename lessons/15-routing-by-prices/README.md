# Lesson 15: Routing by prices

Lesson 11 found profitable cycles that shared a pool. Taking the first cycle
changes the reserves seen by the second. Here both trades are sized together.
At block 26,527,857, the joint route used 26 pools. Its integer replay gained
503,812,604,846 wei more than the greedy cycle strategy, before gas.

## Run it

Run this command from the repository root with Python 3 and its standard library.

```bash
L=lessons/15-routing-by-prices
python3 "$L/routing.py" --block 26527857 --rpc-url https://eth.drpc.org --show-trades
```

The reader asks for the block header, reads up to 300 calls per Multicall3
batch, then asks for the header again and checks its number and hash.
It saves the raw replies and request records under `data/rpc-26527857/`.
If interrupted, repeat the command to reuse completed requests. The reader
backs off on HTTP 429 and rejects incomplete batches. It also writes the
decoded pools to `data/pools-26527857.json`. Replay decodes the raw replies
again, including when an older pool file exists.

A fresh download needs a free endpoint that serves the chosen block's state.
The command above selects dRPC. Without `--rpc-url`, the reader uses
`RPC_URL` if set, then PublicNode.

Omit `--block` to sample one finalized block. In that mode the reader checks
the pinned header against the finalized header it just received.
Add `--show-trades` to print each integer input and output in funding order.
The default checks single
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
Keep the pool if both reserves are worth at least 1 WETH at those prices. The
comparison uses integer reserve ratios. This is a depth filter. The solver
chooses its own prices afterward.

**Find a trade for each pool.** Let a price be the value of one raw token
unit in wei, with the WETH price fixed at one. Suppose a pool holds `x`
units of the input token and `y` of the output token. At trial prices
`p_in` and `p_out`, its best trade maximizes the value received less the
value spent. Writing `f` for the fee multiplier in PF-4, first find the
size at which the marginal value of the output equals the input price.

```text
k = sqrt(f * p_out * y / (p_in * x))
input = x * (k - 1) / f
output = y * (k - 1) / k
```

Use the direction with `k > 1`. When neither direction qualifies, leave
the pool alone. Limit the input to the remaining reserve capacity and
recompute the output with PF-4 if that limit binds. These sizes can be
fractional. The replay uses whole raw units.
[PF-4](../../docs/protocol-facts.md#pf-4) and [PF-23](../../docs/protocol-facts.md#pf-23).

**Bring the trades into balance.** At any positive trial prices, adding
the best gain of each pool gives an upper bound. Every portfolio of trades
that ends with only WETH must fit under it. The same bound covers the WETH
gain if some other tokens are left over, since their prices are positive.
The continuous trades attain the unrounded bound when all non-WETH inputs
and outputs cancel exactly. Integer rounding can leave a gap.

The solver changes one token price at a time to bring that token's net flow
to zero. A surplus calls for a lower price, which gives the pools less
reason to pay out that token. With neighboring prices fixed, a pool can be
idle, trade at the marginal price, or use all the room in its input reserve.
The solver sorts the prices where a pool changes between these cases and
finds a price that balances the token. Changing the next price can disturb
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
surplus up to that pool's input limit, or buy enough to cover a shortage.
If a tree pool cannot supply the rounded demand, round the trades outside
the tree down and retry. Halve those sizes if more room is needed.
Replay each swap with PF-4 and carry its full output into inventory.
Only the WETH left after returning the starting inventory counts.
[PF-23](../../docs/protocol-facts.md#pf-23).

## Observed at block 26527857

Ethereum mainnet, 2026-11-30 11:41:11 UTC. Block hash
`0x07cf80d5233e0ef500407fa859f55b56e4a677d8186902191240285592fbcff4`.
The reader found 4,843 SushiSwap pairs and read 6,778 distinct pools across
the two venues in 93 Multicall3 batches.

| Result of the filter at this block | Pools |
|---|---:|
| Empty on at least one side | 146 |
| Last reserve update more than 30 days earlier | 4,411 |
| No qualifying WETH reference for at least one token | 374 |
| Below the 1 WETH depth threshold | 1,382 |
| Retained, across 376 tokens | 465 |

| Method at this block | Gross WETH gained | Pools used | Upper bound minus integer gain (wei) |
|---|---:|---:|---:|
| Best single cycle, integer hops | 0.000024954763287748 | 3 | 24,763,358,944,147 |
| Greedy cycles, integer hops | 0.000049214309616019 | 24 distinct | 503,812,615,876 |
| Joint route, continuous estimate | 0.000049718122231894638 | 26 | — |
| Joint route, integer replay | 0.000049718122220865 | 26 | 11,030 |

There were 3,096 directed simple WETH cycles, from two to ten hops. The
best single cycle started with 0.004223953820444181 WETH. Greedy made 32
swaps over ten rounds and used four pools more than once. In nine rounds
the chosen gain reached that round's integer upper bound. In round six it
was 378,138,555 wei below the bound. After round ten the remaining profit
bound was zero for every simple WETH cycle.

The price solver took 1,573 sweeps. Its non-WETH imbalance was
`9.868 × 10^-9` wei at the solved prices. Evaluating the bound with exact
price fractions gave an upper limit of 49,718,122,231,895 wei, rounded up.
The integer route finished 11,030 wei below it. It also left six token
balances worth about 3.1055 wei together at the solved prices, excluded
from the WETH gain.

![At block 26527857, the best single cycle fell 24,763,358,944,147 wei short of the upper bound, greedy cycles fell 503,812,615,876 wei short, and the joint integer replay fell 11,030 wei short.](figures/route-shortfalls.svg)

## Reading the result

At this block, greedy earned 98.98666% of the whole-graph upper bound.
It sold REVV for WETH twice through the same pool. Its first sale changed
the reserves for its second sale. The joint route sized both purchases
together. One supplied 46,760.208037329116828034 REVV and the other
71,519.761419691302597966 REVV. It sold all 118,279.969457020419426000
REVV for 0.005013974976735287 WETH in one swap.

At block 26,527,474 the previous measurement reported a joint advantage of
216,171,870,733 wei over greedy. At block 26,527,857 it was 503,812,604,846
wei. Replaying the new reserves with the earlier router gave the same
joint integer gain.

A small offline example makes the difference easier to see. One pool holds
1,000,000 W and 2,000,000 A. Two others each hold 1,000,000 A and 1,000,000 W.
The best single cycle gains 56,306 raw W units. Greedy gains 83,851. The
joint replay buys 340,654 A in one trade, sells 170,327 A into each exit,
and keeps 84,416 W. The shared purchase changes the size of both sales.

For the real snapshot, **the 26 swaps admit a balance-funded order**.
A contract starting with 0.004964256854514422 WETH could pay every input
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

The original capture is unavailable. Its cache use, raw replies and retry
history remain unknown. On 2026-12-01 UTC we started with an empty
`data/` and requested the historical state again. PublicNode returned the
published header for block 26527857 and HTTP 403 for the first factory
read. dRPC supplied the complete pool reads. For each request we kept the
provider, parameters and each attempt's UTC time, HTTP status,
`Retry-After` if present, and unmodified response body. The new evidence
covers the discarded pools as well as the retained ones.

At each of blocks 26527474 and 26527857, dRPC returned matching opening
and closing headers and 93 complete pool batches. Across both blocks and
the extra metadata batch, we saved 229 HTTP responses from the two
providers. Of these, 36 were HTTP 429, all without `Retry-After`. The
reader retried each successfully. The earlier router reproduced the
216,171,870,733 wei advantage at block 26527474. At block 26527857 the
filter, route sizes, gains and bounds matched the published values. The
earlier router also gave the same integer gain on those reserves.
File-only replay reproduced both reports, both decoded snapshots, the
value-by-value comparisons and the published SVG byte for byte.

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

From the repository root, replay the saved requests for either published
block. The provider URL selects the local evidence directory. The first
command prints the routes. The next two compare the published numbers with
the recomputed values. The last command uses `cmp` on both pool files, both
route reports, both comparison tables and the figure.

```bash
L=lessons/15-routing-by-prices
RPC=https://eth.drpc.org
python3 -B "$L/routing.py" --block 26527857 --rpc-url "$RPC" --show-trades --offline
python3 -B "$L/compare.py" --block 26527857 --rpc-url "$RPC" --offline
python3 -B "$L/compare.py" --block 26527474 --rpc-url "$RPC" --offline
sh "$L/data/replay.sh"
```

To collect fresh evidence, start with an empty `data/` and run the same
Python commands without `--offline`. The comparison saves the earlier
router from commit `bcd9557` on its first run and checks the three source
files by SHA-256 on every replay. Its separate metadata batch checks the
unit used for the REVV trades. [PF-482](../../docs/protocol-facts.md#pf-482)

The unit tests use small fixtures and run without the evidence directory.

```bash
python3 -m unittest discover -s lessons/15-routing-by-prices
```

On the fixtures from lessons 1 and 11, the continuous starting input rounded
down matches the formula. The integer replay spends one more raw input unit
on each fixture. In lesson 1 it gains the same 48.111576 USDC. In lesson 11
it gains 0.152225468097665026 WETH, one wei below the cycle walk at the
rounded-down input.

In the two-pool capacity test, set `k = 10^16` and `u = 10^30`. The
reserves in (WETH wei, raw A) are `(997k, 4000u)` and `(9000k, 3988u)`.
Without the cap, the price solution buys and sells `2000u` A. The second
pool would overflow, so the earlier replay returned zero. With the cap,
the single cycle gains
16.518719506223475190 WETH. The joint replay leaves some A unsold and
gains 16.518719506223475191 WETH, one wei below the rounded upper bound.

In a four-pool test, every simple WETH cycle has a zero profit bound,
while A → B → A still earns A. Other tests check shared reserves, the split-purchase example,
the filter cutoffs, truncated Multicall3 replies, cache reuse, a changed
block hash, endpoint selection and an HTTP 429 response.
