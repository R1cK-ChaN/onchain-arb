# Lesson 10: executing the long-tail round trips

Lesson 9 selects pairs whose quoted WETH gain at a particular input
exceeds the census gas allowance. Does the same input return a gain when the
pools actually send the tokens? This lesson tries each saved input on a
local fork of the census block. A public Ethereum RPC supplies the state.
All swaps run in the test process, with WETH wrapped from locally supplied
ETH (PF-8).

## Run it

From the repository root, run the pinned censuses and then the fork tests.
Use Python 3, a Git clone containing the two census revisions, Forge and
a locally installed solc 0.8.30.

```bash
L=lessons/10-fork-check
mkdir -p "$L/data"
python3 -B "$L/census_evidence.py" > "$L/data/census-online.txt"
python3 -B "$L/fork_check.py" > "$L/data/comparison.json"
python3 -B "$L/figures.py" --online
```

The census reads the three published blocks through dRPC. It batches pool
lookups with Multicall3 (PF-22). At block 26503367 it runs both published
search revisions on the same replies. Both commands accept
`--sample 26527251` to run just the main observation. The census revisions are
`c722f1e` (original input) and `2a3802d` (revised input).
An interrupted run can reuse its completed RPC reads. The fork uses a
local, read-only RPC proxy with Forge's storage cache disabled. All swaps
execute inside Forge.
Each online test saves its JSON output with gas and event logs.

## What it does

1. Check the probe on USDC. A local trade opens a gap between two pools.
   The round trip must then return the quoted profit to the last wei. The
   increase in the second pool's token balance and its balance above reserve
   just before the sell must both equal the amount requested from the first pool.
2. For each candidate, read both pools at the saved block and recompute
   the quote at the saved input (PF-4). It must match the census file.
   Record the first pool's reported token balance as a share of its reserve.
   A failed balance read is marked unavailable.
3. Buy directly from pool to pool. The probe records how many tokens the
   first pool was asked to send and how much the second pool's balance
   grew. After a successful buy, use the token balance above the second
   pool's stored reserve to size the WETH request. Measure how much WETH
   comes back. The pair checks its own balances after paying the output
   (PF-7, PF-23). The probe does not read the input recorded by the pair.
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

## Observed on a fork of block 26527251

All 29 reserve quotes matched the census at the saved inputs. In the USDC
control, the input was 4.406750204680007518 WETH. Both the quote and the
measured profit were 0.320953710553343641 WETH.

| Result at the census input | Pairs | Quoted gain (WETH) | Measured change (WETH, before gas) |
|---|---:|---:|---:|
| Gain as quoted | 0 | 0 | — |
| Different gain | 0 | 0 | — |
| Break-even | 0 | 0 | — |
| Loss | 6 | 0.002666747665033075 | -0.000682714027822631 |
| Buy reverted | 21 | 2.316513046721232771 | — |
| Sell reverted | 2 | 0.120121516497856799 | — |

The 29 quotes totalled 2.439301310884122645 WETH before gas. Six
round trips completed, all on the direct route. Together they returned
0.000682714027822631 WETH less than they spent, about 1.13 USDC at the
pinned Uniswap price.

![At block 26527251, 21 buys and 2 sells reverted. All 6 completed round trips lost WETH before gas.](figures/round-trip-outcomes.svg)

- All 21 direct buy reverts also reverted through the probe at full size.
  The final full-size error was `UniswapV2: TRANSFER_FAILED` for 16,
  `token would not move on to the second pool` for 4 and
  `Amount must be less than total reflections` for FLOKI. Its first pool's
  balance was unavailable. None of the 21 smaller buys completed.
- Both sell reverts followed successful direct buys. One reported
  `UniswapV2: OVERFLOW`. The other reported
  `UniswapV2: INSUFFICIENT_OUTPUT_AMOUNT`, with a logged arrival share
  of 0.00%. Neither sell failure triggered a retry.
- For token `0xE253A8C7acE13BE372f3934AdDEc95FAf61aA5Ef`, the second
  pool's token balance grew by 214.78% of the requested transfer. Just
  before the sell, its balance above reserve was 90.00% of that request.
  The probe spent 55 wei of WETH and received 21 wei, a loss of 34 wei.
  The log truncates the displayed percentages to two decimal places.

## Reading the result

At block 26499575 none of the 28 candidates gained at its census input.
Of the 21 full-size buy reverts, 16 ended in `UniswapV2: TRANSFER_FAILED`
on the route through the probe. One of the 21 smaller buys completed.
There was no sell at that size.

