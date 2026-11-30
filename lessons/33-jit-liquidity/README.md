# Lesson 33: Just-in-time liquidity on Uniswap V3

In Ethereum blocks 20,002,048–20,002,247, one position in the five busiest Uniswap V3 pools opened before an external swap and closed after it. It supplied **55.3042% of the active liquidity** during that fill. Its fees and change in principal left **−0.040998961 WETH** after charging both LP transactions in full. Both transactions also swapped in the same pool. [Position and swap tables](observations.md).

## Run it

From the repository root, with Python 3.10 or later:

```bash
python3 lessons/33-jit-liquidity/scan.py
```

The default is Ethereum mainnet blocks 20,002,048 through 20,002,247 inclusive, ranked by swap count. To change the cohort, pass `--first`, `--last` and `--top`. The script reads the free public dRPC endpoint. It checks finality, asks for logs in batches of 100 blocks, batches contract reads with Multicall3 (PF-22), and backs off on rate limits. It saves the RPC evidence and a per-position JSON report under the ignored `data/` directory. A cold run needs historical pool state and transaction traces.

## What it does

1. Count Swap logs by emitter. In descending count order, verify each contender's token pair and fee with the canonical factory at the final block. Break ties by ascending pool address. See PF-55, PF-75 and PF-297.
2. Order pool logs by block and log index. For one owner and tick range, count the Mint that opens an empty liquidity balance and the first Burn that returns it to zero. Partial burns belong to that same position. Require an enclosed same-pool Swap whose transaction sender differs from both the opening and closing senders. Check candidate-block logs against receipts. Use the parent liquidity, or work back from the ending liquidity through all the block's edits. An earlier Initialize in the same pool also establishes an empty starting account. Skip pairs whose opening or closure cannot be established. See PF-82, PF-179, PF-270, PF-271 and PF-296.
3. Sum collections from the mint until the next liquidity change after closure, or block end. Subtract the principal credited by the burns. For a single mint and burn, value the signed change in principal at the price just after the last enclosed swap. Assign collected fees only when the opening account and the intervening edits allow it. Inferring opening liquidity alone leaves the old amounts owed unknown. All amounts are integers in raw token units. See PF-56 and PF-272.
4. Add fees to the change in principal in each token. Convert the combined amount to WETH and round down once for these WETH pools. Deduct the full receipt gas and net ETH paid to the fee recipient for each distinct mint, burn and collect transaction, including a separate zero-liquidity burn that updates fees. When several positions share a receipt, report their combined remainder and charge it once. Keep the whole-block recipient balance reconciliation separate. See PF-1, PF-6, PF-271 and PF-274.
5. Rebuild the pool from its parent state and earlier logs. Replay each traced swap with its direction, signed amount and price limit. Check input, output, ending price, tick and active liquidity against the Swap event. Measure the minted share at entry and at each paid step. Remove the mint and replay the same call. Carry the alternate state forward while the calls are verified and fill the same fixed input or output. If a fill changes, later swaps start at their observed pre-swap prices. Label those comparisons conditional and exclude them from the better, worse and equal counts. See PF-56 through PF-58, PF-75 and PF-273.

## Observed

The **200 blocks from 20,002,048 through 20,002,247** ran from **2024-06-02 05:28:11 to 06:08:35 UTC**. The last block hash was `0x196eecc925ae65a4ca57205cd87177272ebf71d3482670869df128c21346cced`. The cached finalized head was 26,527,984. The topic search returned 1,705 Swap logs from 377 emitters. The top five factory-verified pools accounted for **427 swaps**.

| Pool in swap-count order (PF-297) | Swaps | Completed positions | Distinct enclosed external swaps |
|---|---:|---:|---:|
| WETH / USDT, 0.05% | 104 | 0 | 0 |
| USDC / WETH, 0.05% | 103 | 0 | 0 |
| WETH / USDT, 0.01% | 78 | 0 | 0 |
| PEW / WETH, 0.30% | 74 | 1 | 1 |
| TURBO / WETH, 0.30% | 68 | 0 | 0 |

