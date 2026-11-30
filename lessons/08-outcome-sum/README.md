# Lesson 8: do the prices of exclusive outcomes sum to 1?

In lesson 7, YES and NO were two views of one order book (PF-15). In a
championship event, each team has its own market and its own book. Only one
team can win (PF-17). This lesson adds the YES quotes across books and asks
how much cash those prices cover after taker fees.

## Run it

```bash
python3 lessons/08-outcome-sum/outcome_sum.py --events 15 --polls 30 --interval 2
```

These are the defaults. Each run reads a fresh window. It saves the Gamma
listing, each batch of books and the UTC start and end of each poll under
the lesson's `data/` directory. It uses public data and places no orders.

## What it does

1. Read the first 50 open events ordered by 24-hour volume. Take up to 15
   eligible negative-risk events. A market passes the trading filter if it is
   active and open, accepts orders and has its order book enabled (PF-18).
   A market flagged `negRiskOther` can pass all four checks.
   PF-17 advises trading named outcomes. Skip an event with fewer than two
   selected outcomes or a missing YES identifier or unsupported fee schedule.
2. Request the selected YES books in batches of up to 500 (PF-14, PF-15).
   If a book is omitted, exclude the event poll from the price statistics.
   If a returned book has no bids, its contribution to the bid sum is zero.
3. **Sell at the bids.** Model a split and a fee-free conversion (PF-17,
   PF-40). Price up to 100 sets, limited by the smallest size at a quoted
   bid. Subtract the split cost and each sold leg's taker fee from the cash
   proceeds (PF-16). Give no cash credit for YES shares left unsold.
4. **Buy at the asks.** Require a non-augmented event in which every outcome
   passes the trading filter or has already resolved NO (PF-18). Every
   selected outcome must have an ask. Price up to 100 sets at the smallest
   ask size and compare cost plus fees with the complete set's payout.
5. Compare each book's hash with its hash in the next poll. Count a match
   only if every selected book has a matching, nonempty hash. An extra poll
   supplies the last comparison. Report runs of positive bid sums in numbers
   of measured polls. A missing book breaks a run.

Prices, sizes and cash use integer millionths. For a conservative quote at
a fractional size, round each leg's proceeds down and its cost up to a micro-pUSD.
Round the taker fee down separately on each leg as in PF-16.
[Protocol facts](../../docs/protocol-facts.md)

## Observed on 2026-11-30

From 09:41:52 to 09:42:54 UTC, including the final hash check. The 15
events had 385 selected outcomes, so each poll took one book request. All
450 measured event polls (15 × 30) returned every selected book. All hashes
matched the next poll in 72 of 450 (16.0%). Percentiles use nearest rank.
For the 60 positive polls, the median is the 30th value when each measure
is sorted separately.

| Selling side | Window result |
|---|---|
| Best bids summed to more than 1 pUSD | 60 of 450 polls (13.3%) |
| All hashes matched at the next poll among those above 1 | 8 of 60 |
| Displayed bids covered 100 sets among those above 1 | 30 of 60 (50.0%) |
| Cash exceeded split cost after taker fees at the tested size | 0 of 60 |
| Bid sum minus 1 across all 450 polls | median −0.014, 90th percentile 0.014, max 0.016 pUSD |

Two events accounted for all 60 positive reads. The cash columns show the
poll with the best after-fee result for each event, in pUSD. Both events had
a taker rate of 0.05 on all selected legs.

| Event | Positive polls | Legs with bids / selected | Smallest bid (sets) | Sets priced | Cash less split cost | Taker fees | Cash less cost and fees |
|---|---:|---:|---:|---:|---:|---:|---:|
| NBA: 2027 Champion | 30/30 | 24/30 | 887.58 | 100 | 1.40000 | 4.54540 | −3.14540 |
| PGL Major Singapore 2026: Winner | 30/30 | 20/22 | 35 | 35 | 0.56000 | 1.48497 | −0.92497 |

![Across the 60 positive polls, the median quoted cash above split cost was +0.56000 pUSD before taker fees and −3.14540 after fees. The best after-fee result was −0.92497 pUSD. Each poll used its displayed depth, capped at 100 sets.](figures/quoted-sale-gains.svg)

| Buying side | Window result |
|---|---|
| Events that passed the complete-set filter | 4 of 15 |
| Polls with an ask on every selected leg of those events | 120 of 120 (4 × 30) |
| Complete ask sum below 1 pUSD | 0 of 120 |
| Ask sum minus 1 across those 120 polls | median 0.018, 90th percentile 0.029, max 0.030 pUSD |

The remaining 11 events were augmented. No selected market in this window
had `negRiskOther` set.

At Polygon block 98217516 (09:42:36 UTC), a separate read through Multicall3
checked the pUSD adapter, the question count and one YES token ID per event
(PF-22, PF-38, PF-39). The CTF adapter returned 0 bps from `getFeeBips` for
all 15 market IDs (PF-40). The polling script assumes zero conversion fees
on each run. A positive fee would reduce the YES shares on the converted legs.

## Reading the result

- The NBA and PGL bids summed to more than 1 in all 30 measured polls.
  Only 5 NBA and 3 PGL polls matched every hash at the next read.
  Each hash describes one book. Whether the quotes coexisted and how long a
  positive sum lasted between polls are unknown.
- The earlier window on 2026-11-26, 12:45:12–12:55:13 UTC, reported a
  maximum depth of 91 sets in its 675 positive polls. The 100-set cash
  figures for those polls were extrapolations. In the new window half of
  the positive polls had depth for 100 sets. At the sizes quoted here,
  taker fees exceeded the cash surplus. Fee rounding on each leg can change
  the sign at a smaller size.
- Fees depend on prices and rates as well as the number of bids taken.
  The smallest quoted bid size limits a sale across those bids. The script
  records the minimum size and does not identify which outcome supplied it.
- Selling brings in cash for the legs with bids. In the NBA example, 6
  selected outcomes had no bid. Their YES shares remained in the basket and
  could still pay at resolution.
  On the buy side, holding a genuinely complete set to resolution pays
  1 pUSD per set whichever outcome wins (PF-17). For an incomplete basket,
  named asks totaling 0.80 pUSD quote only those shares. The 0.20 difference
  supplies no quote for “Other”.

## What this lesson cannot tell

The books do not show whether every leg would fill together at the displayed
price and size. The calculation omits gas, order-size rules, deeper levels
and the eventual value of unsold shares. No split, conversion, trade or
settlement was executed. Whether conversion would succeed in a partly
resolved event was not checked. The earlier window's books were unavailable
for repricing at their displayed sizes.

## Offline checks

```bash
python3 -m unittest discover -s lessons/08-outcome-sum
```

Regenerate the figure with `python3 lessons/08-outcome-sum/figures.py`.
