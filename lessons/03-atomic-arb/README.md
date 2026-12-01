# Lesson 3: an atomic round trip on a local fork

Lessons 1 and 2 quoted round trips from pool reserves. Here a trader actually
swaps WETH for USDC and back on a local copy of Ethereum mainnet. Foundry
reads the starting state from a public RPC endpoint. All transfers, swaps
and reverts run locally with test accounts funded by a cheatcode.

## Run it

With Python 3, Foundry and solc 0.8.30 installed, run this from the repository
root to record both published blocks. [Foundry](https://getfoundry.sh)

```bash
python3 -B lessons/03-atomic-arb/measure.py --provider https://rpc.mevblocker.io/archive
```

The script saves the replies in this lesson's `data/` directory. Running the
command again reuses successful reads for the same provider and block.
To explore a different block without recording evidence, run
`forge test --root lessons/03-atomic-arb -vv` with `FORK_BLOCK` set to the
block number and `RPC_URL` to a free public archive endpoint. The scenarios
need a starting spread inside the fee band and a 5 WETH sale large enough
to open a profitable round trip.

## What it does

On the fork, the test contract wraps ETH (PF-8) and transfers the WETH to
the trader. The trader approves `TwoPoolArb` to spend it. In these tests,
`roundTrip` transfers the caller's WETH into Uniswap. Uniswap sends USDC
directly to SushiSwap, and SushiSwap sends WETH back to the caller (PF-7).
If the caller receives **at most the input**, the call reverts, undoing both
swaps and the transfer. The caller never has to hold USDC between the two
swaps. Anyone can call the contract, and it trusts the supplied pool addresses.
[Contract](src/TwoPoolArb.sol) · [Protocol facts](../../docs/protocol-facts.md)

1. **Untouched pools.** The test checks that the starting prices are inside
   the two-swap fee band. It tries 1 WETH and checks that the revert restores
   both pools' reserves and the trader's WETH balance.
2. **After a large sale.** A test account sells 5 WETH into SushiSwap. The
   test quotes a WETH input from the new reserves, then executes the round
   trip. The quote and the contract use the same integer swap formula
   (PF-4). The test also executes inputs 10% smaller and larger, resetting
   the pools before each comparison. A separate check tries an input whose
   quote returns exactly the amount spent and verifies that the call reverts.
3. **A rival trades first.** Two accounts choose the same input from the
   same reserves after the sale. The first earns a profit. The second tries
   the same trade at the new reserves and checks its balance after the revert.

To choose the input in scenario 2, the test starts near the peak of the
continuous profit curve. It rounds the two square roots separately, then
quotes the first swap in whole micro-USDC. Several WETH inputs can buy
that exact amount. The test takes the smallest of them and checks that
selling the USDC back earns a profit. It does not search every USDC amount.

## Observed on a fork of block 26527187

The signed gap compares the SushiSwap spot price to the Uniswap spot price
in USDC per WETH. A negative gap means WETH is cheaper on SushiSwap.
All profits are before gas.

| Measurement | Result |
|---|---:|
| Gap before the sale | +3.82 bps |
| 1 WETH on the untouched pools | Quoted return of 0.978585762217428441 WETH, a loss of 0.021414237782571559 WETH. The trade reverted. |
| Sale on SushiSwap | 5 WETH for 7,667.011989 USDC |
| Value of the 5 WETH at the pre-sale Uniswap spot price | 8,272.285823 USDC |
| Gap after the sale | −1,363.22 bps |
| Candidate input → first swap output → final return | 4.404983422107371163 WETH → 7,259.616739 USDC → 4.725669314670625858 WETH |
| Quoted profit and actual WETH balance gain | 0.320685892563254695 WETH each |
| Profit at 90% / 110% of the candidate input | 0.317676228352479880 / 0.317716800435886324 WETH |
| Gap after the profitable round trip | −57.88 bps |
| Gas measured around `_roundTripAs` in the test | 156,185 gas |
| Exact break-even check after the sale | 697,730,027 wei of WETH in and out in the quote, reverted |
| Same candidate input after the rival traded | 4.124265435532794202 WETH quoted, reverted |

![On a fork of block 26527187, the untouched pools quoted a loss of 0.021 WETH and the late trade a loss of 0.281 WETH. Both trades reverted with zero WETH balance change. The first trader after the sale gained 0.321 WETH before gas.](figures/round-trip-outcomes.svg)

## Reading the result

At block 26527187, the seller received 605.273834 USDC less than the value
of 5 WETH at the pre-sale Uniswap spot price. At that same price the
arbitrageur's WETH gain was worth 530.561072 USDC. The difference was
74.712762 USDC. The test did not split that amount between fees and price
impact. The final signed gap was 2.03 bps inside the lower fee boundary of
−59.91 bps derived from PF-4.

Order mattered. Had the late swaps gone through at block 26527187, the
second trader would have lost 0.280717986574576961 WETH. The revert left
its WETH balance unchanged. At exact break-even the revert also restored
both pools' reserves and the trader's balance.

Integer rounding matters even when two trial sizes earn less. At the
original block 26499325, rounding the two square roots separately gave
4.406347091505514387 WETH. Taking the square root of the product gave
4.406347091505514388 WETH, one wei more. The first swap quoted 7,469.187385
USDC for either input. The smallest input for that much USDC was
4.406347091025662580 WETH. The quoted final return was 4.732193294363645966
WETH for all three inputs. The smallest input therefore earned 479,851,807
wei more than the split-root estimate would have earned.
At both blocks the profitable trade succeeded and the two trades quoted
at a loss reverted.

## What this lesson cannot tell

The gas timer includes `_roundTripAs` and its `vm.prank`, after the test
has read the reserves and the trader's balance. A standalone transaction
also accounts for calldata, its own access history and any end-of-transaction
refund (PF-135). Forge executed contract calls inside each test. It sent
no standalone transaction, so there is no send hash, receipt or locally
mined block header.

The test sets the trade order and gives the trader its starting WETH.
It does not measure competition for that position. In lesson 4, the contract
borrows USDC from Uniswap, swaps it for WETH on SushiSwap, and repays
Uniswap with part of that WETH in the same transaction (PF-103).

## Offline checks

The earlier lesson directory contained build artifacts and caches. We found
no saved RPC replies, request records or Forge test output. On 2026-12-01
UTC we started with an empty `data/`. At each block one Multicall3 read
returned both pairs' starting reserves (PF-22). Those reads reproduce the
initial gap, the untouched
quote and the pre-sale valuation. Four Forge tests per block supplied the
simulated swaps, reverts, balances and gas. All 38 comparisons at 26527187
and all 14 at 26499325 matched, including the original sizing example.
The figure rebuilt from the measured amounts matched the published SVG.
The offline report and SVG also matched their online outputs byte for byte.

The 135 network attempts from 10:59 to 11:03 UTC on 2026-12-01 included the
retries below. After dRPC rate-limited the first block, MEV Blocker provided
all the state used by both forks.

| Block | Provider | HTTP 200 | HTTP 429 | No HTTP reply |
|---|---|---:|---:|---:|
| 26527187 | dRPC | 0 | 5 | 0 |
| 26527187 | MEV Blocker archive | 61 | 0 | 3 |
| 26499325 | MEV Blocker archive | 61 | 3 | 2 |

For each block, `data/fork-<block>.sqlite3` stores the raw replies and
per-attempt requests, provider, UTC time, attempt number, HTTP status and
`Retry-After`. The replies include the pinned block number and hash.
`data/forge-<block>.json.gz` holds the test output with gas, logs and traces.
`data/run-<block>.json` identifies the saved capture. With these evidence
files installed, run this from the repository root using Python 3 alone.

```bash
sh lessons/03-atomic-arb/data/replay.sh
```

The script runs the two commands below and compares their outputs with
`data/online.json` and `data/online.svg` using `cmp`. It prints `REPLAY OK`
when both match. The replay reads only local files.

```bash
python3 -B lessons/03-atomic-arb/measure.py --offline
python3 -B lessons/03-atomic-arb/figures.py --offline
```

The unit tests also check the evidence reader and the SVG generator. With
Foundry and solc 0.8.30 installed, they check both sizing estimates at the
fixed reserves for 26499325 and the smallest input for the same USDC output.

```bash
python3 -m unittest discover -s lessons/03-atomic-arb -v
```
