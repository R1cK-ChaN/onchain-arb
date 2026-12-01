# Lesson 20: when the YES and NO books disagree

From 12:28:44 to 12:38:43 UTC on November 26, 2026, lesson 7 found a size
difference at one price in nine of 12,227 pairs with matching timestamps
and all four sides present (PF-15). The original report describes one
difference that appeared in two reads two seconds apart. This lesson asks
whether a second public book route sees the same difference.
[Original lesson 7 report](https://github.com/R1cK-ChaN/onchain-arb/blob/2b92c82cbe95d6335e3952a4bf10f634dd65a3e1/lessons/07-yes-no-sum/README.md#observed-on-2026-11-26)

## Run it

From the repository root, record five minutes of public quotes, then replay
the saved window offline.

```bash
python3 lessons/20-mirror-exceptions/mirror.py --duration 300 --interval 4 --min-scans 76 --record session.jsonl
python3 lessons/20-mirror-exceptions/mirror.py --offline session.raw
```

A bare filename goes under this lesson's ignored `data/` directory. Each run
creates a JSONL recording and a sibling `.raw/` directory. Omit `--record`
for a UTC filename. The archive keeps the listing, scans and follow-ups by
host and request. Each attempt records its method, URL, request body, UTC
time, monotonic request interval, HTTP status and `Retry-After`. Decompressing
an `attempt-*.body.gz` file once yields the exact HTTP body, including any
compression applied by the provider. Replay verifies its SHA-256 and runs the
same market selection, book checks and classification. An interruption leaves
a checkpoint at the last fully captured scan. Its replay is marked partial.
During the same Linux boot, `--resume session.jsonl` uses that roster to
finish the remaining scans and observation time in `session-resumed.jsonl`.
The separate segment reports the gap and has its own replayable archive.
`--replay FILE` still reads older JSONL recordings.
`--duration` is the minimum time from the first to the last scan start.
`--interval` sets the target seconds between starts. `--min-scans` also
sets a minimum number of scans when follow-ups run long. The recorder finishes
the last scan and its follow-ups. Each replay prints a row for every
exception, keyed by poll number and market condition ID. On older recordings,
an empty-side summary may omit which sides had quotes. Replay uses the full
trigger books when available and reports a range for any unknown subset count.

## What it does

The script reads Gamma's listing in descending order of 24-hour volume.
It follows pages until it has 50 eligible binary markets with distinct
condition IDs. Each must accept orders and have two valid outcome IDs in
the field for its listed version (PF-14). The recorder skips rows whose
IDs cannot be read or are identical after conversion to strings. The
cohort stays fixed for the whole run. YES and NO mean the first and second
outcomes, including markets where the outcomes have team names.

One batch request reads all 100 outcome books. For each returned pair, the
script compares the mirrored sizes at every price (PF-15). It keeps prices and
sizes as integers in millionths. A missing price has zero size. It records
each outcome's timestamp and hash (PF-14). If any book's hash is missing,
blank or not a string, the recorder discards that response. It compares
only pairs with both books present.
The lesson 7 subset requires equal timestamps. Both books must have bids,
or both must have asks. A pair with three sides can qualify. A YES bid and
its mirrored NO ask alone cannot supply either sum.
[Lesson 7](../07-yes-no-sum/) · [Protocol facts](../../docs/protocol-facts.md)

Any size difference starts seven follow-up rounds before the next full scan.
Each round requests both books in a batch and each book individually. The
target spacing is 400 ms between round starts. Slow responses extend it.
Markets that trigger together share a batch. The recording keeps the full
trigger and follow-up books, the differing levels, and the local start and end
of each request. A missing response leaves a gap. PF-14 describes both routes.
[Protocol facts](../../docs/protocol-facts.md#pf-14)

Each market that triggers in a scan counts once. The same pair of hashes in
another scan can trigger again. The report also counts distinct pairs of
states. The first applicable description below assigns the class.

| Class | Evidence in the follow-up |
|---|---|
| Endpoints disagree | At an originally affected level, the two routes show different sizes for the same token and server timestamp. This can occur across rounds, including a batch trigger and a later single-book read. While following the original discrepancy, a conflicting read can also fall strictly between two reads of an unchanged token state on the other route. |
| Stable mismatch | Both routes return the same mismatched pair in successive follow-up rounds. Each token keeps its hash, timestamp and depth. At least two seconds separate the last reply in the first matching round and the first request in a later matching round. Tracking for this rule stops as soon as either route lacks a book or neither route still sees a difference at any originally affected level. A later recurrence starts no new stability interval for this trigger. |
| One view catches up | The initially older view advances to the leading view's timestamp and mirrors its depth on both routes. The leading view keeps its original state through that round. A later mismatch can occur after this catch-up. |
| Gone on the next read | Both routes show a mirror on the first follow-up round and no later read finds a mismatch in that follow-up. |
| Unresolved | No earlier rule applies. For example, both views can advance together after the routes repeat a discrepancy less than two seconds apart. |

A clear round requires equal outcome timestamps and mirrored levels on each
route. The table times the whole investigation. Its lower bound runs from the
end of the trigger request to the start of the last request showing any
mismatch, or is zero if only the trigger showed a difference. Its upper
bound runs from the start of the trigger request through all replies in
the first clear round after the final mismatch. An earlier
clear can be followed by a discrepancy at a different price. The best-level
count also covers the whole investigation.

The recorder uses a local monotonic clock in nanoseconds. After subtraction,
the report rounds lower bounds down and upper bounds up to whole milliseconds.
For older recordings, each stored millisecond stands for the full millisecond
in which the reading could have occurred.

## Observed on November 30, 2026

The recording ran from 11:54:07.187 to 11:59:10.220 UTC, a wall-clock
span of 303.033 seconds. The first and last scan starts were 300.005 seconds
apart. The 76 scans of 50 markets requested 3,800 pairs. In 29 cases at
least one book was missing. Of the 3,771 complete pairs, 16 had different
timestamps. The other 3,755 had matching timestamps. Of these, 503 lacked
both a bid sum and an ask sum. All 3,252 remaining pairs had all four sides.
Allowing a pair with just one sum added no observations in this window.

Four of the 3,252 pairs in the lesson 7 subset triggered (0.12%). In none
of those four did both routes repeat the original state pair in the same
follow-up round. Across all complete pairs, 19 triggers represented 17
distinct pairs of states. Both routes returned both books in all 133
follow-up rounds. Replay the local cache with `--replay review-window.jsonl`.
Its SHA-256 is `9d614b7ad1bec432b1a8aaa0359e80b22747a285d6066bce5bcd124fcca6cab5`.

![Of 19 triggers in the 11:54 UTC window, 1 was gone on the next read, 4 met the stability rule and 14 remained unresolved.](figures/follow-up-outcomes.svg)

| Class in this window | Triggers | In lesson 7 subset | Touched best | Last mismatch, lower bound (s) | First clear after last mismatch, upper bound (s) | No clear after last mismatch |
|---|---:|---:|---:|---:|---:|---:|
| Gone on next read | 1 | 0 | 0 | 0 | 0.785 | 0 |
| One view caught up | 0 | 0 | 0 | — | — | 0 |
| Stable mismatch | 4 | 0 | 2 | 2.407–2.409 | — | 4 |
| Endpoints disagreed at the affected level under the timing tests | 0 | 0 | 0 | — | — | 0 |
| Unresolved | 14 | 4 | 5 | 0.008–2.408 | 1.154–3.170 | 6 |

For the four stable triggers, the lower bounds measured between matching
follow-up rounds ranged from 2.171 to 2.196 seconds. In 11 investigations
a mismatch appeared after a clear round. Ten ended without a clear round
after their last mismatch.

At detection, three triggers touched the best level and one differed in
best price. Including follow-ups, seven investigations touched the best
level and three showed a best-price difference. In 43 of the 133 rounds
the routes returned different depth for at least one token. None of the
19 investigations met the endpoint-conflict rule at an originally affected level.

## Reading the result

Polls 49 and 50 each triggered on the same two states in the Javokhir
Sindarov chess market. At the best NO ask of 0.13, YES implied 27,466.59
shares and NO showed 27,566.59, a difference of 100 shares. Both routes
returned those states in all seven follow-ups to each scan. The YES and
NO timestamps were `1796039836658` and `1796039836659`. The one-millisecond
difference puts both triggers outside the lesson 7 subset.

At poll 21 in the new window, both books for Soma Bay 2: Kacper
Szymkowiak vs Christopher Papa carried timestamp `1796039727271`. At the
0.31 NO ask, YES implied 502 shares and NO showed 517, a difference of
15 shares. By the first follow-up both routes showed 517 there, although
the single-book reads differed at other prices. In round 3 both routes
returned matched books at timestamp `1796039728609`. The single-book
reads differed again in round 4, at other prices. Those later differences
count toward the last sighting in the table. They cannot show how long
the original 15-share difference lasted.

Two earlier November 30 reports counted only pairs with equal timestamps
and all four sides in their lesson 7 subsets. The 09:12–09:42 UTC window
reported 11 mismatches in 31,849 such pairs (PF-15). The 10:04:43.715–10:09:50.921
UTC window reported two in 3,428. Across its full scan population the latter
report classified three triggers as stable. The new window also shows that
a second route can repeat a discrepancy, with all four stable triggers
outside the timestamp-matched subset. Neither earlier recording was
available to recompute its subset under the current rule.
[09:12 window](https://github.com/R1cK-ChaN/onchain-arb/blob/052e46455cc5c8d7a871cb2dce274b1eb1295a17/lessons/20-mirror-exceptions/README.md#observed-on-november-30-2026) · [10:04 window](https://github.com/R1cK-ChaN/onchain-arb/blob/976120cbb13665f4cfbe75ff24ad35dd6abc7808/lessons/20-mirror-exceptions/README.md#observed-on-november-30-2026)

## What this lesson cannot tell

In the November 30 window from 11:54 to 11:59 UTC, the report counted
3,800 requested pairs over 76 scans, counting each condition ID once per
scan. The first listing page therefore supplied 50 distinct conditions.
On 2026-12-01 UTC we found neither the original listing nor
`review-window.jsonl` in the specified cache or the repository history.
The old recorder retained poll summaries and books for exceptions. The
published checksum alone cannot recover them. All published measurements
are live order-book observations (kind C). We could check the totals against
each other, the figure against the table, and the quotations against the
earlier reports. The 19 triggers, their quoted sizes, hashes, local request
timings and follow-up classes cannot be independently read again. The
original 50-market roster, token IDs and book-hash validity also remain
unverified. The individual comparisons are in `data/published-comparison.tsv`.

We looked up the two names used in the examples. Gamma market 7454116
matched the full Soma Bay 2 title. Gamma and CLOB agreed on its condition,
both token IDs and the outcome order (PF-492). In millionths per share, the
Data API reported payouts of 1,000,000 for Kacper Szymkowiak and 0 for
Christopher Papa at block 98226323,
on November 30 at 13:22:46 UTC (PF-95). Several chess questions named Javokhir
Sindarov. Market 2243499, the championship winner question, also appears in
lesson 32's November 30 roster. Its IDs agreed across both routes. The
abbreviated name in this lesson cannot uniquely identify the original market.
Lesson 32 sampled that candidate ten times during this window. Each best
YES bid was 0.87, which mirrors the published 0.13. Those reads retained
no NO book or sizes, and none had the YES timestamp of polls 49 and 50.
The roster and the ten poll records are in `data/lesson32-overlap.jsonl.gz`.
For these two markets the historical chart returned five in-window points
per token. Two extra chess points fell outside the published millisecond
window. Chart points carry no depth or request timings (PF-94).

Polling can miss a change between requests. The first sighting can come after
the discrepancy began, and follow-ups can end before it clears. Each hash
identifies one outcome's returned state. A shared millisecond timestamp
does not reveal the operator's internal event or processing order. The
public quotes provide neither fills nor trade prices. The November 26
books were also unavailable for replay. A fresh window cannot recover
those book states or establish what caused the nine earlier exceptions.

## Offline checks

Regenerate the figure with `python3 lessons/20-mirror-exceptions/figures.py`.

```bash
python3 -m unittest discover -s lessons/20-mirror-exceptions
python3 -B lessons/20-mirror-exceptions/market_history.py --offline
python3 -B lessons/20-mirror-exceptions/mirror.py --offline fresh.raw
sh lessons/20-mirror-exceptions/data/replay.sh
```

On 2026-12-01, from 10:39:44.428 to 10:44:45.317 UTC, a separate recording
used the same 50-market selection, four-second scan target and seven-round
follow-up. Its 76 scans started 300.292 seconds apart from first to last.
All 3,800 requested pairs were complete. There were nine triggers and nine
distinct state pairs. One mismatch was gone on the next read and eight
remained unresolved. All 63 follow-up rounds returned both books by both
routes. The lesson 7 subset had zero triggers in 3,639 pairs.

The new window used 266 public requests. The historical name, resolution
and chart checks used another eight. All 274 returned HTTP 200 on the first
attempt. These are three services of one provider, Polymarket. The archive
holds one raw body and one request record for each read. To repeat the
historical lookups online with a new archive, run
`python3 lessons/20-mirror-exceptions/market_history.py --archive lessons/20-mirror-exceptions/data/metadata-new.raw`.
Reusing that path continues from the saved replies. With networking blocked,
`replay.sh` rebuilt the full JSONL recording, its report and the historical
market report. All three matched the online files byte for byte.

The tests replay a four-market synthetic recording with network access
blocked. They include three-sided books, unsupported or missing market
versions, null token IDs, and a trigger assigned to the wrong market.
Hand-made rounds check the two-second boundary and a mismatch that
recurs after a clear or a missing book. A simulated clock checks the scan
window. The figure test regenerates the SVG twice and compares its bytes
with the saved file.
