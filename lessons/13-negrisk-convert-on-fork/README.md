# Lesson 13: converting NO shares on a Polygon fork

Lesson 8 priced a basket with one YES share of every outcome. Could a holder
actually make that basket from one pUSD? This lesson splits pUSD, converts
the NO and checks the holder's balance of every outcome token on a local
Polygon fork.

## Run it

From the repository root, run the selector and then the fork test.

```bash
cd lessons/13-negrisk-convert-on-fork
python3 pick_event.py
~/.foundry/bin/forge test -j 1 -vv
```

The selector saves its result in `data/candidates.json`. With no arguments,
it reuses the file if present. Use `--refresh` alone for a new sample.
With an event ID and block, the selector reuses the file if both match.
The example below adds `--refresh` to fetch that event's identifiers from
Gamma again. The fork test checks them against the specified block.
When fetching from Gamma, both discovery and lookup by ID require the
`negRiskAugmented` field to be explicitly `false`. Looking up one event
by ID does not reproduce the original volume ranking.

```bash
python3 pick_event.py --refresh --event-id 770450 --block 98218571
```

The selector uses PublicNode for block headers. The fork uses Tenderly's
free Polygon RPC for historical state. In the earlier run at block 98215913,
PublicNode returned HTTP 403 on the historical account read. Set `RPC_URL`
to use another public Polygon endpoint. Foundry runs the state changes
inside the test process.

## What it does

1. Read one page of 50 open events from Gamma in descending order of
   24-hour volume (PF-14, PF-18). Take the first non-augmented CTF
   negative-risk event with three to eight consecutive questions, all open
   for orders. If a question's token IDs do not decode to a two-element
   array, try the next event. Save the event ID, market ID, questions, token
   IDs and finalized Polygon block. The two data sources have separate timestamps.
2. Fork the saved block and verify its hash. Compare Gamma's question
   count and every condition, YES and NO ID with the Neg Risk Adapter
   (PF-39). Check that all the conditions are unresolved. Read the event's
   conversion fee in basis points (PF-40).
3. Impersonate a USDC.e holder on the fork, fund the test account and wrap
   the USDC.e into pUSD through the collateral onramp. Split one pUSD for
   the first question through the CTF collateral adapter. Check that its
   YES and NO each appeared. Convert the NO and check every YES, every NO
   and the pUSD balance.
4. Start again from the same block. Split one pUSD in each of two questions.
   Convert both NO shares in a single call and measure the collateral
   returned to the holder. The contract addresses and the pUSD route
   for CTF events are in [PF-38](../../docs/protocol-facts.md#pf-38).

## Observed at Polygon block 98218571

On 2026-11-30 at 10:09:01 UTC the selector found “Fed Decision in
December?” (Gamma event `770450`). Gamma marked all five markets `v1`.
At 10:08:58 UTC, the timestamp of the pinned block, the CTF Neg Risk
Adapter matched all five condition IDs and all ten outcome token IDs.
The event was undetermined and every condition was unresolved. The
adapter returned **0 bps** from `getFeeBips` for this event.

| On the fork, in shares and pUSD | One NO converted | Two NOs converted |
|---|---:|---:|
| pUSD split | 1 | 2 |
| YES shares kept from the splits | 1 on the first outcome | 1 each on the first two |
| YES shares received on conversion | 1 on each of the other 4 | 1 on each of the other 3 |
| Final NO balance across all outcomes | 0 | 0 |
| pUSD returned by the conversion | 0 | 1 |

The first two outcomes were cuts of at least 50 basis points and of
exactly 25 basis points. The other three were no change, a 25-basis-point
increase and an increase of at least 50 basis points. Every final YES
balance was exactly 1,000,000 base units in both runs.

![At Polygon block 98218571, both fork runs ended with one YES share on each of the five outcomes. Converting one NO returned 0 pUSD, and converting two NOs returned 1 pUSD.](figures/yes-basket.svg)

| Gas at block 98218571 | One NO converted | Two NOs converted |
|---|---:|---:|
| Split calls | 412,597 | 727,390 |
| Convert call | 879,095 | 809,648 |
| **Split plus convert** | **1,291,692** | **1,537,038** |

Each column is a separate run starting with two pUSD. The single split
leaves one pUSD unspent. For each adapter call the test subtracts
`gasleft()` after the call from its value before the call. The calls in a
column share warm accounts and storage.
Funding, approvals and balance checks are outside the measured intervals.
The figures exclude transaction intrinsic gas and precede storage refunds.

## Reading the result

The split produced the first YES and its matching NO. Converting that NO
filled in the other four YES balances at no loss of shares. Lesson 8 priced
baskets of this kind. Its [published results](../08-outcome-sum/README.md)
do not identify event `770450`.
Selling these five shares would require a buyer for each and would incur
any applicable trading fees (PF-16).

The two-NO case explains the collateral return. If either of the first two
outcomes wins, one of their NOs pays out. If any of the other three wins,
both NOs pay out. One pUSD now plus a YES on each of the other three has
the same payout in every case. Starting with two splits therefore leaves
the same five-share basket and returns the second pUSD.

## What this lesson cannot tell

The fork covers one open event at one block. It does not test Protocol V2,
a positive conversion fee, later outcomes in an augmented event, or an event
with a resolved question. It does not place orders or measure the sale
proceeds of the YES basket.

The fork checked the block hash and all five questions at block 98218571.
The original RPC batch, HTTP headers and Gamma page are unavailable for
replay. We cannot tell whether the batch repeated a response ID, whether
a 429 response used an HTTP-date in `Retry-After`, or whether Gamma
explicitly marked event `770450` as non-augmented.

## Offline checks

Run these in the lesson directory with Solidity 0.8.30 installed. The
rounding test checks the expected balance used by the fork assertions.
For 19,999 base units at 1 bp, the fee rounds down to 1 unit and the holder
keeps 19,998. Rounding the fee to the nearest unit would leave 19,997.

```bash
python3 -m unittest discover
~/.foundry/bin/forge fmt --check
~/.foundry/bin/forge build --offline
~/.foundry/bin/forge test --offline --match-contract FeeRoundingTest -vv
```

Regenerate the figure in the lesson directory with `python3 figures.py`.
