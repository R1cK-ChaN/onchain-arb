# Lesson 22: CEX-DEX arbitrage footprints

A trader can buy WETH from a pool and sell ETH on an exchange. The pool
records the first trade. On Ethereum blocks 26527700..26527999, 79 of 386
swaps fit the on-chain footprint of a possible exchange hedge. They accounted
for 32.7% of WETH volume across three pools. Each was the first buy or sale
of WETH in its pool in that block. Only one appeared in its block's first
three transactions.

## Run it

From the repository root, with Python 3.10 or later and the standard library:

```bash
python3 lessons/22-cex-dex-footprints/footprints.py
python3 lessons/22-cex-dex-footprints/footprints.py --to-block 26527999 --blocks 300
```

The first command selects the latest finalized block. The second requests
the published window and checks its last header against the hash below.
Both check every parent link and match the last header to its finalized
Beacon slot (PF-82, PF-83, PF-457). The script batches contract reads with
Multicall3 (PF-22), paces block requests and backs off on rate limits.
If PublicNode cannot serve a historical log, receipt or pool-state request,
the script tries the same request through dRPC. All endpoints are free and
work without an account.

Under the Git-ignored `data/FIRST-LAST/raw/`, each provider and request
has its own directory. Its `attempt-*.body.gz` files preserve the exact HTTP
response bodies, including error replies. Its `request.json` records the
host, method, parameters or query, UTC request time, attempt number, HTTP
status, any `Retry-After` value and the digest of each body. A connection
failure before a reply has no HTTP status. Rerun with the same heights to
resume. The older cache of decoded inputs cannot supply these recordings.

The window's `candidates.json` gives each transaction hash, sender, signed token amounts,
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
   Read the receipts of every block in the window, including those where the
   range scan found nothing. Check one receipt for every hash in the header's
   transaction list (PF-456). If the block reply omits a receipt, fetch it by hash.
   Match the pool, position, topics and data of every watched swap against
   the scan. A mismatch stops the report before ranking. Count each matched
   swap once and sum its absolute net WETH flow.
   Only opposite net flows in WETH and the quote token give a direction.
   A V2 repayment with a zero net leg, or with both tokens flowing into
   the pool on net, counts in the totals and takes neither place. The first
   buy or sale keeps its place in log order even if it fails a later test
   (PF-80, PF-82, PF-125).
3. **Look for one swap in the whole transaction.** A receipt log marked
   `removed` stops the report, even if it is a transfer.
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

## Observed on blocks 26527700..26527999

November 30, 2026, 11:09:47 to 12:09:47 UTC, 300 consecutive finalized blocks.
The last header had hash
`0xfc67c4ddc3d0a744183a1572b7bf0cda5337011381e5134cf50145fee16cd268`.
It matched the execution hash in the finalized Beacon block. All 299 parent
links matched. WETH balances are at block 26527999. All volumes below cover
the full window. Sums and ratios use integer amounts before display rounding.

| Pool | WETH held | Passing / all swaps | Passing / all volume (WETH) | Share of volume | Priority fees (ETH) |
|---|---:|---:|---:|---:|---:|
| V2 WETH/USDC | 5,014.11 | 6 / 19 | 10.033 / 23.271 | 43.1% | 0.000000014230046875 |
| V3 WETH/USDC | 33,568.26 | 30 / 189 | 173.490 / 588.377 | 29.5% | 0.00084904725958176 |
| V3 WETH/USDT | 5,937.06 | 43 / 178 | 148.793 / 404.827 | 36.8% | 0.002338426128969107 |
| All three | | 79 / 386 | 332.316 / 1,016.475 | 32.7% | 0.003187487618597742 |

Of the 386 swap logs, 308 were first for their pool and direction, across
273 transactions. Of those 308 logs, 175 had another swap in the receipt,
48 had unexplained events, and six of the remaining swaps paid zero priority
fee. The 79 passing swaps had distinct transaction hashes.

Binance recorded 15,669 ETHUSDC trades and 76,173 ETHUSDT trades in candles
opening from 11:09:47 through 12:09:47 UTC, inclusive. Each market supplied
all 3,611 one-second closes needed from the first block time through the last
ten-second mark.

