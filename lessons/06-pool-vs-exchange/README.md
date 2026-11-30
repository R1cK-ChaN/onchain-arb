# Lesson 6: the pool against the exchange

Lesson 2 found that the two V2 pools are not kept in line by trading one
against the other. Something outside moves them. This lesson brings in the
outside price, ETHUSDC on Binance, and asks what the pool's swaps are worth
at that price.

It is the pool's side of exchange-to-pool arbitrage: whatever the pool gives
away to a trader with a better price is that trader's revenue.

## Run it

```bash
python3 lessons/06-pool-vs-exchange/markout.py
```

```bash
python3 lessons/06-pool-vs-exchange/markout.py --to-block 26499413
```

The second form pins the window, while the endpoint still serves those logs
(about 33 hours, see lesson 2). It takes about a minute, most of it fetching
one price per second from Binance (PF-19).

## What it does

1. Rebuilds the Uniswap V2 pool's reserves from its `Sync` logs (PF-5). Two
   consecutive snapshots that moved the reserves in opposite directions are
   a swap, and their difference is what the pool received and what it gave.
2. Reads the Binance price at the timestamp of the swap's block.
3. Values the swap at that price: USDC received plus WETH received times the
   price, one of the two being negative. Above zero, the pool did better
   than the exchange price. Below zero, the trader did.
4. Adds this up over all swaps. The sum is what liquidity providers made
   against trading the same amounts at the exchange price, fees included.
5. Repeats step 4 with the price read 12 seconds earlier and 12 seconds, 1
   minute and 5 minutes later.

A block's timestamp says when its slot began. It does not say when, in the
seconds before, each trader decided. Step 5 shows how much that matters.

## Observed on blocks 26490414..26499413 (30.0 hours)

883 swaps, 1,464,589.60 USDC of volume. 17 other reserve changes (liquidity
added or removed) were left out.

| Pool price against Binance, after each reserve change | |
|---|---|
| Median distance | 26.4 bps |
| 90% / 99% | 30.8 / 37.6 bps |

| Liquidity providers' result, by when the price is read | USDC | Difference from block time | Chance alone |
|---|---|---|---|
| 12 s before the block | 2,047.42 | +1,745.70 | about 316 |
| At the block's timestamp | 301.72 | | |
| 12 s after | -18.31 | -320.02 | about 197 |
| 1 min after | 388.64 | +86.93 | about 271 |
| 5 min after | 622.55 | +320.83 | about 596 |

![For the 883 swaps in blocks 26490414–26499413, the pool result was +2,047.42 USDC using Binance prices 12 seconds before each block, +301.72 USDC at block time and −18.31 USDC 12 seconds after.](figures/price-read-time.svg)

| At the block's timestamp | Swaps | Share of volume | Result (USDC) |
|---|---|---|---|
| Swaps the pool lost on | 324 (36.7%) | 74.5% | -942.62 |
| Swaps the pool gained on | 559 (63.3%) | 25.5% | +1,244.33 |

| The same result, split another way | USDC |
|---|---|
| Fees the pool kept (0.3% of input) | 4,393.90 |
| Given away to better prices, before fees | 4,092.19 |
| Result | 301.72 |

The result is +0.18 bps of the pool's value (about 16.8 million USDC) over
the 30 hours.

## Reading the result

- **The pool sits at the edge of its fee band.** After a change its price is
  typically 26 to 31 bps from the Binance price, and the fee is 30 bps.
  Traders with the exchange price push the pool until one more unit would
  no longer pay, the same stopping point as in lesson 3, with the exchange
  in the place of the second pool.
- **The fees are nearly all given back.** The pool kept 4,394 USDC in fees
  and gave away 4,092 by trading at prices the exchange had already left.
  Liquidity providers netted about 300 USDC on 16.8 million. "Fees minus
  losses to arbitrageurs" is how the paper that named this loss,
  loss-versus-rebalancing, describes a liquidity provider's return apart
  from market exposure (Milionis, Moallemi, Roughgarden, Zhang,
  [arXiv:2208.06046](https://arxiv.org/abs/2208.06046)).
- **Large trades are the informed ones.** A third of the swaps carried
  three quarters of the volume, and those are the swaps the pool lost on.
  The many small swaps are where it earned.
- **Twelve seconds decide the sign.** Valued at the price 12 seconds before
  the block, the providers made 2,047 USDC. At the block's timestamp, 302.
  The difference is more than five times what chance would give. The swaps
  reflect price moves from the last seconds before the block, which a pool
  cannot react to and a trader can. The later readings do not differ from
  the block-time one by more than chance.
- **What is left for the arbitrageur.** On the swaps the pool lost, traders
  came out 943 USDC ahead of the exchange price after the pool's fee, on
  about 1.09 million USDC of volume in 30 hours. From that come the cost of
  the opposite trade on the exchange, gas, and whatever was paid for
  position (lesson 5).

## What this lesson cannot tell

- **When each trader decided.** The table of reading times is the size of
  that uncertainty: thousands of USDC on a result of a few hundred.
- **Who the traders were.** A swap the pool lost on need not be arbitrage,
  and the script does not look at senders. Only 2.8% of those swaps were in
  the first three positions of their block.
- **The providers' whole return.** Holding the pool also means holding ETH.
  That exposure is not measured here.
- **Other pools and other days.** One pool, one 30-hour window, during which
  the Binance price went from 1,657.82 to 1,699.25.
- **The true price.** The reference is the last trade on one exchange in
  each second.

## Offline checks

```bash
python3 -m unittest discover -s lessons/06-pool-vs-exchange
```

Regenerate the figure with `python3 lessons/06-pool-vs-exchange/figures.py`.
