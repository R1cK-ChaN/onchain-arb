# Lesson 1: the price gap between two pools

Uniswap V2 and SushiSwap each have a WETH/USDC pool. This lesson reads both
at the end of one block and asks whether buying WETH in one pool and selling
it in the other would return more USDC than it cost.

## Run it

```bash
python3 lessons/01-two-pool-gap/gap.py
python3 lessons/01-two-pool-gap/gap.py --block 26527856
```

The first command selects the latest block. The second replays the hash,
base fee and reserves in `data/block-26527856.json` offline if that file
exists. Otherwise it reads and caches the state at that height, which the
node must still serve.
A chain reorganization can replace a block at the same height (PF-200).
Compare the full hash on the first output line with the one under
**Observed** to confirm the same state. Set `RPC_URL` to use another free
public endpoint.

## What it does

1. For a live read, fetch one block header. Use one Multicall3 request
   (PF-22) to ask both factories for their WETH/USDC pairs (PF-2). Use a
   second request to read each pair's token order and reserves (PF-3).
   Both requests use the header's hash and require the block to be on the
   node's canonical chain at the time of the call (PF-200).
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

## Observed at block 26527856

Block hash `0xfdf7f5069308d4cdfbcb1439243e438673695046b29011bdcab1cc523ee8569e`.

| Pool | USDC reserve | WETH reserve | USDC per WETH |
|---|---:|---:|---:|
| Uniswap V2 | 8,288,650.791747 | 4,990.869576133797481346 | 1,660.762852 |
| SushiSwap | 108,523.818339 | 65.405290813473262283 | 1,659.251369 |

The gap was **9.11 bps**. At these reserves, 1,000.00 USDC would buy
0.595403466938961935 WETH on SushiSwap. Selling that WETH on Uniswap V2
would return **985.740243 USDC**, a loss of **14.259757 USDC** before gas.

![At block 26527856 the quoted gap was 9.11 bps. The two-fee threshold was 60.27 bps.](figures/fee-band.svg)

## Reading the result

Both swaps charge a fee (PF-4). Even before price impact, the dearer price
divided by the cheaper price must exceed `1 / 0.997²` to earn a profit.
That puts the threshold at about **60.27 bps**. The fees set no upper limit
on how far the two pools' quoted prices can move apart. Above the threshold,
price impact and integer rounding still affect how much a trade returns.

At block 26527491 the gap was 0.33 bps and the same 1,000.00 USDC quote
returned 984.868394 USDC. The gap at block 26527856 was wider. Both gaps
fell below the threshold, so no input could earn a positive gross profit
at either block close.

## What this lesson cannot tell

One closing snapshot cannot show how far the spread moved within the block
or how long it lasted. Lesson 2 follows the spread over time. This lesson
quotes the swaps without executing them. It does not measure gas used, a
priority fee or the price a transaction would have received. Lesson 3 tests
both swaps in one transaction on a local fork.

The saved reserves reproduce the quoted gaps and swap amounts at blocks
26527491 and 26527856. The published record contains no HTTP headers or
JSON-RPC reply IDs. We cannot tell whether a retry started before the
endpoint's requested time or whether a reply belonged to another request.
A JSON-RPC rate-limit error would have stopped the original run before it
printed a quote.

## Offline checks

```bash
python3 lessons/01-two-pool-gap/figures.py
python3 -m unittest discover -s lessons/01-two-pool-gap
```

The tests check the buy and sell pools and both swap amounts at block
26527491. They compare rounded profits with an exhaustive search on small
pools and check the pinned gas estimate. They also check the contents of
both Multicall3 requests, distinguish cached and replacement block hashes,
and reproduce the saved SVG byte for byte.
