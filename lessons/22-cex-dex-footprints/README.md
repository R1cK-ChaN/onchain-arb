# Lesson 22: CEX-DEX arbitrage footprints

A trader can buy WETH from a pool and sell ETH on an exchange. The pool
records the first trade. Can its position in the block, its sender and its
priority fee help us recognize that trade? On blocks 26527291..26527410,
25 swaps fit the footprint. All came after the first three transactions
of their block.

## Run it

From the repository root, with Python 3.10 or later and the standard library:

```bash
python3 lessons/22-cex-dex-footprints/footprints.py
python3 lessons/22-cex-dex-footprints/footprints.py --to-block 26527410 --blocks 120
```

The first command ends at the latest finalized block. The second requests
the published window. Both use public Ethereum, Beacon and Binance endpoints
without an account. The script batches contract reads with Multicall3 (PF-22),
paces receipt and header requests, and backs off on rate limits. If PublicNode
cannot serve the pool state, the script retries the same Multicall3 request
at the same canonical block hash through dRPC.

Inputs are cached under `data/FIRST-LAST/`, which Git ignores. Its
`candidates.json` gives each transaction hash, sender, signed token amounts,
priority fee in wei, fee recipient, validator index and the five prices and
marks. The offline command below regenerates this file from the saved inputs.

## What it does

