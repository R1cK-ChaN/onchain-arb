# Lesson 33: Just-in-time liquidity on Uniswap V3

In the logs recorded for Ethereum blocks **20,000,000–20,002,047**, 102 positions in the five Uniswap V3 pools with the most recorded swaps opened and closed around **123 distinct external swaps**. Of those positions, 101 supplied active liquidity during a verified fill. After charging the provider's full transactions, **62 of the 96 positions with an individual remainder ended below zero**. The other six shared transaction costs in pairs. [Position and swap tables](observations.md).

## Run it

From the repository root, with Python 3.10 or later:

```bash
python3 lessons/33-jit-liquidity/scan.py
```

The defaults are `--first 20000000 --last 20002047 --top 5`. Both endpoint blocks are included. The scanner checks finality and compares 100-block log queries from the free dRPC and MEV Blocker endpoints. It batches contract reads with Multicall3 at a canonical block hash (PF-22, PF-200) and backs off on rate limits. The default run saves its evidence and per-position `report.json` in `data/rerun-20000000-20002047-top5/`. Run the same command after an interruption to continue from saved replies. A cold run needs historical pool state and transaction traces.

## What it does

1. Compare both providers' Swap lists before ranking emitters. Compare their Mint, Burn, Collect and Initialize lists before selecting candidate blocks. A disagreement stops the scan. Verify each contender's token pair and fee with the canonical factory at the final block, including contenders with a zero fee. A malformed factory answer stops the ranking. Break ties by ascending pool address. See PF-55, PF-75, PF-275 and PF-434.
2. Order pool logs by block and log index. For one owner and tick range, count the Mint that opens an empty liquidity balance and the first Burn that returns it to zero. Require an enclosed same-pool Swap whose transaction sender differs from both the opening and closing senders. Check the pool logs against receipts for every transaction listed in each candidate block. Use the parent liquidity, or work back from the ending liquidity through all the block's edits. An earlier Initialize in the same pool also establishes an empty starting account. Skip pairs whose opening or closure cannot be established. See PF-82, PF-179, PF-270, PF-271 and PF-296.
3. For a single deposit into an empty account, sum the collections through the next liquidity change after closure, or block end. Once collections cover the principal credited by all burns in both tokens, the excess is collected fees. This also works for a split burn. If the parent read is missing, the ending liquidity can prove the position opened at zero. To attribute fees, the scanner also needs evidence of zero amounts owed at opening, such as a prior traced collection that emptied both balances with no later credits before the mint. For a single mint and burn, value the signed change in principal at the price just after the last enclosed swap. All amounts are integers in raw token units. See PF-56 and PF-272.
4. Add fees to the change in principal in each token. Convert the combined amount to WETH and round down once for these WETH pools. Deduct the full receipt gas and net ETH paid to the fee recipient for each distinct mint, burn and collect transaction, including a separate zero-liquidity burn that updates fees. When several positions share a receipt, report their combined remainder and charge it once. Keep the whole-block recipient balance reconciliation separate. See PF-1, PF-6, PF-271 and PF-274.
5. Rebuild the pool from its parent state and earlier logs. Replay each traced swap with its direction, signed amount and price limit. Check input, output, ending price, tick and active liquidity against the Swap event. Measure the deposit's share at entry and at each verified paid step. After a partial burn of a single deposit, use its remaining liquidity. Removing the deposit would leave that burn unfunded, so the scanner reports only the observed share for those swaps. Where the comparison is possible, remove the mint and replay the same call. Carry the alternate state forward while the calls are verified and fill the same fixed input or output. If a fill changes, later swaps start at their observed pre-swap prices. Label those comparisons conditional and exclude them from the better, worse and equal counts. See PF-56 through PF-58, PF-75 and PF-273.

For each candidate block, the scanner checks log order, receipt and block blooms, cumulative execution gas and total blob gas. Starting at the last transaction in the header, it requests receipts by hash from the second provider through the last receipt with logs. It checks each trace's root sender and target against the receipt, along with any transaction or block hash in the trace. The two recipient balance reads use the parent and child hashes from the same header. See PF-179, PF-200, PF-236 and PF-435.

