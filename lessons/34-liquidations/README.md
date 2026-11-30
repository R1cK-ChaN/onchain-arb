# Lesson 34: Where the liquidation bonus goes

Aave sets the discount on a borrower's collateral. Liquidators compete to
collect it. In the August 2024 window below, nearly two thirds of the
discount went to the block fee recipients. Most arrived as direct ETH
payments. The gas price alone would have missed them.

## Run it

Run this from the repository root using Python 3 and its standard library.

```bash
python3 lessons/34-liquidations/measure.py
```

The window is fixed. The script checks the chain ID, the finalized head and
both boundary hashes. It reads logs, receipts and historical contract state
from the free MEV Blocker archive. It reads transaction traces and balance
changes from the free dRPC endpoint. It caches public responses in the
lesson's ignored `data/rpc/` directory and backs off on rate limits.

The command prints the split and writes `data/report.json`. Under
`transactions`, each record has its hash, position, gas in wei, receipt
evidence, direct payment and net asset flows. Its `events` list contains
each borrower's token amounts, dollar values and health-factor history
result. The `markets` section gives the oracle, prices and token decimals
at each event block. Fields ending in `_usd8` are integers in hundred
millionths of a dollar.

## What it does

1. Scan the Core Pool for every `LiquidationCall` in consecutive 50-block
   chunks. Match the results to each successful receipt and its position
   in the block. Keep the Pool caller and the transaction sender separately
   (PF-82, PF-104, PF-276).
2. At the end of each event block, call the addresses provider's
   `getPriceOracle()`, then the returned oracle's `getAssetPrice(asset)`.
   Read the quote currency, unit and token decimals at the same block.
   Batch contract reads with Multicall3 (PF-22, PF-278). Value each leg as
   raw amount times price divided by the token's unit, rounding down.
   Subtract debt value from collateral value. The event already accounts
   for the treasury's share of the bonus (PF-277).
3. Look for explicit flash-loan and swap events in the same receipt.
   Check the emitter for Aave Core, Balancer V2 and Morpho Blue. For V2-
   and V3-style pools, match the event signature and layout. Check the call
   trace separately for a liquidation inside a V3-style swap callback
   (PF-280, PF-281).
4. Charge each transaction once, including those with several liquidations.
   Separate the gas burned from the priority fee. Apply lesson 27's balance
   method to the transaction itself. Get the fee recipient's ETH balance
   change from `trace_replayTransaction` with `stateDiff`, then subtract
   this transaction's priority fee. Check that the recipient neither paid
   the gas nor sent ETH out. Compare the remainder with successful native
   transfers to that address in `trace_transaction`. This excludes
   payments by other transactions in the block (PF-6, PF-12).
5. Mark all ETH costs at the same block's WETH price. Subtract the burn,
   tip and direct payment from the marked bonus. Then measure what stayed
   at the sender and Pool caller addresses together. Add incoming ETH and
   ERC-20 transfers, subtract outgoing transfers and gas, and account for
   WETH wrapping and unwrapping (PF-8). Transfers between those addresses
   cancel. A missing trace leaves the direct payment and retained amount
   unknown.

Addresses, event definitions and sources are in the
[protocol facts](../../docs/protocol-facts.md).

## Observed at blocks 20460000–20460199

The 200 finalized Ethereum mainnet blocks span **2024-08-05 04:33:11
through 05:12:59 UTC**. The last block hash is
`0x8268fff48648d5f8176fe016140f1965c6f42819bf6d00a73c40ecd9558b85c4`.
This window was selected for liquidation activity. Two public endpoints
returned the same 52 events. They cover 52 borrowers, 46 transactions and
27 blocks. Four transactions contain two liquidations each and one contains
three. Their fees and net flows are reported for each transaction as a
whole. The receipts do not assign those shared costs to individual calls.
All 52 paid out the collateral as underlying tokens.

At the 27 block ends the oracle marked the debt repaid at **$820,114.84**
and the collateral awarded at **$861,755.07**. Their difference was
**$41,640.23**. The following shares all use that difference as denominator.