The earlier fork at block 26503367 reported 3 gains among 36 candidates.
One gain exceeded that block's 7,784,352,059,135-wei gas allowance. In one of the other two,
the 100.00% and 85.00% readings were the balance increase on arrival and
the excess above reserve used by the probe to size the sell. At block
26527251, 28 of the 29 tokens also appeared in the earlier 36. None of the
29 gained even before gas. The inputs, pool state and sample differ
between the two runs. [Earlier fork results](https://github.com/R1cK-ChaN/onchain-arb/blob/6f52737e1c4250e59580b9eeb428d62b87dc28e4/lessons/10-fork-check/README.md)

The census revision matters even with the block held fixed. At block
26503367 the newer search changed the input for 35 of the original 36
tokens. Two quotes rose, by 94 and 524 wei. Their increases took the
total from 2.443671513009286577 to 2.443671513009287195 WETH. Both
of those buys reverted on the fork at both inputs. Replaying all 36
tokens at both sets of inputs gave the same outcome for each token.
Four losses each shrank by 1 wei. The net loss before gas fell from
659,645,878,371,539 to 659,645,878,371,535 wei.

The probe separates the two legs so a failed sell can be identified.
Lesson 3 puts both swaps in one call and reverts if the WETH returned is
less than or equal to the input. There, a failed sell also undoes the buy.
[Lesson 3, atomic arbitrage](../03-atomic-arb/README.md)

Lesson 14 revisited the original 28 at block 26499575. It tried 3,210
combinations of route and size. Of these, 216 gained before gas. Four
tokens had a gain at a smaller input. One token's
best observed gross gain was 0.000046102904821720 WETH, enough to cover
the census gas allowance. Lesson 14 did not measure that route's gas.
[Lesson 14 at block 26499575](https://github.com/R1cK-ChaN/onchain-arb/blob/58d903b15b8404cbb6557b7090038c71f861ec0c/lessons/14-why-tokens-refuse/README.md)

## What this lesson cannot tell

- The retry tests one additional recipient and one smaller buy under the
  conditions above. The log does not retain the first buy's error after
  a retry, or the smaller buy's error. It gives no round-trip result at
  the smaller input.
- A pair can report a failed transfer without exposing the token's own
  error (PF-23). These results locate the failed step. They do not
  establish the token author's intent or why other traders acted or waited.
- The sample covers WETH pairs shared by the two exchanges at the
  selected block. Candidate gas costs and the effect of trade ordering
  were not measured.

## The candidates file

```json
{"block": 26527251, "tokens": ["0x..."], "inputs": ["..."], "predicted": ["..."]}
```

`inputs` and `predicted` are WETH amounts in wei, as decimal strings.
When calling Forge directly, `CANDIDATES` selects the input file and
`RPC_URL` selects the endpoint. Set `CHECK_PUBLISHED=false` for a
different census. The test still checks each quote at the file's block.
Three empty arrays give zero candidates and zero totals.

## Offline checks

From the repository root, run the following command with the saved
`data/` directory, Forge and solc 0.8.30. The script rebuilds the census
inputs, restores the block environment, accounts and storage from the raw
replies, and runs the same Solidity tests. It checks the gas and event
logs for each test and compares the reports and figure byte for byte.
It uses local files only.

```bash
sh lessons/10-fork-check/data/replay.sh
```

On 2026-12-01 UTC we started with an empty `data/` directory and one
provider, dRPC. The earlier cache held only the 28-candidate file for
block 26499575. Its 2,588 bytes matched the fresh census exactly.
Each `rpc-<block>.sqlite3` contains the raw upstream response bodies
and the host, method, parameters, UTC time, attempt number, HTTP status
and `Retry-After` for each request. HTTP 429 interrupted the first census
and fork runs. At block 26503367 a Forge read also timed out while the proxy waited for
dRPC. Successful reads were reused on retry. The failed Forge outputs
are kept beside the completed runs.

From 10:40 to 11:12 UTC the recorder made 3,816 public HTTP requests.
It received 3,644 successful replies, 171 HTTP 429s and one HTTP 408.
All 69 comparisons in `data/comparison.json` agreed, including the
outcome table and figure at 26527251, the small buy at 26499575 and
the four one-wei differences between the two input sets at 26503367.
Offline execution reproduced all eight test results, including gas and
event logs. The reports and figure matched the online outputs byte for byte.
These are local fork measurements. Forge sent no transactions.
The separate 3,210-trial experiment is cited from lesson 14. We checked
its published table and summary. Its trials were not rerun here.

The individual replay commands also work with a fresh capture.

```bash
L=lessons/10-fork-check
python3 -B "$L/census_evidence.py" --offline > "$L/data/census-replay.txt"
cmp "$L/data/census-online.txt" "$L/data/census-replay.txt"
python3 -B "$L/fork_check.py" --offline > "$L/data/comparison-replay.json"
cmp "$L/data/comparison.json" "$L/data/comparison-replay.json"
cmp "$L/data/fork/requests.json" "$L/data/fork-replay/requests.json"
python3 -B "$L/figures.py" --offline
cmp "$L/data/fork/26527251/round-trip-outcomes.svg" "$L/data/fork-replay/26527251/round-trip-outcomes.svg"
```

The fixture tests also work with an empty evidence directory.

```bash
python3 lessons/10-fork-check/figures.py
python3 -B -m unittest discover -s lessons/10-fork-check -v
~/.foundry/bin/forge fmt --check --root lessons/10-fork-check
```

The tests regenerate the figure twice and compare the bytes with the saved
SVG. A local token and two pools exercise the probe's forwarding transfer.
The fixture delivers 100 token units to a pool that starts 15 below reserve.
The probe sizes the sell from the 85 units above reserve. Other fixtures
check changed published inputs, balance reads, sell failures, both retries,
break-even, totals, empty candidate arrays and the control's input calculation.
These checks use no RPC or candidates file.
