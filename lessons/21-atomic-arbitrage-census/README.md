# Lesson 21: counting executed atomic arbitrages

In 200 Ethereum blocks on November 30, 2026, 28 transactions made a closed
trip through V2- or V3-style pools and came back with more of the starting
token. Two of the 27 WETH gains were smaller than their own execution fees.
This lesson works from the amounts the pools reported for completed swaps.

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
python3 lessons/21-atomic-arbitrage-census/census.py --blocks 26527148 26527347 --offline
python3 lessons/21-atomic-arbitrage-census/census.py --recent 50 --summary
```

The first run needs free, account-free RPC access. PublicNode supplies the
block headers and receipts. Its historical state call for the first sample
block required an account, so the script uses the public dRPC endpoint for
pool reads. Both paths back off on rate limits. The lesson caches compact
receipts and pool reads in its ignored `data/` directory. An incomplete RPC
read stops the run. A cached window can be replayed without either provider.

## What it does

1. Read every receipt for each block. Check its transaction hash and index
   against the block's transaction list before filtering any logs. Check the
   parent links across the range. For `--recent`, pin the finalized end hash
   before reading the first receipt.
2. Collect the two supported swap signatures. In successful receipts with at
   least two such logs, read each emitting pool's token addresses through
   Multicall3 at that block hash. Decode one input and one output per swap.
   The event layouts and token order are in PF-74 and PF-75, and the batch
   reader is in PF-22. [Protocol facts](../../docs/protocol-facts.md)
3. Use every recognized swap in the receipt. Follow the tokens around a
   single loop of distinct pools, visiting each token once. Each intermediate
   output must equal the next input to the smallest unit. The one token with
   excess output is the starting token. This recovers the funding route even
   when a callback emits its swap log after a later leg (PF-74, PF-75).
4. Exclude legs in separate transactions. Also screen for the paper's
   three-transaction pattern within one block. Look for an earlier losing
   loop that the profitable loop reverses on the same pools from the same
   starting token. A third sender must swap on a shared pool in the opening
   direction between the two loops. The outer transactions must share a
   sender, or share a target and pass on exactly the opening loop's final
   amount. Match each opening at most once.
5. Record the gross token gain before gas, the execution fee under PF-6,
   and the one-based transaction position among *all* transactions in the
   block. Group addresses by the receipt's sender and top-level target.

## Observed

Ethereum mainnet, blocks **26,527,148–26,527,347** inclusive, November 30,
2026, **09:18:59–09:58:47 UTC**. The window ended at the finalized head
selected before inspecting the swaps. All 49,475 receipts were present.

| Boundary | Block hash |
| --- | --- |
| First | `0xcc819af53ab8057dfc47db7c6a3081425bdb735c11a08f61f2402c741ca1deee` |
| Last | `0xe5031480201b83939c1a26e24d4156472338bf0023449ca0dc5287d92ddd3143` |

Of those receipts, 276 reverted and 48,606 successful receipts had fewer
than two recognized swaps. That left 593 candidates. In 555 the swaps did
not make one simple loop, five had mismatched amounts, and five had a pool
whose token getters gave no usable pair. No amount-matched loop broke even
or lost, and the sandwich screen removed zero transactions.

| Pools per loop | Transactions in the window | Share of the 28 |
| ---: | ---: | ---: |
| 2 | 11 | 39.3% |
| 3 | 9 | 32.1% |
| 4 | 4 | 14.3% |
| 6 | 4 | 14.3% |

| Starting token | Transactions | Total gross gain | Median gross gain | Execution fees for those transactions |
| --- | ---: | ---: | ---: | ---: |
| WETH (PF-1) | 27 | 0.004941631463144648 WETH | 0.000109674192963324 WETH | 0.002465255119121975 ETH |
| USDT (PF-76) | 1 | 0.063188 USDT | 0.063188 USDT | 0.000058204556905571 ETH |

Across the 28 matches, execution fees totaled **0.002523459676027546 ETH**.
Twenty-five of the 27 WETH gains exceeded their execution fee. The USDT
gain is kept in USDT. Each match has its own fee and block position in the
[transaction table](transactions.md).

![In blocks 26,527,148–26,527,347, 25 of 27 WETH gains exceeded the transaction's execution fee and 2 fell below it. The remaining gain was in USDT and its fee was in ETH.](figures/gain-vs-fee.svg)

The matches appeared in 24 blocks. None was among the first three
transactions. Three were in the first tenth of their block, counting the
first `ceil(block size / 10)` places. There were 24 distinct senders and
18 distinct top-level targets. The busiest sender,
`0xae2fc483527b8ef99eb5d9b44875f005ba1fae13`, sent 3 of 28 (10.7%).
The busiest target, `0xfbe0b30d3653626b2d38c4c295d70cd4207020fb`,
received 4 of 28 (14.3%). The top three senders accounted for 7 of 28,
and the top three targets for 10 of 28.

## Reading the result

At block 26,527,156, transaction 44 of 301 spent 0.614389479823448723 WETH
in one pool. The second pool took the entire 1,016.238243 USDC output
and returned 0.614500869144313798 WETH. The difference was
0.000111389320865075 WETH. Its 338,670 gas at 178,274,738 wei per gas cost
0.000060376305518460 ETH. This comparison uses the amounts and fee of the
same transaction. [Transaction receipt](https://etherscan.io/tx/0x8b4f51d00224369d1e4f0cbd0652e7af240675a805b9db69e8e4f38aef586497)

McLaughlin, Kruegel and Vigna studied February 28, 2020 through July 10,
2022. Their Table 1 reports 47.3% two-exchange and 43.7% three-exchange
routes among 3,797,259 single-cycle transactions, before their sandwich
screen. Here those shares were 39.3% and 32.1%. Their Table 4 reports
median WETH-route revenue of 0.030 ETH before fees, after removing
sandwiches. The comparable median here was 0.000109674192963324 WETH.
[USENIX Security 2023, §3 and Tables 1 and 4](https://www.usenix.org/system/files/usenixsecurity23-mclaughlin.pdf)

The period could matter. A forty-minute window samples one mix of trades
and fees, and the venues and routes in use can change over years. The
measurement also selects different trades. The paper inferred exchanges
from ERC-20 transfers. This census requires specific pool events, one
simple loop, and exact intermediate amounts. A route through a venue that
emits neither event can disappear here. These observations cannot separate
a change over time from a difference in what the two methods count.

## What this lesson cannot tell

- Pool events describe the swap. A transfer tax, loan fee, direct payment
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

## Offline checks

Regenerate the figure with `python3 lessons/21-atomic-arbitrage-census/figures.py`.

```sh
python3 -m unittest discover -s lessons/21-atomic-arbitrage-census
```

The hand-made receipts cover two- and three-pool cycles, a plain swap, an
open multi-hop trade, a losing cycle and a sandwich unwind. They also
exercise callback order, integer amounts, incomplete receipts, block pins,
unusable token getters, rate-limit retries and fee reporting. These tests
need no network access or downloaded data.
