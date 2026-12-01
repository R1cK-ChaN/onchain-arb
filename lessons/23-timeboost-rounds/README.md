# Lesson 23: who won Arbitrum's express lane?

On November 30, 2026, Arbitrum One's old auction contract still showed a
September round as its last winner. The sequencer had switched to Priority
Gas Auctions (PF-86). This lesson reads the November logs, then goes back to
three windows when bidders could still buy the express lane.

## Run it

Run from the repository root with Python 3.9 or newer and its standard library.

```bash
python3 lessons/23-timeboost-rounds/rounds.py --check-logs
```

The report lists every winning address and hourly prices for all four pinned
windows. To print the exact payment for each round in the March window, run

```bash
python3 lessons/23-timeboost-rounds/rounds.py --window 2026-03-01 --rounds
```

The official Arbitrum One RPC serves the logs. Tenderly's public Arbitrum
gateway serves the historical contract state. Both accepted reads without
an account or key. With `--check-logs`, the reader stops if either endpoint
marks a log as removed. It compares the block number and hash, transaction
index and hash, log index, emitting address, topics and data.
Each file in `data/arb1/` or `data/tenderly/` holds the endpoint, the JSON-RPC
request and its full reply. The filename includes a hash of the request.
The reader pauses between batches and backs off on HTTP 429.

## What it does

1. Reads the auction clock, reserve, minimum reserve, bidding token, token
   decimals and last resolved rounds in one Multicall3 at each ending block
   hash (PF-22, PF-87, PF-88).
2. Counts clock slots whose **start** falls inside the UTC window. The first
   and last blocks leave room for settlement before the first slot and for a
   transfer during the last one. Neighboring rounds in those blocks are
   discarded. A timing change inside the scan stops the count.
3. Reads the proxy's settlement and controller events in block ranges.
   It matches each settlement to the initial controller assignment in the
   same transaction and follows later transfers in log order (PF-89, PF-90).
   It checks both rounds returned by `resolvedRounds()` at the ending block.
   For each one that starts in the window, it must find the settlement before
   reporting a count.
4. Sums the clearing payment in integer WETH wei for each winning bidder.
   It groups prices by the UTC hour when control began. Means use settled
   rounds only and round down to the nearest wei. A slot without a winner has
   no price.

