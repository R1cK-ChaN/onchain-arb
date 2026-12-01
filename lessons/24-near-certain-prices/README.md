# Lesson 24: buying a near-certain Polymarket outcome

What happened after an outcome first reached 0.95, 0.97 or 0.99 pUSD
shortly before a binary market was scheduled to end? The model buys at
the first observed price at or above each threshold. In the November 24,
2026 sample, 299 of 306 positions at the 0.95 threshold paid out. Seven
paid zero. The mean return after estimated fees was 0.142% and the median
was 2.536%.

## Run it

Run these commands from the repository root with Python 3.11 or later.

```bash
python3 lessons/24-near-certain-prices/near_certain.py --record my-16-22
python3 lessons/24-near-certain-prices/near_certain.py --offline my-16-22
```

`--record` saves the exact HTTP response bodies under `data/NAME/raw/`.
Each request has a journal with its host, method, query or JSON body, UTC
times, attempt numbers, status and `Retry-After`. Run the same command to
resume, or choose a new name for an independent recording. `--offline`
checks the saved bodies and repeats the calculation. The earlier
`--replay` spelling also works. Use `--window 17-23` with a separate name
for the comparison window in “Reading the result”.

## What it does

1. Take closed binary Gamma markets scheduled to end on 2026-11-24 between
   16:00 UTC inclusive and 22:00 UTC exclusive. Read every page. Keep one row
   per condition with two distinct token IDs and two distinct, nonblank
   outcome labels. Sort by the SHA-256 of the condition ID and take the
   first 800, before looking at winners or prices. PF-93 documents the
   Gamma `/markets/keyset` list and its clocks.
   PF-14 gives the token IDs in outcome order.
2. Look for a confirmed payout between 2026-11-24 00:00 UTC inclusive and
   2026-11-30 00:00 UTC exclusive. Match the condition's two payouts to
   Gamma's terminal outcome prices in token order. When the resolution API
   lacks the v1 payout block, look up the condition's Polygon payout event.
   The batched log filters cover blocks 97847000 through 98197000, which
   bracket the UTC window. The settlement block time ends the holding period
   (PF-95, PF-96).
3. Read both token histories at one-minute fidelity. Start six hours before
   the scheduled end, or at order opening if later. When the start falls
   between whole seconds, the next second is the first eligible one.
   Stop **before** the earliest of the scheduled end, recorded close and
   settlement. Exclude the entire cutoff second. Require a point on each
   side in this window. For each threshold independently, take the earliest
   observed price at or above it on either side. An already-high
   first observation counts. Pay the observed price, including any overshoot.
   An exact time tie goes to Gamma's first outcome. Each market contributes
   at most one position per threshold (PF-94).
4. Model a single taker buy of 100 shares. In millionths of pUSD, cash paid
   is `100 × observed price + entry fee`. Cash returned is `100 × payout`.
   Estimate the fee using that market's schedule as read on 2026-11-30.
   Count one USDC of fees as one pUSD in the model. Round down once on the
   whole order. The historical rate at entry and the exchange's rounding
   direction above the minimum were not verified (PF-16). The mean and
   median give each position equal weight. A zero payout is a lost
   favourite. A fractional payout is counted separately as a split.

Net return per position is `(cash returned − cash paid) / cash paid`.
The simple annual rate is `365 × total net profit / sum(cash paid × days
held)`. It measures profit per unit of capital-time. The holding time runs
from the price observation until settlement, including any wait after the
market ends. The calculations use integers and exact fractions. Holding
times are rounded to the nearest thousandth of an hour for display. Exact
ties go to the even last digit.

[Protocol facts and sources](../../docs/protocol-facts.md)

## Observed

