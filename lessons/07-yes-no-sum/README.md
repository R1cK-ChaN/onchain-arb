# Lesson 7: does YES + NO ever cost less than 1?

On Polymarket, one YES share and one NO share of the same binary market
merge into 1 pUSD (PF-13). If their best asks sum to less than 1 pUSD,
there is a quoted gain before fees and gas. This lesson measures how often
that price appears and how much it would cost to buy 100 pairs when both
best asks show enough shares.

The book is kept off-chain by an operator. Matched trades settle on-chain
(PF-13).

## Run it

```bash
python3 lessons/07-yes-no-sum/yes_no.py
```

The default watches 20 markets for 30 polls, two seconds apart. The following
command watches 50 markets for about ten minutes.

```bash
python3 lessons/07-yes-no-sum/yes_no.py --markets 50 --polls 300
```

## What it does

1. Selects binary markets that accept orders, in descending order of
   24-hour volume. It uses the outcome IDs for the listed market version
   (PF-14). YES and NO here mean the first and second outcomes, including
   markets that use team names.
2. Reads all selected books in one batch per poll. It compares the two books
   of a market only when both have a state hash and the same millisecond
   timestamp (PF-14). Within each market, the timestamp and both hashes
   identify a distinct pair state.
3. Adds the two best asks whenever both exist, and does the same for bids.
   It compares each sum with 1 pUSD. When both sums exist it also compares
   their distance from 1 with the YES spread. Each poll counts once per
   market, including repeated states.
4. For pairs with at least one sum, it checks the mirror at every level.
   A YES bid at price `p` implies a NO ask at `1 - p` for the same size.
   The same check applies to a YES ask and a NO bid (PF-15).
5. Estimates the cost of buying and merging 100 pairs only when each best
   ask offers at least 100 shares and the market's fee rate is known.
   The rate comes from the listing at the start of the window. Markets with
   fees disabled use zero. A missing or unsupported fee schedule on a
   fee-enabled market leaves its cost unknown. For eligible quotes, the
   estimate adds the two taker fees (PF-16) to the amount paid above 100 pUSD.
   Shallower quotes still count in the per-pair price statistics.

Prices, sizes and fee rates are read in millionths. Amounts are calculated
with integers. Protocol sources are in [docs/protocol-facts.md](../../docs/protocol-facts.md).

## Observed on 2026-11-30

From 09:45:27 to 09:46:26 UTC, we read 20 markets in 30 batches two seconds
apart.

| Book pairs in this window | Count |
|---|---:|
| Requested | 600 |
| Missing book or state identifier | 0 |
| Different timestamps | 2 |
| Same timestamp, neither sum available | 30 |
| At least one sum available | 568 |
| Distinct pair states among those 568 observations | 316 |
| Best asks summed to less than 1 pUSD | 0 of 568 with both asks |
| Best bids summed to more than 1 pUSD | 0 of 568 with both bids |
| Both sums differed from 1 by exactly the YES spread | 568 of 568 with both sums |
| NO prices and sizes matched the flipped YES book at every level | 567 of 568 measured |

The YES spread was 0.004 pUSD at the median, 0.010 at the 90th percentile
and 0.030 at its widest. One size differed away from the best price. At
0.910 pUSD the NO ask showed 1,060 shares, where the YES book implied 560.
The best NO ask in that observation was 0.750 pUSD.

![Across 568 observations with both sums, the bid sum was one YES spread below 1 pUSD and the ask sum was one spread above. The median, 90th percentile and widest spreads were 0.004, 0.010 and 0.030 pUSD.](figures/quote-spreads.svg)

Of the 568 observations with both asks, 128 had fewer than 100 shares at
one or both best asks. The other 440 had enough shares and a known rate.
The table uses those 440 quotes. Each row gives amounts in pUSD for 100 pairs.

| Estimated cost at the two best asks | Median | 90th percentile | Maximum |
|---|---:|---:|---:|
| Paid above 100 pUSD | 0.20000 | 1.00000 | 3.00000 |
| Taker fees | 0.08590 | 2.34350 | 2.49750 |
| Loss after merging, before gas | 0.50693 | 3.34350 | 5.03550 |

The smallest estimated loss was 0.10298 pUSD. Each loss was computed from
the prices and fees in the same observation before ranking the results.

## Reading the result

In a mirrored book, the best NO ask is the complement of the best YES bid
(PF-15). Buying one of each at the asks therefore costs 1 pUSD plus the
YES spread. Selling one of each at the bids gives 1 pUSD minus that spread.
This explains both sums in all 568 observations from the November 30 window.
Two V2 pools in lessons 1 and 2 have separate reserves. Here the two prices
reflect complementary orders in the same market.

The November 26 window (12:28:44–12:38:43 UTC) also recorded no ask sum
below 1 or bid sum above 1 among 12,227 four-sided observations. The 5,518
distinct states reported then counted only the YES timestamp and hash. The
100-pair cost table included 3,152 observations with insufficient depth at
the best asks. Its median loss of 1.23 pUSD and the new median of 0.50693
pUSD cover different windows and different sets of quotes. The old raw
books were unavailable for a like-for-like comparison.

## What this lesson cannot tell

- Two-second snapshots can miss quotes between polls. Displayed size
  does not establish whether both purchases would fill at those prices.
  The lesson checks neither trades nor on-chain merges.
- If a best ask is too small, buying 100 pairs may take several price
  levels. Those quotes have no 100-pair cost estimate in this lesson.
- Fee estimates use the rounding convention in PF-16. The actual fee on a
  settled trade and the gas cost of a merge were not measured.
- A fresh run reads a new window. The raw responses for the November 30
  sample are cached locally under `data/` and excluded from Git.
- Each comparison concerns one binary market. It does not test whether
  prices across several markets with mutually exclusive outcomes sum to 1.

## Offline checks

```bash
python3 -m unittest discover -s lessons/07-yes-no-sum
```

Regenerate the figure with `python3 lessons/07-yes-no-sum/figures.py`.
