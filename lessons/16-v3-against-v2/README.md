# Lesson 16: a V3 swap tick by tick, compared with V2

At Ethereum block 19000000, buying WETH with 100 USDC stayed inside one
Uniswap V3 price range. Buying with 1,000,000 USDC crossed three boundaries.
This lesson rebuilds both swaps from the same starting state, checks the
last unit against QuoterV2, then asks whether selling the WETH on V2 pays.

## Run it

Run from the repository root with Python 3.9 or later. The script uses the standard library.

```bash
python3 lessons/16-v3-against-v2/compare.py --block 19000000
```

The block above is also the default. The first run reads a free public
Ethereum archive endpoint and caches the snapshot under the lesson's
`data/` directory. Set `RPC_URL` to use another free public archive
endpoint. To repeat the comparison from that cache, add `--offline`.

Foundry repeats the gas measurements on a local fork of the same block.

```bash
~/.foundry/bin/forge test --root lessons/16-v3-against-v2 -j 1 -vv
```

## What it does

1. Ask the V3 factory for the USDC/WETH 0.05% pool and the V2 factory for
   its pair (PF-2, PF-55). Check the tokens and their order. Read V2's
   reserves and V3's `slot0`, active liquidity, fee and tick spacing.
   Multicall3 batches the reads, including the bitmap words near the
   current tick and the signed liquidity change for every set bit. Each
   request names the same block (PF-3, PF-22, PF-58).
2. Start each exact-input quote at the saved price. Work out what it costs
   to reach the next boundary with the current liquidity. A smaller input
   ends the swap inside the range. At an initialized boundary, apply its
   signed liquidity change, then spend the remaining input. The Python
   code uses the contract's integer price, fee and rounding rules at each
   step (PF-56–58). See [v3_math.py](v3_math.py).
3. Ask QuoterV2 for the same inputs using `eth_call`. Check the amount out
   and ending square root price as integers. Recount the saved bitmap from
   the starting tick to the ending tick using QuoterV2's endpoint rules
   (PF-59). Check that the full input was spent and that the swaps crossed
   initialized ticks in both directions.
4. Start and finish in USDC. Try V3 then V2 and V2 then V3, with WETH between
   the hops. Use V2's integer swap formula (PF-4). Search in steps of one
   micro-USDC. The starting rate uses the first V3 price with liquidity
   in the direction of the swap (PF-57, PF-58). A round trip pays a fee on
   each leg. As the size grows, both prices move against the trader. If
   the starting rate returns less than one USDC per USDC, zero input wins.
5. For a starting rate above one, bound gross profit using fractional swap
   amounts. Within the saved ranges, the bound follows the swap curves.
   If the next bitmap word is missing or the next boundary reaches the
   protocol limit, it prices the remaining input at the last marginal rate.
   The actual rate can only get worse as the swap moves the price. Use this
   upper bound to skip sizes that cannot improve the best gross profit by
   one micro-USDC. Quote the remaining candidates and the neighboring inputs
   with integer rounding. See [sizing.py](sizing.py).

