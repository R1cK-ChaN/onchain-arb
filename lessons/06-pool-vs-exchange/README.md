# Lesson 6: the pool against the exchange

What were the Uniswap V2 WETH/USDC pool's swaps worth at the Binance
ETHUSDC price? A pool that sells 1 WETH for 2,000 USDC when the exchange
price is 1,990 USDC comes out 10 USDC ahead of that benchmark. This
difference is the pool's *markout*. It includes the pool's trading fee.

## Run it

Run this command from the repository root to reproduce the window below.

```bash
python3 lessons/06-pool-vs-exchange/markout.py --blocks 1200 --to-block 26527328
```

Without arguments, the script samples 9,000 blocks and leaves 30 blocks at
the end for the later prices to become available. It reads public Ethereum
logs and Binance price history. It saves both under the lesson's ignored
`data/` directory. A repeat of the pinned command uses the cache. A first
run needs an endpoint that still serves the window.

## What it does

1. Reads the pair's `Swap` and `Sync` logs across the same block range
   (PF-2, PF-3, PF-5, PF-125). Each `Swap` gives the pool's signed token
   flows, including the first swap in the window. Each `Sync` gives one
   post-update reserve price, including updates without a swap.
2. For each block timestamp, takes the latest Binance one-second candle
   that has closed by that instant (PF-19). For example, at 12:00:00 UTC it
   can use the close at 11:59:59.999 UTC. If a candle is missing, the script
   looks back up to 60 seconds for a price.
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

## Observed on blocks 26526129..26527328

Across these 1,200 blocks there were 104 swaps and 106 reserve snapshots.
Two snapshots had no corresponding swap. The first and last snapshots were
at 06:01:11 and 09:53:11 UTC on 2026-11-30, 3 h 52 min apart.

| Pool price against Binance after each of the 106 snapshots | Distance |
|---|---:|
| Median (upper middle snapshot) | 27.2 bps |
| 90th percentile | 36.3 bps |
| 99th percentile | 65.4 bps |

| Binance price time | Pool markout (USDC) | Change from block time (USDC) | Root sum of squared changes (USDC) |
|---|---:|---:|---:|
| 12 s before | +615.421368 | +8.824655 | 7.38 |
| Block timestamp | +606.596713 | 0 | 0 |
| 12 s after | +605.112841 | -1.483872 | 8.79 |
| 1 min after | +630.871068 | +24.274355 | 28.19 |
| 5 min after | +646.663648 | +40.066935 | 115.61 |

![For the 104 swaps in blocks 26526129–26527328, the pool markout was positive at all five price times, from +605.11 to +646.66 USDC.](figures/price-read-time.svg)

| At block time | Swaps | Volume (USDC) | Share of volume | Pool markout (USDC) |
|---|---:|---:|---:|---:|
| Loss | 34 (32.7%) | 102,980.518248 | 44.0% | -437.533434 |
| Gain | 68 (65.4%) | 131,118.807713 | 56.0% | +1,044.130147 |
| Break-even at micro-USDC precision | 2 (1.9%) | 0.000032 | <0.1% | 0 |
| Total | 104 | 234,099.325993 | 100% | +606.596713 |

At block-time prices, the fees paid in USDC and WETH were worth
705.397450 USDC in total (PF-4). The
markout before fees was -98.800737 USDC. Together they give +606.596713 USDC,
or +0.37 bps of the estimated pool value. The estimate doubles the USDC
reserve at the last snapshot and rounds to 16,541,965 USDC.

## Reading the result

The median price gap after a reserve update was near the pool's 30 bps swap
fee. The 99th percentile was more than twice that fee. The losing swaps
were larger on average than the gaining swaps in this window, 3,028.84
versus 1,928.22 USDC.

Moving the reference 12 s later cut the pool markout by 1.483872 USDC.
Moving it 5 min later added 40.066935 USDC. All five totals stayed
positive. The earlier report for blocks 26490414..26499413 showed a loss
at +12 s. That report omitted the first reserve change and could read a
close after the valuation instant. We measured a different window here.
The old window has not been revalued with the corrected method.

## What this lesson cannot tell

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
