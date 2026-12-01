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

The default requests 20 markets and polls 30 times at two-second intervals.
Each run saves the listing pages and book batches under `data/`. Use
`--run NAME` to name a run. After an interruption, repeat the command with
the same name to reuse completed requests. A gap between polls remains part
of that run's time window. The following command requests 50 markets for
about ten minutes.

```bash
python3 lessons/07-yes-no-sum/yes_no.py --markets 50 --polls 300
```

## What it does

1. Reads the listing in descending order of 24-hour volume until enough
   eligible markets are found or the listing ends. Each market must accept
   orders and list two distinct outcome IDs for its supported version
   (PF-14). The script ignores leading zeros when comparing decimal IDs.
   YES and NO here mean the first and second outcomes, including markets
   that use team names.
2. Reads all selected books in one batch per poll. It compares the two books
   of a market only when both have a nonblank state hash and the same millisecond
   timestamp (PF-14). Within each market, the timestamp and both hashes
   identify a distinct pair state.
3. Uses only price levels with positive size. It adds the two best asks
   whenever both exist, and does the same for bids.
   It compares each sum with 1 pUSD. When both sums exist it also compares
   their distance from 1 with the YES spread. Each poll counts once per
   market, including repeated states.
4. For pairs with at least one sum, it tests the mirror at every level.
   It takes the size of the YES bids at `p` as the predicted size of the
   NO asks at `1 - p` and compares it with the displayed size. It checks
   YES asks against NO bids the same way (PF-15).
5. Estimates the cost of buying and merging 100 pairs only when each best
   ask offers at least 100 shares and the market's fee rate is known.
   The rate comes from the listing at the start of the window. Markets with
   fees disabled use zero. A missing or unsupported fee schedule on a
   fee-enabled market leaves its cost unknown. The model floors each leg's
   fee to a 0.00001 USDC step (10 micro-USDC). It values 1 USDC at 1 pUSD
   to add the two fees to the amount paid above 100 pUSD (PF-16).
   Shallower quotes still count in the per-pair price statistics.

Prices, sizes and fee rates are read in millionths. Amounts are calculated
with integers. Protocol sources are in [docs/protocol-facts.md](../../docs/protocol-facts.md).

## Observed on 2026-11-30

From 11:45:35 to 11:46:33 UTC, we read 20 markets in 30 batches at a target
interval of two seconds.

| Book pairs in this window | Count |
|---|---:|
| Requested | 600 |
| Missing book or state identifier | 0 |
| Different timestamps | 1 |
| Same timestamp, neither sum available | 116 |
| At least one sum available | 483 |
| Distinct pair states among those 483 observations | 199 |
| Best asks summed to less than 1 pUSD | 0 of 483 with both asks |
| Best bids summed to more than 1 pUSD | 0 of 483 with both bids |
| Both sums differed from 1 by exactly the YES spread | 483 of 483 with both sums |
| NO prices and sizes matched the flipped YES book at every level | 483 of 483 measured |

Of the 483 observations with both sums, 284 repeated a previously seen pair
state. Counting each observation, the median YES spread was 0.001 pUSD.
The 90th percentile and the widest spread were both 0.010 pUSD.

![Across 483 observations with both sums, the bid sum was one YES spread below 1 pUSD and the ask sum was one spread above. The median, 90th percentile and widest spreads were 0.001, 0.010 and 0.010 pUSD.](figures/quote-spreads.svg)

Of the 483 observations with both asks, 43 had fewer than 100 shares at
one or both best asks. The other 440 had enough shares and a known rate.
The table uses those 440 quotes for 100 pairs each.

| Estimated cost at the two best asks | Median | 90th percentile | Maximum |
|---|---:|---:|---:|
| Paid above 100 pUSD (pUSD) | 0.10000 | 1.00000 | 1.00000 |
| Two taker fees (USDC) | 0.04969 | 2.38950 | 2.47950 |
| Loss after merging at the assumed parity, before gas (pUSD) | 0.23148 | 3.38950 | 3.47950 |

The smallest estimated loss was 0.10298 pUSD. Each loss was computed from
the prices and fees in the same observation before ranking the results.

## Reading the result

In a mirrored book, the best NO ask is the complement of the best YES bid
(PF-15). Buying one of each at the asks therefore costs 1 pUSD plus the
YES spread. Selling one of each at the bids gives 1 pUSD minus that spread.
This explains both sums in all 483 observations from the 11:45 UTC window.
Two V2 pools in lessons 1 and 2 have separate reserves. Here the two prices
reflect complementary orders in the same market.

