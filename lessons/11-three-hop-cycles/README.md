# Lesson 11: cycles of three pools, sized and ranked

A three-pool cycle swaps WETH for token A, A for token B, then B back into
WETH. This lesson compares two ways to rank such cycles. One uses the rate
for a vanishingly small trade. The other asks how much WETH a particular
input could earn from the quoted reserves.

The search and fork read Ethereum state through a free public RPC. All swaps
run locally.

## Run it

From the repository root, run the receipt control, then search and walk the
published candidates. The control starts its own Anvil fork. The walks run
in Forge.

```bash
L=lessons/11-three-hop-cycles
export RPC_URL=https://eth.drpc.org
python3 "$L/control_receipt.py"
python3 "$L/cycles.py" --block 26527920 --save "$L/data/candidates-26527920.json" &&
    python3 "$L/walk.py"
```

With no `--block`, the search selects the latest block once. It batches
reads with Multicall3 (PF-22) and caches the replies by block hash and
calldata in `data/`. The walk script checks that the candidates are from
block 26527920 and reads its fork state at that block.
Replaying a historical block needs its state from the endpoint or a cache.
`RPC_URL` selects the public read endpoint. To run Forge directly on
another search, set `CANDIDATES` to its saved file. The `first`,
`second` and `third` arrays contain pool addresses,
`tokenA` and `tokenB` contain the intermediate tokens, and `inputs` and
`predicted` contain the inputs and gross gains as decimal strings in wei.

## What it does

1. **Build the graph.** List SushiSwap pairs (PF-21). Look up the same pairs
   on Uniswap V2, plus a Uniswap V2 WETH pair for each token (PF-2).
   A successful zero-address lookup means Uniswap V2 has no pair for those
   tokens. If a factory or token lookup fails, the search stops before saving
   candidates. Once discovery succeeds, read the reserves at the selected
   block. Count failed reserve reads separately from pools with a zero
   reserve. If the USDC/WETH reference is unavailable, report quotes in WETH.
2. **Enumerate cycles.** Each ordered pair of distinct WETH pools for the
   same token gives a two-pool cycle. For a pool between A and B, choose one
   WETH pool for A and another for B. Walk both directions around the triangle.
