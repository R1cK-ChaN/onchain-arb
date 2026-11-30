# Lesson 21: counting executed atomic arbitrages

In 50 Ethereum blocks on November 30, 2026, 12 transactions had V2- or
V3-style swaps that formed a closed loop and left a surplus in one token.
All 11 WETH gains exceeded their transaction's execution fee. The other
gain was in USDT.

## Run it

Use Python 3.10 or newer, from the repository root.

```sh
python3 lessons/21-atomic-arbitrage-census/census.py --summary
```

The default is the observed window below. Omit `--summary` for a JSON row
per match, including each pool, token address, integer amount, sender, target,
execution fee and place in its block. To replay a cached range or sample a
new finalized window, use:

```sh
python3 lessons/21-atomic-arbitrage-census/census.py --blocks 26527425 26527474 --offline
python3 lessons/21-atomic-arbitrage-census/census.py --recent 50 --summary
```

PublicNode supplies headers and receipts. The public dRPC endpoint supplies
pool reads. Both are free and require no account. The script backs off on rate limits.
The lesson caches the checked receipts and pool reads in its ignored `data/`
directory. An online run checks each cached block against the current header
at that height and fetches fresh receipts if the hash has changed. Older
receipt caches predate the log checks and need one online run to refresh.
`--offline` replays the saved chain without consulting either provider.

## What it does

1. Match each receipt to the block's transaction list. Before filtering logs,
   check that their indices are consecutive. Compare each receipt's log list
   with its bloom to see whether they agree on the presence of logs, then
   compare the combined bloom with the header. For a block with logs, fetch
   the last log-bearing transaction's receipt separately and check its final
   log index (PF-179). Stop on a mismatch. Check parent hashes across the
   range and the expected end hash for the published sample or `--recent`.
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

Ethereum mainnet, blocks **26,527,425–26,527,474** inclusive, November 30,
2026, **10:14:35–10:24:23 UTC**. The window ended at the finalized head
selected before reading the swaps. The census checked 13,897 receipts.

| Boundary | Block hash |
| --- | --- |
| First | `0xf272e7c8a7257f822ff1af4a1fbbd5ad5afc99a32bde7ef1f3a773cf56d24c07` |
| Last | `0x5a6abff96178e39c3cd1ca759b1a7788df1a864eb7e98aef18690857152e2e02` |

Of the transactions, 111 reverted and 13,586 succeeded with fewer than two
recognized swaps. That left 200 candidates. In 183, the swaps did
not form one simple loop. Five more had mismatched amounts. The remaining
12 matched. All candidates had usable pool getters and swap data. No
amount-matched loop broke even or lost, and the sandwich screen removed none.

| Pools per loop | Transactions in the window | Share of the 12 (rounded) |
| ---: | ---: | ---: |
| 2 | 5 | 41.7% |
| 3 | 4 | 33.3% |
| 4 | 1 | 8.3% |
| 5 | 1 | 8.3% |
| 6 | 1 | 8.3% |

| Surplus token | Transactions | Total gross gain | Median gross gain | Execution fees for those transactions |
| --- | ---: | ---: | ---: | ---: |
| WETH (PF-1) | 11 | 0.002834793582165608 WETH | 0.000129540121551214 WETH | 0.000945068586938250 ETH |
| USDT (PF-76) | 1 | 0.279457 USDT | 0.279457 USDT | 0.000068309928835820 ETH |

Across the 12 matches, execution fees totaled **0.001013378515774070 ETH**.
All 11 WETH gains exceeded their own fee, comparing WETH and ETH in equal
base units (PF-8). The USDT gain is reported in its own currency. Each match
has its own fee and block position in the [transaction table](transactions.md).

![In blocks 26,527,425–26,527,474, all 11 WETH gains exceeded their own fee. The remaining gain was in USDT.](figures/gain-vs-fee.svg)

The matches appeared in 8 blocks. None was among the first three
transactions or in the first tenth of its block, counting the first
`ceil(block size / 10)` places. Each of the 12 senders appeared once.
There were 11 top-level targets. Only
`0xf0a6637eeeee3b2b53768c117113e7b72e44da1b` appeared twice
(2 of 12, or 16.7%).

## Reading the result

At block 26,527,438, transaction 114 of 232 linked two pools through the
same amount of USDC (PF-1). One pool took 0.051038264452933080 WETH and
paid out 84.672519 USDC. The other took 84.672519 USDC and paid out
0.051167804574484294 WETH. These amounts leave a surplus of
0.000129540121551214 WETH. The receipt reports 382,389 gas at
186,517,755 wei per gas, a fee of 0.000071322337816695 ETH.
[Transaction receipt](https://etherscan.io/tx/0xf093d30ea1cb3319f8660f748fb0437fb239af1027906f3260faf8204917432b)

In the earlier published window (blocks 26,527,148–26,527,347), 2 of the 27
WETH gains fell below their own fee. In this 50-block window, all 11 cleared
it. The earlier window was not rescanned with the new log checks.

McLaughlin, Kruegel and Vigna studied February 28, 2020 through July 10,
2022. Their Table 1 reports 47.3% two-exchange and 43.7% three-exchange
routes among 3,797,259 single-cycle transactions, before their sandwich
screen. Here those shares were 41.7% and 33.3%. Their Table 4 reports
median WETH-route revenue of 0.030 ETH before fees, after removing
sandwiches. The median here was 0.000129540121551214 WETH.
[USENIX Security 2023, §3 and Tables 1 and 4](https://www.usenix.org/system/files/usenixsecurity23-mclaughlin.pdf)

The new window spans 9 minutes 48 seconds. It samples one mix of trades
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
- The log checks compare two RPC methods from the same provider. A consistent
  error in both replies can pass. The script does not rebuild the receipt trie
  to verify the block's receipts root.

## Offline checks

Regenerate the figure with `python3 lessons/21-atomic-arbitrage-census/figures.py`.

```sh
python3 -m unittest discover -s lessons/21-atomic-arbitrage-census
```

The hand-made receipts cover two- and three-pool cycles, a plain swap, an
open multi-hop trade, a losing cycle and a sandwich unwind. They also
exercise callback order, integer amounts, omitted final logs, cache refresh
after a reorganization, token getter order and failure, rate-limit retries
and fee reporting. These tests need no network access or downloaded data.
