# Lesson 22: CEX-DEX arbitrage footprints

A trader can buy WETH from a pool and sell ETH on an exchange. The pool
records the first trade. Can its position in the block, its sender and its
priority fee help us recognize that trade? On blocks 26526888..26527187,
97 swaps fit the footprint. Just one was in the first three transactions
of its block.

## Run it

From the repository root, with Python 3.10 or later and the standard library:

```bash
python3 lessons/22-cex-dex-footprints/footprints.py
python3 lessons/22-cex-dex-footprints/footprints.py --to-block 26527187 --blocks 300
```

The first command ends at the latest finalized block. The second requests
the published window. Both use public Ethereum, Beacon and Binance endpoints
without an account. The script batches contract reads with Multicall3 (PF-22),
paces receipt and header requests, and backs off on rate limits.

Inputs are cached under `data/FIRST-LAST/`, which Git ignores. Its
`candidates.json` gives each transaction hash, sender, signed token amounts,
priority fee in wei, fee recipient, validator index and the five prices and
marks. A saved window can be replayed after an endpoint stops serving it.

## What it does

1. **Choose the pools before looking at their trades.** Take the Uniswap V2
   WETH/USDC pool from lesson 6. Add the Uniswap V3 0.05% tier against USDC
   and USDT. Each pair has a direct Binance ETH market, so no stablecoin peg
   is needed. Check the factory, token order, decimals and WETH held at the
   end block. The balances below show why these count as deep pools. A V3
   balance alone does not measure liquidity at the current tick. Pool
   addresses are in [PF-81](../../docs/protocol-facts.md#pf-81).
2. **Find the first buy and first sale of WETH in each pool in each block.**
   Start with *all* swap logs, in log order. An earlier swap occupies its
   place even if its transaction will fail another test. The volume of a
   swap is the absolute size of its WETH leg, counted once (PF-80, PF-82).
3. **Look for one swap in the whole transaction.** Read the full receipt.
   A second V2, V3 or V4 swap event from *any* address rules it out. Allow
   transfers and approvals of the two tokens, WETH deposits and withdrawals,
   and the selected V2 pool's `Sync`. If another event remains unexplained,
   set that receipt aside. This lets a route through an unrecognized venue
   stay unclassified instead of counting it as a single swap.
4. **Check payment and listing.** Keep a strictly positive receipt priority
   fee (PF-6). Confirm the Binance market traded during the pinned window
   using its candle trade counts (PF-19, PF-84). This treats WETH as ETH
   at the exchange (PF-8). Drop the paper's public-mempool test because
   the public endpoint has no history of where a transaction circulated
   before inclusion.
5. **Value both legs from the trader's side.** At the block timestamp `t`
   and at `t + 1, 2, 5, 10` seconds, use the last fully closed one-second
   candle. At 09:00:00 that means the candle ending at 08:59:59.999.
   The mark in quote tokens is `quote received + WETH received × price`,
   with amounts paid entered as negatives. A positive mark favors the
   trader. Keep the sign on losses. A missing second leaves an empty mark.
   The curves use the same fully priced trades at every horizon (PF-84).
6. **Identify who sent and included it.** Group by the receipt sender and
   by the execution fee recipient. Read the block's `extraData` alongside
   the latter. Match each candidate block's execution hash to a Beacon
   block to obtain its validator proposer index (PF-82, PF-83).

## Observed on blocks 26526888..26527187

November 30, 2026, 08:26:59 to 09:26:47 UTC, 300 consecutive blocks.
End hash `0x2409bfa3982787f9a2a103f145214740aaab8a32c6868d59f77b33d3a07865ba`.
All figures in this section cover that window. The WETH balances are at
block 26527187.

| Pool | WETH held | Passing / all swaps | Passing / all volume (WETH) | Share of volume | Priority fees (ETH) |
|---|---:|---:|---:|---:|---:|
| V2 WETH/USDC | 5,000.34 | 9 / 47 | 9.2525 / 115.2140 | 8.0% | 0.0000338642 |
| V3 WETH/USDC | 33,555.87 | 37 / 210 | 139.0112 / 982.9977 | 14.1% | 0.0016912023 |
| V3 WETH/USDT | 5,907.62 | 51 / 195 | 220.1308 / 601.7081 | 36.6% | 0.0071948535 |
| All three | | 97 / 452 | 368.3945 / 1,699.9198 | 21.7% | 0.0089199201 |

Of the 452 swap logs, 356 were first for their pool and direction. They
belonged to 320 transactions. Of those 356 logs, 198 had a second swap in
the receipt, 53 had unexplained events, and eight of the remaining swaps
paid zero priority fee. Each of the 97 that passed had a distinct transaction
hash. Binance recorded 11,680 ETHUSDC trades and 97,548 ETHUSDT trades in
candles opening from 08:26:59 through 09:26:47 UTC, inclusive. Both markets
returned all 3,599 closes needed to cover
the window through the last ten-second mark.

**Gross markout at each horizon.** Each cell gives the sum for the traders,
then the return in basis points in parentheses. For a pool, divide the sum
by its candidates' total absolute quote-token volume. For all pools together,
convert each trade's mark back into WETH at its own market price at that
horizon, round down to one wei, then divide by 368.3945 WETH. All 97 trades
had prices at every horizon.

| Pool and unit | At block time | +1 s | +2 s | +5 s | +10 s |
|---|---:|---:|---:|---:|---:|
| V2, USDC | +4.26 (+2.78) | +4.41 (+2.88) | +4.55 (+2.97) | +4.50 (+2.94) | +2.96 (+1.93) |
| V3, USDC | +7.27 (+0.32) | +21.01 (+0.91) | +33.17 (+1.44) | +37.08 (+1.61) | +29.81 (+1.30) |
| V3, USDT | −118.78 (−3.26) | −106.33 (−2.91) | −100.27 (−2.75) | −86.37 (−2.37) | −86.19 (−2.36) |
| All, WETH | −0.06474 (−1.76) | −0.04885 (−1.33) | −0.03775 (−1.02) | −0.02703 (−0.73) | −0.03227 (−0.88) |

![On blocks 26526888..26527187, both USDC pools had positive gross markout at every horizon. USDT losses kept the combined return negative, closest to zero at −0.73 basis points after 5 s.](figures/gross-markout.svg)

**Senders.** The script prints all 40. Ranked by WETH volume, the largest
accounted for 20.9%, the largest three for 36.0%, and the largest eleven for
75.9%. Ranked separately by transaction count, the largest three sent
22 of 97 trades (22.7%).

| Sender, ranked by volume | Passing swaps | WETH |
|---|---:|---:|
| `0xf204f3acb05c405c0010f2a2ecfa9fe61783f1d1` | 9 | 76.9139 |
| `0xb36ce3f521a1ff4b0cffb82ddd71f0a51fcf56ce` | 3 | 29.2527 |
| `0xeaa9ebddd373c4bd8bb92dfcc9c7e7fcdb268e51` | 7 | 26.3209 |

**Block producers.** There were 65 candidate-bearing blocks and 65 distinct
validator proposer indices. The block hashes matched in all 65 cases. Seven
execution fee recipients appeared. The text labels come from the blocks
themselves. For example, the validator with index 1959417 proposed block
26527015, whose execution block carried the label `BuilderNet`.

| Execution fee recipient | Label or data | Blocks with candidates | Candidates |
|---|---|---:|---:|
| `0x4838b106fce9647bdf1e7877bf73ce8b0bad5f97` | Titan (titanbuilder.xyz) | 42 | 69 |
| `0x396343362be2a4da1ce0c1c210945346fb82aa49` | ✨ Quasar (quasar.win) ✨ | 10 | 13 |
| `0xdadb0d80178819f2319190d340ce9a924f783711` | BuilderNet | 9 | 10 |
| `0xfb74767c1ce1aada0a0e114441173b57f8c1571b` | Eureka (eurekabuilder.xyz) | 1 | 2 |
| `0x85c2e985a4fb5c3ff25ee27ee424abd851e4cb33` | bombora.build 🌊 | 1 | 1 |
| `0xe43cc5b6ff052f5aa931a4f9ef2bfa0c500014ca` | binary extraData | 1 | 1 |
| `0xee6d073d0c8cb54b5800af5b3c0479c416e1175d` | Nethermind v2.1.0 | 1 | 1 |

## Reading the result

**First in which queue?** In block 26527015, transaction index 375 bought
0.020743 WETH in V3 WETH/USDC. The first 375 transactions included no buy
of WETH from that pool. The buy by the 376th transaction therefore passed.
Across this window, only one of the 97 passing trades was in positions one
through three. Even the reverse can happen. Of 24 swap logs in the first
three positions, two followed a swap in their own pool and direction.

![On blocks 26526888..26527187, all 97 candidate swaps were first in their pool and direction. Only one appeared in its block's first three transactions.](figures/candidate-positions.svg)

| Population in this window | Swaps | First in pool and direction | In top three transactions | Both |
|---|---:|---:|---:|---:|
| All three pools | 452 | 356 | 24 | 22 |
| Passing all retained tests | 97 | 97 | 1 | 1 |
| V2 WETH/USDC swaps the pool lost on, lesson 6 clock | 21 | 13 | 1 | 1 |

Lesson 6 reported that 2.8% of its 324 losing pool swaps were in the top
three on blocks 26490414..26499413. The like-for-like row here uses its
pool and its clock, the close of the second *opening* at the block
timestamp. Of 47 priced V2 swaps, the pool lost on 21. One of those 21 was
in the top three (4.8%), while 13 were first in their pool and direction.
The candidate screen uses ordering and payment. It never requires a positive
mark. [Lesson 6](../06-pool-vs-exchange/)

**Compare the volume screen.** Heimbach, Pahari and Schertenleib attributed
$132 billion out of $460 billion (about 28.7%) on five DEXes to non-atomic
arbitrage from September 15, 2022 through October 31, 2023. Eleven searchers
accounted for over 80% of their identified volume. Our three pools gave 21.7%, with
75.9% of that volume from eleven sender addresses. Their paper also used
MEV labels, a gas cap, historical mempool observations, direct payments
or a tip of at least 1 gwei per gas, and an exception for earlier trades
with the same transaction recipient. Our screen keeps only the first swap
of each direction. Adding just their tip floor and 400,000 gas cap to our screen
leaves 17 of 97 candidates, carrying 89.4724 WETH or 5.3% of all sampled
volume. [Heimbach et al., sections V and VI](https://arxiv.org/html/2401.01622v3)

**Compare the price curve.** Wu, Sui, Thiery and Pai used historical Binance
bid/ask midpoints at half-second intervals. They deducted estimated exchange
taker fees and excluded trades whose markout never covered the base fee in
their window. We keep those trades and report returns before exchange fees.
Their median return peaked at
+0.5 s for SCP, +1 s for Lucian and Maokai, and +1.5 s for Wintermute. They
estimated $233.8 million of extracted value across 7,203,560 trades by 19
searchers from August 2023 to March 2025. Three searchers accounted for about
three quarters of volume and extracted value. Here the top three addresses
carried 36.0% of volume. The combined return was closest to zero at +5 s.
USDT losses outweighed USDC gains at every horizon. An hour of volume-weighted
pool totals at last-trade prices answers a different question from a median
across one searcher's trades at bid/ask midpoints.
[Wu et al., sections 4 and 6](https://arxiv.org/html/2507.13023v3)

## What this lesson cannot tell

- **Whether the trader hedged.** Public chain data shows the DEX leg.
  It cannot establish prior mempool exposure, the owner of a sender address,
  or an exchange fill. A regular single-pool customer can pass the screen.
  A venue that emits no distinctive swap event can also escape the receipt check.
- **The historical bid and ask.** The free spot data used here supplies
  trade closes. A quiet second can carry forward an older trade. The Binance
  book-ticker endpoint supplies a current quote (PF-84). The paper's historical
  midpoints, the spread, trading fees and the trader's execution price are
  absent from these marks. DEX fees are already in the two swap amounts.
- **All producer payments or realized profit.** Priority fees for the 97
  trades totalled 0.008919920052645123 ETH. This is measured separately
  from the gross marks. A direct-only payment could pass the paper's test.
  The block-level method in lesson 5 cannot attribute it to a transaction.
  The block labels also do not establish who operates a builder or validator.
  [Lesson 5](../05-paying-for-position/)

## Offline checks

```bash
python3 -m unittest discover -s lessons/22-cex-dex-footprints
python3 lessons/22-cex-dex-footprints/footprints.py --to-block 26527187 --blocks 300 --offline
```

The tests use hand-made blocks, receipts, token amounts and prices. The
second command replays the measured window from the local cache.

Regenerate the figures with `python3 lessons/22-cex-dex-footprints/figures.py`.
