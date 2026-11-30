# Lesson 20: when the YES and NO books disagree

In ten minutes on November 26, 2026, lesson 7 found nine book pairs with a
different size at one price among 12,227 comparable pairs. In one case the
same discrepancy appeared twice, two seconds apart. This lesson asks what a
second observer could have read while the discrepancy was visible.
[Lesson 7](../07-yes-no-sum/)

## Run it

From the repository root, record five minutes of public quotes, then replay
the saved window offline.

```bash
python3 lessons/20-mirror-exceptions/mirror.py --duration 300 --interval 4 --record session.jsonl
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
of each request. A missing response leaves a gap. PF-14 describes both routes.
[Protocol facts](../../docs/protocol-facts.md#pf-14)

Each market that triggers in a scan counts once. The same pair of hashes in
another scan can trigger again. The report also counts distinct pairs of
states. The first applicable description below assigns the class.

| Class | Evidence in the follow-up |
|---|---|
| Endpoints disagree | At an originally affected level, the two routes show different sizes for the same token and server timestamp. This can occur across rounds, including a batch trigger and a later single-book read. While following the original discrepancy, a conflicting read can also fall strictly between two reads of an unchanged token state on the other route. |
| Stable mismatch | Both routes return the same mismatched pair in successive follow-up rounds. Each token has the same hash, timestamp and depth in those replies. At least two seconds separate the last reply in the first matching round and the first request in a later matching round. |
| One view catches up | The initially older view advances to the leading view's timestamp and mirrors its depth on both routes. The leading view keeps its original state through that round. A later mismatch can occur after this catch-up. |
| Gone on the next read | Both routes show a mirror on the first follow-up round and no later read finds a mismatch in that follow-up. |
| Unresolved | No earlier rule applies. For example, both views can advance together after the routes repeat a discrepancy less than two seconds apart. |

A clear round requires equal outcome timestamps and mirrored levels on each
route. The table times the whole investigation. Its lower bound runs from the
end of the trigger request to the start of the last request showing any
mismatch. Its upper bound runs from the start of the trigger request through
all replies in the first clear round after the final mismatch. An earlier
clear can be followed by a discrepancy at a different price. The best-level
count also covers the whole investigation.

The recorder uses a local monotonic clock in nanoseconds. After subtraction,
the report rounds lower bounds down and upper bounds up to whole milliseconds.
For older recordings, each stored millisecond stands for the full millisecond
in which the reading could have occurred.

## Observed on November 30, 2026

The 50-market recording ran from 10:04:43.715 to 10:09:50.921 UTC. The
first and last scan starts were 304.006 seconds apart. All 77 scans returned
both books for every market, giving 3,850 complete pairs. Of those, 22 had
unequal timestamps and 403 had an empty side. Three met both conditions.
That leaves 3,428 same-timestamp pairs with nonempty sides, the lesson 7
subset. Two of those pairs triggered a follow-up. Neither original state
pair was reproduced on both routes in the same follow-up round.

Across all pairs, 21 triggers represented 20 distinct pairs of states. Both
routes returned both books in all 147 follow-up rounds. The recording is
cached as `data/audit-window.jsonl` (SHA-256
`76c4011bce8c249b1ab3e6fbd867341805913e3e1389fa0c153fba2bb1e50590`).

![Of 21 triggers in the November 30 window, 3 were gone on the next read, 3 met the two-second stability rule, and 15 remained unresolved.](figures/follow-up-outcomes.svg)

| Class in this window | Triggers | In lesson 7 subset | Touched best | Last mismatch, lower bound (s) | First clear after last mismatch, upper bound (s) | No clear after last mismatch |
|---|---:|---:|---:|---:|---:|---:|
| Gone on next read | 3 | 0 | 0 | 0 | 0.560–0.814 | 0 |
| One view caught up | 0 | 0 | 0 | — | — | 0 |
| Stable mismatch | 3 | 0 | 0 | 2.407–2.411 | — | 3 |
| Endpoints disagreed at the affected level under the timing tests | 0 | 0 | 0 | — | — | 0 |
| Unresolved | 15 | 2 | 6 | 0.009–2.440 | 1.037–3.287 | 5 |

The time columns give the range of bounds measured from the trigger. In
the three stable cases, the separate interval supported by both routes
ranged from 2.120 to 2.185 seconds. In 13 investigations, a mismatch
appeared after a clear round. Eight investigations ended without a clear
round after the final mismatch.

One trigger touched the best level and differed in best price at detection.
Counting follow-ups, six investigations touched the best level and three
showed a best-price difference. In 52 of the 147 rounds the routes returned
different depth for at least one token. None of the 21 investigations met
the endpoint-conflict rule at an originally affected price.

## Reading the result

Polls 3 and 4 show why triggers and distinct states are counted separately.
In the Riemann Hypothesis market, YES implied 91,564.69 shares at the 0.99 NO
ask. NO showed 91,559.69, a difference of 5 shares. The YES and NO timestamps
were 1796033090730 and 1796033090738. Both routes returned those same states
in all seven follow-ups to poll 3. From the end of the first matching round
to the start of the seventh, at least 2.120 seconds elapsed.

Poll 4 detected the same pair of hashes again. By its first follow-up, both
tokens had advanced to timestamp 1796033095957 and both routes showed a
mirror. All replies in that round arrived within 0.560 seconds of the
trigger request. Both tokens had changed, so this reading cannot identify
which side accounted for the earlier five-share difference.

The earlier November 30 window (09:12:20.910–09:42:23.672 UTC) illustrates
why the starting observation matters. At poll 515 both routes
repeated the original mismatch in five follow-up rounds. The published
2.026 seconds included the initial batch-only read. The audit measured
1.750 seconds from the end of the first matching round to the start of the
fifth, using the old recording's millisecond readings. The repeated quotes
fall short of the two-second threshold. The full earlier recording was
unavailable for reclassification. On the new five-minute window, the old
and corrected rules assigned all 21 triggers to the same classes.

## What this lesson cannot tell

Polling can miss a change between requests. The first sighting can come after
the discrepancy began, and a follow-up can end before it clears. A hash
identifies one outcome's returned state. The two outcomes have separate
hashes. A shared millisecond timestamp does not identify the operator's
internal event or its processing order. The public quotes contain no history
of how the operator updated each view. They also give no fill or trade price
for these observations. The November 26 books cannot be queried at their old
states. The November 30 follow-ups show which discrepancies a second public route
repeated. They do not identify the cause of the nine earlier exceptions.

## Offline checks

Regenerate the figure with `python3 lessons/20-mirror-exceptions/figures.py`.

```bash
python3 -m unittest discover -s lessons/20-mirror-exceptions
```

The tests replay a four-market synthetic recording with network access
blocked. Other hand-made cases exercise a single matching round, a
same-timestamp conflict across rounds, a catch-up followed by a mismatch
at another price, and the millisecond boundary of the two-second rule.
