# Lesson 32: resting orders on Polymarket

A maker can buy YES below the midpoint and still lose money on the fill.
The bid is especially attractive to a seller just as YES gets cheaper.
This lesson uses 30-second, one-minute and three-minute targets to measure
how much of the quoted half-spread survives. Lessons 8 and 18 priced the taker.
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
python3 -B "$L/resting_orders.py" --offline "$L/data/my-window.jsonl.raw" --fills
```

Use a new filename for each window. The JSON lines file contains the selected
markets, book observations and YES trade messages. The adjacent `.raw`
directory holds the public HTTP replies, request attempts and WebSocket
frames. `--offline` reselects the markets and rebuilds the window from these
files. Use `--replay FILE` for an older JSON lines recording.
`--markets`, `--samples` and `--interval` set the
live sample size, number of polls and seconds between polls. A capture needs
the requested number of eligible markets and a continuous stream. If the
stream breaks, keep the partial evidence and start a new window. Use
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
   missing, locked, crossed or one-sided books from placement and marks.
   Track the latest update time even for one-sided, locked or crossed books.
   Reject a book dated earlier than the latest update seen for that market
   or later than its receipt. Skip polls that took longer than one interval,
   including retries. An unchanged book can keep its update time.
   [PF-194](../../docs/protocol-facts.md#pf-194)
4. Count a bid as filled on the first YES taker sale **below** the bid.
   Count an ask on the first YES taker purchase **above** the ask. One
   print must cover the entire minimum size. Both the print time and its local
   receipt time must fall strictly inside the order's lifetime. Replay
   compares the venue's event clock directly with the recorder's clock.
   Use the maker's limit as the fill price. A touch, a smaller print or a
   later print on an already filled side does not trigger a new fill.
   The other side can fill once in the same interval.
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

From 11:32:46.143 to 12:02:46.516 UTC, the recorder sampled 36 YES books
in 61 polls. The last poll supplied marks only. The first 60 produced 4,320
hypothetical orders. Replay counted 26 fills across 14 markets, seven bids
and 19 asks. The file contains 211 YES trade messages. All 211 fall inside
coverage on both the event and receipt clocks. In general, the CLI counts
every trade row in the file, including subscription warm-up and shutdown.

This recording saves one minimum in each market's header entry. Replay used
five shares per order for all 36 markets. The mean opening half-spread across
all 26 fills was 0.23654¢ per YES share, or 1.18269¢ per five-share fill.

| Target after the print | Fills marked | Actual delay to book receipt | Mean spread (¢/share) | Mean markout (¢/share) | Sum (¢/share) |
|---|---:|---:|---:|---:|---:|
| 30 s | 26 of 26 | 31.450–59.737 s | +0.23654 | −0.34808 | **−0.11154** |
| 60 s | 25 of 26 | 61.591–89.371 s | +0.24400 | −0.32200 | **−0.07800** |
| 180 s | 25 of 26 | 181.460–209.424 s | +0.24400 | −0.40800 | **−0.16400** |

![Mean maker value per YES share, 2026-11-30 11:32:46.143–12:02:46.516 UTC. For the 30 s target, books arrived 31.450–59.737 s after the print, giving −0.11154¢ across 26 marked fills. For the 60 s and 180 s targets, the respective receipt ranges were 61.591–89.371 s and 181.460–209.424 s, giving −0.07800¢ and −0.16400¢ across 25 marked fills each.](figures/maker-value.svg)

Each horizon cell below gives the mean **markout / sum** in cents per YES
share. The opening spread width and time to scheduled end are measured at
placement. The same fills are grouped once by full bid–ask width and once
by time.

| Placement group | Orders | Fills | Mean half-spread, all fills | 30 s markout / sum | 60 s markout / sum | 180 s markout / sum |
|---|---:|---:|---:|---:|---:|---:|
| Width ≤0.1¢ | 1,638 | 5 | +0.0500 | −0.1200 / −0.0700 | −0.1000 / −0.0500 | −0.1000 / −0.0500 |
| Width >0.1¢ to 1¢ | 2,244 | 20 | +0.2600 | −0.3950 / −0.1350 | −0.3900 / −0.1300 | −0.4975 / −0.2375 |
| Width >1¢ | 438 | 1 | +0.7000 | −0.5500 / +0.1500 | +0.1500 / +0.8500 | +0.1500 / +0.8500 |
| End within 1 day | 1,560 | 10 | +0.3550 | −0.5650 / −0.2100 | −0.5000 / −0.1450 | −0.7200 / −0.3650 |
| End >1 to 30 days | 1,200 | 10 | +0.1600 | −0.1700 / −0.0100 | −0.1650 / −0.0050 | −0.1650 / −0.0050 |
| End >30 days | 1,560 | 6 | +0.1667 | −0.2833 / −0.1167 | −0.2800 / −0.0900 | −0.2700 / −0.0800 |

The ask fill in market 1193094 at 12:01:46.779 UTC came 59.737 s before
the window ended. It had a 30 s mark only. At the two longer targets, that
left four marked fills in the narrowest width band and five in the longest
end-date band. Their mean opening half-spreads were 0.0500¢ and 0.1900¢.

All 2,196 book observations had two sides and a nonblank hash. No market's
book time went backwards. The batch polls took 218–1,550 ms from first
attempt to receipt. This recording has no separate successful-attempt time
or per-poll minimum. The local receipt timestamp minus the venue event
timestamp ranged from 205 to 664 ms across the 211 trades.

The header at 11:32:43.733 UTC lists the following markets. Market IDs,
condition IDs and YES tokens are each distinct across the 36 entries.
The original Gamma candidate list is unavailable for rerunning selection.

| Scheduled end at discovery | Market IDs in header order within each band |
|---|---|
| Up to 1 day | 3902370, 7266275, 7288834, 6507392, 7266277, 7350617, 7372504, 7150681, 7266279, 7288612, 7261158, 7372505, 4906128 |
| Over 1 through 30 days | 3215008, 3215009, 3215005, 3215007, 3215006, 7294261, 4620900, 7217539, 7217538, 7217546 |
| Over 30 days | 2772241, 559652, 4418549, 2243322, 2243499, 679022, 1193093, 7277654, 1447964, 1193094, 7277464, 679051, 679028 |

## Reading the result

At 11:32:46.552 UTC, market 7217538 had a 1.20¢ ask and a 1.10¢ midpoint.
At 11:32:54.977 a taker bought 100 YES at 1.30¢. The model fills the
five-share ask at 1.20¢. The book for the 30 s target arrived at
11:33:46.523 with a 1.25¢ midpoint. The fill earned 0.10¢ against the
opening midpoint. The midpoint then rose by 0.15¢ against the seller,
leaving −0.05¢ per share.

The mean signed midpoint move erased the opening half-spread at every
target in the replayed window. The positive mean net value for widths over
1¢ came from one fill. The group ending within a day had the largest mean
opening half-spread and the lowest three-minute mean net value. Eight of the
ten fills in the middle end-date band came from market 7217538. The groups
differ in market mix as well as time to scheduled end.

The previous report covered 12:37:05.219–13:07:05.463 UTC on the same day.
It listed 485 file messages and 16 fills from the same sample size of 61
polls across 36 markets. Its three-minute mean was −0.44000¢ on 15 marked
fills. Its recording and Gamma candidate list are missing, so selection,
the in-window message count, individual fills and marks cannot be checked.
The −0.16400¢ above comes from the earlier window. Replaying that file
before and after the freshness fix gave identical per-fill reports.

On 2026-12-01 UTC we replayed the surviving 11:32 recording. All 153
comparisons matched, including the tables, figure labels, worked fill and
clock-shift calculation. The file holds the selected markets and normalized
observations. Neither November 30 window retains the original Gamma
candidate list, HTTP replies or WebSocket frames. The public feeds cannot
return the old polls or the recorder's receipt times. The 12:37 window also
lacks its recording, so its 16 inferred fills, 15 three-minute marks and
−0.44000¢ mean remain unverified.

We saved 32 fresh HTTP replies from Polymarket for the two published lists
of 36 markets, which share 32 IDs. All market, condition and YES token IDs
and scheduled ends in the 11:32 header matched Gamma. One question had
changed wording (4418549). Both lists retained their published end-date
bands. We also saved resolution states and 1,080 in-window chart prices
per list. In the 11:32 window, 57 chart points fell between two polls with
the same book hash, update time and quotes. All 57 matched the midpoint.
[PF-94](../../docs/protocol-facts.md#pf-94) · [PF-95](../../docs/protocol-facts.md#pf-95)

The Data API returned 211 and 485 YES taker fills by settlement time in
the 11:32 and 12:37 windows. Each of the 211 recorded prints matched a
unique settlement hash, market, side and size. Prices matched exactly on
146. For the 100-share buy in 7217538 above, the stream recorded 1.30¢
and the settlement feed returned 1.27916¢. The model uses the stream price.
The 12:37 window has no original message hashes or receipt times to check
against its 485 settlements. Both feeds are from Polymarket.
[PF-193](../../docs/protocol-facts.md#pf-193) · [PF-506](../../docs/protocol-facts.md#pf-506)

## What this lesson cannot tell

The offset between the venue and recorder clocks was never measured. The
205–664 ms differences above include any clock offset as well as the time
to receive the message. The reported delays from a print to a book receipt
also compare these two clocks. In market 1193094 the event timestamp was just
265 ms after local placement. As a sensitivity check, moving all trade
event timestamps 266 ms earlier, with all receipts and books fixed, reduced the fill count from
26 to 25 and the marked counts from 26/25/25 to 25/25/25.

Queue position is unknown. When a trade touches the limit, people ahead of
the hypothetical order might take the entire fill. The trade-through rule
therefore misses some fills a maker could have obtained on a touch. A print
at a worse price is stronger evidence that the taker reached the limit.
Adding the order would change the available depth, and the feeds cannot show
whether it would have arrived in time. Both the fill count and the average
value could differ for a real maker. [PF-193](../../docs/protocol-facts.md#pf-193)

Only direct YES prints count. Buying or selling the complementary token can
also match an order. The model omits those matches. The December 1 check
compared the stream with the Data API. It did not inspect chain receipts.
The clock for time to resolution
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
The stream tests use handmade frames and HTTP replies. They cover a
disconnect before subscription acknowledgement and another after the first
saved poll. Replay rejects an incomplete stream.

With the saved evidence installed, run from the repository root. The SHA-256
of the surviving November 30 recording is
`5b95c048e40980a5238787a0afd11f3b0c9093d34a666b8119ae201270d01ccf`.

```bash
L=lessons/32-resting-orders-on-polymarket
python3 -B "$L/published_audit.py" --offline
python3 -B "$L/figures.py" --offline --output "$L/data/maker-value.svg"
python3 -B "$L/resting_orders.py" --replay "$L/data/observed.jsonl" --fills
python3 -B "$L/historical.py" --offline
python3 -B "$L/resting_orders.py" --offline "$L/data/live/window.jsonl.raw" --fills
sh "$L/data/replay.sh"
```

`data/published/comparison.tsv` lists the published value beside each
recalculated value. `data/history/online.json` lists the 65 differing prices,
the title change and their source files. To repeat the history queries,
run `python3 -B "$L/historical.py"` with the November 30 recording installed.
This command reuses completed requests in `data/history/`. Each request
record names the host, query or body, UTC time, attempt, status and
`Retry-After`. The stored bodies preserve their HTTP content encoding.

The figure reads the target rows from the English table. The figure test
compares these rows with the recording and regenerates the SVG byte for byte.

A separate capture on **2026-12-01, 10:39:12.403–11:09:12.812 UTC**, used
36 markets, 61 polls and a 30 s interval. The file held 276 YES trade
messages. Of 4,210 hypothetical orders, 38 filled. At 30, 60 and 180 s the
model marked 37, 37 and 35 fills. Mean value was +0.00270¢, +0.05541¢ and
−0.05286¢ per share. The recorder saved the Gamma reply, 61 batched book
replies and 294,914 incoming WebSocket frames. The upgrade record kept the
HTTP status and the header used to verify the handshake. The remaining
upgrade headers were discarded. All requests succeeded on their first
attempt. Rebuilding from these files reproduced the JSON lines, compressed
market selection and per-fill output byte for byte.
