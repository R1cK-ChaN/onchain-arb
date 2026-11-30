# Lesson 12: LVR by the book

Lesson 6 valued recorded swaps in the Uniswap V2 WETH/USDC pool at a
Binance reference price. This lesson also prices a hypothetical trade at
each block opening. It starts with the observed reserves, trades to the
edge of the fee band, and values the hedge at the last Binance close
before the block timestamp. Comparing this after-fee estimate with the
value of actual swaps illustrates two ways to measure the cost of stale
prices in studies of loss-versus-rebalancing (LVR). [Lesson 6](../06-pool-vs-exchange/)

## Run it

Run from the repository root with Python 3 and its standard library.

```bash
python3 lessons/12-lvr-by-the-book/lvr.py
```

The default window is pinned to blocks 26524348–26527347, inclusive. The
first run reads the opening reserves through MEV Blocker, fetches headers
and pool logs together from the SQD Ethereum archive, and downloads Binance
ETHUSDC one-second candles. The inputs are cached under the lesson's ignored
`data/` directory. Run the same window from the cache with `--offline`.
[SQD Ethereum archive](https://sqd.dev/chains/ethereum/)

## What it does

1. Look up USDC/WETH in the Uniswap V2 factory and check that it returns
   the pool being studied. Read that pool's token order and reserves in the
   same Multicall3 request at the parent of the first block (PF-1 to PF-3,
   PF-22, PF-149). Work forward one block at a time, including blocks in
   which the pool did nothing.
2. Before applying any of a block's logs, compare the opening reserve price
   with the last completed Binance one-second candle. At block timestamp
   `t`, that candle opened at `t - 1` (PF-19).
   With exchange price `p` and fee factor `f = 0.997`, the fee band in
   USDC per WETH runs from `f × p` to `p / f`. Below it, the trader buys
   WETH from the pool. Above it, the trader sells WETH to the pool.
3. Use the rounded swap output from PF-4. Find the smallest integer input
   that moves the reserve price to or just across the nearer edge. Value
   what the trader receives at `p` and subtract the full input. Keep each
   positive result, with the pool fee already paid. Count the block once.
   Milionis, Moallemi and Roughgarden give the fee-band rule in Lemma 2.
   [Arbitrage profits in the presence of fees](https://arxiv.org/pdf/2305.14604#page=10)
4. Advance the reserves at every `Sync` in log order (PF-5). Identify
   swaps by the accompanying `Swap` event (PF-150), even when one reserve
   stays unchanged. For each token, subtract the gross output from the
   gross input. The pool's net at the exchange price is
   `ΔUSDC + p × ΔWETH`, with the changes in whole tokens. Compute fees on
   gross inputs using lesson 6's per-swap integer rounding. Fees minus
   this net give the amount the pool gave away before fees.
5. Repeat both calculations with the last completed candle at the actual
   parent timestamp and at `t + 1`. Only the exchange price changes.
   The `t + 1` reading uses the close of the block's own second, as in
   lesson 6. That close can include trades from after the block timestamp.

The token units, pool reads, fee formula and event definitions are in the
[protocol facts](../../docs/protocol-facts.md).

## Observed on blocks 26524348–26527347

The 3,000 blocks ran from 2026-11-29 23:57:59 to 2026-11-30 09:58:47 UTC.
Starting from the reserves at block 26524347, the pool recorded 284
`Sync` events. An independent RPC read matched all 284 reserve updates
and all 278 `Swap` events, including their gross amounts. The other six
updates accompanied three mints and three burns. The final logged reserves
matched `getReserves()` at block 26527347.

Each row uses the last Binance candle that had closed by the indicated
time. Amounts are in USDC. Profits and give-aways are also shown as shares
of that row's fees. Block percentages use all 3,000 blocks.

| Price as of | Actual fees | Fee-band profit | Profitable blocks | Actual swaps, before-fee give-away | Pool net |
|---|---:|---:|---:|---:|---:|
| Parent timestamp | 1,387.27 | 16.74 (1.21%) | 94 (3.13%) | 548.84 (39.56%) | +838.43 |
| Block timestamp | **1,387.16** | **111.79 (8.06%)** | **154 (5.13%)** | **764.73 (55.13%)** | **+622.43** |
| One second later | 1,387.13 | 110.82 (7.99%) | 158 (5.27%) | 771.62 (55.63%) | +615.52 |

![For blocks 26524348–26527347, at the last close before each block timestamp, fee-band profit was 8.06% of actual fees. The before-fee give-away on recorded swaps was 55.13% of fees.](figures/fee-measures.svg)

Amounts are rounded separately. In the last row, give-away plus pool net
was `771.616385 + 615.515742 = 1,387.132127` USDC before display rounding.
Lesson 6 starts at the first `Sync`. Dropping that swap and using lesson
6's price (last row) leaves 277 swaps and a give-away of 55.52% of fees
in this window.

## Reading the result

In these 3,000 blocks, the recorded swaps left the pool ahead by 622.43
USDC when valued at the close before each block timestamp. Subtract that
net from 1,387.16 USDC in fees and the pool gave away 764.73 USDC before
fees, or 55.13%. This includes swaps in both directions and every size.

The hypothetical trade to the band edge showed a positive after-fee
profit at 154 openings, including 49 blocks with no pool `Sync`. At the
other 2,846 openings it yielded no positive profit. The 111.79 USDC
total values each opening separately against observed reserves. A price
gap can persist and enter this sum in successive blocks.

The choice of second matters even with identical reserves. Replaying
blocks 26490414–26499413 with the close of each block's own second gave
903.55 USDC across 508 blocks. At the last completed close before each
timestamp, the same calculation gave 780.19 USDC across
503 blocks. In the new window the one-second timing change was smaller
and went the other way, from 111.79 USDC at the block timestamp to
110.82 USDC one second later.

Ahlroos and Eloranta report **22.3% of fees** and **6.6% of blocks** for
this V2 USDC/WETH pool over blocks 17162286–18473542 (April–October 2023).
They also compare the previous block's observed pool state with the next
block's Binance price. They use edges of `p / 1.003` and `1.003 × p` and
deduct fees from a continuous price move. Here the trade uses integer
output and leaves the input fee in the reserves. In blocks
26524348–26527347 the corresponding estimates were 8.06% and 5.13%.
[Ahlroos and Eloranta, §§3.1–3.2 and Table 1](https://hackmd.io/@anteroe/BkIbSfwmJx#table-1)

**How often should the pool cross the band?** From the parent of the first
block through the last block, take the last close before each timestamp.
For each adjacent pair, set `r = ln(p_new / p_old)`. The realized volatility
`sigma = sqrt(sum(r²) / elapsed_seconds)` was 0.00009638 per square root
of a second. The 3,000 intervals included 2,994 of 12 seconds and 6 of
24 seconds. Their mean `dt` was 12.0240 seconds. With log half-width
`gamma = -ln(0.997)`, the model predicts
`P = 1 / (1 + gamma / (sigma × sqrt(dt / 2)))` = **7.29%**. The measured
share was **5.13%**. The formula assumes a driftless Brownian log price,
Poisson block arrivals and a trade at every profitable opening.
[Milionis, Moallemi and Roughgarden, Theorem 1](https://arxiv.org/pdf/2305.14604#page=13)

## What this lesson cannot tell

The last completed candle gives a historical reference price. The data
do not show when a trader received that price or whether the whole hedge
could fill there. The calculation uses the first integer input to cross
the edge. Other sizes can give different profits. Gas, ordering, the
exchange spread, depth and trading fees were not measured.

Fritsch and Canidio carry a simulated arbitrage-only position forward
and read the **open** of each block's one-second candle. Here every block
starts from the pool's observed reserves and uses the **close** of the
preceding second for the opening comparison. [Fritsch and Canidio, §3.1](https://arxiv.org/html/2404.05803v2#S3.SS1)

## Offline checks

```bash
python3 -m unittest discover -s lessons/12-lvr-by-the-book -v
python3 lessons/12-lvr-by-the-book/lvr.py --offline
```

The tests use synthetic inputs and a price change at block 26490667. The second command replays the pinned
observation after its inputs have been cached.

Regenerate the figure with `python3 lessons/12-lvr-by-the-book/figures.py`.