On 2026-12-01 UTC, a fresh scan reproduced the published results for blocks 20,000,000–20,002,047. Both providers returned the same events for all 42 log queries. Across the 97 candidate blocks, all 1,302 Swap logs from all emitters matched the bulk receipts. Receipts fetched by transaction hash from MEV Blocker confirmed the end of each block's log sequence. State and balance requests used block hashes.

The recording keeps the compressed response bodies, including JSON-RPC IDs, and each request's provider, query, UTC time, HTTP status, headers and retry history. Offline replay reproduced the online report byte for byte. Only the height and hash of the finalized block at scan time differed from the old report. The regenerated ledger and figure matched the published files byte for byte.

## Observed

The window covers **2,048 consecutive blocks from 20,000,000 through 20,002,047**. The first and last timestamps were **2024-06-01 22:36:47 UTC** and **2024-06-02 05:27:59 UTC**. The last block hash was `0xcb1b1c96f2addbf42e8626cbd88de1c1a08d7d043cbad3185fa951a629a1ef20`. The topic search found 20,892 Swap logs from 1,184 emitters. The five factory-verified pools below accounted for 5,785 swaps.

| Pool by swap count (PF-275) | Swaps | Completed positions | Distinct enclosed external swaps |
|---|---:|---:|---:|
| PEW / WETH, 1% | 1,522 | 71 | 89 |
| USDC / WETH, 0.05% | 1,491 | 10 | 10 |
| WETH / USDT, 0.05% | 982 | 3 | 3 |
| PEPEW / WETH, 1% | 943 | 7 | 8 |
| PEW / WETH, 0.30% | 847 | 11 | 13 |
| **Total** | **5,785** | **102** | **123** |

All 103 candidate mint/burn pairs enclosed a swap from an external sender. At block 20,000,864 the same owner opened and closed one range at logs 9 and 60, then reopened and closed it at logs 69 and 98. Pairing mint 9 with burn 98 crossed the first closure. The offline replay confirmed **102 positions in 97 blocks**. All 97 candidate blocks had complete receipts in the cache. All 102 positions closed in a single burn, and none had a separate fee-update transaction. Each position's receipts and all measurable remainders matched the saved report. [Original observation](https://github.com/R1cK-ChaN/onchain-arb/blob/e3bb9b964455eb2de72a7983c470567b3c4bb695/lessons/33-jit-liquidity/README.md).

At block 20,000,171, two positions enclosed swap 28. One supplied no liquidity during that fill and collected zero fees. Removing each mint separately gave **124 comparisons for the 123 distinct swaps** in the window.

| Pool call replayed | Comparisons | Result with the mint present |
|---|---:|---|
| Exact input, same amount spent | 115 | More output in 106, less in 8, equal in 1 |
| Exact output, same amount received | 8 | Less input in all 8 |
| Exact input, different amounts spent | 1 | At block 20,000,876 the replay without the mint hit the price limit after spending 15.61% of the specified input |

Of the 96 positions with an individual remainder, 62 were negative and 34 positive. Among the 75 whose liquidity provider (LP) transactions also swapped in the same pool, 48 were negative and 27 positive. Among the other 21, 14 were negative and 7 positive. The six positions with shared receipts formed three pairs. Charging each receipt once gave a positive remainder for the pairs in blocks 20,000,171 and 20,000,864 and a negative remainder for the pair in block 20,001,680.

![Position remainders after full transaction costs, blocks 20,000,000–20,002,047. When an LP transaction also swapped in the pool, 48 positions were negative and 27 positive. Without a same-pool swap, 14 were negative and 7 positive. Three pairs shared costs, one negative and two positive.](figures/position-outcomes.svg)

## Reading the result

In all eight comparisons where the mint reduced output, an earlier swap in the position's lifetime had traded in the opposite direction. By the time of the later swap, its starting price was more favorable to the swapper in the replay without the mint.

