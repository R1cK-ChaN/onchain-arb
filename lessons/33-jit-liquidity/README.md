# Lesson 33: Just-in-time liquidity on Uniswap V3

A liquidity provider can open a narrow range before a swap and close it after the swap in the same block. Across the five busiest Uniswap V3 pools in this sample, **102 positions surrounded a swap, 101 supplied liquidity during a fill, and 62 of the 96 positions with individually measurable costs ended below break-even**. The [position and swap tables](observations.md) give every result.

## Run it

From the repository root, with Python 3.10 or later:

```bash
python3 lessons/33-jit-liquidity/scan.py
```

The default is Ethereum mainnet blocks 20,000,000 through 20,002,047 inclusive, ranked by swap count. To change the cohort, pass `--first`, `--last` and `--top`. The script reads the free public dRPC endpoint. It checks finality, asks for logs in batches of 100 blocks, batches contract reads with Multicall3 (PF-22), and backs off on rate limits. It saves the RPC evidence and a per-position JSON report under the ignored `data/` directory. A cold run needs historical pool state and transaction traces.

## What it does

1. Count Swap logs for all emitting addresses in the window. In descending count order, verify each contender's token pair and fee with the canonical factory at the final block. Break ties by ascending pool address. This filters out other contracts with the same event signature. See PF-55, PF-75 and PF-275.
2. Order each selected pool's logs by block and log index. Match a positive Mint and Burn for the same owner and ticks. Require an enclosed same-pool Swap whose **transaction sender** differs from both LP transaction senders. The transactions can have other transactions between them. Check the parent position and replay changes to exclude already-closed positions. Verify the selected logs against receipts in candidate blocks. See PF-82, PF-179 and PF-270 through PF-272.
3. Sum collections for that position from mint through the next change after burn, or block end. Subtract the principal credited at burn. Check for old liquidity, unpaid balances and intervening position changes before assigning fees. Value the signed change in principal, burn amounts less mint amounts, at the price immediately after the last enclosed swap (PF-56). All amounts are integers in raw token units. All five pools here contain WETH (PF-1 and PF-275).
4. Add the fees and principal changes in each token, then convert the combined amount to WETH and round down once. Deduct full receipt gas and net ETH sent to the fee recipient in the mint, burn and collect transactions. Traces locate the direct payments. As in lesson 27, a second calculation reconciles the recipient's balances and priority fees across the whole block, including withdrawals and gas the recipient paid. A separate field keeps that block-wide figure. Shared transactions are charged once across the positions that used them. See PF-6 and PF-274.
5. Rebuild the pool immediately before the swap from the parent block and earlier logs. Measure the position's share at entry and at each paid step. Replay the traced direction, signed amount and price limit. Require the observed input, output, ending price, tick and active liquidity to match the Swap event. Remove the mint, rebuild its tick boundaries, and repeat the same pool call. For successive swaps, carry the alternate state forward. Compare output for equal input, or input for equal output. See PF-56 through PF-58, PF-75 and PF-273.

## Observed

The 2,048 consecutive blocks ran from **2024-06-01 22:36:47 UTC to 2024-06-02 05:27:59 UTC**. The last block hash was `0xcb1b1c96f2addbf42e8626cbd88de1c1a08d7d043cbad3185fa951a629a1ef20`. The node's finalized head was at 26,527,984 when sampled. The window began at a round block number chosen before counting.

The topic search returned 20,892 Swap logs from 1,184 emitters. The top five factory-verified pools accounted for **5,785 swaps**. The same-block screen found **102 mint/burn round trips across 97 blocks and all five pools**, enclosing **123 distinct external swaps**. At block 20,000,864 the same owner closed and reopened the same range. Those were two round trips. Pairing the first mint with the second burn would have added a spurious third one.

| Pool in swap-count order (PF-275) | Swaps | Round trips | Distinct enclosed swaps |
|---|---:|---:|---:|
| PEW / WETH, 1% | 1,522 | 71 | 89 |
| USDC / WETH, 0.05% | 1,491 | 10 | 10 |
| WETH / USDT, 0.05% | 982 | 3 | 3 |
| PEPEW / WETH, 1% | 943 | 7 | 8 |
| PEW / WETH, 0.30% | 847 | 11 | 13 |

All 102 positions burned the liquidity they had added. Each finished the block with zero owed in both tokens. One position in block 20,000,171 stayed outside the paid price range and collected zero fees. Of the **16 mint transaction senders**, `0xae2fc483527b8ef99eb5d9b44875f005ba1fae13` sent **83 of 102** mints (81.4%). The runner-up sent three. The mint and burn senders matched within every round trip. There were eight distinct core position owners.

For the 96 round trips with individually attributable costs, 34 remainders were positive and 62 were negative. The table uses nearest-rank percentiles in WETH, rounded to nine decimals. The JSON contains signed wei.

