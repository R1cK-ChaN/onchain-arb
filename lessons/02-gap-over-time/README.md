# Lesson 2: the gap over time, and who closes it

Lesson 1 looked at one block. This lesson follows the USDC price of WETH on
Uniswap V2 and SushiSwap through a window of blocks. How far apart are the
prices at block end? When does a round trip have a positive gross profit?
Which transaction changes the reserves again and ends it?

## Run it

```bash
python3 lessons/02-gap-over-time/replay.py
RPC_URL=https://rpc.mevblocker.io/archive STATE_RPC_URL=https://eth.drpc.org \
  CHECK_RPC_URL=https://eth.drpc.org python3 lessons/02-gap-over-time/replay.py --to-block 26527761
```

The first command ends at the latest finalized block. It uses PublicNode for
logs, headers and receipts, and dRPC for the parent reserves and the second
log read. The second command selects the published window and the endpoints
used for the rerun. `RPC_URL` selects the primary provider and also supplies
the parent state unless `STATE_RPC_URL` overrides it. `CHECK_RPC_URL` selects
the second log provider on a different host. Its pages cover at most 100 blocks.

Under `data/rpc/`, each provider and request has its own directory.
`request.json` identifies the request and records each attempt, its HTTP
status and any `Retry-After` value. Numbered `.body` files retain the exact
response bytes. The script checks reply IDs and backs off on HTTP and JSON-RPC
rate limits. It honors `Retry-After` in seconds or as a date. Repeating the
command after an interruption reuses completed pinned requests.

## What it does

1. Reads reserves for the two pairs in PF-103 at the parent of the first
   block in one Multicall3 request (PF-3, PF-22). Reads both pools' `Sync`
   events together from each provider (PF-5). It sorts both lists by block
   and log index and stops if any event differs. A write omitted by both
   providers escapes this check. A write counts as a change if either
   reserve differs from its previous value in that pool.
2. Measures the SushiSwap price relative to Uniswap V2. Each block end
   counts once, including blocks without a log. A zero reserve in either
   pool at entry or after any write stops the replay. The percentiles use the
   absolute gap. The fee-band test uses the exact signed ratio (PF-133).
3. After each change, tries a USDC → WETH → USDC round trip in the cheaper
   direction. It rounds down at each swap (PF-4). The curve without rounding
   bounds the profit from above, so the search can stop once larger or
   smaller inputs cannot beat the best integer profit found.
4. An **excursion** lasts while that profit is positive before gas. The
   replay records the widest gap. At the profit peak it records the signed
   gap, block number, transaction index and log index. If an excursion was
   already open at entry, its opening log and opening reserves are unknown.
   A peak at entry uses the parent reserves. An excursion can still be open at the end.
5. Checks each opening and closing receipt's transaction hash against its
   `Sync` log before using the sender or fee. It also checks the block hashes
   on the receipt and fee header against the log. It adds execution fees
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

- Three excursions closed in their opening block. For two of them, the
  returned receipts listed the same sender at both ends. At 26521185 the
  transactions were adjacent. At 26519687 one transaction came between
  them. At 26520278 there were 30 intervening transactions, and the receipts
  listed different senders. These counts describe the order the block included.
  States between logs of a single transaction offer no separate transaction
  slot (PF-134).
- Each of the six closing transactions changed one tracked pool. Across the
  whole window, 12 transactions changed both. All 12 receipts returned for
  openings and closings reported type 2 and no blob fee. Each receipt gives the gas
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

The original run used PublicNode alone for logs on 2026-11-30.
On 2026-12-01 UTC we replayed all 9,000 blocks from 26518762 to 26527761.
PublicNode returned HTTP 403 for the first log page. MEV Blocker and dRPC
returned the same 1,023 ordered `Sync` events. Both pools had positive
reserves at entry and after every recorded write. A write missing from both
providers would escape this comparison.

We saved both sets of log pages, the parent reserve reply, 12 opening and
closing receipts, 11 block headers and the request histories. One header
request timed out and succeeded on resumption. Every reply ID matched and
neither HTTP nor JSON-RPC reported a rate limit. All 12 receipts named the
requested transaction. Their block hashes and the fee headers matched the
logs, as did all six peak headers. The rerun reproduced every published value
for this window. Offline replay reproduced the report and the published SVG
byte for byte.

## Offline checks

With the saved replies, run from the repository root. Use the same endpoints
and page size as the online run. The offline commands use only local files.

```bash
L=lessons/02-gap-over-time
export RPC_URL=https://rpc.mevblocker.io/archive STATE_RPC_URL=https://eth.drpc.org CHECK_RPC_URL=https://eth.drpc.org
python3 "$L/replay.py" --to-block 26527761 --offline
python3 "$L/figures.py" --offline --output "$L/data/block-end-gaps.svg"
cmp "$L/data/block-end-gaps.svg" "$L/figures/block-end-gaps.svg"
```

On a fresh checkout, `python3 lessons/02-gap-over-time/figures.py` draws the
published values built into the figure script. The unit tests use small fixtures.

```bash
python3 -m unittest discover -s lessons/02-gap-over-time
```
