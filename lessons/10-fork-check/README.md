# Lesson 10: executing the long-tail round trips

Lesson 9 found 28 pairs whose round trip gains after gas by the swap formula,
all of them standing for days or years. It could not say why nobody takes
them. This lesson executes all 28, on a local copy of Ethereum mainnet at the
block the census read, and watches what each token does.

Nothing here reaches a live network. The fork exists only in the test
process, and the WETH it trades is wrapped from conjured ETH.

## Run it

Needs [Foundry](https://getfoundry.sh) and the candidates file that lesson 9
writes. Run both from the repository root:

```bash
python3 lessons/09-long-tail-census/census.py --save lessons/10-fork-check/data/candidates.json
```

```bash
~/.foundry/bin/forge test --root lessons/10-fork-check -vv
```

The file names the block, and the test forks that block. It is not committed
(`data/` is ignored). The first run fetches the state it needs from the
public endpoint and takes about two minutes; later runs at the same block
take seconds.

This is the one lesson that does not run on its own. The candidates are the
census's output, and repeating the census here would be lesson 9 again.

## The probe

[src/RoundTripProbe.sol](src/RoundTripProbe.sol) is the round trip of lesson
3 taken apart into two calls, each reporting what the token did.

- `buy` pays WETH into the pool where the token is cheaper and has that pool
  send the token to the other pool. It reports the amount the pool was asked
  to send and the amount by which the other pool's balance grew.
- `sell` has the other pool swap whatever token it holds above its reserve
  (PF-7) for WETH, and reports that amount and the WETH that came back.

A pair does not ask a token how much moved. It reads its own balance
afterwards (PF-23). So a token that delivers less than it was told to, or
that changes balances by itself, makes the second pool count something other
than what the first pool sent.

## What the test does

1. **Checks the probe on USDC.** After a made-up large trade opens a gap, as
   in lesson 3, the probe must return the formula's profit to the last unit,
   with every token arriving. Otherwise its readings mean nothing.
2. **Checks the fork against the census.** For each candidate the formula is
   evaluated on the fork's reserves and must equal the census's number.
3. **Tries each round trip pool to pool**, at the input the census computed.
4. **If the buy reverts, tries the longer route**: the pool sends the token
   to the probe, which passes it on to the second pool.
5. **If that reverts too, tries a buy a thousand times smaller**, to tell a
   limit on size from a token that will not leave at all.

Every attempt is undone before the next one.

## Observed on a fork of block 26499575

The USDC control: predicted and actual profit both 0.332235269946120307 WETH.
All 28 candidates matched the census.

| Outcome | Pairs | Predicted gain (WETH) | Actual |
|---|---|---|---|
| As predicted | 0 | | |
| Some other gain | 0 | | |
| Completes at a loss | 5 | 0.002629 | -0.000663 WETH in all |
| The buy reverts | 21 | 2.320832 | nothing happens |
| The sell reverts | 2 | 0.120121 | nothing happens |

![On the fork of block 26,499,575, 21 buys and 2 sells reverted. The other 5 of the 28 candidate pairs completed the round trip and lost WETH before gas.](figures/round-trip-outcomes.svg)

What stopped each one:

| | Pairs |
|---|---|
| The pool cannot send the token to anyone: `UniswapV2: TRANSFER_FAILED` on both routes and at a thousandth of the size | 16 |
| The token leaves the pool but will not move on into the second pool | 4 |
| The token's own error; its balance in the pool reads 0% of the pool's reserve | 1 |
| Sell reverts: nothing arrived at the second pool | 1 |
| Sell reverts: the second pool's balance would not fit (`UniswapV2: OVERFLOW`) | 1 |
| Completes, but 1%, 9% and 78% of the tokens sent arrived | 3 |
| Completes, but the second pool's balance moved by an amount unrelated to what was sent | 2 |

- The largest candidate, 2.27 WETH by the formula (3,870 USDC), is one of
  the 16: the pool that holds the token cannot be made to pay it out.
- One of the four in the second row went through at a thousandth of the
  size. None of the other 20 buys did.
- Had all five completing round trips been sent, they would have lost
  0.000663 WETH, about 1.13 USDC, before gas.

## Reading the result

- **None of the 28 was real.** The census's 4,164 USDC is the value of
  reserves that cannot be traded the way the formula assumes.
- **The reserves are a record, and the token decides.** A pair stores two
  numbers and trusts the token to move when told. Most of these tokens do
  not move. The pair has no way to show that: `getReserves()` looks the same
  for a token that can be withdrawn and for one that cannot.
- **A gap that stands is a gap that cannot be taken.** Lesson 9 inferred
  this from the age of the gaps. Here it is checked directly, and it held
  for every one of them.
- **Atomicity is what makes looking safe.** 23 of the 28 revert, which on a
  real network would cost the gas of a failed transaction and nothing else
  (lesson 3). The five that complete are the dangerous kind: they go through
  and return less than went in. The round trip of lesson 3 reverts on a
  loss, so they too would have cost only gas. A buy followed by a separate
  sell would have lost the money.
- **Simulation is the filter.** Reserves and the formula cost one read and
  find candidates. Executing on a fork costs a few seconds and removes all
  of them. Anyone doing this for real runs the second step before sending
  anything, which is why these gaps were still there to be counted.

## What this lesson cannot tell

- **Why each token refuses.** The pair hides the token's revert message
  (PF-23). Whether a token is paused, restricts who may receive it, or was
  written to trap buyers was not looked into.
- **Other sizes and routes.** Each round trip was tried at the census's
  input, by two routes, and the buy once more at a thousandth of the size.
  A gain at some size in between is not ruled out for the four tokens that
  do leave their pool.
- **Other blocks.** One block. A token that is stuck today may have traded
  before, or may trade again.
- **Other venues.** The same limits as lesson 9: two exchanges, pairs
  against WETH, one chain.

## The candidates file

```json
{"block": 26499575, "tokens": ["0x..."], "inputs": ["..."], "predicted": ["..."]}
```

`inputs` and `predicted` are WETH amounts in wei, as decimal strings.
`CANDIDATES` sets another path and `RPC_URL` another endpoint.

## Offline checks

Regenerate the figure with `python3 lessons/10-fork-check/figures.py` and check it with `python3 -m unittest discover -s lessons/10-fork-check`.
