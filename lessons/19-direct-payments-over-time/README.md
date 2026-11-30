# Lesson 19: direct payments over time

Across Ethereum blocks 26527619–26528118, the net balance remainder accounted
for **41.65%** of measured fee-recipient income. The median block share was
**11.70%**. The 500 consecutive blocks show how much more weight a block with
large payments can carry when income is summed across the window.

## Run it

From the repository root, use Python 3.9+ on Linux or macOS. To see the
main result from the saved recording, run the summarizer offline.

```bash
L=lessons/19-direct-payments-over-time
F="$L/data/26527619-26528118.jsonl"
python3 "$L/summarize.py" "$F"
```

The SHA-256 of that JSONL file is
`ff094294a848cc368693c13df8f3c115578dc6f97c07b08ef6f0d0337a95569e`.
All 500 rows include the blob burn and raw extraData. The repaired
summarizer could use the saved rows without any new RPC reads.

Use the recorder to start a new window near the head.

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
Some older recordings lack `blob_burned`. The summarizer can still read them and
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

## Observed on blocks 26527619–26528118

All 500 consecutive blocks were measured, from 10:53:35 to 12:33:35 UTC on
2026-11-30. Each had positive measured income, so all 2,000 bootstrap draws
were retained. Priority fees and the net remainder together came to
11.234243872215434926 ETH of measured recipient income. The remainder's
share was **41.65%**, with a 95% bootstrap interval of **28.69%–54.12%**.
The median block share was **11.70%**. The middle half of block shares
spanned **1.41%–36.74%**.

| Across the 500 blocks | ETH | Share of the three amounts |
|---|---:|---:|
| Execution and blob base fees burned | 2.988327528791803699 | 21.01% |
| Priority fees | 6.555073468488845817 | 46.09% |
| Net balance remainder | 4.679170403726589109 | 32.90% |

![In blocks 26527619–26528118, the net remainder was 41.65% of measured recipient income, with a 95% bootstrap interval of 28.69%–54.12%. The median block share was 11.70%, and the middle half of block shares spanned 1.41%–36.74%.](figures/direct-share.svg)

The table shows every extraData label that appeared in at least 10 blocks
in this window. ETH amounts are rounded to six decimal places. The last
three columns express the net remainder as a share of recipient income.

| extraData text | Blocks | Burned ETH | Priority ETH | Remainder ETH | Remainder share | Median block share | 95% interval for remainder share |
|---|---:|---:|---:|---:|---:|---:|---:|
| Titan (titanbuilder.xyz) | 230 | 1.404500 | 2.598749 | 3.752012 | 59.08% | 31.61% | 48.90%–68.05% |
| ✨ Quasar (quasar.win) ✨ | 78 | 0.555983 | 0.629182 | 0.042330 | 6.30% | 1.76% | 3.24%–10.36% |
| BuilderNet | 63 | 0.479168 | 0.712883 | 0.214120 | 23.10% | 8.17% | 15.06%–30.89% |
| bombora.build 🌊 | 42 | 0.222100 | 0.416151 | 0.371788 | 47.18% | 2.30% | 5.04%–68.66% |
| Builder+ www.btcs.com/builder | 29 | 0.170675 | 0.267338 | 0.180105 | 40.25% | 2.47% | 8.88%–63.17% |
| Eureka (eurekabuilder.xyz) | 11 | 0.067466 | 0.164732 | 0.082212 | 33.29% | 11.06% | 9.06%–49.88% |

The report lists 21 distinct extraData labels and 38 fee-recipient addresses
in this window. The 29 blocks labelled `Builder+ www.btcs.com/builder`
used three addresses. Their shares ranged from 0.94% to 57.36%.

| Fee recipient with the Builder+ label | Blocks | Remainder share of income |
|---|---:|---:|
| `0x6adb3bab5730852eb53987ea89d8e8f16393c200` | 12 | 57.36% |
| `0x15566c4f33a9c279f9d3e1a5bb7589fc5a7158b1` | 10 | 12.52% |
| `0x7122182f93c5a15f8a578874fc326ffaf26a7dde` | 7 | 0.94% |

Of the 500 blocks, 450 had a positive remainder, 50 had exactly zero and
none had a negative remainder. All 30 blocks that matched the default
local-build candidate rule had a remainder of exactly zero wei.

## Reading the result

It took 14 blocks to account for half the positive remainders in this
500-block window. The largest, at block 26527992, was
0.566034862996293417 ETH, or 12.10% of the positive total. The top five
blocks contributed 32.18% and the top ten contributed 44.15%.

Leaving out block 26527992 lowers the window share from 41.65% to 38.57%.
The median barely moves, from 11.70% to 11.67%. Each block counts once
toward the median, while a block's weight in the window share depends on
how much income the recipient received.

Block 26527647 shows how priority fees affect that weight. It had the
largest priority fees in the window, 1.564291303162905614 ETH, and a
zero remainder. It added income only to the denominator. Leaving out that
block alone raises the window share from 41.65% to 48.39%.

## What this lesson cannot tell

The 500 rows cover one part of 2026-11-30. They were recorded before the
recorder added its receipt-to-header blob gas check (PF-236). The saved
rows contain the blob fees burned. They omit the individual receipts and
header gas totals needed to rerun that check. The offline replay checked
each remainder against the saved amounts and verified the block sequence
and parent hashes.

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
Daily and weekly averages were not measured.

## Offline checks

Run this command from the repository root to reproduce the full observation.
It prints the same report as the summarizer, plus the file hash, timestamps,
total recipient income, group counts and the effect of leaving out each
of the two blocks discussed above.

```bash
L=lessons/19-direct-payments-over-time
PYTHONPATH="$L" python3 - "$L/data/26527619-26528118.jsonl" <<'PY'
import sys
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from recording import read_rows
from summarize import eth, pct, report, statistics

data = Path(sys.argv[1]).read_bytes()
print("SHA-256", sha256(data).hexdigest())
rows = read_rows(data.splitlines())
report(rows, draws=2000, seed=19, local_labels=set())
blocks = [row for row in rows if row["status"] == "ok"]
for block in (blocks[0], blocks[-1]):
    print(block["number"], datetime.fromtimestamp(block["timestamp"], timezone.utc))
print("Recipient income (ETH)", eth(sum(b["priority"] + b["direct"] for b in blocks)))
for field in ("label", "recipient"):
    print(field, len({b[field] for b in blocks}))
for field in ("direct", "priority"):
    peak = max(blocks, key=lambda b: b[field])
    print(peak["number"], "priority ETH", eth(peak["priority"]), "remainder ETH", eth(peak["direct"]))
    others = [b for b in blocks if b["number"] != peak["number"]]
    stats = statistics(others, draws=2000, seed=19)
    print("Without", peak["number"], "window share", pct(stats["share"]),
          "median", pct(stats["quartiles"][1]))
PY
```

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
