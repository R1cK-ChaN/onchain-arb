# Corrections to the lessons

The first independent audit reviewed each lesson after publication.
Some repairs replayed the original reserves or recorded prices.
Others tested a boundary on a local fork or measured a fresh sample.
The record below gives the block or time window for each comparison. [中文版](corrections.zh.md)

Several first-round errors recurred.
A continuous formula could spend extra wei for the same whole-unit output or miss a gain entirely.
A candle used to price a block could close after the time being priced.
A best ask could cover only a few shares while the calculation priced a much larger order.
A revert alone could not explain why a transfer failed, and swap events alone could not identify who funded a trade.

The second independent audit checked the Chinese text against the English, compared the figures with the observations, and looked for inconsistencies left by the first repairs.
The recurring problems were in what the text or figure said a measurement represented and in what the tests actually covered.
In lesson 4 the translation described an older gas measurement as a rerun. In lesson 3 the figure needed to distinguish a loss quoted by the pools from the balance change after a revert. In lesson 13 the rounding test passed even if the wrong rounding rule was used.
There were also incorrect counts on the same data and results measured again on different samples.
Lesson 19's second audit replayed its 500-block recording and measured a shorter window.
By the end of that round, lessons 30 through 35 had each had two independent audits. The second corrected how many Base matches fell in the second half of a block, found more liquidations inside swap callbacks, and established which Polymarket recording could still reproduce its fills.

The third audit compared code copied between lessons. A repair in one lesson had often left the same defect in another. The most common cases were in the public-data readers. Copies of the RPC reader could accept a reply for a different request or retry too early when an HTTP 429 specified a retry date. Some Multicall3 readers also missed malformed replies or selected state by height alone. Among the Polymarket readers, the recurring problems were duplicate outcome IDs, missing book hashes and quotes with zero size. Other repairs checked receipt totals against block headers or whether a reference candle had closed. Most repairs changed no published number. Some saved inputs reproduced the result. Where only a summary survived, the dated entry says which checks were still possible.

Eight lessons later restored observations that earlier repairs had shortened. Some returned to the original blocks or recording. Others measured a different window at least as large as the original. The choice mattered in lesson 6. Across 513 blocks (26527329..26527841), moving the Binance reference time changed the sign of the pool's total gain. Across 9,000 blocks (26519000..26527999), the pool was ahead at all five reference times. The longer window includes the shorter one.

The first cross-lesson audit covered lessons 1 to 32, before lessons 33 to 35 were written. The next audit compared each of the three newer lessons with every other lesson and found that all three lacked fixes made elsewhere, while nine older lessons lacked fixes made in the newer three. The repairs replayed each published window where saved inputs were available, and no Observed section or figure changed.

All 35 lessons now have a rerun or a dated check with saved evidence. Reads of chain state and logs started with an empty cache at the published block or range. Simulations ran on local forks of the same blocks. Live books and quotes cannot be retrieved for an earlier instant, so those lessons kept the published sample and checked what could still be read, including pinned contract state, market IDs, resolutions, trades and candles. Where the original run took under about 40 minutes, a separate dated sample recorded fresh quotes. Each run saves its raw replies and a record of every request under the lesson's ignored `data/` directory for offline replay. No Observed section or figure changed.

## [Lesson 01 · The price gap between two pools](../lessons/01-two-pool-gap/README.md)

The lesson withdrew its claim that fees keep quoted prices within about 60 bps of each other.
About 60.27 bps is the minimum gap needed to cover both fees before price impact.
Prices can move farther apart.
The old formula for the “best” trade ignored rounding at each swap.
It could spend more for the same output or miss a profitable input.
The repair checks integer inputs against an upper bound on profit.

