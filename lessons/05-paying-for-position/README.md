# Lesson 5: paying for a place in the block

Lessons 3 and 4 showed that the trade itself needs no capital and no secret.
What decides who gets it is whose transaction runs first. This lesson
measures what transactions pay for their place, and who receives it.

It only reads. Sending a transaction or a bundle to a builder is outside
this project's rules.

## Run it

```bash
python3 lessons/05-paying-for-position/payments.py
```

It covers the latest 60 blocks by default (`--blocks`). The default endpoint
keeps account balances for roughly the latest 100 blocks, about 20 minutes,
so a past window cannot be rerun later and the numbers below are one sample.

## How the invisible part is measured

A transaction can pay the block's fee recipient in two ways.

- **Priority fee.** Part of the gas price (PF-6). Every receipt shows it.
- **Direct payment.** ETH sent to the fee recipient during execution, for
  instance by a contract that transfers to `block.coinbase` (PF-12). No
  receipt shows it, and the endpoint offers no transaction traces.

The script recovers the second kind per block from the fee recipient's
balance. Over one block that balance changes by

```
priority fees + withdrawals + direct payments - what the recipient itself sent
```

and every term but the direct payments can be read from the block and its
receipts (PF-6, PF-10). What is left over is the direct payments.

The check on this method: in a block the validator built itself there is
nobody to pay directly, and the remainder should be zero. In the sample
below it was zero to the last wei in 10 blocks.

## Observed on blocks 26499312..26499401 (90 blocks, 25,695 transactions)

| What the transactions paid | ETH |
|---|---|
| Burned as base fee | 0.2996 |
| Priority fees | 2.8355 |
| Direct payments | 1.7413 |

- Direct payments were 38.0% of what fee recipients received, and appeared
  in 80 of the 90 blocks.
- Fee recipients sent on 3.6114 ETH in transactions of their own, 78.9% of
  what they received, in 79 blocks. 76.8% of that went to one address,
  `0xfeeeeee44046c3f61a8cc081e0918ef0de0a7ffc`, which holds 20 bytes of
  code. What that address is was not established.
- One fee recipient produced 57 of the 90 blocks. Its blocks carry the
  extraData text "Titan (titanbuilder.xyz)", which is self-declared.
- Of the first three transactions of each block, 29.3% paid no priority
  fee. Of all later transactions, 2.8% did.
- Three senders account for 64 of the 79 zero-fee transactions in those
  first three positions.
- In 79.4% of neighbouring pairs the earlier transaction paid at least as
  much per gas as the later one.

![In blocks 26499312–26499401, direct payments made up 38.0% of the ETH fee recipients received. In the first three positions, 29.3% of transactions paid no priority fee, compared with 2.8% in later positions.](figures/payments-and-position.svg)

## Reading the result

- **The gas price is not the whole bid.** Well over a third of what was paid
  to fee recipients in this sample cannot be seen in any receipt. An
  estimate of "what winners pay" built from priority fees alone is too low.
  This is the part of a backtest that lesson 2 could not fill in.
- **The top of the block is not bought with gas price.** If blocks were
  sorted by priority fee, transactions paying none would come last. They are
  ten times as common in the first three positions as elsewhere, and a
  handful of senders hold most of them. The builder chooses the order
  (PF-11), and these senders have some other arrangement with it. The data
  does not show what the arrangement is.
- **Why pay directly.** A bundle is dropped if it reverts (PF-12), so a
  losing attempt costs nothing, unlike the failed transaction of lesson 3.
  And a contract can work out its payment from what it actually earned, in
  the same transaction. That explanation fits the data but is not proven by
  it.
- **Most of the money moves on.** Fee recipients forwarded about four fifths
  of what they received. Whoever builds the block is itself bidding for the
  right to have it chosen (PF-11).
- **Few builders.** Most blocks in the sample came from one fee recipient.
  An arbitrageur's access to the top of the block runs through very few
  parties.

## What this lesson cannot tell

- **Which transaction paid.** The remainder is per block. Attributing a
  direct payment to one transaction needs traces.
- **Why ETH arrived.** Any ETH reaching the fee recipient during the block
  counts as a direct payment here, whatever it was for.
- **What a builder earns.** A builder that also trades for itself profits
  inside the block without any payment appearing. Refunds made in other
  blocks or from other addresses are not seen either.
- **The usual level.** Ninety blocks is eighteen minutes, and the totals are
  dominated by a few large payments. A second run minutes later, on blocks
  26499359..26499418 (60 blocks, 43 of them shared with the first sample),
  gave 70.7% for the share of direct payments and 61.9% for the share sent
  on. The position figures barely moved: 32.2% of the first three
  transactions paid no priority fee against 2.8% of the rest, and 79.8% of
  neighbouring pairs were in fee order.

## Offline checks

```bash
python3 -m unittest discover -s lessons/05-paying-for-position
```

Regenerate the figure with `python3 lessons/05-paying-for-position/figures.py`.
