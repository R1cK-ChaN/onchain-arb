# Lesson 1: the price gap between two pools

Two pools trade the same pair, WETH against USDC: one on Uniswap V2, one on
SushiSwap. Each pool sets its own price from its own reserves. This lesson
reads both at the same block and asks whether buying in one and selling in the
other would make money.

## Run it

```bash
python3 lessons/01-two-pool-gap/gap.py
```

```bash
python3 lessons/01-two-pool-gap/gap.py --block 26499213
```

The second form pins a block. A free public endpoint usually keeps state for
recent blocks only, so an old block number may fail.

## What it does

1. Asks each factory for its USDC/WETH pool (PF-2) and reads the reserves at
   one block (PF-3).
2. The pool price is the reserve ratio, USDC per WETH.
3. A round trip is USDC -> WETH in the cheaper pool, then WETH -> USDC in the
   dearer pool. Each swap follows the contract's formula (PF-4), so each one
   pays a 0.3% fee and moves that pool's price against the trader.
4. It finds the input size with the largest profit, or reports that no size
   is profitable.
5. If a size is profitable, it compares the profit with the gas the
   transaction would cost at the current gas price. The gas amount is an
   assumption (`--gas-units`, default 200,000), not a measurement.

Facts are in [docs/protocol-facts.md](../../docs/protocol-facts.md).

## What to look at

- **The fee band.** Two swaps cost about 60 bps in fees. A gap smaller than
  that cannot be traded at any size. The two prices are therefore free to
  drift apart by up to 60 bps, and no further.
- **Pool depth.** The profitable size is limited by the smaller pool. A large
  gap in a shallow pool is a small amount of money.
- **Gas is a fixed cost.** It does not shrink with trade size, so a small
  profitable gap can still lose money.

![Buying WETH costs 0.3% and selling it back costs another 0.3%, so the price gap must cover about 60 basis points in fees alone.](figures/fee-band.svg)

## Questions for the next lessons

- When the gap does leave the fee band, how many blocks does it stay there,
  and whose transaction closes it? (Lesson 2)
- The round trip here assumes both swaps happen. How does one transaction
  guarantee that? (Lesson 3)

## Offline checks

Regenerate the figure with `python3 lessons/01-two-pool-gap/figures.py`.

```bash
python3 -m unittest discover -s lessons/01-two-pool-gap
```
