# Lesson 9: a census of the long tail

Lessons 1 and 2 watched one pair, WETH/USDC, which is deep and closely
watched, and found almost nothing to take. A common next thought is to look
where fewer people look: the thousands of small pairs. This lesson takes
every pair SushiSwap has against WETH, finds the same pair on Uniswap V2, and
measures all of them at one block.

## Run it

```bash
python3 lessons/09-long-tail-census/census.py
```

```bash
python3 lessons/09-long-tail-census/census.py --block 26499575
```

The second form pins the block, so the output can be compared with the
numbers below while the endpoint still keeps that block's state. A run takes
about 45 seconds.

## What it does

1. Lists every pair of the SushiSwap factory (PF-21) and keeps those with
   WETH on one side.
2. Asks the Uniswap V2 factory for the pair of the same two tokens (PF-2).
3. Reads the reserves of both pools (PF-3). Everything is read at one block.
4. For each pair it computes the gap between the two prices and the best
   round trip, WETH in and WETH out, with the integer swap formula (PF-4).
5. It takes off the gas of one round trip at that block's base fee. The gas
   amount is the one measured in lesson 3, 177,185.
6. It reads how long the two pools have stood as they are. `getReserves()`
   also returns the time of the pool's last change (PF-20); the later of the
   two times is when the gap took its present form.

About 23,000 reads go into one run. They are carried 300 at a time by
Multicall3 (PF-22).

Facts are in [docs/protocol-facts.md](../../docs/protocol-facts.md).

## Endpoint limits observed on 2026-11-26

These describe the default public endpoint, not Ethereum.

- It accepts JSON-RPC batches but counts every call in them. After roughly
  700 to 1,100 calls within half a minute it answers HTTP 429, "Rate limit
  exceeded". One `eth_call` to Multicall3 counts once whatever it carries.

## Observed at block 26499575

Base fee 0.1479 gwei, 1 WETH = 1,704.66 USDC on Uniswap V2.

| | |
|---|---|
| SushiSwap pairs | 4,843 |
| Against WETH | 3,426 |
| With the same pair on Uniswap V2 | 1,339 |
| With reserves in both pools | 1,264 |
| WETH in the smaller pool | median 0.000004, 90% 0.129, 99% 6.98 |
| Gap between the two prices | median 846 bps, 90% 9.8 million bps |
| Outside the 60.3 bps fee band | 917 |
| Round trip gains before gas | 706 pairs, 2.4441 WETH (4,166.32 USDC) |
| Gas of one round trip | 0.000026 WETH (0.04 USDC) |
| Round trip gains after gas | 28 pairs, 2.4428 WETH (4,164.23 USDC) |

How long the two pools had stood as they were:

| | Gains before gas | Gains after gas |
|---|---|---|
| Changed in this block | 1 | 0 |
| Under a minute | 4 | 0 |
| Under an hour | 45 | 0 |
| Under a day | 136 | 0 |
| Under 30 days | 254 | 6 |
| 30 days or more | 266 | 22 |

![At block 26,499,575, none of the 186 pairs with a predicted gain less than a day old covered gas. Of the 28 that covered gas, 22 had been unchanged for at least 30 days.](figures/gains-by-age.svg)

The three largest by the formula:

| Token | WETH in SushiSwap pool | WETH in Uniswap pool | Gain after gas | Standing |
|---|---|---|---|---|
| `0x9ea3b5b4ec044b70375236a281986106457b20ef` | 1,269.829 | 0.494 | 3,870.27 USDC | 5 days |
| `0xdada00a9c23390112d08a1377cc59f7d03d9df55` | 0.264 | below 0.0005 | 204.08 USDC | 28 days |
| `0x368335dff7107a8de1c7e8ca8fd7490c56b187d1` | 0.020 | below 0.0005 | 33.54 USDC | 741 days |

## Reading the result

- **Most of the long tail is empty.** In half of the pairs the smaller pool
  holds about 0.000004 WETH or less, which is under one cent. In nine out of
  ten it holds less than 0.13 WETH.
- **The gaps are enormous and worth nothing.** Nearly three quarters of the
  pairs are outside the fee band, and half of all pairs are more than 8%
  apart. Depth sets the
  money, as in lesson 1: 678 of the 706 gains are smaller than four cents of
  gas, and together they come to about one USDC.
- **Gas is not what stands in the way.** At this block a round trip cost
  four cents.
- **Where the pools are alive, there is nothing left.** Of the 186 gaps
  whose pools changed within the last day, none clears four cents. Someone
  keeps them that tight.
- **Where there is something left, it has been left for a long time.** All
  28 gains after gas had stood for more than two days, 22 of them for more
  than a month, the oldest for over five years. On WETH/USDC a gap outside the band was
  closed inside the same block five times out of six (lesson 2). A gain of
  3,870 USDC that costs four cents to take and has stood for five days is
  not being overlooked.
- **The formula describes the pool, not the token.** It assumes that a token
  moves the amount it is told to move, for anyone, and that balances do not
  change on their own. A token that takes a cut of each transfer, restricts
  who may sell, or rewrites balances breaks that, and then the reserves no
  longer say what a swap returns. The census cannot see which of these
  applies to which token. It sees only that nobody has taken the trade.

For small capital the result is that this long tail is not unattended. It is
empty, or kept as tight as gas allows, or stuck for a reason the reserves do
not show.

## What this lesson cannot tell

- **Why each old gap stands.** That needs the round trip executed on a
  local fork, token by token. Lesson 10 does it; `--save FILE` writes the
  pairs that gain after gas in the form it reads.
- **Other venues.** Only pairs that exist on both SushiSwap and Uniswap V2,
  against WETH. Other exchanges, other quote tokens, routes through more
  than two pools and other chains are not covered.
- **Other times.** One block, at a base fee of 0.15 gwei. A higher base fee
  raises the bar every gain has to clear.
- **The price of position.** Gas is the only cost counted (lesson 5).

## Offline checks

Regenerate the figure with `python3 lessons/09-long-tail-census/figures.py`.

```bash
python3 -m unittest discover -s lessons/09-long-tail-census
```
