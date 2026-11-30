# Lesson 6: the pool against the exchange

What were the Uniswap V2 WETH/USDC pool's swaps worth at the Binance
ETHUSDC price? A pool that sells 1 WETH for 2,000 USDC when the exchange
price is 1,990 USDC comes out 10 USDC ahead of that benchmark. This
difference is the pool's *markout*. It includes the pool's trading fee.

## Run it

Run this command from the repository root to reproduce the window below.

```bash
python3 lessons/06-pool-vs-exchange/markout.py --blocks 513 --to-block 26527841
```

Without arguments, the script samples 9,000 blocks and leaves 30 blocks at
the end for the later prices to become available. It reads public Ethereum
logs and Binance price history. It saves both under the lesson's ignored
`data/` directory. A repeat of the pinned command uses the cache. A first
run needs an endpoint that still serves the window.

## What it does

1. Reads the pair's `Swap` and `Sync` logs across the same block range
   (PF-5, PF-125, PF-149). Each `Swap` gives the pool's signed token
   flows, including the first swap in the window. Each `Sync` gives one
   post-update reserve price, including updates without a swap. The script
   rejects repeated log indices within a block. It checks that the log just
   before each `Swap` is a `Sync` from the same transaction (PF-150). If a log
   omits its timestamp, the script checks the block hash before using a
   timestamp from a header.
2. For each block timestamp, takes the latest Binance one-second candle
   that has closed by that instant (PF-19, PF-84). For example, at 12:00:00
   UTC it can use the close at 11:59:59.999 UTC. If a candle is missing,
   the script uses an earlier close only if it is at most 60 seconds old.
   A close at 11:58:59.999 UTC is already 60.001 seconds old and is excluded.
   Repeated candles and rows with invalid one-second intervals stop the run.
3. Values each swap in micro-USDC. It adds the net USDC received to the net
   WETH received times the reference price, rounding down to a whole
   micro-USDC. It groups positive, negative and zero results separately.
   Volume is the sum of the absolute net USDC flows.
4. Revalues the same swaps at four offsets from their block timestamps.
   For each offset it also squares each swap's change in markout, sums the
   squares, then takes the integer square root. The calculation omits
   correlations between swaps, including those that share a price move in
   the same block. This scale gives no significance threshold.

The contract and exchange fields are documented in [Protocol facts](../../docs/protocol-facts.md).

## Observed on blocks 26527329..26527841

Across these 513 blocks, each of the 42 swaps had a preceding reserve
snapshot in the same transaction. All 42 snapshots were paired. The first
and last were at 09:55:23 and 11:34:47 UTC on 2026-11-30, 1 h 39 min 24 s
apart. All 84 logs carried their own timestamp. Every reference price came
from a candle that closed 1 ms before the requested time.

| Pool price against Binance after each of the 42 snapshots | Distance |
|---|---:|
| Median (upper middle snapshot) | 27.4 bps |
| 90th percentile | 30.9 bps |
| 99th percentile | 31.7 bps |

| Binance price time | Pool markout (USDC) | Change from block time (USDC) | Root sum of squared changes (USDC) |
|---|---:|---:|---:|
| 12 s before | +17.762005 | +19.629617 | 10.06 |
| Block timestamp | -1.867612 | 0 | 0 |
| 12 s after | -1.396660 | +0.470952 | 2.19 |
| 1 min after | +3.723746 | +5.591358 | 2.37 |
| 5 min after | -3.027220 | -1.159608 | 8.44 |

![For the 42 swaps in blocks 26527329–26527841, the pool was ahead only at the prices 12 s before and 1 min after block time. The five totals ranged from -3.03 to +17.76 USDC.](figures/price-read-time.svg)

| At block time | Swaps | Volume (USDC) | Share of volume | Pool markout (USDC) |
|---|---:|---:|---:|---:|
| Loss | 16 (38.1%) | 17,774.359761 | 58.6% | -4.736595 |
| Gain | 24 (57.1%) | 12,541.431823 | 41.4% | +2.868983 |
| Break-even at micro-USDC precision | 2 (4.8%) | 0.000032 | <0.1% | 0 |
| Total | 42 | 30,315.791616 | 100% | -1.867612 |

For each swap, we value both gross inputs together at the block-time price,
apply the fee rate (PF-4) and round down to a whole micro-USDC. Those fees
sum to 90.946950 USDC. Rounding once on the total would give 90.946964 USDC,
14 micro-USDC more. Adding the reported fees to the markout before fees
of -92.814562 USDC gives -1.867612 USDC. That is -0.0011 bps of estimated
pool value. Twice the USDC reserve at the last snapshot rounds to 16,577,302 USDC.

## Reading the result

The median price gap after a reserve update was near the pool's 30 bps swap
fee (PF-4). Even the largest gap in these 42 snapshots was only 31.7 bps.
At block time the pool gained on more swaps than it lost on. The losing
swaps were larger on average, at 1,110.90 USDC versus 522.56 USDC, and
their losses outweighed the gains.

Only the prices 12 s before and 1 min after block time put the pool ahead
in this window. An earlier replay of blocks 26526129..26527328
gave positive totals at all five times,
including +606.596713 USDC at block time. Both windows had timestamps in
every log and closes just 1 ms before every reference time. The change
in sign comes from measuring different swaps and prices.

The earlier report for blocks 26490414..26499413 showed a loss at +12 s.
It omitted the first reserve change and could read a close after the
valuation instant. We have not revalued that window with the corrected method.

## What this lesson cannot tell

- For blocks 26527329..26527841 the saved report records 42 paired swaps
  and a close 1 ms before every price read. Only the summary and figure
  were available for this audit. They cannot establish unique log indices,
  individual Sync/Swap pairs, or unique, well-formed candle rows. The
  script now checks response IDs on download. No request IDs or HTTP retry
  headers were available for this window. A JSON-RPC rate-limit error
  would have stopped the old run. An HTTP retry delay only changes when
  the pinned data is retrieved.
- The candles give a benchmark on one exchange. We did not check order-book
  depth, exchange fees, gas or payments for transaction position. A trader's
  realized profit and the time of their decision are unknown.
- The markout measures the whole pool. We did not check `feeTo`, LP token
  dilution (PF-126), or the return from holding ETH. The amount attributable
  to passive liquidity providers is unknown.
- The results cover one pool and one window. The logs give trade sizes and
  directions. They do not identify which traders were informed.

## Offline checks

```bash
python3 -m unittest discover -s lessons/06-pool-vs-exchange
```

Regenerate the figure with `python3 lessons/06-pool-vs-exchange/figures.py`.
