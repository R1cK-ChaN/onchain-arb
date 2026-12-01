# Lesson 18: do outcome prices sit at the edge of their fee band?

Lesson 8 saw best YES bids add up to more than the cost of a set. The fees
on the sale used up the difference. Lesson 6 saw a pool trade near the edge
of its fee band. Here we ask where a whole event's order books sit relative
to their own fees. We count how often the gap comes close to the fee.
When the gap exceeds the fee, we also report the size quoted at those prices.

## Run it

From the repository root, with Python 3 and its standard library:

```bash
python3 lessons/18-fee-band-by-category/fee_band.py --record run.jsonl
python3 lessons/18-fee-band-by-category/roster_check.py run.jsonl
python3 lessons/18-fee-band-by-category/fee_band.py --offline run.jsonl
```

The first command aims for 102 events. After the first poll finishes, it
schedules a poll every 30 seconds for 30 minutes. It skips missed polls.
If the duration ends between scheduled polls, the earlier poll is the last
one. `--events`, `--interval` and `--duration` change those settings
(times are in seconds). A bare filename goes in this lesson's ignored
`data/` directory.
With no arguments the script picks a timestamped filename.
The observation below used `--events 102 --interval 30 --duration 120`.

Each recording has a sibling directory, such as `data/run.jsonl.evidence/`.
It holds the original Gamma and CLOB reply bodies, compressed without changing
their contents. Each request has a provider, method, query or body, UTC time,
attempt number, HTTP status, any Retry-After value and a response digest.
The run journal keeps the local poll times. Use `--resume run.jsonl` after
an interruption. The collector keeps finished polls and skips elapsed slots.
The roster check reads the selected events from Gamma again after the last poll.

`--offline` rebuilds the roster and best levels from the saved replies.
`--replay` also accepts older, processed JSONL files. The first JSON line
fixes the event list, YES tokens, fee classes, eligibility for the ask
comparison and discovery times.
Each subsequent line is a poll with the best levels, book hashes, book
timestamps and local read times. Each finished poll is saved immediately.

## What it does

1. Read pages of open events from Gamma in descending order of 24-hour
   volume. Keep negative-risk events with at least two tradable outcomes
   and one known target fee rate across those outcomes. Each tradable
   outcome must have distinct YES and NO identifiers for its market version
   (PF-14). Drop an event if a YES identifier repeats, including spellings
   that differ only by leading zeros. For enabled fees, require a schedule
   with numeric exponent 1 and a rate exact in millionths. Take turns picking
   distinct events from the three classes. If a class runs short within the
   search limit, use the remaining slots in the others. Hold that roster
   fixed for the run.
2. Fetch the YES books in batches. Keep every leg of an event in the same
   response. Ignore zero-size levels, then take the highest bid and lowest
   ask with their quoted sizes. A book with no bid left contributes zero
   proceeds. If any book is missing or lacks a nonblank state hash, skip
   that event for that read. Replay reports a recording with a blank hash
   as invalid.
3. Price one set at the best levels. On bids the gap in pUSD is the sum of
   bids minus 1. On asks it is 1 minus the sum of asks. Use the ask side
   only if every outcome that can still win is tradable, the event cannot
   gain outcomes and each leg has an ask. This is the completeness test
   from lesson 8.
4. Apply PF-16 to one share on each quoted leg. The model rounds each leg's
   fee down to a multiple of 0.00001 USDC before adding. The comparison values
   1 USDC of fees at 1 pUSD and uses integer millionths for both. Divide
   the signed gap by the summed fee as an exact fraction.
   A ratio of 1 is break-even. Count a crossing only when the gap strictly
   exceeds the fee. When the fee is zero, report the gap in pUSD and count
   crossings directly.
5. Group event reads by fee class, by the exact number of tradable outcomes
   at discovery, and by both fee class and outcome-count range. Count
   repeated observations and use nearest-rank quantiles. “Near the edge”
   here means a ratio from 0.8 through 1.2. Report depth only for strict
   crossings. It is the smallest best-level size among the quoted legs,
   measured in sets.
