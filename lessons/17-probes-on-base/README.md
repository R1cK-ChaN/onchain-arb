# Lesson 17: silent calls and arbitrage fills on Base

A contract can spend gas checking prices and then return successfully without
making a trade. Its receipt can look just like that of a contract doing some
other work. This lesson looks for another transaction at the same address
that swaps through pools and comes back to the starting token.

## Run it

From the repository root, with Python 3.10 or later:

```bash
python3 lessons/17-probes-on-base/probes.py
```

The default reproduces Base blocks 64,190,308–64,190,607. To repeat the
shorter observation below, or to pick a new finalized end block once:

```bash
python3 lessons/17-probes-on-base/probes.py --end 64190607 --blocks 60
python3 lessons/17-probes-on-base/probes.py --finalized --blocks 60
```

The free public endpoint needs no account. `BASE_RPC_URL` can point to
another free Base mainnet endpoint. The script caches blocks, receipts and
state reads under the lesson's ignored `data/` directory. It writes one row
per transaction to `data/transactions-START-END-minN.csv`. The CSV includes
the hash, target, zero-based position in the block, status, gas, log count,
fees in wei, and any token route the script matched.

## What it does

1. Read each block with all its receipts. Check the parent hashes, every
   transaction hash and position, the order of the logs, and the gas total
   against the header. Deposits count towards block gas. Their L2 fee is zero.
   For ordinary transactions the CSV separates execution, L1 data and operator
   fees. See [PF-64](../../docs/protocol-facts.md#pf-64).
2. Count a **silent call** when the receipt succeeded, has zero logs, and its
   target had contract code at the end of that block. Exclude deposits,
   creations, plain accounts and accounts with delegation indicators. Read
   code in batches at the block hash. See [PF-67](../../docs/protocol-facts.md#pf-67).
3. For each target with at least five silent calls in the window, inspect
   its other receipts in the same blocks. Resolve pool tokens and check the
   emitter against its factory at the last block hash using Multicall3.
   For pool contracts, the supported swaps in the receipt must form one
   simple loop in log order. Each intermediate token's output must match
   the next input in its smallest unit. At least two different pools must
   participate. A repeated pool or an unverified emitter with a supported
   swap signature disqualifies the route. For Uniswap V4, match one swap
   from the official manager to one factory-verified pool. Require two swap
   logs and exactly three ERC-20 transfers that agree on token, amount and
   address all the way from the target back to itself.
   [Batch reads](../../docs/protocol-facts.md#pf-22) ·
   [Base deployments](../../docs/protocol-facts.md#pf-68) ·
   [Event layouts](../../docs/protocol-facts.md#pf-69)
4. A **fill** is a successful receipt with a matching loop. A **cycle target**
   has at least one fill and meets the silent-call threshold. For each
   frequently called contract, the attempt count is every ordinary call to
   that contract in the window. Fills, silent calls, reverts and other
   logged successes add up to attempts. The fill rate is fills divided by
   attempts. The gas shares below divide by all gas **used** in the window.

## Observed

On November 30, 2026, the public endpoint returned 64,190,607 as finalized.
The first screen covered its last 60 blocks. We then extended it to 300
blocks with the same end and the same five-call threshold. The short
window is included in the long one.

| | 64,190,548–64,190,607 | 64,190,308–64,190,607 |
|---|---:|---:|
| UTC, first to last block | 08:48:05.200–08:48:17.000 | 08:47:17.200–08:48:17.000 |
| Transactions | 1,251 | 6,448 |
| Block gas used | 214,876,748 | 1,056,575,672 |
| Frequent contract targets screened | 9 | 21 |
| Of those, targets with a verified DEX swap | 3 | 5 |
| Targets with a matched cycle | 0 | 1 |
| All successful silent contract calls | 222 | 1,055 |
| Their share of block gas | 3.622% | 3.487% |
| All reverted transactions | 88 | 929 |
| Their share of block gas | 2.887% | 5.567% |
| All calls at cycle targets, share of block gas | 0% | 0.196% |
| Silent calls at cycle targets, share of block gas | 0% | 0.024% |
| Reverts at cycle targets, share of block gas | 0% | 0% |

One contract qualified in blocks 64,190,308–64,190,607. The script prints
the same breakdown for every screened target, including those with zero
matched cycles.

| Target | Attempts | Fills | Fill rate | Silent | Reverted | Other logged | Silent gas | Silent fees (wei) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `0xecd4ccce64c13499895a61cf9f16bcf3280167cd` | 16 | 9 | 56.25% | 7 | 0 | 0 | 250,720 | 5,678,550,541,109 |

![In Base blocks 64,190,308–64,190,607, one of 21 screened targets had a matched cycle. Its 16 calls comprised 9 fills and 7 silent successes, with 0 reverts and 0 other logged successes.](figures/call-outcomes.svg)

In the 300 blocks, silent calls at this target used 250,720 gas. Reverts
across all targets used 58,824,094 gas, or 5.567% of the total. By
transaction count the reverted share was 929/6,448 (14.408%) across the
window and 0/16 at the cycle target. In the 60-block screen there was no
qualifying contract, so the fill rate there has no denominator.

## Reading the result

In the 300 blocks, all 204 calls to
`0x998b2f003e79c01b88b3cdbfde90cadef53d996b` succeeded
without logs. They used 8,057,802 gas. The window contains no trade at that
target to explain what it did. The target with seven silent calls provided
much stronger evidence because its other receipts showed both legs.

At block 64,190,402, position 2, the cycle target paid 70,144,717 units
of token `0x8335…2913` to a PancakeSwap V3 pool. The next pool received
616,963,057,787,927,967,344 units of `0x29cc…bdca` and paid 70,190,528
units of the first token back to the target. The difference was 45,811
units before the transaction fee. Both swap logs and all three transfers
are in the receipt. [Round-trip transaction](https://basescan.org/tx/0x97f366982e49b83f5c0cee88552adcbedd04f000e7ee88c898a9945c51028a12)

Six of this target's nine fills used the V4 manager. In block 64,190,391,
one of those receipts shows 18,571,644 units of the first token paid out
and 18,611,217 returned. The transfer between the manager and the other
pool exactly matches both swap amounts for the intermediate token.
[V4 round-trip transaction](https://basescan.org/tx/0x3fb52e529683d196a5163faa227ad72447c8eef04f397cb791b7095328243b93)

A different target used two pools at block 64,190,548. Both pools took
`0xe0cd…` and paid out `0x8335…`. This was a split sale. Counting two
swap logs as a fill would have misclassified it. [Split-sale transaction](https://basescan.org/tx/0x5c6703bc4107e648268c97f93152bca802930e729728f27ba635451b54330640)

Solmaz, Heimbach, Vonlanthen and Wattenhofer attributed **51%** of Base
gas in Q1 2025 to identified cyclic-arbitrage contracts. Their no-swap
DEX interactions, including reverts, used **48% of all gas**. They used
traces to see calls into DEX contracts. Over the paper's longer August
2023–May 2025 window, **6.3%** of DEX-interacting transactions at those
contracts on Base executed a trade, compared with **95.8%** on Ethereum.
That trade measure requires a swap. This lesson requires a recognized
round trip for each fill and includes every ordinary call to the target
in its denominator. [Paper, sections 4 and 5](https://arxiv.org/html/2506.14768v2#S4)

Base introduced a minimum base fee after the paper's window. The execution
base fee in these 300 headers ranged from 5,000,000 to 5,026,706 wei per gas.
During the paper's window, blocks were two seconds apart. Base subsequently
introduced 200 ms Flashblock preconfirmations, then replaced them with
canonical blocks at that cadence. Each of the 299 adjacent header timestamps
here was 200 ms apart. Sixty consecutive blocks now cover much less time
in which a seldom-filled contract can reveal what it trades.
[Fee changes](../../docs/protocol-facts.md#pf-65) · [Block timing](../../docs/protocol-facts.md#pf-66)

## What this lesson cannot tell

- **What silent calls did.** The public endpoint rejects transaction traces.
  A successful receipt with no logs can come from a price check, a state
  update, or unrelated work. A failed receipt shows that execution failed
  and consumed gas. It does not reveal which operation failed. [Endpoint check](../../docs/protocol-facts.md#pf-63)
- **Who earned money.** A round trip identifies trading activity at a
  transaction target. A router may serve many callers. The receipt alone
  does not assign ownership or measure net profit after gas.
- **What escaped the filter.** Other venues, split routes, complex V4
  settlements, and contracts with fewer than five silent calls can be
  missed. Unrecognized event types can also hide additional legs. Code is
  checked at block end, so a deployment or delegation change within the
  same block can affect the classification.
- **A chain-wide rate or a trend.** A contract with zero observed fills
  cannot enter the cycle group. The longer sample spans just 59.8 seconds
  from first header to last. Its rates cannot establish how often other
  bots traded or the effect of either Base upgrade.

## Offline checks

The tests use synthetic receipts and need no network. After an online run,
the second command replays the default window using only the cached inputs.

```bash
python3 -m unittest discover -s lessons/17-probes-on-base
python3 lessons/17-probes-on-base/probes.py --offline
```

Regenerate the figure with `python3 lessons/17-probes-on-base/figures.py`.
