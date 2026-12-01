# Lesson 27: paying the builder from profit

Lesson 5 found ETH in the fee recipient's balance that priority fees could
not explain. Here we make one such payment on a fork. A searcher offers a
share of its profit. Changing which searcher goes first changes who earns
the profit and how much ETH reaches the fee recipient.

## Run it

From the repository root, with Python 3 and Foundry (`forge`, `cast` and
`anvil`, tested with 1.10.0):

```bash
python3 lessons/27-paying-the-builder-from-profit/measure.py
```

The first run reads Ethereum block **26499325** from the free dRPC endpoint.
On 2026-11-30 dRPC served this block without an account. The PublicNode
endpoint used in lesson 3 required a token for the same archive read.
The program batches the two pool reserve reads with Multicall3 (PF-22). Foundry also
needs account code and storage to execute the swaps. Those pinned reads are
cached under `data/`. On HTTP 429, retries honor `Retry-After` in seconds or
as an HTTP date. The cache accepts results with the requested RPC ID and
checks each block header against the pinned height and hash. A missing or
mismatched header is fetched again on the next online request.
The program runs the Forge tests, then mines the transactions through a
private socket on its own Anvil fork. It saves the three orderings in
`data/local-blocks.json` and the two floor checks in `data/floor-blocks.json`.
Each file contains the local blocks, receipts and fee recipient balances.
Git ignores `data/`.

## What it does

