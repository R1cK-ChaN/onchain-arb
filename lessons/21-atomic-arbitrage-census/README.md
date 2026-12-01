# Lesson 21: counting executed atomic arbitrages

In 50 Ethereum blocks on November 30, 2026, 10 transactions had V2- or
V3-style swaps that formed a closed loop and left a surplus in one token.
Eight of the nine WETH gains exceeded their transaction's execution fee.
One fell below it. The remaining transaction gained USDT.

## Run it

Use Python 3.10 or newer, from the repository root.

```sh
python3 lessons/21-atomic-arbitrage-census/census.py --summary
```

The default is the observed window below. The CLI prints one JSON object.
Omit `--summary` to include its `transactions` array. Each match has one
entry listing its pools, token addresses, integer amounts, sender, target,
execution fee and place in its block. These commands collect the published
range and sample a new finalized window.

```sh
python3 lessons/21-atomic-arbitrage-census/census.py --blocks 26527839 26527888
python3 lessons/21-atomic-arbitrage-census/census.py --recent 50 --summary
```

PublicNode supplies headers and receipts. The public dRPC endpoint supplies
pool reads. Both are free and require no account. After HTTP 429, the script
retries the same request. It extends its usual wait if `Retry-After` asks for
more time, in seconds or as an HTTP date. If retries run out, the scan stops
before reporting any counts.

The ignored `data/blocks-raw/` directory holds each full block header, its
transaction hashes, the full block receipts and each batch of receipts read
by transaction hash. `data/multicall/` holds the pool addresses, call data,
block hash and raw return bytes for each batch. `data/http-attempts.jsonl`
records the request, HTTP status, `Retry-After` value and attempt number.
An interrupted scan can resume. It rechecks the header at each cached height
and reuses the saved replies for that hash.

On 2026-12-01 UTC, a fresh read of blocks 26,527,839–26,527,888 took 189
HTTP requests. A second online run reused the receipts and pool replies and
reread 50 headers. All 239 requests returned HTTP 200 on the first attempt.
Neither endpoint sent `Retry-After` during these runs.

## What it does

1. Match each receipt to the block's transaction list. Before filtering logs,
   check that their indices are consecutive. Compare each receipt's log list
   with its bloom to see whether they agree on the presence of logs, then
   compare the combined bloom with the header. For a block with logs, start
   at the end of the header's transaction list and read receipts by transaction
   hash until one has logs (PF-179). Compare every receipt returned by
   these batches with its copy in the full block receipts. The two must
   have the same logs in the same order, including the event data and
   each log's `removed` flag. Stop on a mismatch. Check parent hashes
   across the range and the expected end hash for the published sample or `--recent`.
2. Collect the two supported swap signatures. In successful receipts with at
   least two such logs, read each emitting pool's token addresses through
   Multicall3 at that block hash. Decode one input and one output per swap.
   The event layouts and token order are in PF-74 and PF-75, and the batch
   reader is in PF-22. [Protocol facts](../../docs/protocol-facts.md)
3. Use every recognized swap in the receipt. Follow the tokens around a
   single loop of distinct pools, visiting each token once. Each intermediate
   output must equal the next input to the smallest unit. List the loop from
   the one token with excess output (`start_token` in the JSON). For example,
   a trader can swap 200 B for 101 A, then 100 A for 200 B. The surplus is
   1 A even though the trader supplied B. Callback logs can also arrive in
   a different order from the token flows (PF-74, PF-75).
4. Exclude legs in separate transactions. Also screen for the paper's
   three-transaction pattern within one block. Look for an earlier losing
   loop that the profitable loop reverses on the same pools. Its loss must
   be in the token the later loop gains. A third sender must swap on a shared
   pool in the opening direction between the two loops. The outer transactions
   must share a sender, or share a target and pass on exactly the opening
   loop's final amount. Match each opening at most once.
5. Record the gross token gain before gas, the execution fee under PF-6,
   and the one-based transaction position among *all* transactions in the
   block. Group addresses by the receipt's sender and top-level target.

## Observed

Ethereum mainnet, blocks **26,527,839–26,527,888** inclusive, November 30,
2026, **11:37:35–11:47:35 UTC**. The window ended at the finalized head
selected before reading the swaps. The census checked 13,068 receipts.

| Boundary | Block hash |
| --- | --- |
| First | `0xa16415a1d2768071ec5700a7ec5037a7adde1cee5c355fd9a85c662eff32f734` |
| Last | `0xb57c8cb92afce4ab3111e28eb2d5920f2d0f254ce5837c2f4e29fc9328c35afe` |

Of the transactions, 61 reverted and 12,874 succeeded with fewer than two
recognized swaps. That left 133 candidates. In 122, the swaps did not form
one simple loop. In one, a pool's token addresses could not be resolved.
The remaining 10 matched. No candidate was rejected for a mismatch in
intermediate amounts. No decoded loop broke even or lost before fees, and the
sandwich screen removed none.

| Pools per loop | Transactions in the window | Share of the 10 |
| ---: | ---: | ---: |
| 2 | 7 | 70.0% |
| 3 | 3 | 30.0% |

| Surplus token | Transactions | Total gross gain | Median gross gain | Execution fees for those transactions |
| --- | ---: | ---: | ---: | ---: |
| WETH (PF-1) | 9 | 0.001725113403495527 WETH | 0.000067280001875519 WETH | 0.000597076094385758 ETH |
| USDT (PF-76) | 1 | 0.107990 USDT | 0.107990 USDT | 0.000061330402332210 ETH |