3. **Find the smooth optimum.** Multiply the fee-adjusted spot rates along
   the route to get its zero-size rate. A gross gain requires a rate above
   1. Ignoring rounding, fold the route into one virtual pool with reserves
   `E0` and `E1` and fee multiplier `f` (PF-4). With depth `D = E0 / f`,
   input `d` returns `E1·d / (D + d)` and the rate is `E1 / D`. The
   profit peaks at input `d = D·(√rate − 1)`. [Derivation by Wang et al.](https://arxiv.org/abs/2105.02784)
4. **Test integer inputs.** Try zero, the smooth optimum rounded down, and
   one wei on either side where possible. At each hop, take its integer
   output at the rounded optimum. For that output and the adjacent units,
   work backward to the smallest input that reaches each achievable target.
   Quote all these inputs forward, flooring every hop (PF-4). Keep the
   largest gain found, choosing the smaller input on ties. These counts are
   lower bounds on the number of routes with a positive integer quote.
5. **Screen for gas.** Multiply a fixed allowance by the search block's base
   fee. The two-pool allowance is 152,974 gas, the lesson 3 contract's
   receipt on a local fork of block 26499325. The three-pool allowance is
   210,603 gas from this lesson's control receipt, described below. The
   receipts include intrinsic gas and reflect the tokens, access history and
   refunds of those transactions. [Lesson 28](https://github.com/R1cK-ChaN/onchain-arb/tree/1aa30e2287d5277d0c2386a601b9a69db9c5fcda/lessons/28-gas-of-a-round-trip)
   · [Intrinsic gas](https://github.com/R1cK-ChaN/onchain-arb/blob/1aa30e2287d5277d0c2386a601b9a69db9c5fcda/docs/protocol-facts.md#pf-113)
   · [Warm and cold access](https://github.com/R1cK-ChaN/onchain-arb/blob/1aa30e2287d5277d0c2386a601b9a69db9c5fcda/docs/protocol-facts.md#pf-114)
   · [Refunds](https://github.com/R1cK-ChaN/onchain-arb/blob/1aa30e2287d5277d0c2386a601b9a69db9c5fcda/docs/protocol-facts.md#pf-115)
6. **Walk the candidates.** Save each three-pool quote above its allowance.
   On the fork, check the reserve quote at the saved input, then call `hop`
   on each pool. It sizes the swap from the input balance above the reserve
   just before the call. After the call, it records how much the recipient's
   output balance grew (PF-7). Record the first revert or the final WETH
   receipt, then restore the starting state.
   The plain-token control also calls `run`, which carries each requested
   output into the next quote and checks the last quote against the input.
   An empty candidate list gives a fork summary of zero walks.
   [CycleRunner.sol](src/CycleRunner.sol)

## Observed at block 26527920

The block at 2026-11-30 11:53:59 UTC had a base fee of 200,752,491 wei
per gas. The Uniswap V2 reserve ratio valued 1 WETH at 1,660.76 USDC.
The search started from 4,843 SushiSwap pairs. All discovery reads succeeded.
Of 5,520 Uniswap V2 lookups, 3,585 returned the zero address.
That gave 6,778 pools across the two exchanges.
Of these, 6,632 had two positive reserves, 146 had a zero reserve, and
zero reserve reads failed.

| At block 26527920 | Two pools | Three pools |
|---|---:|---:|
| Directed cycles through WETH | 2,528 | 7,056 |
| Zero-size rate above 1 | 937 | 3,088 |
| Positive gross quote at a tested input | 762 | 2,483 |
| Gross quote above the gas allowance | 29 | 20 |
| Allowance at the pinned base fee | 0.05100 USDC | 0.07022 USDC |

Among the 3,088 three-pool cycles with a rate above 1, the highest rate
was 2.30 × 10²². Its gross quote of 5.30 USDC ranked eighth by gross gain.
Seven of the next nine had positive gross quotes. All nine rounded to
0.00 USDC and fell below the allowance. Of the top 30 by rate, one cleared
the allowance and the median gross quote was zero wei.

The largest gross quote was 202.67 USDC, at a rate of 714.13 and a rate
rank of 422. The two largest quotes shared two pools. The 20 candidates'
middle two rate ranks were 727 and 806. Their gross quotes totaled
0.285900572182085687 WETH. Subtracting 20 allowances of 42,279,076,862,073
wei gives 0.285054990644844227 WETH, or 473.41 USDC, with each cycle
quoted on the same untouched state. In 14 of the 20, at least one pool's
last reserve write was 30 days old or more. In none of the 20 had every
pool been written within a day (PF-20).

![At block 26527920, the largest tested three-pool gross quote ranked 422 of 3,088 by zero-size rate. The lower median rank among the 20 candidates was 727. None of the 20 gained WETH on the fork.](figures/rate-ranks.svg)

### Fork at the search block

All 20 saved quotes matched the fork reserves at their saved inputs. The
plain-token control first sold 50 WETH into the WETH/DAI pool on the fork,
then sent 1 WETH through WETH → USDC → DAI → WETH (PF-25). The quote,
`run`'s return and the gain measured by `hop` agreed at
0.039773301468464858 WETH.

| Outcome of the 20 candidate walks | Cycles |
|---|---:|
| First hop reverted | 4 |
| Second hop reverted | 8 |
| Third hop reverted | 4 |
| Completed at a gross loss | 4 |
| Broke even or made a gross gain | 0 |

The 16 reverts reported `UniswapV2: TRANSFER_FAILED` on 12 walks and
`UniswapV2: OVERFLOW` on 4 (PF-23). On all four completed walks, the
third pool's input token balance grew by more than ten times the amount
requested from the second pool. The four final WETH shortfalls totaled
0.000134584084818031 WETH, about 0.22 USDC before gas.

### Three-pool control receipt

On a separate local fork of block 26503367, the same 50 WETH sale and a
1 WETH `run` increased the trader's WETH balance by 0.039354433997748821 WETH.
Its transaction receipt at local block 26503374 charged **210,603 gas**.
The 228-byte call contained 136 zero and 92 nonzero bytes, an ordinary
calldata charge of 2,016 gas. Deployment,
funding, approval and the sale each finished before the measured transaction.
The old 214,121 figure came from `gasleft()` inside a test after it had read
the pools. Adding 21,000 to it omitted the calldata charge and did not
reproduce a receipt. Reproduce the receipt with
`python3 lessons/11-three-hop-cycles/control_receipt.py`.

## Reading the result

- **Rate and depth answer different questions.** For a rate above 1 the
  smooth maximum profit is `D·(√rate − 1)²`. At fixed depth the factor is
  1 at rate 4 and 4 at rate 9. Its dependence on `rate − 1` is approximately
  quadratic near 1. Scaling all reserves by the same positive factor leaves
  the rate unchanged and scales the smooth profit by that factor. A high
  rate alone cannot identify a shallow pool.
- **Rounding changed the count.** Replaying the old block 26503367 with the
  original gas allowances isolates the sizing fix. Positive gross quotes
  rose from 701 to 738 for two pools and from 2,355 to 2,464 for three.
  The counts above the old allowances stayed at 36 and 41. Using the two
  receipt allowances at that same block raised those counts to 37 and 44.
  At blocks 26527283 and 26527920 the counts above the allowances were
  29 and 20 at each block.
- **The fork measured one input per candidate.** At block 26527920, none of
  the 20 candidate walks returned more WETH than it spent, even before gas.
  Eight of the 20 shared at least one intermediate token address with the
  28 saved lesson 10 candidates from block 26499575. In the original
  41-cycle sample at block 26503367, the overlap was 10 of 41. The address
  comparison establishes which tokens recur. It does not identify a common
  cause for the reverts or losses.

## What this lesson cannot tell

The graph covers two exchanges, two or three distinct pools, and unsplit
routes through WETH. Each cycle starts from the same pinned reserves.
Shared pools prevent treating the sum of the quotes as a sequence of trades.

For the age screen, the search computes the seconds since each pool's last
reserve write modulo `2^32`, then takes the largest age. A gap of a full
period or longer needs more history to date the write (PF-20).

The integer search tests a finite set of inputs. For the 20 candidates
reported here, the fork ran `hop` at the saved input and block. The walks
did not test `run`, vary that input or follow those routes across blocks.
Gas, tips and ordering payments were not measured for the candidates.

At block 26527920 the report used only the 50th percentile. Both the old
and corrected calculations select the 15th of 30 gross quotes and the 10th
of 20 rate ranks after sorting.

On 2026-12-01 UTC we repeated the control on a fork of block 26503367.
Using Anvil's own accounts changed the sender and deployed runner addresses.
In `data/control-26503367.json` we saved the fork block number and hash, all seven send
hashes, raw receipts and local block headers, and the WETH balance reads.
Each receipt named the hash returned by its send and matched its block.
At local block 26503374 the same 1 WETH call used 210,603 gas.

Using that allowance, we repeated the search and all 20 walks at block
26527920. The saved Multicall replies include their request and response
IDs. Offline replay checked the IDs and decoded the replies again. The
control, search, walks and figure values reproduced the published numbers.
These records cover the rerun. The public state reads came from one
provider, and the original run's HTTP retry timing is unknown.

## Offline checks

After the online run, replay the three measurements from the files in
`data/`. The control rechecks the saved RPC requests and replies. The
search rebuilds the graph. Forge loads the saved accounts and storage,
runs the same walks, and compares each route's output. All three commands
run without a network request or a local node.

```bash
L=lessons/11-three-hop-cycles
python3 "$L/control_receipt.py" --offline
python3 "$L/cycles.py" --block 26527920 --offline
python3 "$L/walk.py" --offline
```

The fixture tests run without the measurement files.

```bash
L=lessons/11-three-hop-cycles
python3 "$L/figures.py"
python3 -m unittest discover -s "$L"
~/.foundry/bin/forge test --offline --root "$L" --match-test test_Offline
```

The Python suite checks discovery failures, missing reserves, mismatched
transaction hashes in local receipts, timestamp wraparound, per-hop rounding,
the smooth profit identity and byte-for-byte reproduction of the SVG.
It also runs the local Solidity fixtures for a
reduced receipt, break-even, a second-hop revert, zero candidates and
mismatched array lengths.