**Gross markout at each horizon.** Each cell gives the takers' total mark
on the pool swaps, followed by the volume-weighted return in basis points.
For a pool, the denominator is the sum of the absolute quote amounts on its
passing swaps. In table order these were 16,550.268590 USDC, 286,903.263563
USDC and 246,538.254792 USDT. For the combined row, convert each swap's mark
to WETH at its market price at that horizon, round down to one wei, then
divide the sum by the passing WETH volume. All 79 swaps had prices at all
five horizons.

| Pool and unit | At block time | +1 s | +2 s | +5 s | +10 s |
|---|---:|---:|---:|---:|---:|
| V2, USDC | +5.32 (+3.21) | +6.93 (+4.18) | +7.85 (+4.75) | +8.20 (+4.96) | +6.87 (+4.15) |
| V3, USDC | +46.72 (+1.63) | +72.92 (+2.54) | +83.78 (+2.92) | +79.11 (+2.76) | +74.96 (+2.61) |
| V3, USDT | −2.28 (−0.09) | +17.42 (+0.71) | +27.07 (+1.10) | +19.50 (+0.79) | +23.33 (+0.95) |
| All, WETH | +0.03023 (+0.91) | +0.05898 (+1.77) | +0.07194 (+2.16) | +0.06472 (+1.95) | +0.06374 (+1.92) |

![On blocks 26527700..26527999, V2 USDC and V3 USDC were positive at every horizon. V3 USDT turned positive at +1 s. The combined return was positive throughout and peaked at +2 s.](figures/gross-markout.svg)

**Senders.** Across the 38 sender addresses, the largest by WETH volume
accounted for 11.2% of passing volume, the largest three for 28.0%, and the
largest eleven for 76.7%. Ranked by transaction count, the largest three
sent 16 of 79 trades (20.3%).

| Sender, ranked by volume | Passing swaps | WETH |
|---|---:|---:|
| `0xebedc8e9ff409b23dd251f87ccbffa8075f87255` | 5 | 37.2310 |
| `0x9c452fe1842126948bc2c21d7b288731efec5dcc` | 4 | 28.1129 |
| `0xeaa9ebddd373c4bd8bb92dfcc9c7e7fcdb268e51` | 6 | 27.7303 |

**Block producers.** All 48 blocks with candidates matched Beacon records
by execution hash. They had 48 distinct proposer indices and nine execution
fee recipients. The address with the Titan label received the fees in 31 of
these blocks, which included 57 of the 79 candidates. Three addresses used
the Builder+ label.

| Execution fee recipient | Label | Blocks with candidates | Candidates |
|---|---|---:|---:|
| `0x4838b106fce9647bdf1e7877bf73ce8b0bad5f97` | Titan (titanbuilder.xyz) | 31 | 57 |
| `0xdadb0d80178819f2319190d340ce9a924f783711` | BuilderNet | 5 | 7 |
| `0xfb74767c1ce1aada0a0e114441173b57f8c1571b` | Eureka (eurekabuilder.xyz) | 3 | 4 |
| `0x7122182f93c5a15f8a578874fc326ffaf26a7dde` | Builder+ www.btcs.com/builder | 2 | 3 |
| `0x396343362be2a4da1ce0c1c210945346fb82aa49` | ✨ Quasar (quasar.win) ✨ | 3 | 3 |
| `0x15566c4f33a9c279f9d3e1a5bb7589fc5a7158b1` | Builder+ www.btcs.com/builder | 1 | 2 |
| `0x6adb3bab5730852eb53987ea89d8e8f16393c200` | Builder+ www.btcs.com/builder | 1 | 1 |
| `0x388c818ca8b9251b393131c08a736a67ccb19297` | besu 26.11.1 | 1 | 1 |
| `0x85c2e985a4fb5c3ff25ee27ee424abd851e4cb33` | bombora.build 🌊 | 1 | 1 |

## Reading the result

**First in which queue?** The only candidate in the first three transactions
of a block sold WETH in V3 WETH/USDC at index 2 in block 26527913. At the
other extreme, the transaction at index 351 in block 26527982 was the first
to sell WETH in V2 WETH/USDC in that block. The preceding 351 transactions
left that place open.

