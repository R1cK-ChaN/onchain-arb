# Lesson 2: the gap over time, and who closes it

Lesson 1 looked at one block. This lesson follows the USDC price of WETH on
Uniswap V2 and SushiSwap through a window of blocks. How far apart are the
prices at block end? When does a round trip have a positive gross profit?
Which transaction changes the reserves again and ends it?

## Run it

```bash
python3 lessons/02-gap-over-time/replay.py
python3 lessons/02-gap-over-time/replay.py --to-block 26527761
```

The first command ends at the latest finalized block. The second reproduces
the window below. The script caches pinned results under `data/rpc/`.
For fresh reads it checks the reply ID and retries HTTP and JSON-RPC rate
limits. On HTTP 429 it honors `Retry-After` in seconds or as a date.
On 2026-11-30, free PublicNode served the logs,
headers and receipts for this window. Free dRPC served the parent block's
reserves. These are the default endpoints.
Set `RPC_URL` to use another endpoint for all reads, or `STATE_RPC_URL` to
override just the parent state. An uncached run needs endpoints that still
serve the chosen blocks.

## What it does

1. Reads reserves for the two pairs in PF-103 at the parent of the first
   block in one Multicall3 request (PF-3, PF-22). Fetches both pools' `Sync`
   events together and applies them in block and log order (PF-5). A write
   counts as a change if either reserve differs from its previous value in
   that pool.
2. Measures the SushiSwap price relative to Uniswap V2. Each block end
   counts once, including blocks without a log. The percentiles use the
   absolute gap. The fee-band test uses the exact signed ratio (PF-133).
3. After each change, tries a USDC → WETH → USDC round trip in the cheaper
   direction. It rounds down at each swap (PF-4). The curve without rounding
   bounds the profit from above, so the search can stop once larger or
   smaller inputs cannot beat the best integer profit found.
4. An **excursion** lasts while that profit is positive before gas. The
   replay records the widest gap. At the profit peak it records the signed
   gap, block number, transaction index and log index. A peak inherited from the
   parent is marked at window entry. An excursion can still be open at the end.
5. Checks the block hashes on the opening and closing receipts and their
   fee headers against the corresponding Sync logs. It adds execution fees
   and any blob fees (PF-6), then converts the total to USDC at the Uniswap V2
   reserves just after the event. For the hypothetical trade it prices
   200,000 units of execution gas at the peak block's base fee and the
   peak's reserves. When a log marks the peak, the replay also checks its
   block hash against the peak header. Change the assumed gas use with `--gas-units`.

[Protocol facts and sources](../../docs/protocol-facts.md)

## Observed on blocks 26518762..26527761 (30.1 hours)

The parent was block 26518761. The first and last block timestamps were
108,300 seconds apart.

| Measurement | Result |
|---|---|
| Reserve changes | 849 Uniswap V2 + 174 SushiSwap = 1,023 |
| Distinct transactions with a reserve change | 976, including 12 that changed both pools |
| Absolute price gap at block end | Median 2.5 bps, 90th percentile 11.2, 99th 39.9, maximum 80.8 |
| Block ends outside the signed fee band | 3 of 9,000 (0.03%) |
| Blocks ending outside, with signed gap | 26521182 (−80.8 bps), 26526963 (+61.9 bps), 26526978 (+73.3 bps) |

![Across blocks 26518762–26527761, 3 of 9,000 block ends (0.03%) were outside the fee band. The median absolute gap was 2.5 bps and the maximum was 80.8 bps.](figures/block-end-gaps.svg)

Each row is one excursion. In all six, the opening log also marked the profit
peak. The transaction and log indices are positions within the named block.
The last column prices 200,000 units of execution gas at the peak.

| Opening block / tx / log | Closing block / tx | Gap at peak (bps) | Peak gross profit (USDC) | Assumed base-fee cost (USDC) |
|---|---|---:|---:|---:|
| 26519687 / 165 / 258 | 26519687 / 167 | +124.7 | 1.084872 | 0.012541 |
| 26520278 / 10 / 169 | 26520278 / 41 | +166.3 | 2.881130 | 0.037827 |
| 26521182 / 149 / 179 | 26521183 / 2 | −80.8 | 0.117575 | 0.016951 |
| 26521185 / 0 / 78 | 26521185 / 1 | −96.8 | 0.370305 | 0.019026 |
| 26526963 / 2 / 14 | 26526964 / 288 | +193.7 | 4.620496 | 0.068939 |
| 26526978 / 1 / 84 | 26526979 / 231 | +96.1 | 0.337501 | 0.065844 |

The six hypothetical peaks sum to 9.411879 USDC before gas. The largest
used 699.107512 USDC at block 26526963, transaction 2, log 14. The gap there
was +193.7 bps. By the end of that block it was +61.9 bps.

## Reading the result

- Three excursions closed in their opening block. Two had the same sender
  at both ends. At 26521185 the transactions were adjacent. At 26519687 one
  transaction came between them. At 26520278, with different senders, 30
  came between them. These counts describe the order the block included.
  States between logs of a single transaction offer no separate transaction
  slot (PF-134).
- Each of the six closing transactions changed one tracked pool. Across the
  whole window, 12 transactions changed both. All 12 opening and closing
  receipts were type 2 and carried no blob fee. Each receipt gives the gas
  fee for the whole transaction. The sender's target price is unknown.
- In the earlier window, 26490264..26499263, the 90th percentile was
  14.0 bps across all 9,000 block ends. The original count began at the
  first SushiSwap log. It missed 249 block ends and gave 14.4 bps, even
  though Uniswap V2 had already emitted 12 logs. We checked the older
  window using saved logs and a fresh read of its parent reserves.
  PublicNode returned HTTP 403 for the older logs and dRPC limited each
  log request to 100 blocks.
- Both windows had six excursions. In the earlier window one block ended
  outside the fee band and five excursions closed in their opening block.
  In the new window three reached the next block. The largest gross profit
  rose from 0.457614 to 4.620496 USDC.

## What this lesson cannot tell

These two windows describe two pools. The replay does not establish what
generally keeps their prices close or which senders could have obtained a
particular position. It does not execute the hypothetical trades, measure
their gas use or observe private builder payments (PF-6).

For blocks 26518762..26527761, the saved tables and figure omit the raw
RPC replies and retry history. They cannot show whether the logs, receipts
and fee headers had matching block hashes, whether a reply carried another
request's ID, or whether the endpoint rate-limited a read. The block-end
gap figure uses only the parent reserves and Sync logs.

## Offline checks

Regenerate the figure with `python3 lessons/02-gap-over-time/figures.py`.

```bash
python3 -m unittest discover -s lessons/02-gap-over-time
```