Protocol sources and their check dates are in the [protocol facts](../../docs/protocol-facts.md#pf-55).

## Observed at block 19000000

The block timestamp was 2024-01-13 19:17:23 UTC. Its hash was
`0xcf384012b91b081230cdf17a3f7dd370d8e67056058af6b272b3d54aa2714fac`.
V3 started at tick 197825 with `sqrtPriceX96 = 1564525149135458224111612559198848`
and active liquidity `10995107450860422904`. Bitmap word 77 had 229
initialized ticks at spacing 10. V2 held 49,422,826.860781 USDC and
19,269.716861587999119523 WETH.

All six Python quotes matched QuoterV2 to the last wei of WETH or the last
micro-USDC. Their ending square root prices and the independent counts from
the saved bitmap also matched.

| Input | Output from both | Initialized ticks crossed by the swap | QuoterV2 count |
| ---: | ---: | ---: | ---: |
| 100 USDC | 0.038975226733106716 WETH | 0 | 0 |
| 10,000 USDC | 3.897453410145418127 WETH | 0 | 0 |
| 1,000,000 USDC | 389.052783850653038326 WETH | 3 | 4 |
| 0.1 WETH | 256.316561 USDC | 0 | 0 |
| 10 WETH | 25,630.488091 USDC | 0 | 0 |
| 500 WETH | 1,278,644.261570 USDC | 5 | 5 |

The 1,000,000 USDC swap spent 421,077.147994 USDC reaching tick 197810.
Crossing it reduced active liquidity by 52,082,031,549,805,609. The swap
then crossed 197800 and 197790. The last 24,060.107908 USDC moved the
price partway toward 197780. The swap stopped at tick 197789. QuoterV2's
bitmap count includes the bit for 197780 in this case (PF-59).

![At block 19000000 the 1,000,000 USDC swap crossed three initialized ticks and stopped at 197789. QuoterV2 also counted 197780, the next boundary.](figures/tick-crossings.svg)

## Reading the result

At this block V3 priced one WETH at 2,564.449021 USDC and V2 at
2,564.792582 USDC. Measured as `(V3 / V2 - 1) × 10,000`, the spot gap
was **−1.339525 bps**. Buying on V3 and selling on V2 gave the better rate.
After both fees, even its starting rate returned only 0.9966350017 USDC per
USDC. The reverse route returned 0.9963680161.

**On both routes, 0 USDC maximized gross profit.** Skipping the swap earned
0 USDC and used no gas. The next input was one micro-USDC. On the local
fork, V3 took that unit as its fee and produced zero WETH. The V2 hop
reverted with `UniswapV2: INSUFFICIENT_OUTPUT_AMOUNT` (PF-23). The whole
call rolled back and the account's USDC balance stayed the same. In the
reverse order, V2 delivered WETH and V3 returned zero USDC. That round
trip completed with a gross loss of one micro-USDC.

For a nonzero comparison, the table uses 10,000 USDC at the same block.
Python and the local fork returned the same USDC amount for each route.
Gas is after refunds and includes transaction and calldata costs. The cost
uses the block's base fee of 20.065519804 gwei and the V2 spot price (PF-6).

| 10,000 USDC round trip | USDC returned | Gross gain (USDC) | Gas | Gas at base fee (USDC) | Net gain (USDC) |
| --- | ---: | ---: | ---: | ---: | ---: |
| V3 then V2 | 9,964.161830 | −35.838170 | 158,592 | 8.161762 | −43.999932 |
| V2 then V3 | 9,961.492385 | −38.507615 | 152,216 | 7.833628 | −46.341243 |

![At block 19000000 a 10,000 USDC round trip lost 43.999932 USDC after gas with V3 first and 46.341243 USDC with V2 first.](figures/round-trip-losses.svg)

On the same fork, a V3-only swap of 10,000 USDC used 128,448 gas and
stayed inside the starting range. A swap of 1,000,000 USDC used 206,314
gas and crossed three initialized ticks. Both returned the exact WETH
amount shown in the quote table.

The fork measures each call in isolation. Setup funds the test account
with USDC from a third pool on the fork. The V3 callback pays the input
token (PF-60). On the V3-first route the WETH goes straight to the V2 pair. On the
V2-first route the test account receives WETH and pays it into V3. See
[the fork test](test/Gas.t.sol) and [Foundry's gas measurement](https://getfoundry.sh/reference/cheatcodes/last-frame-gas/).

## What this lesson cannot tell

This is one end-of-block state for one pair and one V3 fee tier. It says
nothing about earlier trades in the block, how often a larger gap appears,
or what a builder would charge for a position. The gas comparison omits
priority fees. The search maximizes profit before gas. At the selected
input, the report also estimates net profit using the gas measured for
10,000 USDC on that route at block 19000000. Other sizes or blocks can use
different amounts of gas. Compare the estimate with the 0 USDC earned by
skipping the swap. An exact quote stops and names the missing word if it needs
bitmap data outside the saved window.

The saved quotes for block 19000000 contain decoded values. The original
HTTP headers and JSON-RPC response IDs are unavailable, so we cannot check
whether the endpoint sent a dated `Retry-After` header or a reply with the
wrong ID. A JSON-RPC 429 error would have stopped the original run before
it saved the snapshot.

## Offline checks

Regenerate the figures with `python3 lessons/16-v3-against-v2/figures.py`.

```bash
python3 -m unittest discover -s lessons/16-v3-against-v2
~/.foundry/bin/forge fmt --check --root lessons/16-v3-against-v2
```

Synthetic pools test rounding, bitmap word edges, the first liquid price
after a gap and a positive gross gain that gas turns into a loss. The
offline suite replays all six QuoterV2 quotes from block 19000000. A
mismatch in output, ending price or bitmap count fails the comparison.
The fork tests check the quoted amounts, both one-micro-USDC outcomes,
and the gas used by each 10,000 USDC round trip. The Python tests check
both gas costs and net losses in the report. To replay the full report
from a saved snapshot, run the following command.

```bash
python3 lessons/16-v3-against-v2/compare.py --block 19000000 --offline
```
