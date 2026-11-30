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
python3 lessons/18-fee-band-by-category/fee_band.py --replay run.jsonl
```

The first command aims for 102 events, reads the books every 30 seconds and
makes its last read at least 30 minutes after the first round finishes.
`--events`, `--interval` and `--duration` change those settings (times are
in seconds). A bare filename goes in this lesson's ignored `data/` directory.
With no arguments the script picks a timestamped filename.
The observation below used `--events 102 --interval 60 --duration 600`.

Replay reads only the file. The first JSON line fixes the event list, YES
tokens, fee classes, eligibility for the ask comparison and discovery times.
Each subsequent line is a poll with the best levels, book hashes, book
timestamps and local read times. Each finished poll is saved immediately.

## What it does

1. Read pages of open events from Gamma in descending order of 24-hour
   volume. Keep negative-risk events with at least two tradable outcomes
   and one known target fee rate across those outcomes. Take turns picking
   from the three classes. If a class runs short within the search limit,
   use the remaining slots in the others. Hold that roster fixed for the run.
2. Fetch the YES books in batches. Keep every leg of an event in the same
   response. Select the highest bid and lowest ask by price, along with
   the size at each price. A returned book with an empty bid contributes
   zero proceeds. If the response omits a book, skip that event for that read.
3. Price one set at the best levels. On bids the gap in pUSD is the sum of
   bids minus 1. On asks it is 1 minus the sum of asks. Use the ask side
   only if every outcome that can still win is tradable, the event cannot
   gain outcomes and each leg has an ask. This is the completeness test
   from lesson 8.
4. Apply PF-16 to one share on each quoted leg. Following lesson 8, truncate
   each leg's fee to the fee step before adding. The comparison values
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

From 10:04:16.857 to 10:14:23.856 UTC, 11 polls each returned 1,449 of
1,450 YES books across 102 events. We could price 1,111 of 1,122 bid
observations. Of the 69 complete events, 60 had an ask on every leg at least
once. We could price 653 of their 759 possible ask observations.

Gamma returned 15 discovery pages from 10:03:15.684 to 10:03:46.442 UTC.
Among 1,492 distinct events, 18 eligible events were fee-free. We took all
18 and 42 in each paid class. At 10:14:33.389–10:14:39.328 UTC, Gamma
confirmed the group, rate, tradable tokens and completeness for 101 of the
102 events. “PGL Major Singapore 2026: Winner” now had 21 tradable outcomes.
The dropped outcome was the same one whose book was missing in every poll.
The tables use the roster fixed at discovery.

| Rate | Side | Priced / eligible reads | Defined ratios | Ratio p10 / median / p90 / max | Near edge | Positive gap | Gap > fee |
|---:|---|---:|---:|---|---:|---:|---:|
| 0 | Bid | 198 / 198 | 0 | — | — | 0 | 0 |
| 0 | Ask | 154 / 165 | 0 | — | — | 0 | 0 |
| 0.01 | Bid | 462 / 462 | 413 | −100.00 / −15.17 / −1.90 / −0.27 | 0 | 0 | 0 |
| 0.01 | Ask | 246 / 330 | 246 | −275.00 / −12.73 / −1.68 / 1.22 | 7 | 18 | 18 |
| 0.05 | Bid | 451 / 462 | 407 | −16.31 / −1.86 / −0.15 / 0.35 | 0 | 11 | 0 |
| 0.05 | Ask | 253 / 264 | 253 | −32.22 / −7.49 / −0.13 / 0.65 | 0 | 5 | 0 |

![From 10:04 to 10:14 UTC on 2026-11-30, the 90th percentile gap-to-fee ratio was negative on both sides in both paid classes. The 18 crossings were all asks in the 0.01 class. The maximum ratio was 1.22.](figures/gap-to-fee.svg)

In this window, fee-free bids had a median gap of −0.021 pUSD per set and
a maximum of −0.001. Fee-free asks had a median of −0.040 and a maximum
of −0.003. Some paid-class bid reads also had zero fees under the one-set
model. They count in the gap and crossing columns.

The next table splits each paid class by the number of tradable outcomes.
Each cell gives the median and p90 ratio, with the number of defined ratios
in parentheses. Replay also prints each exact outcome count.

| Outcomes | 0.01 bid | 0.01 ask | 0.05 bid | 0.05 ask |
|---|---:|---:|---:|---:|
| 2–4 | −73.91 / −11.85 (22) | −3.43 / −3.43 (11) | −1.89 / −0.33 (187) | −1.57 / 0.00 (154) |
| 5–9 | −6.48 / −1.25 (99) | −5.61 / 1.22 (88) | −7.69 / −0.15 (77) | −0.26 / −0.07 (33) |
| 10–19 | −34.78 / −1.90 (204) | −18.06 / −8.63 (114) | −2.30 / −0.59 (22) | — (0) |
| 20+ | −26.47 / −1.56 (88) | −19.40 / −1.79 (33) | −0.99 / −0.03 (121) | −32.22 / −30.54 (66) |

Two events crossed on asks in this window.

- **Bank of England decision in December?** All 11 reads had a gap of
  0.004 pUSD and a modeled fee of 0.00328 USDC per set. The ratio was
  50/41, above 1.2. From the first crossing at 10:04:19.136 UTC to the
  last at 10:14:22.657 UTC was 603.521 seconds. Quoted depth ranged from
  138.50 to 183.00 sets, with a median of 138.50.
- **Fed Decision in January?** In the first 7 reads the gap was 0.006 pUSD
  and the fee was 0.00535 USDC per set. The ratio was 120/107, so all 7
  reads counted as both near-edge and strict crossings. They spanned
  363.482 seconds, from 10:04:19.136 to 10:10:22.618 UTC, each with 5.92
  sets displayed. In the last 4 reads the gap was −0.004 pUSD.

At least one book version changed between each pair of adjacent crossing
reads for each event. At discovery, Gamma listed a 5-share minimum on
all 5 legs of both events. At the crossing prices, applying the same
per-leg floor to 5 sets gave fees of 0.01656 USDC for the Bank and
0.02688 USDC for the Fed. Both quotes still crossed at that size.

The local recording is `data/audit-fix-20261130.jsonl`. Its SHA-256 is
`946d8705215b4bf73e3e1dec0697c64e4f816689692b09e9e0c6fd0183740850`.

## Reading the result

In the 10:04–10:14 UTC window, none of the 820 defined bid ratios reached
0.8. There were 11 bid sums above 1 pUSD. Fees absorbed the gap every time.
All four outcome-count ranges in the table had negative median bid ratios
in both paid classes. For exactly 22 outcomes there were 22 priced bid
reads, all with zero fees, so there was no median ratio.

The earlier 09:09–09:39 UTC window on the same date shows why the grouping
matters. The audit replay found 183 priced bid reads for exactly 22
outcomes. All 61 defined ratios were positive, with a median of 500/1409
(about +0.355), even though the broader ranges had negative bid medians.
That recording kept only the selected levels. The original reply order
cannot be recovered from it.

The earlier replay found a crossing only for the Bank. Both events crossed
in the new window. During the 7 Fed crossings, its gross discount was
larger, yet the modeled surplus per set was smaller than the Bank's
(0.00065 versus 0.00072 pUSD). The events had the same fee rate. Their
individual leg prices gave them different total fees.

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

## Offline checks

Regenerate the figure with `python3 lessons/18-fee-band-by-category/figures.py`.

```bash
python3 -m unittest discover -s lessons/18-fee-band-by-category
python3 lessons/18-fee-band-by-category/fee_band.py --replay lessons/18-fee-band-by-category/fixtures/handmade.jsonl
```

The fixture contains invented books. It includes a gap exactly equal to the
fee, a fee-free crossing, a missing book and an ask with less than one set
of depth.
