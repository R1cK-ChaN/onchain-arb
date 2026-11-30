# Lesson 24: buying a near-certain Polymarket outcome

What did a buyer get for paying 95 to 99 cents shortly before a binary
market ended? At the 0.95 threshold, the favourite paid out in 286 of
292 positions in this sample. Six total losses pulled the mean return
after fees down to 0.366%. The median position earned 2.486%.

## Run it

From the repository root, with Python 3.11 or later and its standard library:

```bash
python3 lessons/24-near-certain-prices/near_certain.py --record
python3 lessons/24-near-certain-prices/near_certain.py --replay
```

`--record` saves each public response and its read time under the ignored
`data/nov24/` directory beside the script. An interrupted recording resumes
from that cache. `--replay` reads it offline and reports a missing response
if it is incomplete. Both commands accept an optional recording name. Use a
new name to request the fixed historical window again. The provider can
revise metadata or return a different density of historical prices later.

## What it does

1. Take closed binary Gamma markets scheduled to end on 2026-11-24 between
   18:00 UTC inclusive and midnight exclusive. Read every page. Keep one row
   per condition with two labelled outcome tokens. Sort by the SHA-256 of
   the condition ID and take the first 800, before looking at winners or
   prices. The Gamma market list and the meaning of its clocks are in
   PF-14, PF-18 and PF-93.
2. Look for a confirmed payout between 2026-11-24 00:00 UTC inclusive and
   2026-11-30 00:00 UTC exclusive. Match the condition's two payouts to
   Gamma's terminal outcome prices in token order. When the resolution API
   lacks the v1 payout block, look up the condition's Polygon payout event.
   The batched log filters cover blocks 97847000 through 98197000, which
   bracket the UTC window. The settlement block time ends the holding period
   (PF-95, PF-96).
3. Read both token histories at one-minute fidelity. Start six hours before
   the scheduled end, or at order opening if later. Stop **before** the
   earliest of the scheduled end, recorded close and settlement. Exclude
   the entire cutoff second. Require a
   point on each side in this window. For each threshold independently, take
   the earliest observed price at or above it on either side. An already-high
   first observation counts. Pay the observed price, including any overshoot.
   An exact time tie goes to Gamma's first outcome. Each market contributes
   at most one position per threshold (PF-94).
4. Model a single taker buy of 100 shares. In millionths of pUSD, cash paid
   is `100 × observed price + entry fee`. Cash returned is `100 × payout`.
   Use the individual market's fee schedule as read on 2026-11-30 and
   round the fee down once on the whole order as in PF-16. The mean and
   median give each position equal weight. A zero payout is a lost
   favourite. A fractional payout is counted separately as a split.

Net return per position is `(cash returned − cash paid) / cash paid`.
The simple annual rate is `365 × total net profit / sum(cash paid × days
held)`. It measures profit per unit of capital-time. The holding time runs
from the price observation until settlement, including any wait after the
market ends. The calculations use integers and exact fractions.

[Protocol facts and sources](../../docs/protocol-facts.md)

## Observed

The 264 responses for this run were recorded on 2026-11-30 from 09:31:59
to 09:44:41 UTC. There were 8,761 distinct eligible Gamma conditions in
the scheduled-end window. Of the 800 sampled, 759 had matching payouts
and prices on both sides. The Data API provided 598 of their settlement
blocks and Polygon logs supplied the other 161. Of the 41 excluded, 31 had
a confirmed settlement outside the window. The other 10 had no matching
payout log in the scanned blocks, and their last reported oracle updates
predated the window. The 759 included settlements ran from block 97879483
at 12:51:34 UTC on November 24 to block 97924222 at 07:30:02 UTC on November 25.

Within the entry windows there were 488,599 distinct token/time observations.
The median interval on one token was 60 seconds and the longest was 153
seconds. Of the 759 covered markets, 110 had a fee rate of 0.01 and 649 a
rate of 0.05. All results below use the same sample and the fee at entry.

