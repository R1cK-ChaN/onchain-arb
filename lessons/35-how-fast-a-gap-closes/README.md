# Lesson 35: How fast does a gap close?

Across Ethereum blocks 16,805,500–16,805,999, eight price gaps grew wide
enough to clear both pools' fees at the margin. Five disappeared before
their opening block ended. Each closing transaction swapped on just one
of the two watched pools for its pair.

## Run it

From the repository root, use Python 3.10 or later.

```sh
L=lessons/35-how-fast-a-gap-closes
python3 "$L/measure.py" --summary
python3 "$L/measure.py" --blocks 16805000 16805499 --summary
```

Each command reads one 500-block window. MEV Blocker supplies the chain ID,
finalized head and boundary headers, plus three Multicall3 reads pinned to
the parent and final block hashes. Both MEV Blocker and dRPC supply every
100-block log page and every receipt used in the report. The script checks
the boundary headers again after collecting logs. Omit `--summary` to print
the full episode table as JSON.

Each window has its own `data/raw-FIRST-LAST/` directory. Each HTTP attempt
has a `reply.body` with the bytes received and a `request.json` with the host,
request parameters and IDs, attempt number, UTC times, HTTP status and
`Retry-After` header. An interrupted run reuses completed requests and
honors the retry delay. To collect both windows independently again, start
in a copy with an empty `data/` directory. If you have the older decoded
cache, run both online commands once to collect the raw replies. Git ignores
these files.

## What it does

