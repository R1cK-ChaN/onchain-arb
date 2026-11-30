# Lesson 5: paying for a place in the block

In Ethereum blocks 26527910..26527999, 33.7% of transactions in the first
three positions paid no priority fee, compared with 3.1% in later positions.
Across these 90 blocks, receipts show that fee recipients earned 1.0797 ETH
in priority fees.
Another 2.3984 ETH of net inflow remained after accounting for withdrawals
and the fees and transfers paid by the fee recipients themselves.

## Run it

From the repository root, run the report for the published window.

```bash
RPC_URL=https://rpc.mevblocker.io python3 lessons/05-paying-for-position/payments.py --blocks 90 --to-block 26527999
```

The script saves blocks, whole-block receipts and balances in
`data/blocks-26527910-26527999.json.gz` inside this lesson. Git ignores
the cache. A fresh run needs a free endpoint that still serves the historical
state. Once the cache exists, the same command runs offline.

For the measurement on 2026-11-30, `ethereum-rpc.publicnode.com` supplied
the blocks and receipts. Its `finalized` block already exceeded the end of
the window. PublicNode returned HTTP 403 for the opening balance of block
26527910. We read all opening and closing balances from `rpc.mevblocker.io`
at the block hashes supplied by PublicNode.

## What it does

For each block, read the fee recipient's balance at its parent and at the
block itself. Multicall3 batches balance reads that share a block hash
(PF-22). One call to `eth_getBlockReceipts` per block supplies the receipts
for computing priority fees (PF-6). The block lists withdrawals to the
recipient (PF-10). All terms are in integer wei.
The script rejects a block if the receipts' gas use does not add up to the
header's `gasUsed`, or if any effective gas price is below the block's base fee.

```
residual = closing balance - opening balance - priority fees - withdrawals
           + fees paid by the recipient + value sent by the recipient
```

Fees paid by the recipient include execution and blob fees on its own
transactions, even when execution reverts (PF-6). Value sent counts only
successful top-level transfers to other addresses (PF-123). This includes
the endowment of a newly created contract. The script also totals the
execution and blob base fees burned across all transactions.

The residual measures the net ETH flow left after those adjustments. For
example, suppose a contract receives 5 ETH and sends 3 ETH in an internal
call. With no other flows, its residual is 2 ETH, and its top-level value
sent is 0 ETH. An ordinary transfer to the recipient also enters the
residual. A zero can mean no such flows or flows that cancelled out.

Within each block, compare the first three transactions with the rest.
Count zero priority fees in each group and compare the priority fee per gas
of each pair of neighbours. Protocol sources are in the
[fact registry](../../docs/protocol-facts.md).

## Observed on blocks 26527910..26527999

The 90 consecutive finalized blocks contained 27,784 transactions, from
11:51:59 to 12:09:47 UTC on 2026-11-30. ETH amounts are rounded to four
decimal places. Percentages use the original wei amounts or counts.

| Across the 90 blocks | ETH |
|---|---:|
| Execution and blob base fees burned | 0.6302 |
| Priority fees | 1.0797 |
| Adjusted balance residual | 2.3984 |
| Priority fees + residual | 3.4781 |
| Value sent by recipients to other addresses in their own transactions | 1.7856 |

- The 229 blob transactions burned 1,168,649,047,506,944 wei in blob fees.
  None was signed by its block's fee recipient. These fees enter the burn
  total. They add nothing to the recipients' own fees in this window.
- The residual was positive in 83 blocks, zero in 7 and negative in 0.
  It accounted for 69.0% of priority fees plus residual across the window.
- Recipients sent ETH to other addresses in 83 of the 90 blocks. This value
  was 51.3% of priority fees plus residual. The largest destination,
  `0xfeeeeee44046c3f61a8cc081e0918ef0de0a7ffc`, received 1.6004 ETH,
  or 89.6% of the 1.7856 ETH sent.
- The most frequent fee recipient, `0x4838b106fce9647bdf1e7877bf73ce8b0bad5f97`,
  appeared in 54 of the 90 blocks. Its first block, 26527910, had the
  self-declared `extraData` text `Titan (titanbuilder.xyz)`.

| Position in each of the 90 blocks | Zero priority fee | All transactions | Share |
|---|---:|---:|---:|
| First three | 91 | 270 | 33.7% |
| All later positions | 842 | 27,514 | 3.1% |

The 91 zero-tip transactions in the first three positions came from 17
sender addresses. The three most frequent sent 25, 24 and 21 of them.
In 22,206 of 27,694 adjacent pairs (80.2%), the earlier transaction paid
at least as much priority fee per gas as the later one.

