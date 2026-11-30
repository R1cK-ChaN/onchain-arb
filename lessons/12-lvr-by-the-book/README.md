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

The default window is pinned to blocks 26527348–26527847, inclusive. The
first run reads the opening reserves through MEV Blocker, fetches headers
and pool logs together from the SQD Ethereum archive, and downloads Binance
ETHUSDC one-second candles. The inputs are cached under the lesson's ignored
`data/` directory. Run the same window from the cache with `--offline`.
[SQD Ethereum archive](https://sqd.dev/chains/ethereum/)

If you have an older candle cache, run once online before using `--offline`.
The reader fetches fresh price pages because the old files could contain a
price saved before the last candle closed. It reuses the cached chain data.

## What it does

1. Look up USDC/WETH in the Uniswap V2 factory and check that it returns
   the pool being studied. Read that pool's token order and reserves in the
   same Multicall3 request at the parent of the first block (PF-1 to PF-3,
   PF-22, PF-149). Work forward one block at a time, including blocks in
   which the pool did nothing.
2. Before applying any of a block's logs, compare the opening reserve price
   with the last completed Binance one-second candle. At block timestamp
   `t`, that candle opened at `t - 1` (PF-19, PF-84).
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
   `ΔUSDC + p × ΔWETH`, with the changes expressed in whole-token units.
   As in lesson 6, value both gross inputs at the same price, apply the
   fee to their combined value, and round down once per swap to micro-USDC.
   Fees minus pool net give the amount the pool gave away before fees.
5. Repeat both calculations with the last completed candle at the actual
   parent timestamp and at `t + 1`. Only the exchange price changes.
   Lesson 6 uses the block-time price for its main result and counts every
   `Swap`, including the first. At `t + 1`, the close of the block's own
   second can include trades from after the block timestamp.

The token units, pool reads, fee formula and event definitions are in the
[protocol facts](../../docs/protocol-facts.md).

## Observed on blocks 26527348–26527847

The 500 blocks ran from 09:58:59 to 11:39:11 UTC on 2026-11-30.
Starting from the reserves at block 26527347, the pool recorded 38
`Sync` events, each followed by a `Swap`. An independent RPC read matched
all 38 reserve updates and all four gross amounts on every swap. The final
logged reserves matched `getReserves()` at block 26527847.

Each row uses the last Binance candle that had closed by the indicated
time. Amounts are in USDC. Profits and give-aways are also shown as shares
of that row's fees. Block percentages use all 500 blocks.

| Price as of | Actual fees | Fee-band profit | Profitable blocks | Actual swaps, before-fee give-away | Pool net |
|---|---:|---:|---:|---:|---:|
| Parent timestamp | 81.41 | 0.50 (0.61%) | 18 (3.60%) | 63.95 (78.55%) | +17.46 |
| Block timestamp | **81.41** | **5.68 (6.98%)** | **27 (5.40%)** | **83.09 (102.07%)** | **-1.68** |
| One second later | 81.41 | 7.60 (9.33%) | 30 (6.00%) | 86.03 (105.67%) | -4.62 |

![Blocks 26527348–26527847. Fee-band profit and the before-fee give-away on actual swaps were 0.61% and 78.55% of fees at the parent timestamp, 6.98% and 102.07% at the block timestamp, and 9.33% and 105.67% one second later.](figures/fee-measures.svg)

Lesson 6's calculation on these 38 swaps reproduced the fees and pool net
in the block-time row. Before display rounding, fees minus pool net were
`81.409465 − (−1.683977) = 83.093442` USDC. The give-away exceeded fees
because the pool's net was negative.

## Reading the result

At block-time prices, the pool lost 1.68 USDC on the 38 recorded swaps in
blocks 26527348–26527847. It gained 622.43 USDC on all 278 swaps in the
preceding 3,000 blocks (26524348–26527347). In that earlier window, the
before-fee give-away was 55.13% of fees under lesson 6's current method.
The previously reported 55.52% omitted the first swap and used the close
of each block's own second.

The hypothetical trade to the band edge showed a positive after-fee
profit at 27 of the 500 openings, including 11 blocks with no pool `Sync`.
At the other 473 openings it yielded no positive profit. The 5.68 USDC
total values each opening separately against observed reserves. A price
gap can persist and enter this sum in successive blocks.

The choice of second matters even with identical reserves. Replaying
blocks 26490414–26499413 with the close of each block's own second gave
903.55 USDC across 508 blocks. At the last completed close before each
timestamp, the same calculation gave 780.19 USDC across
503 blocks. Moving the price forward by one second raised the estimate
from 5.68 to 7.60 USDC in blocks 26527348–26527847. In the preceding
3,000 blocks it lowered the estimate from 111.79 to 110.82 USDC.

Ahlroos and Eloranta report **22.3% of fees** and **6.6% of blocks** for
this V2 USDC/WETH pool over blocks 17162286–18473542 (April–October 2023).
They also compare the previous block's observed pool state with the next
block's Binance price. They use edges of `p / 1.003` and `1.003 × p` and
deduct fees from a continuous price move. Here the trade uses integer
output and leaves the input fee in the reserves. In blocks
26527348–26527847 the corresponding estimates were 6.98% and 5.40%.
[Ahlroos and Eloranta, §§3.1–3.2 and Table 1](https://hackmd.io/@anteroe/BkIbSfwmJx#table-1)

**How many blocks opened outside the band?** At block-time prices, 27 of
the 500 openings (5.40%) were outside the band and gave a positive trade.
Of those, 16 followed an opening inside the band. The other 11 followed
an opening already outside on the same side.

From the parent of the first block through the last block, take the last
close before each timestamp.
For each adjacent pair, set `r = ln(p_new / p_old)`. The realized volatility
`sigma = sqrt(sum(r²) / elapsed_seconds)` was 0.00007658 per square root
of a second. The 500 intervals included 498 of 12 seconds and 2 of
24 seconds. Their mean `dt` was 12.0480 seconds. With log half-width
`gamma = -ln(0.997)`, the model gives a stationary probability of opening
outside the band of `P = 1 / (1 + gamma / (sigma × sqrt(dt / 2)))`
= **5.89%**. The formula assumes a driftless Brownian log price,
Poisson block arrivals and a trade at every profitable opening.
[Milionis, Moallemi and Roughgarden, Theorem 1](https://arxiv.org/pdf/2305.14604#page=13)

## What this lesson cannot tell

The last completed candle gives a historical reference price. The data
do not show when a trader received that price or whether the whole hedge
could fill there. The calculation uses the first integer input to cross
the edge. Other sizes can give different profits. Gas, ordering, the
exchange spread, depth and trading fees were not measured.

Pool net values the swap flows of the whole pool. An individual liquidity
provider's share can change when LP tokens are minted (PF-126). This
lesson did not track LP ownership or measure any provider's return.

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

For the window ending at block 26527847, only the “One second later” row
uses the candle that opened at 11:39:11 UTC on 2026-11-30. The old reader
could have saved an interim price if it fetched that candle before 11:39:12.
The published totals do not record the fetch time, and the original price
pages are unavailable for replay. The effect on that row is unknown.
There are also no response headers to show whether this run encountered
a dated `Retry-After` on a 429. That header can extend the wait before
the reader repeats the same request.

Regenerate the figure with `python3 lessons/12-lvr-by-the-book/figures.py`.
