# Lesson 34: Liquidation bonuses and payments to fee recipients

Aave liquidators repay debt and receive collateral at a discount. How
large were their payments to block fee recipients compared with that
discount? Across 52 liquidations in Ethereum blocks 20460000–20460199,
fee recipients received **$27,462.16**, or **65.95%** of the oracle-marked
bonus. Direct ETH transfers accounted for $27,132.12 of that total.
The rest came from priority fees.

## Run it

Run this from the repository root using Python 3 and its standard library.

```bash
python3 lessons/34-liquidations/measure.py
```

The window is fixed. An online scan asks the free MEV Blocker archive
and dRPC for their chain IDs, finalized heads and both boundary headers
on every run, even with a warm cache. An offline scan checks the saved
replies. MEV Blocker supplies the selected receipts and historical state.
dRPC supplies receipts for each event block, call traces and transaction
balance changes. The script backs off on rate limits and keeps responses
by endpoint in the lesson's ignored `data/rpc/` directory.

The command prints the measured costs and writes `data/report.json`.
`log_sources` lists the endpoints that supplied the matching event list.
If dRPC cannot supply the logs, the report records the reason in
`log_check_error` and uses the MEV Blocker scan alone. Event blocks still
need the independent receipts. A disagreement or an incomplete receipt
inventory stops the run.

Under `transactions`, each record has its hash, position, gas fee in wei,
receipt evidence, direct payment and net asset flows. Its `events` list contains
each borrower's token amounts, dollar values and health-factor history
result. The `markets` section gives the oracle, prices and token decimals
at each event block. Fields ending in `_usd8` are integers in hundred
millionths of a dollar.

## What it does

1. Scan the Core Pool for every `LiquidationCall` in ranges of up to 50
   blocks. Compare the two scans by block and transaction hash, log and
   transaction index, emitter, topics and event data. Check that the
   header has the requested height and distinct transaction hashes. Read
   all dRPC receipts in each event block and fetch missing slots by hash.
   Check every log's block, transaction, index and removal flag, and check
   its receipt's bloom against the presence of logs. Match all receipt
   liquidations to the scan. Compare each selected MEV Blocker receipt's
   ordered logs with dRPC before counting token transfers or swaps.
   Keep the Pool caller and the transaction sender separately
   (PF-82, PF-104, PF-179, PF-276).
2. At the end of each event block, call the addresses provider's
   `getPriceOracle()`, then the returned oracle's `getAssetPrice(asset)`.
   Read the quote currency, unit and token decimals at the same block.
   Pin market and borrower history reads to their header hashes and batch
   them with Multicall3 (PF-22, PF-200, PF-278). Value each leg as
   raw amount times price divided by the token's unit, rounding down.
   Subtract debt value from collateral value. The event already accounts
   for the treasury's share of the bonus (PF-277).
3. Look for explicit flash-loan events and logs matching a `Swap` event
   in the same receipt. Check the emitter for Aave Core, Balancer V2 and
   Morpho Blue. For V2- and V3-style logs, match the event signature and
   layout. In the trace, look for the swap target calling back to the
   swap caller with the Uniswap V3 or PancakeSwap V3 selector. Count a
   transaction once if a successful callback encloses a Core liquidation
   (PF-266, PF-280, PF-281).
4. Check receipt gas against the cumulative gas at each slot and the
   block header's total (PF-436). Charge each transaction once, including
   those with several liquidations.
   Separate the gas burned from the priority fee. Sum successful ETH
   transfers from other addresses to the fee recipient in
   `trace_transaction`. That sum is the direct payment. When
   `trace_replayTransaction` supplies a `stateDiff`, check that the
   recipient neither paid the gas nor sent ETH out. Its balance gain in
   this transaction, less the priority fee, must match the traced sum
   (PF-6, PF-12, PF-274).
5. Mark all ETH costs at the same block's WETH price. Subtract the burn,
   tip and direct payment from the marked bonus. Then measure what stayed
   at the sender and Pool caller addresses together. Add incoming ETH and
   ERC-20 transfers, subtract outgoing transfers and gas, and account for
   WETH wrapping (PF-8) and unwrapping (PF-109). Transfers between those
   addresses cancel. Without the call trace, the direct payment, marked
   remainder, combined address net and callback status are unknown. The
   summary leaves the exact payer and callback counts unknown too. If
   only the state diff is unavailable, including a null `stateDiff`, the
   report keeps the traced amounts and callback status, records the reason
   in `missing_reads` and sets `balance_checked` to `false`.

