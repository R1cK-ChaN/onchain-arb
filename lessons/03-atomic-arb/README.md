# Lesson 3: an atomic round trip on a local fork

Lessons 1 and 2 computed what a round trip would earn. This lesson executes
one, on a local copy of Ethereum mainnet, and shows what "atomic" buys: the
two swaps happen together or not at all.

Nothing here reaches a live network. The fork exists only in the test
process, the accounts are made up, and their ETH is conjured by a cheatcode.

## Run it

Needs [Foundry](https://getfoundry.sh). Run from the repository root:

```bash
~/.foundry/bin/forge test --root lessons/03-atomic-arb -vv
```

Pin the fork block to compare with the numbers below. The public endpoint
keeps state for recent blocks only, so this stops working after a day or so:

```bash
FORK_BLOCK=26499325 ~/.foundry/bin/forge test --root lessons/03-atomic-arb -vv
```

## The contract

[src/TwoPoolArb.sol](src/TwoPoolArb.sol) has one function, `roundTrip`:

1. move the caller's input token into the first pool,
2. swap, sending the output straight into the second pool (PF-7),
3. swap there, sending the result back to the caller,
4. revert if less came back than went in.

Step 4 is the whole point. A revert undoes everything the transaction did,
including both swaps. The caller never ends up holding the middle token.

The contract takes the input size as an argument. Working out the best size
is done before the transaction is sent, from the reserves, with the formula
from lesson 1. The test does that in `_bestInput`.

It is a lesson, not something to deploy: anyone can call it and it trusts
the pair addresses it is given.

## The three scenarios

Round trips here start and end in WETH, because WETH can be obtained on the
fork the same way as on mainnet, by wrapping ETH (PF-8).

1. **Inside the fee band.** On the untouched fork the gap is a few basis
   points. A 1 WETH round trip reverts, and the pool reserves and the
   trader's balance are exactly what they were.
2. **After a large trade.** A made-up account sells 5 WETH into the
   SushiSwap pool, which holds about 65 WETH. Lesson 2 showed that real gaps
   between these pools are rare and tiny, so the lesson makes its own. The
   round trip then succeeds, and the profit equals the off-chain prediction
   to the last unit. Inputs 10% smaller and 10% larger both earn less.
3. **Losing the race.** Two arbitrageurs computed the same trade. The first
   one lands and profits. The second one's identical transaction reverts.

## Observed on a fork of block 26499325

| | |
|---|---|
| Gap before the large trade | 2.72 bps |
| Large trade | 5 WETH for 7,877.15 USDC; worth 8,508.57 USDC at the Uniswap price |
| Gap after it | -1,381.68 bps |
| Best input | 4.406347 WETH |
| Predicted profit | 0.325846202858131579 WETH |
| Actual profit | 0.325846202858131579 WETH (553.51 USDC at the Uniswap price) |
| Profit at 90% / 110% of best input | 0.322791 / 0.322833 WETH |
| Gap after the round trip | -57.85 bps |
| Gas used by `roundTrip` | 156,185, plus the 21,000 every transaction pays |
| Scenario 1: 1 WETH would have returned | 0.978480 WETH |
| Scenario 3: second arbitrageur would have got back | 4.121683 WETH for 4.406347 in |

![The first trader after the sale gained about 0.326 WETH before gas. The trade inside the fee band and the late trade both reverted. Each left the trader's WETH balance unchanged.](figures/round-trip-outcomes.svg)

## Reading the result

- **The profit is the large trader's slippage.** The seller got 631.42 USDC
  less than the Uniswap price. The arbitrageur took 553.51 of it. The rest
  stayed in the pools as fees and as the gap that remains.
- **The round trip stops at the edge of the fee band, not at zero.** The gap
  ends at about 58 bps: past that point an extra unit of input costs more in
  fees than it earns.
- **Atomicity removes leg risk, not competition.** In scenario 3 the second
  arbitrageur would have lost 0.28 WETH had the swaps gone through. The
  revert reduced that to the gas of a failed transaction. On a real network
  that gas is still paid unless the transaction is sent in a way that drops
  it when it fails, which is lesson 5.
- **Gas.** Lessons 1 and 2 assumed 200,000 gas for a round trip. Measured
  here it is about 177,000 including the base 21,000.

## What this lesson does not show

- The trader here already owns the WETH it trades. Lesson 4 borrows it
  inside the same transaction.
- Nobody competes for the position right after the large trade. On a real
  network that position is what gets paid for.

## Offline checks

Regenerate the figure with `python3 lessons/03-atomic-arb/figures.py` and check it with `python3 -m unittest discover -s lessons/03-atomic-arb`.
