# Lesson 22: CEX-DEX arbitrage footprints

A trader can buy WETH from a pool and sell ETH on an exchange. The pool
records the first trade. Can its position in the block, its sender and its
priority fee help us recognize that trade? On blocks 26527738..26527857,
19 swaps fit the footprint. All came after the first three transactions
of their block.

## Run it

From the repository root, with Python 3.10 or later and the standard library:

```bash
python3 lessons/22-cex-dex-footprints/footprints.py
python3 lessons/22-cex-dex-footprints/footprints.py --to-block 26527857 --blocks 120
```

The first command selects the latest finalized block and checks its hash
against the last header in the window, including on a cache hit. The second
requests the published window by height. Both use public Ethereum, Beacon
and Binance endpoints without an account. The script batches contract reads
with Multicall3 (PF-22), paces receipt and header requests, and backs off
on rate limits. It checks
every parent link up to the end block (PF-82) and matches the swap logs and
receipts to those headers. Old caches missing parent hashes need one online
run to fill the gaps. If PublicNode cannot serve the pool state, the script
retries the same Multicall3 request at the same canonical block hash through dRPC.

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
   Count *all* swap logs and sum the absolute net WETH flow of each log once.
   Only opposite net flows in WETH and the quote token give a direction.
   A V2 repayment with a zero net leg, or with both tokens flowing into
   the pool on net, counts in the totals and takes neither place. The first
   buy or sale keeps its place in log order even if it fails a later test
   (PF-80, PF-82, PF-125).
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
5. **Value the two pool swap legs from the taker's side.** At the block timestamp `t`
   and at `t + 1, 2, 5, 10` seconds, use the last fully closed one-second
   candle. At 09:00:00 that means the candle ending at 08:59:59.999.
   The mark in quote tokens is `quote received + WETH received × price`,
   with amounts paid entered as negatives. A positive mark favors the taker
   on the swap. Only amounts in the pool's swap event enter the mark. A
   missing second leaves an empty mark. The curves use the same fully
   priced trades at every horizon (PF-84).
6. **Identify who sent and included it.** Group by the receipt sender and
   by the execution fee recipient. Read the block's `extraData` alongside
   the latter. Match each candidate block's execution hash to a Beacon
   block to obtain its validator proposer index (PF-82, PF-83). A missing
   Beacon record leaves that index blank. The script checks the later blocks.

## Observed on blocks 26527738..26527857

November 30, 2026, 11:17:23 to 11:41:11 UTC, 120 consecutive blocks.
End hash `0x07cf80d5233e0ef500407fa859f55b56e4a677d8186902191240285592fbcff4`.
All figures in this section cover that window. WETH balances are at
block 26527857. Volumes are summed in wei before rounding.

| Pool | WETH held | Passing / all swaps | Passing / all volume (WETH) | Share of volume | Priority fees (ETH) |
|---|---:|---:|---:|---:|---:|
| V2 WETH/USDC | 4,990.87 | 1 / 3 | 0.000295 / 0.012095 | 2.4% | 0.0000000038 |
| V3 WETH/USDC | 33,428.20 | 6 / 51 | 17.097143 / 75.942621 | 22.5% | 0.0003290718 |
| V3 WETH/USDT | 5,831.11 | 12 / 45 | 23.427896 / 69.558038 | 33.7% | 0.0002475063 |
| All three | | 19 / 99 | 40.525334 / 145.512754 | 27.9% | 0.0005765819 |

Of the 99 swap logs, 90 were first for their pool and direction, across
83 transactions. Of those 90 logs, 49 had another swap in the receipt,
21 had unexplained events, and one of the remaining swaps paid zero priority
fee. The 19 passing swaps had distinct transaction hashes. Binance recorded
4,040 ETHUSDC trades and 26,664 ETHUSDT trades in candles opening from
11:17:23 through 11:41:11 UTC, inclusive. Each market supplied all 1,439
closes through the last ten-second mark.

**Gross markout at each horizon.** Each cell gives the sum of the marks on
the takers' swap legs, then the return in basis points in parentheses.
The denominators are the candidates' absolute quote-token volumes,
0.488539 USDC, 28,431.829553 USDC and 38,988.520859 USDT in table order.
For the combined row, convert each trade's mark to WETH at its own market
price at that horizon, round down to one wei, then divide the sum by the
passing WETH volume (40.525334 WETH). All 19 trades had prices at every horizon.

