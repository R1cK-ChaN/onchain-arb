# Lesson 5: paying for a place in the block

In Ethereum blocks 26527910..26527999, 33.7% of transactions in the first
three positions paid no priority fee, compared with 3.1% in later positions.
Across these 90 blocks, receipts show that fee recipients earned 1.0797 ETH
in priority fees.
Another 2.3984 ETH of net inflow remained after accounting for withdrawals
and the fees and transfers paid by the fee recipients themselves.

## Run it

From the repository root, read the published window and save its report and figure.

```bash
L=lessons/05-paying-for-position
mkdir -p "$L/data"
export RPC_URL=https://ethereum-rpc.publicnode.com STATE_RPC_URL=https://rpc.mevblocker.io/archive
python3 -B "$L/payments.py" --blocks 90 --to-block 26527999 --check-finalized \
    --figure "$L/data/online.svg" > "$L/data/online.txt"
```

Under `data/26527910-26527999/rpc/`, each provider and request has its own
directory. The gzip files preserve the exact HTTP response bodies. Each
`request.json` records the host, RPC method and parameters, UTC time,
attempt number, HTTP status, any `Retry-After` header and the response
digest. A timeout before a response has no status or body. Run the same
command to resume using the completed block, receipt and balance reads.
Git ignores the evidence directory.

For the measurement on 2026-11-30, `ethereum-rpc.publicnode.com` supplied
the blocks and receipts. Its `finalized` block already exceeded the end of
the window. PublicNode returned HTTP 403 for the opening balance of block
26527910. We read all opening and closing balances from `rpc.mevblocker.io`
at the block hashes supplied by PublicNode.

On 2026-12-01 UTC we started with an empty evidence directory and read
blocks 26527910..26527999 again. PublicNode supplied 90 full blocks and
90 whole-block receipt lists. MEV Blocker supplied 91 Multicall3 balance
batches pinned by block hash. Three balance requests timed out before a
reply and succeeded on retry. Across the collection and a second check of
the finalized head, 276 attempts yielded 273 HTTP 200 responses. Both
finalized reads returned block 26534840. Each kind of input came from
one provider.

The earlier cache held 271 decoded results and a finalized header summary.
All 271 results matched the new replies after decoding. Only the new
recording preserves the HTTP bodies and attempt histories. We checked all
89 parent links and matched all 27,784 receipts to their transaction hashes,
senders and positions. Every published amount, count, percentage, timestamp,
address and block label matched. With networking disabled, the report and
the figure matched their online copies byte for byte. The figure also
matched the published SVG.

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

From the repository root, run the following commands with the saved evidence
installed. Replay rechecks the raw replies and prints the exact balance
calculation. It draws the SVG from the same measured amounts and counts.

```bash
L=lessons/05-paying-for-position
export RPC_URL=https://ethereum-rpc.publicnode.com STATE_RPC_URL=https://rpc.mevblocker.io/archive
python3 -B "$L/payments.py" --blocks 90 --to-block 26527999 --check-finalized \
    --offline --figure "$L/data/offline.svg" > "$L/data/offline.txt"
cmp "$L/data/online.txt" "$L/data/offline.txt"
cmp "$L/data/online.svg" "$L/data/offline.svg"
cmp "$L/figures/payments-and-position.svg" "$L/data/offline.svg"
```

`sh lessons/05-paying-for-position/data/replay.sh` runs the replay and all three
comparisons. The tests also run from a clean checkout with hand-made inputs.

```bash
python3 -B -m unittest discover -s lessons/05-paying-for-position
```
