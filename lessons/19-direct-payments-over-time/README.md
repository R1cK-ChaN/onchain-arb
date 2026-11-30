# Lesson 19: direct payments over time

How much of a block producer's income is invisible in receipts? Lesson 5
found 38.0% in one short window and 70.7% in another. This lesson keeps the
balance evidence as new blocks arrive. It asks how much the answer changes
when each block gets one vote, or when each wei gets one vote.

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

For each block it saves the execution base fee burned, the priority fees and
the following remainder, all in integer wei:

```text
direct = balance_after - balance_before - priority - withdrawals + recipient_spent
```

The terms follow lesson 5 (PF-6 and PF-10). For transactions signed by the
recipient, the script counts fees actually paid, including blob fees. It
adds outgoing value only on a successful transfer to a different address.
The reported burn covers execution gas, as in lesson 5. The row retains
the balances, deductions, block hashes, raw extraData and its printable text.
[Lesson 5](../05-paying-for-position/) · [Protocol facts](../../docs/protocol-facts.md)

The report uses two denominators. For the three-way split it uses burn plus
priority plus direct. For the fee recipient's direct share it uses priority
plus direct. The quartiles give equal weight to each block with positive
recipient income. The whole-window share divides the sum of direct payments
by the sum of recipient income. The script repeats both calculations for
each distinct extraData text and for each fee-recipient address.

The 95% bootstrap interval uses 2,000 draws, with seed 19. Each draw samples
as many whole blocks as the group contains, with replacement, then recomputes
the ratio of sums. The endpoints are its 2.5th and 97.5th percentiles. A
single-block group has no interval. Missing blocks have no amounts. Negative
remainders stay in the totals, and concentration ranks positive payments.

For the zero-remainder check, the default rule selects local-build candidates
from the label before examining payments. It matches `Nethermind`, a
Geth/Nethermind/Besu/Erigon/Reth name followed by a version, or the printable
form of Geth's encoded client and Go version. The report gives the matching
labels and every nonzero exception in wei. The `--local-label TEXT` option
adds an exact label. The client settings were checked on 2026-11-30.
[Nethermind configuration](https://docs.nethermind.io/fundamentals/configuration/#blocksextradata)
· [Geth options](https://geth.ethereum.org/docs/fundamentals/command-line-options)

## Observed on blocks 26527006–26527505

All 500 consecutive blocks were measured, covering 127,401 transactions.
Their timestamps ran from 08:50:35 to 10:30:35 UTC on 2026-11-30. The
recorder started with recent blocks still available at the endpoint and then
followed the head. It resumed the same file after an interruption. Its JSONL
SHA-256 is `a7a11580f15db506c00c2ec7c304646c73a3c43a1b5fd64792d277638748b3c8`.

| Payment across the 500 blocks | ETH | Share of the three amounts |
|---|---:|---:|
| Execution base fee burned | 3.0193 | 21.66% |
| Priority fees | 7.8199 | 56.11% |
| Direct payments | 3.0979 | 22.23% |

Direct payments supplied **28.37% of fee-recipient income** in this window.
The 95% bootstrap interval was 17.40%–45.98%. The per-block median was
12.63%, with the middle half of blocks between 2.31% and 35.79%. All 500
blocks had positive recipient income.

![Across blocks 26527006–26527505, direct payments supplied 28.37% of total fee-recipient income. The median per-block share was 12.63%.](figures/direct-share.svg)

The four most frequent labels in the same window were as follows. The last
three columns use fee-recipient income as the denominator.

| extraData text | Blocks | Burned ETH | Priority ETH | Direct ETH | Direct share | Per-block median | 95% interval |
|---|---:|---:|---:|---:|---:|---:|---:|
| Titan (titanbuilder.xyz) | 248 | 1.5798 | 2.2775 | 2.6650 | 53.92% | 28.21% | 46.79%–59.86% |
| ✨ Quasar (quasar.win) ✨ | 81 | 0.5963 | 0.6284 | 0.0523 | 7.68% | 2.00% | 3.72%–12.63% |
| BuilderNet | 58 | 0.4658 | 0.5093 | 0.1565 | 23.51% | 9.64% | 15.02%–31.04% |
| Builder+ www.btcs.com/builder | 30 | 0.1247 | 0.2417 | 0.0625 | 20.54% | 3.61% | 8.84%–31.17% |

Grouping by address gave exactly the same first three rows. Titan used
`0x4838b106fce9647bdf1e7877bf73ce8b0bad5f97`, Quasar used
`0x396343362be2a4da1ce0c1c210945346fb82aa49`, and BuilderNet used
`0xdadb0d80178819f2319190d340ce9a924f783711`. The Builder+ label covered
three recipients with different results in these 500 blocks.

| Fee recipient with the Builder+ label | Blocks | Direct share of income |
|---|---:|---:|
| `0x7122182f93c5a15f8a578874fc326ffaf26a7dde` | 11 | 30.44% |
| `0x15566c4f33a9c279f9d3e1a5bb7589fc5a7158b1` | 11 | 8.33% |
| `0x6adb3bab5730852eb53987ea89d8e8f16393c200` | 8 | 15.33% |

The full offline report covers all 27 labels and 41 recipients. Of the 500
blocks, 433 had a positive remainder and 67 had zero. None had a negative
remainder. All 43 blocks matching the preselected client signatures had a
remainder of exactly zero wei, without adding any labels by hand.

## Reading the result

The largest direct payment in this window was 0.16785 ETH at block
26527078, or 5.42% of all direct payments. The five largest accounted for
23.22%, the ten largest for 34.35%, and 24 of the 500 blocks supplied half.
Large tips move the denominator too. Block 26527185 alone paid 1.9376 ETH
in priority fees. Omitting just that block would raise the window's direct
share from 28.37% to 34.50%.

Lesson 5 measured 38.0% over blocks 26499312–26499401 (90 blocks) and 70.7%
over blocks 26499359–26499418 (60 blocks). Those windows share 43 blocks.
The 500-block result was lower than both on the same income denominator.
In this longer window the most frequent label, Titan, received over half
its income directly, while Quasar received under a tenth. Both the mix of
producers and individual large payments matter when comparing short windows.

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
This recording covers one 100-minute period. It did not measure a daily or
weekly average.

## Offline checks

```bash
python3 -m unittest discover -s lessons/19-direct-payments-over-time
python3 lessons/19-direct-payments-over-time/figures.py
```

The tests use made-up blocks, receipts and recordings. They check the wei
accounting, interrupted appends, missing state, a changed block hash, rate
limiting, the bootstrap denominator and a candidate with a nonzero remainder.