Addresses, event definitions and sources are in the
[protocol facts](../../docs/protocol-facts.md).

## Observed at blocks 20460000–20460199

The 200 finalized Ethereum mainnet blocks span **2024-08-05 04:33:11
through 05:12:59 UTC**. The last block hash is
`0x8268fff48648d5f8176fe016140f1965c6f42819bf6d00a73c40ecd9558b85c4`.
The window was selected for liquidation activity. MEV Blocker and dRPC
independently returned the same 52 events. They cover 52 borrowers in
46 transactions across 27 blocks. Of those transactions, 41 had one
liquidation each, 4 had two each and 1 had three. Fees and net flows are
measured per transaction. All 52 events paid out the underlying collateral.

At those 27 block ends, the debt repaid was worth **$820,114.84** at
oracle prices. The collateral awarded was worth **$861,755.07**.
Their difference, **$41,640.23**, is the marked bonus used as the
denominator below.

| Cost or remainder in this window | Oracle value | Percent of marked bonus |
|---|---:|---:|
| Gas burned | $2,759.69 | 6.63% |
| Priority fees to the block fee recipient | $330.04 | 0.79% |
| Direct ETH payments to the block fee recipient | $27,132.12 | 65.16% |
| Marked bonus less gas and direct payments, before trading costs | $11,418.38 | 27.42% |

The 46 transactions paid 1.339166011173570795 ETH in gas, including tips.
Direct payments totaled 11.823515115434267580 ETH across 35 transactions.
All 46 balance checks agreed with the call traces, including the 11
transactions with no direct payment. Together, tips and direct payments
to the fee recipients were worth **$27,462.16**.

![In blocks 20460000–20460199, direct ETH payments to fee recipients equaled 65.16% of the oracle-marked bonus. Tips added 0.79%, for a total of 65.95%.](figures/bonus-split.svg)

