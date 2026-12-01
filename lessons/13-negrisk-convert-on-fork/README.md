# Lesson 13: converting NO shares on a Polygon fork

Lesson 8 priced a basket with one YES share of every outcome. Could a holder
actually make that basket from one pUSD? This lesson splits pUSD, converts
the NO and checks the holder's balance of every outcome token on a local
Polygon fork.

## Run it

To repeat the published measurements, start at the repository root. Install
Foundry and Solidity 0.8.30 first.

```bash
cd lessons/13-negrisk-convert-on-fork
mkdir -p data
python3 pick_event.py --event-id 770450 --block 98218571 --data-dir data/pinned \
  --output data/candidates.json > data/pinned-online.txt
python3 check_state.py > data/state-online.json
python3 fork_run.py > data/fork-online.json
python3 figures.py --offline --candidate data/candidates.json \
  --fork-result data/fork-online.json --output data/yes-basket-online.svg
```

The selector looks up the event by ID on Gamma and reads the Polygon header
from PublicNode. `check_state.py` batches the contract reads with Multicall3
at that block hash (PF-22). `fork_run.py` uses Tenderly's public Polygon
RPC. Forge reads the pinned state through a read-only loopback server with
Foundry's storage cache disabled. Both conversions run inside the Forge
test process. They produce call traces and gas logs. There are no transaction
sends, hashes or receipts for these calls.

To select from the current volume ranking, run
`python3 pick_event.py --data-dir data/discovery`. Both selection modes
require Gamma to mark `negRiskAugmented` explicitly `false`. Rerunning a command reuses
its recorded replies. Add `--refresh` to the selector to start a new sample.
Use a separate data directory to keep a dated sample available for replay.
The selector and state check accept `--rpc-url`. The fork runner lists its
public archive providers under `--help`. In the earlier run at block
98215913, PublicNode returned HTTP 403 for historical account state.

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

On 2026-12-01 UTC we started with an empty lesson cache. Gamma's lookup
returned event `770450` and the same five `v1` questions in adapter order.
PublicNode returned block 98218571 with timestamp 2026-11-30 10:08:58 UTC
and hash `0xff0784834459ddd87bbf6866ad05895d3effa779786e4218124d75c73381282e`.
One hash-pinned call to Tenderly returned the five condition IDs, ten token
IDs, five zero payout denominators, an undetermined event and a fee of 0 bps.
The fork used the same state provider. Both traces reproduced every
published balance and all six gas values. The SVG regenerated from those
balances and the five question labels matched the published file byte for byte.

The earlier lesson data directory was absent. A Foundry cache from
2026-11-30 survived outside the lesson. After the rerun, we compared its
decoded state with the fresh replies. The block hash, code, nonce and balance
of all 13 accounts, and all 79 storage slots matched. The original
2026-11-30 10:09:01 UTC Gamma page and request records are missing.
A lookup by ID recovers the identifiers. It cannot establish the old ranking, open-order flags, or the value of `negRiskAugmented` in the
original reply. The old batch's response IDs and retry headers are also
unknown.

## Offline checks

From the repository root, run the following with the evidence installed.
The script rebuilds both selections, the state and fork reports, and the SVG
in `data/replayed/`. It compares each output with the saved online result.

```bash
sh lessons/13-negrisk-convert-on-fork/data/replay.sh
```

The individual commands below run in the lesson directory with Python 3.
They read the saved HTTP bodies and the original Forge JSON, including both
tests' logs and traces. They check the reads, split and convert calls, and
per-outcome balances without a node or network connection.

```bash
mkdir -p data/replayed
python3 pick_event.py --offline --event-id 770450 --block 98218571 --data-dir data/pinned \
  --output data/replayed/candidates.json
python3 check_state.py --offline --candidate data/replayed/candidates.json
python3 fork_run.py --offline --candidate data/replayed/candidates.json > data/replayed/fork.json
python3 figures.py --offline --candidate data/replayed/candidates.json \
  --fork-result data/replayed/fork.json --output data/replayed/yes-basket.svg
python3 pick_event.py --offline --data-dir data/discovery --output data/replayed/discovery.json
```

**Separate discovery sample, 2026-12-01 UTC.** We requested the same page
of 50 open events ordered by 24-hour volume. At 10:39:17 UTC event
`770450` was first on the page and met the selector's checks. All five
markets were `v1`, and Gamma marked the event non-augmented. PublicNode's
finalized block was 98277380 (10:39:14 UTC). The raw page and header are in
`data/discovery/requests/`.

Across the dated sample and the historical checks, 99 public HTTP requests
succeeded on their first attempt. Two went to Gamma, two to PublicNode and
95 to Tenderly, including 94 for the fork. Each `request.json` identifies
the provider, request, UTC times, attempt, status, content encoding,
`Retry-After` and body checksum. The adjacent `.body` file holds the exact
response bytes. `data/fork/forge.json.gz` holds the test output and
`data/fork/manifest.json` identifies the reads used. File-only replay
reproduced the online outputs byte for byte.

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
