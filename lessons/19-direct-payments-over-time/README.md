# Lesson 19: direct payments over time

How much of a fee recipient's measured income do priority fees leave
unexplained? This lesson records the net balance remainder as new blocks
arrive. It compares the median of the individual block shares with the
remainder's share of total measured income across the window.

## Run it

From the repository root, with Python 3.9+ on Linux or macOS:

```bash
python3 lessons/19-direct-payments-over-time/record.py --blocks 500
python3 lessons/19-direct-payments-over-time/summarize.py
```

The first command writes `data/blocks.jsonl` next to the scripts. The second
reads it offline. A new file starts three blocks behind the head. To begin
with recent history, pass `--start-block N`. Use `--file PATH` to record a
separate window and pass that path to the summarizer as its first argument.
The saved measurements stay local under the repository's ignored `data/`.

These commands record the pinned window below and summarize it. If the
JSONL file is already available, only the last command is needed.

```bash
L=lessons/19-direct-payments-over-time
F="$L/data/26528221-26528284.jsonl"
python3 "$L/record.py" --start-block 26528221 --blocks 64 --file "$F"
python3 "$L/summarize.py" "$F"
```

The SHA-256 of that JSONL file is
`69daf34ca156305edcdfb1e9fc3293d9e50c31d1fc4d9add3142e023f369c3a1`.

Re-run the same recording command after an interruption. The count is the
target length of the file, including existing rows. To extend the window,
increase `--blocks`. The recorder flushes each row to disk, locks the file
against a second writer, and retries a partially written final line. It stops
on a gap, a malformed complete row, or a conflicting block hash. A fork
conflict needs a separate recording of the replacement chain. A height that
still fails measurement after retry gets its own `missing` row with the RPC
or data error. That row stays in the recording and appears in the report.
Both scripts check each measured row against its saved balances and fees.
Older recordings lack `blob_burned`. The summarizer can still read them and
labels their burn as execution-only. It rejects files that mix the two burn
definitions. Use a new `--file` to record combined execution and blob burn.

## What it does

The recorder reads a numbered block, its receipts and the fee recipient's
balances at the parent and child hashes. It requests both balances with
`requireCanonical`. Every receipt must belong to the recorded block. The
receipt hashes must cover the transactions exactly. The recorder checks the
execution gas and blob gas totals separately against the header (PF-236).
It reads up to two adjacent blocks at a time. For a pair, the first
block's closing state is the second block's opening state. If the
recipients differ, one Multicall3 call reads both balances at that shared
hash (PF-22). If they match, it reuses the balance. It batches the other
reads with JSON-RPC and retries a failed pair one height at a time. On a
rate limit it backs off and honors a later retry time given in seconds or
as an HTTP date.

For each block it saves the total execution and blob base fees burned, the
blob part of that total, the priority fees and the following remainder, all
in integer wei.

```text
direct = balance_after - balance_before - priority - withdrawn + recipient_spent
```

As in lesson 5, every sender's blob fee counts toward block burn (PF-6).
`withdrawn` is the ETH credited to this recipient by withdrawals (PF-10).
For transactions signed by the recipient, `recipient_spent` counts fees
actually paid, including blob fees. It adds the top-level value only on
success and only when it goes to a different address (PF-123). The row
retains the balances, deductions, block hashes, raw extraData and its
printable text.
[Lesson 5](../05-paying-for-position/) · [Protocol facts](../../docs/protocol-facts.md)

The report uses two denominators. For the three-way split it uses burn plus
priority plus the remainder. Measured recipient income is priority plus
the remainder. The quartiles give equal weight to each block with positive
measured income. The whole-window share divides the sum of the remainders
by the sum of measured income. The script repeats both calculations for
each distinct extraData text and for each fee-recipient address.

The 95% bootstrap interval uses 2,000 draws, with seed 19. Each draw samples
as many whole blocks as the group contains, with replacement. For each draw
with positive total measured income, it divides the sum of remainders by
that income. The endpoints are the 2.5th and 97.5th percentiles of those
ratios. The report gives the retained count if it discards any draws. A
single-block group or a group with no retained draws has no interval.
Missing blocks have no amounts. Negative remainders stay in the totals.
The concentration calculation ranks blocks
with positive remainders and uses the sum of those remainders as its denominator.

