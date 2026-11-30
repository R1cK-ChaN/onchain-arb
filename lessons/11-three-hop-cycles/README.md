# Lesson 11: cycles of three pools, sized and ranked

Lessons 1 to 10 traded one pair between two pools. A cycle can be longer:
WETH into token A, A into token B, B back into WETH, through three pools.
With more pools there are far more cycles than pairs, so the work shifts
from "is there a gap" to "which of thousands of cycles, and how much to put
in". This lesson enumerates the cycles of two and three pools through WETH,
sizes each one, ranks them two ways, and executes the best on a local fork.

Nothing here reaches a live network.

## Run it

Run both from the repository root. The second needs
[Foundry](https://getfoundry.sh) and the file the first one writes.

```bash
python3 lessons/11-three-hop-cycles/cycles.py --save lessons/11-three-hop-cycles/data/candidates.json
```

```bash
~/.foundry/bin/forge test --root lessons/11-three-hop-cycles -vv
```

`--block N` pins the search to a block while the endpoint still keeps its
state. The search takes about a minute. The first fork run takes a minute or
two; later runs at the same block take seconds. The candidates file is not
committed (`data/` is ignored).

## The search

1. **Pools.** Every SushiSwap pair (PF-21), the Uniswap V2 pair of the same
   two tokens, and a Uniswap V2 pair against WETH for every token met
   (PF-2), with reserves at one block.
2. **Cycles.** For every token, each ordered pair of its WETH pools is a
   two-pool cycle. For every pool of two other tokens A and B, each choice
   of a WETH pool for A and one for B is a three-pool cycle, walked both
   ways round.
3. **Rate at zero size.** The product of the pool prices along the cycle,
   each after its 0.3% fee (PF-4): what one unit returns before it moves any
   price. A cycle can gain only if this is above 1. Its negative logarithm
   is the edge weight that negative-cycle search adds up.
4. **Best input.** A path of constant-product pools behaves like one
   virtual pool: sending `d` in returns `f·E1·d / (E0 + f·d)` with `f` =
   0.997. Adding a pool `(x, y)` to a path `(E0, E1)` gives
   `E0·x / (x + f·E1)` and `f·E1·y / (x + f·E1)`. The profit is largest at
   `d = (√(f·E0·E1) − E0) / f`. This is the recursion of Wang et al.,
   [Cyclic Arbitrage in Decentralized Exchanges](https://arxiv.org/abs/2105.02784),
   written one hop at a time; with two pools it is the formula of lesson 1.
   It is evaluated in exact fractions.
5. **Profit.** The best input is sent through the cycle with the contract's
   integer formula and rounding at every hop. The closed form picks the
   size; the integer walk gives the number.
6. **Gas.** 177,185 for two pools (lesson 3) and 235,121 for three, measured
   by this lesson's fork test, at the block's base fee.
7. **Quiet for.** How long the least recently changed pool of the cycle has
   stood still (PF-20). Taking the cycle would change every pool in it, so
   nobody has taken a cycle through that pool for at least that long.

From the closed form, the largest profit is `(E0 / f) · (√rate − 1)²`: linear
in the depth of the folded pool, quadratic in how far the rate is above 1.
The offline tests check this identity.

## The fork test

[src/CycleRunner.sol](src/CycleRunner.sol) has two functions. `run` is the
round trip of lesson 3 with the pools passed as a list: all swaps in one
call, reverted if less comes back than went in. `hop` is one swap on its
own, reporting how much the pool was asked to pay and how much arrived.

1. **Control.** WETH → USDC → DAI → WETH through three Uniswap V2 pools
   (PF-25), after a made-up sale of 50 WETH into the WETH/DAI pool. `run`
   and a walk of three `hop` calls must both return the chained formula to
   the last unit. The gas of `run` is measured here.
2. **Fork against search.** For each saved cycle, the formula on the fork's
   reserves must give the search's number.
3. **Candidates.** Each saved cycle is walked hop by hop and then undone.

## Observed at block 26503367

Base fee 0.0439 gwei, 1 WETH = 1,697.17 USDC on Uniswap V2. 6,778 pools
read, 6,632 with reserves.

| | Two pools | Three pools |
|---|---|---|
| Cycles through WETH | 2,528 | 7,056 |
| Rate above 1 at zero size | 913 | 3,064 |
| A gain before gas | 701 | 2,355 |
| A gain after gas | 36 | 41 |
| Gas of one cycle | 0.01 USDC | 0.02 USDC |

Ranking the 3,064 three-pool cycles with a rate above 1:

| | |
|---|---|
| Highest rate at zero size | 2.3 × 10²² ; that cycle's profit is 5.42 USDC |
| Rates of the next nine | 4.8 × 10¹³ to 2.0 × 10¹⁶ ; profit 0.00 USDC each |
| Of the 30 cycles with the highest rate, gain after gas | 3 |
| Median profit of those 30, before gas | 0.00 USDC |
| Rate of the most profitable cycle | 730 ; rank 428 by rate |
| Median rank by rate of the 41 that gain after gas | 1,758 of 3,064 |
| Profit after gas of the 41, each taken alone | 519.42 USDC |
| Of the 41, quietest pool changed within a day | 0 |
| Of the 41, quietest pool still for 30 days or more | 20 |

![At block 26,503,367, the three-pool cycle with the largest predicted profit ranked 428th of 3,064 by zero-size rate. The 41 predicted to cover gas had a median rate rank of 1,758. None covered gas on the fork.](figures/rate-ranks.svg)

The 41 are not 41 separate chances. Most come in twos and fours that differ
only in which WETH pool is used, and the two largest, 207 USDC each, share
the pool that makes them look profitable.

On the fork:

| | |
|---|---|
| Control: predicted and actual profit, 1 WETH in | 0.039354433997748821 WETH, both routes |
| Gas of a three-pool `run` | 214,121, plus the 21,000 every transaction pays |
| Saved cycles whose formula matched the search | 41 of 41 |

| Outcome of the 41 | Cycles | Predicted gain (WETH) |
|---|---|---|
| As predicted | 0 | |
| First hop reverts | 6 | 0.000272 |
| Second hop reverts | 14 | 0.011415 |
| Third hop reverts | 4 | 0.250970 |
| Completes at a loss | 15 | 0.043762 |
| Completes with some other gain | 2 | 0.000050 |

- The two "other gains" came to 0.0000000047 WETH together, a thousandth of
  a cent, against two cents of gas each.
- The 15 losses would have cost 0.001605 WETH, about 2.72 USDC. In 11 of
  them a token delivered 90% or 98% of what a pool sent; in 4 the next
  pool's balance moved by an amount unrelated to what was sent.
- The reverts were `UniswapV2: TRANSFER_FAILED` (16), `UniswapV2: OVERFLOW`
  (4) and `UniswapV2: K` (4) (PF-23).
- Several of the tokens are the ones that stopped lesson 10's round trips,
  now reached through a third pool.

## Reading the result

- **The rate does not find the money.** The cycle with the highest rate is
  tenth by profit, the next nine are worth nothing, and the cycles that pay
  sit in the middle of the ranking. A rate of 10²² means a pool holding
  almost nothing is priced absurdly; there is nothing in it to buy. Profit
  is depth times the square of the edge, and a search that looks only at the
  edge is sorting by the wrong thing.
- **Sizing is the cheap part.** Once a cycle is fixed, its best input is one
  square root. All 9,584 cycles here are sized in a few seconds. What grows
  with the number of pools is the number of cycles: with 6,632 pools and
  cycles limited to three pools through WETH there are already 7,056.
- **A third pool does not reach new money here.** Three-pool cycles added
  41 candidates to the 36 two-pool ones, and execution removed all 41. A
  longer route reaches the same stuck tokens by one more path.
- **The quiet pool is the tell, as in lesson 9.** Not one of the 41 runs
  through pools that all changed within a day.
- **Execution is the filter, as in lesson 10.** The formula matched the fork
  on every saved cycle and predicted the outcome of none. What differs is
  the token, which the reserves do not describe.

## What this lesson cannot tell

- **Cycles it did not walk.** Only pools that exist on SushiSwap, their
  Uniswap V2 twins and the Uniswap V2 WETH pools of the same tokens.
  Uniswap V2 has over half a million pairs, and other exchanges and pool
  types are not read. Cycles of four or more pools, cycles that do not pass
  through WETH, and routes that split an input across pools are not
  enumerated.
- **The best combination.** Each cycle is sized alone. Cycles share pools,
  so their profits cannot be added, and the best set of trades over the
  whole graph is a different problem (optimal routing).
- **Other sizes.** A cycle that fails at the formula's best input was not
  retried at a smaller one.
- **Why each token refuses**, and **the price of position**: as in lessons
  10 and 5.
- **Other blocks.** One block, at a very low base fee.

## The candidates file

```json
{"block": 26503367, "first": ["0x..."], "second": ["0x..."], "third": ["0x..."],
 "tokenA": ["0x..."], "tokenB": ["0x..."], "inputs": ["..."], "predicted": ["..."]}
```

The three pools of each cycle in order, the two tokens between them, and
WETH amounts in wei as decimal strings. `CANDIDATES` sets another path and
`RPC_URL` another endpoint.

## Offline checks

Regenerate the figure with `python3 lessons/11-three-hop-cycles/figures.py`.

```bash
python3 -m unittest discover -s lessons/11-three-hop-cycles
```
