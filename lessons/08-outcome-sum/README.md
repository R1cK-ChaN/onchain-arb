# Lesson 8: do the prices of exclusive outcomes sum to 1?

In lesson 7, YES and NO were two views of one order book (PF-15). In a
championship event, each team has its own market and its own book. Only one
team can win (PF-17). This lesson adds the YES quotes across books and asks
whether selling at each best bid would cover the split cost and taker fees.

## Run it

```bash
python3 lessons/08-outcome-sum/outcome_sum.py --events 15 --polls 30 --interval 2
```

These are the defaults. Each run starts a new window under `data/`. To
resume an interrupted run, pass its directory with `--run-dir`. The poll
times show any gap. Each request records its host, query or JSON body,
UTC start and end, and each attempt's HTTP status and `Retry-After`.
The raw response body is saved byte for byte, with gzip compression and
a SHA-256 digest. All requests are public reads.

To collect the historical records used in the 2026-12-01 check, run these
commands from the repository root. An interrupted run reuses saved replies.

```bash
L=lessons/08-outcome-sum
python3 -B "$L/historical.py"
python3 -B "$L/polygon.py"
```

## What it does

1. Read the first 50 open events ordered by 24-hour volume. Take up to 15
   eligible negative-risk events. The trading filter requires `closed` to be
   `false` and `active`, `acceptingOrders` and `enableOrderBook` to be `true` (PF-18).
   A market flagged `negRiskOther` can pass all four checks.
   PF-17 advises trading named outcomes. Skip an event with fewer than two
   selected outcomes. Every listed market must belong to the event's
   negative-risk group. Match the YES label to its identifier in the field
   for that market version (PF-14). Skip the event if a selected YES ID is
   missing or repeated, or the version is missing or outside `v1` and `v2`.
   Each selected market must have fees explicitly disabled or an enabled
   schedule with exponent 1 and a nonnegative rate in exact millionths.
   Keep the selected outcomes and rates fixed for the window.
2. Request the selected YES books in batches of up to 500 (PF-14). Use only
   levels with positive size when choosing the highest bid and lowest ask.
   If any selected book is missing or lacks a nonempty state hash, exclude
   the event poll from both price sums. A pinned book with no bids contributes zero.
3. **Sell at the bids.** Model a split and a fee-free conversion (PF-17,
   PF-40). Price up to 100 sets, limited by the smallest size at a quoted
   bid. Subtract the split cost and each sold leg's modeled taker fee from
   the proceeds. Give no cash credit for YES shares left unsold.
4. **Buy at the asks.** Require `negRiskAugmented` to be explicitly false.
   Every outcome must pass the trading filter or have resolved NO (PF-18).
   Every selected outcome must have an ask. Price up to 100 sets at the
   smallest best-ask size and compare cost plus fees with the set's payout.
5. Count consecutive measured polls in which the event's bid sum is strictly
   above 1 pUSD. An unknown sum or a sum at or below 1 breaks the run.
   Separately, compare every selected book's hash with its hash at the next
   read. One extra poll supplies the final hash comparison.

Prices, sizes, cash and fees use integer millionths. Round each leg's
proceeds down and its cost up to a micro-pUSD. PF-16 quotes taker fees in
USDC. The model floors each leg's fee to a multiple of 0.00001 USDC and
values 1 USDC at 1 pUSD when subtracting fees. The rounding direction
above the minimum was not verified in settlement.
[Protocol facts](../../docs/protocol-facts.md)

## Observed on 2026-11-30

From 12:05:44 to 12:06:45 UTC, including the final hash check. The 15
events had 366 selected outcomes, so each poll took one book request. All
450 measured event polls (15 × 30) had a hash for every selected book. All
hashes matched the next read in 90 of 450 (20.0%). The local recording is
`data/20261130T120542736812Z/`. Percentiles use nearest rank. Across the
30 polls above 1, the median is the 15th sorted value.

| Selling side | Window result |
|---|---|
| Best bids summed to more than 1 pUSD | 30 of 450 polls (6.7%) |
| All hashes matched at the next read among those above 1 | 13 of 30 |
| Displayed bids covered 100 sets among those above 1 | 30 of 30 (100%) |
| Cash exceeded split cost after modeled taker fees at the tested size | 0 of 30 |
| Bid sum minus 1 across all 450 polls | median −0.014, 90th percentile −0.001, max 0.017 pUSD |

All 30 reads above 1 came from **NBA: 2027 Champion**. In each, 24 of 30
outcomes had bids. The smallest best-bid size was 887.58 shares, so the
100-set cap determined the size priced. The taker rate was 0.05 on all
selected legs. At a bid sum of 1.017 pUSD, selling 100 sets would return
101.70000 pUSD against a split cost of 100 pUSD. Modeled fees totaled 4.56007 USDC,
leaving a cash shortfall of 2.86007 pUSD at the assumed exchange rate.

![Across the 30 polls above 1, the median bid proceeds less split cost were +1.70000 pUSD before modeled taker fees and −2.86007 pUSD after fees. The best after-fee result was also −2.86007 pUSD. All 30 polls priced 100 sets.](figures/quoted-sale-gains.svg)

| Buying side | Window result |
|---|---|
| Events that passed the complete-set filter | 5 of 15 |
| Polls with an ask on every selected leg of those events | 150 of 150 (5 × 30) |
| Complete ask sum below 1 pUSD | 0 of 150 |
| Ask sum minus 1 across those 150 polls | median 0.018, 90th percentile 0.034, max 0.041 pUSD |