1. Look up the three WETH pairs at both factories. Read token order and
   reserves at the parent of the first block. Use the parent hash and
   final block hash for state calls. On fresh reads and cache hits, check
   each pair label against the ordered token addresses and the USDC pool
   addresses against PF-103.
   [Factories](../../docs/protocol-facts.md#pf-2) · [Token order](../../docs/protocol-facts.md#pf-24) · [Reserves](../../docs/protocol-facts.md#pf-3) · [USDC pools](../../docs/protocol-facts.md#pf-103) · [Multicall3](../../docs/protocol-facts.md#pf-22)
2. Require both providers to return the same watched logs. Sort them by block
   and block-wide log index. Check that transaction indices follow log order
   within each block. A `Sync` replaces the emitting pool's reserves. To label
   it a trade, require an adjacent `Swap` from the same pool and transaction,
   both indexed addresses, an output and a net input. Check the two net amounts
   against the reserve changes. A `Sync` without a following swap still counts.
   Carry both pools forward between writes. Check the six reconstructed end states
   against a pinned reserve read. [Reserve writes](../../docs/protocol-facts.md#pf-5) · [Swap order](../../docs/protocol-facts.md#pf-150)
3. After each write, test both directions against the two-fee band by
   integer cross-multiplication. An episode opens when the marginal gain
   after fees first exceeds zero. It closes when the prices return to the
   band, including its edges. If any reserve is zero, the two prices cannot
   be compared and the replay stops for that window. A jump across the band
   can reverse the profitable direction while keeping the episode open. Count every
   crossing regardless of swap size. Mark a gap inherited from the parent
   or still open at the end. Measure duration only when both ends are known.
   [Lesson 1](../01-two-pool-gap/) · [Fee band](../../docs/protocol-facts.md#pf-133)
4. At the opening reserves, size a WETH round trip with lesson 1's integer
   search. Quote both hops with contract rounding. Limit the input so each
   pool can store its reserves after its hop. The smooth curve bounds
   the search. Of the inputs buying the same first-hop output, the smallest
   gives the largest gain. Rounding or a full input reserve can leave zero
   feasible gain. The JSON gives the opening input and gain in wei. For a
   gap inherited from the parent, the opening position, reserves, input and
   gain are all `null`.
   [Swap arithmetic](../../docs/protocol-facts.md#pf-4) · [Reserve capacity](../../docs/protocol-facts.md#pf-23)
5. Check each receipt used for attribution against the second provider.
   Its identity, sender, target, status and every log must agree. Compare hex
   fields by their value. Check each receipt's bloom against the presence of logs.
   Reject the receipt if either provider marks any log as removed.
   Count the watched pools with a swap in the closing receipt. For a
   two-pool arbitrage, apply lesson 21's rule. The swaps must run in
   opposite directions, one intermediate amount must match exactly, and
   the other token must have a positive surplus. A third V2- or V3-style
   swap excludes this two-pool route from the simple-cycle count. Apply
   lesson 21's same-block sandwich screen using earlier eligible loops and
   intervening trades. Report the surplus in the token earned. If that is
   the countertoken, size the opening quote again in that token. [Lesson 21](../21-atomic-arbitrage-census/) · [V2 events](../../docs/protocol-facts.md#pf-74) · [V3 events](../../docs/protocol-facts.md#pf-75)
6. Record the closing receipt's sender and top-level target. Count distinct
   closing transactions for address concentration. All positions start at
   zero. Within a block, subtract the opening log index from the closing
   index. This distance includes unrelated contracts' logs. Across blocks,
   subtract the opening block number from the closing block number.
   [Transaction order](../../docs/protocol-facts.md#pf-134) · [Log indices](../../docs/protocol-facts.md#pf-179)

## Observed

On Ethereum mainnet, blocks **16,805,500–16,805,999** cover March 11, 2023,
14:41:23–16:23:11 UTC. We selected the next 500 finalized blocks after
the original window of 16,805,000–16,805,499, on the same day of
stablecoin price stress. [Lesson 29](../29-stableswap-against-v2/)

| Boundary | Block | Hash |
| --- | ---: | --- |
| Initial reserves | 16,805,499 | `0xfa71c9dce4c35e1c2954ca611de326032b32993ebec77e34e1e38a2c15015354` |
| First | 16,805,500 | `0xc7fdca1d4570d66b3b4e04ff5435545de4ef0144c5a937cdafb6674c7bf470c3` |
| Last | 16,805,999 | `0x8b7a9ef6672fe249e8730e765709640f53a7778c4d753426f03e2576b8d1fa27` |

We chose USDT and DAI as two other stablecoins already identified by the
course. For each WETH pair, we required both factories to return a pool, a
positive countertoken reserve and at least 100 WETH on each venue at the
parent block. All three pairs passed. This was a depth screen on these
three candidates. [USDC and WETH](../../docs/protocol-facts.md#pf-1) · [USDT](../../docs/protocol-facts.md#pf-76) · [DAI](../../docs/protocol-facts.md#pf-25)

| Pair | Uniswap V2 WETH at 16,805,499 | SushiSwap WETH at 16,805,499 | Episodes in the window | Same block | Later block | Block ends outside |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| WETH/USDC | 22,655.61 | 12,628.33 | 3 | 0 | 3 | 4 |
| WETH/USDT | 14,526.18 | 7,437.60 | 4 | 4 | 0 | 0 |
| WETH/DAI | 4,691.84 | 2,389.28 | 1 | 1 | 0 | 0 |

MEV Blocker and dRPC agreed on all 569 `Sync` and 561 `Swap` logs.
At log collection, MEV Blocker reported finalized block 26,528,720.
For this replay we reused those checked logs and fetched the eight closing
receipts again from both providers. Their identity, sender, target, status
and all 66 log records matched, including the removal flags.

In this window all eight episodes began and ended with a swap, in different
transactions. Five closed in the opening block, at distances of **9, 11, 12,
14 and 94 log positions**. Two closed in the next block. One USDC gap crossed
two block boundaries.

![Across blocks 16,805,500–16,805,999, five gaps closed in the opening block, two in the next block and one two blocks later.](figures/gap-closures.svg)

### Every episode in blocks 16,805,500–16,805,999

The positions below give block / transaction index / `Sync` log index.
The opening quote is the maximum integer gross gain in WETH at that
position. The closing pool's payout is the output of the swap that ended
the gap. Amounts in the table are rounded to six decimals. “One pool” means
the receipt showed a swap on only one of the two watched pools for that
pair, so there was no two-pool gain to measure.

| WETH pair | Opening position | Closing position | Distance | Opening quote (WETH) | Closing pool paid | Two-pool gross (WETH) |
| --- | --- | --- | --- | ---: | ---: | ---: |
| USDT | 16805531 / 0 / 4 | 16805531 / 2 / 15 | 11 logs | 0.005575 | 110.401737 WETH | One pool |
| USDT | 16805573 / 4 / 44 | 16805573 / 5 / 53 | 9 logs | 0.000077 | 11.277700 WETH | One pool |
| USDT | 16805600 / 1 / 6 | 16805600 / 3 / 18 | 12 logs | 0.068155 | 24,603.658377 USDT | One pool |
| USDC | 16805600 / 1 / 9 | 16805602 / 2 / 13 | 2 blocks | 0.000003 | 0.953510 WETH | One pool |
| USDC | 16805865 / 49 / 95 | 16805866 / 0 / 3 | 1 block | 0.013845 | 139,893.179651 USDC | One pool |
| DAI | 16805908 / 1 / 13 | 16805908 / 9 / 107 | 94 logs | 0.055048 | 29.278462 WETH | One pool |
| USDC | 16805911 / 1 / 9 | 16805912 / 5 / 35 | 1 block | 0.001047 | 7.776595 WETH | One pool |
| USDT | 16805995 / 1 / 9 | 16805995 / 4 / 23 | 14 logs | 0.065880 | 10.331297 WETH | One pool |

The eight closing transactions in this window had eight distinct senders
and eight distinct targets. Each address in either column appeared once
(1/8, or 12.5%).

| Closing receipt (block / tx index) | Sender | Top-level target |
| --- | --- | --- |
| [16805531 / 2](https://etherscan.io/tx/0xbdbe9ba5914ced5033b27e7ce3e5a6bd9ada7c2f1f77b9b1c2197c105f10c4f7) | `0xca23c67974f9db8a9a9f2a3842ace05d0e2d1137` | `0x00000000008c4fb1c916e0c88fd4cc402d935e7d` |
| [16805573 / 5](https://etherscan.io/tx/0x2500900817cb718f3de52f7425e87c015debb7d2dc9968390c14b4acd1621394) | `0xd32a30cfe87c0130225175ffef53cd04767c6eff` | `0x7d00a2bc1370b9005eb100004da500924600a2e1` |
| [16805600 / 3](https://etherscan.io/tx/0xd69530a2c5b377a41112d33469a5e34f27741bebd120f2b54e5ad074ae6d706f) | `0x49d6cbfeedaf47e2b3fba4267fefeccbde3f8380` | `0x461e797e32448a189fd34446373799bdc64c5974` |
| [16805602 / 2](https://etherscan.io/tx/0x764cbb7dd9de18f65c59cce286d8cc01a403bc948b4ddc5252736f771d1503e4) | `0xd267fda7ecbe322e64bf807de06e8e2284b72da9` | `0xd1742b3c4fbb096990c8950fa635aec75b30781a` |
| [16805866 / 0](https://etherscan.io/tx/0x085606bc253036c8a945ce39e5bd4451235faa555669769bed7942f569850f71) | `0x76f36d497b51e48a288f03b4c1d7461e92247d5e` | `0x4870525eae23fceb31df613d179ef6275e1b93a9` |
| [16805908 / 9](https://etherscan.io/tx/0xc5b2d483d3d14c71bc3623de4ca9d629cdf9dd2c633aa4365ab106de081add32) | `0x9176bacff8da14b34d588c5483d9e78f32f67c5a` | `0xfc75af64530dd0b98db123b9609fb63296f754ac` |
| [16805912 / 5](https://etherscan.io/tx/0x8c5a49ba47cca5268e89da3a1a7434e1b391769e738a4f5fbce08c7ff1469466) | `0x79b7a69d90c82e014bf0315e164208119b510fa0` | `0xc11ce44147c9f6149fbe54adb0588523c38718d7` |
| [16805995 / 4](https://etherscan.io/tx/0xe1db87b77681aad4ee291c724e21b236c27d5b3f7fd550bd0a7717282896a518) | `0x19e4a1c4095c90800afe8df09512e361755bc161` | `0x0352086e5ce73fc2ec4c41fef56361f7def6ea91` |

## Reading the result

In block 16,805,600, transaction 1 took 34.430812504305941057 WETH from
the SushiSwap USDT pool and put that amount into the SushiSwap USDC pool.
Those writes opened two gaps three log positions apart. The USDT gap closed
12 log positions later in transaction 3. The USDC gap was still open at the
ends of blocks 16,805,600 and 16,805,601. It closed in transaction 2 of
block 16,805,602. [Opening transaction](https://etherscan.io/tx/0x9103797fd52dd59aaab134c31a1dee3f1d24e13672ebf1ae205b4dd3af7297af)

The USDT opening had this window's largest quoted gain, 0.068154519718431654
WETH before gas. The closing swap put 17.08984375 WETH into SushiSwap
and received 24,603.658377 USDT. The receipt contains no swap on the
watched Uniswap V2 USDT pool. It gives the payout for one leg, with no
two-pool round-trip gain to measure. [Closing receipt](https://etherscan.io/tx/0xd69530a2c5b377a41112d33469a5e34f27741bebd120f2b54e5ad074ae6d706f)

This lesson's block-end counts come from carrying its own pools' last
reserves forward to the end of each block. In blocks 16,805,500–16,805,999
a block-end observer saw three of eight episodes. The three USDC gaps
accounted for all four outside snapshots (1 + 1 + 2) among 1,500
pair-by-block observations (3 pairs × 500 blocks). Lesson 2 uses the same
block-end method for USDC over a different window. [Lesson 2](../02-gap-over-time/)

In the preceding window, blocks 16,805,000–16,805,499, the same replay found
ten episodes. Six were visible at a block end, accounting for eight of 1,500
snapshots. One gap closed in transaction 115 of block 16,805,340. Its two
swaps balanced in USDT and left a gross gain of 0.577908719408422105 WETH.
In the new window all eight closing transactions used just one pool of their
watched pair. In both windows, a gap could close between block-end observations. [Earlier closing receipt](https://etherscan.io/tx/0x7041b81361da216ebafa7a0396123558916f9c8293cb4afa97a416dcb91b0591)

## What this lesson cannot tell

A single watched swap reveals the pool's payout. Calculating the sender's
profit would also require other venues, off-chain hedges and existing
inventory. We did not measure gas, builder payments, loan fees or trader
balances. Sender and target addresses do not establish common ownership.

Comparing two RPCs catches omissions when their answers differ. An omission
shared by both providers could escape the check.

A log index measures execution order. Two logs in the same transaction
leave no place for another transaction to enter. Block timestamps do not
measure the time between logs or when a searcher noticed the gap. [Transaction order](../../docs/protocol-facts.md#pf-134)

## Offline checks

After the online runs, rebuild both full reports from their saved HTTP
replies. Neither command needs a network connection or a local node.

```sh
L=lessons/35-how-fast-a-gap-closes
python3 "$L/measure.py" --offline
python3 "$L/measure.py" --offline --blocks 16805000 16805499
```

Regenerate the figure with `python3 lessons/35-how-fast-a-gap-closes/figures.py`.

```sh
python3 -B -m unittest discover -s lessons/35-how-fast-a-gap-closes
```

Hand-made logs cover reversed input order, both token orderings, multiple writes in one transaction, a block with no writes, an inherited gap, a gap open at the end, strict fee boundaries and a jump across the band. Small integer pools check sizing against every possible profitable input. Hand-made receipts cover single-pool closes, mismatched intermediate amounts, an extra venue, a surplus in either token and a sandwich unwind. Tests use no network or downloaded data.

Offline fixtures also check the parent and final block hashes used for pool
reads, the block hash and `requireCanonical` flag in the Multicall3
`eth_call`, the 100 WETH minimum in either token slot, a zero reserve during
a gap and an integer quote down to the last wei. The provider checks cover
a missing standalone `Sync`, a missing swap on another venue and a transfer
that only one provider marked as removed. The figure test counts the gaps
from the opening and closing blocks in the episode table and checks each
row of dots against that count.

On 2026-12-01 UTC we collected both 500-block windows from empty caches.
When we requested blocks 16,805,500–16,805,999, MEV Blocker reported finalized
height 26,534,394. For blocks 16,805,000–16,805,499 it reported 26,534,426.
The boundary recheck returned 26,534,426 in both runs. Of 50 HTTP attempts,
two timed out and succeeded on retry. The hand-made tests exercise HTTP 429
and both forms of `Retry-After`.

Offline replay checked the saved boundary headers, Multicall3 offsets, RPC
reply IDs and retry timing. It compared both providers' log pages and all 18
receipts, including each provider's bloom. Each offline report matched its
online report byte for byte. All published measurements and the figure bytes
matched. The reports differed from the earlier cache only in the finalized
header at collection time. All 18 opening quotes fit both pools. The windows
also agreed on the header and all six pools' reserves at block 16,805,499.
