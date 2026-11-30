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
receipt hashes must cover the transactions exactly, and their gas use must
add up to the header. The recorder handles adjacent blocks in pairs. The
first block's closing state is the second block's opening state. If the
recipients differ, one Multicall3 call reads both balances at that shared
hash (PF-22). If they match, it reuses the balance. It batches the other
reads with JSON-RPC, backs off on rate limits, and retries a failed pair one
height at a time.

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
as many whole blocks as the group contains, with replacement, then recomputes
the ratio of sums. The endpoints are its 2.5th and 97.5th percentiles. A
single-block group has no interval. Missing blocks have no amounts. Negative
remainders stay in the totals. The concentration calculation ranks blocks
with positive remainders and uses the sum of those remainders as its denominator.

For the zero-remainder check, the default rule selects local-build candidates
from the label before examining payments. It matches `Nethermind`, a
Geth/Nethermind/Besu/Erigon/Reth name followed by a version, or the printable
form of Geth's encoded client and Go version. The report gives the matching
labels and every nonzero exception in wei. The `--local-label TEXT` option
adds an exact label. The client settings were checked on 2026-11-30.
[Nethermind configuration](https://docs.nethermind.io/fundamentals/configuration/#blocksextradata)
· [Geth options](https://geth.ethereum.org/docs/fundamentals/command-line-options)

## Observed on blocks 26527522–26527569

The recorder measured all 48 consecutive blocks, covering 13,025 transactions.
Their timestamps ran from 10:33:59 to 10:43:23 UTC on 2026-11-30. The run
used `--start-block 26527522 --blocks 48` and saved the rows in
`data/repair-26527522-26527569.jsonl` under this lesson. The JSONL
SHA-256 is `2afe9c4e07b4f78af15f22bdb9eb71b38c9771172ecde68830aec315dadcc202`.
All percentages below use the unrounded wei amounts.

| Across the 48 blocks | ETH | Share of the three amounts |
|---|---:|---:|
| Execution and blob base fees burned | 0.300394462451743376 | 36.16% |
| Priority fees | 0.387351628914912367 | 46.62% |
| Net balance remainder | 0.143101192225628881 | 17.22% |

In 43 of these 48 blocks, blob fees contributed to the burn. Together they
accounted for 398,669,256,982,528 wei of the burn shown above. The net
remainder was **26.98%** of measured recipient income across the window.
The 95% bootstrap interval was 15.46%–37.91%. All 48 blocks had positive
measured income. Their median share was **5.19%**, with the middle half
between 0.39% and 25.47%.

![Across blocks 26527522–26527569, the net remainder was 26.98% of measured recipient income. The median per-block share was 5.19%.](figures/direct-share.svg)

The four most frequent labels in the same window were as follows. The last
three columns use fee-recipient income as the denominator.

| extraData text | Blocks | Burned ETH | Priority ETH | Remainder ETH | Remainder share | Per-block median | 95% interval |
|---|---:|---:|---:|---:|---:|---:|---:|
| Titan (titanbuilder.xyz) | 14 | 0.089691 | 0.122651 | 0.123450 | 50.16% | 36.08% | 34.34%–61.77% |
| ✨ Quasar (quasar.win) ✨ | 10 | 0.072707 | 0.080662 | 0.002998 | 3.58% | 2.11% | 1.51%–6.63% |
| BuilderNet | 9 | 0.075670 | 0.074818 | 0.011758 | 13.58% | 12.38% | 7.09%–20.79% |
| Builder+ www.btcs.com/builder | 5 | 0.024934 | 0.057541 | 0.000466 | 0.80% | 0.37% | 0.15%–1.36% |

Grouping by address gave the same first three rows. Each of those labels
appeared with one recipient throughout the window. The five blocks labelled
Builder+ had three different recipients.

| Fee recipient with the Builder+ label | Blocks | Remainder share of income |
|---|---:|---:|
| `0x15566c4f33a9c279f9d3e1a5bb7589fc5a7158b1` | 2 | 0.27% |
| `0x6adb3bab5730852eb53987ea89d8e8f16393c200` | 2 | 1.27% |
| `0x7122182f93c5a15f8a578874fc326ffaf26a7dde` | 1 | 0.93% |

The report covers all 11 labels and 14 recipients in the window. Of the
48 blocks, 40 had a positive remainder, 8 had zero and 0 had a negative
remainder. All 5 blocks matching the default client signatures had a
remainder of exactly zero wei.

## Reading the result

Block 26527522 had the largest net remainder in the 48-block window,
0.027444616731872545 ETH. It accounted for 19.18% of the sum of positive
block remainders. The top five blocks accounted for 64.48%, the top ten for
79.60%, and four blocks supplied at least half. Priority fees can also move
the window share. Block 26527548 had the largest priority fees, 0.0278 ETH.
Removing that block's fees and remainder raises the share from 26.98% to 28.43%.

In the earlier 500 blocks (26527006–26527505), the window share was 28.37%
and the median block share was 12.63%. Both windows give a higher share
when weighted by income. The fee history for the earlier window shows
0.005219964336603136 ETH in blob fees omitted from its published burn total.
That omission affects the three-way split. Burn does not enter either
income share. The earlier balance recording was not replayed.

The repaired lesson 5 reports a 35.6% remainder share for blocks
26527294–26527309. Its earlier figures of 38.0% (26499312–26499401) and
70.7% (26499359–26499418) used a calculation that added back every
recipient-signed transaction's face value and only its execution fees.
Those two windows have not been replayed with the repaired calculation.
[Lesson 5](../05-paying-for-position/) · [Earlier calculation](https://github.com/R1cK-ChaN/onchain-arb/blob/fb32353036533ec2749cb27cc3a174e7dd623f3b/lessons/05-paying-for-position/payments.py#L92)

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
The first and last timestamps in this recording are 9 minutes 24 seconds
apart. Daily and weekly averages were not measured.

## Offline checks

```bash
python3 -m unittest discover -s lessons/19-direct-payments-over-time
python3 lessons/19-direct-payments-over-time/figures.py
```

The tests use made-up blocks, receipts and recordings. They check the wei
accounting, inconsistent or incomplete rows, interrupted appends, missing
state, a changed block hash, rate limiting, the bootstrap denominator, the
block ranking and a candidate with a nonzero remainder. A separate test
regenerates the figure and compares its bytes with the saved SVG.