| Threshold | Positions | Favourite paid zero | Splits | Mean net return | Median net return | Hours locked, mean / median / max | Simple annual rate |
|---|---:|---:|---:|---:|---:|---:|---:|
| 0.95 | 292 | 6 (2.055%) | 0 | 0.366% | 2.486% | 6.188 / 8.218 / 11.876 | 512.206% |
| 0.97 | 218 | 3 (1.376%) | 0 | 0.237% | 1.594% | 5.202 / 5.049 / 10.649 | 392.212% |
| 0.99 | 112 | 0 (0%) | 0 | 0.548% | 0.497% | 2.962 / 0.880 / 10.314 | 1,620.129% |

![In the November 24, 2026 sample, 6 of 292 positions at the 0.95 threshold paid zero. The mean net return was 0.366%, compared with a median of 2.486%. At 0.99 all 112 paid out.](figures/returns-by-threshold.svg)

Gamma recorded a dispute for 13 of the 759. All 13 concerned the same
Rangers–Aberdeen match. The Data API marked all 13 `was_disputed=false`.
The breakdown counts a positive flag from either source. “No flag” means
neither source reported a dispute (PF-95).

| Threshold | Dispute flag | Positions | Paid zero | Mean / median net return | Median hours locked | Simple annual rate |
|---|---|---:|---:|---:|---:|---:|
| 0.95 | No flag | 287 | 5 (1.742%) | 0.697% / 2.536% | 8.205 | 986.742% |
| 0.95 | Disputed | 5 | 1 (20%) | −18.623% / 0.477% | 9.959 | −16,117.206% |
| 0.97 | No flag | 215 | 3 (1.395%) | 0.229% / 1.594% | 4.863 | 383.724% |
| 0.97 | Disputed | 3 | 0 | 0.803% / 0.477% | 9.959 | 702.414% |
| 0.99 | No flag | 110 | 0 | 0.552% / 0.497% | 0.708 | 1,705.106% |
| 0.99 | Disputed | 2 | 0 | 0.334% / 0.334% | 9.959 | 293.498% |

Worst outcomes in the same window, per 100 shares. The program prints three
per threshold, ranked by net return and then by cash loss.

| Threshold | Market and side bought | Entry → payout | Net pUSD | Hours locked | Settlement block |
|---|---|---:|---:|---:|---:|
| 0.95 and 0.97 | 7211312, “Joe” or “Biden” at the turkey pardon, Yes | 0.985 → 0 | −98.51477 | 2.434 | 97900957 |
| 0.95 and 0.97 | 7291455, five-minute ETH move, Up | 0.985 → 0 | −98.51477 | 0.019 | 97896435 |
| 0.95 | 5866034, Rangers 3–2 Aberdeen, No | 0.962 → 0 | −96.38278 | 9.959 | 97906132 |
| 0.97 | 7016063, Bryant Bulldogs to win | 0.970 → 0 | −97.14550 | 4.864 | 97913223 |
| 0.99 | 7290731, PuckChamp to win game one | 0.9995 → 1 | +0.04751 | 2.027 | 97895533 |

## Reading the result

At 0.99, 103 of the 112 first qualifying prices were already **above** 0.99.
All 112 won. Together they earned 60.99237 pUSD after 1.90763 pUSD in fees.
One more 100-share position losing at exactly 0.99 would cost at least
99 pUSD and erase the entire gain. At 0.95 and 0.97, the sample actually
contains that kind of loss.

Waiting for a higher price can also change which side gets bought. In the
turkey-pardon market, Yes first cleared 0.95 and 0.97 at 19:22:24 UTC on
November 24. No first cleared 0.99 at 20:11:08 UTC. Only No paid out.
Adding the three rows would count overlapping positions in the same events.

The large annual rates come from scaling a few hours of exposure to a
year. Many positions would have needed cash at the same time. In the
0.95 group, half the cash commitments lasted at least 8.218 hours even
though entries were confined to the last six hours before the scheduled end.

## What this lesson cannot tell

- **The executable return.** The chart sampled midpoints in the book checks
  in PF-94, including a wide spread. A buyer needs an ask and enough shares
  at that ask. The historical rows give neither. A crossing between samples
  can be missed. The historical API leaves its price rule under other book
  conditions unspecified.
- **The result across Polymarket.** This is one six-hour slice of scheduled
  ends. Sports accounted for 635 of the 759 markets by fee type, and some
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
log. They exercise a reversal, a split, timing boundaries, fee rounding,
annualization and replay with the network disabled.