For markets scheduled to end on 2026-11-24 between 16:00 and 22:00 UTC,
the recorder saved 250 responses on 2026-11-30 from 11:59:01 to 12:03:53 UTC.
Gamma listed 9,244 eligible conditions. Of the 800 sampled, 753 had a
confirmed payout and in-window prices on both sides. Settlement blocks
came from the Data API for 642 markets and from Polygon logs for 111.
Of the 47 exclusions,
27 settled outside the resolution window and 20 had no matching payout log
in the scanned blocks. The earliest included settlement was block 97877963
at 12:13:34 UTC on November 24. The latest was block 97924222 at 07:30:02
UTC on November 25.

The 753 covered markets had 472,116 distinct token/time observations in
their entry windows. Within a token, the median gap was 60 seconds and the
longest was 153 seconds. The November 30 fee schedules gave a rate of
0.01 for 114 markets and 0.05 for 639. All returns below include the
estimated charge under those schedules.

| Threshold | Positions | Favourite paid zero | Splits | Mean net return | Median net return | Hours locked, mean / median / max | Simple annual rate |
|---|---:|---:|---:|---:|---:|---:|---:|
| 0.95 | 306 | 7 (2.288%) | 0 | 0.142% | 2.536% | 6.389 / 8.190 / 11.876 | 206.903% |
| 0.97 | 227 | 2 (0.881%) | 0 | 0.696% | 1.508% | 5.458 / 7.439 / 10.649 | 1,113.465% |
| 0.99 | 123 | 0 (0%) | 0 | 0.556% | 0.497% | 3.471 / 2.006 / 10.314 | 1,401.036% |

![In the November 24, 2026 sample, 7 of 306 positions at the 0.95 threshold paid zero. Their group had a mean net return of 0.142% and a median of 2.536%. All 123 positions at 0.99 paid out.](figures/returns-by-threshold.svg)

Of the 753 covered markets, Gamma flagged 13 as disputed. All 13 concerned
the same Rangers–Aberdeen match. The Data API marked all 13
`was_disputed=false`. A positive flag from either source counts as disputed.
The other 740 had no dispute flag (PF-95).

| Threshold | Dispute flag | Positions | Paid zero | Mean / median net return | Median hours locked | Simple annual rate |
|---|---|---:|---:|---:|---:|---:|
| 0.95 | No flag | 301 | 6 (1.993%) | 0.454% / 2.536% | 8.189 | 636.099% |
| 0.95 | Disputed | 5 | 1 (20%) | −18.623% / 0.477% | 9.959 | −16,117.206% |
| 0.97 | No flag | 224 | 2 (0.893%) | 0.695% / 1.508% | 6.380 | 1,123.723% |
| 0.97 | Disputed | 3 | 0 | 0.803% / 0.477% | 9.959 | 702.414% |
| 0.99 | No flag | 121 | 0 | 0.559% / 0.497% | 2.006 | 1,455.374% |
| 0.99 | Disputed | 2 | 0 | 0.334% / 0.334% | 9.959 | 293.498% |

Selected entries from the three lowest net returns at each threshold in
the same window, per 100 shares. The five-minute ETH market supplies
the largest cash loss at both 0.95 and 0.97.

| Threshold | Market and side bought | Entry → payout | Net pUSD | Hours locked | Settlement block |
|---|---|---:|---:|---:|---:|
| 0.95 and 0.97 | 7291455, five-minute ETH move, Up | 0.985 → 0 | −98.51477 | 0.019 | 97896435 |
| 0.95 | 5866034, Rangers 3–2 Aberdeen, No | 0.962 → 0 | −96.38278 | 9.959 | 97906132 |
| 0.97 | 7311332, ETH above 1,680, Yes | 0.970 → 0 | −97.02910 | 1.756 | 97887485 |
| 0.99 | 7030542, CZ to publish 160–179 posts, No | 0.9995 → 1 | +0.04951 | 8.047 | 97894342 |

## Reading the result

At 0.99, 108 of 123 first qualifying prices were **above** the threshold.
All 123 paid out. Together they returned 12,300 pUSD on a purchase cost of
12,230.05000 pUSD plus 2.05831 pUSD in estimated fees. The net gain was
67.89169 pUSD. One additional 100-share position bought at exactly 0.99
and paying zero would lose at least 99 pUSD, more than the whole gain.

