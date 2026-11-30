# Lesson 7: does YES + NO ever cost less than 1?

On Polymarket one YES share and one NO share of the same market merge into
1 pUSD (PF-13). If both could be bought for less than 1 pUSD in total, buying
and merging would be a profit that does not depend on the outcome. This
lesson polls the public order books and measures how often that happens, by
how much, and what the trade costs when it does not.

It is the first lesson that reads an order book instead of chain state. The
book is kept off-chain by an operator; only the matched trades settle
on-chain.

## Run it

```bash
python3 lessons/07-yes-no-sum/yes_no.py
```

```bash
python3 lessons/07-yes-no-sum/yes_no.py --markets 50 --polls 300
```

The first form watches 20 markets for a minute. The second watches 50 for ten
minutes.

## What it does

1. Lists the most traded binary markets that accept orders (PF-14).
2. Reads the YES book and the NO book of every market in one request, every
   two seconds.
3. Compares the two books of a market only when they carry the same
   timestamp, which is the time that book last changed (PF-14). This is what
   stands in for a block number here. Pairs with different timestamps are
   counted and left out.
4. For each pair it adds the two best asks and the two best bids and compares
   both sums with 1 pUSD.
5. It checks, level by level, whether the NO book is the YES book with every
   price `p` turned into `1 - p` (PF-15).
6. It prices the trade nobody should want: buy 100 YES and 100 NO as a taker,
   merge them into 100 pUSD. The cost is the amount paid above 100 pUSD plus
   the taker fee on both purchases (PF-16).

Prices, sizes and fees are integers in millionths.

Facts are in [docs/protocol-facts.md](../../docs/protocol-facts.md).

## Observed on 2026-11-26

50 markets, 300 reads two seconds apart, 12:28:44 to 12:38:43 UTC.

| | |
|---|---|
| Pairs of books requested | 15,000 |
| Left out: the two views carried different timestamps | 127 |
| Left out: a side of the book was empty | 2,646 |
| Measured | 12,227, in 5,518 distinct book states |
| Best asks summed to less than 1 pUSD | 0 |
| Best bids summed to more than 1 pUSD | 0 |
| Both sums missed 1 by exactly the YES spread | 12,227 |
| Best asks summed to 1 plus | median 0.010, 90% 0.010, max 0.170 pUSD |
| NO book equal to the flipped YES book at every level | 12,218 |

![In all 12,227 book pairs, the bid sum was one YES spread below 1 pUSD and the ask sum one spread above. The spread was 0.010 pUSD at both the median and the 90th percentile, and 0.170 pUSD at its widest.](figures/quote-spreads.svg)

Buying 100 YES and 100 NO as a taker and merging them into 100 pUSD:

| | median | 90% | max |
|---|---|---|---|
| Paid above 100 pUSD | 1.00 | 1.00 | 17.00 |
| Taker fees | 0.49 | 2.48 | 2.50 |
| Loss before gas | 1.23 | 3.48 | 19.42 |

- The smallest loss seen was 0.10 pUSD, in a market priced near 0 with a
  spread of one 0.001 tick, where the fee is close to nothing.
- Both best asks held at least 100 shares in 9,075 of the 12,227 pairs.
- A run over the ten minutes before (12:18:06 to 12:28:04) gave the same
  zeros, with 11,970 of 11,974 pairs equal at every level.
- **The nine exceptions.** In each, one price level showed a different size
  in the two views; the prices agreed. One of them was returned unchanged by
  two reads two seconds apart, so it is not just the two views being read a
  moment apart. The cause was not established. Eight were away from the best
  prices and one was the size at the best NO ask.
- **Empty sides.** A book with no asks, or no bids, belongs to a market
  priced at the edge: nobody offers YES at 0.999 or bids for NO at 0.001.
  There is no pair to buy in such a book.

## Reading the result

- **There are not two books to compare.** A bid for YES at 0.38 and an ask
  for NO at 0.62 are the same resting order, shown twice. Someone who will pay
  0.38 for YES is, to a buyer of NO at 0.62, the other half of a new complete
  set (PF-13). So the two asks cannot sum to less than 1 unless one book's bid
  is above its own ask, and the operator matches such orders instead of
  letting them rest.
- **The sum misses 1 by exactly the spread.** Best YES ask plus best NO ask is
  1 plus the YES spread; best YES bid plus best NO bid is 1 minus it. What
  looked like a comparison of two prices is a measurement of one market's
  spread.
- **Buying both sides costs the spread and two fees.** The fee is charged on
  each purchase and is largest at a price of 0.5 (PF-16). In the markets
  watched it was often larger than the spread.
- **Compare with lessons 1 and 2.** Two V2 pools are separate contracts with
  separate reserves, so their prices can drift apart inside the fee band and a
  transaction can trade one against the other. Here the venue itself does the
  matching between YES and NO as part of every trade. There is no second pool
  left to be out of line.

## What this lesson cannot tell

- It samples every two seconds. A crossed book that the operator resolves
  within milliseconds would not be seen, and would not be reachable by a
  taker either.
- A state of the book cannot be read again later. The numbers above are a
  sample, not a reproducible result; a rerun measures a different window.
- It looks at one market at a time. Several markets whose outcomes exclude
  each other (one winner out of many candidates) are separate books, and the
  operator does not match across them. Whether their YES prices sum to 1 is a
  different question.
- It reads quotes, not trades. It does not show what merges and splits
  actually happen on-chain.
- Merging is a transaction on Polygon and costs gas. That cost is not
  measured here.

## Offline checks

```bash
python3 -m unittest discover -s lessons/07-yes-no-sum
```

Regenerate the figure with `python3 lessons/07-yes-no-sum/figures.py`.
