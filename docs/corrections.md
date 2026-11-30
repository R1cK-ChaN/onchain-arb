# Corrections to the lessons

Each lesson received an independent review after publication.
Its repair commit records the findings and shows the changes to the README.
Some repairs replayed the original reserves or recorded prices.
Others tested a boundary on a local fork, added an offline case, or measured a different block or time window.
Each section links to the lesson and its repair.
[中文版](corrections.zh.md)

Several errors recurred.
A continuous formula could spend extra wei for the same whole-unit output or miss a gain entirely.
A candle assigned to a block could close after the time being priced.
A best ask could cover a few shares while the calculation priced a much larger order.
Some conclusions also reached beyond the evidence, such as inferring why a transfer failed from a revert, or how a trader funded a swap from its events.
Where the repair measured a fresh sample, the figures below identify both samples and say which old results were actually recalculated.

## [Lesson 01 · The price gap between two pools](../lessons/01-two-pool-gap/README.md)

The lesson withdrew its claim that fees keep quoted prices within about 60 bps of each other.
About 60.27 bps is the minimum gap needed to cover both fees before price impact.
Prices can move farther apart.
The old formula for the “best” trade ignored rounding at each swap.
It could spend more for the same output or miss a profitable input.
The repair checks integer inputs against an upper bound on profit.