For a 1,000.00 USDC round trip, block 26499213 had a gap of 3.22 bps and returned 985.260005 USDC.
The new observation at block 26527491 had a gap of 0.33 bps and returned 984.868394 USDC.
Both examples lost money before gas. The second round used a later block, 26527856.
The gas estimate now uses the pinned block’s base fee and an assumed gas amount.
[Repair 9d66dbc](https://github.com/R1cK-ChaN/onchain-arb/commit/9d66dbcbae219f9a0efe7b9664433478e91b3e31)

### Second audit · 2026-11-30

At block 26527856 the gap was 9.11 bps, up from 0.33 bps at 26527491.
For 1,000.00 USDC in, the quoted return rose from 984.868394 to 985.740243 USDC.
The loss before gas fell from 15.131606 to 14.259757 USDC.
Neither block close offered a profitable input.

After a reorganization, the same block height can refer to a different state.
The report now prints the full hash used for the cached or live quote.
Both live Multicall3 requests require that hash to be canonical when called (PF-200).
Tests check the requests and distinguish two hashes at the same height.
[Repair 0e02303](https://github.com/R1cK-ChaN/onchain-arb/commit/0e0230355dc0d866217cf2d6cc0d0e1ca12591b5)

### Third audit · 2026-11-30

The saved reserves reproduced the quoted gaps and amounts at blocks 26527491 and 26527856.
The record lacks the HTTP headers and JSON-RPC reply IDs needed to check whether the reader retried too early or accepted another request’s reply.
A JSON-RPC rate-limit error would have stopped the old reader before it printed a quote.
[Repair 1f03175](https://github.com/R1cK-ChaN/onchain-arb/commit/1f03175fd9e1b2bb6c06fb09f6488e1e69935028)

### Rerun · 2026-12-01

The two pool quotes at blocks 26527491 and 26527856 again showed gaps of 0.33 and 9.11 bps, both below the two-fee threshold. At the later block, a round trip starting with 1,000.00 USDC quoted 985.740243 USDC back. MEV Blocker supplied all pool state. PublicNode confirmed the later header, then returned HTTP 403 for the factory lookup. The original request history is missing. The rerun saved all eight reply bodies, including the refusal, and each request record. Offline replay reproduced both reports and the figure.

[Rerun fb9d51d](https://github.com/R1cK-ChaN/onchain-arb/commit/fb9d51d893ff20a4a43d966ff02af0f8eb738e81)

## [Lesson 02 · The gap over time](../lessons/02-gap-over-time/README.md)

On the original blocks 26490264..26499263, the replay missed the first 249 block ends while waiting for both pools to change.
Starting with the parent block’s reserves changed the 90th percentile of the absolute closing gap from 14.4 to 14.0 bps.
One block still ended outside the fee band, with the denominator corrected from 8,751 to 9,000.
The repair uses the signed price ratio for the band, searches integer inputs for profitable excursions and records peak profit separately from the widest gap.

The new window, 26518411..26527410, had a median closing gap of 2.6 bps, a 90th percentile of 11.1, a 99th of 39.9 and a maximum of 80.8.
The original report gave 4.1, 14.4, 27.5 and 77.7 bps.
In the new window 3 of 9,000 blocks ended outside the band.
Both windows had six excursions.
Five closed in their opening block in the old window and three in the new one.
The largest hypothetical gain went from 0.457614 USDC on 222.66 USDC to 4.620496 USDC on 699.107512 USDC.
The sums of the peaks were 0.62 and 9.411879 USDC before gas. The second round moved the observation window to 26518762..26527761.

The old report described three same-sender pairs as adjacent.
The new window shows why the transaction indices matter.
At 26519687 one transaction intervened, while at 26521185 the two were adjacent.
Each closing transaction changed one tracked pool.
Receipts show the included order but cannot identify a target price, who could have obtained a slot or what generally keeps these prices close.
[Repair 45f2d31](https://github.com/R1cK-ChaN/onchain-arb/commit/45f2d31c243fac44b7cb219b780dda3cf4d7be40)

### Second audit · 2026-11-30

The old replay counted a `Sync` as a change even when it wrote the same reserves.
It now compares each write with the previous reserves of that pool.
Moving from blocks 26518411..26527410 to 26518762..26527761 changed the number of reported reserve changes from 989 to 1,023.
They spanned 943 and 976 transactions respectively, of which 11 and 12 changed both pools.
The median absolute closing gap moved from 2.6 to 2.5 bps and the 90th percentile from 11.1 to 11.2 bps.
Both windows had 3 of 9,000 block ends outside the band and six profitable excursions.

All six profit peaks in the new window occurred at their opening log.
The largest, 4.620496 USDC, was at block 26526963, transaction 2, log 14.
The report lists the gap at peak profit separately from the widest gap.
It also includes blob fees in the cost of each whole transaction.
All 12 opening and closing receipts were type 2, so their reported fees were unaffected.
A replay of the original 26490264..26499263 window with saved logs and fresh parent reserves confirmed the 14.0 bps 90th percentile.
Uniswap V2 had emitted 12 logs before the first SushiSwap log.
[Repair ebcd3b9](https://github.com/R1cK-ChaN/onchain-arb/commit/ebcd3b9d02a90badccd7735d5cc64aac8448af97)

### Third audit · 2026-11-30

The reader now checks reply IDs, retries HTTP and JSON-RPC rate limits and honors both forms of `Retry-After`.
It matches the block hashes on opening and closing receipts and their fee headers to the corresponding `Sync` logs. When a log marks peak profit, it also checks that log against the peak header.
The tables and figure for blocks 26518762..26527761 omit the raw replies and retry history. The block-end gap figure uses only the parent reserves and `Sync` logs.
[Repair fc46827](https://github.com/R1cK-ChaN/onchain-arb/commit/fc4682742ade880040c8ea7ce4c00747825d4abc)

### Fourth audit · 2026-12-01

A replay now compares both providers’ ordered `Sync` logs and keeps their caches separate. It stops on a zero reserve and leaves the opening log and reserves unknown when a profitable gap is already open at the start. For each opening and closing, it checks the receipt’s transaction hash against the `Sync` log before using the sender or fee.

In blocks 26518762..26527761 all six excursions had an opening log. The recorded block ends rule out a zero reserve there, but a later write in the same block could have overwritten one. The published run used one log provider. “Its totals cannot show whether it missed an intermediate write.” The README now attributes sender and fee details to the returned receipts. The saved tables and figure “do not show whether each receipt named the requested transaction”.

A rerun on 2026-12-01 read all 9,000 blocks of 26518762..26527761 again. PublicNode returned HTTP 403 for the first log page, so MEV Blocker's free archive endpoint served the logs, headers and receipts, and dRPC read the logs independently in 90 pages. Both returned the same 1,023 ordered `Sync` events, and both pools had positive reserves at entry and after every recorded write. All 12 opening and closing receipts named the requested transaction, and their block hashes and the fee headers matched the logs. The rerun reproduced every published number for this window. The raw replies and the history of each request are saved and replay offline. The original run's retry history cannot be recovered, and a write missing from both providers would still escape the comparison.
[Repair 3aaa6c1](https://github.com/R1cK-ChaN/onchain-arb/commit/3aaa6c1e8667521a27d032a0d9e866f23ebac2f8)
[Rerun da8426b](https://github.com/R1cK-ChaN/onchain-arb/commit/da8426b06d83c6c09c6855f991957bb6f60db018)

## [Lesson 03 · An atomic round trip](../lessons/03-atomic-arb/README.md)

At the original fork block 26499325, both the published “best” input of 4.406347091505514387 WETH and the corrected 4.406347091025662580 WETH bought 7,469.187385 USDC.
The smaller input earned 479,851,807 wei more.
The repair finds the cheapest input for the chosen output.
Other USDC outputs could still do better.
Rounding the square roots separately moved the starting estimate by one wei without changing the output.

On the new fork at 26527187, the local 5 WETH sale opened a gap of −1,363.22 bps, compared with -1,381.68 bps on the old fork.
The chosen input was 4.404983422107371163 WETH and the gross gain was 0.320685892563254695 WETH, compared with the published 0.325846202858131579 WETH on the old fork.
The old seller shortfall and arbitrageur gain were 631.42 and 553.51 USDC.
Valuing both at the same pre-sale Uniswap price in the new run gave 605.273834 and 530.561072 USDC.
The test did not attribute the 74.712762 USDC remainder to fees or price impact.
The old final gap of -57.85 bps was described as the edge of the fee band.
The new gap of −57.88 bps finished 2.03 bps inside its lower boundary.

The lesson withdrew its transaction gas estimate of about 177,000 (156,185 plus 21,000).
The 156,185 gas counted by the test includes the caller helper and follows earlier reads.
No standalone receipt was measured (PF-135).
A new break-even test confirms that returning exactly the input also reverts and restores both pools’ reserves.
[Repair 39847c0](https://github.com/R1cK-ChaN/onchain-arb/commit/39847c021ec42b22eeff86ad63760969b4a623f4)

### Second audit · 2026-11-30

The test contract wrapped ETH and transferred WETH to the trader, who approved `TwoPoolArb`.
The lesson had attributed the wrapping to the trader.
On the fork of 26527187 the untouched pools quoted a loss of 0.021414237782571559 WETH on 1 WETH in.
The figure now distinguishes both quoted losses from the zero WETH balance changes after the trades reverted.

At block 26499325 the split square roots gave 4.406347091505514387 WETH and the square root of the product gave 4.406347091505514388 WETH.
All three inputs quoted the same final return.
Using the smallest input earned 479,851,807 wei more than the split-root estimate.
The cross-reference to lesson 4 now identifies the asset borrowed from Uniswap as USDC and the repayment asset as WETH.
[Repair 6ad4aa6](https://github.com/R1cK-ChaN/onchain-arb/commit/6ad4aa64db17e1ddb560e8e971874e4a298ea7e6)

### Rerun · 2026-12-01

Four Forge tests ran on each of two local forks, with both pools' starting reserves read by Multicall3. At block 26527187 a sale of 5 WETH opened a gap of −1,363.22 bps, and the round trip gained the quoted 0.320685892563254695 WETH. The original sizing example at 26499325 also matched. MEV Blocker supplied both forks after dRPC rate-limited reads at the first block. The original requests, replies and test output are missing. The rerun saved raw RPC replies, attempt records and Forge gas, logs and traces. Calls inside Forge produced no standalone transaction hash, receipt or mined header.

[Rerun 4b65600](https://github.com/R1cK-ChaN/onchain-arb/commit/4b6560009a108a386ea4bbd419da589d0a5c3bc5)

## [Lesson 04 · A flash swap without supplying principal](../lessons/04-flash-swap/README.md)

At fork block 26499359, 4.411703929230475491 WETH bought the same 7,479.709944 USDC as the published 4.411703929376820811 WETH.
The smaller input raised gross profit by 146,345,320 wei on either funding route.
The repair compares neighboring USDC outputs at the least WETH each costs.
The maximum profit was verified for the two recorded states.
The sizing rule has no general guarantee.

At the new fork block 26527219, both routes paid 4.406744034496239460 WETH and gained 0.320952741832085754 WETH before gas.
The old reported gain was 0.326701945663677274 WETH.
The self-funded and flash calls used 156,185 and 247,252 gas on the old fork, versus 148,634 and 247,339 on the new fork.
The difference changed from 91,067 to 98,705 gas.
Setup had touched different storage before each call, so the difference does not isolate the callback cost.

The flash trader needed no swap principal.
An ordinary sender would need ETH for gas (PF-137).
The new tests compare both routes from the same snapshot, check exact repayment and exercise the callback guard.
[Repair cc7fe35](https://github.com/R1cK-ChaN/onchain-arb/commit/cc7fe355fb7c85c727e1dec4b98a5bf26225e661)

### Second audit · 2026-11-30

The Chinese text had described the 91,067 gas difference at block 26499359 as a rerun.
That value came from the original tests.
The figure now identifies the 148,634 and 247,339 gas readings as self-funded and flash calls after a simulated sale of 5 WETH on the local fork of 26527219.
The test did not measure transaction inclusion or position within a block.

A new check confirms that the former lending pair cannot call back after a successful swap.
This extends the checks before the first swap and for a wrong `sender` during a swap.
The published gas and profit figures stand.
[Repair a92e2d1](https://github.com/R1cK-ChaN/onchain-arb/commit/a92e2d1c2fb1759ab698f47f71b22f81f435b484)

### Rerun · 2026-12-01

Forge repeated the funded and flash routes on local forks. The flash call used 98,705 more gas at block 26527219. The original timers at 26499359 differed by 91,067 gas, and the smaller input raised the gain on either route by 146,345,320 wei. PublicNode refused the historical reserve read. dRPC supplied both forks. The earlier run kept reserves and figure inputs but no request or reply files. The saved reply bodies, attempt records and Forge gas, logs and traces reproduced the report and figure offline. The test calls produced no transaction hashes or receipts.

[Rerun 917daa8](https://github.com/R1cK-ChaN/onchain-arb/commit/917daa8f905fb513e7304a42d0d7d5a56f836dd0)

## [Lesson 05 · Paying for a place in the block](../lessons/05-paying-for-position/README.md)

The original report called the unexplained change in the fee recipient’s ETH balance “direct payments”.
That remainder includes ordinary incoming transfers and nets internal inflows against outflows.
A zero can hide offsetting transfers.
The balance and transaction order cannot establish who bought a position, identify the builder or establish that a sender had an arrangement with one.
A bundle can allow a transaction to revert and still include it.
Such a transaction pays gas (PF-6, PF-12).

Counting reverted transfers and transfers to self could inflate both apparent income and payouts.
The accounting now excludes them from outgoing value.
It counts blob fees in the burn and charges them only to their sender.
In the new window none of the blob transactions came from a fee recipient, so this correction increased the burn and left the residual unchanged there.
The repair did not replay the original window.
The columns below describe different samples. The 16-block column was later replaced by a new 90-block observation.

| Measurement | 26499312..26499401 (90 blocks) | 26527294..26527309 (16 blocks) |
|---|---:|---:|
| Transactions | 25,695 | 4,325 |
| Base fees burned / priority fees (ETH) | 0.2996 / 2.8355 | 0.1010 / 0.1462 |
| Old “direct payments” / new net residual (ETH) | 1.7413 | 0.0807 |
| Remainder as a share of priority fees plus remainder | 38.0% | 35.6% |
| ETH sent by recipients and share of the same denominator | 3.6114 (78.9%) | 0.1185 (52.2%) |
| Blocks with the most frequent fee recipient | 57 of 90 | 6 of 16 |
| Zero priority fee, first three positions / later positions | 29.3% / 2.8% | 20.8% / 2.6% |
| Neighbouring transactions in descending or equal tip order | 79.4% | 80.8% |

The old overlapping window 26499359..26499418 also used the earlier accounting.
Its 70.7% labelled direct payments and 61.9% sent onward have no corrected values in the repair.
[Repair 2a72ba5](https://github.com/R1cK-ChaN/onchain-arb/commit/2a72ba5f260d7ee47d3cd8fd65576c718779f835)

### Second audit · 2026-11-30

The text incorrectly said a positive residual remained after subtracting priority fees alone.
In the same blocks, 26527294..26527309, recipients' balances rose by 0.1082 ETH.
Subtracting 0.1462 ETH in priority fees leaves −0.0380 ETH.
The recipients received no withdrawals.
Adding back recipients' own fees of 0.0002 ETH and outgoing value of 0.1185 ETH gives the published 0.0807 ETH.
The table and figure labeled this the adjusted residual. The restored 90-block sample is recorded below.

PublicNode returned HTTP 403 for a historical balance.
The replay combined its blocks and receipts with balances from `rpc.mevblocker.io` at matching block hashes.
The lesson also distinguishes the `miner` fee recipient and a self-declared `extraData` label from a verified builder identity (PF-82, PF-11).
[Repair b81566d](https://github.com/R1cK-ChaN/onchain-arb/commit/b81566d55c305745f184ba119933f53f30fa7c27)

### Third audit · 2026-11-30

The reader now rejects a block if receipt gas use fails to add up to the header’s `gasUsed` or an effective gas price falls below the base fee.
For blocks 26527294..26527309 the saved totals reproduced the adjusted residual. The raw receipts and RPC replies needed to check individual gas prices, gas totals, reply IDs and rate limits were unavailable.
The smallest reported share, 2.6%, exceeded the formatter’s `<0.1%` threshold.
[Repair d2dc577](https://github.com/R1cK-ChaN/onchain-arb/commit/d2dc5771bca7d45a8bdea2cec2ee3d1e5be55205)

### Restored sample · 2026-11-30

Over blocks 26527294..26527309, the interim 16-block sample, fee recipients earned 0.1462 ETH in priority fees. Their adjusted residual was 0.0807 ETH, or 35.6% of priority fees plus residual.
Across the new 90-block sample, 26527910..26527999, priority fees totaled 1.0797 ETH and the residual was 2.3984 ETH (69.0%).
The share paying no priority fee rose from 20.8% to 33.7% in the first three positions and from 2.6% to 3.1% afterward.
[Repair 9c39bd9](https://github.com/R1cK-ChaN/onchain-arb/commit/9c39bd94c4c9896638460ab509459faeb6d1ef99)

### Rerun · 2026-12-01

In blocks 26527910..26527999, all 27,784 receipts matched their transactions. Priority fees again totaled 1.0797 ETH, and the adjusted balance residual was 2.3984 ETH. Each input came from one provider. PublicNode supplied the blocks and receipts, and MEV Blocker supplied balances at the block hashes. All 271 decoded results matched the earlier cache. Only the rerun kept the raw bodies and attempt histories, including three balance requests that timed out before succeeding. Offline replay reproduced the report and figure.

[Rerun 85af273](https://github.com/R1cK-ChaN/onchain-arb/commit/85af273fa04b46fc24cf4b444f8a80840cde021d)

## [Lesson 06 · The pool against the exchange](../lessons/06-pool-vs-exchange/README.md)

The old method inferred swaps from successive reserve snapshots, losing the first change.
It could value a swap with a Binance candle that closed after the chosen instant.
The repair reads `Swap` for flows and every `Sync` for reserves, and uses the last candle already closed.
It also handles liquidity changes before the first swap, separates break-even swaps, and uses exact fractions and integer square roots.

The original blocks 26490414..26499413 (883 swaps) were **never revalued**.
The new blocks 26526129..26527328 had 104 swaps.
Both columns value the pool’s swap gains and losses in USDC at the indicated Binance prices (pool markout).

| Price time | Original window | New window |
|---|---:|---:|
| 12 s before | +2,047.42 | +615.421368 |
| Block timestamp | +301.72 | +606.596713 |
| 12 s after | -18.31 | +605.112841 |
| 1 min after | 388.64 | +630.871068 |
| 5 min after | 622.55 | +646.663648 |

The original report concluded that the pool gave back nearly all its fees.
At block time it put fees at 4,393.90 USDC and the amount given up before fees at 4,092.19 USDC.
In the new window the fees were 705.397450 USDC and pre-fee markout was -98.800737 USDC.
Losing swaps accounted for 74.5% of volume in the old sample and 44.0% in the new one.

The new totals stayed positive at all five times. The second round confirmed this for 26526129..26527328 and measured a subsequent window with losses at three of the five price times. The later 9,000-block observation had gains at all five.
The old claim that twelve seconds determined the sign has no corrected old-window estimate.
The comparison measures the pool’s swaps against one exchange price.
The earlier claims about passive providers’ earnings, informed large traders and differences larger than chance were withdrawn.
The analysis did not account for LP dilution, identify traders or model correlations between their swaps.
[Repair 64177ee](https://github.com/R1cK-ChaN/onchain-arb/commit/64177eec6e69a4ff101790170e8fb64659b5fdbd)

### Second audit · 2026-11-30

The corrected reader checks the block hash before taking a missing timestamp from a header and rejects a candle already 60.001 seconds old.
In both windows below every log supplied a timestamp and every candle closed 1 ms before its reference time.
Replaying the first window confirmed all five signs.
The sign changes in the second window came from different swaps and prices. Both windows were later replayed as subsets of the restored 9,000-block sample.

| Binance price time | Blocks 26526129..26527328, 104 swaps (USDC) | Blocks 26527329..26527841, 42 swaps (USDC) |
|---|---:|---:|
| 12 s before | +615.421368 | +17.762005 |
| Block timestamp | +606.596713 | -1.867612 |
| 12 s after | +605.112841 | -1.396660 |
| 1 min after | +630.871068 | +3.723746 |
| 5 min after | +646.663648 | -3.027220 |

Across the two windows the median pool-to-exchange gap moved from 27.2 to 27.4 bps, the 90th percentile from 36.3 to 30.9 and the 99th from 65.4 to 31.7.
At block time the fees went from 705.397450 to 90.946950 USDC and the pre-fee markout from -98.800737 to -92.814562 USDC.
Losing swaps' share of volume went from 44.0% to 58.6%.
In the 42-swap window, flooring the fees once per swap gave 14 micro-USDC less than rounding once on the total.
[Repair 92115ba](https://github.com/R1cK-ChaN/onchain-arb/commit/92115bac83d4451a53d7ee9fe7bcf4e5a6a5b31d)

### Third audit · 2026-11-30

The reader rejects repeated log indices within a block and checks that each `Swap` immediately follows a `Sync` from the same transaction (PF-150).
It also rejects duplicate or malformed one-second candles and checks RPC reply IDs. At the time of this audit only the summary and figure were available for blocks 26527329..26527841. They could not establish the log pairs, candle rows or retry history.
[Repair fa561ed](https://github.com/R1cK-ChaN/onchain-arb/commit/fa561edd5c2f6c0e9cbcc55d53a6fdf2ee6343a4)

### Restored sample · 2026-11-30

In blocks 26527329..26527841 (513 blocks, 42 swaps), the pool lost 1.867612 USDC at the block-time price. Only prices 12 s before and 1 min after put it ahead.
Across blocks 26519000..26527999 (9,000 blocks, 835 swaps), it gained 668.921735 USDC at block time. The lowest total was +514.108908 USDC, using prices 12 s after block time.
Replaying both shorter windows from the full window’s logs and candles reproduced their signs. The original 9,000 blocks, 26490414..26499413, still have no valuation under the repaired method.
[Repair d1751fb](https://github.com/R1cK-ChaN/onchain-arb/commit/d1751fb53b20b90bb433da4b0a697cff8a40679a)

### Fourth audit · 2026-12-01

The reader compares the ordered `Sync` and `Swap` logs from two providers. It caches each page by provider and filter, fetches disagreeing pages again and stops if either reserve is zero.

The original pages for blocks 26519000..26527999 have no source URL. All 851 `Sync` and 835 `Swap` logs matched MEV Blocker and dRPC, including the block timestamps. Both reserves were positive in every snapshot. “A log missing from every source would escape this comparison.”

A rerun on 2026-12-01 started from an empty cache and read blocks 26519000..26527999 again from MEV Blocker and dRPC, with 109 pages of Binance candles. All 202 requests returned HTTP 200 on the first attempt. Both providers returned the same 851 `Sync` and 835 `Swap` logs, timestamps included. The rerun reproduced the three tables, the fee sums, the times and both shorter windows. Every reply is saved with a record of its request and replays offline. A log omitted by both providers would still escape the comparison.
[Repair b15ac46](https://github.com/R1cK-ChaN/onchain-arb/commit/b15ac46c48ba25dadfb38f1b2703839ea5c63d8a)
[Rerun 7a5b0ac](https://github.com/R1cK-ChaN/onchain-arb/commit/7a5b0ac116c3126af40d0f5c981141676359f8e8)

## [Lesson 07 · Buying YES and NO](../lessons/07-yes-no-sum/README.md)

In the 2026-11-26 window, 12:28:44–12:38:43 UTC, the cost of 100 pairs was priced at the best asks even in 3,152 observations that lacked the shares.
Only 9,075 of 12,227 had the required depth.
The 5,518 “distinct” states used only the YES timestamp and hash.
The repair requires both hashes, tests the bid and ask sums independently when one side is empty, and prices 100 pairs only at sufficient depth with a known fee.
A missing fee schedule had been treated as zero.
The reader now accepts only documented market versions.

On 2026-11-30, 09:45:27–09:46:26 UTC, 568 of 600 observations had both sums, spanning 316 distinct pair states.
As in the earlier window, no ask sum was below 1 pUSD and no bid sum above 1 pUSD.
The old median, 90th percentile and maximum estimated losses on 100 pairs were 1.23, 3.48 and 19.42 pUSD.
On the 440 eligible new quotes they were 0.50693, 3.34350 and 5.03550 pUSD.
The full books mirrored each other at every level in 12,218 of 12,227 earlier observations and 567 of 568 new ones.
In each of the nine old exceptions a size differed at one price level.
One affected the best NO ask.
One discrepancy persisted at the next poll, but the cause was unknown.
The single new mismatch was away from the best price. The second round sampled another window that day and found a full mirror in every comparable observation.
The old raw books were unavailable for repricing.
Polls establish the displayed quotes and size.
They cannot establish that both legs would fill or that a taker could never reach a quote between polls.
[Repair e8886f9](https://github.com/R1cK-ChaN/onchain-arb/commit/e8886f9d00d8be887c37dd4f610fe9efe8feae5c)

### Second audit · 2026-11-30

The reader now pages through the listing for distinct eligible markets, requires distinct outcome IDs and saves the raw listings and book batches.
The old text treated matching sizes at complementary prices as a rule.
It is a prediction checked against the displayed books.
Fees are in USDC (PF-16).
The model rounds each leg’s fee down to a multiple of 0.00001 USDC and assumes 1 USDC equals 1 pUSD.
Settlement rounding and that exchange rate were unverified.

On 2026-11-30 the observation moved from 09:45:27–09:46:26 to 11:45:35–11:46:33 UTC.
Out of 600 requested book pairs in each window, observations with both sums fell from 568 to 483 and distinct pair states from 316 to 199.
Neither window had a bid sum above 1 pUSD or an ask sum below it.
Full-depth mirrors went from 567 of 568 to 483 of 483.
The earlier exception was a NO ask showing 1,060 shares where YES predicted 560, away from the best ask.

The median, 90th percentile and widest YES spread went from 0.004, 0.010 and 0.030 pUSD to 0.001, 0.010 and 0.010 pUSD.
Each window had 440 eligible quotes for 100 pairs.
Their median, 90th percentile and maximum estimated losses after merging went from 0.50693, 3.34350 and 5.03550 pUSD to 0.23148, 3.38950 and 3.47950 pUSD.
Neither earlier window's raw books were available for replay.
[Repair ffa1ba9](https://github.com/R1cK-ChaN/onchain-arb/commit/ffa1ba9a91d91921b6165aa301f24f7d514b206b)

### Third audit · 2026-11-30

The reader now ignores leading zeros when comparing decimal token IDs, requires nonblank state hashes and uses only price levels with positive size.
The summary for 2026-11-30 at 11:45 UTC recorded no ask sum below 1 pUSD. It omitted token IDs, hashes and individual sizes for the 43 shallow ask pairs. Without the raw listing and books, the audit could not tell whether empty levels affected prices or depth.
[Repair 2ff57bd](https://github.com/R1cK-ChaN/onchain-arb/commit/2ff57bd037a791fdf0158374ac0aec8e8bea5393)

### Rerun · 2026-12-01

The November 26 window and both November 30 windows lack listings, books, market IDs, pinned blocks and request records. Their rankings, prices, depth, fees and losses cannot be read again or tied to historical trades or resolutions. At 11:45 UTC on November 30 the summary accounts for 43 shallow ask pairs. Without their sizes the effect of empty levels is unknown, and the reported median loss of 0.23148 pUSD on 100 pairs cannot be recalculated. Two separate December 1 samples, 10:42:34–10:43:33 and 10:43:54–10:53:53 UTC, found no ask sum below 1 pUSD or bid sum above it. Median losses before gas on 100 pairs were 0.22933 and 0.34213 pUSD, respectively. Polymarket supplied both feeds. Saved Gamma listings, CLOB books and request records reproduced both reports offline.

[Rerun 0272ab6](https://github.com/R1cK-ChaN/onchain-arb/commit/0272ab6e7cd3f1a40122465cd63eec1e91eb3140)

## [Lesson 08 · Prices across exclusive outcomes](../lessons/08-outcome-sum/README.md)

On 2026-11-26, 12:45:12–12:55:13 UTC, 675 of 4,500 polls had bids summing above 1 pUSD.
The median depth was 11 sets and the maximum was 91.
None supported the published 100-set figures.
Those extrapolations gave a median surplus of 1.70 pUSD before fees, median fees of 4.57 pUSD, a median net of -2.87 pUSD and a best net of -0.78 pUSD.
The old books were unavailable for repricing.
For a sale, the repair uses the smallest size among the displayed best bids, up to 100 sets.

On 2026-11-30, 09:41:52–09:42:54 UTC, 60 of 450 polls had bid sums above 1.
Only 30 of those 60 could take 100 sets.
At the tested sizes the median cash surplus was +0.56000 pUSD before fees and −3.14540 pUSD after fees.
The best after-fee quote was −0.92497 pUSD for 35 sets. The second round replaced this observation with a later window whose best quote was −2.86007 pUSD for 100 sets.
A separate read at Polygon block 98217516 found a conversion fee of 0 bps for all 15 sampled events (PF-17, PF-40).

On the buy side, 4 of 15 events qualified as complete sets in each window.
No complete set’s asks summed to less than 1 pUSD in the 1,200 old or 120 new observations.

The old report said bids stayed above 1 throughout ten minutes for two events and reported runs of up to 46 and 86 seconds for two others.
It treated matching hashes as proof of elapsed seconds and could count an absent book as unchanged.
Both NBA and PGL had positive sums in all 30 new polls, but all hashes matched at the next read only 5 and 3 times respectively.
A missing book now excludes the event poll and breaks a run.
Matching hashes in consecutive reads do not establish continuous quote availability. `Other` can meet the trading filter.
Fees depend on prices and rates as well as the number of legs.
Unsold YES shares leave a position, and an incomplete basket’s shortfall from 1 pUSD supplies no price for `Other`.
[Repair 7b347df](https://github.com/R1cK-ChaN/onchain-arb/commit/7b347df37dc131f57492ad240782ac28e65c86c2)

### Second audit · 2026-11-30

The reader now matches the YES label to the token ID for each market version and checks group membership, distinct IDs and fee schedules.
Complete sets require an explicit false `negRiskAugmented` flag.
The reader finds the best price on each side regardless of list order and drops an event poll from both sums if any selected book lacks a state hash.
A run of consecutive polls ends when the bid sum is unknown or at most 1 pUSD.
Identifying the outcome with the smallest bid size requires the raw books, which were unavailable in the third audit.

Both samples were taken on 2026-11-30.
The earlier books were unavailable for repricing, so the two columns describe different quotes.

| Measurement | 09:41:52–09:42:54 UTC | 12:05:44–12:06:45 UTC |
|---|---:|---:|
| Selected outcomes across 15 events | 385 | 366 |
| Bid sums above 1 pUSD / measured polls | 60 / 450 | 30 / 450 |
| Above 1 with depth for 100 sets | 30 of 60 | 30 of 30 |
| Above 1 with all hashes matching at the next read | 8 of 60 | 13 of 30 |
| Median sale proceeds less split cost, before / after modeled fees (pUSD) | +0.56000 / −3.14540 | +1.70000 / −2.86007 |
| Best after-fee cash result (pUSD) | −0.92497 for 35 sets | −2.86007 for 100 sets |
| Complete events / sampled events | 4 / 15 | 5 / 15 |
| Complete ask sums below 1 pUSD | 0 of 120 | 0 of 150 |

Only **NBA: 2027 Champion** had bids summing above 1 in the later window.
The cash surplus fell short of modeled fees in both windows.
The separate conversion-fee reads at Polygon blocks 98217516 and 98223267 both returned 0 bps for all 15 events.
The model assumes USDC/pUSD parity and rounds each leg’s fee down to a multiple of 0.00001 USDC (PF-16).
In the 5-set test this left 0.00002 pUSD, while rounding to the nearest fee step gave break-even.
Settlement rounding above the minimum was unverified.
[Repair b8b2c88](https://github.com/R1cK-ChaN/onchain-arb/commit/b8b2c88d1a3c9ffe36320ed65bdf28154b8b0583)

### Third audit · 2026-11-30

Eligibility now requires an explicit `false` for `closed` and `true` for `active`, `acceptingOrders` and `enableOrderBook` (PF-18). The reader skips price levels with no size.
On 2026-11-30, 12:05:44–12:06:45 UTC, every bid used in the 30 NBA polls with a bid sum above 1 covered 100 sets.
The raw listing and books were unavailable. The summary could not establish whether missing flags affected selection or empty levels affected other quotes.
[Repair a8dae5a](https://github.com/R1cK-ChaN/onchain-arb/commit/a8dae5af3333cf686fb5289da995a7933237aad7)

### Rerun · 2026-12-01

The three published windows lack raw books. In the November 30 12:05:44–12:06:45 UTC window, NBA: 2027 Champion accounted for all 30 bid sums above 1. Their depth, hash matches, fee-adjusted returns and figure cannot be recomputed. The ranking, trading flags, effect of empty levels and retry history are unknown. Tenderly alone confirmed 36 NBA YES IDs and a 0 bps conversion fee at Polygon block 98223267. The other 14 events' IDs and fees remain unchecked. NBA and PGL Major Singapore 2026: Winner had 0 bps conversion fees at 98217516 in the 09:41 window. NBA history showed prices but no fills at 12:05. In a separate December 1 sample at 10:55:24–10:56:25 UTC, 93 bid sums exceeded 1. Three covered modeled fees, and each changed at least one book hash by the next read. Saved contract replies, market histories, fresh books and request records reproduced the reports offline.

[Rerun a0df2d2](https://github.com/R1cK-ChaN/onchain-arb/commit/a0df2d241e30b0c155c59c380a48a76e5c09de11)

## [Lesson 09 · A census of the long tail](../lessons/09-long-tail-census/README.md)

At block 26499575, testing integer inputs around the smooth optimum and at swap-output boundaries raised the count of positive quotes from 706 to 742.
The same 28 cleared the gas estimate.
The old claim that all 678 gains excluded at the original input were below four cents was wrong.
One was 0.04143304 USDC, below the actual cutoff of about 0.04466835 USDC.
The census now compares fee-band ratios as exact fractions.
Its 177,185 gas allowance comes from a lesson 3 test and omits calldata and tips.
No candidate's gas was measured.

At the new block 26527251, the wider search found 760 positive quotes among 1,264 pairs, against 722 at the single input.
Of these, 29 cleared the estimate.
The old census found 917 pairs outside the fee band and the new one found 935.
The old block's published totals were 2.4441 WETH before gas and 2.4428 WETH after the estimate.
The new block gave 2.439751 and 2.438268 WETH respectively. The second round replaced this observation with block 26527857.
These are reserve quotes at tested sizes.
The reserve timestamp records the last write, which can repeat the same balances.
It cannot date the formation of a gap or explain why traders left it.
At the old block none of 186 positive quotes with a write in the preceding day cleared the estimate.
At the new block 2 of 182 did.
[Repair 2a3802d](https://github.com/R1cK-ChaN/onchain-arb/commit/2a3802d24f77370b6da34c3ef213b8a52e69994a)

### Second audit · 2026-11-30

The census moved from Ethereum block 26527251 to 26527857.
Of 1,264 pairs, the count outside the fee band rose from 935 to 939.
Testing only the formula’s input gave 722 and 726 positive quotes respectively.
The wider search found 760 then 764, totaling 2.439751 then 2.439802 WETH before gas.
At both blocks 29 pairs exceeded the estimate.
Their totals after estimated gas were 2.438268 and 2.438393 WETH.
Testing more integer inputs could raise both the number of positive quotes and the number above the gas estimate.

The earlier text said the time since a reserve write told little about whether a quote would cover gas.
The repair gives the counts at the observed block.
At 26527857, 2 of 290 pairs written in the preceding day cleared the estimate, compared with 27 of 974 with older writes.
The chart now labels its bars as counts of pairs.
The census handles timestamp wraparound when choosing the more recent write.
Failed factory, token-address or reserve reads now stop the census.
A missing symbol or an empty USDC/WETH reference reserve only suppresses the affected label or valuation.
All 20,649 reads succeeded at the new block.
[Repair 8254434](https://github.com/R1cK-ChaN/onchain-arb/commit/8254434a01ef0d91704a0106c21e8bf0b0180d3a)

### Third audit · 2026-11-30

The census now reads the header first and pins every contract read to its hash (PF-200). At block 26527857 the earlier census requested state by height.
Its counts accounted for 20,649 reads in 73 batches. They could not confirm a common hash or the response count of each batch.
The raw replies needed to check payload lengths, address padding, distinct token addresses and response IDs were unavailable.
[Repair 3ce055a](https://github.com/R1cK-ChaN/onchain-arb/commit/3ce055acaad1e6817d523f2be8fff0ee52217ac3)

### Rerun · 2026-12-01

The census read blocks 26527857 and 26499575 again by hash through dRPC alone. At 26527857, 764 pairs quoted a gain before gas. Of those, 29 cleared the gas estimate, with 2.438393 WETH left in total. Both searches at the earlier block also matched. The saved 165 HTTP bodies and attempt records reproduced the reports, candidate files and figure offline. The original requests for 26527857 named a height, and their replies are missing, so the hash served then is unknown. The November 26 request timings are also missing, which leaves the rate-limit threshold unchecked.

[Rerun 8802f9a](https://github.com/R1cK-ChaN/onchain-arb/commit/8802f9a9e1c1f184b4bc6e374192e7f1e2a2870d)

## [Lesson 10 · Executing the long-tail round trips](../lessons/10-fork-check/README.md)

The old conclusion that none of the 28 opportunities was real went beyond the test.
On the fork of block 26499575, at the census inputs, 21 buys and 2 sells reverted and 5 trips lost 0.000663 WETH in total before gas.
Only a failed direct buy triggered the second route.
A smaller buy was tried only after both full-size routes failed.
One of the 21 smaller buys succeeded at this block.
The test stopped before the sell.
Lesson 14 later found smaller inputs that gained on four of those tokens at the same block.
One covered the estimated gas allowance.

The repair ran lesson 9's revised sizing at a different block, 26503367.
It selected the original 28 tokens and 8 others.
Of the 36, 22 buys and 3 sells reverted, 8 trips lost WETH, and 3 gained before gas.
All 3 gains came from the added tokens.
Together the completed trades lost 0.000659645878371539 WETH before gas. A later replay at the same block with revised inputs reduced this loss from 659,645,878,371,539 to 659,645,878,371,535 wei.
Only 0.000024305711679607 WETH exceeded that block's allowance.
The fork reads its starting state from a public RPC.
FLOKI's failed balance read was previously shown as 0% and is now marked unavailable.
After a retry the log retains the final full-size error and the small buy's success flag.
It cannot show that a token refused every recipient or every size.
Tests now reject an empty candidate list and distinguish break-even from loss. The second round changed how an empty list is handled, as recorded below.
[Repair 6f52737](https://github.com/R1cK-ChaN/onchain-arb/commit/6f52737e1c4250e59580b9eeb428d62b87dc28e4)

### Second audit · 2026-11-30

At block 26503367 a newer lesson 9 search changed 35 of the 36 inputs.
Two reserve quotes rose by 94 and 524 wei, taking the quoted gain across all candidates from 2.443671513009286577 to 2.443671513009287195 WETH.
Both buys reverted at both inputs.
Every token kept its outcome, but four completed trips each lost one wei less.
The reproduction instructions now pin the census revision as well as the block and check the saved inputs and quotes.

The replacement fork used block 26527251.
The 29 reserve quotes totaled 2.439301310884122645 WETH.
Of the 36 candidates at 26503367, 28 appeared again.
Buy reverts changed from 22 to 21 and sell reverts from 3 to 2.
The earlier fork had 3 gains and 8 losses.
All 6 completed trips on the replacement fork lost WETH, a combined 0.000682714027822631 WETH before gas.
At 26503367, one token’s balance increase on arrival was 100.00% of the requested transfer.
The excess over reserves just before the sale was 85.00% of that transfer.
The probe used that excess to size its request.
It did not read the input the pair recorded after paying out.
A generic run with empty candidate arrays now reports zero walks.
[Repair ba50228](https://github.com/R1cK-ChaN/onchain-arb/commit/ba5022889fde79e81a6c8c707422456f0e6bf022)

### Rerun · 2026-12-01

dRPC supplied the censuses and local forks at 26527251, 26499575 and 26503367. At 26527251, 21 buys and 2 sells reverted, and all 6 completed round trips lost WETH before gas. The small buy at 26499575 also matched. At 26503367 the revised inputs again reduced four losses by 1 wei each. Only the earlier candidate file for 26499575 survived. The rerun saved raw replies, attempt records and failed and completed Forge outputs. Offline execution reproduced the gas and logs of all eight tests. Forge sent no transactions. For lesson 14's separate 3,210 trials, the rerun checked only its published table and summary.

[Rerun a6fb722](https://github.com/R1cK-ChaN/onchain-arb/commit/a6fb722b19ae2e0cf77c4afbe3a39dcad448063e)

## [Lesson 11 · Sizing and ranking three-pool cycles](../lessons/11-three-hop-cycles/README.md)

At block 26503367, trying nearby integers and hop-output boundaries raised positive two-pool quotes from 701 to 738 and three-pool quotes from 2,355 to 2,464.
With the original gas allowances, 36 and 41 still cleared the screen.
The two-pool allowance fell from 177,185 to 152,974 gas and the three-pool allowance from 235,121 to 210,603 gas when the repair used local transaction receipts from forks of blocks 26499325 and 26503367 respectively.
The old three-pool figure added 21,000 to an in-test reading of 214,121.
With the receipt allowances, the same block yielded 37 and 44 candidates.
The fork walks there covered the original 41.
Two completed with a combined gross gain of 0.0000000047 WETH, below their allowances.
Another 15 completed at a loss.

At block 26527283 the revised search found 761 positive two-pool quotes and 2,501 positive three-pool quotes.
Of these, 29 and 20 cleared their respective allowances.
The old three-pool sample quoted 519.42 USDC after estimated gas, with each route taken alone.
The new sample quoted 471.52 USDC on the same basis. The second round moved the search and fork walks to block 26527920.
The largest quote ranked 428 of 3,064 by zero-size rate at the old block and 422 of 3,109 at the new one.
The candidates’ median rate rank was 1,758 in the old sample.
The two middle ranks in the new sample were 727 and 806.
None of the new 20 walks gained at its saved input.
Of these, 16 reverted and 4 lost WETH.
The search gives lower bounds on profitable route counts.
A high rate alone cannot identify shallow liquidity, and a shared token does not establish a common cause for failed trades.
The repair also distinguishes missing reserve reads from empty pools.
[Repair 6970d94](https://github.com/R1cK-ChaN/onchain-arb/commit/6970d94b08f3dcb012f4b64d470ddf6932252e56)

### Second audit · 2026-11-30

From block 26527283 to 26527920, positive gross quotes at the tested inputs rose from 761 to 762 for two pools and fell from 2,501 to 2,483 for three.
At both blocks 29 two-pool and 20 three-pool routes cleared their allowances.
The largest gross three-pool quote rose from 201.83 to 202.67 USDC.
It ranked 422 by zero-size rate out of 3,109 then 3,088 routes with a rate above one.
The 20 candidates, each priced on untouched reserves, quoted 471.52 then 473.41 USDC in total after estimated gas.
At both blocks 16 fork walks reverted and 4 lost WETH.
Their combined loss before gas fell from 0.000134794063359621 to 0.000134584084818031 WETH.

A failed factory or token lookup could omit pools.
The search now stops before saving candidates on a discovery failure.
A successful zero-address lookup means there is no pair.
All discovery reads succeeded at 26527920.
The age screen now computes elapsed time for each pool before comparing the ages, accounting for timestamp wraparound (PF-20).
An empty candidate file with matching arrays gives zero walks.
The fork result covers only the saved input on each route using `hop`, which sizes the swap from the pre-call balance above reserve.
[Repair 599bf09](https://github.com/R1cK-ChaN/onchain-arb/commit/599bf09fd1f4126075fd3a310bf26a92f13960f0)

### Third audit · 2026-11-30

At block 26527920 the report used only the 50th percentile. Both calculations select the 15th of 30 gross quotes and the 10th of 20 rate ranks after sorting.
The fork confirmed the quotes for the 20 selected routes. Without raw Multicall replies, response IDs or HTTP headers, the audit could not check for short payloads, mismatched IDs or an early retry.
[Repair 6c86f45](https://github.com/R1cK-ChaN/onchain-arb/commit/6c86f459fb5ef8ae4539c75491590f847347ff45)

### Fourth audit · 2026-12-01

The local control now checks that its receipt names the transaction it sent. On the fork of block 26503367 the old script accepted a successful receipt at local block 26503374. The search at block 26527920 used the reported 210,603 gas as its fixed three-pool allowance. The files omit the sent hash and raw receipt, “so we cannot check whether the receipt belonged to that transaction.”

A rerun on 2026-12-01 closed that gap for a new run. On a fork of block 26503367 the control again used 210,603 gas at local block 26503374, and all seven receipts named the hashes their sends returned. The search and the 20 walks at block 26527920 were repeated with that allowance and reproduced the published numbers. The send hashes, raw receipts, block headers and Multicall replies are saved and replay offline. The original run's own receipts cannot be recovered.
[Repair 9e2780f](https://github.com/R1cK-ChaN/onchain-arb/commit/9e2780f16acdf0fb244965977d007bf269aabde8)
[Rerun e0f676d](https://github.com/R1cK-ChaN/onchain-arb/commit/e0f676d2bc6307905669cbe9baca98ad9b77f536)

## [Lesson 12 · LVR by the book](../lessons/12-lvr-by-the-book/README.md)

The old opening price used the close of the Binance candle that began at the block timestamp, which could include later trades.
Across the same 9,000 blocks, 26490414–26499413, using the last completed candle cut hypothetical after-fee profit at the fee-band edge from 903.55 to 780.19 USDC and profitable openings from 508 to 503.
The original 20.56% of fees for the edge trade and 93.13% for the before-fee give-away on actual swaps used the later close.
The repair reports a same-window recalculation for the edge trade only.

On the new window, blocks 26524348–26527347, 154 of 3,000 openings had a positive edge trade, totaling 111.79 USDC or 8.06% of fees.
The pool gave away 764.73 USDC before fees on actual swaps, or 55.13% of fees.
The model predicted profitable openings in 10.08% of blocks in the old window and 7.29% in the new one.
The observed shares originally published for the old window and measured in the new one were 5.64% and 5.13%. The second round replaced the latter window with 26527348–26527847.
Each hypothetical trade starts from observed reserves, so successive blocks can count the same gap.
The calculation assumes the hedge fills at the reference price.
The repair also checks the pool against the factory in the pinned read and gets gross inputs from `Swap` events.
Inferring swaps from opposite reserve movements could miss a same-token flash swap.
[Repair 95173c0](https://github.com/R1cK-ChaN/onchain-arb/commit/95173c0c4bae5c0db21a31bcc053feec1f9c4310)

### Second audit · 2026-11-30

On the same blocks 26524348–26527347, the lesson 6 comparison gave 55.52% of fees after dropping the first swap and taking a later candle close.
Including all 278 swaps at the last completed close by block time gives 55.13%.
The fee calculation values both gross inputs together and rounds down once per swap.

The replacement window was 26527348–26527847.
Lesson 6 reproduced the fees and pool net on all 38 swaps there.
Positive openings went from 154 of 3,000 (5.13%) to 27 of 500 (5.40%).
Hypothetical profit at the fee-band edge went from 111.79 to 5.68 USDC, or from 8.06% to 6.98% of actual fees.
For the recorded swaps, fees went from 1,387.16 to 81.41 USDC, the before-fee give-away from 764.73 to 83.09 USDC and pool net from +622.43 to -1.68 USDC.
The give-away thus went from 55.13% to 102.07% of fees. The latter figure is for the interim 500 blocks. The lesson later restored its 9,000-block sample size.
Moving the reference price forward one second lowered the hypothetical profit from 111.79 to 110.82 USDC in the earlier window and raised it from 5.68 to 7.60 USDC in the later one.
The model's 7.29% and 5.89% are stationary probabilities of opening outside the band.
In the replacement window, 16 of the 27 outside openings followed an inside opening and 11 followed one already outside on the same side.
Pool net measures the whole pool's swap flows.
The study did not track individual LP ownership.
[Repair a78b735](https://github.com/R1cK-ChaN/onchain-arb/commit/a78b7357f19dd8a7c35a0a8c930e14d023c18229)

### Third audit · 2026-11-30

The reader now fetches fresh candle pages before reusing an old cache that could contain an interim price.
In the window ending at block 26527847, only the one-second-later row used the candle that opened at 11:39:11 UTC on 2026-11-30. The fetch time and price pages were unavailable, so its effect on that row is unknown.
The HTTP headers were also unavailable to check for a dated `Retry-After`.
[Repair 845dbfb](https://github.com/R1cK-ChaN/onchain-arb/commit/845dbfb722681e878efb2e5627ec253a8de9edc2)

### Restored sample · 2026-11-30

At block-time prices in blocks 26527348–26527847, hypothetical trades to the band edge gained 5.68 USDC at 27 of 500 openings (6.98% of actual fees). The 38 actual swaps lost the pool 1.68 USDC.
Across blocks 26519000–26527999 the hypothetical profit was 908.66 USDC at 375 of 9,000 openings (22.02% of fees). The 835 actual swaps gained the pool 668.92 USDC.
The value given up on actual swaps before fees went from 102.07% of fees to 83.79%. The restored window’s reference price, fee and pool net were checked for every swap against lesson 6.
[Repair 2ce29f2](https://github.com/R1cK-ChaN/onchain-arb/commit/2ce29f2f8bd65232e51f8159db970c7df3213baa)

### Fourth audit · 2026-12-01

Matching end reserves can hide a missing intermediate `Sync`. The replay now compares SQD and PublicNode at every block, checking each reserve write’s log index and both reserves, and all four amounts on each paired `Swap`. A mismatch stops the calculation.

The offline command uses the saved inputs to rebuild the table and model comparison for all 9,000 blocks at 26519000–26527999. “If an older cache lacks the RPC log pages, run once online to fetch them.”

A rerun on 2026-12-01 started from an empty cache and read blocks 26519000–26527999 with this lesson's own reader, where the published observation had reused lesson 6's log pages and candles. PublicNode returned HTTP 403 for the first log page, so MEV Blocker's archive supplied the RPC side of the comparison. SQD answered 27 requests with HTTP 529 and a ten-second `Retry-After` before serving every page. The two log sources agreed at every block, and the rerun reproduced every table entry, the event counts and the model comparison. All replies, the error replies included, are saved with their request records and replay offline.
[Repair 060c37d](https://github.com/R1cK-ChaN/onchain-arb/commit/060c37d9006262bfa697ece5ed50649f6cd0796d)
[Rerun e030b21](https://github.com/R1cK-ChaN/onchain-arb/commit/e030b213125d6046777a1e0dbde6216ed127f2e0)

## [Lesson 13 · Converting NO shares on a Polygon fork](../lessons/13-negrisk-convert-on-fork/README.md)

The conversion was verified for Gamma event `770450`, “Fed Decision in December?”.
The claim that it verified the particular basket priced in lesson 8 was withdrawn because that lesson did not identify this event.
The original Polygon fork at block 98215913 and the rerun at 98218571 gave the same result.
With a fee of 0 bps, each of the five outcomes ended with one YES share.
Converting one NO returned 0 pUSD.
Converting a NO from each of two outcomes returned 1 pUSD.
The selector now skips malformed events whose token IDs fail to decode to a list of two strings.
An offline fixture checks fee rounding for a nonzero fee.
[Repair 9a1ac49](https://github.com/R1cK-ChaN/onchain-arb/commit/9a1ac49e14403284239e4e15f4fc41ac159b8d2d)

### Second audit · 2026-11-30

Fetching Gamma event `770450` by ID returns its current identifiers.
The fork checks them against Polygon block 98218571.
This lookup cannot reproduce the original ranking by volume.
Supplying the matching ID and block reuses the cached file unless `--refresh` is set.

The offline fee test at 1 bp formerly used 10,001 base units.
Rounding down and rounding to the nearest unit both left 10,000.
With 19,999 units, rounding down leaves 19,998 and rounding to nearest would leave 19,997.
The fork's conversion amounts stand.
[Repair deb20e1](https://github.com/R1cK-ChaN/onchain-arb/commit/deb20e1fe5d030433416abca131dd0d3b50fc8e3)

### Third audit · 2026-11-30

Both Gamma discovery and lookup by event ID now require `negRiskAugmented` to be explicitly `false`.
The fork checked the block hash and all five questions at block 98218571. The original Gamma page, RPC batch and HTTP headers are unavailable to check the flag for event `770450`, duplicate response IDs or a dated `Retry-After`.
[Repair 2efbf7a](https://github.com/R1cK-ChaN/onchain-arb/commit/2efbf7a1424b7c405f73415054ea5f2a8fe7b4a4)

### Rerun · 2026-12-01

At Polygon block 98218571, Tenderly supplied state for the contract check and local Forge fork for Gamma event `770450`. Converting one NO or two NOs again left one YES on each of five outcomes and returned 0 or 1 pUSD, respectively. All six gas values matched. The old Gamma page and request records are missing. The original rank, open-order flags, `negRiskAugmented` value, batch reply IDs and retry headers remain unknown. A separate December 1 ranking at 10:39:17 UTC put `770450` first among 50 events and marked it non-augmented. PublicNode's finalized block was 98277380. The rerun saved raw replies, request records and both Forge traces for offline replay. These local calls produced no transaction hashes or receipts.

[Rerun d21ce9b](https://github.com/R1cK-ChaN/onchain-arb/commit/d21ce9b4cc0e16b3fdd37a266aa395e6e983215c)

## [Lesson 14 · Why tokens refuse](../lessons/14-why-tokens-refuse/README.md)

At block 26499575, 216 of 3,210 route-and-size combinations gained before gas.
None of the 28 candidates gained at the census input, but four gained at smaller sizes.
One token's 46,102,904,821,720 wei exceeded the 26,203,628,124,940 wei allowance.
These old-block observations stand.
At the new block 26527315, 205 of 3,070 combinations gained.
None of the 27 candidates gained at the census input, and four again gained at smaller sizes.
The largest gain, 16,280,789,438,542 wei from the same token, fell below the new allowance of 44,671,698,459,155 wei.
Neither run measured gas on that route. A later fork at block 26527825 replaced the observation at 26527315.

The old report always used the default 177,185 gas, even if the census selected candidates with a custom allowance.
The report now uses the recorded allowance and skips that comparison when it is unknown.
A `dust` result on the buy leg means zero raw units of the token, and on the sell leg it means zero wei of WETH.
The repair also retains readable pool balances following a failed peer transfer, selects the most informative measured receipt when a sale fails, and distinguishes small positive receipts from zero in the displayed percentages.
[Repair e1bfa72](https://github.com/R1cK-ChaN/onchain-arb/commit/e1bfa728e3e62bcf50eda0c3ff41cb5789742e42)

### Second audit · 2026-11-30

From block 26527315 to 26527825, gains before gas rose from 205 of 3,070 tested route-and-size combinations to 291 of 3,342.
Break-even outcomes went from 4 to 14 and completed losses from 431 to 469.
The number of tokens gaining at a smaller input rose from 4 of 27 to 5 of 29.
None gained at the census input.
The largest gain was 16,280,789,438,542 wei at both blocks, below the respective allowances of 44,671,698,459,155 and 36,884,788,025,805 wei.

Both pools credited the buyer for 11 then 12 tokens.
Neither did at the tested sizes for 13 then 14.
The report now separates a search with no positive size to try and an unreadable balance from a measured lack of credit.
It also distinguishes a small balance decrease from zero.
The reported boundary is the largest request observed to credit the buyer.
The chart's label now identifies the count as tokens with a gain.
[Repair 0876a63](https://github.com/R1cK-ChaN/onchain-arb/commit/0876a63c546c35584999643500e1e4812c6a65cb)

### Third audit · 2026-11-30

The repair checks the padding on pool addresses returned by the factory.
At block 26527825 the fork verified the tokens in all 58 pools and reproduced the quotes for all 29 candidates. The original factory replies needed to check the address padding are unavailable.
[Repair fa7a1d8](https://github.com/R1cK-ChaN/onchain-arb/commit/fa7a1d8c5ef9b586d8fce8a755d813fc96370ac7)

### Rerun · 2026-12-01

The census and two Forge tests ran again at blocks 26527825, 26527315 and 26499575. At 26527825, five of 29 tokens gained WETH at a smaller input. The largest gain was 16,280,789,438,542 wei, and none covered the gas allowance. The earlier comparisons also matched. dRPC supplied the state after MEV Blocker timed out and PublicNode refused historical storage. The original raw factory replies are missing. The rerun saved the reply bodies, all attempts including timeouts, and Forge results with gas and logs. Offline execution reproduced all six tests. The local calls produced no transaction hashes or receipts.

[Rerun 76e7da9](https://github.com/R1cK-ChaN/onchain-arb/commit/76e7da9b23178777e9677e467d1f973595f06e8d)

## [Lesson 15 · Routing by prices](../lessons/15-routing-by-prices/README.md)

The cycle benchmark used to credit trades whose input could exceed a pool's remaining reserve capacity.
It now checks every hop.
A zero remaining profit bound applies only to simple cycles that start and end in WETH.
Other tokens can still have profitable cycles.
The snapshot reader also rejects truncated Multicall3 replies, and the lesson distinguishes the rounded continuous input from the extra raw unit spent in each of its integer replay fixtures.

At block 26527347, the joint route used 24 pools and gained 99,559,320 wei more than greedy routing before gas.
Its gross integer replay earned 0.000032097739738299 WETH.
At the new block 26527474, it used 20 pools, earned 0.000043582551672504 WETH and gained 216,171,870,733 wei more than greedy.
Greedy earned 99.99969% of the joint upper bound in the first sample and 99.50399% in the second.
The joint integer replay fell 1,467 and 1,466 wei below the respective upper bounds. The second round measured a new snapshot at 26527857.
The old and repaired cycle benchmarks chose identical trades on the new snapshot.
The repair gives no corrected replay of the old snapshot.
Neither route was executed on a fork.
[Repair bcd9557](https://github.com/R1cK-ChaN/onchain-arb/commit/bcd9557d40d5dcd6e0ad4c08b26117fb8bab7c18)

### Second audit · 2026-11-30

The first repair capped each input in the cycle benchmark.
The joint price solver and its integer replay could still ask a pool to accept more than its reserve field could hold (PF-23).
In a two-pool offline fixture the earlier replay returned zero.
The capped joint route left some tokens unsold and gained 16.518719506223475191 WETH, one wei below the upper bound rounded up to whole wei.
Exact balance attains the unrounded bound for the continuous trades.
Rounding can leave the integer route short of it.

From block 26527474 to 26527857 the joint route went from 20 to 26 pools and from 0.000043582551672504 to 0.000049718122220865 WETH before gas.
Its lead over greedy grew from 216,171,870,733 to 503,812,604,846 wei.
Its shortfall from the upper bound grew from 1,466 to 11,030 wei.
Greedy earned 99.50399% then 98.98666% of the bound.
In the earlier snapshot it reached the upper bound in each of eight rounds.
In the later snapshot it reached the bound in nine of ten rounds.
Round six fell short by 378,138,555 wei.
Replaying the new reserves with the earlier router gave the same joint integer gain.
[Repair 55033e7](https://github.com/R1cK-ChaN/onchain-arb/commit/55033e76de2a9c4a8ddb5c65e6ba3b1e8d9142fa)

### Third audit · 2026-11-30

When selecting a finalized block, the reader now checks the cached hash against the selected header before reuse.
At block 26,527,857 the solver had already excluded pools with identical tokens from the 465 retained pools. The original snapshot and RPC exchanges are unavailable to check discarded pools, cache use, address padding, response IDs or retry headers.
[Repair 031d091](https://github.com/R1cK-ChaN/onchain-arb/commit/031d0912fea454d67baf952868cb7ca8f7899531)

### Hash cross-check removed · 2026-11-30

The lesson removed the sentence comparing its hash at block 26,527,857 with lesson 22's end hash. Lesson 22 had changed its observation window and no longer published the cited hash.
[Repair 3623274](https://github.com/R1cK-ChaN/onchain-arb/commit/3623274aae615f8ab483a3421da93c564dbab4e3)

### Rerun · 2026-12-01

At blocks 26527474 and 26527857 the joint route again beat the greedy cycles by 216,171,870,733 and 503,812,604,846 wei before gas, respectively. At the later block the integer route used 26 pools. PublicNode confirmed the later header but returned HTTP 403 for the first factory read. Only dRPC supplied the complete pool reads, with matching headers before and after each census. The original cache use, replies and retries remain unknown. The rerun saved raw replies and attempt records for discarded and retained pools. Offline replay reproduced both reports, pool snapshots and the figure.

[Rerun 41af160](https://github.com/R1cK-ChaN/onchain-arb/commit/41af160a1725fb1d6df06fd3a1f938c7799e758b)

## [Lesson 16 · A V3 swap tick by tick, compared with V2](../lessons/16-v3-against-v2/README.md)

At block 19000000, the old report treated a zero output at one micro-USDC as a token loss in both directions.
V3 first consumed the input as its fee and produced zero WETH.
The V2 leg reverted, rolling back the whole call and restoring the USDC.
In the reverse order, the trip completed and lost one micro-USDC before gas.
The best input and profit on both routes remained 0 USDC. The second round clarified that the search maximizes gross profit.
The repair also takes the marginal rate from the first V3 price with liquidity in the direction of the swap.
This fixes the case where the starting range is empty.
The offline tests now replay the six published QuoterV2 comparisons at the same block.
[Repair 0536a64](https://github.com/R1cK-ChaN/onchain-arb/commit/0536a64018649b85cbf242aee0b7a2696bd75a83)

### Second audit · 2026-11-30

At block 19000000, 0 USDC still maximized gross profit on both routes.
The report and figure now name the objective.
For a selected nonzero input, the report estimates net profit using gas measured at 10,000 USDC on that route.
Skipping the swap earns 0 USDC with no gas charge.
The fractional bound uses the last marginal rate for any remaining input when the next bitmap word is missing or the next tick boundary reaches the protocol limit.

An independent count of initialized ticks from the saved bitmap, using QuoterV2's endpoint rules (PF-59), matched all six published quotes at the same block.
Fork tests now also check both one-micro-USDC outcomes and the measured gas on each 10,000 USDC round trip.
No published quote, gas measurement or fork outcome changed.
[Repair 75e17e7](https://github.com/R1cK-ChaN/onchain-arb/commit/75e17e7653044118b26be248e3aa438dd1b5c2ca)

### Third audit · 2026-11-30

The RPC reader now checks response IDs and handles rate limits reported by JSON-RPC or by an HTTP `Retry-After` date.
The saved quotes at block 19000000 contain decoded values only. A JSON-RPC 429 would have stopped the old reader before it saved the snapshot. The original headers and response IDs are unavailable.
[Repair 7844716](https://github.com/R1cK-ChaN/onchain-arb/commit/78447163fa3eac2960a82584bd443c706ef05bff)

### Rerun · 2026-12-01

At block 19000000 all six Python quotes matched QuoterV2 in raw units. On the local fork, a 10,000 USDC round trip again lost 43.999932 USDC with V3 first and 46.341243 USDC with V2 first, including gas at the block's base fee. Only dRPC supplied state. The original run left six decoded quotes without raw replies or Forge output. The rerun saved both headers, raw Multicall3 replies, request attempts, fork inputs and Forge logs and traces. Offline replay matched the reports and both figures. The in-memory calls produced no transaction hashes or receipts.

[Rerun a49fe33](https://github.com/R1cK-ChaN/onchain-arb/commit/a49fe333e82ba3ce4b749df4a4a033852f608200)

## [Lesson 17 · Silent calls and arbitrage fills on Base](../lessons/17-probes-on-base/README.md)

A receipt with a matched V4 round trip could be dropped because it also contained an event such as a V2 pair's `Sync`.
The matcher requires exactly two supported swaps and exactly three ERC-20 transfers that match the route.
It allows other event types.
The fill-rate denominator counts ordinary calls only when the target had nonempty, non-delegated code at the end of the call's block.
A successful call with no logs does not reveal what it did internally.

For the same target contract, the old Base window (64,190,308–64,190,607) reported 9 fills in 16 attempts (56.25%).
The new window (64,209,518–64,209,817) had 7 in 15 (46.667%). The second audit measured the next published fill rate on a different window.
Each window had seven silent calls there.
Those calls' share of all block gas was 0.024% in the old window and 0.021% in the new one.
The shorter, 60-block screen at the end of each window had no qualifying target.
All five matched V4 receipts in the new window had exactly five logs, so allowing extra events did not change its count.
The repair did not replay the full old window.
[Repair 3d2a936](https://github.com/R1cK-ChaN/onchain-arb/commit/3d2a936fc7ebad81809eea9eae1aba9abb195873)

### Second audit · 2026-11-30

In Base blocks 64,209,518–64,209,817 the qualifying target had 7/15 fills (46.667%).
In 64,238,268–64,238,567 the same target had 2/7 (28.571%).
Its silent calls fell from 7 to 5, and their share of block gas from 0.021% to 0.015%.
Both fills in the new window fell in its last 60 blocks.
The target had only two silent calls in those blocks, too few to enter the shorter screen.

The reader checks whether the receipt's log list and bloom agree that logs are present (PF-179).
A verified two-input V2 swap counts toward DEX activity.
An unrelated ERC-721 transfer can share the ERC-20 event signature and is ignored when matching a V4 route.
Both classifiers agreed on every transaction in the new window.
Only three receipts from the preceding window were rechecked.
Pool-only matches compare amounts, so two traders using one router can look like a single round trip.
The 4,428-unit surplus at 64,209,538 was after pool fees and before network fees.
[Repair 96661c4](https://github.com/R1cK-ChaN/onchain-arb/commit/96661c4d9bcf53e6960f12311c328ddcf50dff0c)

### Third audit · 2026-11-30

The reader now combines all receipt bloom filters with bitwise OR and checks the result against the block header (PF-179).
The published counts for Base blocks 64,238,268–64,238,567 and for their last 60 blocks omit the blooms. The original headers and receipts were unavailable to check either silent-call count.
[Repair 838a3ce](https://github.com/R1cK-ChaN/onchain-arb/commit/838a3ce02bb0bc2ac4e20857f4046d85bc5734fb)

### Rerun · 2026-12-01

At Base blocks 64,238,268–64,238,567 both classifiers agreed on all 6,905 receipts, including the last 60 blocks. The target with a matched cycle had 2 fills in 7 attempts. In blocks 64,209,518–64,209,817 both classifiers found 7 fills in 15 attempts. Only `mainnet.base.org` supplied the raw replies, saved with request records and the earlier classifier for offline replay. The original November 30 `finalized` reply is missing. A separate query on December 1 at 10:40:19 UTC returned 64,651,243. The rerun did not fetch transaction traces or repeat the paper's measurements.

[Rerun 9ac3d28](https://github.com/R1cK-ChaN/onchain-arb/commit/9ac3d289231497edb1192fca34acd137a6d56ea3)

## [Lesson 18 · Outcome prices and the fee band](../lessons/18-fee-band-by-category/README.md)

The claim that *every* outcome-count group had a negative median bid gap-to-fee ratio is withdrawn.
In the original 09:09–09:39 UTC recording on 2026-11-30, the broad ranges hid an exception.
Events with exactly 22 outcomes had 183 priced bid observations.
All 61 with a defined ratio were positive, with median 500/1409 (about +0.355).
The collector had assumed the last book entry was the best price.
It now selects by price.
The old recording saved only the selected levels, so their original order cannot be checked.

The new 10:04–10:14 UTC window that day had 22 priced bid observations for exactly 22 outcomes.
All had zero modeled fees, leaving the ratio undefined.
Across groups, the old window had 7 near-edge bids among 4,620 defined ratios.
The new one had none among 820.
The old 61 ask crossings all came from “Bank of England decision in December?”.
The new 18 comprised 11 from the Bank and 7 from “Fed Decision in January?”. The second audit replaced this observation with a later roster and window.
The Bank's quoted depth was 88.50–138.16 sets in the old window and 138.50–183.00 in the new one.
The Fed had 5.92 sets at each crossing.

The comparison values 1 USDC of fees at 1 pUSD.
The lesson reports depth only when the gap strictly exceeds the fee.
The new sample's crossing quotes also cleared fees at the listed 5-share minimum on every leg.
Holding a complete set to resolution earns the modeled payout.
Selling earlier depends on the available bids, sizes and fees.
[Repair bc72cba](https://github.com/R1cK-ChaN/onchain-arb/commit/bc72cba44dc2a7193f3701061a39ff4dab78d5b3)

### Second audit · 2026-11-30

On 2026-11-30 the lesson moved from 10:04:16.857–10:14:23.856 to 11:51:14.883–11:53:26.346 UTC.
The earlier window priced 1,111 of 1,122 bid observations and 653 of 759 eligible ask observations.
The later one priced 510 of 510 bids and 295 of 340 asks.
The time and the roster both changed.
The earlier books and Gamma replies were unavailable for replay.

Near-edge bids went from none among 820 defined ratios to 4 among 385.
Modeled fees still absorbed every positive bid gap.
Ask gaps exceeded fees 18 times in the earlier window, all at rate 0.01.
The later window had 10 crossings, 5 each for “Bank of England decision in December?” at 0.01 and “FC Dunav Ruse vs.
PFC CSKA Sofia” at 0.05.
The Bank's displayed depth went from 138.50–183.00 to 33.50–83.50 sets.
The match offered 8.25–9.90 sets.
The maximum ask ratio at rate 0.05 rose from 0.65 to 2.92.
At rate 0.01 it was 1.22 in both windows.
Both new quotes still covered the modeled fees at the 5-share minimum on every leg.

Selection requires distinct events, supported YES token identifiers and rates exact to millionths.
Both selection rules picked the same events in the same order from the later Gamma pages.
The recorder skips missed polls.
If the deadline falls between polls, recording ends with the earlier poll.
[Repair bd22e7e](https://github.com/R1cK-ChaN/onchain-arb/commit/bd22e7eb615dfdc8a51cf65abaef7fce6f380d40)

### Third audit · 2026-11-30

The selector now requires distinct YES and NO IDs and rejects repeated YES positions even when their IDs differ in leading zeros (PF-14).
Enabled fees need a numeric exponent of 1. Book reads skip zero-size levels and require nonblank hashes.
All five polls at 11:51–11:53 UTC on 2026-11-30 finished. The original books and Gamma pages are unavailable to check exponent types, position IDs or hashes.
[Repair 6ff5bc8](https://github.com/R1cK-ChaN/onchain-arb/commit/6ff5bc848a3a0c91385c48f15313aad04bd27a48)

### Rerun · 2026-12-01

The November 30 samples could be checked against their terminal output. At 10:04–10:14 UTC the asks cleared modeled fees 11 times for the Bank and 7 for the Fed. The 11:51–11:53 UTC output confirms 10 ask crossings and the values used in the tables and figure. The original Gamma pages and books are missing, so neither roster nor the best prices, depth and hashes can be checked from raw replies. Only five named events could be identified later. Historical charts lack depth, and the Data API gave no payout vector or block for 24 resolved conditions. Two separate December 1 samples overlapped. At 10:43:06.059–10:45:14.938 UTC one fee-free bid crossed and no asks did. At 10:43:26.282–10:53:35.077 UTC seven asks crossed and no bids did. Polymarket's raw replies, request records and poll times reproduced both new recordings and the historical checks offline.

[Rerun 50d9146](https://github.com/R1cK-ChaN/onchain-arb/commit/50d91463285bb3b8ad6f270591591864916b8c58)

## [Lesson 19 · Direct payments over time](../lessons/19-direct-payments-over-time/README.md)

In Ethereum blocks 26527006–26527505 the published burn of 3.0193 ETH covered execution fees only.
Fee history for those same blocks identified another 0.005219964336603136 ETH in blob fees.
Adding the missing burn changes the denominator for all three shares of burn, priority fees and the remainder.
Both recipient-income shares use priority fees plus the net balance remainder, so burn does not enter their calculation.
The repair did not replay the earlier balance recording.

The repair measured a new window, blocks 26527522–26527569.
Across those 48 blocks, execution and blob burn totaled 0.300394462451743376 ETH.
The remainder supplied 26.98% of measured recipient income, with a per-block median of 5.19%. The later 500-block recording replaced this short sample as the main observation.
The earlier 500-block window had reported 28.37% and 12.63% respectively.
The old “largest direct payment” of 0.16785 ETH at block 26527078 was a whole block's net remainder.
The largest such remainder in the new window was 0.027444616731872545 ETH at block 26527522.
The balance difference cannot identify individual transfers.

The comparison with lesson 5's 38.0% (26499312–26499401) and 70.7% (26499359–26499418) is withdrawn.
Its old accounting added back face value even on reverted and self transfers, and counted only execution fees paid by the recipient (PF-123).
Neither old window was replayed.
Lesson 5's 35.6% came from its interim window at 26527294–26527309. Its restored 90-block sample gave 69.0% at 26527910–26527999.
The reader now labels older recordings as execution-only and rejects files that mix burn definitions.
[Repair e2671ea](https://github.com/R1cK-ChaN/onchain-arb/commit/e2671ea597cad0a2afa525526f4ce55f0f015efc)

### 500-block re-recording · 2026-11-30

The repaired recorder measured 500 consecutive Ethereum blocks, 26527619–26528118.
The second audit briefly replaced this window before the lesson restored these same 500 saved rows.
The net balance remainder rose from 26.98% of measured recipient income in the 48 blocks at 26527522–26527569 to 41.65% in the new window.
The 95% bootstrap interval changed from 15.46%–37.91% to 28.69%–54.12%, and the median block share from 5.19% to 11.70%.
The comparison with the original 500 blocks at 26527006–26527505 and the 48-block repair uses their published figures.
Only the original window's published burn omits blob fees.

| ETH across the window | 26527522–26527569 | 26527619–26528118 |
|---|---:|---:|
| Execution and blob fees burned | 0.300394462451743376 | 2.988327528791803699 |
| Priority fees | 0.387351628914912367 | 6.555073468488845817 |
| Net balance remainder | 0.143101192225628881 | 4.679170403726589109 |

Block 26527992 had the largest net remainder, 0.566034862996293417 ETH, or 12.10% of all positive remainders.
The reader also checks the raw Geth `extraData` bytes because the printable label can hide field boundaries.
All 30 blocks matching the default client signatures had a zero remainder.
The label alone cannot establish who built a block.
[Recording 1488978](https://github.com/R1cK-ChaN/onchain-arb/commit/1488978cc0e72159d196a65bfe7f8448903e612a)

### Second audit · 2026-11-30

The recorder now checks execution gas and blob gas separately against the header (PF-236). The summarizer checks the raw fields of Geth's `extraData` (PF-237) and retains bootstrap draws with positive total income.
Replaying the saved 500 blocks at 26527619–26528118 reproduced the 41.65% share of total income, the 11.70% median and all 30 zero-remainder candidates.
The new 64-block recording at 26528221–26528284 gave 76.52% and 18.81%. Leaving out block 26528234 lowered the share of total income to 38.31%. The lesson later restored the 500-block sample.
[Repair bf4454e](https://github.com/R1cK-ChaN/onchain-arb/commit/bf4454e538126d3a97f4b0cbc9970e24be21f1c4)

### Restored sample · 2026-11-30

The main observation moved from the 64 blocks at 26528221–26528284 to the earlier 500 blocks at 26527619–26528118.
The net remainder accounted for 76.52% of total recipient income in the shorter window and 41.65% in the restored one. The median block shares were 18.81% and 11.70%, respectively.
The repaired summarizer replayed the saved rows offline, checking each remainder, the block sequence and the parent hashes. The recording predates the receipt-to-header blob gas check and lacks the individual receipts and header gas totals needed to repeat it.
[Repair 31b056a](https://github.com/R1cK-ChaN/onchain-arb/commit/31b056aa096ed2a9f8603ff4cb6600cc064abf51)

### Rerun · 2026-12-01

The 500 rows for blocks 26527619–26528118 were rebuilt byte for byte. All 140,057 receipts matched their transactions and blocks. The net remainder again accounted for 41.65% of measured fee-recipient income, with a median block share of 11.70%. PublicNode could not serve the opening balance. MEV Blocker supplied the complete window, and the receipt roots were not independently rebuilt. The earlier cache held only the rows. The rerun saved all 507 response bodies and a record of every attempt, including 27 timeouts. Offline replay reproduced the rows, report and figure.

[Rerun 9d506ad](https://github.com/R1cK-ChaN/onchain-arb/commit/9d506adf521d0a93873834a36367370ad11b9015)

## [Lesson 20 · When the YES and NO books disagree](../lessons/20-mirror-exceptions/README.md)

At poll 515 in the 09:12:20.910–09:42:23.672 UTC recording on November 30, 2026, both routes repeatedly served the original mismatch.
The published 2.026 seconds included the initial batch-only read.
Timing from the end of the first round confirmed by both routes gives 1.750 seconds for the same case, short of the two-second stability threshold.
The full earlier recording was unavailable for reclassification.

The classifier now requires repeated confirmation by both routes, checks for a conflict at the same token, price and timestamp across rounds, and preserves a confirmed catch-up if a different price diverges later.
Elapsed-time bounds cover sightings throughout an investigation.
The report rounds lower bounds down and upper bounds up.

The old window reported 145 triggers, of which 33 cleared on the next read, 2 caught up, 31 were stable, and 79 were unresolved.
The new 10:04:43.715–10:09:50.921 UTC window that day had 21 triggers with counts of 3, 0, 3 and 15 respectively.
Neither window reported a qualifying endpoint conflict.
On the new recording the old and corrected classifiers agreed on all 21 triggers.
In the subset comparable to lesson 7, the old window had 11 exceptions among 31,849 pairs.
Both routes reproduced the original mismatch in five.
The new window had two among 3,428 pairs, and neither was reproduced on both routes.
These follow-ups do not explain lesson 7's nine earlier exceptions. Both subset counts above use the four-sided definition. The second audit gives the revised definition and a later sample below.
[Repair 976120c](https://github.com/R1cK-ChaN/onchain-arb/commit/976120cbb13665f4cfbe75ff24ad35dd6abc7808)

### Second audit · 2026-11-30

The two earlier lesson 7 subsets required matching timestamps and quotes on all four sides.
The revised subset still requires matching timestamps.
It includes any pair for which both bids or both asks are available.
Neither earlier recording was available to recount.
The repair clarifies how the two-second stability rule follows the originally affected levels.
A missing book or a round in which neither route sees the original difference ends the stability test for that trigger.
A later recurrence cannot extend the interval.

On November 30 the 10:04:43.715–10:09:50.921 UTC recording had 21 triggers in 20 distinct state pairs.
At 11:54:07.187–11:59:10.220 UTC there were 19 in 17.
Counts gone on the next read, caught up, stable and unresolved went from 3, 0, 3 and 15 to 1, 0, 4 and 14.
Neither window contained a mismatch that met the endpoint-conflict rule.
The lesson 7 subset went from 2 triggers in 3,428 pairs to 4 in 3,252.
Every qualifying pair in the new window had all four sides.
All four stable triggers were outside the subset.
Across stable triggers, the lower bounds between confirmations by both routes ranged from 2.120–2.185 seconds in the earlier sample to 2.171–2.196 seconds in the later one.

The recorder now measures duration between scan starts and checks the market version and token IDs.
On older summaries with an empty side, replay uses the saved books when available and reports a range when the subset cannot be determined.
[Repair df377af](https://github.com/R1cK-ChaN/onchain-arb/commit/df377afb9bfe3353febbde19a65502fea3ee9d6a)

### Third audit · 2026-11-30

The recorder now follows Gamma's listing until it has 50 distinct condition IDs, skips unreadable or identical outcome IDs, and discards a book response with an invalid hash.
At 11:54–11:59 UTC on November 30, the 3,800 requested pairs over 76 scans show that the first listing page supplied 50 distinct conditions. The original listing and recording are unavailable to check position IDs or blank hashes.
[Repair 5a1a5e8](https://github.com/R1cK-ChaN/onchain-arb/commit/5a1a5e84ca1466e79fbb0c9ee5fc1e4d630af720)

### Rerun · 2026-12-01

For November 30, 11:54–11:59 UTC, the table and figure agree on the trigger counts. The missing roster and books leave the original token IDs and all 19 triggers' sizes, hashes, timings and follow-up classes unverified. Both earlier windows also lack recordings. The Data API reported Soma Bay 2's payout at Polygon block 98226323. The Sindarov name is ambiguous, and the overlapping YES reads lack NO books, sizes and the YES timestamps from polls 49 and 50. Historical charts supply no depth. A separate December 1 sample at 10:39:44.428–10:44:45.317 UTC found nine triggers in 3,800 complete pairs. One cleared on the next read and eight stayed unresolved. Polymarket supplied all three services. The raw replies and request records reproduced the recording and reports offline.

[Rerun ca06dcb](https://github.com/R1cK-ChaN/onchain-arb/commit/ca06dcb0d0e610c5d5c21ac1414c906277cc045f)

## [Lesson 21 · Counting executed atomic arbitrages](../lessons/21-atomic-arbitrage-census/README.md)

The lesson withdraws the claim that pool events recover how a trade was funded.
Its loop starts the listing at the token with a surplus.
Swap amounts alone cannot establish who supplied capital or which token they supplied.
A transaction's execution fee can be compared directly with a WETH gain.
A USDT gain is reported separately.

In Ethereum blocks 26,527,148–26,527,347, 49,475 receipts yielded 28 matches.
Of the 27 WETH gains, 2 fell below their own execution fees.
The new blocks 26,527,425–26,527,474 yielded 12 matches in 13,897 checked receipts.
All 11 WETH gains exceeded their own fees.
The median WETH gain was 0.000109674192963324 WETH in the old window and 0.000129540121551214 WETH in the new one.
The single USDT gain in each was 0.063188 and 0.279457 USDT, respectively. The second audit replaced the latter sample with a later block range.

The scan now checks for missing logs, including a truncated final receipt, and verifies a cached block against its pinned hash before online reuse after a reorganization.
The repair did not rescan the old window with the new checks.
The checks compare two RPC methods at one provider.
They do not independently verify the receipts root.
[Repair 272b8b7](https://github.com/R1cK-ChaN/onchain-arb/commit/272b8b7f225ab57963e237c9da44d30bfd1b3662)

### Second audit · 2026-11-30

The first repair chose the last receipt with logs from the bulk response itself.
If the bulk response omitted every log from the final receipt that actually contained logs, the omission could pass the check if earlier logs covered the same bloom bits.
The reader now starts at the end of the block’s transaction list and requests receipts by hash until it finds one with logs (PF-179).
Both RPC methods still use one provider.
Neither earlier window was rescanned.

In Ethereum blocks 26,527,425–26,527,474 the census had 12 matches in 13,897 receipts.
In blocks 26,527,839–26,527,888 it found 10 in 13,068.
In the earlier window all 11 WETH gains exceeded their own execution fees.
In the later window eight of nine did.
Median gross WETH gain went from 0.000129540121551214 to 0.000067280001875519 WETH, and the single USDT gain from 0.279457 to 0.107990 USDT.
Execution fees for all matches went from 0.001013378515774070 to 0.000658406496717968 ETH.
The lesson counts distinct pool addresses.
The paper it compares against counts exchange-contract addresses.
Several pools can belong to one exchange.
The CLI description now matches its single JSON object, and the chart title identifies the gain and fee comparison.
[Repair dd9a415](https://github.com/R1cK-ChaN/onchain-arb/commit/dd9a41534f1595f287301d5fafa335f075bea55f)

### Third audit · 2026-11-30

After HTTP 429 the reader retries the same request and honors a longer `Retry-After` in seconds or as an HTTP date. If retries run out it stops before reporting counts.
The results for blocks 26,527,839–26,527,888 contain no headers showing whether either endpoint sent a date.
[Repair fc6e86b](https://github.com/R1cK-ChaN/onchain-arb/commit/fc6e86bbad3d1464a2d457fc699aba716ee39890)

### Fourth audit · 2026-12-01

For the last receipt with logs in each block, the scanner now compares every log in order between the bulk read and the read by transaction hash (PF-179). This catches a changed swap amount, a different `removed` flag or an earlier non-swap log that differs even when the final log index agrees. Both reads use the same provider.

The table for blocks 26,527,839–26,527,888 records each match’s position and gain. “Without the original receipt pairs, we cannot tell whether their logs disagreed during that scan.”

A rerun on 2026-12-01 read blocks 26,527,839–26,527,888 again from an empty cache. It saved every block's header, transaction list and receipts, the receipts read by transaction hash, the pool-token replies and a record of each HTTP attempt. The pair check ran in all 50 blocks, and all 426 receipt pairs had identical logs. All 239 requests returned HTTP 200 on the first attempt, none with `Retry-After`. The rerun reproduced the published counts, both tables, all 10 transaction rows and both worked examples, and the saved replies replay offline. Both receipt reads still come from one provider, and the two older windows were not rescanned.
[Repair 6ef3d8e](https://github.com/R1cK-ChaN/onchain-arb/commit/6ef3d8e0d105b69ae91f8c0137c93f8d9822c7b0)
[Rerun 8414685](https://github.com/R1cK-ChaN/onchain-arb/commit/8414685dcb88a0c1b84c0685b4e6f4ba35adbc9a)

## [Lesson 22 · CEX-DEX arbitrage footprints](../lessons/22-cex-dex-footprints/README.md)

A same-token repayment with a zero net leg could take the first buy or sale slot for a pool.
It now counts only toward totals.
A missing Binance candle page could also discard candidates despite evidence of in-window trading on another page.
The reader retains that evidence, reports the available coverage, and continues past a missing Beacon record.
Pool WETH holdings establish neither active V3 liquidity nor price impact at a given size.

In Ethereum blocks 26526888..26527187 the screen retained 97 of 452 swaps (368.3945 WETH, 21.7% of pool volume).
One was in the block's first three transactions.
The replacement window, 26527291..26527410, retained 25 of 175 (97.87621 WETH, 30.6% of pool volume), all after the first three.
The top eleven senders' share of passing volume was 75.9% and 96.2% respectively.
The repair gives no new count for the earlier blocks.

V2 WETH/USDC had a positive gross mark at every horizon in the earlier window.
In the new one it turned negative at +5 s.
Across all pools the closest return to zero was −0.73 basis points in the earlier window and −0.99 in the new one, both at +5 s. These are the two first-round windows. The later sample below crossed zero.
These marks use public exchange prices.
The DEX footprint does not show whether anyone completed a hedge.
[Repair 45b383d](https://github.com/R1cK-ChaN/onchain-arb/commit/45b383d804324cbcfe108751d81e1aebd30e186c)

### Second audit · 2026-11-30

After the first repair the comparison with lesson 6 still used a candle that closed after the block timestamp.
Replaying the same 15 V2 swaps at blocks 26527291..26527410 with the available close corrected nine pool losses to eight, and eight losses first in their direction to seven.
For transaction index 171 in block 26527332 the later close of 1647.90 USDC per ETH had given a loss of 0.036034 USDC.
At the available close of 1648.23 USDC per ETH the pool gained 0.141978 USDC.
The separate lesson 6 claim that 2.8% of 324 losses fell in the first three positions at 26490414..26499413 still uses its old timing. Those swaps were not revalued.

Moving from those blocks to 26527738..26527857 changed the screen from 25 of 175 swaps to 19 of 99.
All three V2 swaps in that 120-block window had a reference price. None gave the pool a loss.
Passing volume went from 97.87621 WETH (30.6% of pool volume) to 40.525334 WETH (27.9%).
The top eleven senders’ share of passing volume went from 96.2% to 85.5%.
All candidates again came after the first three transactions.
The combined taker return at +5 s went from −0.99 to +0.13 basis points.
At +10 s it went from −1.86 to +0.35.
V2 WETH/USDC was negative at every horizon in the new window.
V3 WETH/USDC turned positive at +2 s.
V3 WETH/USDT stayed negative. The lesson later restored the sample to 300 blocks.

Only the two amounts in the swap event enter the taker's mark.
A separate interface fee can reduce what the taker keeps.
A V2 repayment with both tokens flowing into the pool now counts toward volume without taking a place as the first buy or sale.
The reader also verifies parent hashes through the end block and checks logs and receipts against those headers.
[Repair 7743996](https://github.com/R1cK-ChaN/onchain-arb/commit/7743996ebc41e6c1e7eac28c785deb5ec1553e0b)

### Third audit · 2026-11-30

The reader now checks the last cached header's hash against the selected finalized hash. In blocks 26527738..26527857 each of the three V2 swaps had a close one millisecond before its block timestamp under PF-84. None gave the pool a loss.
The smallest reported pool volume share was 2.4%, above the 0.1% display threshold. The original finalized reply, batch response IDs and retry headers are unavailable.
[Repair ceec640](https://github.com/R1cK-ChaN/onchain-arb/commit/ceec640ae425957a902946cf28fbfd27a6ee0bb8)

### Restored sample · 2026-11-30

In 120 blocks at 26527738..26527857, 19 of 99 swaps passed, carrying 40.525334 WETH or 27.9% of volume. In the wider 300-block window at 26527700..26527999, 79 of 386 passed, carrying 332.316 WETH or 32.7%.
All candidates in the smaller window came after the first three transactions. One in the restored window made the first three.
The combined gross return, previously positive only at +5 s and +10 s, was positive at all five horizons and peaked at +2.16 basis points at +2 s.
[Repair c26e40c](https://github.com/R1cK-ChaN/onchain-arb/commit/c26e40c0ba71c7ea815894626ca9c36ad026bf73)

### Fourth audit · 2026-12-01

Before picking the first buy or sale, the scanner now checks every watched swap against receipts for every transaction in each block where the scan found a swap. An omitted earlier swap could change which trade came first. A receipt log marked `removed` stops selection, even if it is a transfer.

In blocks 26527700..26527999, all 48,866 receipts in the 167 blocks with reported swaps gave the same 386 watched swap logs as the scan. “The scan alone covered the other 133 blocks.” The replay reproduced the same 79 candidate transactions.

A rerun on 2026-12-01 started from an empty cache and read the receipts of all 300 blocks in 26527700..26527999, 82,163 in total. The 33,297 receipts in the 133 blocks where the scan had reported nothing contained no watched swap, so the scan no longer stands alone there. The rerun reproduced every published table and both figures, and its `candidates.json` is byte for byte the earlier file. All 394 replies are saved with their request records and replay offline. The scan and the receipts both came from PublicNode, and the receipt roots were not rebuilt.
[Repair 691f8f8](https://github.com/R1cK-ChaN/onchain-arb/commit/691f8f86b21cb0caa377e53ac484a2a8ba3c4ccf)
[Rerun bf9a362](https://github.com/R1cK-ChaN/onchain-arb/commit/bf9a36283a5f1f250215e1ae352121467549f6f9)

## [Lesson 23 · Who won Arbitrum's express lane?](../lessons/23-timeboost-rounds/README.md)

The claim that the two RPCs returned identical raw logs was too strong.
Event identities and payloads matched.
The only differing field was `blockTimestamp`.
Wins are grouped by scheduled round start.
If the contract's latest settled round falls in the window, its settlement must appear in the logs.
This check passed for round 807239 in the September 22 sample.
An earlier settlement and its assignment could still be absent from both providers.

On March 1, 2026, the Arbitrum One window expanded from 00:00–01:00 UTC (437024755–437039731) to 00:00–02:00 UTC (437024755–437054250). The second audit kept these hours and moved the ending block to 437054251.
The first hour had 60 wins, 0.123807532168364687 WETH paid and a mean of 0.002063 WETH.
Both hours together had 120 wins, 0.395455077598220535 WETH paid and a mean of 0.003295 WETH.
Kairos won 51 rounds in the first hour and 100 across both.
Before filtering by round start, each provider returned 124 raw logs in the old March window and 244 in the expanded one.
The first-hour mean still holds in the expanded sample.
The second-hour mean was 0.004527 WETH.
The January, September and November counts stayed as published.
[Repair a3f6b05](https://github.com/R1cK-ChaN/onchain-arb/commit/a3f6b0545b606aaa9a67531787966e17deb9dbbb)

### Second audit · 2026-11-30

For March 1, 00:00–02:00 UTC, the ending Arbitrum block moved from 437054250 to 437054251.
The last slot still fell in round 510722.
The most recently settled round, 510723, started outside the window.
If both RPCs omitted the last settlement in the window, checking only the latest round would miss the omission.
The reader now checks both rounds returned by `resolvedRounds()`.
Both providers supplied round 510722 and its initial assignment.
The September 22 logs likewise contained both 807239 and 807235.
An older settlement can still be missing from both providers.

The two March hours still had 120 wins totaling 0.395455077598220535 WETH.
All 268 awards in the September 22 sample used the single-bid settlement path and cleared at the reserve (PF-89).
The events give no count of bids submitted to the auctioneer.
The figure now names all clock slots as its denominator.
[Repair 72fcbe4](https://github.com/R1cK-ChaN/onchain-arb/commit/72fcbe4c351e2fa53d04a32f420c49ad3cf797a5)

### Third audit · 2026-11-30

Across all four published windows, both endpoints returned matching event identities and payloads. The repair checks RPC response IDs and honors retry dates on HTTP 429. Retries read the same pinned blocks. The reports lack the response IDs and headers needed to check the original replies.
[Repair 37c3cb4](https://github.com/R1cK-ChaN/onchain-arb/commit/37c3cb4e2dd39f6f861c3054e92626968a19c5a3)

### Fourth audit · 2026-12-01

The comparison between the two Arbitrum RPCs now checks the block number and transaction index and stops if either provider marks a log as removed. The original count used the primary RPC. The only difference recorded between providers was in `blockTimestamp`, and both returned zero logs in November.

The raw January, March and September logs from 2026 are unavailable, so “the saved results cannot show whether block numbers and transaction indices matched or whether the second RPC marked any log as removed.”

A rerun on 2026-12-01 read all four published block ranges again with `--check-logs` and saved all 102 log pages from the two RPCs. In all 3,314 log pairs the block numbers and transaction indices matched and both copies had `removed: false`. Only `blockTimestamp` differed. The rerun reproduced the published tables, text and figure, and the saved pages replay offline.
[Repair d0bedca](https://github.com/R1cK-ChaN/onchain-arb/commit/d0bedcae79cc2d3555e86762cfd5aba253f9f383)
[Rerun b1b106d](https://github.com/R1cK-ChaN/onchain-arb/commit/b1b106d9f2f28b7f8e2fe5bf0debbfa511755b0e)

## [Lesson 24 · Buying a near-certain outcome](../lessons/24-near-certain-prices/README.md)

The old entry rule could accept a whole-second price stamped just before the market opened.
The fix rounds a fractional opening time up to the next second.
It also accepts the decimal spelling of the fee exponent and checks that a binary market has two distinct token IDs and two distinct, nonblank outcome labels.

On 2026-11-24 the old sample covered scheduled ends from 18:00 UTC to midnight.
The replacement covers 17:00 to 23:00 UTC.
Coverage changed from 759 to 755 of 800 sampled markets.
Both versions of the code selected the same positions on the new responses.
The old cache was unavailable, so the effect of the code change on the old positions is unknown. The table below records the first-round samples. For the second round the scheduled-end window moved another hour earlier.

| Entry threshold (pUSD) | Positions paying zero / positions, old → new | Mean return after estimated fees, old → new | Median return, old → new | Simple annual rate, old → new |
|---|---|---|---|---|
| 0.95 | 6 / 292 → 4 / 304 | 0.366% → 1.113% | 2.486% → 2.511% | 512.206% → 1,573.521% |
| 0.97 | 3 / 218 → 1 / 226 | 0.237% → 1.132% | 1.594% → 1.508% | 392.212% → 1,878.849% |
| 0.99 | 0 / 112 → 0 / 125 | 0.548% → 0.542% | 0.497% → 0.497% | 1,620.129% → 1,435.252% |

The old opening described buying at 95 to 99 cents.
The model pays the first observed price at or above the threshold.
Of the entries at 0.99, 103 of 112 in the old window and 113 of 125 in the new window paid more than 0.99.
The combined gain went from 60.99237 to 67.32124 pUSD across the two windows.
The fee estimates use schedules read on 2026-11-30.
Historical entry fees and the rounding direction above the minimum were unverified.
The annual rates scale holdings of a few hours to a year.
The same purchase can count at more than one threshold.
[Repair 0140a7d](https://github.com/R1cK-ChaN/onchain-arb/commit/0140a7d952dda2bfadee4c86ea31bd96724c01c6)

### Second audit · 2026-11-30

Replaying the November 24, 17:00–23:00 UTC responses with both versions produced the same positions.
One displayed holding time changed.
Market 7290731's 7,299 seconds are exactly 2.0275 hours.
Rounding the exact value to the nearest thousandth, with ties to even, corrects 2.027 to 2.028 hours.
Tests now cover two outcomes reaching the threshold in the same second and a missing API settlement recovered from a Polygon log.

The new window covers markets scheduled to end on November 24 at 16:00–22:00 UTC.
Of 800 markets sampled in each window, coverage went from 755 to 753.
The table shows the two windows in that order.

| Threshold (pUSD) | Zero payouts / positions, old → new | Mean net return, old → new | Median net return, old → new | Simple annual rate, old → new |
|---|---|---|---|---|
| 0.95 | 4 / 304 → 7 / 306 | 1.113% → 0.142% | 2.511% → 2.536% | 1,573.521% → 206.903% |
| 0.97 | 1 / 226 → 2 / 227 | 1.132% → 0.696% | 1.508% → 1.508% | 1,878.849% → 1,113.465% |
| 0.99 | 0 / 125 → 0 / 123 | 0.542% → 0.556% | 0.497% → 0.497% | 1,435.252% → 1,401.036% |

At 0.99 the number entering above the threshold went from 113 of 125 to 108 of 123.
The group's net gain went from 67.32124 to 67.89169 pUSD.
[Repair 4feef78](https://github.com/R1cK-ChaN/onchain-arb/commit/4feef78167157a4a75daa450b60b68df65e40451)

### Third audit · 2026-11-30

In the 16:00–22:00 UTC window on November 24, 2026, all 47 exclusions were due to settlement. The original responses are unavailable to check whether outcome IDs coincided after conversion to text or a fee exponent was boolean.
A nonempty list in place of an enabled fee schedule, a null Polygon log result or a matching log without a timestamp would have stopped the old recorder. It saved only successful responses, so its retry delays cannot be checked.
[Repair 938c4c6](https://github.com/R1cK-ChaN/onchain-arb/commit/938c4c615132745f86c27805c96652b1694dd9e4)

### Rerun · 2026-12-01

A separate December 1 recording repeated the two November 24 end-time windows, 16:00–22:00 and 17:00–23:00 UTC, with 800 markets each. Resolution records, CLOB histories and payout logs from Polygon blocks 97847000–98197000 reproduced both sample hashes and tables. In the first window 299 of 306 positions at 0.95 paid out. The 655 positions in a separate November 30 recording of the later window also matched. PublicNode was the only Polygon RPC. The original replies are missing. Gamma's November 30 counts of 9,244 eligible conditions, 114 and 639 markets by fee rate, and 13 dispute flags matched on rereading, but its view as of that date is unavailable. CLOB histories can change. The original token-ID and fee field types, HTTP statuses, retry delays and fee schedules at entry remain unknown. All 503 replies and their request records support offline replay.

[Rerun 40b5d9f](https://github.com/R1cK-ChaN/onchain-arb/commit/40b5d9f72893e3572a1857c7b6572c96fc0b3de0)

## [Lesson 25 · The same event on two venues](../lessons/25-same-event-two-venues/README.md)

The best-ask quote charged fees as if 100 matched units were available.
For Dallas B (Polymarket No and Kalshi Yes), the first read on 2026-11-30 at 09:42:06.134–09:42:07.829 UTC offered ten units at the two best asks.
Pricing fees on those ten corrects $0.967563 to $0.967571 per unit, or $9.675710 in total, using the published prices and sizes.
The old raw books were unavailable for a full replay.

The separate 100-unit comparison walks both books.
In the old window, 09:42:06.134–09:50:53.250 UTC, 22 of 143 priced directions cost less than $1.
New York B and Dallas B each qualified on all 11 accepted reads.
In the new window, 10:08:27.763–10:10:34.581 UTC the same day, nine of 65 did.
New York B qualified on all five reads and Dallas B on four.
Dallas B rose from $0.988606 to $1.0044948 per unit.
Its first best asks covered only seven units at about $0.96784143 each. The second audit replaced this window. Dallas B was above $1 on every 100-unit read in the later sample.
The two Dallas contracts use different weather stations and can both pay zero.

The repair also accepts the fee exponent `1.0`.
A missing schedule skips the pair, and a fill that cannot be priced in whole millionths skips only the affected quote.
[Repair 119e3f2](https://github.com/R1cK-ChaN/onchain-arb/commit/119e3f24b7b4ff05450ae54fd4cca70e03bde42c)

### Second audit · 2026-11-30

The smaller size at the two best asks can exceed the quantity Kalshi accepts at its contract increment (PF-248).
An offline example rounds 5.1234 shares down to 5.12 matched units before checking the order minimum.
This affects only the best-ask quote.
The two earlier recordings were unavailable for replay.

From the November 30 window at 10:08:27.763–10:10:34.581 UTC to the one at 12:00:25.174–12:02:32.414 UTC, the count below $1 per matched unit for a 100-unit purchase went from nine of 65 to five of 65.
New York B accounted for five in each window.
Dallas B went from four to none.
Its unit cost rose from $0.988606 to $1.0044948 between the first and last reads in the earlier window.
In the later one it fell from $1.028594 to $1.02819.
On the new first read its best asks summed to $0.98, but the one available unit was below Polymarket's five-share minimum.
The figure and its captions now give the first-read unit costs for the 100-unit purchase.

For the two Kalshi weather contracts, the expected expiry and the written payout rule gave different holding times.
For the new capture, expected expiry implied a hold of 1d 8h 4m.
A qualifying report the next morning and a prompt, undisputed determination instead implied 1d 0h 4m or 1d 1h 4m.
The capture observed neither payout.
The Boston example also corrects the claim that the NBA had to name a sole champion.
If two other teams share the title on time, either direction pays $1.
A Boston/New York split pays $1.50 in A and $0.50 in B (PF-249).
[Repair 7e964fa](https://github.com/R1cK-ChaN/onchain-arb/commit/7e964fa91f677d6fec339670d0b06812e3aef2cf)

### Third audit · 2026-11-30

Pricing now requires different Polymarket token IDs, a hash and a change timestamp on each book, and matching timestamps.
For November 30, 12:00–12:02 UTC, the seven pairs had different Yes and No asks on the first read and kept the same IDs across all five reads.
This rules out pricing both sides from one token. The raw books were unavailable, so the number of the 65 quotes that passed the hash and time checks is unknown.
The capture also omitted the retry headers needed to check whether a rate limit delayed sampling.
[Repair 22e1333](https://github.com/R1cK-ChaN/onchain-arb/commit/22e1333b860d269faef843f0f8db66a3677d81d0)

### Rerun · 2026-12-01

For the seven November 30 pairs, the purchase time, terms and reference times reproduced all 21 hold estimates and both weather scenarios. Kalshi candles supported 20 prices at 12:01 UTC, with none for Fed or Vance. All three windows lack books. The 12:00–12:02 UTC window's 65 depth quotes, ranges, counts below $1 and two plotted costs cannot be read again. Dallas fills, request times, retries and Polymarket timestamps and hashes remain unverified. Only December 1 rule documents were available. The Dallas resolution lacked a payout vector, though the CLOB marked Yes. Kalshi's two closed weather markets had no result. In a separate December 1 sample at 10:40:32.487–10:42:37.830 UTC, only Fed, Boston and Vance were open on both venues. Of 30 direction quotes, 23 could be priced, all at or above $1. Fed lacked a Kalshi No ask, and the first Vance timestamps differed. All 42 replies from the venues and their request records were saved for offline replay.

[Rerun 0423af4](https://github.com/R1cK-ChaN/onchain-arb/commit/0423af43f58f6c6946c0c80a5c43c926f5cf72e0)

## [Lesson 26 · Flash-loan providers](../lessons/26-flash-loan-providers/README.md)

The old text put both swaps inside every lender's callback.
On the fork of block 26527187, Uniswap sent USDC **before** the callback.
Only the SushiSwap leg ran inside it.
When the trader returned without WETH repayment, the original Uniswap swap reverted.
Aave and Balancer lent WETH and both swaps ran inside their callbacks.
The four-route comparison at the 5 WETH sale keeps its published values.

At the same block a fork test confirmed the previously quoted 2.5 WETH sale.
The two swaps quoted a gain of 0.001884119428790362 WETH.
Aave's premium exceeded it by 0.000321732535898049 WETH, so the trader reverted before the second swap.
The zero-fee Balancer route repaid the loan and kept the quoted gain.
Gas was measured only for the 5 WETH sale.
A separate test set the Vault fee to 1 basis point and saw the collector receive 441,170,392,937,683 wei of WETH.
The observed fee at that block was zero.
[Repair 6d9cfd4](https://github.com/R1cK-ChaN/onchain-arb/commit/6d9cfd46147fe28c2a0df8e3b5a9a967b95cfc17)

### Second audit · 2026-11-30

The opening had implied that lessons 3 and 4 exchanged the same amount of USDC.
Those lessons used different amounts.
The four trials within lesson 26 did use the same reserves and size, taking the 4.411703929376820811 WETH input from lesson 4's fork of block 26499359.
At block 26527187 an unpaid loan rolled back the lender call and the trades made inside it.
In the Aave test the outer contract caught the failed borrower call and continued checking balances.

The four-route measurements stand.
A second fee test set the Vault rate to 1 basis point on the same fork.
On a loan of 1 wei of WETH the fee rounded up to 1 wei, and returning just the principal reverted with `BAL#602`.
The observed rate at that block was zero.
A new test checks the figure against both README tables.
[Repair 6ec3ccf](https://github.com/R1cK-ChaN/onchain-arb/commit/6ec3ccf98123b0017cfe0e2444246825612dbd99)

### Rerun · 2026-12-01

All four funding routes ran again on a local fork of block 26527187. Using the trader's WETH took 135,849 gas. Aave V3 Core took 266,341 gas and charged an extra 0.002205851964688411 WETH. The swap outputs, profits, rounded fees and reverts matched. PublicNode had refused the historical state, and dRPC alone supplied the rerun. The supplied cache held no evidence from the original run. The rerun saved all 135 reply bodies, including the rate limits, with their request records and Forge JSON containing gas, events and call traces. Running the tests from those reads reproduced the report and figure offline. Forge sent no RPC transactions.

[Rerun 5bc6551](https://github.com/R1cK-ChaN/onchain-arb/commit/5bc65512d1aa7e29f87e6acca346df93809c4dd3)

## [Lesson 27 · Paying the builder from profit](../lessons/27-paying-the-builder-from-profit/README.md)

The claim that missing the profit floor left the fee recipient's balance unchanged held only across the contract call.
On the fork of block 26499325, a 75% bid succeeded at a floor of 81,461,393,364,047,130 WETH wei.
In a child of local parent 26499331, Bob's sole mined transaction set the floor to 81,461,393,364,047,131 WETH wei and reverted.
Its direct payment was zero.
The recipient's balance rose by **181,632,000,000,000 wei** from the tip on 181,632 gas at 1 gwei per gas.

The original bid comparison used a zero floor for both searchers.
The exact break-even call also reverted at that floor.
From the same post-sale reserves, an input one wei smaller earned one wei and the direct payment rounded to zero.
[Repair 17fb7d2](https://github.com/R1cK-ChaN/onchain-arb/commit/17fb7d22a4130aca55b7acbc420439d33d22c871)

### Second audit · 2026-11-30

The floor test had checked saved receipt fields.
With the pinned cache available it now mines both cases on separate children of local parent 26499331 and checks each receipt and balance change.
At the exact floor Bob's 75% bid succeeded, used 171,581 gas and paid 244,384,180,092,141,387 wei directly.
The existing tip-only result at the higher floor stands.

The figure now identifies the three zero-floor orderings as sibling blocks.
At a fixed order, raising Bob's bid from 0% to 75% with Bob first transfers part of the same gross profit to the fee recipient.
When Alice goes first, her swaps change the reserves and Bob faces a loss.
The cache now retries a missing block header on the next online read.
These changes added a receipt measurement and checks without revising the published profit split.
[Repair be22481](https://github.com/R1cK-ChaN/onchain-arb/commit/be2248108b3ec6b33f18c8b26dd2d64969a17ea2)

### Third audit · 2026-11-30

The fork cache now checks the RPC reply ID and the requested block height and hash. Retries honor a delay in seconds or an HTTP date.
Both saved headers for block 26499325 matched the pin. Replaying the cached reads reproduced the three bid rows and both floor outcomes.
The cache recorded successful results without the reply IDs or rate-limit headers.
[Repair 2e4fe44](https://github.com/R1cK-ChaN/onchain-arb/commit/2e4fe44794c4d14da20513e4fbb62cfecd4294bd)

### Fourth audit · 2026-12-01

The local run already matched the measured child transactions to their receipts by hash. It now checks the six setup transactions the same way. Their receipts were not saved, so “the published outputs cannot show whether a setup receipt belonged to another transaction.”

A rerun on 2026-12-01 at block 26499325, from an empty cache, saved the send hash, raw receipt and local block of all 14 transactions, the six setup transactions included. Each receipt matched its send. All three bid rows and both floor outcomes were reproduced, and the saved files replay offline.
[Repair 36a380a](https://github.com/R1cK-ChaN/onchain-arb/commit/36a380a9c4e242e12e3f5a2f7bdf19f02507f047)
[Rerun 491c86c](https://github.com/R1cK-ChaN/onchain-arb/commit/491c86c2faabf77a8b2902738a176b959e074e54)

## [Lesson 28 · Gas used by a round trip](../lessons/28-gas-of-a-round-trip/README.md)

The benchmark now cites the entry that lists both pool addresses.
An added test checks the sign when a change **increases** gas use.
The repair changed the citation and test coverage only.
The published receipt measurements stand. [PF-103](protocol-facts.md#pf-103) ·
[Repair 99caf02](https://github.com/R1cK-ChaN/onchain-arb/commit/99caf0248c7053cd5e8c8fc0dec0ef04858cf0ca)

### Second audit · 2026-11-30

On the fork of block 26,499,325, the gas costs at the measured base fee were 0.000013906266528946 WETH for the baseline and 0.000012982660766306 WETH for assembly.
A gross gain equal to the gas cost breaks even after gas.
The chart compares receipt gas with the preceding version at each step.
The receipt measurements stand.

The lesson also corrects the call sequence.
Each pool received its input before the runner called `swap` with empty callback data.
Tests cover all five runners reverting when the WETH returned equals the input, before gas.
For all three runners that accept a quote, they check both pools at the output-reserve limit and one unit past the 112-bit input-reserve limit.
[Repair 42b3037](https://github.com/R1cK-ChaN/onchain-arb/commit/42b3037e64dd3a091c08315d855e90a4220e1346)

### Third audit · 2026-11-30

The fork reader was repaired for an incorrect JSON-RPC reply ID and an HTTP date in `Retry-After`.
At block 26,499,325 the cache kept successful read results but omitted the reply IDs and HTTP headers.
It cannot show whether either case occurred. The published gas measurements came from the local receipts.
[Repair f9bfaac](https://github.com/R1cK-ChaN/onchain-arb/commit/f9bfaac8da0186e1d86b2e813d6011430601c4d3)

### Fourth audit · 2026-12-01

The driver now checks the transaction hash when it confirms a local receipt and again when it reads the baseline receipt to break down gas use. All five trials at local height 26,499,340 used the same gas price. Without the local transaction hashes and raw receipts, “we cannot check which receipt supplied each published gas total.”

A rerun on 2026-12-01 repeated all five trials at local height 26,499,340 and saved the send hash, raw receipt and local block header of all 19 transactions. Each receipt matched its send. The five gas totals and every row of the baseline breakdown were reproduced, and the saved file replays offline.
[Repair 4665ec6](https://github.com/R1cK-ChaN/onchain-arb/commit/4665ec69d0063bd2551a732216ad2e1dad8c54d7)
[Rerun 9892234](https://github.com/R1cK-ChaN/onchain-arb/commit/98922340b6211be0ff6dd5feb0be747a3380837e)

## [Lesson 29 · Curve StableSwap against Uniswap V2](../lessons/29-stableswap-against-v2/README.md)

The old model charged a token loss when a leg rounded down to zero output.
The fork reverted the whole trade.
At block 16805001 the V2-first route reverted for 0.000001 USDC in, preserving the input before gas.
At 0.000002 USDC it completed and returned 0.000001 USDC.
An offline check also covers the tiny revert at the original block.

| Measurement | Block 16805000 | Block 16805001 |
|---|---:|---:|
| Curve marginal premium over V2, before fees (basis points) | 32.00964 | 31.06521 |
| Best Curve-first gain before gas (USDC, includes abstaining) | 0.034278 | 0 |
| Curve first at 750.841279 USDC in, gross / net USDC | +0.034278 / −15.562594 | −0.036409 / −15.844937 |
| V2 first at the same input, gross / net USDC | −4.749684 / −19.800815 | −4.679440 / −19.934821 |

The old gross gain stands at 16805000.
At 16805001, twelve seconds later, the spread had fallen below the 31.09338 basis points needed to cover both fees.
Neither direction offered a positive gross gain there.
Abstaining gave the best net result at both blocks.
The fork measured gas at the old winning size in both orders.
[Repair dc369dc](https://github.com/R1cK-ChaN/onchain-arb/commit/dc369dc3ad814f9aa7c089c1ba6bc6a2cc7c6519)

### Second audit · 2026-11-30

The report can now replay either pinned block from its own cache.
At 16805000, 750.841279 USDC in on the Curve-first route attained the published maximum of 0.034278 USDC before gas.
The same block's gas cost lower bound was 1.358894 USDC (PF-121).
The fork measurement of full route gas belongs to 16805001.
The resulting choice to abstain at both blocks stands.

All round trips went from USDC to DAI and back to USDC.
The quotes involving USDT were for individual swaps.
The figure now identifies the rate that falls as size increases, DAI per USDC.
Offline checks cover the V2-first revert at one micro-USDC and payout at two micro-USDC on both blocks, plus charged gas, cost and net result in both directions at 16805001.
[Repair a561c52](https://github.com/R1cK-ChaN/onchain-arb/commit/a561c521de1b872ef5834ea8fb6ccb55a4d90768)

### Third audit · 2026-11-30

The saved balances and reserves at blocks 16805000 and 16805001 reproduced the reported route results.
A retry changes when a pinned read finishes. The saved results lack the HTTP headers and JSON-RPC reply IDs needed to check what the endpoint returned during those runs.
[Repair f2c3e6a](https://github.com/R1cK-ChaN/onchain-arb/commit/f2c3e6a873684fe79f2124b6747417b849edfa52)

### Rerun · 2026-12-01

At blocks 16805000 and 16805001 all 18 quotes per block matched the chain in raw units. On a local fork of 16805001, the Curve-first and V2-first routes returned 750.804870 and 746.161839 USDC, respectively. They used 192,824 and 186,077 gas after refunds. Only dRPC supplied the archive reads, and both routes ran locally. The original request and retry history is unknown. The rerun saved the response bodies, attempt records and Forge JSON with events, gas and traces. Repeating the tests from those reads and replaying the four reports and the figure gave the same results.

[Rerun 308293d](https://github.com/R1cK-ChaN/onchain-arb/commit/308293dba06f0c273ac8e5712ea3ff02fa5c5b34)

## [Lesson 30 · A census of executed atomic arbitrage on Base](../lessons/30-arbitrage-census-on-base/README.md)

### First audit · 2026-11-30

The receipt check now works backward from the last transaction in the block header to find the last receipt with logs.
The V4 rule ignores unrelated ERC-721 transfers. The sandwich screen uses net V2 pool flows to determine swap direction, and the timing check requires millisecond timestamps after Denim.

Base blocks 64,234,373–64,234,672 had four matches in one minute. Fees consumed 97.87% of the only WETH loop's gross gain.
The new minute at 64,255,484–64,255,783 had 12 matches. Eight gained WETH and four gained USDC.
Fees consumed 53.42% of the eight loops' combined WETH gain. The median share per loop was 86.16%.
The earlier Base minute was never rescanned, so the change in counts cannot be attributed to the repair.
The Ethereum comparison uses archived rows from a window that was never rescanned with the corrected receipt check.
[Repair 4b6ecba](https://github.com/R1cK-ChaN/onchain-arb/commit/4b6ecbac0d82cd0d52944697fe03fbdeb2321d54)

### Second audit · 2026-11-30

Rereading every receipt in the same Base blocks, 64,255,484–64,255,783, reproduced 12 matches among 193 candidates. The earlier report put seven matches in the second half of their block. Six had more transactions before them than after them, and five had fewer. The match at position 34 of 67 in block 64,255,543 had 33 on each side.

An unverified pool was the first reason for rejecting 105 candidates. Checking every recognized non-V4 swap emitter found an unverified emitter in 122 candidates, including 16 first rejected for an unresolved V4 route and one for an unsupported swap. In three of the 46 unresolved V4 receipts, the only log with a V4 signature came from an address other than the official manager.

The backward receipt check now verifies each receipt's identity and checks its bloom against the presence of logs. The fee calculation selects the operator fee rule by block time and checks whether each ordinary receipt has the `daFootprintGasScalar` field when the schedule calls for it. The eight WETH loops still spent 53.42% of their combined gain on fees. Base and the archived Ethereum scan used different rules for the direction of a V2 trade between two loops. Neither found a losing opening loop, so this difference affected neither count.
[Repair 68a6057](https://github.com/R1cK-ChaN/onchain-arb/commit/68a6057a5e4ad98930c291ec1107ecc0197ec4ac)

### Third audit · 2026-11-30

The published Base tables contain only matches. Checking for a missing final log requires the bulk and individual receipts.
Checking whether an unrelated NFT transfer caused a V4 rejection requires the rejected receipt's logs.
The README identifies the comparison with lesson 21 as 12 archived matches in Ethereum blocks 26,527,425–26,527,474 over ten minutes.
[Repair 863b05b](https://github.com/R1cK-ChaN/onchain-arb/commit/863b05b39b0778a5d20c407cad0591072e68de69)

### Rerun · 2026-12-01

Rescanning Base blocks 64,234,373–64,234,672 found four matches. The WETH loop spent 97.87% of its gain on fees. In 64,255,484–64,255,783 the eight WETH loops again spent 53.42% of their combined gain. On Ethereum the archived detector found the same 12 transactions in 26,527,425–26,527,474. `mainnet.base.org` supplied Base. PublicNode supplied Ethereum receipts and MEV Blocker supplied token reads after dRPC rate-limited them. Bulk and individual receipts came from the same provider on each chain. Neither receipt trie was rebuilt, and the original bulk replies for the earlier Base minute are missing. The saved 1,498 reply bodies, request histories and archived detector reproduced the reports and both figures offline.

[Rerun 7ca1456](https://github.com/R1cK-ChaN/onchain-arb/commit/7ca1456208ffe9f87456998fad77ec58eb9e7a09)

## [Lesson 31 · WETH/USDC gaps across three chains](../lessons/31-gaps-across-chains/README.md)

### First audit · 2026-11-30

At a tick boundary, a swap can cross an empty range before reaching liquidity. The marginal comparison now probes the first liquid price in each direction.
The program takes the base fee from the selected block header and applies Base's timestamp and fee rules for the upgrade in force.

On November 30, 05:00–11:00 UTC, the smallest modeled loss after gas for 0.1 WETH per leg had been 0.128951 USDC at 73 targets.
The audit used a different hour, 11:15–12:15 UTC, with 31 targets. Its smallest loss was 0.141610 USDC.
Both probes matched the stored price in all 93 pool states in that hour. The six-hour sample was later restored.
[Repair 22abc36](https://github.com/R1cK-ChaN/onchain-arb/commit/22abc36c10570e88f87be83eba5219fd7a718bc3)

### Second audit · 2026-11-30

The audit replayed the restored November 30 window, 05:00–11:00 UTC, from cached quotes. All 219 pool states at the 73 targets had liquidity at the starting tick. Both directional probes returned the stored price in every state. The repair lets a probe starting at an empty tick continue to the first liquid range. No pair covered both swap fees at any target. At 0.1 WETH per leg the smallest loss after modeled gas was still 0.128951 USDC.

The largest timestamp difference was one second between blocks selected for the same target. A table beside the figure now gives the marginal returns for every target. Reruns reuse the finalized head saved for each chain and end time. The reader validates each Multicall3 batch before caching it and fetches a fresh reply online if a cached one fails validation.
[Repair f3ca1d7](https://github.com/R1cK-ChaN/onchain-arb/commit/f3ca1d7abbb9ada3e8baaa631be4959809b9b722)

### Third audit · 2026-11-30

The published files and the cache omit RPC reply IDs and HTTP headers. They cannot show whether the November 30 run saw a mismatched ID or an HTTP date in `Retry-After`.
A retry changes the wait between requests. Each pool read still uses the selected block hash. No published value changed.
[Repair 1146189](https://github.com/R1cK-ChaN/onchain-arb/commit/114618997250754fb92a2453d83e7c95e24fc6eb)

### Restored sample · 2026-11-30

The November 30 interim run at 11:15–12:15 UTC had 31 targets two minutes apart. None of the three chain pairs cleared both swap fees.
The smallest loss after modeled gas for 0.1 WETH per leg was 0.141610 USDC.
Replaying the original 05:00–11:00 UTC window gave 73 targets five minutes apart. Again no pair cleared fees, and the smallest loss was 0.128951 USDC.
The widest raw gap was 4.953 bp in the hour and 5.649 bp in the six hours.
[Repair 71f007e](https://github.com/R1cK-ChaN/onchain-arb/commit/71f007e361a21b265b50f09ca895469ddf710f04)

### Rerun · 2026-12-01

The rerun read Ethereum, Base and Arbitrum every five minutes across the November 30 window, 05:00–11:00 UTC. It reproduced all 219 plotted returns. At 10:50 UTC Ethereum priced WETH 5.649 bp above Arbitrum. Trading 0.1 WETH per leg still gave a modeled loss of 0.128951 USDC after gas. The rerun used one provider per chain. It saved all 980 reply bodies and attempt records, including Ethereum dRPC's rate limits and timeout. Offline replay reproduced the samples, report and both figures. The earlier cache cannot establish the original response IDs or HTTP statuses.

[Rerun 904e6c6](https://github.com/R1cK-ChaN/onchain-arb/commit/904e6c67d72982f6c489dedd46f879d87bd16e6a)

## [Lesson 32 · Resting orders on Polymarket](../lessons/32-resting-orders-on-polymarket/README.md)

### First audit · 2026-11-30

Simulated orders expire at the earliest of the next poll's first request attempt, one polling interval or the market's scheduled end. The start of the successful attempt determines when a later midpoint can be used.
Replay rejects a book older than an update already seen for that market.

On November 30, the 11:32–12:02 UTC recording had 26 inferred fills.
Replay reproduced its three-minute mean of −0.16400¢ per share. A different recording at 12:37–13:07 UTC gave 16 fills, 15 with later midpoints.
Mean value per share for the 30-, 60- and 180-second targets changed from −0.11154¢, −0.07800¢ and −0.16400¢ to −0.16000¢, −0.23000¢ and −0.44000¢.
The second audit returned to the earlier recording. The later figures are retained here as reported because that recording was unavailable.
The first audit reported no retries or backwards book times in that later window.
The earlier recording lacked its full market listing and the minimum size for each poll.
[Repair c3f298b](https://github.com/R1cK-ChaN/onchain-arb/commit/c3f298ba1703d28b3d3af811717536cee79ea71c)

### Second audit · 2026-11-30

The later November 30 report counted 485 YES trade messages in the file. Its recording and Gamma candidate list were missing, so the audit could not check how many messages fell inside the window, how markets were selected, or which fills and marks produced its means. The lesson now reports the earlier recording. Both samples covered 36 markets in 61 polls.

| November 30 window (UTC) | Inferred fills | Fills marked at the 30 / 60 / 180 s targets | Mean value per YES share at those targets |
|---|---:|---|---|
| 12:37:05.219–13:07:05.463 (previous report) | 16 | 15 / 15 / 15 | −0.16000¢ / −0.23000¢ / −0.44000¢ |
| 11:32:46.143–12:02:46.516 (replayed) | 26 | 26 / 25 / 25 | −0.11154¢ / −0.07800¢ / −0.16400¢ |

All 211 messages in the replayed file fell inside the window on both clocks. Local receipt times were 205–664 ms later than venue timestamps, including an unknown offset between the clocks. For the 180 s target, books arrived 181.460–209.424 s after the trade timestamp. Moving only the trade timestamps 266 ms earlier reduced inferred fills from 26 to 25. The positive mean for bid–ask widths over 1¢ came from one fill in this window.

One-sided, locked and crossed books now advance the latest known update time for their market even though they cannot supply orders or marks. Replaying the earlier file before and after this fix gave identical per-fill reports. The stream tests use a handmade frame. The disconnect test ends before the first saved poll.
[Repair dbb8bc6](https://github.com/R1cK-ChaN/onchain-arb/commit/dbb8bc6450abdc2d669c173ac73ae53933633852)

### Third audit · 2026-11-30

Selection now skips markets that repeat a market ID, condition ID or YES token. Recording and replay skip books without a nonblank string hash.
All 2,196 books and 36 selected markets passed those checks in the November 30 11:32–12:02 UTC recording. The per-fill report matched byte for byte.
For 12:37–13:07 UTC only the 36 distinct market IDs could be verified from the table. Neither complete Gamma listing was available to rerun selection with the duplicate checks.
[Repair 4ea19b7](https://github.com/R1cK-ChaN/onchain-arb/commit/4ea19b7eb169947317d8cbaca377a617b6d4e648)

### Rerun · 2026-12-01

The November 30 11:32 UTC recording reproduced 26 inferred fills. Gamma confirmed the market IDs and scheduled ends, with one question reworded. All 211 recorded trades matched Polymarket settlements by hash, market, side and size. For 65 of 211, the market stream and settlement feed gave different prices. The model uses the stream price. Both feeds came from Polymarket. No chain receipts were checked. Neither window kept the candidate list, raw replies or stream frames. The old polls and local receipt times cannot be fetched again. The missing 12:37 recording leaves 485 settlements unmatched to messages and the reported 16 fills, 15 three-minute marks and −0.44000¢ mean unverified. A separate December 1 capture at 10:39:12.403–11:09:12.812 UTC gave 38 fills in 4,210 hypothetical orders. HTTP replies, request records and WebSocket frames reproduced it offline. Only the upgrade status and handshake verification header were kept.

[Rerun 891eae9](https://github.com/R1cK-ChaN/onchain-arb/commit/891eae988aa832572cf35d07618f84a21af3ca49)

## [Lesson 33 · Just-in-time liquidity on Uniswap V3](../lessons/33-jit-liquidity/README.md)

### First audit · 2026-11-30

The screen follows each position from zero liquidity back to zero, including partial burns. It also charges a separate transaction that updates accrued fees.
If removing the mint changes the amount filled, later swaps replayed from their observed prices are excluded from counts of better, worse and equal execution.

In the original 2,048 blocks, 20,000,000–20,002,047, a rerun still found 102 completed positions.
Of the 96 with individual costs, 62 had a negative remainder after charging the full transactions. For 48 of those 62, an LP transaction also swapped in the same pool.
The remainder therefore measures the position under that cost convention. The provider's total profit across trades is unknown.
The interim 200 blocks, 20,002,048–20,002,247, had one qualifying position. It supplied 55.3042% of the active liquidity during the fill and ended at −0.040998961 WETH after both full transactions.
The original sample was later restored.
[Repair eb38b38](https://github.com/R1cK-ChaN/onchain-arb/commit/eb38b382acbb4e7899f20781863de42a8d4022f5)

### Restored sample · 2026-11-30

The 200-block sample at 20,002,048–20,002,247 had one position with a remainder of −0.040998961 WETH.
The repaired scan returned to the original 2,048 blocks at 20,000,000–20,002,047.
In the five busiest pools, 102 positions enclosed 123 distinct external swaps. Of those positions, 101 supplied active liquidity during a verified fill.
After charging full transaction costs, 62 of the 96 individual remainders were negative. The other six positions shared receipts in pairs.
The repaired scan excluded a candidate that ran across a closure and reopening. It found no extra fee-update transaction to charge in this window. Every measurable remainder matched the saved report. Together the individual and paired remainders came to −1.736735077487788128 WETH.
[Repair eadd536](https://github.com/R1cK-ChaN/onchain-arb/commit/eadd5367480c005ffbbca2bcd1e407e14f471bff)

### Second audit · 2026-11-30

The offline replay covered the same Ethereum blocks, 20,000,000–20,002,047. The scanner checked the pool logs against a receipt for every transaction in all 97 candidate blocks, so a missing swap in a candidate block could be detected. All 102 positions closed in a single burn. None had a separate fee-update transaction. The receipts and every measurable remainder matched the saved report.

For a single deposit withdrawn in parts, the scanner uses the remaining liquidity to measure the deposit's share of later swaps. Removing the deposit would leave the partial burn unfunded, so those swaps have only an observed share. To attribute collected fees, the scanner needs evidence that nothing was owed at opening. Collections must cover the principal credited by all burns in both tokens before any excess counts as fees.
[Repair 0b9ad9d](https://github.com/R1cK-ChaN/onchain-arb/commit/0b9ad9dc142de1c835e20e03df048344b2c80352)

### Third audit · 2026-12-01

The scanner now compares two providers’ event lists before ranking pools or selecting candidate blocks. It checks each contender against the factory even at zero fee. In candidate blocks it checks the end of the log sequence by transaction hash, reconciles receipt logs and gas with the header, and matches trace roots to receipts. New state reads use block hashes. The reader validates RPC and Multicall3 replies before caching them and retries temporary failures.

For blocks 20,000,000–20,002,047 the saved inputs reproduced the report, ledger and figure. The original 42 range replies came from one provider, so the README calls the sample “the five Uniswap V3 pools with the most recorded swaps”. It adds, “A missing event elsewhere could have kept a block out of the sample.” The original recording lacks separate receipts for the final log check. Its pool and balance reads used block heights. “Their returned values can be replayed, but their block hashes cannot be independently recovered from those values.” The cache also lacks reply IDs, HTTP headers and retry history.

A rerun on 2026-12-01 started from an empty cache and scanned blocks 20,000,000–20,002,047 again. dRPC and MEV Blocker returned the same events on all 42 log pages, so the sample of pools and candidate blocks no longer rests on one provider. Receipts read by transaction hash confirmed the end of the log sequence in all 97 candidate blocks, and state and balance reads used block hashes. The rerun reproduced the 102 positions, the 124 comparisons and the combined remainder of −1.736735077487788128 WETH. Its report differs from the saved one only in the finalized block seen at scan time, and the ledger and figure were regenerated byte for byte. All 1,556 replies are saved with their request records and replay offline. Pool state, balances and traces still come from dRPC alone.
[Repair d76e5fd](https://github.com/R1cK-ChaN/onchain-arb/commit/d76e5fd08c3b09e4ff7349e38040c33cf154238b)
[Rerun 0fc0054](https://github.com/R1cK-ChaN/onchain-arb/commit/0fc00543780718a39b6a2bdc805317f82b633ae5)

## [Lesson 34 · Liquidation bonuses and payments to fee recipients](../lessons/34-liquidations/README.md)

### First audit · 2026-11-30

The lesson withdrew its claim that a share of the collateral discount went to fee recipients. The traces establish who paid and how much. They do not show how much of the payment the discount financed.
At block 20460189 the direct payment alone exceeded the marked bonus by $19.88423419.
The event scan now checks lists from two providers. A missing call trace leaves the direct payment unknown. If only the balance check is missing, traced payments can still be reported.

On blocks 20460000–20460199, the original 200-block window had 52 liquidations. Tips and direct ETH payments equaled 65.95% of the oracle-marked bonus.
The audit used the final 50 blocks, 20460150–20460199. The 31 liquidations there gave a ratio of 67.1%.
The full sample was later restored.
[Repair 367d493](https://github.com/R1cK-ChaN/onchain-arb/commit/367d493b78fbf159a124b34195dac4b5924f907c)

### Restored sample · 2026-11-30

The interim 50 blocks, 20460150–20460199, had 31 liquidations in 29 transactions. Tips plus direct payments equaled 67.1% of the marked bonus.
Across the restored 200 blocks, 20460000–20460199, both providers found 52 liquidations in 46 transactions.
Tips and direct ETH payments came to $27,462.16, or 65.95% of the $41,640.23 marked bonus.
The window was selected for liquidation activity. It cannot establish a typical payment share.
[Repair 308dabc](https://github.com/R1cK-ChaN/onchain-arb/commit/308dabcd1eea460231cf4853c769f76322d00efb)

### Second audit · 2026-11-30

In the same blocks, 20460000–20460199, 36 transactions had no explicit flash-loan event. The Uniswap V3 callback selector found a Core liquidation inside a swap callback in 27 of them. Adding the PancakeSwap V3 selector raised the count to at least 29. Of those, 26 matched only Uniswap V3, 2 only PancakeSwap V3 and 1 both. The two additional transactions were at index 61 in block 20460189 and index 4 in block 20460190.

All 46 receipts contained a log matching a `Swap` event. Any contract can emit that log, so confirming a swap takes evidence such as a pool call in the trace. At block 20460155 the USDC transfer after the Morpho repayment identified the destination. Its owner is unknown.

The scanner now matches the transaction hash to the receipt and block slot, and checks the receipt's liquidation logs against the event scan. A null `stateDiff` leaves the balance check open while preserving traced payments and callback status. All 46 balance checks in this window agreed with the traces. Tips and direct payments still totaled $27,462.16, or 65.95% of the oracle-marked bonus.
[Repair dd3f36c](https://github.com/R1cK-ChaN/onchain-arb/commit/dd3f36cb4a7b34e655e3a884e11db9069ce05101)

### Third audit · 2026-12-01

Each online scan now refreshes both providers’ chain IDs, finalized heads and boundary headers. Historical state reads use block hashes. In each block where the scan finds a liquidation, the scanner obtains every dRPC receipt and compares the selected MEV Blocker receipts’ ordered logs with dRPC before counting transfers or swaps. It checks gas at each transaction and against the block total, and validates RPC and Multicall3 replies before caching them. “A block missed by both scans receives no receipt inventory.”

The original recording reproduced the report for blocks 20460000–20460199. Its 1,154 receipt logs passed the identity, order and removal checks, and gas charges for all 46 selected transactions agreed with the senders’ balance changes after accounting for traced ETH transfers. “The saved results lack the original reply IDs, HTTP headers and a second endpoint's receipt inventory.” The new `--offline` check stops at the first missing independent receipt in that recording. An online run with the new checks on 2026-12-01 read the window again in 427 requests, with state by block hash and dRPC's receipts for all 27 blocks that contain a liquidation; every check passed and the rebuilt report is byte for byte the original.
[Repair 976521e](https://github.com/R1cK-ChaN/onchain-arb/commit/976521e23b2c566f8e0ff3f2339baab4d873e637)

## [Lesson 35 · How fast does a gap close?](../lessons/35-how-fast-a-gap-closes/README.md)

### First audit · 2026-11-30

The replay checks the watched logs and each closing receipt against a second provider. A zero reserve stops the comparison.
The block-end counts come from this lesson's own pool reserves. Lesson 2 used a different window.

For blocks 16,805,000–16,805,499 the replay reproduced ten gaps, six visible at a block end. One closing transaction completed a two-pool round trip that gained 0.577908719408422105 WETH before gas.
Four gaps closed in their opening block. In the next 500 blocks, 16,805,500–16,805,999, eight gaps opened and five closed in the opening block.
Only three were visible at a block end. All eight closing transactions traded on just one watched pool of their pair, leaving the sender's profit unknown.
[Repair e136fcd](https://github.com/R1cK-ChaN/onchain-arb/commit/e136fcd14eac38f9c260afb88798086070c8795b)

### Second audit · 2026-11-30

For the same Ethereum blocks, 16,805,500–16,805,999, the lesson corrected the finalized height that MEV Blocker reported at log collection from 26,528,272 to 26,528,720. The replay reused 569 `Sync` and 561 `Swap` logs already checked against dRPC. It fetched the eight closing receipts again from both providers. All 66 log records agreed, including the flags that mark a log as removed. Five of the eight gaps still closed in the block where they opened.

A receipt is now rejected if either provider marks any log as removed. A run with a checked cache and matching boundary hashes can reuse the evidence without contacting dRPC. An empty cache triggers the full comparison. For a gap already open in the parent block, the opening position, reserves, input and gain are recorded as `null`. In the preceding window, the two swaps in transaction 115 of block 16,805,340 balanced in USDT and left the reported gross gain of 0.577908719408422105 WETH.
[Repair 2ac056f](https://github.com/R1cK-ChaN/onchain-arb/commit/2ac056f0535209b4347a8d36f481c9cc24b57d0e)

### Third audit · 2026-12-01

The replay checks the cached boundary headers and token order. It pairs a reserve write with the adjacent swap from the same pool and transaction only after checking both indexed addresses, the output and net input, and the amounts against the reserve changes. Opening quotes now respect both pools’ reserve capacity. The reader also checks receipt blooms, Multicall3 offsets and RPC reply IDs, and handles rate-limit retries.

Replaying blocks 16,805,000–16,805,499 and 16,805,500–16,805,999 reproduced both full reports. The snapshots agreed on the shared boundary header and all six pools’ reserves. All 18 opening quotes fit both pools, and all 18 saved receipts passed the bloom check. “Checking the original Multicall3 offsets, a past online header comparison, the second provider's blooms or the RPC IDs, errors and retry delays would require the original responses and retry records.”

A rerun on 2026-12-01 collected blocks 16,805,000–16,805,499 and 16,805,500–16,805,999 again, each from an empty cache. Each window took 25 requests, and two that timed out succeeded on retry. The raw replies are saved with their request records, so the offline replay now checks the Multicall3 offsets, the reply IDs, both providers' log pages and all 18 receipts with each provider's bloom. Both reports were reproduced. They differ from the earlier cache only in the finalized header seen at collection time. An omission shared by both providers would still escape the comparison.
[Repair 7065799](https://github.com/R1cK-ChaN/onchain-arb/commit/7065799a7edb2060159d22d63938b226a77e06fe)
[Rerun 8cc8b2b](https://github.com/R1cK-ChaN/onchain-arb/commit/8cc8b2bf1929d16af2a6e086244531ea9e9b5072)

## [Protocol facts](protocol-facts.md)

The separate facts audit corrected the following entries on 2026-11-30.
The entries link to the contracts, documentation and observations behind each change.

- **PF-7 and PF-23.** The old balance-minus-reserve description missed output already sent on the same side of a V2 pair. The corrected input calculation accounts for that output on each side. The zero-output and zero-input errors each require zero on **both** sides. [PF-7](protocol-facts.md#pf-7) · [PF-23](protocol-facts.md#pf-23)
- **PF-15.** The claim that complementary YES and NO books always showed equal depth was too broad. In the 50-market window on 2026-11-26, 12:28:44–12:38:43 UTC, best prices were complementary in all 12,227 comparable pairs. Sizes matched at every mirrored price in 12,218. Each of the other nine differed at one price. [PF-15](protocol-facts.md#pf-15)
- **PF-16.** The earlier fee unit was pUSD. The cited fee documentation gives USDC. The minimum is 0.00001 USDC. Rounding down above that minimum is a modeling choice in lessons 7 and 8, unverified against a settled trade. [PF-16](protocol-facts.md#pf-16)
- **PF-24.** The old text could be read as an on-chain orientation check of all 6,778 pools at block 26503367. The search read token order from 4,843 SushiSwap pools and inferred it for 1,935 Uniswap pools. The fork checked the quotes on the 41 saved routes. The repair cites both factories. [PF-24](protocol-facts.md#pf-24)

Two earlier lesson repairs had already corrected the shared references for fee burn and conversion.
Lesson 5 added blob fees paid by the sender to PF-6.
Lesson 8 limited the full one-for-one output in PF-17 to cases with zero conversion deduction.
[PF-6](protocol-facts.md#pf-6) · [PF-17](protocol-facts.md#pf-17) · [Facts repair 36d31b2](https://github.com/R1cK-ChaN/onchain-arb/commit/36d31b22ac869c03a10b7e3e1f68352c54c307d6)
