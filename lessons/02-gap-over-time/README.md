# Lesson 2: the gap over time, and who closes it

Lesson 1 looked at one block. This lesson follows the USDC price of WETH on
Uniswap V2 and SushiSwap through a window of blocks. How far apart are the
prices at block end? When does a round trip have a positive gross profit?
Which transaction changes the reserves again and ends it?

## Run it

```bash
python3 lessons/02-gap-over-time/replay.py
python3 lessons/02-gap-over-time/replay.py --to-block 26527410
```

The first command ends at the latest finalized block. The second reproduces
the window below. The script caches pinned reads under `data/rpc/` and
backs off on HTTP 429. On 2026-11-30, free PublicNode served the logs,
headers and receipts for this window. It returned HTTP 403 for the parent
block's reserves, which free dRPC served. These are the default endpoints.
Set `RPC_URL` to use another endpoint for all reads, or `STATE_RPC_URL` to
override just the parent state. An uncached run needs endpoints that still
serve the chosen blocks.

## What it does

1. Reads both pairs' reserves at the parent of the first block in one
   Multicall3 request (PF-3, PF-22). Fetches both pools' `Sync` events
   together, then applies them in block and log order (PF-5).
2. Measures the SushiSwap price relative to Uniswap V2. Each block end
   counts once, including blocks without a log. The percentiles use the
   absolute gap. The fee-band test uses the exact signed ratio (PF-133).
3. After each change, tries a USDC → WETH → USDC round trip in the cheaper
   direction. It rounds down at each swap (PF-4). The curve without rounding
   bounds the profit from above, so the search can stop once larger or
   smaller inputs cannot beat the best integer profit found.
4. An **excursion** lasts while that profit is positive before gas. The
   replay records the widest gap separately from the most profitable state.
   It marks a stretch already open at the start or still open at the end.
5. Reads the opening and closing receipts (PF-6). Each fee is converted to
   USDC at the Uniswap V2 reserves just after the corresponding event. For
   the hypothetical trade it uses the profit peak's reserves and block base
   fee. Gas use is an assumption (`--gas-units`, default 200,000).

[Protocol facts and sources](../../docs/protocol-facts.md)

## Observed on blocks 26518411..26527410 (30.1 hours)

The parent was block 26518410. The first and last block timestamps were
108,288 seconds apart.

| Measurement | Result |
|---|---|
| Reserve changes | 828 Uniswap V2 + 161 SushiSwap = 989 |
| Distinct transactions with a reserve change | 943, including 11 that changed both pools |
| Absolute price gap at block end | Median 2.6 bps, 90th percentile 11.1, 99th 39.9, maximum 80.8 |
| Block ends outside the signed fee band | 3 of 9,000 (0.03%) |
| Blocks ending outside, with signed gap | 26521182 (−80.8 bps), 26526963 (+61.9 bps), 26526978 (+73.3 bps) |

![Across blocks 26518411–26527410, 3 of 9,000 block ends (0.03%) were outside the fee band. The median absolute gap was 2.6 bps and the maximum was 80.8 bps.](figures/block-end-gaps.svg)

Each row is one excursion. The indices identify included transactions
within the named blocks. The last column prices 200,000 gas at the profit peak.

| Opening block / tx index | Closing block / tx index | Peak gross profit (USDC) | Assumed base-fee cost (USDC) |
|---|---|---:|---:|
| 26519687 / 165 | 26519687 / 167 | 1.084872 | 0.012541 |
| 26520278 / 10 | 26520278 / 41 | 2.881130 | 0.037827 |
| 26521182 / 149 | 26521183 / 2 | 0.117575 | 0.016951 |
| 26521185 / 0 | 26521185 / 1 | 0.370305 | 0.019026 |
| 26526963 / 2 | 26526964 / 288 | 4.620496 | 0.068939 |
| 26526978 / 1 | 26526979 / 231 | 0.337501 | 0.065844 |

The six hypothetical peaks sum to 9.411879 USDC before gas. The largest
used 699.107512 USDC at block 26526963, transaction 2. The gap there
was +193.7 bps. By the end of that block it was +61.9 bps.

## Reading the result

- Three excursions closed in their opening block. Two had the same sender
  at both ends. At 26521185 the transactions were adjacent. At 26519687 one
  transaction came between them. At 26520278, with different senders, 30
  came between them. These counts describe the order the block included.
  States between logs of a single transaction offer no separate transaction
  slot (PF-134).
- Each of the six closing transactions changed one tracked pool. Across the
  whole window, 11 transactions changed both. The receipts show which pool
  moved and the fee the transaction paid. They do not identify a target price.
- The earlier window, 26490264..26499263, also had six excursions. Replaying
  all 9,000 block ends there gives a 90th percentile of 14.0 bps. The earlier
  14.4 bps omitted the first 249 block ends. Only one block ended outside
  the band in that window, and five excursions closed in their opening
  block. In the new window three reached the next block, and the largest
  gross profit rose from 0.457614 to 4.620496 USDC.

## What this lesson cannot tell

These two windows describe two pools. The replay does not establish what
generally keeps their prices close or which senders could have obtained a
particular position. It does not execute the hypothetical trades, measure
their gas use or observe private builder payments (PF-6).

## Offline checks

Regenerate the figure with `python3 lessons/02-gap-over-time/figures.py`.

```bash
python3 -m unittest discover -s lessons/02-gap-over-time
```
