# Lesson 35: How fast does a gap close?

In 500 Ethereum blocks on March 11, 2023, ten price gaps grew wide
enough to clear both pools' fees at the margin. Four gaps disappeared
before their opening block ended. Only one closing transaction completed a
profitable round trip through both watched pools.

## Run it

From the repository root, use Python 3.10 or later.

```sh
L=lessons/35-how-fast-a-gap-closes
python3 "$L/measure.py" --summary
python3 "$L/measure.py" --offline
```

The first command uses MEV Blocker's free public Ethereum RPC and the
published block range below. It reads logs in 100-block chunks, batches
state reads through Multicall3 and backs off on HTTP 429. The second
command prints all episodes as JSON using the reads cached under the
lesson's ignored `data/` directory. Use `--blocks FIRST LAST` for another
inclusive finalized range. An uncached run needs the historical state.

## What it does

1. Look up the three WETH pairs at both factories. Read token order and
   reserves at the parent of the first block. Use the parent hash and
   final block hash for state calls. Check the USDC pools against PF-103.
   [Factories](../../docs/protocol-facts.md#pf-2) · [Reserves](../../docs/protocol-facts.md#pf-3) · [USDC pools](../../docs/protocol-facts.md#pf-103) · [Multicall3](../../docs/protocol-facts.md#pf-22)
2. Sort all six pools' logs by block and block-wide log index. A `Sync`
   replaces the emitting pool's reserves. A `Swap` immediately following
   it identifies the trade. Check its two net amounts against the reserve
   changes. A `Sync` without a following swap still counts. Carry both
   pools forward between writes. Check the six reconstructed end states
   against a pinned reserve read. [Reserve writes](../../docs/protocol-facts.md#pf-5) · [Swap order](../../docs/protocol-facts.md#pf-150)
3. After each write, test both directions against the two-fee band by
   integer cross-multiplication. An episode opens when the marginal gain
   after fees first exceeds zero. It closes when the prices return to the
   band, including its edges. A jump from one side to the other can reverse
   the profitable direction while keeping the episode open. Count every
   crossing regardless of swap size. Mark a gap inherited from the parent
   or still open at the end. Measure duration only when both ends are known.
   [Lesson 1](../01-two-pool-gap/) · [Fee band](../../docs/protocol-facts.md#pf-133)
4. At the opening reserves, size a WETH round trip with lesson 1's integer
   search. Quote both hops with contract rounding. The smooth curve bounds
   the search. Of the inputs buying the same first-hop output, the smallest
   gives the largest gain. A positive marginal gain can still yield zero
   after rounding. The JSON gives the opening input and gain in wei.
   [Swap arithmetic](../../docs/protocol-facts.md#pf-4)
5. Count the watched pools with a swap in the full closing receipt. For a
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

On Ethereum mainnet, blocks **16,805,000–16,805,499** cover March 11, 2023,
12:59:59–14:41:11 UTC. We chose the first 500 blocks starting at lesson 29's
historical comparison block before counting episodes. This is one short
window on a day of stablecoin price stress. [Lesson 29](../29-stableswap-against-v2/)

| Boundary | Block | Hash |
| --- | ---: | --- |
| Initial reserves | 16,804,999 | `0xa36e0bf1065227253298a8612c3ab7b7c188cd5583b2cf8d0ae9c6822dc26084` |
| First | 16,805,000 | `0x90be845712cebb68dabee3094dd5568869c0fc879ae7613de4522e1a89f3f404` |
| Last | 16,805,499 | `0xfa71c9dce4c35e1c2954ca611de326032b32993ebec77e34e1e38a2c15015354` |

We chose USDT and DAI as two other stablecoins already identified by the
course. For each WETH pair, we required both factories to return a pool, a
positive countertoken reserve and at least 100 WETH on each venue at the
parent block. All three pairs passed. This was a depth screen on these
three candidates. [USDC and WETH](../../docs/protocol-facts.md#pf-1) · [USDT](../../docs/protocol-facts.md#pf-76) · [DAI](../../docs/protocol-facts.md#pf-25)

| Pair | Uniswap V2 WETH at 16,804,999 | SushiSwap WETH at 16,804,999 | Episodes in the window | Same block | Later block | Block ends outside |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| WETH/USDC | 22,759.74 | 12,049.37 | 4 | 2 | 2 | 2 |
| WETH/USDT | 14,553.89 | 7,444.51 | 1 | 1 | 0 | 0 |
| WETH/DAI | 4,717.34 | 2,403.57 | 5 | 1 | 4 | 6 |

Both free providers, MEV Blocker and dRPC, returned the same 695 `Sync`
and 687 `Swap` logs. Their ten closing receipts also agreed on sender,
target, execution status and all 118 log records. The first provider
reported finalized block 26,528,080 at collection.

All ten episodes in this window opened and closed on swaps. Both endpoints
were observed for every episode. Four closed in the opening block, at
distances of **17, 26, 116 and 245 log positions**. Five closed in the next
block. One DAI gap crossed three block boundaries. All ten closers were
separate transactions from their openers.

![In blocks 16,805,000–16,805,499, 4 gaps closed in the same block, 5 in the next block and 1 three blocks later. The only measured two-pool arbitrage closed a same-block gap.](figures/gap-closures.svg)

### Every episode in blocks 16,805,000–16,805,499

The positions below give block / transaction index / `Sync` log index.
The opening quote is the maximum integer gross gain in WETH at that
position. The closing pool's payout is the output of the swap that ended
the gap. Amounts in the table are rounded to six decimals. The final
column gives gross WETH measured on the watched two-pool route. “One pool” means the closing
receipt traded just one of that pair's two pools. Its swap amounts are
available in the JSON. Its profit on another route is unknown here.

| WETH pair | Opening position | Closing position | Distance | Opening quote (WETH) | Closing pool paid | Two-pool gross (WETH) |
| --- | --- | --- | --- | ---: | ---: | ---: |
| DAI | 16805039 / 1 / 13 | 16805040 / 11 / 90 | 1 block | 0.000115 | 8,358.029345 DAI | One pool |
| DAI | 16805048 / 4 / 68 | 16805049 / 2 / 15 | 1 block | 0.015222 | 16,940.740358 DAI | One pool |
| DAI | 16805080 / 0 / 2 | 16805080 / 9 / 118 | 116 logs | 1.117561 | 36,469.304384 DAI | One pool |
| USDC | 16805109 / 47 / 67 | 16805110 / 1 / 13 | 1 block | 0.014865 | 29.386537 WETH | One pool |
| DAI | 16805178 / 0 / 3 | 16805179 / 3 / 19 | 1 block | 0.186825 | 15,126.635965 DAI | One pool |
| USDC | 16805178 / 6 / 104 | 16805178 / 175 / 349 | 245 logs | 0.176507 | 112,844.168623 USDC | One pool |
| USDC | 16805340 / 112 / 156 | 16805340 / 114 / 173 | 17 logs | 0.247704 | 86,939.525591 USDC | One pool |
| USDT | 16805340 / 112 / 159 | 16805340 / 115 / 185 | 26 logs | 0.577916 | 53.979611 WETH | 0.577909 |
| DAI | 16805430 / 48 / 109 | 16805433 / 7 / 131 | 3 blocks | 0.136711 | 5.369301 WETH | One pool |
| USDC | 16805430 / 52 / 127 | 16805431 / 6 / 206 | 1 block | 11.613525 | 8.226721 WETH | One pool |

Across the ten closing transactions in this window there were nine senders
and nine targets. The same sender and target appeared at blocks 16,805,179
and 16,805,431. Each accounted for two of ten closes (20%). All other
senders and targets appeared once.

| Closing receipt (block / tx index) | Sender | Top-level target |
| --- | --- | --- |
| [16805040 / 11](https://etherscan.io/tx/0x0e4e5734f130e68ade674d5a9d306264bb220b7b3dd1e86fc3d8ffafbc424c25) | `0x5884d4003df75f96b925bd4b0ed4a0954191f78a` | `0x2e1440fa4fa0bfd01a56bca0f5b50913d762a572` |
| [16805049 / 2](https://etherscan.io/tx/0xd1d36f0bdb8e07c6cf2a1159d9008429b18f01566ef3b837459e8c280515e263) | `0xa323f6472876f22d78dd5ae347fc460dc3e6d1a2` | `0xac6a9e9ca65d4bcbea3e59c4c40128052bcc8882` |
| [16805080 / 9](https://etherscan.io/tx/0x4d6bb33d6c716293173087c791b9aea3af0174a8d9d56ba95b875f417d4bd833) | `0xaedc891d752f1cc0973df37ee0e1d71fd88cfb42` | `0xfc75af64530dd0b98db123b9609fb63296f754ac` |
| [16805110 / 1](https://etherscan.io/tx/0x5ba1c4c4194d116ef466eb4361ea5e1174a6fe3b8bcf948f5495a44615dbc647) | `0xfae59ceee2a6f7951f5d2778a4abb0ef03bd4c05` | `0xfd0000000100069ad1670066004306009b487ad7` |
| [16805179 / 3](https://etherscan.io/tx/0x4be5aa98a6e85a163bee98fde47ac82c68f2affdf56585b05b3afc93bb4de1da) | `0x30a1b724c9dfe2e12a19ed84878312d199d1519e` | `0x0000000000a84d1a9b0063a910315c7ffa9cd248` |
| [16805178 / 175](https://etherscan.io/tx/0xb38f5337b47d3175b614f9171991727c6a89434ccb816cfeb5fb7ff611a7f27f) | `0x779701c8e02e1f66fc2a315a39527be832e88795` | `0xd6fca65266adac7a35d679ad53dd3aea1f94b95f` |
| [16805340 / 114](https://etherscan.io/tx/0x9f5df4fbcc8edde6cd5fc6a6b32ba66dcd0a7a53d8fa7495d48b3ca980b91fff) | `0x2a903a5188d704437330002b4226c0fdf9f43eeb` | `0x9b7ee9fd51fc044e18d8ff44a1616b04b2ddea75` |
| [16805340 / 115](https://etherscan.io/tx/0x7041b81361da216ebafa7a0396123558916f9c8293cb4afa97a416dcb91b0591) | `0x186a979fb4dd8f84b3b1c609e550e6e57dec3569` | `0x860bd2dba9cd475a61e6d1b45e16c365f6d78f66` |
| [16805433 / 7](https://etherscan.io/tx/0xebbf9bb0b65def2c7bc6b8d3d58c775f4fff435c1ed2f0924b19020c93363096) | `0x79b7a69d90c82e014bf0315e164208119b510fa0` | `0xc11ce44147c9f6149fbe54adb0588523c38718d7` |
| [16805431 / 6](https://etherscan.io/tx/0x1954a4f42017e4488f8dcf35aaf50ef417277c5c766a0efe6120bf948d2d1e50) | `0x30a1b724c9dfe2e12a19ed84878312d199d1519e` | `0x0000000000a84d1a9b0063a910315c7ffa9cd248` |

## Reading the result

In block 16,805,340, transaction 112 took **96.348359166173513561
WETH** from the SushiSwap USDC pool and swapped that same amount in the
SushiSwap USDT pool. It opened two gaps three
log positions apart. The USDC gap closed at transaction 114, log 173, when
a swap moved only the SushiSwap side of the watched pair. The USDT gap
closed at transaction 115, log 185. That receipt showed a two-pool loop.
[Opening transaction](https://etherscan.io/tx/0x6ce35051b86766c44640a86e8a836f1045e832eaef4492ed48842b1c3ce85235)

The integer quote at the USDT opening returned **0.577916156564036643
WETH** above an input of 53.209783710630930173 WETH. The closing loop
spent 53.401702045319549426 WETH on Uniswap V2. Its entire output of
75,966.501273 USDT entered SushiSwap and bought 53.979610764727971531
WETH. The difference was **0.577908719408422105 WETH**, just
0.000007437155614538 WETH below the opening quote, before gas. No other
transaction changed either USDT pool between that opening and this loop.
[Closing receipt](https://etherscan.io/tx/0x7041b81361da216ebafa7a0396123558916f9c8293cb4afa97a416dcb91b0591)

The largest opening quote in the window was 11.613525 WETH on USDC at
block 16,805,430. Other swaps changed the reserves before the close. In
block 16,805,431, transaction 6 paid 12,932.382685 USDC into SushiSwap
and took out 8.226721074996118078 WETH. That output was one swap's
proceeds. The receipt has no round trip between the two watched USDC
pools from which to calculate a gain. [Closing receipt](https://etherscan.io/tx/0x1954a4f42017e4488f8dcf35aaf50ef417277c5c766a0efe6120bf948d2d1e50)

A block-end observer saw six of the ten episodes. Only eight of the
1,500 pair-by-block snapshots lay outside the band. The USDT gap that
produced the measured arbitrage was absent from every block end. Even
when a gap crossed a block boundary, the block-end snapshots did not
identify which transaction or which pool brought it back. This comparison
uses the block-end series in lesson 2. That lesson also has a separate
log-based excursion table. [Lesson 2](../02-gap-over-time/)

## What this lesson cannot tell

For the nine one-pool closes, the watched swaps alone do not give the
sender's profit. Other venues, off-chain hedges and existing inventory
fall outside this comparison. Even for the matched loop, the measured
surplus is gross. Gas, builder payments, loan fees and trader balances
were not measured. Sender and target addresses do not establish common
ownership.

A log index measures execution order. Two logs in the same transaction
leave no place for another transaction to enter. Block timestamps do not
measure the time between logs or when a searcher noticed the gap. [Transaction order](../../docs/protocol-facts.md#pf-134)

## Offline checks

Regenerate the figure with `python3 lessons/35-how-fast-a-gap-closes/figures.py`.

```sh
python3 -B -m unittest discover -s lessons/35-how-fast-a-gap-closes
```

Hand-made logs cover reversed input order, both token orderings, multiple writes in one transaction, a block with no writes, an inherited gap, a gap open at the end, strict fee boundaries and a jump across the band. Small integer pools check sizing against every possible profitable input. Hand-made receipts cover single-pool closes, mismatched intermediate amounts, an extra venue, a surplus in either token and a sandwich unwind. Tests use no network or downloaded data.
