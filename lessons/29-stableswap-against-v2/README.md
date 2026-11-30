# Lesson 29: Curve StableSwap against Uniswap V2

At Ethereum block 16805001 on 11 March 2023, Curve's 3pool held over eight
times as much USDC as DAI.
It still offered almost the same DAI per USDC for one million USDC as for one.
Uniswap V2's price moved much more over the same range. At this block the
gap between the two prices was too small to cover both swap fees.

## Run it

From the repository root, run the Python study. It needs only the standard
library and a free Ethereum RPC that serves historical state. The default is
`https://eth.drpc.org`. Set `RPC_URL` to use another public archive endpoint.

```bash
python3 lessons/29-stableswap-against-v2/compare.py
python3 lessons/29-stableswap-against-v2/compare.py --block 16805000
```

The first command reads block 16805001 by default. The second reads the
preceding block and reports its maximum gross profit and gas cost lower
bound. Each block's inputs and reference quotes are cached under this lesson
in `data/16805001.json` or `data/16805000.json`.

Route gas was measured at block 16805001 with Forge 1.10.0 and solc 0.8.30
on a local fork. The command uses the installed compiler and reads fork state
from the RPC.

```bash
~/.foundry/bin/forge test --offline --root lessons/29-stableswap-against-v2 --threads 1 \
  --compute-units-per-second 100 --fork-retries 3 --fork-retry-backoff 3000 -vv
```

## What it does

