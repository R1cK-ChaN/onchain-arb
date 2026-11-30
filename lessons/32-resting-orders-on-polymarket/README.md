# Lesson 32: resting orders on Polymarket

A maker can buy YES below the midpoint and still lose money on the fill.
The bid is especially attractive to a seller just as YES gets cheaper.
This lesson measures how much of the quoted half-spread survives the next
30 seconds, one minute and three minutes. Lessons 8 and 18 priced the taker.
Lesson 6 asked a related question about a pool that trades at a stale price.
No order was placed. [Lesson 8](../08-outcome-sum/README.md) ·
[Lesson 18](../18-fee-band-by-category/README.md) ·
[Lesson 6](../06-pool-vs-exchange/README.md)

## Run it

From the repository root, use Python 3.10 or later. The recorder uses the
standard library and public endpoints. The default run takes about 30 minutes.

```bash
L=lessons/32-resting-orders-on-polymarket
python3 "$L/resting_orders.py" --record "$L/data/my-window.jsonl"
python3 "$L/resting_orders.py" --replay "$L/data/my-window.jsonl" --fills
```

Use a new filename for each window. The JSON lines file contains the selected
markets, book observations and YES trade messages. New captures also save the
market selection fields in a compressed file beside the recording. Replay
reads only the JSON lines. `--markets`, `--samples` and `--interval` set the
live sample size, number of polls and seconds between polls. Use
`--horizons 30 60 180` to set the delays in seconds on either run.

## What it does

