# Lesson 12: LVR by the book

How much did stale prices cost the Uniswap V2 WETH/USDC pool? Lesson 6
valued each actual swap at the Binance price. This lesson asks how much a
trader could have made at the start of each block by trading the pool back
to the edge of its fee band. This is the after-fee arbitrage measure used in
empirical studies of loss-versus-rebalancing (LVR). Both calculations use
the same blocks and exchange prices. [Lesson 6](../06-pool-vs-exchange/)

## Run it

Run from the repository root with Python 3 and its standard library.

```bash
python3 lessons/12-lvr-by-the-book/lvr.py
```

The default window is pinned to blocks 26490414–26499413, inclusive. The
first run reads the opening reserves through MEV Blocker, fetches headers
and pool logs together from the SQD Ethereum archive, and downloads Binance
ETHUSDC one-second candles. The inputs are cached under the lesson's ignored
`data/` directory. Run the same window from the cache with `--offline`.
[SQD Ethereum archive](https://sqd.dev/chains/ethereum/)

## What it does

1. Read the token order and reserves at the parent of the first block in
   one Multicall3 request (PF-1 to PF-3, PF-22). Work forward one block at
   a time, including blocks in which the pool did nothing.
2. Before applying any of a block's logs, compare the opening reserve price
   with the Binance close for the second of the block timestamp (PF-19).
   With exchange price `p` and fee factor `f = 0.997`, the fee band in
   USDC per WETH runs from `f × p` to `p / f`. Below it, the trader buys
   WETH from the pool. Above it, the trader sells WETH to the pool.
3. Use the rounded swap output from PF-4. Find the smallest integer input
   that moves the reserve price to or just across the nearer edge. Value
   what the trader receives at `p` and subtract the full input. Keep each
   positive result, with the pool fee already paid. Count the block once.
   Milionis, Moallemi and Roughgarden give the fee-band rule in Lemma 2.
   [Arbitrage profits in the presence of fees](https://arxiv.org/pdf/2305.14604#page=10)
4. Apply the block's actual `Sync` events in log order (PF-5). Opposite
   reserve changes count as swaps. All other changes still update the
   reserves for the next comparison. For each actual swap, the pool's net
   at the exchange price is `ΔUSDC + p × ΔWETH`, in whole-token units with
   changes signed from the pool's side. Follow lesson 6's integer rounding
   and fee on the input. Its before-fee give-away is fees minus this net.
5. Repeat both calculations at the actual parent block's timestamp and
   one second after the current timestamp. Only the exchange price changes.
   Each reading values WETH-denominated fees at its own price.

The token units, pool reads, fee formula and event definitions are in the
[protocol facts](../../docs/protocol-facts.md).

## Observed on blocks 26490414–26499413

The 9,000 blocks ran from 2026-11-25 06:30:11 to 2026-11-26 12:36:11
UTC. The pool recorded 901 `Sync` events. Starting from the reserves at
block 26490413 gives 884 swaps and 17 other reserve changes. All 901 logs
matched a separate RPC log read. The last logged reserves matched
`getReserves()` at block 26499413.

Amounts below are in USDC. Beside each profit and give-away is its share of
actual fees. Beside each block count is its share of the 9,000 blocks.

| Binance close | Actual fees | Fee-band profit | Profitable blocks | Actual swaps, before-fee give-away | Pool net |
|---|---:|---:|---:|---:|---:|
| Parent block's second | 4,395.74 | 109.19 (2.48%) | 300 (3.33%) | 2,340.59 (53.25%) | +2,055.15 |
| Block's second | **4,393.90** | **903.55 (20.56%)** | **508 (5.64%)** | **4,092.19 (93.13%)** | **+301.72** |
| One second later | 4,393.82 | 996.62 (22.68%) | 540 (6.00%) | 4,186.47 (95.28%) | +207.35 |

![At the block-time Binance close in blocks 26490414–26499413, after-fee profit from trading to the fee-band edge was 20.56% of actual fees. The before-fee give-away on recorded swaps was 93.13% of fees.](figures/fee-measures.svg)

Lesson 6 used the first `Sync` in the window as its starting reserves.
Replaying that convention drops one swap, leaving 883. Its block-time fee,
give-away and net agree with the full-window row to the cent. In the
parent-price row, 31 of the 9,000 block intervals were 24 seconds long.
Using the actual parent timestamp accounts for those gaps.

## Reading the result

**Why 93% and about 22% can describe this pool.** Lesson 6 asks how the
pool fared on the swaps people actually made. Their signed exchange values
leave the pool ahead by 301.72 USDC after fees in this window. Subtract
that net from the unrounded fee total and the before-fee give-away is
4,092.19 USDC, or 93.13% of fees. This includes both directions and every
swap size, even trades that gave the pool a better price than Binance.

The fee-band calculation asks a different question of the same history.
At 8,492 block openings the edge trade paid nothing. For the remaining
508, taking just enough to reach the edge left 903.55 USDC in total
**after** the swap fee, or 20.56% of actual fees. Of those 508 blocks,
173 had no pool `Sync` at all. A profitable opening and a recorded swap
are two different observations.

Ahlroos and Eloranta report **22.3% of fees** and **6.6% of blocks** for
this V2 USDC/WETH pool over blocks 17162286–18473542 (April–October 2023).
They also compare the previous block's observed pool state with the next
block's Binance price. They use edges of `p / 1.003` and `1.003 × p` and
deduct fees from a continuous price move. Here the trade uses integer
output and leaves the input fee in the reserves. The comparable figures for
this 30.1-hour window are 20.56% and 5.64%. [Ahlroos and Eloranta, §§3.1–3.2 and Table 1](https://hackmd.io/@anteroe/BkIbSfwmJx#table-1)

**How often should the pool cross the band?** From the parent of the first
block through the last block, take the Binance close at each block timestamp.
For each adjacent pair, set `r = ln(p_new / p_old)`. The realized volatility
`sigma = sqrt(sum(r²) / elapsed_seconds)` was 0.00013729 per square root
of a second. The mean block interval `dt` was 12.0413 seconds. With log
half-width `gamma = -ln(0.997)`, the model predicts
`P = 1 / (1 + gamma / (sigma × sqrt(dt / 2)))` = **10.08%**. The observed
share was **5.64%**. The formula assumes a driftless Brownian log price,
Poisson block arrivals and a trade at every profitable opening. In this
window the spacings were 12 or 24 seconds, and the observed pool could
remain untouched. [Milionis, Moallemi and Roughgarden, Theorem 1](https://arxiv.org/pdf/2305.14604#page=13)

## What this lesson cannot tell

A profitable opening shows what a trader could take at the reference price.
A gap can survive and be counted again next block. The estimate assumes the
whole hedge fills at the candle price. Gas, transaction ordering, the
exchange spread, depth and trading fees could all affect the proceeds. The
logs do not identify who hedged on Binance or when they decided to trade.

The comparison covers one pool and one window. Fritsch and Canidio also
compare after-fee arbitrage with historical fees. They carry a simulated
arbitrage-only position forward and read the **open** of each block's
one-second candle. Here the next block starts from the pool's observed
reserves, and the **close** matches lesson 6. [Fritsch and Canidio, §3.1](https://arxiv.org/html/2404.05803v2#S3.SS1)

## Offline checks

```bash
python3 -m unittest discover -s lessons/12-lvr-by-the-book -v
python3 lessons/12-lvr-by-the-book/lvr.py --offline
```

The tests use synthetic inputs. The second command replays the pinned
observation after its inputs have been cached.

Regenerate the figure with `python3 lessons/12-lvr-by-the-book/figures.py`.