6. Time a run of crossings for the same event and side from its first
   qualifying read to its last. A single observation has a span of zero.
   Break a run on an ineligible read, a skipped poll or a delay longer than
   1.5 polling intervals. Count separately the adjacent crossing reads with
   matching hashes and book timestamps on every leg.

The order books, fees, set construction and event listing are described in
[PF-14](../../docs/protocol-facts.md#pf-14), [PF-16](../../docs/protocol-facts.md#pf-16),
[PF-17](../../docs/protocol-facts.md#pf-17) and [PF-18](../../docs/protocol-facts.md#pf-18).

## Observed on 2026-11-30

From 11:51:14.883 to 11:53:26.346 UTC, all 5 polls returned all 1,510 YES
books for the 102 events. All 510 bid observations could be priced. Of the
68 complete events, 59 had an ask on every leg in every poll. That gave
295 priced ask observations out of 340 eligible.

Gamma returned 15 discovery pages from 11:50:36.617 to 11:51:14.481 UTC.
They listed 1,497 distinct events. Of those, 17 qualified at rate 0, 337 at
0.01 and 349 at 0.05. We took all 17 fee-free events, 43 at 0.01 and 42 at
0.05. Running the old and corrected selection rules on these same pages
gave the same roster in the same order.

| Rate | Side | Priced / eligible reads | Defined ratios | Ratio p10 / median / p90 / max | Near edge | Positive gap | Gap > fee |
|---:|---|---:|---:|---|---:|---:|---:|
| 0 | Bid | 85 / 85 | 0 | — | — | 0 | 0 |
| 0 | Ask | 70 / 70 | 0 | — | — | 0 | 0 |
| 0.01 | Bid | 215 / 215 | 185 | −100.00 / −12.58 / −1.25 / 0.88 | 4 | 4 | 0 |
| 0.01 | Ask | 115 / 155 | 115 | −89.29 / −15.41 / −2.17 / 1.22 | 0 | 6 | 5 |
| 0.05 | Bid | 210 / 210 | 200 | −15.79 / −2.02 / −0.07 / 0.63 | 0 | 15 | 0 |
| 0.05 | Ask | 110 / 115 | 110 | −29.85 / −2.05 / −0.32 / 2.92 | 0 | 5 | 5 |

![From 11:51 to 11:53 UTC on 2026-11-30, all four paid-class p90 ratios were negative. The maximum ask ratios were 1.22 at rate 0.01 and 2.92 at rate 0.05. Both bid maxima were below break-even.](figures/gap-to-fee.svg)

In this window, fee-free bids had a median gap of −0.020 pUSD per set and
a maximum of −0.004. Fee-free asks had a median of −0.049 and a maximum
of −0.008. In the paid classes, 40 bid reads had zero modeled fees for one
set. They count in the gap and crossing columns.

The next table splits each paid class by the number of tradable outcomes.
Each cell gives the median and p90 ratio, with the number of defined ratios
in parentheses. Replay also prints each exact outcome count.

| Outcomes | 0.01 bid | 0.01 ask | 0.05 bid | 0.05 ask |
|---|---:|---:|---:|---:|
| 2–4 | −72.73 / −11.85 (10) | −2.17 / −2.17 (5) | −2.25 / −0.31 (85) | −0.93 / −0.31 (70) |
| 5–9 | −8.31 / −0.44 (45) | −9.33 / 1.22 (40) | −4.01 / 0.42 (40) | −1.73 / −0.86 (20) |
| 10–19 | −16.67 / −0.67 (90) | −20.51 / −3.95 (55) | −12.90 / −1.21 (10) | — (0) |
| 20+ | −26.83 / −1.97 (40) | −22.25 / −2.24 (15) | −0.99 / 0.21 (65) | −30.99 / −29.74 (20) |

Two events crossed on asks in all 5 polls. In each event at least one book
version changed between every pair of adjacent reads.

- **Bank of England decision in December?** The gap was 0.004 pUSD and
  the modeled fee was 0.00328 USDC per set in all 5 reads. The ratio was
  50/41. The first and last crossings were 127.434 seconds apart. Depth
  ranged from 33.50 to 83.50 sets, with a median of 83.50.
- **FC Dunav Ruse vs. PFC CSKA Sofia** had a gap of 0.005 pUSD against a
  fee of 0.00171 USDC in 3 reads, a ratio of 500/171. The other 2 had a
  gap of 0.004 and a fee of 0.00176, a ratio of 25/11. The first and last
  crossings were 127.416 seconds apart. Depth ranged from 8.25 to 9.90
  sets, with a median of 9.90.

At discovery, Gamma listed a 5-share minimum on every leg of both events.
Recalculating each leg's fee for 5 sets left a modeled surplus of 0.00344
pUSD on the Bank and 0.01115 to 0.01640 pUSD on the match. Each quoted
depth covered that size.

The local book recording is `data/audit2-short-20261130.jsonl`. Its SHA-256
is `e666fd40d68976cd31d7009b7b7f41262eda55f289a3ba3cdf45358cd92f6948`.
The group IDs and order minima come from separate Gamma replies saved in
`data/audit2-short-20261130-gamma/`. Between 11:53:37.169 and
11:53:45.697 UTC, Gamma returned the same group, tradable YES tokens,
rates, completeness and order minima for all 102 events as at discovery.

## Reading the result

In the 11:51–11:53 UTC window, 19 bid sums exceeded 1 pUSD. The modeled
fees absorbed the gap in every case. Of the 385 defined bid ratios, 4
reached 0.8. All 4 came from **Elon Musk # tweets November 28 - November 30,
2026?** Its gap of 0.002 pUSD covered 50/57 of the 0.00228 USDC fee.
Of the 225 defined ask ratios, 10 exceeded break-even. All 10 were above
1.2, outside the near-edge interval.

Grouping by outcome count changes what the p90 shows. The Bank accounted
for 5 of the 40 defined ask ratios in the 5–9 outcome group at rate 0.01.
That group's p90 was 1.22. Across all 115 defined ask ratios at the same
rate, the p90 was −2.17.

The match had the larger ask ratio despite its higher fee rate. On the
first read its three asks were 0.011, 0.980 and 0.004 pUSD. At those
prices the total one-set fee was 0.00171 USDC at rate 0.05, compared with
0.00328 USDC on the Bank's five legs at rate 0.01.

The earlier 10:04–10:14 UTC window on the same date reported 18 ask
crossings, all at rate 0.01, and no bids near the edge. In this window
both paid classes had ask crossings and one event's bids approached the
edge. The two windows sampled different times and rosters. On 2026-12-01
UTC the earlier run's terminal output confirmed 11 Bank and 7 Fed ask
crossings at 0.01 and no near-edge bids among 820 defined ratios.

## What this lesson cannot tell

The API returns individual book versions. A batch reduces the time between
legs. It supplies neither an atomic event snapshot nor evidence that all
legs could fill together. Between polls the gap could open and close again.
Runs touching the first or last read can extend beyond the window.

The model prices one set. A sale can leave unbid shares in hand, valued at
zero here. A buyer who holds a complete set to resolution receives the
modeled 1 pUSD payout. The buyer can also sell shares earlier at available
bids. The proceeds then depend on bid prices, sizes and sale fees. This run
did not test fills, conversion costs, settlement rounding or the cost of
waiting for resolution.

Eligibility and rates come from the pinned discovery pages. The cohort
favours higher-volume events within each available fee class. It cannot
establish that a fee change would move the same event's prices.

On 2026-12-01 UTC we found the original terminal output for both November 30
windows. The two book recordings and their Gamma pages were missing. We
matched both tables and the figure labels to the later output. It also
preserved the first asks on each leg of the two crossing events, enough to
recalculate their first one-set and five-set results. The logged per-poll
depths and times gave the published medians and spans. The original digest
appears in the log. The recording itself was unavailable to hash.

The saved Gamma check output also gives 1,497 distinct events and
17/337/349 qualifying events by rate. Both selectors matched the ordered
roster, and the follow-up matched all 102 events. Repeating those checks
from the original fields would need the missing Gamma pages. Neither
historical window's book versions, depth or best prices can be queried
again from the book endpoint (PF-14).
A nonempty list in place of an enabled market's fee schedule would have
stopped discovery when the collector read it. Selecting a zero-size level
as the best bid or ask would
have stopped a poll. Discovery and all five polls finished. No bid gap
exceeded its fee, which rules out a counted two-leg basket with both bids
at 0.60 pUSD. The published tables do not show fee exponent types, token
IDs or book hashes. They cannot establish whether a boolean exponent,
a repeated YES position or a whitespace-only hash affected other reads.

## Offline checks

Regenerate the figure with `python3 lessons/18-fee-band-by-category/figures.py`.

```bash
python3 -m unittest discover -s lessons/18-fee-band-by-category
python3 lessons/18-fee-band-by-category/fee_band.py --replay lessons/18-fee-band-by-category/fixtures/handmade.jsonl
```

The fixture contains invented books. It includes a gap exactly equal to the
fee, a fee-free crossing, a missing book and an ask with less than one set
of depth.

With the evidence installed under this lesson's `data/`, run this from the
repository root:

```bash
sh lessons/18-fee-band-by-category/data/replay.sh
```

To inspect the component reports, run:

```bash
L=lessons/18-fee-band-by-category
for run in short long; do
    python3 "$L/fee_band.py" --offline "$run-20261201.jsonl"
    python3 "$L/roster_check.py" "$run-20261201.jsonl" --offline
done
python3 "$L/historical.py" --offline
```

The script rebuilds both December 1 JSONL files and reports from raw replies,
rechecks each roster and the historical metadata, and compares the results
byte for byte with the online files. It also checks the published numbers
against the November 30 terminal excerpts. The individual comparisons and
source line numbers are in `data/published/comparison.md`. The live
rechecks used Polymarket's public Gamma, CLOB and Data API services.

On 2026-12-01 UTC we matched five named events to Gamma by title and date.
The Bank still had five legs at 0.01, the match three at 0.05, and the Fed
five at 0.01. Each leg still had a five-share minimum. PGL event 1314910
had 18 tradable outcomes at the reread, down from 22 at discovery and 21
at the end of the earlier window. The other events on the original rosters
could not be identified. We saved all 61 condition records and checked the
available [resolution fields](../../docs/protocol-facts.md#pf-95).
The Data API marked 24 resolved and supplied no payout vector or block
for those 24. Gamma showed 115–139 as the winning tweet count.

For the identifiable events in each November 30 window, we also retrieved
the YES chart histories. Counting each YES token once per timestamp gave
310 prices in the 10:04 window and 57 in the 11:51 window. A chart point
does not contain both best prices, quote sizes or a book hash.
[Chart fields (PF-94)](../../docs/protocol-facts.md#pf-94).

**Separate samples on 2026-12-01 UTC.** Each run started with empty
evidence, selected 102 events (16/43/43 at rates 0/0.01/0.05) and received
all 1,974 YES books in every poll. The two windows overlap. After each run,
Gamma returned matching groups, tradable YES tokens, rates, completeness
and order minima for all 102 events.

| Book window (UTC) | Interval / duration | Polls | Priced bids / asks | Bid / ask crossings |
|---|---:|---:|---:|---:|
| 10:43:06.059–10:45:14.938 | 30 s / 120 s | 5 | 510 / 320 | 1 / 0 |
| 10:43:26.282–10:53:35.077 | 60 s / 600 s | 11 | 1,122 / 704 | 0 / 7 |

The short sample's single crossing was a fee-free bid. The long sample had
six ask crossings at 0.01 and one at 0.05. The two runs used 40 and 64
public requests, including their roster checks. The historical fields, chart
series and API schema used another 15. All 119 returned HTTP 200 on the
first attempt. Offline replay reproduced the seven online outputs byte for
byte: two recordings, two fee-band reports, two roster checks and one
historical report.