The November 24 window from 17:00 to 23:00 UTC had four zero payouts
in 304 positions at 0.95 and a mean return of 1.113%. In the 16:00–22:00
window, seven of 306 paid zero and the mean was 0.142%. When holding-time
rounding was revised, replaying the 17:00–23:00 responses gave identical
positions. Only the displayed holding time for market 7290731 changed.
Its 7,299 seconds are exactly 2.0275 hours, displayed as 2.028.

The threshold groups overlap. For example, the ETH Up position in the
table entered at 0.985 and counted at both 0.95 and 0.97. Adding the
rows would count the same losing purchase twice.

The annual rates scale a few hours of exposure to a year. Positions can
tie up cash at the same time. At 0.95 the median holding time was 8.190
hours, although all entries came in the last six hours before scheduled end.

## What this lesson cannot tell

- **The executable return.** The chart sampled midpoints in the book checks
  in PF-94, including a wide spread. A buyer needs an ask and enough shares
  at that ask. The historical rows give neither. A crossing between samples
  can be missed. The historical API leaves its price rule under other book
  conditions unspecified.
- **The result across Polymarket.** This is one six-hour slice of scheduled
  ends. Sports accounted for 628 of the 753 markets by fee type, and some
  Gamma end times coincide with kickoff. An event's actual finish or an
  earlier version of its schedule was not reconstructed. Open markets and
  disputes still unresolved at the cutoff are outside the sample.
- **A year of earnings.** The annual calculation assumes the same return per
  capital-hour could be repeated. It omits idle cash, spread, depth,
  slippage, redemption delays after settlement and redemption costs.

## Offline checks

```bash
L=lessons/24-near-certain-prices
python3 -B -m unittest discover -s "$L"
python3 -B "$L/near_certain.py" --offline dec01-16-22
python3 -B "$L/near_certain.py" --offline dec01-17-23 --window 17-23
python3 -B "$L/audit.py" --offline dec01-16-22
python3 -B "$L/audit.py" --offline dec01-17-23 --window 17-23
python3 -B "$L/figures.py" --offline dec01-16-22
sh "$L/data/replay.sh"
```

The tests use small hand-made inputs. They cover raw HTTP bodies and retries,
request IDs, payout recovery, sampling boundaries, fees and rounding.
With the saved evidence, the two audit commands print each published value
beside the measured value. The shell script compares the replayed reports,
comparisons and figure with the saved outputs.

**Separate recording on 2026-12-01 UTC.** We started with an empty cache
and repeated both November 24 windows with 800 markets each. For 16:00–22:00
we saved 250 replies from 10:40:58 to 10:45:23 UTC. For 17:00–23:00 we
saved 253 from 10:41:47 to 10:46:15 UTC. All 503 requests returned HTTP
200 on the first attempt. Both runs used Gamma, the Data API, the CLOB
and one Polygon RPC, PublicNode. We reread the resolution records, token
histories and payout logs across the original blocks 97847000–98197000.
Both ordered samples matched the hashes in the November 30 text reports.
All table cells, examples, cash amounts, holding times and chart values
matched. File-only replay reproduced the online reports and the published SVG
byte for byte.

The November 30 text reports survive for both original runs. A separate
17:00–23:00 recording from 11:33:38 to 11:38:08 UTC that day also survives.
All 655 threshold positions in that archive matched the December recording
field by field. For market 7290731 the old formatter printed 2.027 hours
and the current one prints 2.028 for the same 7,299 seconds.

The raw replies from the two original recording intervals remain missing.
Gamma offers the current list and metadata for these closed markets. We
cannot query its November 30 view of the 9,244 eligible conditions, the
114 and 639 markets at each fee rate, or the 13 dispute flags. The new
counts agree. The CLOB can return revised price histories. The original
reports do not preserve token-ID types, fee field types, HTTP statuses
or retry delays. The fee schedules in force at entry remain unknown.