For the zero-remainder check, the default rule selects local-build candidates
from extraData before examining payments. It matches `Nethermind`, a
Geth/Nethermind/Besu/Erigon/Reth name followed by a version, or Geth's
encoded client signature (PF-237). For the encoded signature it checks the
fields in the raw extraData bytes. Literal question marks in the displayed
text can look like the field boundaries.
The report lists the matching labels and every nonzero exception in wei.
`--local-label TEXT` adds an exact label. Client settings were checked on
2026-11-30.
[Nethermind configuration](https://docs.nethermind.io/fundamentals/configuration/#blocksextradata)
· [Geth options](https://geth.ethereum.org/docs/fundamentals/command-line-options)
· [Geth encoding, PF-237](../../docs/protocol-facts.md#pf-237)

## Observed on blocks 26528221–26528284

All 64 consecutive blocks were measured, from 12:54:11 to 13:06:47 UTC on
2026-11-30. Each had positive measured income, so all 2,000 bootstrap draws
were retained. The net remainder was **76.52%** of the window's
3.500812766950308946 ETH of measured recipient income. Its 95% bootstrap
interval was **29.27%–90.65%**. The median block share was **18.81%**.
The middle half of block shares ran from **3.92% to 31.44%**.

| Across the 64 blocks | ETH | Share of the three amounts |
|---|---:|---:|
| Execution and blob base fees burned | 0.432173161694219935 | 10.99% |
| Priority fees | 0.821880453594098612 | 20.90% |
| Net balance remainder | 2.678932313356210334 | 68.11% |

![In blocks 26528221–26528284, the net remainder was 76.52% of measured recipient income, with a 95% bootstrap interval of 29.27%–90.65%. The median block share was 18.81%, and the middle half of block shares spanned 3.92%–31.44%.](figures/direct-share.svg)

Only one producer label appeared in at least ten blocks in this window.
ETH amounts in the label table are rounded to six decimal places.
The three percentage columns use recipient income as the denominator.

| extraData text | Blocks | Burned ETH | Priority ETH | Remainder ETH | Remainder share | Median block share | 95% interval for remainder share |
|---|---:|---:|---:|---:|---:|---:|---:|
| Titan (titanbuilder.xyz) | 35 | 0.259105 | 0.448842 | 0.484357 | 51.90% | 28.21% | 39.20%–62.39% |

Grouping by fee-recipient address gave the same 35 blocks for Titan. The
Builder+ label covered two addresses. The offline report lists all 11
labels and all 14 recipients in this window.

| Fee recipient with the Builder+ label | Blocks | Remainder share of income |
|---|---:|---:|
| `0x6adb3bab5730852eb53987ea89d8e8f16393c200` | 2 | 99.56% |
| `0x15566c4f33a9c279f9d3e1a5bb7589fc5a7158b1` | 1 | 3.04% |

Of the 64 blocks, 58 had a positive remainder and six had exactly zero.
None had a negative remainder. Three blocks matched the default local-build
rule, one by its raw Geth encoding and two by client name and version.
All three had a remainder of exactly zero wei.

## Reading the result

One block can move the whole-window share while having little effect on
the median. Block 26528234 had a net remainder of 2.169485304554326285 ETH,
or 80.98% of all positive remainders in this window. Leaving it out lowers
the whole-window share from 76.52% to 38.31%. The median moves from 18.81%
to 18.66%. The top five blocks contributed 88.99% of positive remainders
and the top ten contributed 94.00%.

Priority fees also affect the window share. Block 26528237 had
0.008629975854200759 ETH in priority fees and a zero remainder. Its fees
increased the denominator. Removing that block alone raises the window
share from 76.52% to 76.71%.

In the previous 500-block window the whole-window share was 41.65% and
the median was 11.70%. Replaying its saved rows with the repaired summarizer
reproduced both values and all 30 zero-remainder candidates. The new
64-block window shows a much larger gap between the two shares, largely
due to block 26528234. The table uses the same income denominator in every
window. Only the first recording excludes blob fees from burn.
[First recording](https://github.com/R1cK-ChaN/onchain-arb/blob/498b5b513022c2dd8d55a2cdf3c441a03146ac6b/lessons/19-direct-payments-over-time/README.md) · [48-block recording](https://github.com/R1cK-ChaN/onchain-arb/blob/e2671ea597cad0a2afa525526f4ce55f0f015efc/lessons/19-direct-payments-over-time/README.md)

| Earlier window | Blocks | Fees counted in burn | Remainder / total income | Median block share |
|---|---:|---|---:|---:|
| 26527006–26527505 | 500 | Execution base fees only | 28.37% | 12.63% |
| 26527522–26527569 | 48 | Execution and blob base fees | 26.98% | 5.19% |
| 26527619–26528118 | 500 | Execution and blob base fees | 41.65% | 11.70% |

## What this lesson cannot tell

A balance remainder measures net ETH received through the unaccounted paths.
The block total does not identify the paying transaction, its motive or the
gross amount transferred internally. If the recipient spends ETH during
another transaction's execution, that spending can reduce the remainder.
A builder's trading profit and the amount a validator ultimately keeps are
separate questions.

Labels and addresses describe the observed blocks. They cannot authenticate
a builder or prove which validator built locally. The bootstrap describes
variation under independent resampling of these observed blocks. It does not
capture dependence across nearby blocks or differences between times of day.
The recording covers one part of one day. Daily and weekly averages were
not measured. The two earliest windows in the table come from the published
reports. Their raw data was not replayed for this comparison.

## Offline checks

```bash
python3 -m unittest discover -s lessons/19-direct-payments-over-time
python3 lessons/19-direct-payments-over-time/figures.py
```

The tests use offline block, receipt and recording fixtures. They check the wei
accounting, inconsistent or incomplete rows, interrupted appends, missing
state, a changed block hash, and both forms of Retry-After. They also check which
bootstrap draws are retained, income weighting, block ranking and raw client
signatures. The figure tests check both ranges in the descriptions and
regenerate the saved SVG byte for byte.