1. Request up to 500 active, open Gamma markets ordered by 24-hour volume.
   Keep markets accepting orders, with a book enabled, the labels Yes and No
   in that order, a two-sided quote and a future scheduled end. Take turns
   drawing the next market by volume from each time band until reaching 36.
   The bands are up to one day, over one through 30 days, and over 30 days.
   Pin the question, market ID, YES identifier and scheduled end at discovery.
   [PF-14](../../docs/protocol-facts.md#pf-14) · [PF-93](../../docs/protocol-facts.md#pf-93)
2. Subscribe to the public trade stream for those YES identifiers. Wait for a
   book from every subscription before starting the clock. Every 30 seconds,
   request all YES books in one batch. Save the request and receipt times,
   the highest bid and lowest ask with positive size, the book's update time
   and its hash. Save each YES trade's price, size, taker side, event time
   and local receipt time. A broken stream leaves an incomplete recording
   that replay rejects. [PF-14](../../docs/protocol-facts.md#pf-14) ·
   [PF-193](../../docs/protocol-facts.md#pf-193)
3. At receipt of a valid book, rest one hypothetical bid and one ask at the
   displayed prices, each for the book's minimum order size. Cancel both at
   the earliest of the next poll's **request**, one polling interval, or the
   market's scheduled end. The final poll supplies marks only. Omit a
   missing, locked, crossed or one-sided book, a book dated after receipt, or
   a request that took longer than one interval. [PF-194](../../docs/protocol-facts.md#pf-194)
4. Count a bid as filled on the first YES taker sale **below** the bid.
   Count an ask on the first YES taker purchase **above** the ask. One
   print must cover the entire minimum size. Both the print time and its
   receipt must fall strictly inside the order's lifetime. Use the maker's
   limit as the fill price. A touch, a smaller print or a later print on an
   already filled side earns nothing in this model. Allow the other side
   to fill once in the same interval.
5. For each horizon take the first book request starting at or after the
   trade time plus the delay, and at or after receipt of the trade. Use its
   midpoint only if the book passes the same checks, arrives within 1.5
   polling intervals of the target, and precedes the scheduled end. Keep
   a missing mark missing, including at the right edge of the recording.

Let `P` be the maker's limit, `M0` the midpoint at placement and `Mh` the
later midpoint. Set `s = +1` for a bid fill and `−1` for an ask fill.
The **spread earned** per share is `s × (M0 − P)`, half the opening spread.
The **markout** column measures the signed midpoint move, `s × (Mh − M0)`.
Their **sum** is the value of the fill at the later midpoint, `s × (Mh − P)`.
Prices and quantities use integer millionths. Adding the bid and ask retains
twice the midpoint, so a half-unit survives the subtraction. The report
converts to cents of pUSD per YES share for display. It weights each fill
equally. Each horizon's three means use exactly the fills with a mark at that
horizon. The all-fill spread also covers fills with no later mark.

## Observed on 2026-11-30

From 11:32:46.143 to 12:02:46.516 UTC, all 61 polls returned both sides
of all 36 YES books. The 211 YES trade messages implied 26 fills across
14 markets, from 4,320 hypothetical orders. Seven fills were bids and 19
were asks. Every order was for five shares. The mean half-spread was
0.23654¢ per share across all 26 fills, or 1.18269¢ per five-share fill.

| Horizon after the print | Fills marked | Actual delay to book receipt | Mean spread (¢/share) | Mean markout (¢/share) | Sum (¢/share) |
|---|---:|---:|---:|---:|---:|
| 30 s | 26 of 26 | 31.450–59.737 s | +0.23654 | −0.34808 | **−0.11154** |
| 60 s | 25 of 26 | 61.591–89.371 s | +0.24400 | −0.32200 | **−0.07800** |
| 180 s | 25 of 26 | 181.460–209.424 s | +0.24400 | −0.40800 | **−0.16400** |

![In the 2026-11-30 window, the mean markout more than erased the opening half-spread. Mean value per YES share was −0.11154¢ at 30 s, −0.07800¢ at 60 s and −0.16400¢ at 180 s.](figures/maker-value.svg)

Each horizon cell below gives the mean **markout / sum** in cents per YES
share. The opening spread width and time to scheduled end are measured at
placement. The same fills are grouped once by width and once by time.

| Placement group | Orders | Fills | Mean half-spread, all fills | 30 s markout / sum | 60 s markout / sum | 180 s markout / sum |
|---|---:|---:|---:|---:|---:|---:|
| Width ≤0.1¢ | 1,638 | 5 | +0.0500 | −0.1200 / −0.0700 | −0.1000 / −0.0500 | −0.1000 / −0.0500 |
| Width >0.1¢ to 1¢ | 2,244 | 20 | +0.2600 | −0.3950 / −0.1350 | −0.3900 / −0.1300 | −0.4975 / −0.2375 |
| Width >1¢ | 438 | 1 | +0.7000 | −0.5500 / +0.1500 | +0.1500 / +0.8500 | +0.1500 / +0.8500 |
| End within 1 day | 1,560 | 10 | +0.3550 | −0.5650 / −0.2100 | −0.5000 / −0.1450 | −0.7200 / −0.3650 |
| End >1 to 30 days | 1,200 | 10 | +0.1600 | −0.1700 / −0.0100 | −0.1650 / −0.0050 | −0.1650 / −0.0050 |
| End >30 days | 1,560 | 6 | +0.1667 | −0.2833 / −0.1167 | −0.2800 / −0.0900 | −0.2700 / −0.0800 |

One fill at a width of 0.1¢ with over 30 days left had no 60 s or 180 s
mark before the recording ended. At those horizons the narrowest group
had four marked fills and the furthest-dated group had five. The latter's
mean half-spread on the five marked fills was 0.1900¢. All other fills
had all three marks.

The 2,196 book observations came from 61 batch requests taking 218–1,550 ms.
Trade messages arrived 205–664 ms after their event timestamps. To replay
this window, use `--replay "$L/data/observed.jsonl" --fills` in the worktree
that recorded it. The ignored recording's SHA-256 is
`5b95c048e40980a5238787a0afd11f3b0c9093d34a666b8119ae201270d01ccf`.

Gamma discovery at 11:32:43.733 UTC on 2026-11-30 selected the markets below.
The middle band had ten eligible markets in the listing. The other bands
supplied thirteen each. The saved header gives the question and YES token
for every market. This recording retains the selected cohort. The full
discovery listing for this particular read was not saved.

| Scheduled end at discovery | Gamma market IDs in selection order |
|---|---|
| Up to 1 day | 3902370, 7266275, 7288834, 6507392, 7266277, 7350617, 7372504, 7150681, 7266279, 7288612, 7261158, 7372505, 4906128 |
| Over 1 through 30 days | 3215008, 3215009, 3215005, 3215007, 3215006, 7294261, 4620900, 7217539, 7217538, 7217546 |
| Over 30 days | 2772241, 559652, 4418549, 2243322, 2243499, 679022, 1193093, 7277654, 1447964, 1193094, 7277464, 679051, 679028 |

## Reading the result

The first fill shows how a maker can lose the spread. At 11:32:46.552 UTC,
market 7217538 had a 1.10¢ midpoint and a 1.20¢ ask. At 11:32:54.977 a
taker bought 100 YES at 1.30¢. The rule fills the five-share ask at 1.20¢.
The first book for the 30 s target arrived at 11:33:46.523 with a 1.25¢
midpoint. Selling 0.10¢ above the starting midpoint earned less than the
0.15¢ rise cost the seller. The sum was −0.05¢ per share.

Across the window the price moved against the inferred maker by more than
the average half-spread at all three horizons. The group over 1¢ kept a
positive sum, but it supplied only one fill. The group ending within a day
earned the largest half-spread of the three time bands and had the most
negative three-minute sum. Eight of the ten fills in the middle time band
came from one market, the Musk tweet-count question in the example. These
group differences describe the sampled fills. They do not isolate an
effect of time to resolution from market mix.

## What this lesson cannot tell

Queue position is unknown. When a trade touches the limit, people ahead of
the hypothetical order might take the entire fill. The trade-through rule
therefore misses some fills a maker could have obtained on a touch. A print
at a worse price is stronger evidence that the taker reached the limit.
Adding the order would change the available depth, and the feeds cannot show
whether it would have arrived in time. Both the fill count and the average
value could differ for a real maker. [PF-193](../../docs/protocol-facts.md#pf-193)

Only direct YES prints count. Buying or selling the complementary token can
also match an order. The recorder neither reconstructs those matches nor
checks trade messages against settlements. The clock for time to resolution
is the scheduled end in Gamma. Actual resolution can come later. Midpoints
value open inventory. Liquidating that inventory would require an executable
price and size. The measurement omits maker rebates, rewards and inventory
funding. Makers pay no trading fee. [PF-13](../../docs/protocol-facts.md#pf-13) ·
[PF-16](../../docs/protocol-facts.md#pf-16) · [PF-93](../../docs/protocol-facts.md#pf-93) ·
[PF-95](../../docs/protocol-facts.md#pf-95)

## Offline checks

```bash
L=lessons/32-resting-orders-on-polymarket
python3 "$L/figures.py"
python3 -B -m unittest discover -s "$L" -v
python3 "$L/resting_orders.py" --replay "$L/fixtures/handmade.jsonl" --horizons 5 10 15 --fills
```

The hand-made recording includes a bid, an ask and a late fill whose marks
fall beyond the window. For the first fill's five-second target, the first
qualifying book reads 45¢ bid and 47¢ ask. The maker bought at 49¢ against an opening
midpoint of 50¢. The 1¢ spread and −4¢ move leave −3¢ per share.
The tests also check touch prices, minimum size, delayed prints, duplicate
prints, expired quotes, missing books, interrupted streams and rate-limit
backoff.
