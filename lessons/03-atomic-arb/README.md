# Lesson 3: an atomic round trip on a local fork

Lessons 1 and 2 quoted round trips from pool reserves. Here a trader actually
swaps WETH for USDC and back on a local copy of Ethereum mainnet. Foundry
reads the starting state from a public RPC endpoint. All transfers, swaps
and reverts run locally with test accounts funded by a cheatcode.

## Run it

Run from the repository root with [Foundry](https://getfoundry.sh).

```bash
FORK_BLOCK=26527187 ~/.foundry/bin/forge test --root lessons/03-atomic-arb -vv
```

The test defaults to the block above. To use another block, set `FORK_BLOCK`
to its number. The scenarios need a starting spread inside the fee band
and a 5 WETH sale large enough to open a profitable round trip.
If the default endpoint no longer serves the requested state, set `RPC_URL`
to a free public Ethereum endpoint that does.

## What it does

The trader wraps ETH into WETH on the fork (PF-8). In these tests, `roundTrip`
transfers the caller's WETH into Uniswap. Uniswap sends USDC directly to
SushiSwap, and SushiSwap sends WETH back to the caller (PF-7). If the caller
receives **at most the input**, the call reverts, undoing both swaps and the
transfer. The caller never has to hold USDC between the two swaps. Anyone
can call the contract, and it trusts the supplied pool addresses.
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
| 1 WETH on the untouched pools | 0.978585762217428441 WETH quoted, reverted |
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

![At block 26527187 the first trader after the sale gained 0.321 WETH before gas. The untouched-pool and late trades reverted with zero WETH balance change.](figures/round-trip-outcomes.svg)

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
original block 26499325, the published 4.406347091505514387 WETH and the
smaller 4.406347091025662580 WETH both bought 7,469.187385 USDC and
returned 4.732193294363645966 WETH. The smaller input earned 479,851,807
wei more. At that block, taking the two square roots separately shifted the
starting estimate down by one wei. Both estimates bought the same amount
of USDC. At both blocks the profitable trade succeeded and the two trades
quoted at a loss reverted.

## What this lesson cannot tell

The gas timer includes `_roundTripAs` and its `vm.prank`, after the test
has read the reserves and the trader's balance. A standalone transaction
also accounts for calldata, its own access history and any end-of-transaction
refund (PF-135). The test recorded no standalone transaction receipt.

The test sets the trade order and gives the trader its starting WETH.
It does not measure competition for that position. Lesson 4 explores
borrowing the input within the transaction.

## Offline checks

With Python, Foundry and solc 0.8.30 installed, run these from the repository
root. The sizing regression uses fixed reserves from block 26499325. The
figure test regenerates the SVG twice and compares the bytes. Only the fork
scenarios need RPC state.

```bash
python3 lessons/03-atomic-arb/figures.py
python3 -m unittest discover -s lessons/03-atomic-arb -v
```
