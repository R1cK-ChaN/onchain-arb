# Lesson 20: when the YES and NO books disagree

In ten minutes on November 26, 2026, lesson 7 found nine book pairs with a
different size at one price among 12,227 comparable pairs. In one case the
same discrepancy appeared twice, two seconds apart. This lesson asks what a
second observer could have read while the discrepancy was visible.
[Lesson 7](../07-yes-no-sum/)

## Run it

From the repository root, record half an hour of public quotes, then read
the same window offline.

```bash
python3 lessons/20-mirror-exceptions/mirror.py --record session.jsonl
python3 lessons/20-mirror-exceptions/mirror.py --replay session.jsonl
```

A bare filename goes under this lesson's ignored `data/` directory. The
recorder creates a new file on each run. Omit `--record` for a UTC filename.
`--duration` and `--interval` take seconds. Each replay prints a row for
every exception, keyed by poll number and market condition ID.

## What it does

The script picks the first 50 eligible binary markets in Gamma's descending
24-hour volume ranking, as in lesson 7. It keeps those markets for the whole
run. YES and NO mean the first and second outcomes, including markets where
the outcomes have team names.

One batch request reads all 100 outcome books. For each returned pair, the
script compares the mirrored sizes at every price (PF-15). It keeps prices and
sizes as integers in millionths. A missing price has zero size. It records
each outcome's timestamp and hash (PF-14). It checks pairs with unequal
timestamps and books with an empty side too, and reports the lesson 7 subset
separately. [Protocol facts](../../docs/protocol-facts.md)

