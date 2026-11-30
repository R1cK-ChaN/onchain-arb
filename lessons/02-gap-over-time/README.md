# Lesson 2: the gap over time, and who closes it

Lesson 1 looked at one block. This lesson replays about 30 hours of both
pools and asks three questions: how far apart do the two prices usually sit,
how often is a round trip profitable, and which transaction ends each of
those moments.

## Run it

```bash
python3 lessons/02-gap-over-time/replay.py
```

```bash
python3 lessons/02-gap-over-time/replay.py --to-block 26499263
```

The second form pins the window, so the output can be compared with the
numbers below while the endpoint still serves those blocks.

## What it does

1. Pulls every `Sync` event of both pools over the window (PF-5). Each event
   carries the reserves after a change, so the two reserve series can be
   rebuilt without reading historical state.
2. Sorts the events by block and log index, which is the order they happened
   on-chain, and walks them once, keeping the latest reserves of each pool.
3. After every event it computes the gap and, with the integer swap formula
   (PF-4), the best round trip between the pools.
4. An **excursion** starts at the event that makes a round trip profitable
   before gas and ends at the event that makes it unprofitable again. For
   each one it reads the opening and closing transactions: sender, target,
   gas, fee, and the priority fee per gas (PF-6).
5. It compares the profit with what a separate two-swap transaction would
   cost at that block's base fee. The gas amount is an assumption
   (`--gas-units`, default 200,000).

## Endpoint limits observed on 2026-11-26

These describe the default public endpoint, not Ethereum.

- It answers `eth_getLogs` only for about the latest 10,000 blocks. Older
  ranges return "Archive requests require a personal token". The window is
  therefore at most about 33 hours.
- It refuses some valid requests with the same message. The script retries.

## Observed on blocks 26490264..26499263 (30.1 hours)

| | |
|---|---|
| Reserve changes | Uniswap V2 901, SushiSwap 257 |
| Transactions | 1,122, of which 11 change both pools |
| Gap at the end of a block | median 4.1 bps, 90% 14.4, 99% 27.5, max 77.7 |
| Blocks ending outside the 60.3 bps fee band | 1 of 8,751 |
| Excursions | 6 |
| Largest gross profit in an excursion | 0.4576 USDC, at an input of 222.66 USDC |
| Sum of gross profit over all six | 0.62 USDC |

![Across blocks 26490264–26499263, the median closing gap was 4.1 bps. Only one of 8,751 blocks ended beyond 60.3 bps, at 77.7 bps. Five of six excursions closed in their opening block.](figures/block-end-gaps.svg)

- Five of the six excursions opened and closed inside one block. Three of
  those were opened and closed by the same sender, in two transactions next
  to each other, each using more than 6 million gas and emitting over 200
  logs, with a priority fee of zero.
- One excursion lasted into the next block. A 116,856-gas transaction at
  position 288 closed it.
- No closing transaction changed both pools.

## Reading the result

- **An excursion inside one block is not an opportunity for anyone else.**
  A transaction can only be placed between two others by whoever orders the
  block. Only the state at the end of a block is there for the next block's
  transactions to act on, and that state was outside the fee band once.
- **These two pools are not kept in line by trading one against the other.**
  The transactions that end the excursions change one of the two pools as
  part of something much larger. What they are aligning the pool to is not
  visible in this data.
- **Depth limits the money.** The SushiSwap pool holds about 110,000 USDC. A
  100 bps gap, the widest seen, was worth less than half a USDC.
- **Zero priority fee does not mean nothing was paid for the position**
  (PF-6). Whether those senders paid the block builder another way cannot be
  read from receipts.

## What this lesson cannot tell

- A window of 30 hours is one sample. A volatile day could look different.
- It measures the gap between two specific pools. It says nothing about
  either pool against deeper venues, which is where the closing transactions
  appear to be looking.

## Offline checks

Regenerate the figure with `python3 lessons/02-gap-over-time/figures.py`.

```bash
python3 -m unittest discover -s lessons/02-gap-over-time
```