At block **20,002,064**, one sender opened the PEW/WETH position at log 8 and closed it at log 108. The entire minted liquidity was burned. The collection at log 111 left zero owed in both tokens at block end. Swap 46 had a different transaction sender. It spent **1.191910239400145046 WETH** and received **76,104,500.622 PEW**. Removing the mint gave **75,280,764.048 PEW** for the same input. The difference was **823,736.574 PEW**. PEW amounts here are rounded to three decimals. The position's share was 55.3042% at entry and throughout the fill. [Swap receipt](https://etherscan.io/tx/0xb234033b3152904164fe2d6ddce00fc45970275ef6aedb95b523de3c7c15a173#eventlog).

| Position account at block 20,002,064 | WETH wei |
|---|---:|
| Collected fees above burned principal | +1,977,527,639,406,383 |
| Change in principal at the end of swap 46 | −5,863,647,722,156,420 |
| Fees plus marked principal change | −3,886,120,082,750,037 |
| Gas for both full LP transactions (1,647,815 gas) | −37,112,840,890,965,647 |
| Net ETH paid directly to the fee recipient in those transactions | 0 |
| **Remainder after both full transactions** | **−40,998,960,973,715,684** |

![Fees, marked change in principal, full transaction gas and resulting remainder for the PEW/WETH position at block 20,002,064.](figures/position-outcomes.svg)

## Reading the result

Swap 46 received more PEW with the position present. For the provider, the same swap changed the mix of tokens recovered at burn. The position returned **42,088,950.573557781799387510 fewer PEW** and **0.657198352162721156 more WETH** than the mint required. At the ending pool price, the decline in principal value exceeded the collected fees before charging any gas.

The mint transaction also swapped at log 5, and the burn transaction swapped at log 114. The remainder charges all their gas while valuing only the position. The receipts give no allocation of that gas between providing liquidity and trading. The whole-block residual for the fee recipient was −77,501,834,867,502,220 wei. The two LP transaction traces showed zero direct payments. [Mint receipt](https://etherscan.io/tx/0xad54dd6ca52c24d0ca642e9ae7de1ec90c48d42944cbb4ec49dc2d62cc8b5c2a#eventlog) · [Burn and collection receipt](https://etherscan.io/tx/0x222b120b578381e9b69c52addd26a3768ab4f551d04dd6de7f957cd2cb198753#eventlog).

Rerunning the preceding window (blocks 20,000,000–20,002,047) still gave 102 completed positions. Six shared receipts in pairs. Of the other 96, **62 had a negative remainder after charging their full transactions**. In 75 of the 96, an LP transaction also swapped in the same pool. These accounted for 48 of the 62 negative remainders. The new window gives one further example of that accounting convention. Neither sample measures the provider's profit across all the trades.

## What this lesson cannot tell

Different transaction senders can have the same controller. Receipts cannot establish whether the provider and swapper were the same party. They also omit bundles that failed to land. The count covers the five selected pools in each window. Separate payments, other trades and off-chain hedges can change the sender's profit. Selling the entire inventory at the post-swap valuation price was not tested. [Uniswap's JIT liquidity study](https://blog.uniswap.org/jit-liquidity).

The replay keeps the traced pool call fixed. A router could change the amount on another hop, hit a minimum output or revert. Whole-route execution, different transaction orderings and alternative builder bids were not tested. At block 20,002,064, swap 5 changed the pool before mint 8. A QuoterV2 call at the parent would start from a different price, so this example has no independent parent-block quote. See PF-187.

## Offline checks

Regenerate the figure and run the tests from the repository root:

```bash
python3 lessons/33-jit-liquidity/figures.py
python3 -B -m unittest discover -s lessons/33-jit-liquidity -v
```

The tests cover split burns, reused ranges with a missing parent read, new pool initialization, separate fee-update receipts and shared costs. A two-swap test checks the observed-price fallback after a changed fill.

After one complete run, reproduce the report with zero network requests and check the published tables byte for byte:

```bash
cd lessons/33-jit-liquidity
python3 scan.py --offline
python3 ledger.py data/report-20002048-20002247-top5.json | cmp - observations.md
```
