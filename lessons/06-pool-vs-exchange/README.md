# Lesson 6: the pool against the exchange

What were the Uniswap V2 WETH/USDC pool's swaps worth at Binance ETHUSDC
prices? Across 9,000 finalized Ethereum blocks (26519000..26527999), the pool
came out **668.921735 USDC ahead** on 835 swaps at block time. That difference
between what the pool received and what it gave up at the exchange price is
its *markout*. It includes the trading fee. The total stayed positive at all
five times we read the exchange price.

## Run it

Run this command from the repository root.

```bash
python3 lessons/06-pool-vs-exchange/markout.py --blocks 9000 --to-block 26527999
```

For these 9,000 blocks, the first run reads three 3,000-block log pages from
MEV Blocker's archive and checks them against 90 pages of 100 blocks from dRPC.
`RPC_URL` and `CHECK_RPC_URL` can select two other independent public providers.
The script also downloads Binance's one-second ETHUSDC candles in pages.
All three reads back off on HTTP 429.

The script saves each HTTP response body as received under the lesson's
ignored `data/` directory. Each provider and request has its own directory.
Its `request.json` records the URL, RPC method and parameters or candle
query, and each attempt's UTC time, HTTP status and `Retry-After`.
Each `attempt-*.body` has a SHA-256 in that record. Rerun the pinned
command to resume. It reuses completed pages and keeps replies from failed
attempts. Use `--offline` to require the recorded evidence for every read.

Without arguments, the script selects 9,000 blocks ending 30 blocks behind
the latest block so that the later prices have time to arrive.

## What it does

1. Reads the pair's `Swap` and `Sync` logs from both providers across the same
   blocks (PF-5, PF-125, PF-149). After sorting by block and log index, the
   two streams must match in every log's position, block and transaction
   hashes, topics and data. Timestamps must agree when both logs supply them.
   Each `Swap` gives the pool's signed token flows,
   including the first swap in the window. Each `Sync` gives the reserves
   after an update, including updates without a swap. If either reserve is
   zero, the pool has no comparable price and the report stops. The script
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

## Observed on blocks 26519000..26527999

Each of the 835 swaps had a preceding `Sync` in the same transaction.
Another 16 reserve updates had no swap, giving 851 snapshots for the price
comparison. The first snapshot was at 2026-11-29 06:05:23 UTC and the last
at 2026-11-30 12:08:47 UTC, 30 h 3 min 24 s apart. For every snapshot and
every swap valuation, the Binance candle closed 1 ms before the requested time.

| Pool price against Binance after each of the 851 snapshots | Absolute distance |
|---|---:|
| Median | 24.8 bps |
| 90th percentile | 30.9 bps |
| 99th percentile | 53.8 bps |

| Binance price time | Pool markout (USDC) | Change from block time (USDC) | Root sum of squared changes (USDC) |
|---|---:|---:|---:|
| 12 s before | +2,745.809497 | +2,076.887762 | 591.19 |
| Block timestamp | +668.921735 | 0 | 0 |
| 12 s after | +514.108908 | -154.812827 | 236.61 |
| 1 min after | +640.065136 | -28.856599 | 292.79 |
| 5 min after | +1,255.016021 | +586.094286 | 475.13 |

![For the 835 swaps in blocks 26519000–26527999, the pool came out ahead at all five price times. Its total was lowest 12 s after block time and highest 12 s before.](figures/price-read-time.svg)

| At block time | Swaps | Volume (USDC) | Share of volume | Pool markout (USDC) |
|---|---:|---:|---:|---:|
| Loss | 246 (29.5%) | 905,747.186262 | 65.9% | -1,578.864426 |
| Gain | 563 (67.4%) | 468,034.496305 | 34.1% | +2,247.786161 |
| Break-even at micro-USDC precision | 26 (3.1%) | 0.003517 | <0.1% | 0 |
| Total | 835 | 1,373,781.686084 | 100% | +668.921735 |

For each swap, we value both gross inputs together at the block-time price,
apply the fee rate (PF-4) and round down to a whole micro-USDC. The fees sum
to 4,126.597863 USDC. Rounding down once on the total would give
4,126.598238 USDC, 375 micro-USDC more. Adding the per-swap fees to the
pre-fee markout of -3,457.676128 USDC gives +668.921735 USDC. That is
+0.4054 bps of estimated pool value. Twice the USDC reserve at the last
snapshot rounds to 16,500,706 USDC.

## Reading the result

