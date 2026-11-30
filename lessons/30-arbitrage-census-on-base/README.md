# Lesson 30: a census of executed atomic arbitrage on Base

In one minute on Base, four transactions closed a swap loop with a gain. Three
left a surplus in USDC. The fourth gained 0.000002023264716533 WETH and spent
97.87% of that gain on fees. The Ethereum window in lesson 21 had 12 matches
in ten minutes. Both counts require the intermediate token amounts to match
exactly within one successful transaction. [Ethereum census](../21-atomic-arbitrage-census/README.md)

## Run it

Run from the repository root with Python 3.10 or newer. The default range is
the finalized Base window below.

```sh
python3 lessons/30-arbitrage-census-on-base/census.py --summary
```

Omit `--summary` for one JSON row per match, including addresses, directed
swap legs, raw amounts, block position and fees. Use `--blocks FIRST LAST`
for another inclusive finalized range. The free Base endpoint needs no
account. The first run caches checked blocks and pool reads in this lesson's
ignored `data/` directory. Later online runs check the chain, finality and
window boundaries before reusing the cache. [Base endpoint](../../docs/protocol-facts.md#pf-63)

## What it does

1. Read the header before the window, then check the blocks back from the
   pinned end hash. Match each receipt to its transaction hash and position.
   Check cumulative gas, block gas, log order and log identities. Compare
   receipt blooms to log presence and the combined bloom to the header. For
   each block with logs, read the last log-bearing receipt separately and
   compare its full log list. These checks run before filtering any events.
   [Receipt checks](../../docs/protocol-facts.md#pf-179)
2. Examine every successful receipt with at least two recognized swaps.
   Use the pool types from lesson 17, including Aerodrome and PancakeSwap.
   Batch token and factory checks at the receipt's block hash. For Uniswap V4,
   require one official manager swap, one verified partner pool, and exactly
   three ERC-20 transfers that connect the target and both venues in the
   amounts shown. Identify the V4 pool by its pool ID. [Base factories](../../docs/protocol-facts.md#pf-68) · [Swap events](../../docs/protocol-facts.md#pf-69) · [Multicall3](../../docs/protocol-facts.md#pf-22)
3. Follow token flows through every recognized swap in the receipt. A match
   visits distinct pools and tokens, returns to the start and leaves a surplus
   in exactly one token. Each intermediate output must equal the next input
   in whole base units. This also works when callback logs arrive out of route
   order. Apply lesson 21's same-block sandwich screen. It pairs a profitable
   reverse loop with a preceding losing loop when the outer transactions link
   by sender or by target and amount, and a third sender trades in the opening
   direction on a shared pool between them. Use an opening at most once.
   [Loop and sandwich rules](../21-atomic-arbitrage-census/README.md#what-it-does)
4. Record gross gain in the surplus token and charge the full transaction's
   fee to that loop. Keep L2 execution, L1 data and operator fees separately.
   Compare WETH gain and ETH fees in equal base units. Count positions from
   one among all transactions, including deposits. Measure elapsed time from
   the preceding header to the final included header, using milliseconds on
   Base. [Fees](../../docs/protocol-facts.md#pf-64) · [Block timing](../../docs/protocol-facts.md#pf-66) · [Base token units](../../docs/protocol-facts.md#pf-181)

## Observed

Base mainnet, November 30, 2026. The range was fixed before reading the swaps.

| Boundary | Block | UTC | Block hash |
| --- | ---: | --- | --- |
| Preceding header | 64,234,372 | 11:14:10.000 | `0xf167ffbfa3085945a04282c089df19c8d1678f81eb24766a6bef6f65ce1c951b` |
| First included | 64,234,373 | 11:14:10.200 | `0x46bc4aa2c72cfbbf6b4f699fde775adb4fd9dac92af738981c57c3092662b84c` |
| Last included, selected at finality | 64,234,672 | 11:15:10.000 | `0x079af2f29ea3ef3fdbf3c998ddec2bf8a8cc648265e5f441ab40fae4d154d708` |

Of 6,917 receipts, 929 reported failure and 5,862 reported success with fewer than two
recognized swaps. Of the 126 remaining candidates, 67 contained an unverified
pool, 25 had an unresolved V4 route and 30 failed the simple-loop test. Four
matched, each in a different block. The other 296 blocks had zero matches.
The sandwich screen removed none.

| Base block · receipt | Position | Pools | Gross gain | L2 execution (wei) | L1 data (wei) | Total fee (wei) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [64,234,472](https://basescan.org/tx/0x8c659b5f02a0c8a022f854c6536eb7c69e5a9ea5f49d5d03c6aaa35a3223db6d) | 53/67 | 2 | 0.004957 USDC | 1,050,529,992,610 | 3,328,037,671 | 1,053,858,030,281 |
| [64,234,473](https://basescan.org/tx/0x8f4b81dd694b3cd992fa4384d1bf50db398a21c966082dfd31f96625b261eead) | 19/28 | 3 | 0.000002023264716533 WETH | 1,976,320,551,680 | 3,868,807,013 | 1,980,189,358,693 |
| [64,234,559](https://basescan.org/tx/0xa11fac716dc0bd3befa2f1aa242e1f073add6bf9d8c7661208dd8ef4f513695c) | 29/32 | 2 | 0.002432 USDC | 1,374,940,274,988 | 3,706,793,902 | 1,378,647,068,890 |
| [64,234,649](https://basescan.org/tx/0x3d39c2a7ae899683589181f9a1f69c60271be9be04ec909160c2791b87cbbc16) | 21/26 | 3 | 0.006522 USDC | 1,748,960,400,000 | 6,521,604,761 | 1,755,482,004,761 |

The three USDC gains totaled 0.013911 USDC, with a median of 0.004957 USDC.
Across all four matches, L2 execution cost 6,150,751,219,278 wei and L1
data cost 17,425,243,347 wei. Each operator fee was zero. In block
64,234,473 the WETH surplus exceeded the full fee by just 43,075,357,840 wei.

![In Base blocks 64,234,373–64,234,672, three loops gained USDC. The one WETH loop spent 97.87% of its gross gain on fees.](figures/base-loops.svg)

| Base block | Sender | Top-level target |
| ---: | --- | --- |
| 64,234,472 | [0x207c2407…](https://basescan.org/address/0x207c2407d487548738d69fb56e22f66e898f398b) | [0xecd4ccce…](https://basescan.org/address/0xecd4ccce64c13499895a61cf9f16bcf3280167cd) |
| 64,234,473 | [0x36af22df…](https://basescan.org/address/0x36af22df5fd3cc170a80fbd7d4f33ecfb74b211d) | [0x066047b8…](https://basescan.org/address/0x066047b8798b2769aef52ac1acb5fb1c9f4a1d81) |
| 64,234,559 | [0x0cc716de…](https://basescan.org/address/0x0cc716deb8317c54d02b5833c4a80108a5c1e587) | [0xecd4ccce…](https://basescan.org/address/0xecd4ccce64c13499895a61cf9f16bcf3280167cd) |
| 64,234,649 | [0x4c51f6c4…](https://basescan.org/address/0x4c51f6c415f00f8fcf6d067b4ab5c3a5dce95b58) | [0xf76fe272…](https://basescan.org/address/0xf76fe2725ba63b9efb1732dd6fadb4ff8ad6fa22) |

Each sender accounted for one of four matches (25%). Two senders called the
same target, `0xecd4ccce…`, which accounted for half the matches. Lesson 17
also saw silent calls and fills at this address. Here a target qualified on
the evidence of each receipt alone. All four matches fell in the second half
of their block. The first two positions in each of the 300 blocks were protocol
deposits. [Lesson 17](../17-probes-on-base/README.md#observed) · [Base block layout](../../docs/protocol-facts.md#pf-66)

## Reading the result

Both windows are from November 30, 2026. Ethereum's included blocks ran from
10:14:35 to 10:24:23 UTC. Its preceding block was at 10:14:23 UTC. Counting
from that parent gives 600 seconds for 50 blocks, just as the Base parent
gives 60 seconds for 300 blocks. The spans from first included header to
last were 588 seconds and 59.8 seconds respectively. The Ethereum figures
use lesson 21's published transactions. [Ethereum rows](../21-atomic-arbitrage-census/transactions.md) · [Ethereum preceding header](https://etherscan.io/block/26527424)

| Metric | Base 64,234,373–64,234,672 | Ethereum 26,527,425–26,527,474 |
| --- | ---: | ---: |
| Matches / blocks / minutes | 4 / 300 / 1 | 12 / 50 / 10 |
| Matches per block | 0.01333 | 0.24 |
| Matches per minute | **4.00** | **1.20** |
| WETH-gain transactions | 1 of 4 | 11 of 12 |
| Median gross gain in WETH, WETH routes only | 0.000002023264716533 | 0.000129540121551214 |
| Median fee in ETH, all matches | 0.0000015670645368255 | 0.000072633013425010 |
| Total fees / total gross gain, WETH routes only | 97.87% | 33.34% |
| Median of each WETH route's fee / gain | 97.87% | 54.96% |

![In the November 30 windows, Base had more matches per minute than Ethereum (4.00 versus 1.20) and fewer per block (0.01333 versus 0.24).](figures/match-rates.svg)

The median fee uses the mean of the middle two fees for an even count. The
fee on Base includes the L1 data charge. Ethereum uses lesson 21's execution
fee. The WETH shares use only fees paid by the WETH-gain transactions. The
three USDC gains on Base and the one USDT gain on Ethereum have no ETH price
in this comparison.

The Base minute had more matches per minute and fewer per block. Its median
fee was lower, yet the one WETH loop spent nearly its entire gain on fees.
Coverage also differed. One of the four Base loops needed a V4 event. The
other three used only the two signatures lesson 21 reads. Base checks the
emitter against a known factory, while the Ethereum census accepts compatible
emitters with usable token getters.

## What this lesson cannot tell

- These non-overlapping samples cover one Base minute and ten earlier Ethereum
  minutes. Trade flow, venue coverage and block size all differ. The observed
  rates and fee shares cannot establish a typical rate, a trend, or the effect
  of a chain's fees or sequencing rules.
- A receipt shows gross exchange flows. Loan charges, other transfers and
  direct payments can change what a trader kept. A shared target can serve
  unrelated users. We did not trace calls, attribute owners or reconcile
  account balances. Silent probes, cross-transaction trades, split routes and
  unrecognized venues can escape the count.
- The same-block screen can miss a sandwich across blocks or addresses.
  A batch of separate users' swaps can also fit the loop rule. Bulk receipts
  and individual receipts came from the same provider. We did not rebuild the
  receipt trie or rescan the Ethereum transactions.

## Offline checks

The tests use hand-made receipts. They need neither a network nor a cache.
After an online scan, the second command replays the exact window and returns
the individual matches.

```sh
python3 -m unittest discover -s lessons/30-arbitrage-census-on-base -v
python3 lessons/30-arbitrage-census-on-base/census.py --blocks 64234373 64234672 --offline
```

Regenerate both figures with `python3 lessons/30-arbitrage-census-on-base/figures.py`.
