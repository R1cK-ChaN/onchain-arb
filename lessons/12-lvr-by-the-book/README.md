# Lesson 12: LVR by the book

In blocks 26519000–26527999, a hypothetical trade to the edge of the fee
band showed a profit at 375 of 9,000 Uniswap V2 WETH/USDC block openings.
Those profits totaled 908.66 USDC after pool fees. Over the same blocks,
the pool gained 668.92 USDC on its 835 actual swaps when both sides were
valued at the same Binance reference prices. The first calculation prices
a trade the reserves allowed. The second values the trades people made.
Both help explain what studies of loss-versus-rebalancing (LVR) measure.
[Lesson 6](../06-pool-vs-exchange/)

## Run it

Run from the repository root with Python 3 and its standard library.

```bash
python3 lessons/12-lvr-by-the-book/lvr.py
```

The default window is pinned to blocks 26519000–26527999, inclusive.
The script reads headers and pool logs from SQD. At the parent and end
blocks it checks the hash and timestamp with MEV Blocker, then reads the
factory, token order and reserves at each hash (PF-22, PF-200). It also
requests the in-window logs through PublicNode's `eth_getLogs`. If that
provider refuses a page, it uses MEV Blocker archive for that and the
remaining pages. Prices come from closed Binance ETHUSDC one-second
candles (PF-19, PF-84). [SQD Ethereum archive](https://sqd.dev/chains/ethereum/)

Each request has its own directory under `data/raw/<provider>/<request hash>/`.
`request.json` records the host, method, URL and query or payload. Each
numbered attempt has its UTC request time, HTTP status and `Retry-After`
in `attempt.json`, with the original response bytes in `reply.body`.
Run the same command after an interruption to reuse completed reads.
Older caches of decoded values require a fresh download.

## What it does

1. Look up USDC/WETH in the Uniswap V2 factory and check that it returns
   the pool being studied. Read that pool's token order and reserves in the
   same Multicall3 request at the parent of the first block (PF-1 to PF-3,
   PF-22, PF-149). Work forward one block at a time, including blocks in
   which the pool did nothing.
2. Before applying any of a block's logs, compare the opening reserve price
   with the last completed Binance one-second candle. At block timestamp
   `t`, that candle opened at `t - 1` (PF-19, PF-84).
   With exchange price `p` and fee factor `f = 0.997`, the fee band in
   USDC per WETH runs from `f × p` to `p / f`. Below it, the trader buys
   WETH from the pool. Above it, the trader sells WETH to the pool.
3. Use the rounded swap output from PF-4. Find the smallest integer input
   that moves the reserve price to or just across the nearer edge. Value
   what the trader receives at `p` and subtract the full input. Keep each
   positive result, with the pool fee already paid. Count the block once.
   Milionis, Moallemi and Roughgarden give the fee-band rule in Lemma 2.
   [Arbitrage profits in the presence of fees](https://arxiv.org/pdf/2305.14604#page=10)
4. Compare the two log sources for every measured block. Match each `Sync`
   by log index and both reserves, and each paired `Swap` by its four gross
   amounts. Stop at the first mismatch, even if the final reserves agree.
   Advance the reserves at every `Sync` in log order (PF-5). Identify
   swaps by the accompanying `Swap` event (PF-150), even when one reserve
   stays unchanged. For each token, subtract the gross output from the
   gross input. The pool's net at the exchange price is
   `ΔUSDC + p × ΔWETH`, with the changes expressed in whole-token units.
   As in lesson 6, value both gross inputs at the same price, apply the
   fee to their combined value, and round down once per swap to micro-USDC.
   Fees minus pool net give the amount the pool gave away before fees.
5. Repeat both calculations with the last completed candle at the actual
   parent timestamp and at `t + 1`. Only the exchange price changes.
   Lesson 6 uses the block-time price for its main result and counts every
   `Swap`, including the first. At `t + 1`, the close of the block's own
   second can include trades from after the block timestamp.

The token units, pool reads, fee formula and event definitions are in the
[protocol facts](../../docs/protocol-facts.md).

## Observed on blocks 26519000–26527999

The 9,000 consecutive finalized Ethereum blocks ran from 2026-11-29
06:04:47 to 2026-11-30 12:09:47 UTC. The replay started with reserves
at block 26518999. It used 851 `Sync` events to advance those reserves.
Of these, 835 had a matching `Swap` and 16 updated reserves without a
swap. The last update matched `getReserves()` at block 26527999.

For this observation, we reused the public `eth_getLogs` responses for
three consecutive 3,000-block ranges collected for lesson 6. We matched
every reserve update and all four gross amounts on each swap against SQD.
We also reused the public Binance candle download for the overlapping
period. For every swap, we checked the reference price, fee and signed
pool net against lesson 6's calculation on the raw logs.

Each row values the same openings and swaps at the last Binance close
available by the indicated time. Amounts are in USDC. Profit and give-away
percentages use that row's actual fees. Block percentages use all 9,000
openings. Amounts and percentages are rounded separately after summing.

| Price as of | Actual fees | Fee-band profit | Profitable blocks | Actual swaps, before-fee give-away | Pool net |
|---|---:|---:|---:|---:|---:|
| Parent timestamp | 4,129.19 | 43.40 (1.05%) | 203 (2.26%) | 1,384.30 (33.52%) | +2,744.88 |
| Block timestamp | **4,126.60** | **908.66 (22.02%)** | **375 (4.17%)** | **3,457.68 (83.79%)** | **+668.92** |
| One second later | 4,126.23 | 986.91 (23.92%) | 380 (4.22%) | 3,578.96 (86.74%) | +547.26 |

![Blocks 26519000–26527999. Fee-band profit and the before-fee give-away on actual swaps were 1.05% and 33.52% of fees at the parent timestamp, 22.02% and 83.79% at block time, and 23.92% and 86.74% one second later.](figures/fee-measures.svg)

## Reading the result

At block time, the 835 swaps in blocks 26519000–26527999 gave away
3,457.68 USDC before fees. The pool took in 4,126.60 USDC in fees, leaving
a positive net of 668.92 USDC. The hypothetical 908.66 USDC measures
something different. At 109 of the 375 profitable openings there was no
pool `Sync` in the block. If a gap persists, successive openings can
count it again because each calculation starts from the observed reserves.

The time chosen for the hedge price changes both measures. At identical
opening reserves, the parent close gave 43.40 USDC in fee-band profit,
the block-time close gave 908.66 USDC, and the close one second later
gave 986.91 USDC. The recorded swaps and amounts stayed the same across
those rows. The pool net fell from +2,744.88 to +668.92 to +547.26 USDC
as the price used to value the WETH flows changed.

For comparison, Ahlroos and Eloranta report **22.3% of fees** and **6.6%
of blocks** for this V2 USDC/WETH pool over blocks 17162286–18473542
(April–October 2023). Here the block-time results were **22.02% of fees**
and **4.17% of blocks**. The two windows differ. The paper uses edges of
`p / 1.003` and `1.003 × p` and deducts fees from a continuous price move.
Here the trade uses integer output and leaves the input fee in the reserves.
[Ahlroos and Eloranta, §§3.1–3.2 and Table 1](https://hackmd.io/@anteroe/BkIbSfwmJx#table-1)

How often would the model predict a profitable opening? From the parent
of block 26519000 through block 26527999, take the last close before
each timestamp. For each adjacent pair, set `r = ln(p_new / p_old)`.
Realized volatility `sigma = sqrt(sum(r²) / elapsed_seconds)` was
0.00011754 per square root of a second. The mean block interval `dt`
was 12.0347 seconds. With log half-width `gamma = -ln(0.997)`, the model
gives `P = 1 / (1 + gamma / (sigma × sqrt(dt / 2)))` = **8.76%**.
That exceeds the observed **4.17%**. The model assumes a driftless
Brownian log price, Poisson block arrivals and a trade at every
profitable opening.
[Milionis, Moallemi and Roughgarden, Theorem 1](https://arxiv.org/pdf/2305.14604#page=13)

## What this lesson cannot tell

The 908.66 USDC in blocks 26519000–26527999 is a sum of separate
hypothetical trades. The data do not show when anyone received the
Binance price or how much WETH they could hedge at that price.
The calculation uses the first integer input to reach or cross the band
edge. Other sizes can give different profits. Gas, ordering, the exchange
spread, depth and trading fees were not measured.

The +668.92 USDC values the swap flows of the whole pool. An individual
liquidity provider's share can change when LP tokens are minted (PF-126).
This lesson did not track LP ownership or measure any provider's return.

Fritsch and Canidio carry a simulated arbitrage-only position forward
and read the **open** of each block's one-second candle. Here every block
starts from the pool's observed reserves and uses the **close** of the
preceding second for the opening comparison. [Fritsch and Canidio, §3.1](https://arxiv.org/html/2404.05803v2#S3.SS1)

## Offline checks

```bash
python3 -m unittest discover -s lessons/12-lvr-by-the-book -v
python3 lessons/12-lvr-by-the-book/lvr.py --offline
python3 lessons/12-lvr-by-the-book/figures.py --offline
cmp lessons/12-lvr-by-the-book/data/fee-measures.svg lessons/12-lvr-by-the-book/figures/fee-measures.svg
```

The tests use small examples, including an interrupted transfer and a
missing intermediate `Sync` with the same final reserves. Both offline
commands verify the saved response lengths and hashes and repeat the
measurement checks. The figure command draws the six measured percentages
in `data/fee-measures.svg`.

On 2026-12-01 UTC, one run from an empty `data/` fetched blocks
26519000–26527999 and their opening state. It saved 19 SQD pages,
two RPC headers, two hash-pinned Multicall3 replies, three RPC log pages
and 109 Binance pages. Of 163 HTTP requests, 27 received HTTP 529 from
SQD with a ten-second `Retry-After`. PublicNode returned HTTP 403 for
blocks 26519000–26521999. MEV Blocker archive supplied all three log
pages. The run saved the error replies as well.

The two log sources agreed at every measured block. The last update
matched the end-block reserves. For all 835 swaps, the block-time price,
fee and signed pool net agreed with lesson 6's calculation on the new
raw inputs. Every published table entry, UTC endpoint, event count and
model result matched, including the 109 of 375 profitable openings
without a `Sync`. Replaying with network access disabled produced
byte-identical output and reproduced the published SVG byte for byte.
