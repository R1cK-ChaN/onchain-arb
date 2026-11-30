# Lesson 29: Curve StableSwap against Uniswap V2

On 11 March 2023, Curve's 3pool held over eight times as much USDC as DAI.
It still offered almost the same DAI per USDC for one million USDC as for one.
Uniswap V2's price moved much more over the same range. Buying DAI on Curve
and selling it on V2 did yield a gain at this block. The largest gain was
0.034278 USDC before gas.

## Run it

From the repository root, run the Python study. It needs only the standard
library and a free Ethereum RPC that serves historical state. The default is
`https://eth.drpc.org`. Set `RPC_URL` to use another public archive endpoint.

```bash
python3 lessons/29-stableswap-against-v2/compare.py
```

The first run fetches block 16805000 and saves the inputs and reference
quotes in `data/16805000.json` under this lesson. Later runs reuse that
file. To repeat the gas measurement, run Foundry on the same local fork.

```bash
~/.foundry/bin/forge test --root lessons/29-stableswap-against-v2 --threads 1 -vv
```

## What it does

1. Check the historical block hash. Get the two V2 pair addresses from
   the factory, then batch the reads of token order, decimals, balances,
   reserves, A, fee and reference quotes. This takes one block-header
   request and two Multicall3 calls (PF-2, PF-22, PF-25, PF-116).
   [Protocol facts and sources](../../docs/protocol-facts.md#pf-116)
2. Scale the three balances to the same precision. Solve for the invariant
   D once. For each input, hold D fixed and solve for the output balance.
   Reproduce both the view's rounding and the swap's rounding. Compare the
   view with the on-chain answer in raw token units (PF-117 to PF-119).
3. Quote increasing inputs on each pool in both directions. Also calculate
   the fee-free marginal price, the rate for an infinitesimal trade at the
   starting balances (PF-4, PF-120).
4. Send USDC through the two pools in either order using the actual swap
   arithmetic. Try zero input as well. Search in units of 0.000001 USDC
   and check the integers on either side of the best size.
5. Run both orders on separate copies of the fork. Measure the whole route
   and the Curve call inside it. Price gas at the block's base fee with a
   zero tip. Convert ETH to USDC at the same block's V2 USDC/WETH reserve
   ratio and round the cost up to one micro-USDC (PF-6).

**How the size search finds a maximum.** Rounded profits can tie at several
inputs. A ternary search finds an initial candidate. The final pool's USDC
balance bounds all inputs that could make money. To check the rest, the
script works down from that bound. For an input `h` it computes an upper
limit `U(h)` on the return from any input up to `h`. With a best profit of
`p`, inputs from `U(h) - p` through `h` cannot improve it. This lets the
search skip whole intervals without assuming rounded profits are smooth.

The upper limit comes from the quadratic for the remaining Curve balance
(PF-118). Its positive root decreases as the input grows. The contract's
integer Newton steps finish at or above the floor of that root. Using the
floor gives an upper bound on the Curve payout. Apply the same fee and
compose it with the increasing V2 payout to get the bound for the route.
[routes.py](routes.py) implements the search.

## Observed at block 16805000

Ethereum mainnet, 2023-03-11 12:59:59 UTC. All prices and amounts below
use the end state of this block.
[Block and hash](https://etherscan.io/block/16805000)

| Pool quantity | Value at this block |
|---|---:|
| 3pool DAI | 40,968,865.766218220702144827 |
| 3pool USDC | 333,638,659.030681 |
| 3pool USDT | 10,060,090.560452 |
| 3pool A and fee | 2,000 and 0.01% |
| 3pool D, in 18-decimal units | 383,757,970.852009235704394715 |
| V2 DAI | 16,181,738.798196077656892895 |
| V2 USDC | 16,570,961.272602 |

All **18 of 18** Python `get_dy` results matched the chain to the last
output unit. Each of the six ordered coin pairs was checked at one input
token, 1,000 tokens plus 37 of its smallest units, and 1,000,000 tokens.
For the middle DAI input, the view returned 1,020.683101 USDC. Applying
the fee inside `exchange` gives 1,020.683100 USDC (PF-119).

The rows below show the **average quoted output per input token**, after
fees. The first two price columns spend USDC. The last two spend DAI.
Each quote starts with the original balances.

| Input tokens | Curve DAI per USDC | V2 DAI per USDC | Curve USDC per DAI | V2 USDC per DAI |
|---:|---:|---:|---:|---:|
| 1 | 0.97953959 | 0.97358218 | 1.02068300 | 1.02098000 |
| 1,000 | 0.97953911 | 0.97352367 | 1.02068310 | 1.02091813 |
| 10,000 | 0.97953475 | 0.97299683 | 1.02067847 | 1.02035237 |
| 100,000 | 0.97949107 | 0.96775967 | 1.02063225 | 1.01472902 |
| 1,000,000 | 0.97904420 | 0.91833044 | 1.02018092 | 0.96172650 |
| 10,000,000 | 0.97327849 | 0.60786018 | 1.01654069 | 0.63174569 |
| 40,000,000 | 0.87499279 | 0.28579130 | 1.01022602 | 0.29469740 |
| 100,000,000 | 0.40457661 | 0.13875514 | 1.00558503 | 0.14256990 |

Before fees, the marginal prices were 0.97963755 DAI per USDC on Curve
and 0.97651177 on V2. Curve's price was **32.00964 basis points higher**
relative to V2's. At this block the two fees required a gap of 31.09338
basis points for an infinitesimal Curve-first round trip to break even.

One gross-profit maximum was **750.841279 USDC** in, Curve first.
Inputs of 750.841278 and 750.841280 USDC earned the same 0.034278 USDC.
The reverse order had a maximum profit of zero with zero input.

| Fork at 750.841279 USDC in | Curve then V2 | V2 then Curve |
|---|---:|---:|
| USDC returned, Python and fork | 750.875557 | 746.091595 |
| Gross profit (USDC) | +0.034278 | −4.749684 |
| Curve exchange call, before refunds (gas) | 152,366 | 104,353 |
| Whole transaction, after refunds (gas) | 192,824 | 186,077 |
| Gas cost (USDC) | 15.596872 | 15.051131 |
| Net profit (USDC) | **−15.562594** | **−19.800815** |

![At block 16805000, raising the input from 1 to 1,000,000 USDC lowered the average DAI per USDC by about 0.05% on Curve and 5.68% on V2. The best Curve-first gross profit was 0.034278 USDC, a loss of 15.562594 USDC after gas at that size.](figures/quotes-by-size.svg)

The fork test starts with USDC and an existing Curve allowance. It measures
each order in an isolated transaction, including calldata and the applied
refund. The Curve-only measurement includes its call overhead. The tokens
it touches can already be warm when V2 goes first. At this block the base
fee was 51.751408096 gwei and one ETH was marked at 1,562.98296892 USDC.
[SwapGas.t.sol](test/SwapGas.t.sol)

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
to 0.40458 DAI per USDC, with only about 41 million DAI in the pool at
the start. Both pool depth and curve shape contribute to these differences.

The initial spread cleared the two fees by less than one basis point.
Buying on Curve used up very little of that edge, but selling the DAI back
on V2 moved the other price. Even the conservative lower bound on charged gas at this block
cost over 1.35 USDC (PF-121). **No size paid for a transaction.** Leaving
the balances alone gave the best net result, zero.

## What this lesson cannot tell

This is one end-of-block comparison of two venues. It gives no measure of
how long the gap lasted, who could obtain the next execution, or what any
token was worth in dollars. The fork measures gas for a prefunded direct
route. Acquiring the starting balance, approving the pool, borrowing, paying
a priority fee and competing for block position would change the cost.
Other blocks, venues and USDT round trips were not tested.

## Offline checks

Regenerate the figure with `python3 lessons/29-stableswap-against-v2/figures.py`.

```bash
python3 -m unittest discover -s lessons/29-stableswap-against-v2
~/.foundry/bin/forge fmt --root lessons/29-stableswap-against-v2 --check
```

The Python tests use synthetic balances, including pools small enough to
try every integer input. To reproduce the observation without another RPC
request after the first run, use the cached snapshot.

```bash
python3 lessons/29-stableswap-against-v2/compare.py --offline
```