In these 9,000 blocks, the median price gap after a reserve update was below
the pool's 30 bps swap fee (PF-4). The 246 losing swaps accounted for 65.9%
of USDC volume, yet their combined losses were smaller than the gains on
563 swaps. Fees covered the value the pool gave up at the block-time price.
Reading the price 12 s later gave the lowest of the five totals. The pool
was still ahead by 514.108908 USDC.

Two shorter windows show how much the choice of swaps matters. Both fall
inside the 9,000 blocks above. We replayed them from the same logs and
candles. In blocks 26526129..26527328 (1,200 blocks, 104 swaps), all five
totals were positive, including +606.596713 USDC at block time. In blocks
26527329..26527841 (513 blocks, 42 swaps), the block-time total was
-1.867612 USDC. Only the prices 12 s before and 1 min after put the pool
ahead. The full window supports the all-positive reading of the 1,200-block
sample, while the 513-block result shows how the sign can reverse within it.

The original 9,000-block report for blocks 26490414..26499413 recorded a
loss at +12 s. It inferred flows from reserve changes, omitting the first
change, and could use a candle that closed after the valuation time. We have
not revalued those blocks with the repaired method. [Repair history](../../docs/corrections.md)

## What this lesson cannot tell

- The 835 swaps come from one pool over about 30 hours. They do not show
  how often other pools or other dates would finish ahead. The logs give
  sizes and directions. They do not identify which traders were informed.
- Binance candles give a benchmark on one exchange. We did not check
  order-book depth, exchange fees, gas or payments for transaction position.
  A trader's realized profit and the time of their decision are unknown.
- The markout measures the whole pool. We did not check `feeTo`, LP token
  dilution (PF-126), or the return from holding ETH. The amount attributable
  to passive liquidity providers is unknown.

## Offline checks

On 2026-12-01 UTC, we started with an empty `data/` and read blocks
26519000..26527999 from MEV Blocker and dRPC. Both returned the same 851
`Sync` and 835 `Swap` logs, including timestamps. No header lookup was
needed. Both reserves were positive in all 851 snapshots. Binance returned
108,577 consecutive one-second candles in 109 pages. All 202 requests returned HTTP 200 on the first attempt. We saved
every body and request record. The tables, fees, times, both shorter
windows and the SVG reproduced the published values. Replaying the saved
responses offline produced the same report byte for byte. A log omitted
by both providers would escape this check.

From the repository root, replay the full report with the evidence from
**Run it**. A missing response stops the replay.

```bash
python3 lessons/06-pool-vs-exchange/markout.py --blocks 9000 --to-block 26527999 --offline
```

This check uses the same cached pages to show the snapshot times in UTC,
verify the candle times, compute the fee rounded once and print the two
shorter windows in the table's price-time order.

```bash
(cd lessons/06-pool-vs-exchange && python3 - <<'PYTHON'
from datetime import datetime, timezone
import os
import markout as m

rpc = m.Rpc(os.environ.get("RPC_URL", m.DEFAULT_RPC_URL), offline=True)
syncs, swaps = m.fetch_events(rpc, 26519000, 26527999, 3000)
start, end = (datetime.fromtimestamp(s["timestamp"], timezone.utc) for s in (syncs[0], syncs[-1]))
print("First and last Sync (UTC)", start, end, "elapsed", end - start)
first_price = min(syncs[0]["timestamp"], swaps[0]["timestamp"] - 12) - 60
last_price = max(syncs[-1]["timestamp"], swaps[-1]["timestamp"] + 300)
prices = m.fetch_prices(first_price, last_price, offline=True)
assert all(s["timestamp"] in prices for s in syncs)
assert all(s["timestamp"] + offset in prices for s in swaps for offset, _ in m.OFFSETS)

inputs = sum(s["usdc_in"] * m.WETH_UNIT + s["weth_in"] * prices[s["timestamp"]] for s in swaps)
print("Fees rounded once (USDC)", m.usdc(inputs * m.FEE_NUM // (m.WETH_UNIT * m.FEE_DEN), 6))
for first, last in ((26526129, 26527328), (26527329, 26527841)):
    subset = [s for s in swaps if first <= s["block"] <= last]
    print(first, last, len(subset), "swaps")
    for offset, label in m.OFFSETS:
        total = sum(m.pool_result(s, prices[s["timestamp"] + offset]) for s in subset)
        print(label, m.usdc(total, 6), "USDC")
PYTHON
)
```

The unit tests also check that regenerating the figure reproduces the
published SVG byte for byte.

```bash
python3 -m unittest discover -s lessons/06-pool-vs-exchange
```

Regenerate the figure with `python3 lessons/06-pool-vs-exchange/figures.py`.
