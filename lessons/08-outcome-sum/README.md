# Lesson 8: do the prices of exclusive outcomes sum to 1?

Lesson 7 found that YES and NO of one market are one order book, so their
prices cannot disagree. An event with many outcomes is different. "Who wins
the championship" is one binary market per team, each with its own book, and
exactly one of them resolves YES (PF-17). Nothing matches an order in one
book against an order in another. This lesson measures whether the YES prices
across those books add up to 1, and what is left of the difference after fees.

## Run it

```bash
python3 lessons/08-outcome-sum/outcome_sum.py
```

```bash
python3 lessons/08-outcome-sum/outcome_sum.py --polls 300
```

The first form watches 15 events for a minute. The second watches them for
ten minutes.

## What it does

1. Lists the most traded negative-risk events and keeps their tradable
   outcomes (PF-18). Placeholder outcomes and "Other" are not tradable.
2. Reads the YES book of every outcome in one request, every two seconds
   (PF-14). The NO books add nothing (PF-15).
3. **Selling side.** It adds the best YES bids. `1 pUSD` can be turned into
   one YES of every outcome: split it in one market, convert the NO (PF-17).
   If the bids sum to more than 1, selling those shares returns more than
   they cost to make, at once. An outcome nobody bids for is simply kept.
4. **Buying side.** It adds the best YES asks. One YES of every outcome pays
   `1 pUSD` when the event resolves. This only holds if the outcomes bought
   are all the outcomes that can win, so the sum is taken only for events
   that cannot gain outcomes and whose every outcome is tradable or already
   resolved NO.
5. It takes the taker fee off every leg (PF-16). The documentation does not
   treat a sale differently from a purchase, and neither does the script.
6. The books of an event share no timestamp, so one response does not prove
   they stood side by side. A state is counted as **held** when every book of
   the event has the same hash in the next read: then they did stand side by
   side, for two seconds.

Prices, sizes and fees are integers in millionths.

Facts are in [docs/protocol-facts.md](../../docs/protocol-facts.md).

## Observed on 2026-11-26

15 events with 363 tradable outcomes, 300 states two seconds apart, 12:45:12
to 12:55:13 UTC. Of the 4,500 event states, 664 were held to the next read.

**Selling side**

| | |
|---|---|
| Bids summed to more than 1 pUSD | 675 of 4,500 states (95 of them held) |
| Still a gain after taker fees | 0 |
| Bid sum minus 1 | median -0.010, 90% 0.017, max 0.018 pUSD |

For 100 sets, in the 675 states above 1:

| | median | best |
|---|---|---|
| Gain before fees | 1.70 | 1.80 |
| Taker fees | 4.57 | |
| Gain after fees | -2.87 | -0.78 |
| Sets the bids could take | 11 | 91 |

![In the 675 states with bid sums above 1 pUSD, the median quoted gain per 100 sets was +1.70 pUSD before taker fees and −2.87 pUSD after. Even the best after-fee result was a loss of 0.78 pUSD.](figures/quoted-sale-gains.svg)

- Two events, with 30 and 32 outcomes at a fee rate of 0.05, had bids summing
  to about 1.017 in all 300 states: the whole ten minutes.
- Two more were above 1 for at most 46 and 86 seconds. The second, 27
  outcomes at a rate of 0.01 and a bid sum of 1.001, came closest to a gain:
  0.78 pUSD short on 100 sets.
- The one event with no fee (22 outcomes) never had bids above 0.931.

**Buying side**

| | |
|---|---|
| Events whose tradable outcomes are a complete set | 4 of 15 |
| Their states with an ask on every outcome | 1,200 of 1,200 |
| Asks summed to less than 1 pUSD | 0 |
| Ask sum minus 1 | median 0.007, 90% 0.081, max 0.091 pUSD |

The other 11 events can gain outcomes, so their asks were not summed.

## Reading the result

- **This gap is real, unlike the one in lesson 7.** Separate books can
  disagree, and they do: the bids of two events summed to more than 1 for
  the whole ten minutes.
- **The fee is the band.** Every leg sold pays `rate * p * (1 - p)`. Over an
  event with dozens of outcomes those fees add up to several times the gap.
  This is the 60 bps band of lesson 1 again: prices are free to sit apart by
  less than it costs to trade them together, and nothing pulls them closer.
  The one event without a fee showed no gap, which fits, but it is one event.
- **More outcomes, wider band.** A gap between two pools costs two fees. A
  gap across 30 books costs 30.
- **Depth is set by the thinnest leg.** The number of sets that can be sold
  is the smallest of the bid sizes. The long tail of an event is where the
  bids are smallest.
- **Asks below 1 mean nothing without a complete set.** In an event that can
  gain outcomes, the named outcomes are not all the ways it can end, and the
  share of "none of these" is not for sale (PF-17). A sum of asks below 1
  there is the price of that missing outcome, not a gain.
- **The two sides are not the same trade.** Selling is done when the sales
  settle. Buying leaves a position that pays only at resolution: the money is
  tied up until then, and the payout depends on how the event is resolved.

## What this lesson cannot tell

- It prices a taker on every leg. Someone who rests orders pays no fee
  (PF-16) and takes the risk that only some legs fill. That is market making,
  not arbitrage, and it is not measured here.
- The conversion in step 3 is taken from the documentation. Whether it costs
  anything, and its gas, were not checked (PF-17).
- It samples every two seconds and cannot read a past state again. The
  numbers are a sample.
- It does not look for outcomes of *different* events that imply each other.

## Offline checks

```bash
python3 -m unittest discover -s lessons/08-outcome-sum
```

Regenerate the figure with `python3 lessons/08-outcome-sum/figures.py`.