All 46 receipts contained a log matching a `Swap` event. Ten also recorded
an explicit flash loan, nine from Balancer V2 and one from Morpho Blue.
In at least 29 of the other 36 transactions, the trace placed a Core
liquidation inside a V3-style swap callback. Of those 29, 26 matched only
the Uniswap V3 callback selector, 2 matched only the PancakeSwap V3
selector and 1 matched both. At block 20460185 the pool sent
1,534.633018 USDC to the liquidator before the callback used that amount
to repay the debt. The receipt had no separate flash-loan event.
[Transaction at index 14](https://etherscan.io/tx/0x57a17d1ac2ffed46135140a41e9bab4475b4d8485cfa8feb2149983815980e94)

Eleven Pool caller addresses executed the 52 liquidations. The busiest two
handled 13 and 12, together **48.08%** of the events. Ranked by marked
bonus, the top two accounted for **45.18%** before costs. Sixteen
addresses sent the 46 transactions. Their zero-based positions ranged
from 1 to 155, with 19 of 46 in the first ten positions of their blocks.

### How long had the borrower been below the threshold?

For each event at height `B`, read `getUserAccountData(user)` at `B-1`.
Walk backward one block at a time until the health factor reaches one, or
until 32 consecutive prior closes have been read. If the most recent
healthy close is `H`, count `B - (H + 1)` blocks. A healthy parent and a
successful liquidation in its child give zero. When every sampled close is
below one, keep only the lower bound. This measures the start of the
observed run of unhealthy block ends (PF-279).

| Blocks from the observed crossing to liquidation | Events in the window |
|---|---:|
| 0 | 23 |
| 1 | 8 |
| 2 | 1 |
| 3 | 1 |
| 20 | 1 |
| 23 | 1 |
| At least 32 prior unhealthy block ends | 17 |

## Reading the result

Across these 200 blocks, priority fees alone equaled 0.79% of the
marked bonus. Including direct ETH transfers raises the share to 65.95%.
The traces identify who paid. How much of each payment came from the
collateral discount remains unknown.

Checking only the Uniswap V3 selector found 27 callback transactions in
this window. The PancakeSwap V3 selector added two, at block 20460189
(index 61) and block 20460190 (index 4). In each case the contract that
made the callback also emitted the matching `Swap` log.

At block 20460189, the transaction at index 61 repaid **43,617.037165 USDT**
and received **19.938320912915144165 WETH**. The marked bonus was
$1,961.85836289. The tip was zero and the direct payment was worth
$1,981.74259708. The payment alone exceeded the bonus by **$19.88423419**.
After $71.08638226 in gas, the marked remainder was −$90.97061645. The
sender and Pool caller's combined net flow was positive, worth $6.32693763
at that block. [Transaction at index 61](https://etherscan.io/tx/0x2394605eeb923b4c988cb2ab913498775861430ee6fb642e9a1063fd5c1d5f8a)

Over the 200 blocks, the sender and Pool caller addresses had **−$5,316.07**
in combined marked net flows. The $11,418.38 remainder uses oracle
prices. What stays at the measured addresses also depends on exchange
rates, funding costs and where a contract sends the proceeds. At block
20460155, log 27 records repayment to Morpho. In log 28 the same Pool
caller sent **4,025.523140 USDC** to
`0xc70f00cd7e461686b04b0e912e309beca8b80ea0`. The measured sender and
caller together spent $2,872.48 net in that transaction.
[Transaction at index 1](https://etherscan.io/tx/0x3bbcaf1b8834dd436249ced256a248d854d1fd442b97135c9bef8860c461fa64)

## What this lesson cannot tell

- The first block at which a particular pair could actually be liquidated
  is unresolved. End-of-block health factors miss crossings and recoveries
  inside a block. Earlier unhealthy episodes, pair eligibility and
  reserve restrictions were not reconstructed. For 17 of the 52 events,
  the account was below one at every one of the 32 prior closes checked.
- The oracle mark uses each asset's block-end price. An intrablock update
  or an eMode price source can make it differ from the execution mark.
  Any contract can emit a log with a V2- or V3-style `Swap` signature and
  layout. Confirming a swap needs evidence such as the pool calls in the
  trace. The lesson did not track the sale of every unit seized or the
  price risk on collateral held past the transaction.
- Address flows count logged token movements and traced ETH. A transfer
  identifies its destination. Ownership of that address, any additional
  payout wallets, silent token balance changes and off-chain settlements
  remain unknown. A block fee recipient can pass revenue to a proposer.
  The builder's final profit was not observed.
- The 200 blocks were chosen for liquidation activity. They cannot
  establish the typical payment share. The scan finds successful Pool
  events. A block missed by both scans receives no receipt inventory.
  The scan excludes reverted attempts,
  losing transactions that were never included, and their costs. A place
  near the front of the block does not reveal the competing bids.

## Offline checks

Regenerate the figure with `python3 lessons/34-liquidations/figures.py`.

Run the receipt, trace, oracle and health-factor tests offline. The figure
tests also reproduce the saved SVG byte for byte and check the chart
against the published table. When `data/report.json` is available, they
compare the chart inputs with the measured totals.

```bash
python3 -B -m unittest discover -s lessons/34-liquidations
```

For blocks 20460000–20460199, the original recording reproduces the
published report. Both scans agree. The 1,154 stored receipt logs pass
the identity, order and removal checks. All 971 returns in 227 Multicall3
batches decode with the stricter offsets. The gas charges for all 46
selected transactions agree with the senders' balance changes after
accounting for traced ETH transfers.

The original client refreshed the finalized head online but could reuse
the chain ID and both boundary headers. It requested state by height.
The saved results lack the original reply IDs, HTTP headers and a second
endpoint's receipt inventory. One unlabelled receipt set covers block
20460019. Transaction 25 ends with a WETH withdrawal, its 18th log and
log 153 in that block. A replay of that recording with the new
`--offline` checks stops at the first missing independent receipt.

On 2026-12-01 an online run with the new checks read the window again
through MEV Blocker and dRPC in 427 requests. It read state by block hash
and took dRPC's receipts for all 27 blocks that contain a liquidation.
Every check passed. The rebuilt `data/report.json` is byte for byte the
report from the original recording, and an offline replay of the
completed cache writes the same file.

After an online run with the new checks, replay the 200 blocks from
both endpoints' caches. The command rebuilds `data/report.json`. Its
`summary` gives the totals used for the percentages. The transaction
records give the event counts, positions and individual amounts. The cached
boundary headers provide the UTC times, and the receipts show the token
transfers in the examples.

```bash
python3 lessons/34-liquidations/measure.py --offline
```