| Destination or remainder in this window | Oracle value | Share of bonus |
|---|---:|---:|
| Gas burned | $2,759.69 | 6.63% |
| Priority fees to the block fee recipient | $330.04 | 0.79% |
| Direct ETH payments to the block fee recipient | $27,132.12 | 65.16% |
| Bonus left after gas and direct payments, before trading costs | $11,418.38 | 27.42% |

The 46 transactions paid 1.339166011173570795 ETH in gas, including tips.
Direct payments totaled 11.823515115434267580 ETH across 35 transactions.
All 46 balance checks agreed with the call traces, including the 11 zeros.
The block fee recipients received **65.95%** of the marked bonus in tips
and direct payments combined.

![At blocks 20460000–20460199, block fee recipients received 65.95% of the oracle-marked liquidation bonus. Direct ETH payments accounted for 65.16% of the bonus and priority fees for 0.79%.](figures/bonus-split.svg)

All 46 receipts showed a swap. Ten also showed an explicit flash loan,
nine from Balancer V2 and one from Morpho Blue. In 27 of the other 36,
the trace placed a liquidation inside a V3-style swap callback. For
example, at block 20460064 the pool sent 501.016535 USDT to the liquidator
before the callback used that amount to repay the debt. The receipt had no
separate flash-loan event. [Transaction at index 42](https://etherscan.io/tx/0x68c613bbfff7783ddadd3509a0d6d5ae849b142380a9cded296dd2103a35e5d2)

Eleven Pool caller addresses executed the 52 liquidations. The busiest two
handled 13 and 12, together **48.08%** of the events. Ranked by marked
bonus, the two largest callers took **45.18%** before costs. Sixteen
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

At block 20460019, transaction 26 of 393 repaid **718.890799 USDC** and
received **0.319096949246206745 WETH**. The oracle priced one USDC at
$0.99996534 and one WETH at $2,354.19. That gave a $32.35 bonus. Gas cost
$26.79, the tip was zero, and the direct payment cost $3.32. The marked
remainder was $2.24. After the swap and all transfers, the sender and
liquidator together gained 0.066694 USDC and 0.000119924394642814 ETH,
worth **$0.35** at that block. [Transaction at index 25](https://etherscan.io/tx/0x5062340073bb5ae5d7a105e3003e074a4f92637e12de267d1512ba48cdc0c655)

Over the full window, the sender and Pool caller addresses had **−$5,316.07**
in combined marked net flows. The $11,418.38 remainder uses oracle
prices. What stays at the measured addresses also depends on exchange
rates, funding costs and where a contract sends the proceeds. At block
20460155, one liquidator sent **4,025.523140 USDC** to a third address
after repaying its loan. The measured sender and caller together spent
$2,872.48 net in that transaction. The receipt identifies the USDC
destination but gives no evidence of who owns it.
[Transaction at index 1](https://etherscan.io/tx/0x3bbcaf1b8834dd436249ced256a248d854d1fd442b97135c9bef8860c461fa64)

## What this lesson cannot tell

- The first block at which a particular pair could actually be liquidated
  is unresolved. End-of-block health factors miss crossings and recoveries
  inside a block. Earlier unhealthy episodes, pair eligibility and
  reserve restrictions were not reconstructed. For 17 events the account
  was already below one at the oldest checked close.
- The oracle mark uses each asset's block-end price. An intrablock update
  or an eMode price source can make it differ from the execution mark.
  A swap log establishes that the transaction swapped. It does not trace
  the sale of every unit seized. Price risk on collateral held past the
  transaction and later sales were not measured.
- Address flows count logged token movements and traced ETH. Common
  ownership, third-party payout wallets, silent token balance changes and
  off-chain settlements remain unknown. A block fee recipient can pass
  revenue to a proposer. The builder's final profit was not observed.
- The scan finds successful Pool events. It excludes reverted attempts,
  losing transactions that were never included, and their costs. A place
  near the front of the block does not reveal the competing bids.

## Offline checks

Regenerate the figure with `python3 lessons/34-liquidations/figures.py`.

Run the hand-made receipt, trace, oracle and health-factor tests without
a network connection.

```bash
python3 -B -m unittest discover -s lessons/34-liquidations
```

After one online run, replay the full observation from the cached public
reads.

```bash
python3 lessons/34-liquidations/measure.py --offline
```
