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
   in that order, a two-sided quote and a future scheduled end. Skip later
   rows that repeat an eligible market's ID, condition ID or YES token. Take turns
   drawing the next market by volume from each time band until reaching 36.
   The bands are up to one day, over one through 30 days, and over 30 days.
   Pin the question, market ID, YES identifier and scheduled end at discovery.
   [PF-14](../../docs/protocol-facts.md#pf-14) · [PF-93](../../docs/protocol-facts.md#pf-93)
2. Subscribe to the public trade stream for those YES identifiers. Wait for a
   book from every subscription before starting the clock. Every 30 seconds,
   request all YES books in one batch. Save when the first attempt started,
   when the successful attempt started, and when its response arrived. Keep
   the highest bid and lowest ask with positive size, the book's update time
   and its hash. Recording and replay both skip books without a nonblank
   string hash. Save each YES trade's price, size, taker side, event time
   and local receipt time. A broken stream leaves an incomplete recording
   that replay rejects. [PF-14](../../docs/protocol-facts.md#pf-14) ·
   [PF-193](../../docs/protocol-facts.md#pf-193)
3. At receipt of a valid book, rest one hypothetical bid and one ask at the
   displayed prices, each for the book's minimum order size. Cancel both at
   the earliest of the next poll's **first attempt**, one polling interval,
   or the market's scheduled end. The final poll supplies marks only. Omit
   missing, locked, crossed or one-sided books and polls that took longer
   than one interval, including retries. Reject a book dated after receipt
   or earlier than the latest update already seen for that market. An
   unchanged book can keep its update time. [PF-194](../../docs/protocol-facts.md#pf-194)
4. Count a bid as filled on the first YES taker sale **below** the bid.
   Count an ask on the first YES taker purchase **above** the ask. One
   print must cover the entire minimum size. Both the print time and its
   receipt must fall strictly inside the order's lifetime. Use the maker's
   limit as the fill price. A touch, a smaller print or a later print on an
   already filled side earns nothing in this model. Allow the other side
   to fill once in the same interval.
5. For each horizon, add the delay to the trade time. Take the first poll
   whose **successful attempt** started at or after both that target and
   receipt of the trade. Older recordings have only the first attempt's start,
   so replay uses that time. Use the midpoint only if the book passes the same
   checks, arrives within 1.5 polling intervals of the target, and precedes
   the scheduled end. If this poll lacks a usable book or the window ends,
   leave the mark missing.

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

From 12:37:05.219 to 13:07:05.463 UTC, all 61 polls returned both sides
of all 36 YES books. The 485 YES trade messages implied 16 fills across
eight markets from 4,320 hypothetical orders. Nine fills were bids and
seven were asks. Every book gave a five-share minimum. Across all 16 fills,
the mean half-spread was 0.253125¢ per share, or 1.265625¢ per five-share fill.

| Horizon after the print | Fills marked | Actual delay to book receipt | Mean spread (¢/share) | Mean markout (¢/share) | Sum (¢/share) |
|---|---:|---:|---:|---:|---:|
| 30 s | 15 of 16 | 31.787–56.465 s | +0.23667 | −0.39667 | **−0.16000** |
| 60 s | 15 of 16 | 61.769–86.007 s | +0.23667 | −0.46667 | **−0.23000** |
| 180 s | 15 of 16 | 181.553–206.403 s | +0.23667 | −0.67667 | **−0.44000** |

![In the 2026-11-30 window, the mean opening half-spread on 15 marked fills was +0.23667¢ per YES share. Mean value fell to −0.16000¢ at 30 s, −0.23000¢ at 60 s and −0.44000¢ at 180 s.](figures/maker-value.svg)

Each horizon cell below gives the mean **markout / sum** in cents per YES
share. The opening spread width and time to scheduled end are measured at
placement. The same fills are grouped once by width and once by time.

| Placement group | Orders | Fills | Mean half-spread, all fills | 30 s markout / sum | 60 s markout / sum | 180 s markout / sum |
|---|---:|---:|---:|---:|---:|---:|
| Width ≤0.1¢ | 1,530 | 3 | +0.0500 | −0.0667 / −0.0167 | −0.0500 / 0.0000 | −0.2000 / −0.1500 |
| Width >0.1¢ to 1¢ | 2,334 | 11 | +0.2227 | −0.4900 / −0.2950 | −0.6500 / −0.4550 | −0.8750 / −0.6800 |
| Width >1¢ | 456 | 2 | +0.7250 | −0.4250 / +0.3000 | −0.1750 / +0.5500 | −0.4000 / +0.3250 |
| End within 1 day | 1,560 | 10 | +0.1800 | −0.4200 / −0.2400 | −0.5850 / −0.4050 | −0.7900 / −0.6100 |
| End >1 to 30 days | 1,320 | 6 | +0.3750 | −0.3500 / 0.0000 | −0.2300 / +0.1200 | −0.4500 / −0.1000 |
| End >30 days | 1,440 | 0 | — | — | — | — |

The bid fill in market 6367369 at 13:06:47.594 UTC came less than 30 s
before the window ended. It lacked all three marks. Excluding it left ten
marked fills in the middle width band (mean half-spread 0.1950¢) and five
in the middle end-date band (0.3500¢). The over-30-day band had no fills.

The 2,196 book observations came from 61 batch requests taking 221–1,215 ms.
None required a retry, and no book's update time went backwards. Trade
messages arrived 195–101,013 ms after their event timestamps. For 103 of
the 485 messages, the lag alone was at least the 30 s maximum order lifetime.
Those messages could not count as fills. To replay this window, use
`--replay "$L/data/review-window.jsonl" --fills` in the worktree that
recorded it. The ignored recording's SHA-256 is
`a618cec8607557b56effd8732004f5407a9d202ef5f209bb465510bffc4882db`.

At 12:37:01.859 UTC on 2026-11-30, Gamma returned 100 markets. Repeating
the selection on the cached listing at that timestamp gave the same 36
markets in the same order. The saved header gives each question and YES token.

| Scheduled end at discovery | Gamma market IDs in selection order |
|---|---|
| Up to 1 day | 3902370, 7288834, 7266275, 6507392, 7266277, 7372504, 7350617, 7288612, 7266279, 7288606, 7372505, 7261158, 7288616 |
| Over 1 through 30 days | 3215008, 3215009, 3215005, 3215007, 3215006, 7294261, 4620900, 7217538, 7217539, 6367369, 7217546 |
| Over 30 days | 2772241, 559652, 4418549, 2243322, 2243499, 679022, 1193093, 7277654, 1447964, 1193094, 7277635, 7277464 |

## Reading the result

At 12:41:35.954 UTC, market 6507392 had a 3.60¢ bid and a 3.65¢ midpoint.
At 12:41:44.490 a taker sold 50 YES at 3.50¢. The model fills the five-share
bid at 3.60¢. The book for the 30 s target arrived at 12:42:35.973 with a
3.40¢ midpoint. The maker gained 0.05¢ against the opening midpoint, then
lost 0.25¢ as it fell. That left −0.20¢ per share.

In both this window and the earlier 11:32:46.143–12:02:46.516 UTC window
on 2026-11-30, the mean midpoint move erased the half-spread at all three
horizons. Replaying the earlier window still gives its original three-minute
mean of −0.16400¢ per share. The new window gave −0.44000¢. The earlier
file retained only the selected markets and one minimum size per market, so
its discovery and per-poll minimum sizes cannot be independently rechecked.

In the new window, the mean net value at widths over 1¢ was positive at
each horizon, based on two fills. The group ending
within a day had the lowest three-minute mean in both windows. It had the
largest opening half-spread of the time bands in the earlier window and
the smaller of the two observed means here. Six of its ten fills here came
from market 6507392. The groups differ in market mix as well as time to
scheduled end.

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
The tests also check touch prices, minimum size, delayed and duplicate
prints, expired quotes and missing books. Replacing the five-second book
with a superseded copy leaves the mark missing. A retry starting after the
target can supply the mark even when the first attempt started before it.
The stream tests check both a complete capture of a public trade and a
connection that breaks before the final poll.

In the 2026-11-30 11:32–12:02 UTC recording, all 2,196 books had nonblank
string hashes. The 36 selected markets had distinct market IDs, condition IDs
and YES tokens. The per-fill replay report matched byte for byte after both
fixes. For the 12:37–13:07 UTC window that day, the published table lists
36 distinct market IDs. Its recording was unavailable for checking book
hashes or condition IDs. Neither window's original Gamma listing was
available to rerun selection with the duplicate checks.