| Pool and unit | At block time | +1 s | +2 s | +5 s | +10 s |
|---|---:|---:|---:|---:|---:|
| V2, USDC | −0.001658 (−33.94) | −0.001658 (−33.94) | −0.001658 (−33.94) | −0.001658 (−33.94) | −0.001818 (−37.20) |
| V3, USDC | −1.96 (−0.69) | −0.73 (−0.26) | +1.65 (+0.58) | +2.66 (+0.93) | +4.04 (+1.42) |
| V3, USDT | −5.47 (−1.40) | −4.69 (−1.20) | −2.13 (−0.55) | −1.78 (−0.46) | −1.67 (−0.43) |
| All, WETH | −0.00447 (−1.10) | −0.00326 (−0.80) | −0.00029 (−0.07) | +0.00053 (+0.13) | +0.00143 (+0.35) |

![On blocks 26527738..26527857, V2 USDC had the most negative taker return at every horizon. V3 USDT stayed negative, improving from −1.40 to −0.43 bps. V3 USDC turned positive at +2 s and the combined return at +5 s.](figures/gross-markout.svg)

**Senders.** The script prints all 18. Ranked by WETH volume, the largest
accounted for 20.0%, the largest three for 47.9%, and the largest eleven for
85.5%. Ranked by transaction count, the largest three sent four of 19 trades
(21.1%).

| Sender, ranked by volume | Passing swaps | WETH |
|---|---:|---:|
| `0x6f0a91ef8adeb54db0e63be507747ab9a31d3926` | 1 | 8.0901 |
| `0x5fa60dd1d2809604496d3315ab6f878bd59f64d4` | 1 | 7.0921 |
| `0xf9dd6fc91f26ade2050a89f324de5d64de2ad99a` | 1 | 4.2236 |

**Block producers.** All 13 candidate-bearing blocks matched Beacon records
by execution hash. They had 13 distinct proposer indices and seven execution
fee recipients. Three recipient addresses used the same block label.

| Execution fee recipient | Label | Blocks with candidates | Candidates |
|---|---|---:|---:|
| `0x4838b106fce9647bdf1e7877bf73ce8b0bad5f97` | Titan (titanbuilder.xyz) | 5 | 9 |
| `0x396343362be2a4da1ce0c1c210945346fb82aa49` | ✨ Quasar (quasar.win) ✨ | 3 | 3 |
| `0x15566c4f33a9c279f9d3e1a5bb7589fc5a7158b1` | Builder+ www.btcs.com/builder | 1 | 2 |
| `0x7122182f93c5a15f8a578874fc326ffaf26a7dde` | Builder+ www.btcs.com/builder | 1 | 2 |
| `0xfb74767c1ce1aada0a0e114441173b57f8c1571b` | Eureka (eurekabuilder.xyz) | 1 | 1 |
| `0x6adb3bab5730852eb53987ea89d8e8f16393c200` | Builder+ www.btcs.com/builder | 1 | 1 |
| `0xdadb0d80178819f2319190d340ce9a924f783711` | BuilderNet | 1 | 1 |

## Reading the result

**First in which queue?** In block 26527791, the transaction at index 273
sold 0.011976 WETH in V3 WETH/USDC. The preceding 273 transactions included
no WETH sale in that pool. All 19 passing swaps came after their block's
first three transactions. All three swap logs in those early positions
were first in their pool and direction, and all three failed a later test.

