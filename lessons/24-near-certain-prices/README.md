# Lesson 24: buying a near-certain Polymarket outcome

What happened after an outcome first reached 0.95, 0.97 or 0.99 pUSD
shortly before a binary market was scheduled to end? The model buys at
the first observed price at or above each threshold. In the November 24,
2026 sample, 300 of 304 positions at the 0.95 threshold paid out. Four
paid zero. The mean return after estimated fees was 1.113% and the median
was 2.511%.

## Run it

Run these commands from the repository root with Python 3.11 or later.

```bash
python3 lessons/24-near-certain-prices/near_certain.py --record
python3 lessons/24-near-certain-prices/near_certain.py --replay
```

`--record` saves each public response and its read time under the ignored
`data/nov24-17-23/` directory beside the script. An interrupted recording resumes
from that cache. `--replay` reads it offline and reports a missing response
if it is incomplete. Both commands accept an optional recording name. Use a
new name to request the fixed historical window again. The provider can
revise metadata or return a different density of historical prices later.

## What it does

1. Take closed binary Gamma markets scheduled to end on 2026-11-24 between
   17:00 UTC inclusive and 23:00 UTC exclusive. Read every page. Keep one row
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
market ends. The calculations use integers and exact fractions.

[Protocol facts and sources](../../docs/protocol-facts.md)

## Observed

For markets scheduled to end on 2026-11-24 between 17:00 and 23:00 UTC,
the recorder saved 253 responses on 2026-11-30 from 10:08:56 to 10:13:29 UTC.
Gamma listed 9,212 eligible conditions. Of the 800 sampled, 755 had a
confirmed payout and in-window prices on both sides. Settlement blocks
came from the Data API for 625 markets and from Polygon logs for 130.
Of the 45 exclusions,
24 settled outside the resolution window and 21 had no matching payout log
in the scanned blocks. The earliest included settlement was block 97877963
at 12:13:34 UTC on November 24. The latest was block 97924222 at 07:30:02
UTC on November 25.

The 755 covered markets had 471,874 distinct token/time observations in
their entry windows. Within a token, the median gap was 60 seconds and the
longest was 153 seconds. The November 30 fee schedules gave a rate of
0.01 for 115 markets and 0.05 for 640. All returns below include the
estimated charge under those schedules.

| Threshold | Positions | Favourite paid zero | Splits | Mean net return | Median net return | Hours locked, mean / median / max | Simple annual rate |
|---|---:|---:|---:|---:|---:|---:|---:|
| 0.95 | 304 | 4 (1.316%) | 0 | 1.113% | 2.511% | 6.147 / 8.181 / 11.876 | 1,573.521% |
| 0.97 | 226 | 1 (0.442%) | 0 | 1.132% | 1.508% | 5.239 / 6.204 / 10.649 | 1,878.849% |
| 0.99 | 125 | 0 (0%) | 0 | 0.542% | 0.497% | 3.305 / 1.188 / 10.314 | 1,435.252% |

![In the November 24, 2026 sample, 4 of 304 positions at the 0.95 threshold paid zero. Their group had a mean net return of 1.113% and a median of 2.511%. All 125 positions at 0.99 paid out.](figures/returns-by-threshold.svg)

Of the 755 covered markets, Gamma flagged 13 as disputed. All 13 concerned
the same Rangers–Aberdeen match. The Data API marked all 13
`was_disputed=false`. A positive flag from either source counts as disputed.
The other 742 had no dispute flag (PF-95).

| Threshold | Dispute flag | Positions | Paid zero | Mean / median net return | Median hours locked | Simple annual rate |
|---|---|---:|---:|---:|---:|---:|
| 0.95 | No flag | 299 | 3 (1.003%) | 1.443% / 2.536% | 8.168 | 2,060.650% |
| 0.95 | Disputed | 5 | 1 (20%) | −18.623% / 0.477% | 9.959 | −16,117.206% |
| 0.97 | No flag | 223 | 1 (0.448%) | 1.136% / 1.508% | 6.200 | 1,909.600% |
| 0.97 | Disputed | 3 | 0 | 0.803% / 0.477% | 9.959 | 702.414% |
| 0.99 | No flag | 123 | 0 | 0.546% / 0.497% | 1.031 | 1,493.218% |
| 0.99 | Disputed | 2 | 0 | 0.334% / 0.334% | 9.959 | 293.498% |

Selected entries from the three lowest net returns at each threshold in
the same window, per 100 shares. The five-minute ETH market supplies
the largest cash loss at both 0.95 and 0.97.

| Threshold | Market and side bought | Entry → payout | Net pUSD | Hours locked | Settlement block |
|---|---|---:|---:|---:|---:|
| 0.95 and 0.97 | 7291455, five-minute ETH move, Up | 0.985 → 0 | −98.51477 | 0.019 | 97896435 |
| 0.95 | 5866034, Rangers 3–2 Aberdeen, No | 0.962 → 0 | −96.38278 | 9.959 | 97906132 |
| 0.95 | 7322848, Matthieu Udol to score, No | 0.960 → 0 | −96.19200 | 2.863 | 97901942 |
| 0.99 | 7290731, PuckChamp to win game one, PuckChamp | 0.9995 → 1 | +0.04751 | 2.027 | 97895533 |

## Reading the result

At 0.99, 113 of 125 first qualifying prices were **above** the threshold.
All 125 paid out. Their combined gain was 67.32124 pUSD after 2.02876 pUSD
in estimated fees. One additional 100-share position bought at exactly 0.99
and paying zero would lose at least 99 pUSD, more than the whole gain.

The earlier run covered scheduled ends from 18:00 to midnight UTC on
November 24. At 0.97 it recorded three zero payouts in 218 positions and
a 0.237% mean return. Moving the window one hour earlier gave one zero
payout in 226 positions and a 1.132% mean. Replaying both versions of the
code on the new responses produced the same positions. The original
response cache was unavailable to check the effect on the earlier sample.

The threshold groups overlap. For example, the ETH Up position in the
table entered at 0.985 and counted at both 0.95 and 0.97. Adding the
rows would count the same losing purchase twice.

The annual rates scale a few hours of exposure to a year. Positions can
tie up cash at the same time. At 0.95 the median holding time was 8.181
hours, although all entries came in the last six hours before scheduled end.

## What this lesson cannot tell

- **The executable return.** The chart sampled midpoints in the book checks
  in PF-94, including a wide spread. A buyer needs an ask and enough shares
  at that ask. The historical rows give neither. A crossing between samples
  can be missed. The historical API leaves its price rule under other book
  conditions unspecified.
- **The result across Polymarket.** This is one six-hour slice of scheduled
  ends. Sports accounted for 627 of the 755 markets by fee type, and some
  Gamma end times coincide with kickoff. An event's actual finish or an
  earlier version of its schedule was not reconstructed. Open markets and
  disputes still unresolved at the cutoff are outside the sample.
- **A year of earnings.** The annual calculation assumes the same return per
  capital-hour could be repeated. It omits idle cash, spread, depth,
  slippage, redemption delays after settlement and redemption costs.

## Offline checks

Regenerate the figure with `python3 lessons/24-near-certain-prices/figures.py`.

```bash
python3 -m unittest discover -s lessons/24-near-certain-prices
```

The tests use hand-made histories, payouts, public responses and a Polygon
log. They check fractional-second entry boundaries, equivalent JSON fee
exponents, outcome labels and the 800-condition selection across pages.
They also cover a reversal, a split, fee rounding, annualization and
offline replay.
