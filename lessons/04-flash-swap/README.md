# Lesson 4: the same trade with nothing in hand

In lesson 3 the trader owned the 4.4 WETH that went around the loop. Here the
trader owns nothing: no WETH, no USDC, no ETH. The first pool hands over its
output before it is paid, and gets paid out of the proceeds a moment later,
inside the same transaction.

Nothing here reaches a live network. See lesson 3 for how the fork works.

## Run it

```bash
~/.foundry/bin/forge test --root lessons/04-flash-swap -vv
```

Pin the fork block to compare with the numbers below, while the public
endpoint still keeps that block's state:

```bash
FORK_BLOCK=26499359 ~/.foundry/bin/forge test --root lessons/04-flash-swap -vv
```

## How it differs from lesson 3

| Step | Lesson 3 | Lesson 4 |
|---|---|---|
| 1 | Pay WETH into the first pool | Ask the first pool for USDC, paying nothing yet |
| 2 | First pool sends USDC to the second pool | First pool sends USDC to the contract and calls it back (PF-9) |
| 3 | Second pool sends WETH to the trader | Contract swaps the USDC in the second pool for WETH |
| 4 | Revert if the trader got back less than it paid | Revert if the WETH does not cover what the first pool is owed |
| 5 | | Pay the first pool its WETH, send the rest to the trader |

The first pool receives the same WETH and gives the same USDC in both
lessons, only in the opposite order. Both pools end in the same state, so
the profit is the same number.

[src/FlashSwapArb.sol](src/FlashSwapArb.sol) is the contract. The size of
the round trip is still worked out beforehand, with the same formula.

## The four scenarios

1. **Starting with nothing.** After the same made-up 5 WETH sale as in
   lesson 3, a trader with zero balances calls the contract and ends up
   holding the profit. The contract itself holds nothing afterwards.
2. **Inside the fee band.** The borrowed round trip does not cover the
   repayment, the call reverts, and the pool reserves are unchanged.
3. **The pool protects itself.** A separate borrower takes USDC and repays
   1% too little WETH. The pool reverts with `UniswapV2: K` and the borrower
   is left with no USDC. Repaying in full is accepted, and is then just an
   ordinary swap done in a different order.
4. **The callback is a public function.** Called by anyone other than the
   pool the contract is currently borrowing from, it reverts.

## Observed on a fork of block 26499359

| | Lesson 3 | Lesson 4 |
|---|---|---|
| Trader's WETH before | 50 (4.411704 used) | 0 |
| Round-trip size | 4.411703929376820811 WETH | 4.411703929376820811 WETH |
| Profit | 0.326701945663677274 WETH | 0.326701945663677274 WETH |
| Gas used by the call | 156,185 | 247,252 |

Each gas figure excludes the 21,000 every transaction pays.

![On fork block 26499359, the zero-balance flash swap earned the same WETH before gas as the self-funded trade. The flash swap used 247,252 gas and the self-funded trade used 156,185.](figures/funding-and-gas.svg)

## Reading the result

- **Capital is not what limits this trade.** The profit is identical with
  and without owning the money. What a trader needs is to see the gap, to
  compute the size, and to get the transaction placed before anyone else's.
  All three are open to everyone, which is why the competition moves to the
  ordering of transactions (lesson 5).
- **The lender takes no risk, so it asks for no collateral.** The pool does
  not need to know who is borrowing. It checks its own balances at the end,
  and if they fall short the loan never happened (PF-9).
- **Borrowing costs gas, not interest.** The pool charges its usual 0.3%
  swap fee, which lesson 3 paid as well. The extra cost here is about 91,000
  gas for the callback, the extra token transfers and the bookkeeping that
  guards the callback.
- **A contract that can be called back must check who is calling.** Scenario
  4 exists because a callback that pays out to whoever calls it is a classic
  way to lose everything a contract holds.

## Flash swaps and flash loans

This lesson borrows from one of the two pools being traded. A flash loan
borrows from a third party, a lending protocol, and repays it with a fee in
the same transaction. That allows trades whose first step is not a V2 swap.
The mechanism is the same: money out, a callback, a balance check, a revert
if the check fails. No lending protocol is used here, and none of their
terms are recorded in `docs/protocol-facts.md`.

## Offline checks

Regenerate the figure with `python3 lessons/04-flash-swap/figures.py`.
