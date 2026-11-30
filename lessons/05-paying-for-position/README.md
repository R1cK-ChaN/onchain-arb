# Lesson 5: paying for a place in the block

Lessons 3 and 4 showed why transaction order matters to an arbitrage trade.
Here we ask two questions. How much of a fee recipient's balance change can
we explain from receipts? How often do transactions with no priority fee
appear near the start of a block?

## Run it

```bash
python3 lessons/05-paying-for-position/payments.py --blocks 16
```

This reads 16 blocks from the free Ethereum endpoint at
`ethereum-rpc.publicnode.com`. The window ends two blocks below the head
read at startup. Omitting `--blocks` uses the default of 60. To repeat the
window reported below, name its last block.

```bash
python3 lessons/05-paying-for-position/payments.py --blocks 16 --to-block 26527309
```

The script saves blocks, receipts and balances in the lesson's ignored
`data/` directory. A cached window replays offline. For an uncached window,
the endpoint must still serve the requested state.
On 2026-11-30, PublicNode returned HTTP 403 for a historical balance read
in the reported window. The replay used PublicNode blocks and receipts
and balances from `rpc.mevblocker.io` at the same block hashes.

## What it does

For each block, read the fee recipient's balance at its parent and at the
block itself. Multicall3 batches balance reads that share a block hash
(PF-22). The receipts give the priority fees (PF-6), and the block lists
withdrawals to the recipient (PF-10). All terms are in integer wei.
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

## Observed on blocks 26527294..26527309

The 16 consecutive blocks contained 4,325 transactions. Percentages use
the unrounded amounts or counts for this window.

| Across the 16 blocks | ETH |
|---|---:|
| Execution and blob base fees burned | 0.1010 |
| Priority fees | 0.1462 |
| Adjusted balance residual | 0.0807 |
| Priority fees + residual | 0.2269 |
| Value sent by recipients to other addresses in their own transactions | 0.1185 |

- The 40 blob transactions accounted for 172,387,468,050,432 wei in blob
  fees. None was signed by its block's fee recipient, so including the blob
  fees increased the burn total and left the residual unchanged in this
  window.
- The residual was positive in 11 blocks, exactly zero in 5 and negative
  in 0. It was 35.6% of priority fees plus residual across the window.
- Recipients sent ETH to other addresses in 11 of the 16 blocks. This value
  was 52.2% of priority fees plus residual. One destination,
  `0xfeeeeee44046c3f61a8cc081e0918ef0de0a7ffc`, received 0.1171 ETH,
  or 98.8% of the 0.1185 ETH sent.
- The most frequent fee recipient, `0x4838b106fce9647bdf1e7877bf73ce8b0bad5f97`,
  appeared in 6 of 16 blocks. Block 26527296, the first of those six, had
  the self-declared `extraData` text `Titan (titanbuilder.xyz)`.

| Position in each of the 16 blocks | Zero priority fee | All transactions | Share |
|---|---:|---:|---:|
| First three | 10 | 48 | 20.8% |
| All later positions | 113 | 4,277 | 2.6% |

Seven sender addresses accounted for the 10 zero-tip transactions in the
first three positions. One sent three, another sent two and five sent one
each. In 3,482 of 4,309 adjacent pairs (80.8%), the earlier transaction
paid at least as much priority fee per gas as the later one.

![In blocks 26527294–26527309, the adjusted balance residual was 35.6% of priority fees plus residual. Zero priority fees occurred in 20.8% of the first three positions and 2.6% of later positions.](figures/payments-and-position.svg)

## Reading the result

Across blocks 26527294..26527309, fee recipients' balances rose by a total
of 0.1082 ETH. Subtracting 0.1462 ETH in priority fees leaves −0.0380 ETH.
The recipients received no withdrawals. Adding back 0.0002 ETH in fees
they paid and 0.1185 ETH they sent gives an adjusted residual of 0.0807 ETH.

In those 16 blocks, zero-tip transactions appeared more often near the start,
and some later transactions paid a higher tip per gas than their neighbour
immediately before them. Sorting by descending tip per gas would produce a
different order. Neither the balance calculation nor the ordering identifies
a buyer or the price of a position.

A direct transfer to `block.coinbase` is one way a Flashbots bundle can pay
for inclusion (PF-12). If a disallowed revert prevents inclusion, the
excluded bundle incurs no on-chain gas charge. A bundle may allow a named
transaction to revert. If included, that transaction still pays for gas
used (PF-6, PF-12).

The previous report for blocks 26499312..26499401 put the largest recipient
at 57 of 90 blocks and outgoing value at 78.9% of priority fees plus the
old remainder. In blocks 26527294..26527309 the largest recipient appeared
in 6 of 16, and the outgoing ratio was 52.2%. The old window was not
replayed, so the difference cannot be attributed to the accounting fix.

## What this lesson cannot tell

- Balances and receipts do not link the residual to a particular transaction
  or show the gross internal transfers. We did not read execution traces.
- The block's `miner` gives the fee recipient, and `extraData` can contain
  a self-declared label (PF-82). These fields do not identify who built the
  block or whether a validator built it locally (PF-11). Sender
  counts do not establish an arrangement with a builder. We did not check
  relay records, destination code or address ownership.
- Outgoing value can come from an opening balance. These 16 blocks do not
  establish a builder's earnings or the usual price of a position.

## Offline checks

```bash
python3 -B -m unittest discover -s lessons/05-paying-for-position
```

For blocks 26527294..26527309, the saved totals reproduce the adjusted
balance residual. The raw receipts and RPC responses were unavailable for
this audit. We could not check individual gas prices, compare receipt gas
totals with block headers, or recover response IDs and rate-limit replies.
The smallest percentage published for this window was 2.6% (113 of 4,277
later transactions), above the formatter's `<0.1%` threshold.

Regenerate the figure with `python3 lessons/05-paying-for-position/figures.py`.