![In blocks 26527910–26527999, the adjusted balance residual was 69.0% of priority fees plus residual. Zero priority fees occurred in 33.7% of the first three positions and 3.1% of later positions.](figures/payments-and-position.svg)

## Reading the result

Across blocks 26527910..26527999, subtracting priority fees from the fee
recipients' balance changes leaves 0.6115 ETH. That difference already
reflects ETH the recipients spent. Adding back their own fees and outgoing
value gives an adjusted residual of 2.3984 ETH. The full calculation in wei
shows where the difference comes from.

| Across the 90 blocks | Wei |
|---|---:|
| Closing balances minus opening balances | 1,691,281,075,394,597,161 |
| Subtract priority fees | −1,079,743,694,734,015,683 |
| Subtract withdrawals to the recipients | 0 |
| Add fees paid by the recipients | 1,197,481,050,077,939 |
| Add value sent to other addresses | 1,785,625,027,757,059,582 |
| Adjusted balance residual | 2,398,359,889,467,718,999 |

In these 90 blocks, zero-tip transactions were more common in the first
three positions. Most neighbouring pairs were already in descending tip
order or tied. Sorting by tip per gas would reverse each pair in which
the later transaction paid a higher tip per gas.

A direct transfer to `block.coinbase` is one way a Flashbots bundle can pay
for inclusion (PF-12). If a disallowed revert prevents inclusion, the
excluded bundle incurs no on-chain gas charge. A bundle may allow a named
transaction to revert. If included, that transaction still pays for gas
used (PF-6, PF-12).

## What this lesson cannot tell

- In blocks 26527910..26527999, balance snapshots give a net flow for each
  recipient. Tracing the internal transfers behind that flow would require
  execution traces. We did not read them.
- A block's `miner` gives the fee recipient and `extraData` can contain a
  self-declared label (PF-82). Address counts and labels cannot identify
  the builder or show whether a validator built locally (PF-11). We did not
  check relay records, destination code or address ownership.
- Outgoing ETH can come from an opening balance. Neither the 2.3984 ETH
  residual nor the zero-tip counts reveal who bought a position, what it
  cost, or how much a builder earned in these 90 blocks.

## Offline checks

From this lesson's directory, replay the saved window with the command
below. It prints the report, then the exact balance calculation and the
counts used in the text. The cache must already exist.

```bash
python3 -B - --blocks 90 --to-block 26527999 <<'PYTHON'
import gzip
import json
from datetime import datetime, timezone
from payments import DATA, account_block, eth, main, position_stats

with gzip.open(DATA / "blocks-26527910-26527999.json.gz", "rt") as saved:
    main()
    rows = json.load(saved)
blocks = [account_block(*row) for row in rows]
change = sum(after - before for _, _, before, after in rows)
tips = sum(b["priority"] for b in blocks)
sent = sum(b["passed_on"] for b in blocks)
residual = sum(b["residual"] for b in blocks)
withdrawals = own_fees = blobs = own_blobs = 0
for block, receipts, _, _ in rows:
    recipient = block["miner"].lower()
    for w in block["withdrawals"]:
        if w["address"].lower() == recipient:
            withdrawals += int(w["amount"], 16) * 10**9
    for r in receipts:
        blob_gas = int(r.get("blobGasUsed") or "0x0", 16)
        blobs += blob_gas > 0
        if r["from"].lower() == recipient:
            own_blobs += blob_gas > 0
            own_fees += int(r["gasUsed"], 16) * int(r["effectiveGasPrice"], 16)
            own_fees += blob_gas * int(r.get("blobGasPrice") or "0x0", 16)
assert change - tips - withdrawals + own_fees + sent == residual
for label, amount in zip(("balance change", "less priority fees", "less withdrawals",
                          "own fees", "outgoing value", "residual"),
                         (change, -tips, -withdrawals, own_fees, sent, residual)):
    print(f"{label}: {amount:,} wei")
print("Balance change minus tips:", eth(change - tips), "ETH")
print("Blob transactions:", blobs, "signed by the recipient:", own_blobs)
print("Distinct senders with zero tips in the first three:", len(position_stats(blocks)[-1]))
for block, *_ in (rows[0], rows[-1]):
    print(datetime.fromtimestamp(int(block["timestamp"], 16), timezone.utc).isoformat())
PYTHON
```

From the repository root, run the tests and regenerate the figure.

```bash
python3 -B -m unittest discover -s lessons/05-paying-for-position
python3 -B lessons/05-paying-for-position/figures.py
```