The remaining 10 events were augmented. No selected market in this window
had `negRiskOther` set.

At Polygon block 98223267 (12:06:22 UTC), a separate Multicall3 read checked
the pUSD adapter, the question count and one tradable YES token ID per event
(PF-22, PF-38, PF-39). All 15 events used v1 markets. The CTF adapter
returned 0 bps from `getFeeBips` for all 15 market IDs (PF-40). The polling
script assumes zero conversion fees on each run. A positive fee would reduce
the YES shares on the converted legs.

## Reading the result

- The NBA bid sum was above 1 in 30 consecutive measured polls. All hashes
  matched at the next read in 13 of them. Each hash identifies one book.
  These reads do not establish that every bid was available at the same
  instant or how long the sum stayed above 1 between reads.
- On 2026-11-26, 12:45:12–12:55:13 UTC, the reported depth reached at most
  91 sets in 675 polls above 1. Pricing 100 sets in that window required
  extrapolation. On 2026-11-30, 09:41:52–09:42:54 UTC, 60 of 450 polls
  were above 1 and half covered 100 sets. The new window had 30 of 450
  above 1, all with depth for 100 sets. In both windows that day the
  quoted surplus fell short of modeled fees. The older books were
  unavailable for repricing with the corrected code.
- At smaller sizes the rounding choice can decide a close result. In the
  5-set test at bids 0.006, 0.047 and 0.948 and a rate of 0.01, the
  gross surplus is 0.00500 pUSD. Flooring each leg gives 0.00498 USDC in
  fees and leaves 0.00002 pUSD. Rounding each to the nearest fee step gives
  0.00500 USDC in fees and breaks even under the same valuation.
- Selling at the NBA bids would leave YES shares in 6 outcomes unsold. Their
  eventual payout is separate from the quoted cash. Identifying the outcome
  with the smallest quoted bid size requires the raw books.
- A complete set held to resolution pays 1 pUSD per set whichever outcome
  wins (PF-17). For an incomplete basket, named asks totaling 0.80 pUSD
  quote only those shares. The 0.20 difference supplies no quote for “Other”.

## What this lesson cannot tell

On 2026-12-01 UTC we found no copy of the Gamma listing or raw books for
2026-11-30, 12:05:44–12:06:45 UTC, including at the recording path above.
The ranking, trading flags, quotes, sizes and book hashes at those reads
cannot be recovered. The price sums, percentiles, depth, hash matches,
fee-adjusted results and figure therefore remain unverified for that window.
The report says every bid used in the 30 positive NBA polls covered 100
sets. The summary omits other bid sizes, asks and individual trading flags,
so the effect of a zero-size level or a missing flag elsewhere is unknown.
The two earlier windows in “Reading the result” also lack raw books. The
original request attempts and any `Retry-After` headers are unknown.

Only **NBA: 2027 Champion** is named in the 12:05 window. On 2026-12-01 UTC
we identified Gamma event 478277 through its exact title and Boston market
2243297 (PF-249). One Polygon RPC provider, Tenderly, returned the header
for block 98223267 at 12:06:22 UTC. Multicall3 reads pinned to its hash
confirmed the adapter addresses, 36 questions, 36 matching YES IDs and
0 bps for NBA. The 36 include questions outside the 30 selected outcomes.
The other 14 event IDs are unknown, so their fees and token IDs remain
unchecked. For the 09:41 window, the earlier report named NBA and
**PGL Major Singapore 2026: Winner**. Both returned 0 bps at block 98217516.

For the 12:05 window we queried all 36 NBA YES IDs. The price history
returned one point for each of 30 IDs, and the trade feed returned no fills
in those seconds (PF-94). Gamma listed 30 tradable NBA outcomes at a rate
of 0.05 on 2026-12-01. It cannot date those trading flags or rates to the
original reads. The historical responses also cover the two identified
events in the 09:41 window. The headers, contract replies, market metadata,
resolutions, price history and trade pages are saved under `data/polygon/`
and `data/historical/`.

The books do not show whether every leg would fill together at the displayed
price and size. The calculation omits gas, order-size rules, deeper levels
and the eventual value of unsold shares. No split, conversion, trade or
settlement was executed. Whether conversion would succeed in a partly
resolved event was not checked.

## Offline checks

Run these commands from the repository root with the evidence under `data/`.

```bash
L=lessons/08-outcome-sum
python3 -B -m unittest discover -s "$L"
python3 -B "$L/outcome_sum.py" --offline "$L/data/fresh-20261201"
python3 -B "$L/historical.py" --offline
python3 -B "$L/polygon.py" --offline
sh "$L/data/replay.sh"
```

The last command rebuilds all three reports from the saved replies and
compares each with its online output using `cmp`. All three matched byte
for byte on 2026-12-01 UTC. The figure test regenerates the published SVG
from its recorded summary values.

A separate sample on **2026-12-01, 10:55:24–10:56:25 UTC** used the original
sampling parameters. A fresh ranking supplied 15 events and 349 outcomes
for 30 measured polls at a two-second target, plus the final hash check.
All 450 event polls had hashes, and 65 matched the next read. Bids summed above 1 in 93 polls.
Of those, 33 had depth for 100 sets and 3 covered modeled fees. None of
those 3 matched every hash at the next read. Four events passed the buy
filter, with no ask sum below 1 in 120 polls. The one Gamma request and
31 CLOB requests are in `data/fresh-20261201/`.