![On blocks 26527700..26527999, all 79 candidates were first in their pool and direction. One was in its block's first three transactions.](figures/candidate-positions.svg)

| Population on blocks 26527700..26527999 | Swaps | First in pool and direction | In top three transactions | Both |
|---|---:|---:|---:|---:|
| All three pools | 386 | 308 | 11 | 10 |
| Passing all retained tests | 79 | 79 | 1 | 1 |
| V2 WETH/USDC swaps the pool lost on, lesson 6 clock | 7 | 7 | 0 | 0 |

The last row prices each V2 swap at the latest ETHUSDC close in the 60
seconds before its block timestamp (PF-84). Lesson 6 uses a price in
micro-USDC and rounds the pool's result down to a whole micro-USDC. All
19 V2 swaps had a price. The pool lost on seven. Each was first in its
direction and all seven came after the first three transactions. The
candidate screen tests ordering and payment. It accepts a negative taker
mark. [Lesson 6](../06-pool-vs-exchange/)

**How much volume passes a tighter screen?** On blocks 26527700..26527999,
adding a tip of at least 1 gwei per gas and a cap of 400,000 gas used left
11 of the 79 candidates. They carried 38.6772 WETH, or 3.8% of all sampled
WETH volume, down from 32.7%. These are two conditions from the screen
used by Heimbach, Pahari and Schertenleib. The paper also used MEV labels,
historical mempool observations, direct payments and an exception for
earlier trades with the same transaction recipient.
[Heimbach et al., sections V and VI](https://arxiv.org/html/2401.01622v3)

**When was the combined mark highest?** Across the five sampled times on
blocks 26527700..26527999, the combined return rose from +0.91 basis points
at the block timestamp to +2.16 at +2 s, then ended at +1.92 at +10 s.
V2 USDC peaked later, at +5 s. Wu, Sui, Thiery and Pai studied hedge timing
using each searcher's median return at historical Binance bid/ask midpoints.
They deducted estimated exchange taker fees and excluded trades whose mark
never covered the base fee. Our curve keeps those trades and weights them by
volume at last-trade prices. Its peak tells us when these swaps had their
highest combined mark among the sampled times. The actual hedge times are
unknown. [Wu et al., sections 4 and 6](https://arxiv.org/html/2507.13023v3)

## What this lesson cannot tell

- **Whether the trader hedged.** The 79 candidates on blocks 26527700..26527999
  each have a visible DEX trade. The receipts cannot establish prior mempool
  exposure, the owner of a sender address, or an exchange fill. A regular
  single-pool customer can pass the screen. A venue that emits no distinctive
  swap event can also escape the receipt check.
- **The historical bid and ask.** The free spot data supplies trade closes.
  A quiet second can carry forward an older trade. The Binance book-ticker
  endpoint supplies a current quote (PF-84). The marks omit the spread,
  exchange fees and any separate interface fee paid by token transfer.
  Pool fees affect the two swap amounts.
- **All producer payments or realized profit.** The 79 trades paid
  0.003187487618597742 ETH in priority fees. The gross marks exclude those
  fees and the base fee. A direct-only payment could pass the paper's test.
  The block-level method in lesson 5 cannot attribute it to a transaction.
  The block labels also do not establish who operates a builder or validator.
  [Lesson 5](../05-paying-for-position/)

## Offline checks

```bash
python3 -m unittest discover -s lessons/22-cex-dex-footprints
python3 lessons/22-cex-dex-footprints/footprints.py --to-block 26527999 --blocks 300 --offline
python3 lessons/22-cex-dex-footprints/figures.py --offline
```

The tests use hand-made HTTP responses, blocks, receipts and prices. The
second command rechecks the raw replies and rebuilds the report and
`candidates.json` without a network connection or a node. The third plots
those candidates in `data/26527700-26527999/figures/`. For the quote-volume denominators,
group the regenerated rows by `pool` and sum the absolute values of
`taker_quote_micro` in each group. The `block` and `tx_index` fields locate
the two example transactions.

On 2026-12-01 UTC we reran blocks 26527700..26527999 online from an empty
cache and saved all 394 HTTP replies and their request records. We matched
all 82,163 receipts to the headers. The 48,866 receipts in the 167 blocks
with scan hits contained the same 386 watched swaps. The 33,297 receipts
in the other 133 blocks contained none. The scan and the receipts came from
PublicNode. We did not verify the receipts against a second provider or
reconstruct the receipt roots.

All 386 scan logs and all 6,127 logs in the 273 first-swap receipts had
`removed` set to `false`. The run reproduced every published table and both
SVG files. All fields of the 79 candidates matched the earlier file,
including the unrounded amounts and prices. Replaying the raw replies with
networking disabled produced
byte-identical report output, `candidates.json` and figures.
