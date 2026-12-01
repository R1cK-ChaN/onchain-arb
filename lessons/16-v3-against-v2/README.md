# Lesson 16: a V3 swap tick by tick, compared with V2

At Ethereum block 19000000, buying WETH with 100 USDC stayed inside one
Uniswap V3 price range. Buying with 1,000,000 USDC crossed three boundaries.
This lesson rebuilds both swaps from the same starting state, checks the
last unit against QuoterV2, then asks whether selling the WETH on V2 pays.

## Run it

Run from the repository root with Python 3.9 or later. The script uses the standard library.

```bash
lesson=lessons/16-v3-against-v2
mkdir -p "$lesson/data"
python3 -B "$lesson/compare.py" --block 19000000 > "$lesson/data/chain-online.txt"
```

The default block is 19000000. The first run reads the free dRPC archive
and saves its block headers and raw Multicall3 replies under
`data/chain-19000000/`. Set `RPC_URL` to use another free, account-free
archive. An interrupted run can reuse completed requests.

Run the six Foundry tests on a local fork of the same block with
`fork_results.py`. Then `audit.py` compares the two sets of measurements
with the published values and figures.

```bash
python3 -B "$lesson/fork_results.py" > "$lesson/data/fork-online.json"
python3 -B "$lesson/audit.py" > "$lesson/data/audit-online.tsv"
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

The original tests kept six decoded quotes. We found no raw replies or
Forge output from that run in the repository or the earlier cache location.
The rerun used one public provider. Its gas and balance changes come from
in-memory fork tests. They have no transaction hashes or receipts.

## Offline checks

Regenerate the figures with `python3 lessons/16-v3-against-v2/figures.py`.

```bash
python3 -m unittest discover -s lessons/16-v3-against-v2
~/.foundry/bin/forge fmt --check --root lessons/16-v3-against-v2
```

On 2026-12-01 UTC we reran block 19000000 from an empty cache. dRPC
answered two header reads and eight Multicall3 batches (247 contract
reads). The header hashes matched. Forge made 63 distinct upstream reads.
Eleven HTTP 429 replies brought the total to 84 HTTP requests. All
rate-limited reads succeeded after backoff. For each attempt, the archive keeps the provider host,
RPC request, UTC time, attempt number, HTTP status, `Retry-After` value
if present, and the original reply body.

Under `data/fork-19000000/` we saved the fork inputs, the exchange with
Forge and its JSON logs and traces for all six tests. File-only replay
decodes the quotes again, checks the reads supplied to Forge, and extracts
the swap amounts, gas refunds, revert reason and balances. All 113 rows
in `data/audit-online.tsv` matched, including both SVGs generated from the
measurements. With networking disabled, all three reports matched the
online output byte for byte.

```bash
lesson=lessons/16-v3-against-v2
python3 -B "$lesson/compare.py" --block 19000000 --offline
python3 -B "$lesson/fork_results.py" --offline
python3 -B "$lesson/audit.py" --offline
sh "$lesson/data/replay.sh"  # Runs all three and compares each output with cmp.
```
