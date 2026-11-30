# Lesson 10: executing the long-tail round trips

Lesson 9 selects pairs whose quoted WETH gain at a particular input
exceeds the census gas allowance. Does the same input return a gain when the
pools actually send the tokens? This lesson tries each saved input on a
local fork of the census block. A public Ethereum RPC supplies the state.
All swaps run in the test process, with WETH wrapped from locally supplied
ETH (PF-8).

## Run it

From the repository root, run the lesson 9 census at the block used below.
It batches the pool reads with Multicall3 (PF-22). Then run the Foundry
test on the block recorded in the saved file.

```bash
lesson=lessons/10-fork-check
export RPC_URL=https://eth.drpc.org
python3 lessons/09-long-tail-census/census.py --block 26503367 --top 0 --save "$lesson/data/candidates.json"
~/.foundry/bin/forge test --offline --root "$lesson" --match-contract LongTailTest -j 1 \
  --compute-units-per-second 160 --fork-retries 4 --fork-retry-backoff 3000 -vv
```

You need Python 3, [Foundry](https://getfoundry.sh) and solc 0.8.30
installed. `--offline` uses the installed compiler. The fork still reads
missing state from the RPC. Keep the candidates file in the ignored
`data/` directory to repeat the test without running the census again.

## What it does

1. Check the probe on USDC. A local trade opens a gap between two pools.
   The round trip must then return the quoted profit to the last wei. The
   tokens credited to the second pool and the amount it counts as input
   must both equal the amount requested from the first pool.
2. For each candidate, read both pools at the saved block and recompute
   the quote at the saved input (PF-4). It must match the census file.
   Record the first pool's reported token balance as a share of its reserve.
   A failed balance read is marked unavailable.
3. Buy directly from pool to pool. The probe records how many tokens the
   first pool was asked to send and how much the second pool's balance
   grew. On a successful buy, sell the balance above the second pool's
   token reserve and measure how much WETH comes back (PF-7, PF-23).
4. Retry the full input only if the direct buy reverts. This time the
   first pool pays the probe, which forwards its receipt to the second
   pool. If this buy succeeds, try the sell.
5. Only if both full-size buys revert, try a buy through the probe at
   `input / 1000`, rounded down in wei. Record whether the buy completes.
   This attempt ends before the sell. The log keeps the final full-size
   error and the small buy's success flag.

The test restores a snapshot after each attempt, so retries and new
candidates start from the same state.
[RoundTripProbe.sol](src/RoundTripProbe.sol)

## Observed on a fork of block 26503367

All 36 reserve quotes matched the census at the saved inputs. In the USDC
control, the input was 4.425872598773479129 WETH. Both the quote and the
measured profit were 0.328379602734368820 WETH.

| Result at the census input | Pairs | Quoted gain (WETH) | Measured change (WETH, before gas) |
|---|---:|---:|---:|
| Gain as quoted | 1 | 0.000024305711679607 | +0.000024305711679607 |
| Different gain | 2 | 0.000029882175271831 | +0.000005834780627736 |
| Break-even | 0 | 0 | — |
| Loss | 8 | 0.002670412406866608 | -0.000689786370678882 |
| Buy reverted | 22 | 2.320810387321779312 | — |
| Sell reverted | 3 | 0.120136525393689219 | — |

The 36 quotes totalled 2.443671513009286577 WETH before gas. Eleven
round trips completed, all on the direct route. Together they returned
0.000659645878371539 WETH less than they spent, about 1.12 USDC at the
pinned Uniswap price.

![At block 26503367, 22 buys and 3 sells reverted. Of the 11 completed round trips, 3 gained WETH and 8 lost WETH before gas.](figures/round-trip-outcomes.svg)

- All 22 direct buy reverts also reverted through the probe at full size.
  The final full-size error was `UniswapV2: TRANSFER_FAILED` for 17,
  `token would not move on to the second pool` for 4 and
  `Amount must be less than total reflections` for FLOKI. Its first pool's
  balance was unavailable. None of the 22 smaller buys completed.
- The 3 sell reverts followed successful direct buys. Two reported
  `UniswapV2: OVERFLOW`. The other reported
  `UniswapV2: INSUFFICIENT_OUTPUT_AMOUNT`, with zero measured arrival.
  These 3 and the 11 completed round trips received neither retry.
- In one of the 2 smaller-than-quoted gains, the second pool's balance
  rose by 100.00% of the requested transfer, but it counted only 85.00% as
  sale input. In the other, both shares read 99.00%. The log truncates
  these percentages to two decimal places.

## Reading the result

At block 26499575 none of the 28 candidates gained at its census input.
Of the 21 full-size buy reverts, 16 ended in `UniswapV2: TRANSFER_FAILED`
on the route through the probe. One of the 21 smaller buys completed.
There was no sell at that size.

At block 26503367 the census selected those 28 tokens and 8 more. All 3
gross gains came from the added group. Only the gain of
0.000024305711679607 WETH exceeded the census allowance of
7,784,352,059,135 wei at this block. The fork measured token receipts.
The allowance is an estimate of gas for screening candidates.

The two measurements at the second pool explain how a quote can miss.
The buy records how much the balance grew during the transfer. The sell
uses the balance above the stored reserve. Those amounts can differ, as
the 100.00% arrival and 85.00% sale input show.

The probe separates the two legs so a failed sell can be identified.
Lesson 3 puts both swaps in one call and reverts if less WETH comes back
than went in. There, a failed sell also undoes the buy.
[Lesson 3, atomic arbitrage](../03-atomic-arb/README.md)

Lesson 14 revisited the original 28 at block 26499575. It tried 3,210
combinations of route and size. Of these, 216 gained before gas. Four
tokens had a gain at a smaller input. One token's
best observed gross gain was 0.000046102904821720 WETH, enough to cover
the census gas allowance. Lesson 14 did not measure that route's gas.
[Lesson 14, why tokens refuse](../14-why-tokens-refuse/README.md)

## What this lesson cannot tell

- The retry tests one additional recipient and one smaller buy under the
  conditions above. The log does not retain the first buy's error after
  a retry, or the smaller buy's error. It gives no round-trip result at
  the smaller input.
- A pair can report a failed transfer without exposing the token's own
  error (PF-23). These results locate the failed step. They do not
  establish the token author's intent or why other traders acted or waited.
- The sample covers the two exchanges, the WETH pairs and the block in the
  candidates file. Gas for each candidate, other blocks, trade sizes and
  execution order were not measured here.

## The candidates file

```json
{"block": 26503367, "tokens": ["0x..."], "inputs": ["..."], "predicted": ["..."]}
```

`inputs` and `predicted` are WETH amounts in wei, as decimal strings.
`CANDIDATES` sets another path and `RPC_URL` another endpoint.

## Offline checks

Run from the repository root with Forge and solc 0.8.30 installed.

```bash
python3 lessons/10-fork-check/figures.py
python3 -B -m unittest discover -s lessons/10-fork-check -v
~/.foundry/bin/forge fmt --check --root lessons/10-fork-check
```

The tests regenerate the figure twice and compare the bytes with the saved
SVG. They also run local Solidity fixtures for balance reads, sell failures,
both retries, break-even, totals, empty candidate files and the control's
input calculation. These checks use no RPC or candidates file.