1. Check the historical block hash. Get the two V2 pair addresses from
   the factory, then batch the reads of token order, decimals, balances,
   reserves, A, fee and reference quotes. Each uncached block takes one
   block-header request and two Multicall3 calls (PF-2, PF-22, PF-25, PF-116).
   [Protocol facts and sources](../../docs/protocol-facts.md#pf-116)
2. Scale the three balances to the same precision. Solve for the invariant
   D once. For each input, hold D fixed and solve for the output balance.
   Reproduce both the view's rounding and the swap's rounding. Compare the
   view with the on-chain answer in raw token units (PF-117 to PF-119).
3. Quote increasing inputs on each pool in both directions. Also calculate
   the fee-free marginal price, the rate for an infinitesimal trade at the
   starting balances (PF-4, PF-120).
4. Send USDC through the two pools in either order using the actual swap
   arithmetic. The local route requires at least one raw output unit on
   each leg (PF-23, PF-116). A smaller payout reverts the whole trade.
   Count zero input as abstaining. Search in units of 0.000001 USDC and
   check the neighboring inputs.
5. At block 16805001, run both orders on separate copies of the fork. Measure the whole route
   and the Curve call inside it. Price gas at the block's base fee with a
   zero tip. Convert ETH to USDC at the same block's V2 USDC/WETH reserve
   ratio and round the cost up to one micro-USDC (PF-6). At each block,
   compare the maximum gross profit with that block's gas cost lower bound (PF-121).

**How the size search finds a maximum.** Rounded profits can tie at several
inputs. A ternary search finds an initial candidate. The final pool's USDC
balance bounds all inputs that could make money. To check the rest, the
script works down from that bound. For an input `h` it computes an upper
limit `U(h)` on the payout of any successful trade with input up to `h`.
A revert keeps the input and earns zero before gas. With a best profit of
`p`, inputs from `U(h) - p` through `h` cannot improve it. This lets the
search skip whole intervals without assuming rounded profits are smooth.

The upper limit comes from the quadratic for the remaining Curve balance
(PF-118). Its positive root decreases as the input grows. The contract's
integer Newton steps finish at or above the floor of that root. Using the
floor gives an upper bound on the Curve payout. Apply the same fee and
compose it with the increasing V2 payout to get the bound for the route.
[routes.py](routes.py) implements the search.

## Observed at block 16805001

Ethereum mainnet, 2023-03-11 13:00:11 UTC. The prices and amounts in this
section use the end state of this block.
[Block and hash](https://etherscan.io/block/16805001)

| Pool quantity | Value at this block |
|---|---:|
| 3pool DAI | 40,968,865.766218220702144827 |
| 3pool USDC | 333,691,002.889518 |
| 3pool USDT | 10,012,316.507006 |
| 3pool A and fee | 2,000 and 0.01% |
| 3pool D, in 18-decimal units | 383,758,047.757596120854802895 |
| V2 DAI | 16,181,738.798196077656892895 |
| V2 USDC | 16,570,961.272602 |

All **18 of 18** Python `get_dy` results matched the chain to the last
output unit. Each of the six ordered coin pairs was checked at one input
token, 1,000 tokens plus 37 of its smallest units, and 1,000,000 tokens.
For the middle DAI input, the USDT quote was 932.654476 USDT. Applying
the fee inside `exchange` gives 932.654475 USDT (PF-119).

The rows below show the **average quoted output per input token**, after
fees. The first two price columns spend USDC. The last two spend DAI.
Each quote starts with the original balances.

| Input tokens | Curve DAI per USDC | V2 DAI per USDC | Curve USDC per DAI | V2 USDC per DAI |
|---:|---:|---:|---:|---:|
| 1 | 0.97944737 | 0.97358218 | 1.02077900 | 1.02098000 |
| 1,000 | 0.97944689 | 0.97352367 | 1.02077920 | 1.02091813 |
| 10,000 | 0.97944251 | 0.97299683 | 1.02077454 | 1.02035237 |
| 100,000 | 0.97939864 | 0.96775967 | 1.02072811 | 1.01472902 |
| 1,000,000 | 0.97894984 | 0.91833044 | 1.02027470 | 0.96172650 |
| 10,000,000 | 0.97315980 | 0.60786018 | 1.01661768 | 0.63174569 |
| 40,000,000 | 0.87470383 | 0.28579130 | 1.01027388 | 0.29469740 |
| 100,000,000 | 0.40455359 | 0.13875514 | 1.00561149 | 0.14256990 |

Before fees, the marginal prices were 0.97954533 DAI per USDC on Curve
and 0.97651177 on V2. Curve's price was **31.06521 basis points higher**
relative to V2's. At this block the two fees required a gap of 31.09338
basis points for an infinitesimal Curve-first round trip to break even.

Zero input gave the maximum gross profit of **0 USDC** in both directions.
With 0.000001 USDC in, V2 calculated an output of 973,582,239,219 raw DAI
units. The Curve leg rounded down to zero micro-USDC and reverted on the fork. The trader kept
the input before gas. At 0.000002 USDC the same route completed and returned
0.000001 USDC.

For the fork comparison, we kept the input that had maximized gross
profit at the previous block, 16805000.

| Fork at 750.841279 USDC in | Curve then V2 | V2 then Curve |
|---|---:|---:|
| USDC returned, Python and fork | 750.804870 | 746.161839 |
| Gross profit (USDC) | −0.036409 | −4.679440 |
| Curve exchange call, before refunds (gas) | 152,366 | 104,353 |
| Whole transaction, after refunds (gas) | 192,824 | 186,077 |
| Gas cost (USDC) | 15.808528 | 15.255381 |
| Net profit (USDC) | **−15.844937** | **−19.934821** |

![At block 16805001, raising the input from 1 to 1,000,000 USDC lowered the average DAI per USDC by about 0.05% on Curve and 5.68% on V2. At 750.841279 USDC, the Curve-first route lost 15.844937 USDC after gas.](figures/quotes-by-size.svg)

The fork test starts with USDC and an existing Curve allowance. It measures
each order in an isolated transaction, including calldata and the applied
refund. The Curve-only measurement includes its call overhead. The tokens
it touches can already be warm when V2 goes first. At this block the base
fee was 52.453696266 gwei and one ETH was marked at 1,562.98296892 USDC.
At the published input, each fork test checks its charged gas against the
count used in the Python report. [SwapGas.t.sol](test/SwapGas.t.sol)

## Reading the result

Both fees must be paid before a small gap can yield anything. For these
fees the required fee-free price ratio is `1 / (0.9999 × 0.997)`. The
curve's shape determines how much can pass while a gap above that threshold
lasts. Near balance, a sale moves the Curve price slowly. More input can
then earn the spread before slippage consumes it. As the output coin grows
scarce, each extra unit buys less (PF-120).

Here USDC already dominated the 3pool. Even so, raising the USDC input
from one to one million lowered its average DAI price by about 0.05%.
On V2 the drop was about 5.68%. At 100 million USDC the Curve quote fell
to 0.40455 DAI per USDC, with only about 41 million DAI in the pool at
the start. Both pool depth and curve shape contribute to these differences.

At block 16805000 the spread exceeded the fee threshold by 0.91626 basis
points. An input of 750.841279 USDC on the Curve-first route earned the
maximum gross profit of 0.034278 USDC, below the gas cost lower bound of
1.358894 USDC (PF-121). Twelve seconds later, at block
16805001, the spread fell short of the same threshold by 0.02817 basis
points. Neither direction earned a positive gross profit at any size.
Leaving the USDC in place gave the best net result at both blocks.

## What this lesson cannot tell

These are two end-of-block snapshots of the same venues. They give no measure of
how long the gap lasted, who could obtain the next execution, or what any
token was worth in dollars. The fork measures gas for a prefunded direct
route. Acquiring the starting balance, approving the pool, borrowing, paying
a priority fee and competing for block position would change the cost.
The fork covered the published input in both orders and the two smallest
positive V2-first inputs. The size search used integer arithmetic. All round
trips followed USDC → DAI → USDC through these two venues. The comparisons
involving USDT covered individual swaps.

The saved results for blocks 16805000 and 16805001 contain no HTTP headers
or JSON-RPC reply IDs. A retry delay affects when a pinned read finishes.
The saved balances and reserves reproduce the reported route results, but
they cannot show whether the endpoint sent a reply with the wrong ID.

## Offline checks

Regenerate the figure with `python3 lessons/29-stableswap-against-v2/figures.py`.

```bash
python3 -m unittest discover -s lessons/29-stableswap-against-v2
~/.foundry/bin/forge fmt --root lessons/29-stableswap-against-v2 --check
```

The Python tests check the V2-first revert at one micro-USDC and the exact
payout at two micro-USDC at both blocks. They check the quote direction on an
imbalanced pool, both Multicall3 requests at each block, and each route's
charged gas, gas cost and net result in the block 16805001 report. Small
synthetic pools let the tests compare the search with every integer input.
After fetching both snapshots, replay either report offline.

```bash
python3 lessons/29-stableswap-against-v2/compare.py --offline
python3 lessons/29-stableswap-against-v2/compare.py --block 16805000 --offline
```