For a 1,000.00 USDC round trip, block 26499213 had a gap of 3.22 bps and returned 985.260005 USDC.
The new observation at block 26527491 had a gap of 0.33 bps and returned 984.868394 USDC.
Both examples lost money before gas.
The gas estimate now uses the pinned block’s base fee and an assumed gas amount.
[Repair 9d66dbc](https://github.com/R1cK-ChaN/onchain-arb/commit/9d66dbcbae219f9a0efe7b9664433478e91b3e31)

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
The sums of the peaks were 0.62 and 9.411879 USDC before gas.

The old report described three same-sender pairs as adjacent.
The new window shows why the transaction indices matter.
At 26519687 one transaction intervened, while at 26521185 the two were adjacent.
Each closing transaction changed one tracked pool.
Receipts show the included order but cannot identify a target price, who could have obtained a slot or what generally keeps these prices close.
[Repair 45f2d31](https://github.com/R1cK-ChaN/onchain-arb/commit/45f2d31c243fac44b7cb219b780dda3cf4d7be40)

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
The columns below describe different samples.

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

The new totals stayed positive at all five times.
The old claim that twelve seconds determined the sign has no corrected old-window estimate.
The comparison measures the pool’s swaps against one exchange price.
The earlier claims about passive providers’ earnings, informed large traders and differences larger than chance were withdrawn.
The analysis did not account for LP dilution, identify traders or model correlations between their swaps.
[Repair 64177ee](https://github.com/R1cK-ChaN/onchain-arb/commit/64177eec6e69a4ff101790170e8fb64659b5fdbd)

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
The single new mismatch was away from the best price.
The old raw books were unavailable for repricing.
Polls establish the displayed quotes and size.
They cannot establish that both legs would fill or that a taker could never reach a quote between polls.
[Repair e8886f9](https://github.com/R1cK-ChaN/onchain-arb/commit/e8886f9d00d8be887c37dd4f610fe9efe8feae5c)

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
The best after-fee quote was −0.92497 pUSD for 35 sets.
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
The new block gave 2.439751 and 2.438268 WETH respectively.
These are reserve quotes at tested sizes.
The reserve timestamp records the last write, which can repeat the same balances.
It cannot date the formation of a gap or explain why traders left it.
At the old block none of 186 positive quotes with a write in the preceding day cleared the estimate.
At the new block 2 of 182 did.
[Repair 2a3802d](https://github.com/R1cK-ChaN/onchain-arb/commit/2a3802d24f77370b6da34c3ef213b8a52e69994a)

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
Together the completed trades lost 0.000659645878371539 WETH before gas.
Only 0.000024305711679607 WETH exceeded that block's allowance.
The fork reads its starting state from a public RPC.
FLOKI's failed balance read was previously shown as 0% and is now marked unavailable.
After a retry the log retains the final full-size error and the small buy's success flag.
It cannot show that a token refused every recipient or every size.
Tests now reject an empty candidate list and distinguish break-even from loss.
[Repair 6f52737](https://github.com/R1cK-ChaN/onchain-arb/commit/6f52737e1c4250e59580b9eeb428d62b87dc28e4)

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
The new sample quoted 471.52 USDC on the same basis.
The largest quote ranked 428 of 3,064 by zero-size rate at the old block and 422 of 3,109 at the new one.
The candidates’ median rate rank was 1,758 in the old sample.
The two middle ranks in the new sample were 727 and 806.
None of the new 20 walks gained at its saved input.
Of these, 16 reverted and 4 lost WETH.
The search gives lower bounds on profitable route counts.
A high rate alone cannot identify shallow liquidity, and a shared token does not establish a common cause for failed trades.
The repair also distinguishes missing reserve reads from empty pools.
[Repair 6970d94](https://github.com/R1cK-ChaN/onchain-arb/commit/6970d94b08f3dcb012f4b64d470ddf6932252e56)

## [Lesson 12 · LVR by the book](../lessons/12-lvr-by-the-book/README.md)

The old opening price used the close of the Binance candle that began at the block timestamp, which could include later trades.
Across the same 9,000 blocks, 26490414–26499413, using the last completed candle cut hypothetical after-fee profit at the fee-band edge from 903.55 to 780.19 USDC and profitable openings from 508 to 503.
The original 20.56% of fees for the edge trade and 93.13% for the before-fee give-away on actual swaps used the later close.
The repair reports a same-window recalculation for the edge trade only.

On the new window, blocks 26524348–26527347, 154 of 3,000 openings had a positive edge trade, totaling 111.79 USDC or 8.06% of fees.
The pool gave away 764.73 USDC before fees on actual swaps, or 55.13% of fees.
The model predicted profitable openings in 10.08% of blocks in the old window and 7.29% in the new one.
The observed shares originally published for the old window and measured in the new one were 5.64% and 5.13%.
Each hypothetical trade starts from observed reserves, so successive blocks can count the same gap.
The calculation assumes the hedge fills at the reference price.
The repair also checks the pool against the factory in the pinned read and gets gross inputs from `Swap` events.
Inferring swaps from opposite reserve movements could miss a same-token flash swap.
[Repair 95173c0](https://github.com/R1cK-ChaN/onchain-arb/commit/95173c0c4bae5c0db21a31bcc053feec1f9c4310)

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

## [Lesson 14 · Why tokens refuse](../lessons/14-why-tokens-refuse/README.md)

At block 26499575, 216 of 3,210 route-and-size combinations gained before gas.
None of the 28 candidates gained at the census input, but four gained at smaller sizes.
One token's 46,102,904,821,720 wei exceeded the 26,203,628,124,940 wei allowance.
These old-block observations stand.
At the new block 26527315, 205 of 3,070 combinations gained.
None of the 27 candidates gained at the census input, and four again gained at smaller sizes.
The largest gain, 16,280,789,438,542 wei from the same token, fell below the new allowance of 44,671,698,459,155 wei.
Neither run measured gas on that route.

The old report always used the default 177,185 gas, even if the census selected candidates with a custom allowance.
The report now uses the recorded allowance and skips that comparison when it is unknown.
A `dust` result on the buy leg means zero raw units of the token, and on the sell leg it means zero wei of WETH.
The repair also retains readable pool balances following a failed peer transfer, selects the most informative measured receipt when a sale fails, and distinguishes small positive receipts from zero in the displayed percentages.
[Repair e1bfa72](https://github.com/R1cK-ChaN/onchain-arb/commit/e1bfa728e3e62bcf50eda0c3ff41cb5789742e42)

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
The joint integer replay fell 1,467 and 1,466 wei below the respective upper bounds.
The old and repaired cycle benchmarks chose identical trades on the new snapshot.
The repair gives no corrected replay of the old snapshot.
Neither route was executed on a fork.
[Repair bcd9557](https://github.com/R1cK-ChaN/onchain-arb/commit/bcd9557d40d5dcd6e0ad4c08b26117fb8bab7c18)

## [Lesson 16 · A V3 swap tick by tick, compared with V2](../lessons/16-v3-against-v2/README.md)

At block 19000000, the old report treated a zero output at one micro-USDC as a token loss in both directions.
V3 first consumed the input as its fee and produced zero WETH.
The V2 leg reverted, rolling back the whole call and restoring the USDC.
In the reverse order, the trip completed and lost one micro-USDC before gas.
The best input and profit on both routes remained 0 USDC.
The repair also takes the marginal rate from the first V3 price with liquidity in the direction of the swap.
This fixes the case where the starting range is empty.
The offline tests now replay the six published QuoterV2 comparisons at the same block.
[Repair 0536a64](https://github.com/R1cK-ChaN/onchain-arb/commit/0536a64018649b85cbf242aee0b7a2696bd75a83)

## [Lesson 17 · Silent calls and arbitrage fills on Base](../lessons/17-probes-on-base/README.md)

A receipt with a matched V4 round trip could be dropped because it also contained an event such as a V2 pair's `Sync`.
The matcher requires exactly two supported swaps and exactly three ERC-20 transfers that match the route.
It allows other event types.
The fill-rate denominator counts ordinary calls only when the target had nonempty, non-delegated code at the end of the call's block.
A successful call with no logs does not reveal what it did internally.

For the same target contract, the old Base window (64,190,308–64,190,607) reported 9 fills in 16 attempts (56.25%).
The new window (64,209,518–64,209,817) had 7 in 15 (46.667%).
Each window had seven silent calls there.
Those calls' share of all block gas was 0.024% in the old window and 0.021% in the new one.
The shorter, 60-block screen at the end of each window had no qualifying target.
All five matched V4 receipts in the new window had exactly five logs, so allowing extra events did not change its count.
The repair did not replay the full old window.
[Repair 3d2a936](https://github.com/R1cK-ChaN/onchain-arb/commit/3d2a936fc7ebad81809eea9eae1aba9abb195873)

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
The new 18 comprised 11 from the Bank and 7 from “Fed Decision in January?”.
The Bank's quoted depth was 88.50–138.16 sets in the old window and 138.50–183.00 in the new one.
The Fed had 5.92 sets at each crossing.

The comparison values 1 USDC of fees at 1 pUSD.
The lesson reports depth only when the gap strictly exceeds the fee.
The new sample's crossing quotes also cleared fees at the listed 5-share minimum on every leg.
Holding a complete set to resolution earns the modeled payout.
Selling earlier depends on the available bids, sizes and fees.
[Repair bc72cba](https://github.com/R1cK-ChaN/onchain-arb/commit/bc72cba44dc2a7193f3701061a39ff4dab78d5b3)

## [Lesson 19 · Direct payments over time](../lessons/19-direct-payments-over-time/README.md)

In Ethereum blocks 26527006–26527505 the published burn of 3.0193 ETH covered execution fees only.
Fee history for those same blocks identified another 0.005219964336603136 ETH in blob fees.
Adding the missing burn changes the denominator for all three shares of burn, priority fees and the remainder.
Both recipient-income shares use priority fees plus the net balance remainder, so burn does not enter their calculation.
The repair did not replay the earlier balance recording.

The repair measured a new window, blocks 26527522–26527569.
Across those 48 blocks, execution and blob burn totaled 0.300394462451743376 ETH.
The remainder supplied 26.98% of measured recipient income, with a per-block median of 5.19%.
The earlier 500-block window had reported 28.37% and 12.63% respectively.
The old “largest direct payment” of 0.16785 ETH at block 26527078 was a whole block's net remainder.
The largest such remainder in the new window was 0.027444616731872545 ETH at block 26527522.
The balance difference cannot identify individual transfers.

The comparison with lesson 5's 38.0% (26499312–26499401) and 70.7% (26499359–26499418) is withdrawn.
Its old accounting added back face value even on reverted and self transfers, and counted only execution fees paid by the recipient (PF-123).
Neither old window was replayed.
Lesson 5's repaired 35.6% is for 26527294–26527309.
The reader now labels older recordings as execution-only and rejects files that mix burn definitions.
[Repair e2671ea](https://github.com/R1cK-ChaN/onchain-arb/commit/e2671ea597cad0a2afa525526f4ce55f0f015efc)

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
These follow-ups do not explain lesson 7's nine earlier exceptions.
[Repair 976120c](https://github.com/R1cK-ChaN/onchain-arb/commit/976120cbb13665f4cfbe75ff24ad35dd6abc7808)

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
The single USDT gain in each was 0.063188 and 0.279457 USDT, respectively.

The scan now checks for missing logs, including a truncated final receipt, and verifies a cached block against its pinned hash before online reuse after a reorganization.
The repair did not rescan the old window with the new checks.
The checks compare two RPC methods at one provider.
They do not independently verify the receipts root.
[Repair 272b8b7](https://github.com/R1cK-ChaN/onchain-arb/commit/272b8b7f225ab57963e237c9da44d30bfd1b3662)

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
Across all pools the closest return to zero was −0.73 basis points in the earlier window and −0.99 in the new one, both at +5 s.
These marks use public exchange prices.
The DEX footprint does not show whether anyone completed a hedge.
[Repair 45b383d](https://github.com/R1cK-ChaN/onchain-arb/commit/45b383d804324cbcfe108751d81e1aebd30e186c)

## [Lesson 23 · Who won Arbitrum's express lane?](../lessons/23-timeboost-rounds/README.md)

The claim that the two RPCs returned identical raw logs was too strong.
Event identities and payloads matched.
The only differing field was `blockTimestamp`.
Wins are grouped by scheduled round start.
If the contract's latest settled round falls in the window, its settlement must appear in the logs.
This check passed for round 807239 in the September 22 sample.
An earlier settlement and its assignment could still be absent from both providers.

On March 1, 2026, the Arbitrum One window expanded from 00:00–01:00 UTC (437024755–437039731) to 00:00–02:00 UTC (437024755–437054250).
The first hour had 60 wins, 0.123807532168364687 WETH paid and a mean of 0.002063 WETH.
Both hours together had 120 wins, 0.395455077598220535 WETH paid and a mean of 0.003295 WETH.
Kairos won 51 rounds in the first hour and 100 across both.
Before filtering by round start, each provider returned 124 raw logs in the old March window and 244 in the expanded one.
The first-hour mean still holds in the expanded sample.
The second-hour mean was 0.004527 WETH.
The January, September and November counts stayed as published.
[Repair a3f6b05](https://github.com/R1cK-ChaN/onchain-arb/commit/a3f6b0545b606aaa9a67531787966e17deb9dbbb)

## [Lesson 24 · Buying a near-certain outcome](../lessons/24-near-certain-prices/README.md)

The old entry rule could accept a whole-second price stamped just before the market opened.
The fix rounds a fractional opening time up to the next second.
It also accepts the decimal spelling of the fee exponent and checks that a binary market has two distinct token IDs and two distinct, nonblank outcome labels.

On 2026-11-24 the old sample covered scheduled ends from 18:00 UTC to midnight.
The replacement covers 17:00 to 23:00 UTC.
Coverage changed from 759 to 755 of 800 sampled markets.
Both versions of the code selected the same positions on the new responses.
The old cache was unavailable, so the effect of the code change on the old positions is unknown.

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
Its first best asks covered only seven units at about $0.96784143 each.
The two Dallas contracts use different weather stations and can both pay zero.

The repair also accepts the fee exponent `1.0`.
A missing schedule skips the pair, and a fill that cannot be priced in whole millionths skips only the affected quote.
[Repair 119e3f2](https://github.com/R1cK-ChaN/onchain-arb/commit/119e3f24b7b4ff05450ae54fd4cca70e03bde42c)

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

## [Lesson 28 · Gas used by a round trip](../lessons/28-gas-of-a-round-trip/README.md)

The benchmark now cites the entry that lists both pool addresses.
An added test checks the sign when a change **increases** gas use.
The repair changed the citation and test coverage only.
The published receipt measurements stand. [PF-103](protocol-facts.md#pf-103) ·
[Repair 99caf02](https://github.com/R1cK-ChaN/onchain-arb/commit/99caf0248c7053cd5e8c8fc0dec0ef04858cf0ca)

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