Any size difference starts seven follow-up rounds before the next full scan.
Each round requests both books in a batch and each book individually. The
target spacing is 400 ms between round starts. Slow responses extend it.
Markets that trigger together share a batch. The recording keeps the full
trigger and follow-up books, the differing levels, and the local start and end
of each request. A missing response leaves a gap. [Single-book request](https://docs.polymarket.com/api-reference/market-data/get-order-book.md)

Each market that triggers in a scan counts once. The same pair of hashes in
another scan can trigger again. The report also counts distinct pairs of
states. The first applicable description below assigns the class.

| Class | Evidence in the follow-up |
|---|---|
| Endpoints disagree | The two routes return different sizes for the same token at an affected level and the same server timestamp. A second test accepts a conflicting read strictly between two reads from the other route that repeat the same token state. |
| Stable mismatch | Both routes repeatedly return the same mismatched pair, with each token's hash, timestamp and depth unchanged across at least two seconds. |
| One view catches up | The initially older view advances to the leading view's timestamp and matches its depth on both routes. The leading view keeps its original state through that read. |
| Gone on the next read | Both routes show a mirror on the first follow-up round and no later read finds a mismatch in that follow-up. |
| Unresolved | The reads establish none of the above. For example, both views may advance together after a discrepancy that persisted for less than two seconds. |

A clear round requires equal outcome timestamps and mirrored levels on each
route. The report measures elapsed time from detection. The last sighting gives
a lower bound, from the end of the trigger request to the start of a request
that still saw a mismatch. The first clear round after the last mismatch gives
an upper bound, from the start of the trigger request through both replies.
Times use the local monotonic clock at millisecond resolution. These bounds
cover sightings in one investigation. A mismatch can disappear and return.
The tests for a cause use the originally affected prices. The best-price
column checks all sightings in the investigation.

## Observed on November 30, 2026

The 50-market recording ran from 09:12:20.910 to 09:42:23.672 UTC.
The first and last scan starts were 1,802.189 seconds apart. The 714 scans
requested 35,700 market pairs. In 612 cases at least one book was missing.
Among the 35,088 complete pairs, 143 had unequal timestamps and 3,096 had
an empty side. The 145 triggers represented 120 distinct pairs of states.
All 1,015 follow-up rounds returned both books through both routes.

![Of 145 YES/NO mirror mismatches detected in the November 30, 2026 recording, 79 remained unresolved, 33 were gone on the next read, 31 were stable, and one view caught up in 2. No endpoint conflict at an affected price met the timing tests.](figures/follow-up-outcomes.svg)

| Class in this window | Triggers | In lesson 7 subset | Touched best | Last mismatch seen, seconds | First clear by, seconds | No clear seen |
|---|---:|---:|---:|---:|---:|---:|
| Gone on next read | 33 | 1 | 5 | 0 | 0.523–5.101 | 0 |
| One view caught up | 2 | 0 | 0 | 0 | 0.819–1.629 | 0 |
| Stable mismatch | 31 | 1 | 0 | 2.010–6.874 | 3.069–11.110 | 25 |
| Endpoints disagreed at the affected level under the timing tests | 0 | 0 | 0 | — | — | 0 |
| Unresolved | 79 | 9 | 34 | 0.007–9.037 | 1.030–14.932 | 20 |

The time columns give the range of bounds across investigations. Zero means
only the trigger showed the mismatch. In 47 unresolved investigations, a
clear round was followed by another mismatch. At detection, 16 of the 145
touched the best level and one changed the best price. Counting the follow-up
reads as well, 39 touched the best level and nine changed the best price.

The subset comparable to lesson 7 had 11 exceptions in 31,849 same-timestamp
pairs with nonempty sides. In all 11 the initial discrepancy was the size at
one price. One touched the best level. Both routes reproduced the original
pair of hashes and sizes in five of the 11.

One market explains much of the stable count. Fourteen consecutive scans of
the Sindarov chess market (polls 182–195) returned the same pair of hashes
and the same 2,900-share difference at the 0.11 NO bid. The first and last
sightings were at least 51.895 seconds apart. The two token timestamps were
one millisecond apart. Across this run the 31 stable classifications involved
11 distinct pairs of book states.

## Reading the result

Poll 515 reproduced the pattern that lesson 7 left open. At server timestamp
1796031164978, the H200 rental price market showed 17,942.62 shares at the
0.28 NO ask. The YES book implied 15,172.62. The next five rounds returned
both original hashes and the same sizes through both routes. The unchanged
reads spanned at least 2.026 seconds. A client reading the two tokens a
moment apart cannot by itself explain this result. The public service was
repeatedly serving a mismatched pair with a shared timestamp.

At poll 427 the NO view was 61 ms older than YES. It lacked 20 shares at
the 0.87 NO bid. Both routes then returned those 20 shares and the newer
timestamp, 1796030956249. YES kept its hash and its full depth. Both
replies arrived within 819 ms of the trigger request. One side catching
up to a still-standing quote accounts for this case.

Poll 37 shows why that explanation cannot be extended to all the exceptions.
Both views already carried timestamp 1796030031022. At the 0.121 NO bid,
YES implied 10,652.89 shares and NO showed 9,000. Both routes returned the
original pair of hashes and sizes again. At timestamp 1796030033986 both
showed 1,652.89 shares. Each view had moved to a third size, so the later
agreement cannot identify either original size as the correct one.

Across this window the routes returned different depth for at least one
token in 179 of 1,015 follow-up rounds. None of the 145 investigations
showed a route conflict at an originally affected level under the timing
tests. Ordinary market updates during the separate requests can yield
different snapshots. The recording supplies evidence for a temporarily
older view in two cases and for repeatable public quote discrepancies in
others. It leaves open how the operator generated or cached those views.

## What this lesson cannot tell

Polling can miss a change between requests. The first sighting can come after
the discrepancy began, and a follow-up can end before it clears. A hash
identifies one outcome's returned state. The two outcomes have separate
hashes. A shared millisecond timestamp does not identify the operator's
internal event or its processing order. The public quotes contain no history
of how the operator updated each view. They also give no fill or trade price
for these observations. The November 26 books cannot be queried at their old
states. The November 30 evidence narrows the explanations for the same
pattern, but cannot assign a cause to each of the earlier nine pairs.

## Offline checks

Regenerate the figure with `python3 lessons/20-mirror-exceptions/figures.py`.

```bash
python3 -m unittest discover -s lessons/20-mirror-exceptions
```

The tests write a hand-made recording with one example of each named pattern
and replay it with network access blocked. Its four cases are test inputs.
