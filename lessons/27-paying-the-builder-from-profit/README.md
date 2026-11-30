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
cached under `data/`, with backoff on rate limits. The program runs the
Forge tests, then mines the transactions through a private socket on its own
Anvil fork. It writes the three local blocks, receipts and balance readings
to `data/local-blocks.json`. Both data files are git-ignored.

## What it does

A local trader sells 5 WETH into the SushiSwap USDC/WETH pair. Alice and
Bob both see the resulting gap. Each plans to send 4.4 WETH through
Uniswap V2 and back through SushiSwap, as in lesson 3 (PF-1, PF-3, PF-4,
PF-7). They differ only in the share they offer.

`roundTrip(amountIn, shareBps, floor)` measures the WETH that arrived from
the second swap. It subtracts the input to get gross profit. WETH already
in the contract is excluded. For a gain, it splits integer wei as follows:

```text
payment = gross * shareBps // 10_000
kept    = gross - payment
```

The caller gets its principal and `kept` in WETH. The contract unwraps
`payment` and sends that much ETH to `block.coinbase` in the same call
(PF-8, PF-109, PF-12). A loss, a net gain below the caller's floor, or a
rejected ETH payment reverts both swaps. The floor is in WETH wei after the
bid and before gas. [Round-trip contract](src/ProfitBid.sol).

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
4.091702291730446172 WETH. The call reverted and paid zero ETH. After the
local sale, the same input earned **0.325845573456188517 WETH** before the
bid and gas. After either winner traded, the second searcher's 4.4 WETH
would have returned only 4.116919752749864180 WETH. Its call reverted too.

The rows are three versions of **local block 26499332**, each mined on
local parent **26499331**. Each transaction pays a 1 gwei priority fee per
gas, with a 1 gwei base fee. All amounts in the table are in wei.

| Order and share offered | WETH kept (wei) | ETH balance gain (wei) | Priority fees (wei) | Remainder (wei) |
|---|---:|---:|---:|---:|
| Bob 0%, then Alice 25% | 325,845,573,456,188,517 | 315,211,000,000,000 | 315,211,000,000,000 | 0 |
| Alice 25%, then Bob 75% | 244,384,180,092,141,388 | 81,793,081,364,047,129 | 331,688,000,000,000 | 81,461,393,364,047,129 |
| Bob 75%, then Alice 25% | 81,461,393,364,047,130 | 244,715,868,092,141,387 | 331,688,000,000,000 | 244,384,180,092,141,387 |

![In three versions of local block 26499332, only the first searcher earned the profit. Bob's 0% bid paid the fee recipient nothing directly. Alice's 25% bid paid about a quarter of the profit, and Bob's 75% bid paid about three quarters.](figures/profit-split.svg)

At the 75% bid, a floor of **81,461,393,364,047,130 WETH wei** succeeded.
Raising it by one wei reverted the trade and left the fee recipient's
balance unchanged.

Bob's successful transaction used **155,008 gas** with a zero bid and
**171,485 gas** with a 75% bid. Paying added **16,477 gas** on this fork.
These are whole-receipt figures for the same contract, sender and starting state.
They include the change in calldata and the transfer to an already-funded
address with no code. The second transaction used **160,203 gas** in each
child.

## Reading the result

The 25% and 75% blocks have identical priority fees. Every extra wei in the
recipient's balance in the higher-paying block comes from the profit split.
In the zero-bid control the receipts explain the entire balance change.
Running lesson 5's `account_block` on the saved blocks and receipts gave
the same priority fees and remainders for all three rows.
The WETH withdrawal leaves a token log. The ETH transfer to the recipient
has no separate fee field in the receipt.

Alice still wins when she goes first with the lower bid. The pools see the
order and input amounts. The offer matters to the builder choosing the
order. Under Flashbots' rules the successful ETH payment counts toward
block value alongside tips (PF-12). Here placing Bob first pays more. A
builder chooses transactions and their order for a whole block, then bids
through a relay for a proposer to select its block (PF-11).

The included loser pays gas and sends no direct payment. Under the default
bundle rule, a revert makes the bundle ineligible. A dropped bundle has no
receipt and pays neither gas nor the bid (PF-12).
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

The build uses a locally installed Solidity 0.8.30. After the first run has
filled `data/`, replay the fork tests and all three mined blocks without a
public RPC connection:

```bash
python3 lessons/27-paying-the-builder-from-profit/measure.py --offline
```

Regenerate the figure with `python3 lessons/27-paying-the-builder-from-profit/figures.py`.