| Minimum | 25th percentile | 50th percentile | 75th percentile | Maximum |
|---:|---:|---:|---:|---:|
| −0.477215334 | −0.018142154 | −0.005552294 | 0.003581227 | 0.108419430 |

The other six positions shared transactions in pairs. After charging each distinct receipt once, the paired remainders were **+0.014621706 WETH** in block 20,000,171, **+0.007678211 WETH** in block 20,000,864 and **−0.177096971 WETH** in block 20,001,680. An individual split would require a rule for allocating the shared gas and payments.

![In blocks 20,000,000–20,002,047, 101 of 102 positions supplied liquidity during a fill. Of the 96 with individual costs, 62 ended below break-even and 34 above. The other 6 shared transaction costs in pairs.](figures/position-outcomes.svg)

There were **124 position–swap comparisons** because one swap passed between the mint and burn of two positions. Removing each mint separately answers a different question about that swap. The opening share exceeded half of active liquidity in 105 comparisons. In 18 comparisons the share changed between paid steps.

| Comparison for the original pool call | Result with the position present |
|---|---|
| 115 exact-input comparisons with equal fills | More output in 106, less in 8, equal in 1 |
| 8 exact-output comparisons with equal fills | Less input in all 8 |
| 1 exact-input comparison with unequal fills | Removing the mint in block 20,000,876 reached the original limit after spending only 15.61% of the specified input |

In all eight cases with less output, the swap followed an earlier enclosed swap in the opposite direction. Removing liquidity had already moved the alternate pool price farther on that earlier swap. The observed and alternate sequences then started the later swap from different prices.

## Reading the result

At block **20,000,005**, the USDC/WETH position was open between logs 145 and 155. It supplied **95.2869%** of the active liquidity throughout swap 149. The swap spent 3.501411415212401949 WETH and received 13,378.604723 USDC. The same input without the position returned 13,378.427391 USDC, a difference of **0.177332 USDC**. A separate QuoterV2 read at parent block 20,000,004 matched the alternate amount and ending price exactly. At block 20,000,362 it also matched the exact-output comparison for the next block. In both examples the selected mint was the only intervening price or liquidity edit in that pool. [Swap receipt](https://etherscan.io/tx/0xaca35f125e2f22ef79f1a7f27d7dac4910f3681d5f3fb26ed69e412a8b3abb8b#eventlog) · [QuoterV2 facts](../../docs/protocol-facts.md#pf-187).

| Position account at block 20,000,005 | Amount |
|---|---:|
| Fees collected above burned principal | +1,668,193,726,989,537 WETH wei |
| Change in principal | −12,748.061757 USDC and +3.334719260252084622 WETH |
| Value of that change at the end of swap 149 | −2,186,685,448,821 WETH wei |
| Gas for mint and burn/collect, 329,585 gas total | −1,663,509,614,399,015 wei |
| ETH paid directly to the fee recipient | −786,919,492,622,172 wei |
| **Remainder** | **−784,422,065,480,471 wei** |

The direct payment in this example came from the burn transaction. The recipient's whole-block residual was **−129,625,678,686,357,737 wei**. Across the block, more ETH flowed out of that address than into it after the fee adjustments. Assigning its balance change to this position would reverse the sign of the payment. [Burn and collection receipt](https://etherscan.io/tx/0xfef150521a57b781b63baf5111ae846885ce3048b67b550cb7f7ac0960b6bc31#eventlog).

## What this lesson cannot tell

Different transaction senders can have the same controller. Receipts cannot establish whether the provider and swapper were the same party. They also omit bundles that failed to land. The count covers five pools in one window and measures the on-chain pattern, including mixed strategies. [Uniswap's JIT liquidity study](https://blog.uniswap.org/jit-liquidity).

In 81 of the 102 round trips, an LP transaction also swapped in the same pool. The remainder values only the position and charges the whole transactions. Separate payments, other trades and off-chain hedges can change the sender's profit. The post-swap pool price is a valuation mark. Selling the entire inventory at that price was not tested.

The replay fixes the pool calls that actually occurred. A router could change the amount on another hop, hit a minimum output or revert. Whole-route execution, different transaction orderings and alternative builder bids were not tested.

## Offline checks

Regenerate the figure with `python3 lessons/33-jit-liquidity/figures.py`.

From the repository root:

```bash
python3 -B -m unittest discover -s lessons/33-jit-liquidity -v
```

Hand-made logs and traces cover reused ranges, other senders, split burns, unpaid balances, reverted transfers and shared receipts. The math tests cover exact input and output, negative ticks, initialized and empty ranges, partial fills and successive swaps.

After one complete run, reproduce the report with zero network requests and check the published tables byte for byte:

```bash
cd lessons/33-jit-liquidity
python3 scan.py --offline
python3 ledger.py data/report-20000000-20002047-top5.json | cmp - observations.md
```