A local trader wraps 5 ETH (PF-8) and sells the 5 WETH into the SushiSwap
USDC/WETH pair. Alice and Bob both see the resulting gap. Each plans to
send 4.4 WETH through Uniswap V2 and back through SushiSwap, as in
lesson 3 (PF-1, PF-3, PF-4, PF-7). [PF-103](../../docs/protocol-facts.md#pf-103)
lists both pair addresses. The searchers differ only in the share they offer.

`roundTrip(amountIn, shareBps, floor)` measures the WETH that arrived from
the second swap. It subtracts the input to get gross profit. WETH already
in the contract is excluded. For a gain, it splits integer wei as follows:

```text
payment = gross * shareBps // 10_000
kept    = gross - payment
```

The caller gets its principal and `kept` in WETH. The contract unwraps
`payment` and sends that much ETH to `block.coinbase` in the same call
(PF-109, PF-12). Both swaps revert if the trade breaks even or loses
WETH, if the caller keeps less than the floor, or if the recipient rejects
the ETH payment. The floor is in WETH wei after the bid and before gas.
[Round-trip contract](src/ProfitBid.sol).

To measure the payment from the outside, the test restores the same local
parent and mines each order in its own child block. It sets the fee
recipient to `0x00000000000000000000000000000000000fee27`. Both attempts
are included so the second also creates a receipt. Priority fees come from
the two receipts. The recipient sends no transactions and receives no
withdrawals in any of these children, so lesson 5's calculation reduces to
the following (PF-6, PF-10).

```text
priority  = sum(gasUsed * (effectiveGasPrice - block.baseFeePerGas))
remainder = recipientBalance(child) - recipientBalance(parent) - priority
```

## Observed on a fork of block 26499325

On the untouched fork, 4.4 WETH would have returned
4.091702291730446172 WETH. The call reverted with no direct payment. After the
local sale, the same input earned **0.325845573456188517 WETH** before the
bid and gas. After either winner traded, the second searcher's 4.4 WETH
would have returned only 4.116919752749864180 WETH. Its call reverted too.

The rows are three versions of **local block 26499332**, each mined on
local parent **26499331**. Both searchers set their floor to zero in all
three rows. Each transaction pays a 1 gwei priority fee per gas, with a
1 gwei base fee. All amounts in the table are in wei.

| Order and share offered | WETH kept (wei) | ETH balance gain (wei) | Priority fees (wei) | Remainder (wei) |
|---|---:|---:|---:|---:|
| Bob 0%, then Alice 25% | 325,845,573,456,188,517 | 315,211,000,000,000 | 315,211,000,000,000 | 0 |
| Alice 25%, then Bob 75% | 244,384,180,092,141,388 | 81,793,081,364,047,129 | 331,688,000,000,000 | 81,461,393,364,047,129 |
| Bob 75%, then Alice 25% | 81,461,393,364,047,130 | 244,715,868,092,141,387 | 331,688,000,000,000 | 244,384,180,092,141,387 |

![With a zero floor in three versions of local block 26499332, only the first searcher earned the profit. Bob's 0% bid paid the fee recipient nothing directly. Alice's 25% bid paid about a quarter of the profit, and Bob's 75% bid paid about three quarters.](figures/profit-split.svg)

Bob's successful transaction used **155,008 gas** with a zero bid and
**171,485 gas** with a 75% bid. Paying added **16,477 gas** on this fork.
These are whole-receipt figures for the same contract, sender and starting state.
They include the change in calldata and the transfer to an already-funded
address with no code. The second transaction used **160,203 gas** in each
child in the table.

In the Forge test, Alice's 75% bid succeeded at a floor of
**81,461,393,364,047,130 WETH wei**. One wei higher, her call reverted.
The fee recipient's balance was the same before and after that call.

In a separate check, Bob's 75% bid was the only transaction in each of two
children of local parent **26499331**. At the exact floor his transaction
succeeded (`0x1`), used **171,581 gas** and paid **244,384,180,092,141,387 wei**
directly. At **81,461,393,364,047,131 WETH wei** its receipt had status
`0x0`. The direct payment was zero. The fee recipient's balance rose by
**181,632,000,000,000 wei** from the priority fee on **181,632 gas** at
1 gwei per gas (PF-6).

On the post-sale reserves, an input of **9,138,540,382,957,862,545 WETH wei**
and an input one wei smaller had the same quote. The first swap quoted
15,475,914,204 micro-USDC. The return swap quoted the larger input in WETH.
With a 75% bid and a zero floor, the break-even call reverted with
`NotProfitable`. The smaller trade kept one wei of profit and paid zero
wei to the fee recipient.

## Reading the result

The 25% and 75% blocks have identical priority fees. Every extra wei in the
recipient's balance in the higher-paying block comes from the profit split.
In the zero-bid control the receipts explain the entire balance change.
Running lesson 5's `account_block` on the saved blocks and receipts gave
the same priority fees and remainders for all three rows.
The WETH withdrawal leaves a token log. The ETH transfer to the recipient
has no separate fee field in the receipt.

Alice still earns the profit when she goes first with the lower bid. Her
swaps change the reserves, so Bob faces a losing quote when he goes second
(PF-4, PF-7). With Bob first and the floor at zero, changing his bid from
0% to 75% moves part of the same gross profit from Bob to the fee recipient.
A larger bid leaves Bob less WETH to meet his floor.
The offer matters when a builder chooses the order. Under Flashbots' rules
the successful ETH payment counts toward block value alongside tips (PF-12). A
builder chooses transactions and their order for a whole block, then bids
through a relay for a proposer to select its block (PF-11).

The floor protects the WETH kept before gas. When Bob missed his floor,
the recipient still earned the priority fee, just as it did on the losing
transactions in the table. Under the default bundle rule, a revert makes
the bundle ineligible. A dropped bundle has no receipt and pays neither
gas nor the bid (PF-12).
[Protocol facts](../../docs/protocol-facts.md).

## What this lesson cannot tell

This fork sets the gap, the bids and the order. It cannot say which bid
would win a live auction, how often this gap occurs, or what a builder
would pass on to the proposer. Sending a bundle to a builder is outside
this repository's rules. The gas measurement covers an address with no
code. The separate test with a rejecting contract checks rollback only.

## Offline checks

From the repository root:

```bash
python3 -m unittest discover -s lessons/27-paying-the-builder-from-profit -v
~/.foundry/bin/forge fmt --check --root lessons/27-paying-the-builder-from-profit
~/.foundry/bin/forge build --offline --root lessons/27-paying-the-builder-from-profit
```

The build uses a locally installed Solidity 0.8.30. The Python test for
Bob's floor mines two transactions on separate children of the same parent
and checks their receipts and the fee recipient's balance changes. It skips
when the pinned RPC cache is missing. Once the first run fills `data/`,
the following command reruns the Forge tests and mines all five children
offline.

```bash
python3 lessons/27-paying-the-builder-from-profit/measure.py --offline
```

Both saved headers for block 26499325 matched the pinned height and hash.
Replaying the cached reads reproduced the three bid rows and both floor
outcomes. The cache stores RPC result values only. It cannot show whether
the endpoint returned HTTP 429 or a reply with a different ID during the run.

The published run checked each measured child receipt against the hash
returned when the transaction was sent. The six setup transactions also
have this check now. Their receipts were not saved, so the published
outputs cannot show whether a setup receipt belonged to another transaction.

Regenerate the figure with `python3 lessons/27-paying-the-builder-from-profit/figures.py`.
