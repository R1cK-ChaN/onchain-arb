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

The default reproduces Base blocks 64,209,518–64,209,817. To repeat the
shorter observation below, or to pick a new finalized end block once:

```bash
python3 lessons/17-probes-on-base/probes.py --end 64209817 --blocks 60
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
   from the official manager to one factory-verified pool. Require two
   supported swap logs and exactly three ERC-20 transfers. The tokens, amounts
   and addresses must match all the way back to the target. Ignore other
   event types.
   [Batch reads](../../docs/protocol-facts.md#pf-22) ·
   [Base deployments](../../docs/protocol-facts.md#pf-68) ·
   [Event layouts](../../docs/protocol-facts.md#pf-69)
4. A **fill** is a successful receipt with a matching loop. A **cycle target**
   has at least one fill and meets the silent-call threshold. For each
   screened target, count an ordinary call as an attempt only if the target
   had nonempty code without a delegation indicator at the end of that call's
   block. The CSV uses this rule for `frequent_contract_call` and
   `cycle_target_call`. Fills, silent calls, reverts and other logged
   successes add up to attempts. The fill rate is fills divided by
   attempts. The gas shares below divide by all gas **used** in the window.

## Observed

On November 30, 2026, the public endpoint returned 64,209,817 as finalized.
The first screen covered its last 60 blocks. We then extended it to 300
blocks with the same end and the same five-call threshold. The short
window is included in the long one.

| | 64,209,758–64,209,817 | 64,209,518–64,209,817 |
|---|---:|---:|
| UTC, first to last block | 09:52:07.200–09:52:19.000 | 09:51:19.200–09:52:19.000 |
| Transactions | 1,159 | 6,840 |
| Block gas used | 203,188,100 | 1,158,211,312 |
| Frequent contract targets screened | 11 | 19 |
| Of those, targets with a verified DEX swap | 3 | 6 |
| Targets with a matched cycle | 0 | 1 |
| All successful silent contract calls | 227 | 1,354 |
| Gas used by those calls (% of block gas) | 8,123,678 (3.998%) | 51,637,768 (4.458%) |
| All reverted transactions | 153 | 1,050 |
| Gas used by those transactions (% of block gas) | 12,622,980 (6.212%) | 69,348,564 (5.988%) |
| Gas used by all attempts at cycle targets (% of block gas) | 0 (0%) | 2,115,603 (0.183%) |
| Of that, gas used by silent calls (% of block gas) | 0 (0%) | 242,175 (0.021%) |
| Of that, gas used by reverts (% of block gas) | 0 (0%) | 0 (0%) |

One contract qualified in blocks 64,209,518–64,209,817. The script prints
the same breakdown for every screened target, including those with zero
matched cycles.

| Target | Attempts | Fills | Fill rate | Silent | Reverted | Other logged | Silent gas | Silent fees (wei) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `0xecd4ccce64c13499895a61cf9f16bcf3280167cd` | 15 | 7 | 46.667% | 7 | 0 | 1 | 242,175 | 1,458,557,936,464 |

![In Base blocks 64,209,518–64,209,817, 1 of 19 screened targets had a matched cycle. Its 15 attempts comprised 7 fills, 7 silent calls, 0 reverts and 1 other logged success.](figures/call-outcomes.svg)

By transaction count, 1,050/6,840 (15.351%) reverted in the 300 blocks,
including 0/15 at the cycle target. In the 60-block screen there was no
cycle target, so the fill rate for that group has no denominator.

## Reading the result

In the new 300-block window, the 218 calls to
`0x998b2f003e79c01b88b3cdbfde90cadef53d996b` used 8,616,526 gas.
All 218 receipts showed success and contained no logs. None recorded a swap.
The receipts do not show what the calls did internally.

The earlier screen at blocks 64,190,308–64,190,607 reported 9/16 fills
(56.25%) at the same cycle target that now shows 7/15 (46.667%).
All five matched V4 receipts in the new window had exactly five logs, so
the extra-event fix did not change its count. The complete earlier window
was not replayed with the fix.

At block 64,209,538, position 6, the cycle target paid 3,743,476 units of
`0x8335…2913` to an Aerodrome Slipstream pool. A PancakeSwap V3 pool
received 35,666,306,307,475,833,206 units of `0xbf92…7cdd` and returned
3,747,904 units of the starting token to the target. The difference was
4,428 units before fees. Both swaps and all three transfers are in the
receipt. [Round-trip transaction](https://basescan.org/tx/0xed7578f97078f8a2450d1ea0282ff67ed28560b8390ba68fcea898f3b56463e7)

At block 64,209,720, the same target paid 14,709,533 units of
`0x8335…2913` to the V4 manager. The manager sent 42,402,275,914,692,892,096
units of `0x624e…8831` to a Uniswap V3 pool. The pool returned 14,712,531
units of the starting token to the target.
[V4 round-trip transaction](https://basescan.org/tx/0xfe12ab2a4d5f934b780286595505af2c553df7f5cca996002d53f2c07f0d27ad)

A different target used two pools at block 64,209,593. Both pools took
`0xe0cd…` and paid out `0x8335…`. This was a split sale. Counting two
swap logs as a fill would have misclassified it. [Split-sale transaction](https://basescan.org/tx/0xed827b4622d486330f6c9cbd1c99362f275c05975cf6a973962d0299f1721229)

Solmaz, Heimbach, Vonlanthen and Wattenhofer attributed **51%** of Base
gas in Q1 2025 to identified cyclic-arbitrage contracts. Their no-swap
DEX interactions, including reverts, used **48% of all gas**. They used
traces to see calls into DEX contracts. Over the paper's longer August
2023–May 2025 window, **6.3%** of DEX-interacting transactions at those
contracts on Base executed a trade, compared with **95.8%** on Ethereum.
That trade measure requires a swap. This lesson requires a recognized
round trip for each fill. Its denominator counts ordinary calls to screened
targets that passed the code check at the end of the call's own block.
[Paper, sections 4 and 5](https://arxiv.org/html/2506.14768v2#S4)

Base introduced a minimum base fee after the paper's window. The execution
base fee in these 300 headers ranged from 5,000,000 to 5,032,602 wei per gas.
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