![On blocks 26527738..26527857, all 19 candidate swaps were first in their pool and direction. Zero appeared in their block's first three transactions.](figures/candidate-positions.svg)

| Population in this window | Swaps | First in pool and direction | In top three transactions | Both |
|---|---:|---:|---:|---:|
| All three pools | 99 | 90 | 3 | 3 |
| Passing all retained tests | 19 | 19 | 0 | 0 |
| V2 WETH/USDC swaps the pool lost on, lesson 6 clock | 0 | 0 | 0 | 0 |

The last row uses the latest ETHUSDC close in the 60 seconds before the block
timestamp (PF-84). In blocks 26527738..26527857, each of the three V2 swaps
had a close one millisecond before its block timestamp. Lesson 6 values the
price in micro-USDC and rounds the pool's result down to a whole micro-USDC.
None of the three swaps gave the pool a loss. The candidate screen uses
ordering and payment. It accepts a negative taker mark. [Lesson 6](../06-pool-vs-exchange/)

Replaying the 15 V2 swaps in the previous window, blocks 26527291..26527410,
gives eight pool losses. Seven were first in their direction, and none were
in the first three transactions. The old row counted nine losses, eight first.
At transaction index 171 in block 26527332, the pool gained 0.141978 USDC
at the available close of 1648.23. The next close of 1647.90 gave a loss of
0.036034 USDC. Lesson 6 reported that 2.8% of 324 losses were in the first
three transactions on blocks 26490414..26499413. That count predates its
timing correction, and that window has not been revalued.

**Compare the volume screen.** Heimbach, Pahari and Schertenleib attributed
$132 billion out of $460 billion (about 28.7%) on five DEXes to non-atomic
arbitrage from September 15, 2022 through October 31, 2023. Eleven searchers
accounted for over 80% of their identified volume. On blocks 26527738..26527857, our screen
retained 27.9% of pool volume, with 85.5% of that volume from eleven sender
addresses. Their paper also used
MEV labels, a gas cap, historical mempool observations, direct payments
or a tip of at least 1 gwei per gas, and an exception for earlier trades
with the same transaction recipient. Our screen keeps only the first swap
of each direction. Adding just their tip floor and 400,000 gas cap to our screen
leaves two of 19 candidates, carrying 5.2450 WETH or 3.6% of all sampled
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
carried 47.9% of passing WETH volume on blocks 26527738..26527857. Our curve weights trades
by volume and values them at last-trade prices. The paper reports a median
for each searcher at bid/ask midpoints.
[Wu et al., sections 4 and 6](https://arxiv.org/html/2507.13023v3)

On blocks 26527291..26527410, the previous screen retained 25 of 175 swaps
and 30.6% of WETH volume. The combined taker return stayed negative at all
five horizons. On blocks 26527738..26527857, the share was 27.9%. V3 USDT
takers still had a negative gross swap mark at every horizon. Gains on the
V3 USDC swap legs brought the combined return above zero at +5 s and +10 s.
An earlier report for blocks 26526888..26527187 recorded one top-three
candidate out of 97 and a 21.7% share of WETH volume. We did not rerun it.

## What this lesson cannot tell

- **Whether the trader hedged.** Public chain data shows the DEX leg.
  It cannot establish prior mempool exposure, the owner of a sender address,
  or an exchange fill. A regular single-pool customer can pass the screen.
  A venue that emits no distinctive swap event can also escape the receipt check.
- **The historical bid and ask.** The free spot data used here supplies
  trade closes. A quiet second can carry forward an older trade. The Binance
  book-ticker endpoint supplies a current quote (PF-84). The paper's historical
  midpoints, the spread, trading fees and the trader's execution price are
  absent from these marks. Pool fees affect the two swap amounts. A separate
  interface fee paid by token transfer can appear in a passing receipt and
  is excluded from the mark. For example, buying 1 WETH for 200 USDC at a
  reference of 201 gives a gross swap mark of +1 USDC. A separate payment
  of 2 USDC leaves −1 USDC before gas.
- **All producer payments or realized profit.** Priority fees for the 19
  trades on blocks 26527738..26527857 totalled 0.000576581872607606 ETH. This is measured separately
  from the gross marks. A direct-only payment could pass the paper's test.
  The block-level method in lesson 5 cannot attribute it to a transaction.
  The block labels also do not establish who operates a builder or validator.
  [Lesson 5](../05-paying-for-position/)

## Offline checks

```bash
python3 -m unittest discover -s lessons/22-cex-dex-footprints
python3 lessons/22-cex-dex-footprints/footprints.py --to-block 26527857 --blocks 120 --offline
```

The tests use hand-made blocks, receipts, token amounts and prices. The
second command requires the saved inputs for that window under `data/`.

For blocks 26527738..26527857, the smallest reported pool volume share was
2.4%. None of the published shares fell below the 0.1% display threshold.
Lesson 15 records the same hash for block 26527857. The published report
contains no copy of the original `finalized` reply, RPC response IDs or
HTTP headers. It cannot show whether the cache matched that reply, a batch
contained a duplicate ID, or a 429 specified a retry date. [Lesson 15](../15-routing-by-prices/)

Regenerate the figures with `python3 lessons/22-cex-dex-footprints/figures.py`.