At block **20,000,005**, the USDC / WETH position supplied **95.2869%** of the active liquidity during swap 149. The swap spent 3.501411415212401949 WETH and received 13,378.604723 USDC. Removing the mint gave 13,378.427391 USDC for the same input. The observed swap returned **0.177332 USDC** more than the replay without the position. [Swap receipt](https://etherscan.io/tx/0xaca35f125e2f22ef79f1a7f27d7dac4910f3681d5f3fb26ed69e412a8b3abb8b#eventlog).

For the provider, fees plus the change in principal at the closing price of swap 149 came to 1,666,007,041,540,716 wei of WETH. That covered the two transactions' gas of 1,663,509,614,399,015 wei. The burn transaction also paid 786,919,492,622,172 wei directly to the fee recipient, leaving **−784,422,065,480,471 wei**. [Burn and collection receipt](https://etherscan.io/tx/0xfef150521a57b781b63baf5111ae846885ce3048b67b550cb7f7ac0960b6bc31#eventlog).

| All 102 positions, blocks 20,000,000–20,002,047 | WETH |
|---|---:|
| Fees plus principal change, marked at each position's last enclosed swap | +2.212158956998622901 |
| Full gas cost of 199 distinct LP transactions | −3.842939541933867121 |
| Net ETH paid directly to fee recipients in those transactions | −0.105954492552543908 |
| **Combined remainder** | **−1.736735077487788128** |

Adding the 96 individual remainders and the three paired remainders gives the same total. For positions whose LP transactions also traded, the calculation includes all the gas and direct payments but values only the liquidity position. The receipts do not divide costs between those activities.

## What this lesson cannot tell

Historical pool state, factory reads, balances and transaction traces came from one provider, dRPC.

The count covers five pools in blocks 20,000,000–20,002,047. Different senders can have the same controller, so the count cannot establish how many independent providers traded around other people. Failed bundles leave no swap in the window. Other trades, separate payments and off-chain hedges can change a provider's profit. Selling the inventory at the price used to value it was not tested. [Uniswap's JIT liquidity study](https://blog.uniswap.org/jit-liquidity).

The replay holds each pool call's amount and price limit fixed. In the unequal-fill example at block 20,000,876, a router might change the next hop or revert. No whole route, alternative order or builder bid was replayed.

## Offline checks

Regenerate the figure and run the tests from the repository root.

```bash
python3 -B lessons/33-jit-liquidity/figures.py
python3 -B -m unittest discover -s lessons/33-jit-liquidity -v
```

The tests cover an omitted swap in the receipt fallback, split burns, reused ranges with a missing parent read, new pool initialization, separate fee-update receipts and shared costs. A two-swap test checks that a later comparison restarted at the observed price is counted as conditional.

With the original recording installed, replay its numbered reads and compare the report, ledger and figure to the saved versions. This read-only test also checks all 526 saved Multicall replies and the receipt and trace checks supported by the archive. It makes zero network requests.

```bash
cd lessons/33-jit-liquidity
python3 -B -m unittest -v test_recording
python3 -B ledger.py data/report-20000000-20002047-top5.json | cmp - observations.md
```

To replay the new recording, run these commands from the lesson directory. The scanner reads the recorded replies, repeats the online checks and writes a second report. The first comparison checks every byte of the two reports. The second regenerates the published ledger.

```bash
run=data/rerun-20000000-20002047-top5
python3 -B scan.py --offline --first 20000000 --last 20002047 --top 5
cmp "$run/report.json" "$run/report-offline.json"
python3 -B ledger.py "$run/report-offline.json" | cmp - observations.md
```

The JSON records the block times, pool counts and each swap comparison. From the same directory, sum the window account in wei and cross-check it against the individual and paired remainders.

```bash
python3 -B - <<'PYTHON'
import json
from pathlib import Path

report = json.loads(Path("data/rerun-20000000-20002047-top5/report.json").read_text())
rows = report["episodes"]
receipts = {tx["hash"]: tx for row in rows for tx in row["costs"]["txs"]}
gross = sum(row["marked"]["gross"] for row in rows)
gas = sum(tx["gas_wei"] for tx in receipts.values())
direct = sum(tx["direct_wei"] for tx in receipts.values())
net = gross - gas - direct
individual = [row["marked"]["remainder_wei"] for row in rows]
groups = report["summary"]["shared_transaction_groups"]
assert net == sum(x for x in individual if x is not None) + sum(g["remainder_wei"] for g in groups)
print(len(receipts), gross, gas, direct, net)
PYTHON
```