The earlier November 30 window (09:45:27–09:46:26 UTC) reported the same
price relation in all 568 observations with both sums. One deeper level
differed in size. The NO ask at 0.910 pUSD showed 1,060 shares. The YES
book predicted 560, a difference of 500 shares. The best NO ask was
0.750 pUSD. The median estimated 100-pair loss was 0.50693 pUSD in that
window and 0.23148 pUSD in the 11:45 UTC window.

The November 26 window (12:28:44–12:38:43 UTC, 50 markets) also recorded
no crossing among 12,227 four-sided observations. It counted 5,518 distinct
states using only the YES timestamp and hash. The median 100-pair loss was
1.23 pUSD in a sample that included 3,152 observations with insufficient
depth at the best asks. The raw books from these two earlier windows were
unavailable for a like-for-like replay.

## What this lesson cannot tell

- Two-second snapshots can miss quotes between polls. Displayed size
  does not establish whether both purchases would fill at those prices.
  The lesson checks neither trades nor on-chain merges.
- If a best ask is too small, buying 100 pairs may take several price
  levels. Those quotes have no 100-pair cost estimate in this lesson.
- PF-16 specifies fee precision and leaves the rounding direction above
  the minimum open. We did not check settlement rounding, the USDC/pUSD
  exchange rate or the gas cost of a merge.
- On 2026-12-01 UTC we checked the lesson's Git history and the original
  cache location. We found no raw listing or books for the November 26
  window or either November 30 window. The reports give no market names,
  condition IDs, token IDs or pinned block for these samples. We could not
  match them to historical market metadata, outcomes or trades. The old
  ranking, book states, fee inputs and all statistics derived from them
  cannot be read again. In particular, the 11:45 UTC summary gives no
  individual sizes for its 43 shallow ask pairs. We cannot check whether
  zero-size levels affected prices or depth. The original requests and
  rate-limit headers are also missing.
- Each comparison concerns one binary market. It does not test whether
  prices across several markets with mutually exclusive outcomes sum to 1.

## Offline checks

The published summaries still allow arithmetic checks. In the November 30
11:45 UTC window, `0 + 1 + 116 + 483 = 600`, `483 − 199 = 284` repeats
and `483 − 440 = 43` shallow quotes. At 09:45 UTC the reported size
difference was `1,060 − 560 = 500` shares. The November 26 report counted
`12,227 − 9,075 = 3,152` shallow quotes. The figure draws the published
spread values from constants in `figures.py`. These checks use the summaries
alone.

**Separate samples, 2026-12-01 UTC.** We used the two published settings
with a two-second target interval and the current depth and fee checks.
The first run started with an empty `data/` directory. The second used its
own empty run directory. Both read Polymarket's Gamma listing and CLOB
books. Each row below describes its own window.

| UTC book requests | Markets × polls | Requested pairs | Both sums | Full mirrors | Ask / bid crossings | Priced at 100 pairs | Median loss before gas (pUSD) |
|---|---:|---:|---:|---:|---:|---:|---:|
| 10:42:34–10:43:33 | 20 × 30 | 600 | 569 | 568 | 0 / 0 | 425 | 0.22933 |
| 10:43:54–10:53:53 | 50 × 300 | 15,000 | 14,345 | 14,342 | 0 / 0 | 8,713 | 0.34213 |

Polymarket supplied both feeds. All 332 requests (2 listing pages and 330
book batches) returned HTTP 200 on the first attempt. Offline replay made
no network requests and reproduced both online reports byte for byte.

Each run's `run.json` gives its sampling settings. Under
`raw/<provider>/<request>/`, `request.json` records the method, query or
token list and each attempt's UTC times, HTTP status and `Retry-After`.
The `.body.gz` files preserve the response bytes. Replay checks the request
and body digest, selects the markets again, then recomputes each book
comparison and the fee and loss distributions. Run these commands from
the repository root.

```bash
L=lessons/07-yes-no-sum
python3 -B -m unittest discover -s "$L"
python3 -B "$L/yes_no.py" --offline --run 20261201-short
python3 -B "$L/yes_no.py" --offline --run 20261201-long
sh "$L/data/replay.sh"
```

The shell script compares both reports with the online output using
`cmp`. The unit tests use hand-made replies and also check that the figure
generator produces the published SVG byte for byte.
