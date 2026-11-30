# Lesson 1: the price gap between two pools

Uniswap V2 and SushiSwap each have a WETH/USDC pool. This lesson reads both
at the end of one block and asks whether buying WETH in one pool and selling
it in the other would return more USDC than it cost.

## Run it

```bash
python3 lessons/01-two-pool-gap/gap.py
python3 lessons/01-two-pool-gap/gap.py --block 26527491
```

The first command selects the latest block. The second reproduces the
observation below. For block 26527491, the script saves the block hash, base
fee and pool reserves in `data/block-26527491.json`. A repeat run with the
same block number works offline. Without the cache, the RPC endpoint must
still serve that block's state. Set `RPC_URL` to use another free public
endpoint.

## What it does

1. Read one block header. In one Multicall3 request, ask both factories for
   their WETH/USDC pairs (PF-2). In a second request, read each pair's token
   order and reserves (PF-3). Both batches use the header's hash (PF-22).
2. Compare the reserve ratios to find the cheaper WETH. Express the price
   difference in basis points (bps) relative to that cheaper price.
3. Buy WETH in the cheaper pool and sell it in the dearer pool. Each swap
   rounds down in the output token's smallest unit (PF-1, PF-4). Ignoring
   rounding gives an upper bound on profit. Start near the peak of that
   bound and check integer inputs on either side until neither side can
   improve the best gross profit found.
4. For a positive gross profit, estimate the base-fee cost using the same
   block's `baseFeePerGas` (PF-6). Assume 200,000 gas units by default
   (`--gas-units`) and zero priority fee. Convert the cost to USDC at the
   buy pool's starting reserve ratio, rounding down to the nearest micro-USDC.

See the [protocol facts](../../docs/protocol-facts.md).

## Observed at block 26527491

| Pool | USDC reserve | WETH reserve | USDC per WETH |
|---|---:|---:|---:|
| Uniswap V2 | 8,278,660.229926 | 4,996.874318910544470642 | 1,656.767752 |
| SushiSwap | 108,442.935411 | 65.456646025410956082 | 1,656.713901 |

The gap was **0.33 bps**. Using these reserves, 1,000.00 USDC bought
0.596311354189407702 WETH on SushiSwap. Selling that WETH on Uniswap V2
returned **984.868394 USDC**, a loss of **15.131606 USDC** before gas.

![At block 26527491 the quoted gap was 0.33 bps. The two-fee threshold was 60.27 bps.](figures/fee-band.svg)

## Reading the result

Both swaps charge a fee (PF-4). Even before price impact, the dearer price
divided by the cheaper price must exceed `1 / 0.997²` to earn a profit.
That puts the threshold at about **60.27 bps**. The fees set no upper limit
on how far the two pools' quoted prices can move apart. Above the threshold,
price impact and integer rounding still affect how much a trade returns.

At block 26527491 the gap was below the threshold, so no input could earn a
positive gross profit. The earlier example at block 26499213 had a wider gap
of 3.22 bps. The same 1,000.00 USDC trade returned 985.260005 USDC there,
also a loss before gas.

## What this lesson cannot tell

One closing snapshot cannot show how far the spread moved within the block
or how long it lasted. Lesson 2 follows the spread over time. This lesson
quotes the swaps without executing them. It does not measure gas used, a
priority fee or the price a transaction would have received. Lesson 3 tests
both swaps in one transaction on a local fork.

## Offline checks

```bash
python3 lessons/01-two-pool-gap/figures.py
python3 -m unittest discover -s lessons/01-two-pool-gap
```

The tests compare rounded profits with an exhaustive search on small pools,
check the pinned gas estimate and cached reads, and reproduce the saved SVG
byte for byte.
