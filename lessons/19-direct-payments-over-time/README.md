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

This command reproduces the observed results from the saved recording.

```bash
L=lessons/19-direct-payments-over-time
python3 "$L/summarize.py" "$L/data/26527619-26528118.jsonl"
```

The SHA-256 of that JSONL file is
`ff094294a848cc368693c13df8f3c115578dc6f97c07b08ef6f0d0337a95569e`.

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
Geth/Nethermind/Besu/Erigon/Reth name followed by a version, or Geth's
encoded client signature. For the encoded signature it reads the raw
extraData bytes, since displaying them as text can hide field boundaries.
The report lists the matching labels and every nonzero exception in wei.
`--local-label TEXT` adds an exact label. Client settings and Geth's
default encoding were checked on 2026-11-30.
[Nethermind configuration](https://docs.nethermind.io/fundamentals/configuration/#blocksextradata)
· [Geth options](https://geth.ethereum.org/docs/fundamentals/command-line-options)
· [Geth default extraData](https://github.com/ethereum/go-ethereum/blob/v1.17.3/eth/backend.go#L375-L389)

## Observed on blocks 26527619–26528118

All 500 consecutive blocks were measured. The net remainder accounted for
**41.65% of measured recipient income** across the window. Its 95% bootstrap
interval was **28.69%–54.12%**. All 500 blocks had positive measured income.
The median block share was **11.70%**, with the middle half from **1.41% to
36.74%**.

| Across the 500 blocks | ETH | Share of the three amounts |
|---|---:|---:|
| Execution and blob base fees burned | 2.988327528791803699 | 21.01% |
| Priority fees | 6.555073468488845817 | 46.09% |
| Net balance remainder | 4.679170403726589109 | 32.90% |

![In blocks 26527619–26528118, the remainder was 41.65% of measured recipient income. The median block share was 11.70%.](figures/direct-share.svg)

The table shows every producer label that appeared in at least ten blocks
in this window. ETH amounts in this table are rounded to six decimal places.
The three percentage columns use recipient income as the denominator.

| extraData text | Blocks | Burned ETH | Priority ETH | Remainder ETH | Remainder share | Median block share | 95% interval for remainder share |
|---|---:|---:|---:|---:|---:|---:|---:|
| Titan (titanbuilder.xyz) | 230 | 1.404500 | 2.598749 | 3.752012 | 59.08% | 31.61% | 48.90%–68.05% |
| ✨ Quasar (quasar.win) ✨ | 78 | 0.555983 | 0.629182 | 0.042330 | 6.30% | 1.76% | 3.24%–10.36% |
| BuilderNet | 63 | 0.479168 | 0.712883 | 0.214120 | 23.10% | 8.17% | 15.06%–30.89% |
| bombora.build 🌊 | 42 | 0.222100 | 0.416151 | 0.371788 | 47.18% | 2.30% | 5.04%–68.66% |
| Builder+ www.btcs.com/builder | 29 | 0.170675 | 0.267338 | 0.180105 | 40.25% | 2.47% | 8.88%–63.17% |
| Eureka (eurekabuilder.xyz) | 11 | 0.067466 | 0.164732 | 0.082212 | 33.29% | 11.06% | 9.06%–49.88% |

Grouping by fee-recipient address gave the same results for Titan, Quasar,
BuilderNet and bombora.build. The Builder+ label covered three addresses.
The offline report lists all 21 labels and all 38 recipients in this window.

| Fee recipient with the Builder+ label | Blocks | Remainder share of income |
|---|---:|---:|
| `0x6adb3bab5730852eb53987ea89d8e8f16393c200` | 12 | 57.36% |
| `0x15566c4f33a9c279f9d3e1a5bb7589fc5a7158b1` | 10 | 12.52% |
| `0x7122182f93c5a15f8a578874fc326ffaf26a7dde` | 7 | 0.94% |

Of the 500 blocks, 450 had a positive remainder and 50 had exactly zero.
None had a negative remainder. All 30 blocks matching the default client
signatures had a remainder of exactly zero wei.

## Reading the result

A large payment in one block can move the whole-window share while having
little effect on the median. Block 26527992 alone had a net
remainder of 0.566034862996293417 ETH, or 12.10% of all positive
remainders. Ranked by remainder, the top five blocks contributed 32.18%,
the top ten contributed 44.15%, and the top 14 supplied at least half.

Priority fees also affect the window share. The one block labelled
`boba-builder.com` had 1.564291303162905614 ETH in priority fees and a
zero remainder. Its fees increased the denominator of the window share.

The earlier recordings used the same income denominator. Adding blob fees to
the burn changes the three-way split. It leaves both income shares unchanged.
These figures come from the published reports.
[First recording](https://github.com/R1cK-ChaN/onchain-arb/blob/498b5b513022c2dd8d55a2cdf3c441a03146ac6b/lessons/19-direct-payments-over-time/README.md) · [48-block recording](https://github.com/R1cK-ChaN/onchain-arb/blob/e2671ea597cad0a2afa525526f4ce55f0f015efc/lessons/19-direct-payments-over-time/README.md)

| Earlier window | Blocks | Fees counted in burn | Remainder / total income | Median block share |
|---|---:|---|---:|---:|
| 26527006–26527505 | 500 | Execution base fees only | 28.37% | 12.63% |
| 26527522–26527569 | 48 | Execution and blob base fees | 26.98% | 5.19% |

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
not measured.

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