Across the 10 matches, execution fees totaled **0.000658406496717968 ETH**.
Comparing WETH and ETH in equal base units (PF-8), eight WETH gains exceeded
their own fee and one fell below it. The USDT gain is reported in its own
currency. The table lists each match's fee and position. [Transaction table](transactions.md)

![In blocks 26,527,839–26,527,888, eight WETH gains exceeded their own execution fee and one fell below it. One USDT gain was not compared with its ETH fee.](figures/gain-vs-fee.svg)

The matches appeared in 9 blocks. None was among the first three transactions.
One was in the first tenth of its block, counting the first
`ceil(block size / 10)` places. It was 28th of 332 in block 26,527,862.
Each of the 10 senders appeared once. Of the 8 top-level targets,
`0xfbe0b30d3653626b2d38c4c295d70cd4207020fb` and
`0x72ae27f34c333dff3aeb4facf2603b2523165bc5` each appeared twice
(2 of 10, or 20% each).

## Reading the result

At block 26,527,880, transaction 214 of 409 linked two pools through the
same amount of USDC (PF-1). One pool took 0.299343805946975947 WETH and
paid out 497.704894 USDC. The other took 497.704894 USDC and paid out
0.299415888329703424 WETH. These amounts leave a surplus of
0.000072082382727477 WETH. The receipt reports 209,265 gas at
184,914,296 wei per gas, a fee of 0.000038696090152440 ETH.
[Transaction receipt](https://etherscan.io/tx/0xd2045b6b46a5432635291b969ea15114990b1fd221340e215abcb5bd21bde0fb)

In block 26,527,854, transaction 320 of 377 gained 0.000020047743222104 WETH
against an execution fee of 0.000041428935295587 ETH. It was the only WETH
gain below its own fee in this window. The previous census at blocks
26,527,425–26,527,474 reported that all 11 WETH gains cleared their fee.
The older census at blocks 26,527,148–26,527,347 reported that 2 of 27 fell
below it. Those windows were not rescanned with the corrected receipt check.
Whether it would change their counts is unknown.

McLaughlin, Kruegel and Vigna studied February 28, 2020 through July 10,
2022. Among 3,797,259 single-cycle transactions before their sandwich
screen, 47.3% used two exchange-contract addresses and 43.7% used three
(Table 1). This census counts distinct pool addresses. In this window,
70.0% used two pools and 30.0% used three. One DEX can have several pools.
Their Table 4 reports median WETH-route revenue of 0.030 ETH before fees, after removing
sandwiches. The median here was 0.000067280001875519 WETH.
[USENIX Security 2023, §3 and Tables 1 and 4](https://www.usenix.org/system/files/usenixsecurity23-mclaughlin.pdf)

The new window spans 10 minutes. It samples one mix of trades
and fees, and the venues and routes in use can change over years. The
measurement also selects different trades. The paper inferred exchanges
from ERC-20 transfers. This census requires specific pool events, one
simple loop, and exact intermediate amounts. A route through a venue that
emits neither event can disappear here. These observations cannot separate
a change over time from a difference in what the two methods count.

## What this lesson cannot tell

- The swaps alone do not establish who funded the trade or which token
  they supplied. A transfer tax, loan fee, direct payment
  to a block producer or unrelated transfer can change what the trader
  kept. The receipts do not attribute direct payments. No execution traces
  or trader balance changes were checked. [Lesson 5](../05-paying-for-position/README.md)
- The two event signatures also match compatible forks. The script does
  not verify factories or bytecode. Unrecognized venues, split routes,
  multiple loops and loops with intermediate leftovers fall outside the
  rule. Separate users' swaps batched together could also fit the same
  amounts. Shared addresses do not establish common ownership.
- The sandwich screen can miss a trade that changes addresses, routes or
  blocks. An intervening swap shows order and direction. It cannot establish
  intent, identify a private bundle or show what the middle trader would
  have received at a different position.
- The second read covers receipts at the end of each block. Both receipt
  calls use the same provider, so a shared error can pass. The script does
  not rebuild the receipt trie to verify the block's receipts root.

## Offline checks

After collecting the range once, replay it from the raw replies. The replay
checks the receipt pairs and blooms again and decodes the saved pool replies.

```sh
python3 lessons/21-atomic-arbitrage-census/census.py --blocks 26527839 26527888 --offline
python3 lessons/21-atomic-arbitrage-census/figures.py
python3 -m unittest discover -s lessons/21-atomic-arbitrage-census
```

In the 2026-12-01 UTC replay, all 13,068 receipt blooms agreed with their
log lists on the presence of logs. All 50 combined blooms matched their
block headers. The last-receipt check ran in all 50 blocks. The 426 pairs
had identical log lists.
The online and offline JSON matched byte for byte. They reproduced the
published counts, amounts and positions, all 10 transaction rows and both
worked examples. The figure's three counts agreed and its regenerated SVG
matched the published bytes.

The hand-made receipts cover two- and three-pool cycles, a plain swap, an
open multi-hop trade, a losing cycle and a sandwich unwind. They also
cover opposite swaps in two receipts of one block and a last receipt whose
logs are all missing despite an unchanged block bloom. Other checks cover
callback order, integer amounts, cache refresh after a reorganization, token
getter order and failure, rate-limit retries and fee reporting. These tests
need no network access or downloaded data.