1. **Choose the pools before looking at their trades.** Take the Uniswap V2
   WETH/USDC pool from lesson 6. Add the Uniswap V3 0.05% tier against USDC
   and USDT. Each pair has a direct Binance ETH market, so no stablecoin peg
   is needed. Check the factory, token order, decimals and WETH held at the
   end block. The table reports WETH holdings. We did not measure active V3
   liquidity or the price impact of a particular order size. Pool
   addresses are in [PF-81](../../docs/protocol-facts.md#pf-81).
2. **Find the first buy and first sale of WETH in each pool in each block.**
   Count *all* swap logs and sum the absolute WETH amount of each log once.
   For ordering, a buy or sale must exchange WETH for the quote token. A
   same-token repayment with a zero net leg counts in the totals and takes
   neither place. The first buy or sale keeps its place in log order
   even if it fails a later test (PF-80, PF-82, PF-125).
3. **Look for one swap in the whole transaction.** Read the full receipt.
   A second V2, V3 or V4 swap event from *any* address rules it out. Allow
   transfers and approvals of the two tokens, WETH deposits and withdrawals,
   and the selected V2 pool's `Sync`. If another event remains unexplained,
   set that receipt aside. This lets a route through an unrecognized venue
   stay unclassified instead of counting it as a single swap.
4. **Check payment and listing.** Keep a strictly positive receipt priority
   fee (PF-6). Confirm the Binance market traded during the pinned window
   using the available candles (PF-19, PF-84). One in-window trade confirms
   the market even if another page is missing. With a gap, the reported trade
   count covers only the available pages. We value WETH as ETH at the
   exchange (PF-8, PF-109). Drop the paper's public-mempool test because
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
   block to obtain its validator proposer index (PF-82, PF-83). A missing
   Beacon record leaves that index blank. The script checks the later blocks.

## Observed on blocks 26527291..26527410

November 30, 2026, 09:47:35 to 10:11:35 UTC, 120 consecutive blocks.
End hash `0xf75bb4b304c81a1544342ae5dbdee08b45af03784dc7f94dbf16f55c8b2a275f`.
All figures in this section cover that window. The WETH balances are at
block 26527410. Volumes are summed in wei before rounding.

| Pool | WETH held | Passing / all swaps | Passing / all volume (WETH) | Share of volume | Priority fees (ETH) |
|---|---:|---:|---:|---:|---:|
| V2 WETH/USDC | 5,005.30 | 2 / 15 | 0.37353 / 4.28526 | 8.7% | 0.0000578739 |
| V3 WETH/USDC | 33,542.49 | 12 / 83 | 41.21747 / 164.06779 | 25.1% | 0.0003576972 |
| V3 WETH/USDT | 5,897.11 | 11 / 77 | 56.28521 / 151.14950 | 37.2% | 0.0006395356 |
| All three | | 25 / 175 | 97.87621 / 319.50255 | 30.6% | 0.0010551067 |

Of the 175 swap logs, 127 were first for their pool and direction, across
113 transactions. Of those 127 logs, 73 had another swap in the receipt,
27 had unexplained events, and two of the remaining swaps paid zero priority
fee. The 25 passing swaps had distinct transaction hashes. Binance recorded
4,855 ETHUSDC trades and 31,907 ETHUSDT trades in candles opening from
09:47:35 through 10:11:35 UTC, inclusive. Each market supplied all 1,451
closes through the last ten-second mark.

**Gross markout at each horizon.** Each cell gives the sum for the traders,
then the return in basis points in parentheses. The denominators are the
candidates' absolute quote-token volumes, 615.916885 USDC, 68,041.164616 USDC
and 93,076.628706 USDT in table order. For the combined row, convert each
trade's mark to WETH at its own market price at that horizon, round down to
one wei, then divide the sum by the passing WETH volume (97.87621 WETH).
All 25 trades had prices at every horizon.

| Pool and unit | At block time | +1 s | +2 s | +5 s | +10 s |
|---|---:|---:|---:|---:|---:|
| V2, USDC | +0.04 (+0.63) | +0.04 (+0.63) | +0.04 (+0.63) | −0.05 (−0.89) | −0.05 (−0.89) |
| V3, USDC | +4.80 (+0.71) | +5.61 (+0.82) | +10.12 (+1.49) | +16.30 (+2.40) | +8.49 (+1.25) |
| V3, USDT | −39.69 (−4.26) | −39.30 (−4.22) | −36.47 (−3.92) | −32.30 (−3.47) | −38.50 (−4.14) |
| All, WETH | −0.02107 (−2.15) | −0.02035 (−2.08) | −0.01591 (−1.63) | −0.00971 (−0.99) | −0.01817 (−1.86) |

![On blocks 26527291..26527410, V3 USDC had a positive return at each horizon. V2 USDC turned negative at +5 s. The combined return stayed negative and was closest to zero at +5 s.](figures/gross-markout.svg)

**Senders.** The script prints all 18. Ranked by WETH volume, the largest
accounted for 30.8%, the largest three for 56.3%, and the largest eleven for
96.2%. Ranked by transaction count, the largest three sent six of 25 trades
(24.0%).

| Sender, ranked by volume | Passing swaps | WETH |
|---|---:|---:|
| `0xf204f3acb05c405c0010f2a2ecfa9fe61783f1d1` | 2 | 30.1626 |
| `0x6f0a91ef8adeb54db0e63be507747ab9a31d3926` | 2 | 16.7169 |
| `0xdca063bdd971ebda402d3f714188d20cc5f53c17` | 2 | 8.2401 |

**Block producers.** All 15 candidate-bearing blocks matched Beacon records
by execution hash. They had 15 distinct proposer indices and three execution
fee recipients. The text labels come from the blocks themselves. For example,
validator 2366903 proposed block 26527316, whose execution block carried the
label `Titan (titanbuilder.xyz)`.

| Execution fee recipient | Label | Blocks with candidates | Candidates |
|---|---|---:|---:|
| `0x4838b106fce9647bdf1e7877bf73ce8b0bad5f97` | Titan (titanbuilder.xyz) | 8 | 16 |
| `0xdadb0d80178819f2319190d340ce9a924f783711` | BuilderNet | 4 | 6 |
| `0x396343362be2a4da1ce0c1c210945346fb82aa49` | ✨ Quasar (quasar.win) ✨ | 3 | 3 |

## Reading the result

**First in which queue?** In block 26527316, the transaction at index 296
sold 1.245971 WETH in V3 WETH/USDC. The preceding 296 transactions included
no WETH sale in that pool. This sale passed, as the first in its direction.
All 25 passing swaps came after their block's first three transactions. Of
the six swap logs in those early positions, one followed a swap in its own
pool and direction.

![On blocks 26527291..26527410, all 25 candidate swaps were first in their pool and direction. Zero appeared in their block's first three transactions.](figures/candidate-positions.svg)

| Population in this window | Swaps | First in pool and direction | In top three transactions | Both |
|---|---:|---:|---:|---:|
| All three pools | 175 | 127 | 6 | 5 |
| Passing all retained tests | 25 | 25 | 0 | 0 |
| V2 WETH/USDC swaps the pool lost on, lesson 6 clock | 9 | 8 | 0 | 0 |

Lesson 6 reported that 2.8% of its 324 losing pool swaps were in the top
three on blocks 26490414..26499413. The like-for-like row here uses its
pool and its clock, the close of the second *opening* at the block
timestamp. Of 15 priced V2 swaps, the pool lost on nine. Eight were first
in their pool and direction. All nine came after the first three transactions.
The candidate screen uses ordering and payment. It never requires a positive
mark. [Lesson 6](../06-pool-vs-exchange/)

**Compare the volume screen.** Heimbach, Pahari and Schertenleib attributed
$132 billion out of $460 billion (about 28.7%) on five DEXes to non-atomic
arbitrage from September 15, 2022 through October 31, 2023. Eleven searchers
accounted for over 80% of their identified volume. On blocks 26527291..26527410, our screen
retained 30.6% of pool volume, with 96.2% of that volume from eleven sender
addresses. Their paper also used
MEV labels, a gas cap, historical mempool observations, direct payments
or a tip of at least 1 gwei per gas, and an exception for earlier trades
with the same transaction recipient. Our screen keeps only the first swap
of each direction. Adding just their tip floor and 400,000 gas cap to our screen
leaves four of 25 candidates, carrying 34.3406 WETH or 10.7% of all sampled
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
carried 56.3% of passing WETH volume. Our 24-minute curve weights trades
by volume and values them at last-trade prices. The paper reports a median
for each searcher at bid/ask midpoints.
[Wu et al., sections 4 and 6](https://arxiv.org/html/2507.13023v3)

The earlier window, blocks 26526888..26527187, had one candidate in the top
three out of 97 and a 21.7% share of pool volume. In the new window those
figures were zero of 25 and 30.6%. The V2 USDC mark was positive at all five
horizons in the earlier window and turned negative at +5 s in the new one.
In both windows, USDT losses outweighed the net USDC gains after conversion.
The combined return stayed negative and came closest to zero at +5 s.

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
- **All producer payments or realized profit.** Priority fees for the 25
  trades on blocks 26527291..26527410 totalled 0.001055106659999032 ETH. This is measured separately
  from the gross marks. A direct-only payment could pass the paper's test.
  The block-level method in lesson 5 cannot attribute it to a transaction.
  The block labels also do not establish who operates a builder or validator.
  [Lesson 5](../05-paying-for-position/)

## Offline checks

```bash
python3 -m unittest discover -s lessons/22-cex-dex-footprints
python3 lessons/22-cex-dex-footprints/footprints.py --to-block 26527410 --blocks 120 --offline
```

The tests use hand-made blocks, receipts, token amounts and prices. The
second command replays the measured window from the local cache.

Regenerate the figures with `python3 lessons/22-cex-dex-footprints/figures.py`.
