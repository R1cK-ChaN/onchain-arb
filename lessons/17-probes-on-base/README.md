# Lesson 17: silent calls and arbitrage fills on Base

A contract can spend gas checking prices and then return successfully without
making a trade. Its receipt can look just like that of a contract doing some
other work. This lesson looks for another transaction at the same address
that swaps through pools and comes back to the starting token.

## Run it

From the repository root, with Python 3.10 or later:

```bash
python3 lessons/17-probes-on-base/probes.py
```

The default reproduces Base blocks 64,238,268–64,238,567. To repeat the
shorter observation below, or to pick a new finalized end block once:

```bash
python3 lessons/17-probes-on-base/probes.py --end 64238567 --blocks 60
python3 lessons/17-probes-on-base/probes.py --finalized --blocks 60
```

The free public endpoint needs no account. `BASE_RPC_URL` can point to
another free Base mainnet endpoint. The script saves the raw RPC replies and
request records under the lesson's ignored `data/rpc/` directory. Run the
same command with the numeric end block after an interruption to reuse
completed requests. It writes one row per transaction to
`data/transactions-START-END-minN.csv`. The CSV includes
the hash, target, zero-based position in the block, status, gas, log count,
fees in wei, and any token route the script matched.

## What it does

1. Read each block with all its receipts. Check the parent hashes, every
   transaction hash and position, the order of the logs, and the gas total
   against the header. Reject a receipt if its log array and bloom disagree
   on whether it emitted any logs. Reject the block if the bitwise OR of
   all receipt blooms differs from the header bloom. A nonzero bloom
   cannot give a log count.
   [Receipt blooms](../../docs/protocol-facts.md#pf-179)
   Deposits count towards block gas. Their L2 fee is zero.
   For ordinary transactions the CSV separates execution, L1 data and operator
   fees. See [PF-64](../../docs/protocol-facts.md#pf-64).
2. Count a **silent call** when the receipt succeeded, has zero logs, and its
   target had contract code at the end of that block. Exclude deposits,
   creations, plain accounts and accounts with delegation indicators. Read
   code in batches at the block hash. See [PF-67](../../docs/protocol-facts.md#pf-67).
3. For each target with at least five silent calls in the window, inspect
   its other receipts in the same blocks. Resolve pool tokens and check the
   emitter against its factory at the last block hash using Multicall3.
   A target counts as having a DEX swap if one of its screened receipts
   contains a supported Swap event from a verified pool or the official
   V4 manager. A V2 swap with two inputs counts even though it cannot
   supply a simple route leg.
   For a pool-only fill, the supported swaps in the receipt must form one
   simple loop in log order. Each intermediate token's output must match
   the next input in its smallest unit. At least two different pools must
   participate. A repeated pool or an unverified emitter with a supported
   swap signature disqualifies the route. For Uniswap V4, match one swap
   from the official manager to one factory-verified pool. Require two
   supported swap logs and exactly three ERC-20 transfers. The tokens, amounts
   and addresses must match all the way back to the target. An unrelated
   ERC-721 transfer is ignored even though it shares the Transfer signature.
   [Batch reads](../../docs/protocol-facts.md#pf-22) ·
   [Base deployments](../../docs/protocol-facts.md#pf-68) ·
   [Event layouts](../../docs/protocol-facts.md#pf-69)
4. A **fill** is a successful receipt with a matching loop. A **cycle target**
   has at least one fill and meets the silent-call threshold. For each
   screened target, count an ordinary call as an attempt only if the target
   had nonempty code without a delegation indicator at the end of that call's
   block. The CSV uses this rule for `frequent_contract_call` and
   `cycle_target_call`. Fills, silent calls, reverts and other logged
   successes add up to attempts. The fill rate is fills divided by
   attempts. The gas shares below divide by all gas **used** in the window.

## Observed

On November 30, 2026, the public endpoint returned 64,238,567 as finalized.
We screened the 300 blocks ending there and repeated the screen on the
last 60 using the same receipts. Each screen required at least five
silent calls within its own window.

| | 64,238,508–64,238,567 | 64,238,268–64,238,567 |
|---|---:|---:|
| UTC, first to last block | 11:27:57.200–11:28:09.000 | 11:27:09.200–11:28:09.000 |
| Transactions | 1,224 | 6,905 |
| Block gas used | 222,832,409 | 1,120,348,015 |
| Frequent contract targets screened | 8 | 16 |
| Of those, targets with a verified DEX swap | 1 | 4 |
| Targets with a matched cycle | 0 | 1 |
| All successful silent contract calls | 146 | 959 |
| Gas used by those calls (% of block gas) | 5,431,944 (2.438%) | 33,723,375 (3.010%) |
| All reverted transactions | 64 | 639 |
| Gas used by those transactions (% of block gas) | 3,238,966 (1.454%) | 35,886,810 (3.203%) |
| Gas used by all attempts at cycle targets (% of block gas) | 0 (0%) | 530,158 (0.047%) |
| Of that, gas used by silent calls (% of block gas) | 0 (0%) | 164,968 (0.015%) |
| Of that, gas used by reverts (% of block gas) | 0 (0%) | 0 (0%) |

One contract qualified in blocks 64,238,268–64,238,567. The script prints
the same breakdown for every screened target, including those with zero
matched cycles.

| Target | Attempts | Fills | Fill rate | Silent | Reverted | Other logged | Silent gas | Silent fees (wei) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `0xecd4ccce64c13499895a61cf9f16bcf3280167cd` | 7 | 2 | 28.571% | 5 | 0 | 0 | 164,968 | 8,553,740,313,785 |

![In Base blocks 64,238,268–64,238,567, 1 of 16 screened targets had a matched cycle. Its 7 attempts comprised 2 fills, 5 silent calls, 0 reverts and 0 other logged successes.](figures/call-outcomes.svg)

By transaction count, 639/6,905 (9.254%) reverted in the 300 blocks,
including 0/7 at the cycle target. In the 60-block screen there was no
cycle target, so the fill rate for that group has no denominator.

## Reading the result

The two fills in the 300-block screen occurred at blocks 64,238,553 and
64,238,559, both inside the shorter window. Each receipt showed three
transfers connecting the target, the V4 manager and a pool. The target
had only two silent calls in the last 60 blocks, so the short screen
never examined its swaps.

The previous 300-block screen at 64,209,518–64,209,817 reported 7/15 fills
(46.667%) at this same target. In the new window, both versions of the
classifier gave 2/7 (28.571%) and agreed on every transaction. The original
comparison checked the three earlier receipts below with the revised code.
The 2026-12-01 rerun also covered the full earlier window.

In the new 300-block window, the 221 calls to
`0x998b2f003e79c01b88b3cdbfde90cadef53d996b` used 8,625,544 gas.
All 221 receipts showed success and contained no logs. The receipts do
not show what the calls did internally.

At block 64,209,538, position 6, the cycle target paid 3,743,476 units of
`0x8335…2913` to an Aerodrome Slipstream pool. A PancakeSwap V3 pool
received 35,666,306,307,475,833,206 units of `0xbf92…7cdd` and returned
3,747,904 units of the starting token to the target. The difference was
4,428 starting-token units after pool fees and before network fees.
Both swaps and all three transfers are in the
receipt. [Round-trip transaction](https://basescan.org/tx/0xed7578f97078f8a2450d1ea0282ff67ed28560b8390ba68fcea898f3b56463e7)

At block 64,209,720, the same target paid 14,709,533 units of
`0x8335…2913` to the V4 manager. The manager sent 42,402,275,914,692,892,096
units of `0x624e…8831` to a Uniswap V3 pool. The pool returned 14,712,531
units of the starting token to the target.
[V4 round-trip transaction](https://basescan.org/tx/0xfe12ab2a4d5f934b780286595505af2c553df7f5cca996002d53f2c07f0d27ad)

A different target used two pools at block 64,209,593. Both pools took
`0xe0cd…` and paid out `0x8335…`. This was a split sale. Counting two
swap logs as a fill would have misclassified it. [Split-sale transaction](https://basescan.org/tx/0xed827b4622d486330f6c9cbd1c99362f275c05975cf6a973962d0299f1721229)

Solmaz, Heimbach, Vonlanthen and Wattenhofer attributed **51%** of Base
gas in Q1 2025 to identified cyclic-arbitrage contracts. Their no-swap
DEX interactions, including reverts, used **48% of all gas**. They used
traces to see calls into DEX contracts. Over the paper's longer August
2023–May 2025 window, **6.3%** of DEX-interacting transactions at those
contracts on Base executed a trade, compared with **95.8%** on Ethereum.
That trade measure requires a swap. This lesson requires a recognized
round trip for each fill. Its denominator counts ordinary calls to screened
targets that passed the code check at the end of the call's own block.
[Paper, sections 4 and 5](https://arxiv.org/html/2506.14768v2#S4)

Base introduced a minimum base fee after the paper's window. The execution
base fee in these 300 headers ranged from 5,000,000 to 5,015,091 wei per gas.
During the paper's window, blocks were two seconds apart. Base subsequently
introduced 200 ms Flashblock preconfirmations, then replaced them with
canonical blocks at that cadence. Each of the 299 adjacent header timestamps
here was 200 ms apart. Sixty consecutive blocks now cover much less time
in which a seldom-filled contract can reveal what it trades.
[Fee changes](../../docs/protocol-facts.md#pf-65) · [Block timing](../../docs/protocol-facts.md#pf-66)

## What this lesson cannot tell

- **What the endpoint called finalized on November 30.** The original
  response to the moving `finalized` tag was unavailable. The numbered
  block and its hash can still be checked. A later query cannot recover
  which block the endpoint returned at that instant.
- **What silent calls did.** The public endpoint rejects transaction traces.
  A successful receipt with no logs can come from a price check, a state
  update, or unrelated work. A failed receipt shows that execution failed
  and consumed gas. It does not reveal which operation failed. [Endpoint check](../../docs/protocol-facts.md#pf-63)
- **Who made a round trip.** The pool-only rule matches token amounts
  without checking transfer endpoints. In one router receipt, X can sell
  10 A for 20 B and Y can separately sell 20 B for 11 A. This counts as
  one fill even though neither trader made a round trip. The V4 rule
  checks transfer endpoints, but ownership and net profit after network
  fees still require other evidence.
- **What escaped the filter.** Other venues, split routes, complex V4
  settlements, and contracts with fewer than five silent calls can be
  missed. Unrecognized event types can also hide additional legs. Code is
  checked at block end, so a deployment or delegation change within the
  same block can affect the classification.
- **A chain-wide rate or a trend.** A contract with zero observed fills
  cannot enter the cycle group. The longer sample spans just 59.8 seconds
  from first header to last. Its rates cannot establish how often other
  bots traded or the effect of either Base upgrade.

## Offline checks

On 2026-12-01 UTC we started with an empty `data/` directory. We read Base
blocks 64,238,268–64,238,567 from `mainnet.base.org` and screened the last
60 again from the same receipts. All 6,905 receipts in the 300 blocks
passed the log, bloom and gas checks, including all 1,224 in the short
window. The two tables, the figure and the measurements in the text matched.
The classifier from commit `3d2a936` and the current one agreed on all
6,905 transactions. In the earlier 300 blocks, 64,209,518–64,209,817,
both versions found 7 fills in 15 attempts. The amounts and pool directions
in the three cited receipts matched as well. The saved evidence includes
the two source files used to run the older classifier.

Each HTTP attempt has a provider host, JSON-RPC method and parameters, UTC
time, attempt number, HTTP status and `Retry-After` value, if supplied.
Unpacking a `.body.gz` file gives the bytes received over HTTP. If the
record also lists `content_encoding` as `gzip`, unpack those bytes to
read the JSON.
`data/batches/` lists the original batch inputs so the short screen can
reuse the long screen's replies. The single provider returned 724 HTTP
responses over the run. One contained a JSON-RPC rate-limit error.
The run resumed from the saved batches. We did not repeat the research
paper's measurements or fetch transaction traces.

A separate one-query sample on 2026-12-01 at 10:40:19 UTC returned
64,651,243 for `finalized`. The returned header's time was 10:23:44.200
UTC. Its raw reply is under `data/finalized-2026-12-01/`. The historical
screens above use their published block numbers.

With the saved evidence installed, run these commands from the repository root.

```sh
L=lessons/17-probes-on-base
python3 -B -m unittest discover -s "$L"
sh "$L/data/replay.sh"
```

The replay runs `probes.py --offline` for each window and the saved finalized
header. It runs `audit.py --offline` for each window. The JSON comparisons in
`data/online/` pair each published value with the measured value.
`cmp` checks the three reports, the three transaction CSVs, the three
comparisons and the finalized header summary. A successful replay prints
`REPLAY OK`.

Regenerate the figure with `python3 lessons/17-probes-on-base/figures.py`.
