# Lesson 30: a census of executed atomic arbitrage on Base

In one finalized minute on Base, 12 transactions met the swap-loop rule.
Eight left a surplus in WETH and four in USDC. Each WETH loop gained more
than its transaction fee. Together their fees consumed 53.42% of their
gross WETH gain. For comparison, lesson 21 recorded 12 matches in an earlier
ten-minute window on Ethereum, blocks 26,527,425–26,527,474.

## Run it

Run from the repository root with Python 3.10 or newer. The default range is
the finalized Base window below.

```sh
python3 lessons/30-arbitrage-census-on-base/census.py --summary
```

Omit `--summary` to get one JSON object with a `transactions` array.
Each match has one entry with addresses, directed swap legs, raw amounts,
block position and fees. Use `--blocks FIRST LAST`
for another inclusive finalized range. The free Base endpoint needs no
account. Each HTTP exchange is saved under `data/raw/`, keyed by
provider and request. The request record includes the full RPC parameters,
UTC time, HTTP status and `Retry-After` for each attempt. Decompressing a
`*.body.gz` file once gives the exact response body, including any HTTP content
encoding. A later online run checks finality again and resumes from saved
pinned requests. Offline replay checks those bytes, then repeats the receipt
and factory checks. The older `receipts-v3/` and `pools/` caches contain only
processed results. [Base endpoint](../../docs/protocol-facts.md#pf-63)

## What it does

1. Read the header before the window, then check the blocks back from the
   pinned end hash. Match each receipt to its transaction hash and position.
   Check cumulative gas, block gas, log order and log identities. Compare
   receipt blooms to log presence and the combined bloom to the header. For
   each block with logs, start at the last transaction hash in the header.
   Read individual receipts backward. Check each receipt's identity and
   that its bloom agrees with the presence of logs. At the first receipt
   with logs, compare its identity and full log list with the last log-bearing
   receipt in the bulk response. These checks run before filtering any events.
   [Receipt checks](../../docs/protocol-facts.md#pf-179)
2. Examine every successful receipt with at least two recognized swaps.
   Use the pool types from lesson 17, including Aerodrome and PancakeSwap.
   Batch token and factory checks at the receipt's block hash. For Uniswap V4,
   require one official manager swap, one verified partner pool, and exactly
   three ERC-20 transfers that connect the target and both venues in the
   amounts shown. Ignore unrelated ERC-721 transfers. Identify the V4 pool
   by its pool ID. [Base factories](../../docs/protocol-facts.md#pf-68) · [Swap events](../../docs/protocol-facts.md#pf-69) · [Multicall3](../../docs/protocol-facts.md#pf-22)
3. Follow token flows through every recognized swap in the receipt. A match
   visits distinct pools and tokens, returns to the start and leaves a surplus
   in exactly one token. Each intermediate output must equal the next input
   in whole base units. This also works when callback logs arrive out of route
   order. To screen for a same-block sandwich, look for an earlier losing loop
   that the profitable loop reverses on the same pools. The opening loss and
   closing gain must be in the same token. The two transactions must share a
   sender, or share a target with the opening loop's final output equal to the
   closing loop's first input. Between them, a sender distinct from both outer
   senders must trade in the opening direction on a shared pool. For V2,
   Base identifies that direction from the net change in each token's pool
   balance. Use each opening at most once.
   [Loop and sandwich rules](../21-atomic-arbitrage-census/README.md#what-it-does)
4. Record gross gain in the surplus token and charge the full transaction's
   fee to that loop. Keep L2 execution, L1 data and operator fees separately.
   Select the operator fee formula by block time. Check that the presence of
   `daFootprintGasScalar` in each ordinary receipt agrees with the fork schedule.
   Compare WETH gain and ETH fees in equal base units. Count positions from
   one among all transactions, including deposits. Measure elapsed time from
   the preceding header to the final included header. If a post-Denim header
   in that span lacks `timestampMs`, stop the scan. [Fees](../../docs/protocol-facts.md#pf-64) · [Block timing](../../docs/protocol-facts.md#pf-66) · [Base token units](../../docs/protocol-facts.md#pf-181)

## Observed

Base mainnet, November 30, 2026. The range was fixed before reading the swaps.
The rescan read all 300 blocks and their receipts again, using the factory
checks cached at the same block hashes.

| Boundary | Block | UTC | Block hash |
| --- | ---: | --- | --- |
| Preceding header | 64,255,483 | 12:24:32.200 | `0xffd97bf61dc078281fa40062a931d701ba74beebd84506a8ea1af7bacbccd24d` |
| First included | 64,255,484 | 12:24:32.400 | `0xc8f8b8e3211d6da698bfb6eaae096d25406935a5b5489e51cb3b40f7b7dbf287` |
| Last included, selected at finality | 64,255,783 | 12:25:32.200 | `0x9fdb6d537dd60e45fe262e1f93806cba542ab01c41cf0999e3d22a0e1490b045` |

Of 7,892 receipts, 1,452 reported failure and 6,247 succeeded with fewer
than two recognized swaps. Of the 193 remaining candidates, 12 matched.
Each of the other 181 was counted under its first rejection reason. An
unverified pool accounted for 105, an unresolved V4 route for 46 and a
failure to form a simple cycle for 28. One stopped at mismatched intermediate
amounts and one at an undecodable swap.

Checking every recognized non-V4 swap emitter against its block's factory
results found an unverified emitter in 122 candidates. These included all
105 classified as `unknown_pool`, 16 classified as `unresolved_v4` and
one classified as `unsupported_swap`. In three of the 46 `unresolved_v4`
receipts, the only V4-signature log came from an address other than the
official manager. The sandwich screen removed no matches. Nine blocks
contained one match each, one contained three and the other 290 contained none.

| Base block · receipt | Position | Pools | Gross gain | L2 execution (wei) | L1 data (wei) | Total fee (wei) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [64,255,515](https://basescan.org/tx/0xf4bf5608177aaedcb39f2661d4e9bf5486305c46d414c612f4cc9258ffb3dbc8) | 116/129 | 2 | 0.000001259063567865 WETH | 1,201,534,780,896 | 2,834,815,245 | 1,204,369,596,141 |
| [64,255,516](https://basescan.org/tx/0x2faeefe05c7baf5fb9924bab6bf0f70558866c95f5b971a1601ce48297b07849) | 17/62 | 2 | 0.000005538813778818 WETH | 3,921,551,925,508 | 2,876,281,993 | 3,924,428,207,501 |
| [64,255,543](https://basescan.org/tx/0x5b95f18088bcedca5d9f7bd3f353653775c3576debd8d7944d64622907ef31d7) | 34/67 | 4 | 0.000016587963125775 WETH | 2,372,139,000,000 | 4,678,814,361 | 2,376,817,814,361 |
| [64,255,544](https://basescan.org/tx/0xde593c2e92a6e0283b962c87754dbe299ea02ca505c1fdefa772fec5a651631d) | 26/32 | 2 | 0.004034 USDC | 2,082,384,683,400 | 2,720,424,601 | 2,085,105,108,001 |
| [64,255,550](https://basescan.org/tx/0x7cab991dded986c8df6778fa512a3ab5cdc71af0fb22bbd9a22d72dbd98ad669) | 5/30 | 3 | 0.009445 USDC | 4,775,339,663,605 | 3,157,008,306 | 4,778,496,671,911 |
| [64,255,550](https://basescan.org/tx/0xaf72778753c63f0a40c0c55ad36e95c6eeacf0a6e5bfdedb7ab8ae3208489e5a) | 9/30 | 3 | 0.00000368344440708 WETH | 3,243,054,477,467 | 3,369,063,248 | 3,246,423,540,715 |
| [64,255,550](https://basescan.org/tx/0x123b7eb33fa94bec60070c6904cfef5e61a0c4b31c032316af1e9d71f8fc7dc5) | 21/30 | 2 | 0.000001193565254288 WETH | 1,107,973,660,128 | 2,583,212,580 | 1,110,556,872,708 |
| [64,255,552](https://basescan.org/tx/0x04b903245f7e324c10ea875cb3e5184af0611d1647868de5e822825e484f13fa) | 34/39 | 2 | 0.000001861963775949 WETH | 1,564,935,274,592 | 2,558,264,940 | 1,567,493,539,532 |
| [64,255,553](https://basescan.org/tx/0xa578a402fd2ab3cfff54e2654f262c38a4d86d97e9d411e0f4f52065a8a38e3a) | 11/25 | 3 | 0.005392 USDC | 2,876,883,697,590 | 3,356,589,428 | 2,880,240,287,018 |
| [64,255,587](https://basescan.org/tx/0x76ca625a9fd1e9e403ae1a45997d3e8cc3ee0eb6f1ca7d298ea9e2eb31d3317c) | 8/13 | 2 | 0.002723 USDC | 1,449,765,496,548 | 2,392,920,148 | 1,452,158,416,696 |
| [64,255,671](https://basescan.org/tx/0xf0a6adb4045199658b7f746496fecdfa8a5b928d8de73073e354a4954b1faf0c) | 14/83 | 3 | 0.000017567677177311 WETH | 11,069,840,880,640 | 3,345,352,773 | 11,073,186,233,413 |
| [64,255,760](https://basescan.org/tx/0xbe5d65928f5aa113c8b80cec988337b1477cb441aca4089246886810868900d5) | 104/141 | 4 | 0.00000239086156877 WETH | 2,245,512,776,352 | 4,531,790,827 | 2,250,044,567,179 |

The eight WETH gains totaled 0.000050083352655856 WETH, with
26,753,320,371,550 wei spent on their fees. The four USDC gains totaled
0.021594 USDC, with a median of 0.004713 USDC. Across all 12 matches,
L2 execution cost 37,910,916,316,726 wei and L1 data cost 38,404,538,450 wei.
The operator fee was zero on every match.

![In Base blocks 64,255,484–64,255,783, each bar shows the full transaction fee divided by that match's gross WETH gain. In table order the eight shares were 95.66%, 70.85%, 14.33%, 88.14%, 93.05%, 84.18%, 63.03% and 94.11%. The combined share was 53.42% and the median was 86.16%.](figures/base-loops.svg)

Eleven senders accounted for the 12 matches. One sender appeared twice.
Two targets received five matches apiece. The other two received one each.
The rule sets no minimum number of calls to a target. Each match uses
swap logs from one receipt, factory reads at its block hash and the
sandwich screen over the preceding receipts in that block.
[First five-match target](https://basescan.org/address/0xee41571438c32bd9cc6e057549b622b3e90e3f09) · [Second five-match target](https://basescan.org/address/0x2c1198d3c540dbb993ec0b2800ed5f2aa15297e3)

Of the 12 matches, six had more transactions before them than after them.
Five had fewer. The match at position 34 of 67 in block 64,255,543 had
33 transactions on each side. In block 64,255,550, matches occupied positions
5, 9 and 21 of 30. In all 300 blocks
the first two transactions were deposits. [Base block layout](../../docs/protocol-facts.md#pf-66)

## Reading the result

Both windows are from November 30, 2026. Ethereum's included blocks ran from
10:14:35 to 10:24:23 UTC. Its preceding block was at 10:14:23 UTC. Counting
from that parent gives 600 seconds for 50 blocks, just as the Base parent
gives 60 seconds for 300 blocks. The spans from first included header to
last were 588 seconds and 59.8 seconds respectively. The Ethereum figures
come from the 12 rows published in lesson 21 at `272b8b7`. On 2026-12-01 UTC the full rescan checked the last log-bearing receipt
in each block with logs. It found the same 12 transactions and no losing
opening among the 13,897 receipts. [Archived Ethereum rows](https://github.com/R1cK-ChaN/onchain-arb/blob/272b8b7f225ab57963e237c9da44d30bfd1b3662/lessons/21-atomic-arbitrage-census/transactions.md) · [Lesson 21's rescan](../21-atomic-arbitrage-census/README.md#reading-the-result) · [Ethereum preceding header](https://etherscan.io/block/26527424)

| Metric | Base 64,255,484–64,255,783 | Ethereum 26,527,425–26,527,474 (archived) |
| --- | ---: | ---: |
| Matches / blocks / minutes | 12 / 300 / 1 | 12 / 50 / 10 |
| Matches per block | 0.04 | 0.24 |
| Matches per minute | **12.00** | **1.20** |
| WETH-gain transactions | 8 of 12 | 11 of 12 |
| Median gross gain in WETH, WETH routes only | 0.000003037152987925 | 0.000129540121551214 |
| Median fee in ETH, all matches | 0.000002313431190770 | 0.000072633013425010 |
| Total fees / total gross gain, WETH routes only | 53.42% | 33.34% |
| Median of each WETH route's fee / gain | 86.16% | 54.96% |

![In the November 30 windows, Base recorded 12.00 matches per minute and 0.04 per block. The archived Ethereum rows give 1.20 and 0.24 respectively.](figures/match-rates.svg)

The two windows recorded the same number of matches. Base had more per
minute, fewer per block and a lower median fee. Base fees include L1 data.
Ethereum fees here cover execution. Five Base matches used only swap
signatures that lesson 21 reads. One needed V4 and six used other Base
signatures. Base also checks the emitter against its factory. Lesson 21
accepts compatible emitters with usable token getters. Its archived sandwich
screen requires a V2 middle trade to show a single input and a single output.
Base can also recognize its direction when one token moves both ways.
Neither scan found a losing opening in the receipts it processed, so this
difference did not affect either reported count.

The earlier Base minute at blocks 64,234,373–64,234,672 reported four
matches. Its only WETH loop spent 97.87% of its gain on fees. In the new
minute the eight WETH loops together spent 53.42%, and the median share
per loop was 86.16%. The 2026-12-01 UTC rescan checked all 6,917 receipts in the earlier
minute with the current Base rules. It reproduced the four matches and the
97.87% fee share. We found no raw bulk replies from the original
scan to compare byte for byte with the reread.
The four USDC gains on Base and the one USDT gain in the Ethereum rows
have no ETH price in this comparison.

## What this lesson cannot tell

- These non-overlapping samples cover one Base minute and ten earlier Ethereum
  minutes. Trade flow, venue coverage and block size all differ. The observed
  match rates and fee shares cannot establish a typical arbitrage rate, a
  trend, or the effect of a chain's fees or sequencing rules.
- A receipt shows gross exchange flows. Loan charges, other transfers and
  direct payments can change what a trader kept. A shared target can serve
  unrelated users. We did not trace calls, attribute owners or reconcile
  account balances. Silent probes, cross-transaction trades, split routes and
  unrecognized venues can escape the count.
- The same-block screen can miss a sandwich across blocks or addresses.
  A batch of separate users' swaps can also fit the loop rule. Bulk receipts
  and individual receipts came from the same provider. We did not rebuild the
  receipt trie on either chain.

## Offline checks

On 2026-12-01 UTC we started with an empty `data/` and reread both Base
ranges from `mainnet.base.org`, including the pool calls at each candidate
block hash. The older cache held compact blocks, pool results and two
reports. All 21 fields of its main-window report agreed with the new scan.
For Ethereum we checked the 12 archived rows individually, then ran the
detector from `272b8b7` on every receipt in the original 50 blocks.
PublicNode supplied the headers and receipts. After dRPC returned HTTP
429 on historical state, MEV Blocker’s archive supplied the token reads.
The three archived source files in `data/archived/272b8b7/` are checked
against their SHA-256 digests. A first online run needs that Git revision
locally or the archived files installed with the evidence.

For these windows the runs made 1,502 HTTP attempts. We saved all 1,498
response bodies, including eight HTTP 429 replies. Four attempts ended
before an HTTP status arrived. The 88 comparison groups cover the receipt
counts, individual transactions, fee and gain calculations, both comparison
columns and both figures. All agreed with the publication. With networking
disabled, replay produced the same report bytes as the online runs.

From the repository root, run the hand-made tests or inspect a window.

```sh
L=lessons/30-arbitrage-census-on-base
python3 -B -m unittest discover -s "$L" -v
python3 -B "$L/census.py" --offline --blocks 64255484 64255783
python3 -B "$L/census.py" --offline --blocks 64234373 64234672
python3 -B "$L/historical.py" --offline
python3 -B "$L/historical.py" --offline --full-window
```

With the evidence installed, `sh "$L/data/replay.sh"` runs all four replays
and compares each output with its online counterpart using `cmp`.
It also rebuilds `data/online/comparison.json`, including both SVGs rendered
in memory. Each entry gives the published and replayed values and the report
they came from. The last line of a successful replay is `REPLAY OK`.