The contract address, event signatures, indexed fields and sources are in the
[Arbitrum protocol facts](../../docs/protocol-facts.md#arbitrum).

On 2026-12-01 UTC we reran `--check-logs` over all four published block ranges.
We saved all 102 log pages from the two RPCs, including empty pages, along with
the eight boundary blocks and four Multicall replies. In all 3,314 log pairs
the block numbers and transaction indices matched, and both copies had
`removed: false`. Only `blockTimestamp` differed. The rerun reproduced the
published values in the tables, text and figure. Offline replay produced
byte-identical output.

## Observed

These 2026 windows use UTC round starts, with the end excluded. Block ranges
are inclusive. The two full days show how prices moved within a day. The
March window falls inside a published study of resale. The November window
checks the retired contract.

| UTC window | Arbitrum One blocks scanned | Clock slots | With a winner | Total paid (WETH) | Mean WETH per win |
|---|---|---:|---:|---:|---:|
| Nov 30, 00:00–09:00 | 528690975–528801271 | 540 | 0 | 0 | — |
| Sep 22, full day | 507605739–507945587 | 1,440 | 268 | 0.268 | 0.001000 |
| Mar 1, 00:00–02:00 | 437024755–437054251 | 120 | 120 | 0.395455077598220535 | 0.003295 |
| Jan 18, full day | 422470807–422816395 | 1,440 | 1,265 | 2.19930891977209027 | 0.001739 |

Before filtering by round start, each RPC returned 0 logs for November,
536 for September, 244 for March and 2,534 for January. In every pair the
event identity and payload matched. The only field that differed was
`blockTimestamp`. The reader groups wins by the scheduled round start,
which it checks against the start time in each settlement event.

At March block 437054251, `resolvedRounds()` named rounds 510723 and 510722.
Round 510723 started just after the window. Round 510722 was its last slot.
Both RPCs returned the settlement and initial controller assignment for 510722.

At September's ending block, the getter named rounds 807239 and 807235.
The 536 logs included the settlement and initial assignment for each.

At the November ending block, `resolvedRounds()` still named round **808211**
as the latest. Its scheduled start was **September 23 at 16:08:51 UTC**.
The 540 November slots are ticks of that stored clock after retirement.

Shares below use all **settled rounds in that row's window**. WETH amounts
in this table are rounded to six decimals. The script prints full precision.
Address labels come from Table 7 of the resale study. The fourth address
was unattributed there. [Öz et al., Table 7](https://arxiv.org/html/2603.20175v3#A1.T7)

| UTC window | Winning bidder | Wins | Share | Total WETH | Mean WETH per win |
|---|---|---:|---:|---:|---:|
| Sep 22 | Kairos `0x2b38a73dd32a2eafe849825a4b515ae5187eda42` | 268 | 100.00% | 0.268000 | 0.001000 |
| Mar 1, 00–02 | Kairos | 100 | 83.33% | 0.343494 | 0.003435 |
| Mar 1, 00–02 | Selini `0x95c0d21482fd6bc204e588c06632fdb1cf51b018` | 11 | 9.17% | 0.032688 | 0.002972 |
| Mar 1, 00–02 | Wintermute `0x8c6ffc5501aca218f5f60e140d2c2461092ec3e2` | 9 | 7.50% | 0.019272 | 0.002141 |
| Jan 18 | Selini | 636 | 50.28% | 0.952613 | 0.001498 |
| Jan 18 | Wintermute | 592 | 46.80% | 1.167072 | 0.001971 |
| Jan 18 | Kairos | 32 | 2.53% | 0.071692 | 0.002240 |
| Jan 18 | Unattributed `0x582b91644a8dd808e84cac7c6118a12fcd7cf198` | 5 | 0.40% | 0.007931 | 0.001586 |

![In the 2026 UTC windows, Selini and Wintermute won 1,228 of 1,440 slots on January 18. Kairos won 100 of 120 slots in the March window and all 268 settled rounds out of 1,440 slots on September 22. The retired contract recorded no winner in 540 slots on November 30.](figures/clock-slot-winners.svg)

The table groups sales in the two full days by the hour each winning round
started. Prices are in WETH per settled round.

| UTC hours | Jan 18 wins | Jan 18 mean | Jan 18 high | Sep 22 wins | Sep 22 mean and high |
|---|---:|---:|---:|---:|---:|
| 00–06 | 316 | 0.001250 | 0.003388 | 65 | 0.001000 |
| 06–12 | 254 | 0.001179 | 0.004835 | 59 | 0.001000 |
| 12–18 | 341 | 0.001606 | 0.011147 | 78 | 0.001000 |
| 18–24 | 354 | 0.002704 | 0.026424 | 66 | 0.001000 |

On January 18 the last UTC hour had the highest hourly mean, 0.006653 WETH
over 60 wins. On September 22 all 268 awards used the single-bid settlement
path and cleared at the reserve (PF-89). The events do not count bids sent
to the auctioneer. The number sold varied through the day while the price
stayed flat.

## Reading the result

**A winner's share depends on the denominator.** Selini and Wintermute
together won 1,228 of 1,265 settled rounds on January 18 (97.08%). That was
85.28% of the day's 1,440 clock slots. On September 22 Kairos won every
settled round, yet bought only 18.61% of the day's slots.

Messias and Torres reported that Selini and Wintermute controlled **91%** of
winning rounds from April 17 to July 31, 2025. In their revised study, extending
through April 13, 2026, the same two held **77.41%**. Adding Kairos brought
the share to **99.74%**.
[Original study, section 4](https://arxiv.org/pdf/2509.22143v1) and
[revised study, section 4.1](https://arxiv.org/html/2509.22143v3#S4.SS1)

Our January bidder and controller counts agree. Kairos won 100 of the 120
March rounds. The mean payment rose from 0.002063 WETH in the first UTC
hour to 0.004527 WETH in the second, with 60 wins in each hour.

**Selling access can leave the controller unchanged.** The winning bidder
named itself as controller in all 1,265 January awards, all 120 March awards
and all 268 September awards. None of those rounds later changed controller.
Öz et al. traced customer payments to Kairos from February 1 to March 12,
2026, when it won 54.45% of the primary auctions in their sample.
A controller can accept a
customer's transaction and keep control of the lane. Their payment evidence
and our controller count measure different things.
[Öz et al., sections 3.1 and 4.2](https://arxiv.org/html/2603.20175v3)

## What this lesson cannot tell

The getter covers only the two most recent settlements at the ending block.
If both RPCs omit an older round's settlement and its initial controller
assignment, the reader can still miss that win.

The cache retains the JSON-RPC response IDs and omits HTTP headers. The rerun
received no HTTP 429. The tests use simulated replies to check how the reader
handles a date in `Retry-After`.

The auction logs identify who paid and who held control. They do not list
which transactions used the lane, who paid for resale, or how much any
winner earned. Even a transfer to another address would establish a change
of control only. A paid resale requires separate evidence of payment.
Estimating a winner's profit also requires trades, execution costs and any
off-chain hedges. This lesson reads none of those. The short samples do not
establish a typical daily price or a market-wide resale rate.

## Offline checks

Regenerate the figure with `python3 lessons/23-timeboost-rounds/figures.py`.

The unit tests build their own event logs and work with an empty `data/`.

```bash
python3 -m unittest discover -s lessons/23-timeboost-rounds
```

Keep both provider directories from a completed `--check-logs` run. The command
below rebuilds the report from the saved blocks, contract reads and log pages.
It repeats the same checks without a network connection or local node. A
missing page stops the replay. If you have an older cache, run the online
command once to collect the full replies.

```bash
python3 lessons/23-timeboost-rounds/rounds.py --offline --check-logs
```
