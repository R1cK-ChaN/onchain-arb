# Lesson 18: do outcome prices sit at the edge of their fee band?

Lesson 8 saw best YES bids add up to more than the cost of a set. The fees
on the sale used up the difference. Lesson 6 saw a pool trade near the edge
of its fee band. Here we ask where a whole event's order books sit relative
to their own fees. We measure both the distance to the edge and the size
quoted there.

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
   response. A returned book with an empty bid contributes zero proceeds.
   If the response omits a book, skip that event for that read.
3. Price one set at the best levels. On bids the gap in pUSD is the sum of
   bids minus 1. On asks it is 1 minus the sum of asks. Use the ask side
   only if every outcome that can still win is tradable, the event cannot
   gain outcomes and each leg has an ask. This is the completeness test
   from lesson 8.
4. Apply PF-16 to one share on each quoted leg. Following lesson 8, truncate
   each leg's fee to the fee step before adding. Amounts are integers in
   millionths. Divide the signed gap by the summed fee as an exact fraction.
   A ratio of 1 is break-even. Count a crossing only when the gap strictly
   exceeds the fee. When the fee is zero, report the gap in pUSD and count
   crossings directly.
5. Group event reads by fee class, by the exact number of tradable outcomes
   at discovery, and by both fee class and outcome-count range. Count
   repeated observations and use nearest-rank quantiles. “Near the edge”
   here means a ratio from 0.8 through 1.2. Displayed depth in sets is the
   smallest best-level size among the legs used in the comparison.
6. Time a run of crossings for the same event and side from its first
   qualifying read to its last. A single observation has a span of zero.
   Break a run on an ineligible read, a skipped poll or a delay longer than
   1.5 polling intervals. Count separately the adjacent crossing reads with
   matching hashes and book timestamps on every leg.

The market data, fees, conversion and event listing are described in
[PF-14 through PF-18](../../docs/protocol-facts.md#pf-14).

## Observed on 2026-11-30

From 09:09:17.173 to 09:39:26.958 UTC, 61 polls returned all 1,450 YES
books across 102 events. That gave 6,222 bid observations. Of the 68
complete events, 61 had an ask on every leg at least once. We could price
3,706 of their 4,148 possible ask observations.

Discovery read 15 pages from 09:08:19 to 09:09:17 UTC. Among the 1,498
distinct listed events, only 18 eligible events were fee-free. We took all
18 and 42 in each paid class. A second Gamma read at 09:39:35–09:39:44 UTC
confirmed the group, fee rate, tradable tokens and completeness of all 102.
The tables below cover the full book window above.

| Rate | Side | Priced / eligible reads | Defined ratios | Ratio p10 / median / p90 / max | Near edge | Positive gap | Gap > fee |
|---:|---|---:|---:|---|---:|---:|---:|
| 0 | Bid | 1,098 / 1,098 | 0 | — | — | 0 | 0 |
| 0 | Ask | 854 / 915 | 0 | — | — | 0 | 0 |
| 0.01 | Bid | 2,562 / 2,562 | 2,302 | −100.00 / −16.48 / −1.85 / 0.56 | 0 | 2 | 0 |
| 0.01 | Ask | 1,510 / 1,830 | 1,421 | −275.00 / −11.87 / −1.57 / 1.22 | 61 | 123 | 61 |
| 0.05 | Bid | 2,562 / 2,562 | 2,318 | −17.07 / −1.86 / −0.15 / 0.99 | 7 | 143 | 0 |
| 0.05 | Ask | 1,342 / 1,403 | 1,342 | −31.50 / −12.38 / −0.25 / 0.36 | 0 | 2 | 0 |

![From 09:09 to 09:39 UTC on 2026-11-30, the 90th percentile gap-to-fee ratio was negative on both sides in both paid fee classes. Only asks in the 0.01 class crossed the fee, reaching 1.22 times the fee. All 61 crossings came from one event.](figures/gap-to-fee.svg)

For fee-free bids the median gap was −0.024 pUSD per set and the maximum
was zero. One bid sum reached parity. For fee-free asks the median gap was
−0.075 and the maximum was −0.003 pUSD per set. Even in the paid classes
some states had zero total one-set fees after empty sides and per-leg
rounding were accounted for. They count in the crossing totals.

The next table splits each paid class by the number of tradable outcomes.
Each cell gives the median and p90 ratio, with the number of defined ratios
in parentheses. Replay also prints each exact outcome count.

| Outcomes | 0.01 bid | 0.01 ask | 0.05 bid | 0.05 ask |
|---|---:|---:|---:|---:|
| 2–4 | −40.74 / −11.85 (122) | −3.43 / −3.23 (61) | −2.80 / −0.33 (1,037) | −1.57 / 0.00 (793) |
| 5–9 | −8.31 / −0.89 (549) | −6.31 / 1.22 (488) | −7.69 / −0.15 (427) | −1.14 / −0.18 (183) |
| 10–19 | −46.95 / −1.35 (1,143) | −31.37 / −4.88 (689) | −0.59 / 0.32 (122) | — (0) |
| 20+ | −14.81 / −1.85 (488) | −19.84 / −1.57 (183) | −1.04 / 0.35 (732) | −31.19 / −30.41 (366) |

**One event crossed.** For “Bank of England decision in December?” the five
best asks summed to 0.996 pUSD in all 61 reads. One set had a gap of 0.004,
a fee of 0.00328 and a quoted surplus of 0.00072 pUSD at resolution. The
first and last crossing reads were at 09:09:20.834 and 09:39:25.138 UTC,
a span of 1,804.304 seconds. Displayed depth ranged from 88.50 to 138.16
sets, with a median of 138.16. In every one of the 60 adjacent pairs,
at least one leg's book version changed. The observations establish a
repeated quote at that margin. They do not establish a continuous fill window.

The local recording is `data/sample-20261130.jsonl`. Its SHA-256 is
`b223f8895394e816eb003285112e38e61669b70f6dcd4d048f7f2fe0b672a9c9`.

## Reading the result

The bid sums rarely sat near the fee boundary in this window. Only 7 of
4,620 defined bid ratios fell between 0.8 and 1.2. All seven came from
one event. Although 145 bid sums exceeded 1 pUSD, every one of those
gaps fit inside its own fees. Even the p90 bid ratio was negative in
both paid classes. Splitting by outcome count still leaves every group's
median bid ratio below zero.

On the ask side, compare two events in the 0.01 class. In all 61 reads
“Fed Decision in January?” had the larger gross discount, 0.005 pUSD
per set. Its fees were 0.00536. The Bank of England event had a smaller
discount and lower fees, enough to cross. The prices of the individual
legs determine the width of the band even within the same fee class.

## What this lesson cannot tell

The API returns individual book versions. A batch reduces the time between
legs. It supplies neither an atomic event snapshot nor evidence that all
legs could fill together. Between polls the gap could open and close again.
Runs touching the first or last read can extend beyond the window.

Depth measures the quoted size at those prices. Fees are computed for one
set. A sale can leave unbid shares in hand, valued at zero here. A purchase
requires holding the set until resolution. This run did not test fills,
conversion costs, settlement rounding or the time value of that wait.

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
