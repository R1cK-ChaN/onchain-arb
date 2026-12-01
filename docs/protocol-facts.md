# Protocol facts

Statements about how a protocol or chain behaves, each with its source and
the date it was checked. Lessons cite an entry by id. Ids are permanent: never
renumber or reuse one. All entries are for Ethereum mainnet unless they say
otherwise.

### PF-1

USDC is the ERC-20 at `0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48` with 6
decimals. WETH is the ERC-20 at `0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2`
with 18 decimals.

See also PF-103, PF-117.
- **Source:** `symbol()` and `decimals()` read from both contracts at block
  26499215. The addresses themselves were not compared with the issuers'
  published lists.
- **Checked:** 2026-11-26

### PF-2

The Uniswap V2 factory is `0x5C69bEe701ef814a2B6a3EDD4B1652CB9cc5aA6f` and the
SushiSwap V2 factory is `0xC0AEe478e3658e2610c5F7A4A2E1777cE9e4f2Ac`. Each
factory's `getPair(tokenA, tokenB)` returns the address of the pool for that
token pair, or the zero address if none exists.

See also PF-25, PF-68, PF-81, PF-149.
- **Source:** [Uniswap V2 deployments](https://docs.uniswap.org/contracts/v2/reference/smart-contracts/v2-deployments),
  [Sushi CPAMM contracts](https://docs.sushi.com/contracts/cpamm); `getPair`
  for USDC/WETH read at block 26499213.
- **Checked:** 2026-11-26

### PF-3

A V2 pair exposes `token0()` and `getReserves()`. `getReserves()` returns
`reserve0` and `reserve1` in the smallest units of `token0` and `token1`. For
the USDC/WETH pairs of both factories in PF-2, `token0` is USDC.

See also PF-5, PF-20, PF-24, PF-81, PF-149.
- **Source:** `token0()` and `getReserves()` read from both pairs at block
  26499213.
- **Checked:** 2026-11-26

### PF-4

A swap of `amountIn` against reserves `reserveIn` and `reserveOut` pays out

```
amountOut = (amountIn * 997 * reserveOut) / (reserveIn * 1000 + amountIn * 997)
```

in integer arithmetic, rounded down. The pool keeps 0.3% of the input.
SushiSwap V2 pools use the same formula and the same fee.

See also PF-7, PF-9, PF-103, PF-126, PF-133.
- **Source:** [UniswapV2Library.getAmountOut](https://github.com/Uniswap/v2-periphery/blob/master/contracts/libraries/UniswapV2Library.sol);
  three inputs compared with `getAmountOut` on the Uniswap V2 router
  (`0x7a250d5630B4cF539739dF2C5dAcb4c659F2488D`) and on the SushiSwap router
  (`0xd9e1cE17f2641f24aE83637ab66a2cca9C378B9F`) at block 26499215, all equal.
  The two router addresses were not compared with a published list.
- **Checked:** 2026-11-26

### PF-5

A V2 pair emits `Sync(uint112 reserve0, uint112 reserve1)` every time it
stores new reserves: after a swap, a mint, a burn and a `sync()` call. The
event carries the reserves after the change. Its log topic is
`0x1c411e9a96e071241c2f21f7726b17ae89e3cab4c78be50e062b03a9fffbbad1`. A pair
can emit more than one `Sync` in a block, and the last one equals
`getReserves()` at that block.

See also PF-3, PF-20, PF-80, PF-125, PF-150.
- **Source:** [UniswapV2Pair.sol](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol)
  (`_update` emits `Sync` and is called from `mint`, `burn`, `swap` and
  `sync`); for both pairs in PF-3, the data of the last `Sync` at block
  26499246 compared with `getReserves()` at that block, equal.
- **Checked:** 2026-11-26

### PF-6

The RPC receipt gives the execution gas used and the effective price. The
sender pays `gasUsed * effectiveGasPrice` for execution. Of that,
`gasUsed * baseFeePerGas` is burned at the block's base fee. The rest goes
to the block's fee recipient as a priority fee. For a blob transaction the
receipt also gives `blobGasUsed` and `blobGasPrice`. Their product in wei
is burned at the sender's expense, even if execution fails. The receipt
has no field listing internal ETH transfers.

See also PF-12, PF-64, PF-123.
- **Source:** [EIP-1559](https://eips.ethereum.org/EIPS/eip-1559),
  [EIP-4844, gas accounting](https://eips.ethereum.org/EIPS/eip-4844#gas-accounting),
  [Ethereum Execution APIs, receipt fields](https://ethereum.github.io/execution-apis/api/methods/eth_getTransactionReceipt/).
- **Checked:** 2026-11-30

### PF-7

Anyone may call a V2 pair's `swap(amount0Out, amount1Out, to, data)`. The
pair sends the requested outputs, calls `to` if `data` is nonempty, then
reads its balances. For each token it computes
`amountIn = max(balance - (oldReserve - amountOut), 0)`. On a side with
zero output, any balance above the old reserve counts as input. Input can
be transferred before the call or during the callback.

At least one input must be positive. For each token the pair computes
`adjusted = 1000 * balance - 3 * amountIn`. The call reverts if the
product of the two adjusted balances is less than
`1000 * 1000 * oldReserve0 * oldReserve1`.

See also PF-4, PF-9, PF-23, PF-74, PF-103, PF-125, PF-150.
- **Source:** [UniswapV2Pair.sol](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol)
  (`swap`). The input calculation now accounts for output paid in the same
  token. On a local fork of block 26499325, swaps against both pairs in PF-3
  succeeded with the output of PF-4.
- **Checked:** 2026-11-30

### PF-8

Sending ETH to `deposit()` on the WETH contract in PF-1 credits the caller
with the same amount of WETH.

See also PF-103, PF-109.
- **Source:** observed on a local fork of block 26499325: after `deposit()`
  the full amount could be transferred as WETH. The contract source was not
  read.
- **Checked:** 2026-11-26

### PF-9

When `swap` (PF-7) is called on a Uniswap V2 pair with non-empty `data`, the
pair sends the requested output to `to` and then calls
`uniswapV2Call(sender, amount0Out, amount1Out, data)` on `to`, where `sender`
is the address that called `swap`. The payment check of PF-7 runs after that
call returns. The output can therefore be used before it is paid for, as long
as the pair is paid by the end of the callback. Payment may be in either
token. If the check fails, the whole call reverts, including the output
transfer. Uniswap calls this a flash swap.

See also PF-4, PF-7, PF-23, PF-74, PF-103, PF-125, PF-150.
- **Source:** [UniswapV2Pair.sol](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol)
  (`swap`), [Flash swaps guide](https://docs.uniswap.org/contracts/v2/guides/smart-contract-integration/using-flash-swaps);
  on a local fork of block 26499359, USDC taken from the Uniswap pair in
  PF-3 and repaid in WETH inside the callback was accepted at the price of
  PF-4 and reverted with `UniswapV2: K` when 1% less was repaid. Not tested
  on the SushiSwap pair.
- **Checked:** 2026-11-26

### PF-10

A beacon-chain withdrawal increases the balance of its recipient address
unconditionally, outside any transaction. A block lists its withdrawals, each
with an `address` and an `amount` in gwei.

- **Source:** [EIP-4895](https://eips.ethereum.org/EIPS/eip-4895)
- **Checked:** 2026-11-26

### PF-11

Specialised block builders order transactions and assemble full blocks. With
MEV-Boost a validator takes a block from a marketplace of builders, who send
their blocks to relays, instead of building its own.

- **Source:** [ethereum.org, Maximal extractable value](https://ethereum.org/en/developers/docs/mev/),
  [Flashbots MEV-Boost introduction](https://docs.flashbots.net/flashbots-mev-boost/introduction)
- **Checked:** 2026-11-26

### PF-12

A bundle is one or more transactions sent to a builder for a target block and
executed in the order given. If any transaction in it reverts, the whole
bundle is invalid and is not included, unless that transaction's hash was
listed as allowed to revert. The Flashbots builder counts ETH that a
transaction transfers to the block's fee recipient (`block.coinbase`) the
same as ETH paid in transaction fees. Other builders' rules were not read.

See also PF-6.
- **Source:** [Understanding bundles](https://docs.flashbots.net/flashbots-auction/advanced/understanding-bundles),
  [Coinbase payments](https://docs.flashbots.net/flashbots-auction/advanced/coinbase-payment)
- **Checked:** 2026-11-26

### PF-20

The third value `getReserves()` returns from a V2 pair, `blockTimestampLast`,
is the timestamp of the last block in which the pair stored new reserves,
modulo 2^32. The same `_update` emits `Sync` (PF-5). At block time `now`,
`(now - blockTimestampLast) mod 2^32` gives the time since that write in
seconds modulo 2^32. The stored value alone cannot distinguish writes a
full timestamp period apart.

See also PF-3, PF-5.
- **Source:** [UniswapV2Pair.sol](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol)
  (`_update`, `getReserves`); for both pairs in PF-3 at block 26499575, the
  value compared with the timestamp of the block of the pair's last `Sync`
  (blocks 26499518 and 26499465), equal. Not checked on any other pair.
- **Checked:** 2026-11-30 (clarified elapsed time across a timestamp wrap
  from the contract source).

### PF-21

A V2 factory keeps every pair it has created in `allPairs`, readable by
index, and `allPairsLength()` returns their number. A pair is added once, when
it is created, and is never removed. At block 26499575 the SushiSwap factory
in PF-2 had 4,843 pairs and the Uniswap V2 factory 528,717.

See also PF-24.
- **Source:** [UniswapV2Factory.sol](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Factory.sol)
  (`createPair`); `allPairsLength()` read from both factories. That the
  SushiSwap factory is the same code was not checked, only that it answers
  the same calls.
- **Checked:** 2026-11-26

### PF-22

Multicall3 is the contract at `0xcA11bde05977b3631167028862bE2a173976CA11`.
Its `aggregate3((address target, bool allowFailure, bytes callData)[])` makes
the given calls in order and returns `(bool success, bytes returnData)` for
each. Used through `eth_call` at a block, it reads many contracts at that one
block in a single request.

See also PF-63.
- **Source:** [mds1/multicall3 README](https://github.com/mds1/multicall3/blob/main/README.md)
  for the address and the interface; at block 26499575, `getReserves()` of
  both pairs in PF-3 read directly and through `aggregate3`, equal.
- **Checked:** 2026-11-26

### PF-23

A V2 pair sends tokens with a low-level call to the token's
`transfer(to, amount)` and reverts with `UniswapV2: TRANSFER_FAILED` if that
call reverts or returns `false`. The pair discards the token's revert
reason. In `swap`, the pair reverts with `UniswapV2: INSUFFICIENT_OUTPUT_AMOUNT`
if both requested outputs are zero. It reverts with
`UniswapV2: INSUFFICIENT_INPUT_AMOUNT` if both inputs computed from its
balances are zero (PF-7). If the fee-adjusted product falls below the
required value in PF-7, the error is `UniswapV2: K`. Storing a balance
above 2^112 - 1 reverts with `UniswapV2: OVERFLOW`.

See also PF-7, PF-9.
- **Source:** [UniswapV2Pair.sol](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol)
  (`_safeTransfer`, `_update`, `swap`). On a local fork of block 26499575,
  lesson 10 saw three of these errors (`TRANSFER_FAILED`, `OVERFLOW` and
  `INSUFFICIENT_OUTPUT_AMOUNT`). Each zero-amount error requires zero on
  both sides of the pair.
- **Checked:** 2026-11-30

### PF-24

The Uniswap V2 and SushiSwap V2 factories sort the two token addresses
when creating a pair. The lower address is `token0` and the higher is
`token1`, so the same two tokens have the same order on both venues.

At block 26503367, lesson 11 read `token0()` and `token1()` from all
4,843 SushiSwap pools. For the 1,935 Uniswap pools it took the token order
from its `getPair` query. It used the SushiSwap order for matching pairs
and sorted the addresses for additional WETH pairs.

See also PF-3, PF-21, PF-81, PF-149.
- **Source:** `createPair` in the [Uniswap factory](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Factory.sol)
  and the [SushiSwap factory](https://github.com/sushiswap/v2-core/blob/master/contracts/UniswapV2Factory.sol).
  The search covered 6,778 pools, but [lesson 11's fork comparison](../lessons/11-three-hop-cycles/README.md)
  checked quotes only for the 41 saved routes. At the same block it read
  `token0()` and reserves at each hop. All 41 quotes matched the search at
  the saved inputs.
- **Checked:** 2026-11-30

### PF-25

DAI is the ERC-20 at `0x6B175474E89094C44Da98b954EedeAC495271d0F` with 18
decimals. Uniswap V2 has a USDC/DAI pair at
`0xAE461cA67B15dc8dc81CE7615e0320dA1A9aB8D5`.

See also PF-2, PF-117.
- **Source:** `decimals()` and `symbol()` ("DAI") read from the contract, and
  `getPair(DAI, USDC)` read from the Uniswap V2 factory in PF-2, all at block
  26503367. The address was not compared with the
  issuer's published list.
- **Checked:** 2026-11-27

### PF-55

The Uniswap V3 factory on Ethereum is
`0x1F98431c8aD98523631AE4a59f267346ea31F984`. Its `getPool` takes two token
addresses in either order and a fee in millionths. At block 19000000 the
lookup for USDC, WETH and fee 500 returned `0x88e6A0c2dDD26FEEb64F039a2c41296FcB3f5640`.
The pool reported USDC as token0, WETH as token1 and a tick spacing of 10.
The mainnet QuoterV2 is `0x61fFE014bA17989E743c5F6cB21bF9697530B21e`.

See also PF-57, PF-68, PF-81.
- **Source:** Mainnet addresses in [Uniswap's Ethereum deployments](https://developers.uniswap.org/docs/protocols/v3/deployments/v3-ethereum-deployments).
  See [UniswapV3Factory.createPool](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Factory.sol)
  for the two lookup orders. Lesson 16 read the factory and pool at block 19000000.
- **Checked:** 2026-11-30

### PF-56

In V3, `slot0.sqrtPriceX96` is the square root of the token1/token0 price
in raw units, scaled by 2^96. Squaring it and dividing by 2^192 gives
the price. The unrounded price at tick `t` is `1.0001^t`.
`TickMath.getSqrtRatioAtTick` uses fixed integer factors and rounds up
when converting the square root to Q64.96.
`slot0.tick` records which side of a boundary is active. At a boundary,
deriving the tick from the price alone can pick the wrong side.

See also PF-57, PF-58, PF-75.
- **Source:** [IUniswapV3PoolState.slot0](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/interfaces/pool/IUniswapV3PoolState.sol)
  and [TickMath](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/libraries/TickMath.sol).
- **Checked:** 2026-11-30

### PF-57

For an exact-input step, V3 first rounds the spendable input after the fee
down. With active liquidity `L` and scaled square root prices `a <= b`,
the token0 delta is `L * 2^96 * (b-a) / (a*b)` and the token1 delta is
`L * (b-a) / 2^96`. Input deltas round up and output deltas round down.
If the net input reaches the target, the fee is
`ceil(inputUsed * fee / (1000000 - fee))`. For a step that ends inside
the range, let `s` be the starting scaled price, `n` the net input and
`k = L * 2^96`. Token0 in gives `ceil(k*s / (k+n*s))`. If the denominator
would overflow 256 bits, core uses `ceil(k / (floor(k/s)+n))`. Token1 in
gives `s + floor(n*2^96/L)`. After the input delta for the actual price
move is accounted for, the rest of that step's gross input is its fee.

See also PF-55, PF-56.
- **Source:** [SwapMath.computeSwapStep](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/libraries/SwapMath.sol)
  and [SqrtPriceMath](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/libraries/SqrtPriceMath.sol).
  Lesson 16 compared six exact-input outputs and ending prices with QuoterV2 at block 19000000.
- **Checked:** 2026-11-30

### PF-58

V3 searches one 256-bit bitmap word at a time. A bit indexes a tick divided
by the pool's spacing. The lookup rounds negative ticks down. The pool's
`liquidity()` is the liquidity active at the current tick. A step can end
at an initialized tick or at the edge of a word with no eligible bit. Reaching
an initialized tick adds its signed `liquidityNet` when moving up in price
and subtracts it when moving down. The next search starts at the reached
tick going up and one tick below it going down.

See also PF-56, PF-59, PF-75.
- **Source:** [TickBitmap.nextInitializedTickWithinOneWord](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/libraries/TickBitmap.sol)
  and [UniswapV3Pool.swap](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Pool.sol).
- **Checked:** 2026-11-30

### PF-59

QuoterV2's `quoteExactInputSingle` calls the pool's swap and uses a callback
revert to carry the amount received and ending price back to the quoter.
A zero price limit selects the protocol extreme one unit inside the boundary.
The quoter also reports a tick count derived from the bitmap between the
starting and ending tick indices. Its endpoint rounding can include a bit
outside the prices traversed. At block 19000000, the count for 1,000,000 USDC
in on the PF-55 pool included tick 197780 even though the swap ended at
tick 197789.

See also PF-58, PF-60.
- **Source:** [QuoterV2](https://github.com/Uniswap/v3-periphery/blob/v1.3.0/contracts/lens/QuoterV2.sol)
  and [PoolTicksCounter](https://github.com/Uniswap/v3-periphery/blob/v1.3.0/contracts/libraries/PoolTicksCounter.sol).
  Lesson 16 compared the returned count with the initialized boundaries reached at block 19000000.
- **Checked:** 2026-11-30

### PF-60

During a V3 swap the pool transfers the output to the chosen recipient and
calls `uniswapV3SwapCallback` on the caller. A positive token delta is what
the caller owes. The pool checks that its input-token balance grew by at
least that amount. QuoterV2 instead ends the callback by reverting with the
quote data. Its gas estimate times that attempted pool call. Paying the
input and completing a two-hop route require a separate measurement.

See also PF-59, PF-69, PF-75, PF-80.
- **Source:** [UniswapV3Pool.swap](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Pool.sol)
  and [QuoterV2.quoteExactInputSingle](https://github.com/Uniswap/v3-periphery/blob/v1.3.0/contracts/lens/QuoterV2.sol).
  Lesson 16 paid the callback in each token on a local fork of block 19000000.
- **Checked:** 2026-11-30

### PF-74

The Uniswap V2 pair emits `Swap(address,uint256,uint256,uint256,uint256,address)`.
Its first log topic is
`0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822`.
The next two topics hold the caller (`sender`) and output recipient (`to`).
The four unsigned words in the data are `amount0In`, `amount1In`,
`amount0Out` and `amount1Out`. The subscripts refer to the pair's
`token0()` and `token1()`. The inputs are the amounts the pair infers from
its balances (PF-7). The outputs are the amounts it asked the tokens to
transfer. The pair emits the event after any swap callback has returned.

See also PF-7, PF-9, PF-69, PF-80, PF-125, PF-150.
- **Source:** [UniswapV2Pair.sol, v1.0.1](https://github.com/Uniswap/v2-core/blob/v1.0.1/contracts/UniswapV2Pair.sol)
  (`Swap`, `swap`, `token0`, `token1`). Topic computed with `cast keccak`.
- **Checked:** 2026-11-30

### PF-75

The Uniswap V3 pool emits `Swap(address,address,int256,int256,uint160,uint128,int24)`.
Its first log topic is
`0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67`.
The next two topics hold the caller (`sender`) and output recipient
(`recipient`). The first two data words are signed amounts for the pool's
`token0()` and `token1()`. A positive amount is owed to the pool. A
negative amount gives the quantity the pool pays out, by absolute value.
The remaining words are the price field `sqrtPriceX96`, active liquidity
and tick after the swap. The pool emits the event after the swap callback.

See also PF-56, PF-58, PF-60, PF-69, PF-80.
- **Source:** [IUniswapV3PoolEvents.sol, v1.0.0](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/interfaces/pool/IUniswapV3PoolEvents.sol),
  [pool token getters](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/interfaces/pool/IUniswapV3PoolImmutables.sol)
  and [UniswapV3Pool.swap](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Pool.sol).
  Topic computed with `cast keccak`.
- **Checked:** 2026-11-30

### PF-76

Tether's Ethereum USD₮ contract is `0xdac17f958d2ee523a2206206994597c13d831ec7`.
It reports the symbol `USDT` and uses 6 decimal places.

See also PF-81, PF-116, PF-117.
- **Source:** [Tether supported protocols, Ethereum Network](https://tether.to/en/supported-protocols/)
  lists the address. At block 26527180
  (`0xdaf88386ab49598c79a7f4e263658493f2223abf4d1bba7fdb5672888de859e5`),
  `symbol()` returned `USDT` and `decimals()` returned 6 in one
  Multicall3 read (PF-22).
- **Checked:** 2026-11-30

### PF-80

Uniswap V2 pairs emit `Swap` with four unsigned amounts in the data, in
the order `amount0In`, `amount1In`, `amount0Out`, `amount1Out`. The taker
receives output minus input on each side. In V3 the first two data words of
`Swap` are signed changes in the pool's balances. Negating them gives the
taker's two legs. V4 has a different `Swap` topic emitted by its PoolManager.
ERC-20 transfers and approvals, WETH deposits and withdrawals, and a V2
pair's `Sync` (PF-5) have separate event signatures.

See also PF-5, PF-60, PF-68, PF-69, PF-74, PF-75, PF-125, PF-150.
- **Source:** [V2 pair](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol),
  [V3 pool events](https://github.com/Uniswap/v3-core/blob/main/contracts/interfaces/pool/IUniswapV3PoolEvents.sol),
  [V4 PoolManager](https://github.com/Uniswap/v4-core/blob/main/src/interfaces/IPoolManager.sol),
  [ERC-20 events](https://eips.ethereum.org/EIPS/eip-20#events),
  [WETH9](https://github.com/gnosis/canonical-weth/blob/master/contracts/WETH9.sol).
  Lesson 22 matched the V2 and V3 pool logs to receipts on blocks
  26526888..26527187. It used the V4 topic only to count additional swaps.
- **Checked:** 2026-11-30

### PF-81

USDT is `0xdac17f958d2ee523a2206206994597c13d831ec7` and has 6 decimals.
The Uniswap V3 factory at `0x1f98431c8ad98523631ae4a59f267346ea31f984`
returns a pool by token pair and fee tier. Tier 500 means 0.05%. These
factory results and token orders were read at block 26527187.

| Pool | Address | token0 | token1 |
|---|---|---|---|
| Uniswap V2 USDC/WETH | `0xb4e16d0168e52d35cacd2c6185b44281ec28c9dc` | USDC | WETH |
| Uniswap V3 USDC/WETH 500 | `0x88e6a0c2ddd26feeb64f039a2c41296fcb3f5640` | USDC | WETH |
| Uniswap V3 WETH/USDT 500 | `0x11b815efb8f581194ae79006d24e0d814b7697f6` | WETH | USDT |

See also PF-2, PF-3, PF-24, PF-55, PF-68, PF-76, PF-103, PF-116, PF-117, PF-149.
- **Source:** [Tether supported protocols](https://tether.to/en/supported-protocols/),
  [Uniswap V3 deployments](https://developers.uniswap.org/docs/protocols/v3/deployments/v3-ethereum-deployments),
  [V3 factory interface](https://github.com/Uniswap/v3-core/blob/main/contracts/interfaces/IUniswapV3Factory.sol).
  Lesson 22 read `getPair` (PF-2), `getPool`, both token slots of each pool,
  and `decimals()` for the three tokens together through PF-22.
- **Checked:** 2026-11-30

### PF-82

In execution RPC results, `receipt.from` identifies the transaction sender.
`receipt.logs` includes events emitted during the whole transaction.
`logIndex` gives the log position in the block, and `transactionIndex` gives
the zero-based transaction position. The block's `miner` is its execution
fee recipient. Its `extraData` is arbitrary data and can include a label.
Its `parentHash` identifies the preceding block. Matching each parent hash
to the previous header's hash ties the window to its end block.

See also PF-134, PF-179.
- **Source:** [Execution API receipts](https://github.com/ethereum/execution-apis/blob/main/src/schemas/receipt.yaml),
  [block schema](https://github.com/ethereum/execution-apis/blob/main/src/schemas/block.yaml),
  [Ethereum JSON-RPC](https://ethereum.org/en/developers/apis/json-rpc/).
  Lesson 22 checked receipt transaction hashes, indices and block hashes
  against the selected pool logs on blocks 26526888..26527187. It also
  checked all 119 parent links on blocks 26527738..26527857.
- **Checked:** 2026-11-30

### PF-83

For a Fulu block, the Beacon API's `GET /eth/v1/beacon/blinded_blocks/{slot}`
returns the validator's `proposer_index` and the execution payload header's
`block_hash` in the same block message. On mainnet in the lesson 22 window,
`(timestamp - genesis_time) / SECONDS_PER_SLOT` gave the slot, with genesis
time 1606824023 and 12 seconds per slot.

- **Source:** [Beacon API blinded block](https://github.com/ethereum/beacon-APIs/blob/master/apis/beacon/blocks/blinded_block.yaml),
  [consensus slot clock](https://github.com/ethereum/consensus-specs/blob/master/specs/bellatrix/beacon-chain.md#compute_timestamp_at_slot).
  Lesson 22 read `/eth/v1/beacon/genesis` and `/eth/v1/config/spec` and
  matched all 65 candidate-bearing execution hashes on blocks 26526888..26527187.
- **Checked:** 2026-11-30

### PF-103

For the tokens in PF-1, the USDC/WETH pair is
`0xB4e16d0168e52d35CaCD2c6185b44281Ec28C9Dc` on Uniswap V2 and
`0x397FF1542f962076d0BFE58eA045FfA2d347ACa0` on SushiSwap V2. Taking
USDC from the Uniswap pair and paying it back in WETH during the callback
(PF-9) costs the ordinary swap price (PF-4). The input already covers the
pair's fee. The pair adds no separate borrowing charge.

See also PF-1, PF-4, PF-7, PF-8, PF-9, PF-81, PF-149.
- **Source:** [Circle's mainnet USDC addresses](https://developers.circle.com/stablecoins/usdc-contract-addresses)
  and the [verified WETH9 deployment](https://eth.blockscout.com/address/0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2?tab=contract)
  confirm the tokens in PF-1. WETH9's `deposit` shows the wrapping operation
  in PF-8. See `swap` at the [Uniswap pair](https://eth.blockscout.com/address/0xB4e16d0168e52d35CaCD2c6185b44281Ec28C9Dc?tab=contract)
  and the [SushiSwap pair](https://eth.blockscout.com/address/0x397FF1542f962076d0BFE58eA045FfA2d347ACa0?tab=contract)
  for the verified fee checks, and [Uniswap's cross-token flash swap guide](https://developers.uniswap.org/docs/protocols/v2/guides/flash-swaps#multi-token)
  for the repayment price.
- **Checked:** 2026-11-30

### PF-104

The Aave V3 Ethereum Core Pool is
`0x87870Bca3F3fD6335C3F4ce8392D69350B4fA4E2`.
`flashLoanSimple` sends the asset from its reserve's aToken to the receiver.
The Pool then calls `executeOperation(asset, amount, premium, initiator, params)`
on the receiver. It requires a true return value and pulls the principal plus
the premium from the receiver into the aToken with `transferFrom`. The
receiver must have the balance and approve the Pool by the time the callback
returns. Insufficient WETH allowance makes WETH9 revert with empty data.
The Pool propagates that failure, reverting the loan and the work done in
the callback. This form of loan requires no collateral and opens no debt
position.

At block 26527187, the Pool's `FLASHLOAN_PREMIUM_TOTAL()` returned 5 basis
points. For a WETH amount in wei, the premium in wei is
`amount * premiumBps / 10000`, rounded up. `getReserveAToken(asset)`
returns the repayment destination.

See also PF-105.
- **Source:** [Aave Ethereum address book](https://github.com/aave-dao/aave-address-book/blob/638316332f5dbf5ac7ad16383bcd9b6d7ff6c4bf/src/AaveV3Ethereum.sol),
  [Aave flash loan guide](https://aave.com/docs/aave-v3/guides/flash-loans),
  [verified Pool implementation](https://eth.blockscout.com/address/0x4295Fe69b3e978Eb511e4558B4407AD871612fCb?tab=contract),
  [simple loan and repayment logic](https://github.com/aave-dao/aave-v3-origin/blob/8305565ae342f1773c42cd2e4593f175fe5968a0/src/contracts/protocol/libraries/logic/FlashLoanLogic.sol#L167-L244)
  and [verified WETH9 source](https://eth.blockscout.com/address/0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2?tab=contract).
  The Pool's premium getter and its proxy implementation slot were read at
  block 26527187. The slot pointed to the implementation linked above.
- **Checked:** 2026-11-30

### PF-105

The Balancer V2 Vault is `0xBA12222222228d8Ba445958a75a0704d566BF2C8`.
In `flashLoan`, the Vault records its balance of each token and sends each
principal to the receiver. It passes all the amounts and fees to
`receiveFlashLoan(tokens, amounts, feeAmounts, userData)`. The receiver
transfers the principal and fee back to the Vault inside the callback.
On return, the Vault first checks that each balance reached its starting
balance (error `BAL#515`), then that the increase covers the fee (error
`BAL#602`). Either failure reverts the loan and its callback. The Vault can
therefore lend without collateral.

For a WETH amount in wei, the fee in wei is
`amount * getFlashLoanFeePercentage() / 10^18`, rounded up.
At block 26527187, the Vault's `getProtocolFeesCollector()`
returned `0xce88686553686DA562CE7Cea497CE749DA109f9F` and that contract's
`getFlashLoanFeePercentage()` returned zero.

See also PF-104.
- **Source:** [Balancer V2 Ethereum deployment](https://github.com/balancer/balancer-deployments/blob/b55dc2b8a46bce8f27aed5a3b03f719f662f860a/v2/tasks/20210418-vault/output/mainnet.json),
  [Vault repayment checks](https://github.com/balancer/balancer-v2-monorepo/blob/e91a2b643a49856f51a648d175667c1b48cf3377/pkg/vault/contracts/FlashLoans.sol#L47-L82),
  [Vault fee calculation](https://github.com/balancer/balancer-v2-monorepo/blob/e91a2b643a49856f51a648d175667c1b48cf3377/pkg/vault/contracts/Fees.sol#L55-L61),
  [fixed-point multiplication](https://github.com/balancer/balancer-v2-monorepo/blob/e91a2b643a49856f51a648d175667c1b48cf3377/pkg/solidity-utils/contracts/math/FixedPoint.sol)
  and [Balancer error codes](https://github.com/balancer/balancer-v2-monorepo/blob/e91a2b643a49856f51a648d175667c1b48cf3377/pkg/interfaces/contracts/solidity-utils/helpers/BalancerErrors.sol).
  Collector and rate read at block 26527187.
- **Checked:** 2026-11-30

### PF-109

On the WETH contract in PF-1, `withdraw(wad)` debits `wad` from the
caller's WETH balance and sends the caller `wad` wei of ETH.

See also PF-8.
- **Source:** [WETH9.sol, `withdraw`](https://github.com/gnosis/canonical-weth/blob/master/contracts/WETH9.sol).
  On a local fork of block 26499325, withdrawing 244384180092141387 units
  reduced WETH's ETH balance by that many wei. The calling contract sent
  the same amount on to the test fee recipient.
- **Checked:** 2026-11-30

### PF-113

Under Ethereum's Osaka rules, an ordinary call transaction with an empty
access list pays a base of 21,000 gas. Let `t` be the number of zero bytes
in the calldata plus four times the number of nonzero bytes. For the plain
calls in lesson 28, receipt gas is `21,000 + max(4*t + net_execution, 10*t)`.
Net execution is execution gas after subtracting the applied refund.
PF-6 gives the price paid for that gas.

See also PF-115, PF-121, PF-135.
- **Source:** [EIP-7623](https://eips.ethereum.org/EIPS/eip-7623)
  (regular calldata charge and floor).
- **Checked:** 2026-11-30

### PF-114

Warmth lasts for one transaction. The sender, destination, precompiles and
block fee recipient start warm. For the calls and account probes in lesson
28, a cold account costs 2,500 gas more than a warm one. An `SLOAD` on a
cold slot costs 2,000 more than a warm read. An `SSTORE` to a cold slot pays
2,100 in addition to the write charge. Storage warmth follows the account
that owns the slot, including during a `DELEGATECALL`.

See also PF-135.
- **Source:** [EIP-2929](https://eips.ethereum.org/EIPS/eip-2929)
  (accessed addresses and storage keys),
  [EIP-3651](https://eips.ethereum.org/EIPS/eip-3651) (warm fee recipient).
- **Checked:** 2026-11-30

### PF-115

An `SSTORE` that restores an originally nonzero slot can earn a refund.
The refund depends on the slot's original, current and new values.
The applied refund is capped at one fifth of gas spent before refunds.
On the lesson 28 fork of block 26,499,325, each pair restored its swap
lock and contributed 2,800 gas to the applied refund.

See also PF-113, PF-121, PF-135.
- **Source:** [EIP-2200](https://eips.ethereum.org/EIPS/eip-2200)
  (restoring the original value), [EIP-2929](https://eips.ethereum.org/EIPS/eip-2929)
  (write and warm-read gas), [EIP-3529](https://eips.ethereum.org/EIPS/eip-3529)
  (refund limit). The two lock writes were checked in the local baseline trace.
- **Checked:** 2026-11-30

### PF-116

Curve lists the Ethereum 3pool swap contract as
`0xbEbc44782C7dB0a1A60Cb6fe97d0b483032FF1C7`. The coin index in
`coins(uint256)` and `balances(uint256)` is 0 for DAI, 1 for USDC and
2 for USDT (`0xdAC17F958D2ee523a2206206994597C13D831ec7`). The swap
math uses these stored balances. The public views `A()` and `fee()`
return the current amplification and swap fee. `get_dy(int128,int128,uint256)`
quotes raw units of the second coin for raw units of the first.
`exchange(int128,int128,uint256,uint256)` takes the same inputs and a
minimum output, transfers the tokens and has no return value.

See also PF-76, PF-81, PF-117, PF-119.
- **Source:** [Curve deployment list, Base Pools](https://curve.readthedocs.io/ref-addresses.html#base-pools),
  [verified 3pool contract and ABI](https://etherscan.io/address/0xbEbc44782C7dB0a1A60Cb6fe97d0b483032FF1C7#code).
  Coin addresses, token decimals, stored balances, A and fee read at block
  16805000. Both DAI/USDC exchange directions executed on a local fork.
- **Checked:** 2026-11-30

### PF-117

This 3pool puts balances and swap inputs on an 18-decimal scale. Its
`RATES / PRECISION` factors are 1 for DAI and 10^12 for both USDC and USDT.
`A()` includes any ramp in force at the block timestamp. The invariant
uses `Ann = 3 * A()`. The fee fraction is `fee() / 10^10`.

See also PF-1, PF-25, PF-76, PF-81, PF-116, PF-118, PF-119.
- **Source:** [Verified 3pool contract](https://etherscan.io/address/0xbEbc44782C7dB0a1A60Cb6fe97d0b483032FF1C7#code)
  (`RATES`, `_xp`, `_A`, `get_D`, `FEE_DENOMINATOR`). At block 16805000
  the three ERC-20 `decimals()` calls returned 18, 6 and 6.
- **Checked:** 2026-11-30

### PF-118

For three positive scaled balances `x`, let `S = sum(x)`. The continuous
invariant satisfies `Ann*S = (Ann-1)*D + D^4/(27*product(x))`. The
contract starts with `D = S`. Each iteration starts `P = D`, replaces
`P` by `P*D // (3*x[k])` for each coin in index order, then replaces
`D` by `(Ann*S + 3*P)*D // ((Ann-1)*D + 4*P)`.

To price a swap, keep that D and add the scaled input to the input
balance. Skip the output coin, sum the other two balances into `T`,
and accumulate `c` from D in the same order as P above, skipping the
output coin. Then `c = c*D // (3*Ann)` and `b = T + D // Ann`.
Starting at `y = D`, update `y = (y*y + c) // (2*y + b - D)`.
Both loops stop when consecutive values differ by at most one or after
255 iterations. Each division in the updates rounds down.

See also PF-117, PF-119, PF-120.
- **Source:** [Verified 3pool contract](https://etherscan.io/address/0xbEbc44782C7dB0a1A60Cb6fe97d0b483032FF1C7#code)
  (`get_D`, `get_y`), [Curve's derivation of the invariant](https://docs.curve.finance/assets/pdf/whitepaper_stableswap.pdf).
  The resulting quotes matched all 18 sampled calls at block 16805000.
- **Checked:** 2026-11-30

### PF-119

The 3pool subtracts one scaled unit from the decrease in the output
balance. For this gross amount, `get_dy` converts to raw output units,
then subtracts the fee rounded down. `exchange` deducts the rounded-down
fee in scaled units, then converts the remainder to raw units. The two
orders can differ for a six-decimal output. The admin share comes from
the fee already charged.

See also PF-116, PF-117, PF-118.
- **Source:** [Verified 3pool contract](https://etherscan.io/address/0xbEbc44782C7dB0a1A60Cb6fe97d0b483032FF1C7#code)
  (`get_dy`, `exchange`). At block 16805000 the view returned 1020683101
  raw USDC for 1000 DAI plus 37 raw DAI units. The exchange arithmetic
  gives 1020683100 for that input.
- **Checked:** 2026-11-30

### PF-120

With scaled balances near equality, StableSwap amplification keeps
the marginal rate close to one across a range of trades. As an output
coin grows scarce, each further input buys less. For the smooth,
fee-free marginal price of coin j per coin i, differentiate the
invariant in PF-118 while holding D and the third balance fixed.
Writing `P = D^4/(27*product(x))` gives
`-dx[j]/dx[i] = (Ann + P/x[i]) / (Ann + P/x[j])` in scaled units.

See also PF-118.
- **Source:** [Curve StableSwap paper, figures 1–2 and invariant](https://docs.curve.finance/assets/pdf/whitepaper_stableswap.pdf).
  The derivative follows from the invariant. It describes the limit
  before integer rounding and fees.
- **Checked:** 2026-11-30

### PF-121

At block 16805000 an ordinary Ethereum call transaction starts with
21,000 intrinsic gas before calldata and access-list charges. A refund
can reduce total gas charged by at most one fifth. Even applying that
cap to the base alone gives a lower bound of 16,800 charged gas for a
transaction in this lesson.

See also PF-113, PF-115, PF-135.
- **Source:** [EIP-1559, specification](https://eips.ethereum.org/EIPS/eip-1559#specification),
  [EIP-3529, refund cap](https://eips.ethereum.org/EIPS/eip-3529#specification).
- **Checked:** 2026-11-30

### PF-123

Receipt status `0x0` means the top-level execution failed. Its ETH value
transfer rolls back, and the sender pays the fees in PF-6. Status `0x1`
means success. When sender and destination are the same address, the
top-level value debits and credits the same balance.

See also PF-6.
- **Source:** [EIP-658, receipt status](https://eips.ethereum.org/EIPS/eip-658),
  [EIP-140, rollback](https://eips.ethereum.org/EIPS/eip-140),
  [Geth, `Transfer`](https://github.com/ethereum/go-ethereum/blob/v1.15.11/core/evm.go).
- **Checked:** 2026-11-30

### PF-125

A successful Uniswap V2 swap emits one `Sync` (PF-5) followed by one
`Swap`. The four data words of `Swap`, in order, are `amount0In`,
`amount1In`, `amount0Out` and `amount1Out`. Each token's net flow into the
pair is its input minus its output. A flash swap can repay the same token
it withdrew. The other token's net flow can be zero. Repayment can also
increase both reserves while satisfying the fee-adjusted invariant. The `Swap` topic is
`0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822`.

See also PF-5, PF-7, PF-9, PF-69, PF-74, PF-80, PF-150.
- **Source:** [UniswapV2Pair.sol](https://github.com/Uniswap/v2-core/blob/816075049f811f1b061bca81d5d040b96f4c07eb/contracts/UniswapV2Pair.sol#L159-L170)
  (`Swap`, `_update`, `swap`) and [Uniswap's single-token flash swap example](https://developers.uniswap.org/docs/protocols/v2/guides/flash-swaps#single-token).
  The topic was computed from the event signature.
- **Checked:** 2026-11-30

### PF-126

When liquidity is added or removed, the Uniswap V2 pair's `_mintFee` reads
`feeTo` from the factory. If both `feeTo` and the saved reserve product
`kLast` are nonzero, the pair compares the square roots of the current and
saved reserve products. Sufficient growth mints LP tokens to `feeTo` and
reduces existing LPs' share of the pool. Allocating the pool's trading fees
(PF-4) to LPs requires accounting for those new tokens.

See also PF-4.
- **Source:** [UniswapV2Pair.sol](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol)
  (`_mintFee`, `mint`, `burn`).
- **Checked:** 2026-11-30

### PF-133

Let `r` be the SushiSwap USDC price per WETH divided by the Uniswap V2
price. Before rounding and price impact, the two directions of a round trip
return `(997/1000)² × r` and `(997/1000)² / r` per unit of input (PF-4).
Neither exceeds one for `(997/1000)² ≤ r ≤ (1000/997)²`. Measured as
`10,000 × (r − 1)`, this band runs from −59.91 to about +60.271084 bps.
Outside it, an integer trade still has to cover both swaps' rounding and
price impact to make a profit.

See also PF-4.
- **Source:** Derived from [UniswapV2Library.getAmountOut](https://github.com/Uniswap/v2-periphery/blob/master/contracts/libraries/UniswapV2Library.sol) using the fee for both pairs in PF-4.
- **Checked:** 2026-11-30

### PF-134

Ethereum executes a block's transactions in index order. Each transaction
finishes and produces its logs before the next transaction runs. Another
transaction cannot execute between two logs of the same transaction.

See also PF-82, PF-179.
- **Source:** [Ethereum execution specification](https://github.com/ethereum/execution-specs/blob/master/src/ethereum/forks/osaka/fork.py), `apply_body` and `process_transaction`.
- **Checked:** 2026-11-30

### PF-135

A type-2 transaction calling a contract pays intrinsic gas for its base
charge and calldata. During execution, an account or storage access can
cost less if it was already accessed in that transaction. Any gas refund
is applied after execution. A pair of `gasleft()` readings inside a call
therefore cannot give the transaction total on its own.

See also PF-113, PF-114, PF-115, PF-121.
- **Source:** [EIP-1559, specification](https://eips.ethereum.org/EIPS/eip-1559#specification),
  [EIP-2929, storage read changes](https://eips.ethereum.org/EIPS/eip-2929#storage-read-changes),
  [EIP-3529, backwards compatibility](https://eips.ethereum.org/EIPS/eip-3529#backwards-compatibility).
- **Checked:** 2026-11-30

### PF-137

Before an EIP-1559 transaction executes, the sender must have enough ETH for
the value it sends plus `gas_limit * max_fee_per_gas`. ETH or tokens earned
during execution cannot fund this upfront check.

- **Source:** [EIP-1559 specification](https://eips.ethereum.org/EIPS/eip-1559#specification),
  sender balance checks before `execute_transaction`.
- **Checked:** 2026-11-30

### PF-149

For Ethereum mainnet USDC and WETH (PF-1), the Uniswap V2 factory in PF-2
returned `0xb4e16d0168e52d35cacd2c6185b44281ec28c9dc` from `getPair(USDC,WETH)`
at block 26527347. At that block the pair returned USDC from `token0()`
and WETH from `token1()`.

See also PF-2, PF-3, PF-24, PF-68, PF-81, PF-103.
- **Source:** The three contract reads above in one pinned Multicall3
  `eth_call` (PF-22) through MEV Blocker at block 26527347.
- **Checked:** 2026-11-30

### PF-150

A Uniswap V2 pair emits `Sync` immediately before `Swap` during a swap.
The four data words of `Swap` are `amount0In`, `amount1In`, `amount0Out`
and `amount1Out`, in that order. The fee check uses each token's gross
input. When output and repayment use the same token (PF-9), the opposite
reserve can stay unchanged.

See also PF-5, PF-7, PF-9, PF-69, PF-74, PF-80, PF-125.
- **Source:** [UniswapV2Pair events](https://github.com/Uniswap/v2-core/blob/816075049f811f1b061bca81d5d040b96f4c07eb/contracts/UniswapV2Pair.sol#L44-L54),
  [reserve update](https://github.com/Uniswap/v2-core/blob/816075049f811f1b061bca81d5d040b96f4c07eb/contracts/UniswapV2Pair.sol#L73-L79)
  and [swap accounting and event order](https://github.com/Uniswap/v2-core/blob/816075049f811f1b061bca81d5d040b96f4c07eb/contracts/UniswapV2Pair.sol#L159-L170).
- **Checked:** 2026-11-30

### PF-179

Ethereum numbers logs from zero across all receipts in a block. A receipt's
`logsBloom` includes bits for each log's emitting address and topics. It is
zero exactly when the receipt has no logs. Repeated logs can set the same
bits, so the bloom cannot give the log count. The header's bloom combines
the receipt blooms with bitwise OR. A receipt read by transaction hash
includes the block hash, transaction index and logs.

See also PF-82, PF-134.
- **Source:** Geth v1.16.5 [log indexing](https://github.com/ethereum/go-ethereum/blob/v1.16.5/core/types/receipt.go#L353-L375) and [bloom construction](https://github.com/ethereum/go-ethereum/blob/v1.16.5/core/types/bloom9.go#L99-L125), and the Ethereum execution API [receipt schema](https://github.com/ethereum/execution-apis/blob/main/src/schemas/receipt.yaml).
- **Checked:** 2026-11-30

### PF-187

Uniswap's Ethereum deployment and Circle's mainnet list identify the WETH
and native USDC in PF-1. Their tier-500 pool and QuoterV2 are in PF-55.
For that pool, the price in PF-56 is in raw WETH per raw USDC.
QuoterV2's `quoteExactOutputSingle` reports how much input the pool needs
to deliver a specified output. With a zero price limit it checks that the
swap delivers that whole output. Both this quote and the exact-input quote
in PF-59 use the pool's fee and liquidity at the queried state.
EIP-1898 lets `eth_call` identify that state by block hash. Setting
`requireCanonical` to true asks the node to reject a noncanonical block.

- **Source:** [Uniswap Ethereum deployments](https://developers.uniswap.org/docs/protocols/v3/deployments/v3-ethereum-deployments),
  [Circle USDC deployments](https://developers.circle.com/stablecoins/usdc-contract-addresses),
  [QuoterV2](https://github.com/Uniswap/v3-periphery/blob/v1.3.0/contracts/lens/QuoterV2.sol)
  and [EIP-1898](https://eips.ethereum.org/EIPS/eip-1898).
  At Ethereum block 26525855, the factory returned the PF-55 pool. Buying
  exactly 0.1 WETH there quoted 167.812340 USDC.
- **Checked:** 2026-11-30

### PF-200

A chain reorganization can replace a block with another at the same height.
An `eth_call` can select the state of a specific block by passing its
`blockHash` in the block parameter. With `requireCanonical: true`, the node
should return an error if that hash is outside its canonical chain at the
time of the call.

- **Source:** [EIP-1898](https://eips.ethereum.org/EIPS/eip-1898#specification).
- **Checked:** 2026-11-30

### PF-236

Since EIP-4844, the block header's `blobGasUsed` is the sum of the blob gas
used by its transactions. The execution RPC reports each blob transaction's contribution
in the receipt's `blobGasUsed`. These gas totals can be compared before
using the receipts to calculate burn under PF-6.

- **Source:** [EIP-4844 execution-layer validation](https://eips.ethereum.org/EIPS/eip-4844#execution-layer-validation)
  and [Ethereum Execution APIs, receipt fields](https://ethereum.github.io/execution-apis/api/methods/eth_getTransactionReceipt/).
- **Checked:** 2026-11-30

### PF-237

When no extra data is configured, Geth v1.17.3 RLP-encodes a list containing
the packed client version, the string `geth`, the Go runtime version and
the operating system. It discards extra data that exceeds the size limit.

- **Source:** [Geth v1.17.3, `makeExtraData`](https://github.com/ethereum/go-ethereum/blob/v1.17.3/eth/backend.go#L375-L389).
- **Checked:** 2026-11-30

### PF-248

Active Kalshi prediction markets accept quantities in increments of 0.01
contract. Order prices in dollars have at most four decimal places.
Multiplying such a price by a valid quantity gives a gross cost in whole
millionths of a dollar.

- **Source:** [Fixed-point representation](https://docs.kalshi.com/getting_started/fixed_point_migration.md#fractional-contracts),
  [API changelog](https://docs.kalshi.com/changelog.md). The April 17, 2026
  entry confirms fractional sizes for all active prediction markets.
- **Checked:** 2026-11-30

### PF-249

For the 2027 NBA title, Polymarket gives a shared title to the declared
winner whose listed team name comes first alphabetically. Kalshi pays
each declared co-champion's Yes holders an equal share of one dollar,
rounded down to cents. Its No holders receive one dollar minus that Yes
payout. On both venues a Boston Yes pays zero if two other teams share
the title on time.

- **Source:** [Polymarket's Boston market](https://gamma-api.polymarket.com/markets/2243297),
  [Kalshi title terms, page 1](https://assets.kalshi.com/contract_terms/TITLE.pdf#page=1).
- **Checked:** 2026-11-30

### PF-266

During a PancakeSwap V3 swap the pool calls
`pancakeV3SwapCallback(int256,int256,bytes)` on the swap caller
(selector `0x23a69e75`). After checking payment, the pool emits
`Swap(address,address,int256,int256,uint160,uint128,int24,uint128,uint128)`.
Its topic is `0x19b47279256b2a23a1665c810c8d55a1758940ee09377d4f8d26497a3577dc83`.
The sender and recipient are indexed. The seven data words end with the
protocol fees in token0 and token1.

- **Source:** [PancakeSwap V3 swap settlement](https://github.com/pancakeswap/pancake-v3-contracts/blob/986847948755cba528324d41be19480731c36c2a/projects/v3-core/contracts/PancakeV3Pool.sol#L802-L817),
  [callback interface](https://github.com/pancakeswap/pancake-v3-contracts/blob/986847948755cba528324d41be19480731c36c2a/projects/v3-core/contracts/interfaces/callback/IPancakeV3SwapCallback.sol#L16-L20)
  and [pool event declaration](https://github.com/pancakeswap/pancake-v3-contracts/blob/986847948755cba528324d41be19480731c36c2a/projects/v3-core/contracts/interfaces/pool/IPancakeV3PoolEvents.sol#L74-L84).
  Selector and topic computed with `cast sig` and `cast keccak`.
- **Checked:** 2026-11-30

### PF-270

A V3 pool emits `Mint(address,address,int24,int24,uint128,uint256,uint256)`
with topic `0x7a53080ba414158be7ec69b987b5fb7d07dee101fe85488f0853ae16239d0bde`.
The indexed fields are the position owner, lower tick and upper tick. The
four data words give the pool caller, the liquidity added and the token0 and
token1 amounts required. The caller can mint for a different owner.
The new liquidity is active when `tickLower <= currentTick < tickUpper`.

See also PF-56, PF-58, PF-75.

- **Source:** [V3 pool events](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/interfaces/pool/IUniswapV3PoolEvents.sol)
  and [UniswapV3Pool.mint and _modifyPosition](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Pool.sol).
  Lesson 33 checked the event signature with `cast keccak`.
- **Checked:** 2026-11-30

### PF-271

`Burn(address,int24,int24,uint128,uint256,uint256)` has topic
`0x0c396cd989a39f4459b5fa1aed6a9a8dcdbc45908acfd67e028cd568da98982c`.
Its indexed fields match PF-270. Its three data words give the liquidity
removed and the token0 and token1 principal credited to the position. A
zero-liquidity burn updates fees on an existing position.

Within each pool, `positions(bytes32)` uses the Keccak-256 digest of the
20-byte owner followed by the two signed three-byte ticks, lower then upper.
It returns liquidity, the last two fee-growth readings, and the two amounts
owed. Several deposits by one owner at the same ticks share this balance.

- **Source:** [V3 pool events](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/interfaces/pool/IUniswapV3PoolEvents.sol),
  [UniswapV3Pool.burn](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Pool.sol)
  and [Position.get and update](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/libraries/Position.sol).
  Lesson 33 checked the event signature and two packed position keys with `cast keccak`.
- **Checked:** 2026-11-30

### PF-272

`Collect(address,address,int24,int24,uint128,uint128)` has topic
`0x70935338e69775456a85ddef226c395fb668b63fa0115f5f20610b388e6ca9c0`.
It indexes the owner and both ticks. Its data gives the recipient and the two
token amounts transferred. For each token, collection pays the smaller of
the amount requested and the amount owed. The rest stays in the position.

A mint or burn credits fees from the change in fee growth inside the range.
For each token it multiplies this change by the position's previous
liquidity, divides by 2^128 and rounds down. A collection pays amounts
already credited. These can include old balances and the principal from
PF-271. For an isolated, fully burned position that started empty and
recovered its principal, total collections less that principal give the
fees collected in each token.

- **Source:** [V3 pool events](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/interfaces/pool/IUniswapV3PoolEvents.sol),
  [UniswapV3Pool.collect](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Pool.sol)
  and [Position.update](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/libraries/Position.sol).
  Lesson 33 checked the event signature with `cast keccak`.
- **Checked:** 2026-11-30

### PF-273

`Initialize(uint160,int24)` has topic
`0x98636036cb66a9c19a37435efc1e90142190214e8abeb821bdba3f2990dd4c95`.
It has no indexed arguments. Its two data words give the initial square
root price and tick. At a position boundary, `liquidityGross` counts all
liquidity referencing the tick. Removing one position clears the bitmap bit
only if the remaining gross liquidity is zero. Net liquidity can be zero at
a shared, initialized boundary.

The pool's `swap` call specifies direction, signed amount and square root
price limit. A positive amount fixes input and a negative amount fixes
output. Reaching the price limit can leave the request partly filled. The
PF-75 event gives the resulting deltas. The original request and limit are
available in the pool call data.

For an exact-output step ending inside a range, let `q` be output still
required, `s` the starting scaled price, `L` active liquidity and
`k = L * 2^96`. Token1 out gives `s - ceil(q * 2^96 / L)`. Token0 out
gives `ceil(k * s / (k - q * s))`. A step can reach a tick boundary or the
price limit first. Core caps its output at the request remaining and rounds
the input and its fee up (PF-57).

- **Source:** [V3 pool events](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/interfaces/pool/IUniswapV3PoolEvents.sol),
  [Tick.update](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/libraries/Tick.sol),
  [UniswapV3Pool.swap](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Pool.sol),
  [SwapMath](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/libraries/SwapMath.sol)
  and [SqrtPriceMath](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/libraries/SqrtPriceMath.sol).
  Lesson 33 checked the event signature with `cast keccak`.
- **Checked:** 2026-11-30

### PF-274

In a post-Merge execution block, start with the fee recipient's ETH balance
change from parent to block end. Subtract all transaction priority fees
(PF-6) and any beacon withdrawals to that address (one gwei is 10^9 wei).
Add back the gas charged to transactions it sent, including any blob fees.
The residual measures net ETH flow across the whole block. Other transactions
can pay the same address or receive ETH from it.

A full transaction trace can isolate inflows and outflows for that
transaction. Count value transferred across the fee recipient's account
boundary by successful calls, contract creations and self-destructs. Discard
frames under a revert. `DELEGATECALL` and `CALLCODE` execute code in the
caller's account context. `STATICCALL` transfers no ETH.

See also PF-82, PF-179.

- **Source:** [Block and ommer rewards after the Merge](https://eips.ethereum.org/EIPS/eip-3675#block-and-ommer-rewards),
  [withdrawals](https://eips.ethereum.org/EIPS/eip-4895), [blob gas accounting](https://eips.ethereum.org/EIPS/eip-4844#gas-accounting),
  [execution-layer system instructions](https://github.com/ethereum/execution-specs/blob/master/src/ethereum/forks/cancun/vm/instructions/system.py)
  and [Geth callTracer](https://geth.ethereum.org/docs/developers/evm-tracing/built-in-tracers#calltracer).
- **Checked:** 2026-11-30

### PF-275

At Ethereum block 20002047, the PF-55 factory returned the five pools
below for these token addresses and fee tiers. Their order is by swap count
in blocks 20000000 through 20002047 inclusive. WETH and USDC use the
addresses in PF-1 and USDT uses the address in PF-76. In the same block,
`symbol()` returned PEW at `0x382ea807a61a418479318efd96f1efbc5c1f2c21`
and PEPEW at `0x8a915282bab9985ea4c13ad35b53403644ebeace`. Both tokens
returned 18 from `decimals()`.

| Pool | token0 | token1 | Fee (millionths) |
|---|---|---|---:|
| `0x757d8d585ee1488097305bcb0fcec1ac4a55e9d6` | `0x382ea807a61a418479318efd96f1efbc5c1f2c21` | WETH | 10000 |
| `0x88e6a0c2ddd26feeb64f039a2c41296fcb3f5640` | USDC | WETH | 500 |
| `0x11b815efb8f581194ae79006d24e0d814b7697f6` | WETH | USDT | 500 |
| `0x0b8383c2187d809bffcdce04c0d8f13312ffe6a9` | `0x8a915282bab9985ea4c13ad35b53403644ebeace` | WETH | 10000 |
| `0x37ea8f1188ab0fae47cba3469a295e8da5442189` | `0x382ea807a61a418479318efd96f1efbc5c1f2c21` | WETH | 3000 |

- **Source:** Lesson 33 read each pool's `token0()`, `token1()` and `fee()`
  at block 20002047, then checked `getPool(token0, token1, fee)` at that same
  block through PF-22. [Uniswap V3 factory](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Factory.sol).
- **Checked:** 2026-11-30

### PF-276

The Aave V3 Ethereum Core Pool in PF-104 emits
`LiquidationCall(address,address,address,uint256,uint256,address,bool)`.
Its first topic is
`0xe413a321e8681d831f4dbccbca790d2952b56f977908e45be37335533e005286`.
The three indexed topics identify the collateral asset, debt asset and
borrower, in that order. The four data words give the actual debt repaid,
collateral awarded, Pool caller and `receiveAToken` flag. Both amounts use
the corresponding underlying token's smallest unit. A true flag means the
liquidator received aTokens. A false flag means it received the underlying.
The Pool caller can be a contract called by the transaction sender.

- **Source:** [Aave's Ethereum address book for August 2024](https://github.com/aave-dao/aave-address-book/blob/19649cad1cbf51d22a978770e03aac99721b0cfa/src/AaveV3Ethereum.sol#L8-L17),
  [V3.1 Pool event declaration](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/interfaces/IPool.sol#L167-L186)
  and [event emission](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/protocol/libraries/logic/LiquidationLogic.sol#L215-L241).
- **Checked:** 2026-11-30

### PF-277

In Aave V3.1, the Pool converts the covered debt into collateral units at
oracle prices. It multiplies by the collateral reserve's configured
liquidation bonus. The multiplier includes principal, so 10,500 basis
points would award 5% extra collateral before fees. If the collateral belongs
to the borrower's active efficiency-mode category, the category sets the
bonus. V3.1 can also use a configured category price source. The Pool caps
the award at the borrower's available collateral and adjusts the debt
payment when this cap binds.

The reserve's liquidation protocol fee applies to the bonus portion. The
Pool deducts this fee before it emits the collateral amount in PF-276 and
sends the fee to the treasury separately. Valuing the two event legs
therefore gives an oracle mark for the bonus after the protocol fee and
before transaction or trading costs.

- **Source:** [Aave release dates](https://aave.com/docs/resources/changelog#aave-v31),
  [V3.1 bonus and price-source selection](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/protocol/libraries/logic/LiquidationLogic.sol#L399-L432),
  [debt, collateral and fee calculation](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/protocol/libraries/logic/LiquidationLogic.sol#L467-L525),
  [treasury transfer](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/protocol/libraries/logic/LiquidationLogic.sol#L199-L218)
  and [basis-point arithmetic](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/protocol/libraries/math/PercentageMath.sol#L7-L16).
- **Checked:** 2026-11-30

### PF-278

The Ethereum Core Pool's addresses provider is
`0x2f39d218133AFaB8F2B819B1066c7E434Ad94E9e`. Its `getPriceOracle()`
identifies the market's oracle at the queried block. The oracle's
`getAssetPrice(asset)` returns the price of one whole token in its base
currency, scaled by `BASE_CURRENCY_UNIT()`. The zero `BASE_CURRENCY()`
address designates USD, with 100,000,000 price units per dollar.
An ordinary `eth_call` pinned to a block uses the state after that block's
transactions. A later oracle update in the same block can change the mark
between a liquidation and the end of its block.

- **Source:** [Aave's Ethereum addresses](https://github.com/aave-dao/aave-address-book/blob/19649cad1cbf51d22a978770e03aac99721b0cfa/src/AaveV3Ethereum.sol#L8-L27),
  [addresses provider](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/interfaces/IPoolAddressesProvider.sol#L168-L172),
  [Aave oracle documentation](https://aave.com/docs/aave-v3/smart-contracts/oracles#getassetprice),
  [base currency and unit interface](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/interfaces/IPriceOracleGetter.sol#L9-L29),
  [Geth block selector](https://geth.ethereum.org/docs/interacting-with-geth/rpc/ns-eth#eth_call)
  and [Ethereum block state root](https://ethereum.org/developers/docs/blocks/).
- **Checked:** 2026-11-30

### PF-279

The sixth return value of the Pool's `getUserAccountData(user)` is the
health factor. It compares the account's collateral value, weighted by
liquidation thresholds, with its debt. Aave V3.1 requires a health factor
strictly below `10**18` for liquidation. The chosen collateral must be
enabled and the borrower must owe the chosen debt asset. The Pool also
checks reserve status, liquidation grace periods and any configured oracle
sentinel. The event in PF-276 records a successful liquidation. Its fields
do not include the first block that passed those checks.

- **Source:** [Aave V3.1 account data](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/interfaces/IPool.sol#L477-L497),
  [health factor calculation](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/protocol/libraries/logic/GenericLogic.sol#L163-L176),
  [health factor threshold](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/protocol/libraries/logic/ValidationLogic.sol#L43-L51)
  and [liquidation eligibility checks](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/protocol/libraries/logic/ValidationLogic.sol#L519-L557).
- **Checked:** 2026-11-30

### PF-280

The Aave V3 Pool's `FlashLoan` event includes the interest rate mode and
premium. Mode zero means the loan is repaid within the transaction.
The Balancer V2 Vault in PF-105 emits `FlashLoan` with a recipient, token,
amount and fee. Morpho Blue on Ethereum at
`0xBBBBBbbBBb9cC5e90e3b3Af64bdAF62C37EEFFCb` emits `FlashLoan` with a
caller, token and amount. Uniswap V3 pools emit `Flash` with the two
amounts borrowed and the amounts paid. Other contracts can emit the same
event signature. Verifying a V3 deployment requires checking its emitter.

- **Source:** [Aave V3.1 Pool events](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/interfaces/IPool.sol#L147-L165),
  [Balancer V2 Vault events](https://github.com/balancer/balancer-v2-monorepo/blob/e91a2b643a49856f51a648d175667c1b48cf3377/pkg/interfaces/contracts/vault/IVault.sol#L668-L676),
  [Morpho's Ethereum deployment and events](https://github.com/morpho-org/blue-points-subgraph/blob/main/subgraph.yaml),
  [Morpho Blue event declaration](https://github.com/morpho-org/morpho-blue/blob/main/src/libraries/EventsLib.sol)
  and [Uniswap V3 pool events](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/interfaces/pool/IUniswapV3PoolEvents.sol#L80-L96).
- **Checked:** 2026-11-30

### PF-281

The Balancer V2 Vault in PF-105 emits `Swap` with indexed pool ID, input
token and output token, followed by the two token amounts. PF-74 and PF-75
give the V2 and V3 swap events. A V2 flash swap can emit the same `Swap` as
an ordinary swap after its callback (PF-9).

On a Uniswap V3 swap with output due, the pool sends that output to the
specified recipient and calls `uniswapV3SwapCallback` on the swap caller.
The pool then checks that its input balance increased by at least the amount
owed and emits `Swap`. This lets the caller use the output during the
callback, including for a liquidation, before settling the input.

- **Source:** [Balancer V2 Vault swap event](https://github.com/balancer/balancer-v2-monorepo/blob/e91a2b643a49856f51a648d175667c1b48cf3377/pkg/interfaces/contracts/vault/IVault.sol#L594-L604)
  and [Uniswap V3 swap settlement](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Pool.sol#L767-L787).
- **Checked:** 2026-11-30

### PF-290

For a positive-fee Uniswap V3 pool, an exact-input quote of one input atom
locates the first liquid price in that direction. The input available after
the fee rounds down to zero (PF-57). The swap can cross a tick at its current
price and traverse an empty range without spending input (PF-58). At the
first liquid range of nonzero width, the step consumes the atom as a fee
and leaves the price at the start of that range. QuoterV2 returns zero output
and that ending square-root price. If the swap finds no liquidity before
its limit, the quoter rejects the zero-delta callback.

- **Source:** [SwapMath.computeSwapStep](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/libraries/SwapMath.sol),
  [UniswapV3Pool.swap](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Pool.sol#L640-L730)
  and [QuoterV2 callback](https://github.com/Uniswap/v3-periphery/blob/v1.3.0/contracts/lens/QuoterV2.sol#L40-L83).
- **Checked:** 2026-11-30

### PF-296

A canonical V3 pool can initialize only once. Initialization unlocks the
pool. Mint, burn and collect all require that lock to be open. At the
`Initialize` event (PF-273), every position therefore has zero liquidity
and zero tokens owed. Later events in that pool can change the balance
before the mint being measured.

- **Source:** [Pool lock](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Pool.sol#L91-L99),
  [initialize](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Pool.sol#L248-L265)
  and [mint, collect and burn](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Pool.sol#L419-L497).
- **Checked:** 2026-11-30

### PF-297

At Ethereum block 20002247 the PF-55 factory confirmed the WETH/USDT
500, USDC/WETH 500 and PEW/WETH 3000 pools listed in PF-275. It also
confirmed WETH/USDT 100 at `0xc7bbec68d12a0d1830360f8ec58fa599ba1b0e9b`
and TURBO/WETH 3000 at `0x8107fca5494375fc743a9fc4d4844353a1af3d94`.
Fee tiers are in millionths. At that block, token0 of the latter pool
(`0xa35923162c49cf95e6bf26623385eb431ad920d3`) returned `TURBO` from
`symbol()` and 18 from `decimals()`.

- **Source:** Lesson 33 read the pool fields, factory `getPool` and token
  metadata through PF-22 at [block 20002247](https://etherscan.io/block/20002247).
- **Checked:** 2026-11-30

### PF-434

The Uniswap V3 factory owner can enable a previously unused fee of zero with
positive tick spacing below 16,384. After pool creation, `getPool` maps the
token pair and fee to the pool address. A zero address means the factory has
no pool for that key. See also PF-55.

- **Source:** [Uniswap V3 factory v1.0.0, pool creation and fee enablement](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Factory.sol#L35-L72).
- **Checked:** 2026-12-01

### PF-435

In transaction order, each Ethereum receipt's `cumulativeGasUsed` includes
the execution gas of that transaction and every preceding transaction in
the block. Geth derives `gasUsed` by subtracting the previous cumulative
reading, starting from zero. See also PF-6 and PF-236.

- **Source:** [Geth v1.16.5, receipt gas in transaction order](https://github.com/ethereum/go-ethereum/blob/v1.16.5/core/types/receipt.go#L389-L403).
- **Checked:** 2026-12-01

### PF-436

The `cumulativeGasUsed` of the last receipt in an Ethereum block equals
`gasUsed` in the block header: Geth rejects a block whose header total
differs from the gas its transactions used. Together with PF-435 this lets
a reader check each receipt's `gasUsed` against its neighbours and the last
total against the header. PF-6 covers the separate charge for blob gas.

- **Source:** Geth v1.16.5 [receipt gas derivation](https://github.com/ethereum/go-ethereum/blob/v1.16.5/core/types/receipt.go#L388-L401)
  and [block gas validation](https://github.com/ethereum/go-ethereum/blob/v1.16.5/core/block_validator.go#L127-L133).
- **Checked:** 2026-12-01

### PF-456

On Ethereum, `eth_getBlockReceipts` takes a block number or hash and returns
its transaction receipts. The receipt identifies its block and its transaction
position (PF-82). A reader can compare the receipts with the ordered transaction
hashes returned by `eth_getBlockByNumber` with its second argument set to
`false`. This check also applies to blocks with no matching swap in a log query.

- **Source:** [Ethereum execution API block methods](https://github.com/ethereum/execution-apis/blob/main/src/eth/block.yaml).
- **Checked:** 2026-12-01

### PF-457

The Fulu Beacon blinded-block response includes `finalized` and
`execution_optimistic` alongside the signed block. Lesson 22 requires
`true` and `false`, respectively, on the historical end slot and checks the
execution block number and hash in the payload header (PF-83).

- **Source:** [Beacon API blinded-block response](https://github.com/ethereum/beacon-APIs/blob/master/apis/beacon/blocks/blinded_block.yaml).
- **Checked:** 2026-12-01

### PF-482

At Ethereum block 26527857, the token at
`0x557b933a7c2c45672b610f8954a3deb39a51a8ca` returned `REVV` from
`symbol()` and 18 from `decimals()`.

- **Source:** Both calls to the token contract in one pinned Multicall3
  request (PF-22), using [lesson 15's metadata reader](../lessons/15-routing-by-prices/revv.py).
- **Checked:** 2026-12-01

## Binance

These entries are about Binance's public spot market data, which needs no
account. They are not about a chain.

### PF-19

Binance serves spot candlesticks without an account at
`GET /api/v3/klines`, with `symbol`, `interval` (the shortest is `1s`),
`startTime`, `endTime` (both in milliseconds) and `limit`. Klines are identified by their open
time. The host `data-api.binance.vision` serves public market data only. In
each returned row, element 0 is the open time in milliseconds, element 4
is the close price as a decimal string and element 6 is the close time in
milliseconds. A second without trades still has a row.

See also PF-84.
- **Source:** [Binance spot REST API](https://github.com/binance/binance-spot-api-docs/blob/master/rest-api.md#klinecandlestick-data)
  for the endpoint, parameters, host and row layout. The ETHUSDC sample on
  2026-11-26 covered 1,000 consecutive seconds with no gaps and included
  495 rows with zero volume.
- **Checked:** 2026-11-30 (added the end-time parameter and the close-time field).

### PF-84

For the spot REST klines in PF-19, column 6 is the inclusive close time and
column 8 is the number of trades (zero-based columns, default timestamps
in milliseconds). The one-second candle opening at Unix second `s` closes
at `1000*s + 999` milliseconds. Its close can first be used at the next
whole second. The spot `bookTicker` request takes symbols and returns the
current best bid and ask. It has no historical-time parameter. Binance's
documented public spot archive lists trades, aggregate trades and klines.

See also PF-19.
- **Source:** [Binance spot market data](https://github.com/binance/binance-spot-api-docs/blob/master/rest-api.md#market-data-endpoints),
  [Binance public archive](https://github.com/binance/binance-public-data#spot).
  Lesson 22 checked both timestamps on 3,599 consecutive one-second candles
  per symbol for ETHUSDC and ETHUSDT, opening 2026-11-30 08:26:58 through
  09:26:56 UTC.
- **Checked:** 2026-11-30

## Polymarket

These entries are about Polymarket, whose order book is kept off-chain by an
operator and whose trades settle on Polygon. They are not about Ethereum
mainnet.

### PF-13

Every binary market has two outcome tokens, YES and NO. `1 pUSD` of collateral
splits into one YES and one NO, and one YES plus one NO merge back into
`1 pUSD`. Orders are signed off-chain, matched by an operator and settled
on-chain. Settlement can transfer existing tokens, split pUSD into complete
sets, or merge complete sets into pUSD, so a buy of YES at `p` and a buy of NO
at `1 - p` match each other: their `1 pUSD` becomes a new complete set.

See also PF-15, PF-17, PF-38.
- **Source:** [Positions & Tokens](https://docs.polymarket.com/concepts/positions-tokens.md),
  [Prices & Orderbook](https://docs.polymarket.com/concepts/prices-orderbook.md),
  [Order Lifecycle](https://docs.polymarket.com/concepts/order-lifecycle.md).
  Taken from the documentation; not checked against the settlement contracts.
- **Checked:** 2026-11-26

### PF-14

These public requests need no account or key.

`GET https://gamma-api.polymarket.com/markets` lists markets. A market's two
outcome identifiers are the JSON-encoded string `clobTokenIds` when `version`
is `v1` and the array `positionIds` when it is `v2`. Both fields can be
populated. Other versions are unsupported. The IDs follow the order of the
outcome labels. The first outcome is called YES and the second NO in lesson 7,
including markets whose labels are team names.
`feesEnabled` and `feeSchedule` carry the fee parameters (PF-16).

`GET https://clob.polymarket.com/book?token_id=...` returns a single token's
book, including its `asset_id`, `bids`, `asks`, `timestamp` and `hash`.

`POST https://clob.polymarket.com/books` with a body of
`[{"token_id": "..."}, ...]` accepts up to 500 identifiers. A returned book
has decimal strings for prices and sizes, a `hash` of its state and a
`timestamp` in milliseconds. The batch API schema lists bids in descending
price and asks in ascending price. The order-book guide describes the reverse
order. The best bid is the highest bid and the best ask is the lowest ask.
In the observations below, the timestamp tracked the book's last change.
The two outcomes of a market usually carried the same timestamp. Markets
that were no longer accepting orders were omitted from the batch response.

See also PF-15, PF-16, PF-93, PF-94.
- **Source:** [Market Details](https://docs.polymarket.com/market-data/market-details.md),
  [Get order book](https://docs.polymarket.com/api-reference/market-data/get-order-book.md),
  [Get order books](https://docs.polymarket.com/api-reference/market-data/get-order-books-request-body.md),
  [Prices and Order Books](https://docs.polymarket.com/market-data/prices-order-books.md).
  In four reads of 11 markets two seconds apart, a book's timestamp changed
  exactly when its hash changed and otherwise stayed in the past (up to 119
  seconds). In 15,000 pairs read by lesson 7, the two timestamps differed in 127. Only
  `v1` markets were observed; the `v2` identifier rule is from the
  documentation.
- **Checked:** 2026-11-30 (added the single-book request and its response fields,
  clarified unsupported versions and outcome labels, and corrected the
  description of price ordering to reflect the two sources).

### PF-15

On 2026-11-26 from 12:28:44 to 12:38:43 UTC, lesson 7 compared 12,227
pairs of YES and NO books across 50 markets. Each pair had matching
timestamps and nonempty bids and asks. In every pair, the best NO ask was
`1 - best YES bid` and the best NO bid was `1 - best YES ask`. The two best
asks therefore summed to 1 plus the YES spread, and the two best bids to
1 minus it.
Sizes matched at every mirrored price in 12,218 pairs. Each of the other
nine differed in size at one price.

See also PF-13, PF-14.
- **Source:** [Lesson 7](../lessons/07-yes-no-sum/README.md) reports the
  50-market window. Its earlier 20-market run from 12:18:05 to 12:19:04 UTC
  that day recorded matching sizes in all 443 pairs. [Lesson 20](../lessons/20-mirror-exceptions/README.md)
  found a size difference at one price in 11 of 31,849 comparable pairs on
  2026-11-30 from 09:12 to 09:42 UTC. These size differences correct the
  earlier claim that complementary orders (PF-13) always appear with equal
  depth.
- **Checked:** 2026-11-30

### PF-16

Polymarket calculates the taker fee in USDC as `C * rate * p * (1 - p)`,
where `C` is the number of shares and `p` is their price. Makers pay no
trading fee. The published category rates range from 0 to 0.05. Each
market's `feeSchedule.rate` gives its rate and `feeSchedule.exponent` gives
the exponent on the price component; every fee schedule observed in lesson 7
on 2026-11-26 had `exponent` 1. When `feesEnabled` is false, the fee is
zero. When it is true, a missing schedule or rate leaves the fee unknown.

Fees are rounded to five decimal places. The minimum charge is 0.00001
USDC and a fee below that is zero. Above the minimum, the documentation
does not specify a rounding direction.

See also PF-14, PF-93.
- **Source:** [Fees](https://docs.polymarket.com/trading/fees.md),
  [Market Details](https://docs.polymarket.com/market-data/market-details.md#trading-fees).
  The fee unit is USDC, as the source states; an earlier version of this
  entry said pUSD. Rounding down above the minimum is an assumption of
  lessons 7 and 8 that has not been checked against a settled trade.
- **Checked:** 2026-11-30

### PF-17

A negative-risk event groups binary markets whose outcomes exclude each other.
Exactly one market in the group resolves YES and every other one resolves NO.
There is no partial payout. One YES of each possible winner therefore pays
`1 pUSD` in total at resolution. A split (PF-13) supplies one YES and one NO
of the chosen market. The NO can be converted atomically into YES of every
other market. Receiving one full YES on each converted leg requires a zero
conversion deduction. PF-40 gives the CTF adapter's per-market deduction.

An augmented negative-risk event can gain outcomes after trading starts. It
has named outcomes, placeholder outcomes that may be named later, and one
"Other" outcome that wins when no named outcome does and whose meaning narrows
each time a placeholder is named. The documentation says to trade named
outcomes only.

See also PF-13, PF-18, PF-38, PF-40.
- **Source:** [Negative Risk Markets](https://docs.polymarket.com/concepts/negative-risk.md),
  [Markets & Events](https://docs.polymarket.com/concepts/markets-events.md),
  [Positions & Tokens](https://docs.polymarket.com/concepts/positions-tokens.md),
  [CTF adapter fee and YES transfer](https://github.com/Polymarket/neg-risk-ctf-adapter/blob/f78b35b0863b4308a431ca307d06f49b2ea65e78/src/NegRiskAdapter.sol#L330-L355).
  Corrected the one-for-one conversion to account for the fee in the adapter
  source. Conversion with partly resolved groups was not checked. The
  documentation describes the conversion from NO to YES only.
- **Checked:** 2026-11-30

### PF-18

`GET https://gamma-api.polymarket.com/events` lists events, each with its
`markets`. It needs no account or key. A page of more than 50 events is served
only to a request that sends `Accept-Encoding: gzip`. An event of the kind in
PF-17 has `negRisk` true, and `negRiskAugmented` true if it is augmented. Its
"Other" market has `negRiskOther` true.

In the 50 most traded open events on 2026-11-26, 17 were negative-risk and 12
of those augmented. Every augmented one had exactly one "Other" market, and
none of the 12 was `active`. All 395 markets that were neither `active` nor
`closed` belonged to augmented events. All 17 `closed` markets had
`outcomePrices` of `["0", "1"]`, which is a market resolved NO.

See also PF-17.
- **Source:** [List events](https://docs.polymarket.com/api-reference/events/list-events.md)
  for the endpoint. The compression rule is the endpoint's own error message
  (`gzip_required`) on a request for 100 events. The second paragraph is one
  response read at about 12:42 UTC; reading placeholders as the markets that
  are neither `active` nor `closed` is an inference from those counts and
  PF-17, not a documented rule.
- **Checked:** 2026-11-26

### PF-38

On Polygon (chain ID 137), a CTF negative-risk event can use pUSD through
the following contracts. Conditional Tokens holds the outcome balances.
For Protocol V2 markets, PositionManager holds them and NegRiskModule
handles negative-risk positions. Both systems use pUSD.

| Contract in the CTF path | Polygon address |
|---|---|
| pUSD (proxy) | `0xC011a7E12a19f7B1f670d46F03B03f3342E82DFB` |
| CollateralOnramp | `0x93070a847efEf7F70739046A929D47a521F5B8ee` |
| NegRiskCtfCollateralAdapter (pUSD entry point) | `0xadA2005600Dec949baf300f4C6120000bDB6eAab` |
| Neg Risk Adapter (converts positions) | `0xd91E80cF2E7be2e162c6513ceD06f1dD0dA35296` |
| Conditional Tokens | `0x4D97DCd97eC945f40cF65F87097ACe5EA0476045` |

The pUSD entry point unwraps pUSD into USDC.e for a split and wraps
returned USDC.e into pUSD on conversion. The underlying Neg Risk Adapter
reports USDC.e as `col()` (`0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174`)
and its wrapped collateral as `wcol()`
(`0x3A3BD7bb9528E159577F7C2e685CC81A765002E2`).

See also PF-13, PF-17, PF-39, PF-40, PF-96.
- **Source:** [Polymarket contract deployments](https://docs.polymarket.com/resources/contracts.md)
  for the table and the two position systems. The underlying tokens also
  match the [adapter's Polygon deployment file](https://github.com/Polymarket/neg-risk-ctf-adapter/blob/f78b35b0863b4308a431ca307d06f49b2ea65e78/addresses.json).
  The [split](https://github.com/Polymarket/ctf-exchange-v2/blob/ccc0596074f4dfd62c944fbca4de252893b82b4b/src/adapters/CtfCollateralAdapter.sol#L54-L75)
  and [USDC.e wrap on conversion](https://github.com/Polymarket/ctf-exchange-v2/blob/ccc0596074f4dfd62c944fbca4de252893b82b4b/src/adapters/NegRiskCtfCollateralAdapter.sol#L86-L97)
  show how pUSD moves. At block 98215913 the pUSD adapter's getters matched
  Conditional Tokens, the Neg Risk Adapter, pUSD and both underlying tokens.
  The pUSD proxy reported six decimals.
- **Checked:** 2026-11-30

### PF-39

A CTF negative-risk market ID has a zero low byte. Setting that byte to
the question index gives its question ID. Bit `i` of the conversion mask
selects the NO of question `i`. The Neg Risk Adapter derives the binary
condition ID using its own address as the oracle. It derives the YES and
NO token IDs using its wrapped collateral.

See also PF-38, PF-40.
- **Source:** [NegRiskIdLib](https://github.com/Polymarket/neg-risk-ctf-adapter/blob/f78b35b0863b4308a431ca307d06f49b2ea65e78/src/libraries/NegRiskIdLib.sol),
  [condition and position ID functions](https://github.com/Polymarket/neg-risk-ctf-adapter/blob/f78b35b0863b4308a431ca307d06f49b2ea65e78/src/NegRiskAdapter.sol#L79-L103).
  For Gamma event 770450 at block 98215913, the question count, all five
  condition IDs and all ten position IDs matched the adapter.
- **Checked:** 2026-11-30

### PF-40

For a CTF conversion of `a` smallest units of NO in each of `k` distinct
questions, let `fee = (a * getFeeBips(marketId)) // 10_000`, rounded down.
The adapter delivers `a - fee` YES units of each remaining question. It
also releases `(k - 1) * (a - fee)` collateral units. When the fee is
positive, the vault receives the withheld shares and collateral.

See also PF-17, PF-38, PF-39.
- **Source:** [fee calculation, collateral release and YES transfers in `NegRiskAdapter.convertPositions`](https://github.com/Polymarket/neg-risk-ctf-adapter/blob/f78b35b0863b4308a431ca307d06f49b2ea65e78/src/NegRiskAdapter.sol#L330-L355).
  At Polygon block 98215913 the adapter returned zero fee bps for Gamma
  event 770450. Fork conversions with one and two NO positions each left
  one full YES share in all five questions after the initial splits. The
  conversions returned zero and one pUSD respectively. A positive fee was
  checked in source only.
- **Checked:** 2026-11-30

### PF-93

Gamma's public `GET /markets/keyset` accepts `closed`, `end_date_min`,
`end_date_max` and an ordering. Send the returned `next_cursor` as
`after_cursor` with the original filters to read the next page. `endDate`
and `closedTime` are separate clocks. For Gamma market 4518081 the former
equalled the scheduled kickoff at 19:45 UTC on 2026-11-24. Gamma recorded
the close at 22:05:13 UTC. Lesson 24 uses the outcome labels in their array
order with the identifiers in PF-14, including team names and Up/Down.

See also PF-14, PF-16.
- **Source:** [Gamma market list](https://docs.polymarket.com/api-reference/markets/list-markets-keyset-pagination.md).
  The times and labels are observations from the response. For 4518081,
  Gamma's fee schedule also agreed with the CLOB market's `fd` parameters
  on the check date (rate 0.05, exponent 1, taker only). See PF-16 and
  [market details](https://docs.polymarket.com/market-data/market-details.md).
- **Checked:** 2026-11-30

### PF-94

The public CLOB `GET /prices-history` takes one outcome token as `market`
and Unix seconds as `startTs` and `endTs`. Its batch form,
`POST /batch-prices-history`, takes up to 20 token IDs in `markets` and
uses `start_ts` and `end_ts` in the JSON body. `fidelity` is in minutes.
Each token has its own series of `{t, p}` observations. The response carries
no bid, ask, trade size or flag giving the origin of `p`. The timestamps can
drift off the minute and the last observation can appear twice.

The chart sampled book midpoints in the following checks. For market
666611 on 2026-11-30, two book reads at 09:38:18 and 09:42:16 UTC had the
same hash. The bid was 0.010, the ask 0.032 and the last trade 0.026.
Every chart point between the reads was 0.021. For market 2998861 the book
read at 09:46:31 UTC had last changed at 09:43:10 UTC. Its bid was 0.62,
ask 0.74 and last trade 0.40. All four chart points from 09:43:12 through
09:46:23 UTC were 0.68. The website's documented switch to the last trade
on a spread over 0.10 would give a different price in that second example.
For resolved market 4518081, 20:00–21:00 UTC on 2026-11-23 contained
12 five-minute observations per token and zero trades in the public trade feed.

See also PF-14.
- **Source:** [Single history](https://docs.polymarket.com/api-reference/markets/get-prices-history.md),
  [batch history](https://docs.polymarket.com/api-reference/markets/get-batch-prices-history.md),
  [displayed price](https://docs.polymarket.com/concepts/prices-orderbook.md)
  and the public [Data API trade feed](https://data-api.polymarket.com/v2/openapi.json).
  The chart comparisons are lesson 24 observations. The API specification
  leaves the rule for other book conditions unspecified.
- **Checked:** 2026-11-30

### PF-95

`GET https://data-api.polymarket.com/v2/resolutions?condition=...` accepts
up to 20 comma-separated condition IDs. A terminal condition row can supply
`payouts` in outcome order, in millionths per share, plus `resolved_at` and
`resolved_block`. A resolved UMA lifecycle row can omit all three. Its
`last_update_timestamp` dates a lifecycle update. Lesson 24 identifies the
payout event separately in that case (PF-96).

`was_disputed` describes the Data API's dispute history. Gamma also exposes
`umaResolutionStatuses`. Of lesson 24's markets with confirmed payouts for
the 2026-11-24 to 2026-11-30 UTC window, 13 had `disputed` in that array
while the Data API returned `false` for the same conditions. A single
`proposed` entry or a repeated proposal does not establish a dispute.

See also PF-96, PF-101.
- **Source:** [Resolution state](https://docs.polymarket.com/api-reference/markets/get-resolution-state.md),
  [Data API field definitions](https://data-api.polymarket.com/v2/openapi.json)
  and the [Gamma response schema](https://docs.polymarket.com/api-reference/markets/list-markets-keyset-pagination.md).
  The disagreement is from paired responses recorded by lesson 24.
- **Checked:** 2026-11-30

### PF-96

On Polygon the v1 Conditional Tokens contract at
`0x4d97dcd97ec945f40cf65f87097ace5ea0476045` emits `ConditionResolution`
after recording the payout numerators. The condition ID is the first indexed
argument. The event data contains the slot count and the numerator array.
Each outcome gets its numerator divided by their sum. The log's block dates
the availability of that payout. Earlier oracle or condition-preparation
events need not be in that block.

See also PF-38, PF-95, PF-101.
- **Source:** [Polymarket contracts](https://docs.polymarket.com/resources/contracts.md)
  and [ConditionalTokens.reportPayouts](https://github.com/gnosis/conditional-tokens-contracts/blob/master/contracts/ConditionalTokens.sol).
  A public Polygon `eth_getLogs` read for market 7295971 returned `[0, 1]`
  at block 97914763, 2026-11-25 03:33:34 UTC. The transaction named in its
  UMA lifecycle row contained condition preparation at block 97847423.
- **Checked:** 2026-11-30

### PF-101

For prediction markets resolved through UMA, a proposal opens a challenge
period. Winning shares become redeemable after resolution. Polymarket
describes a default undisputed wait of about two hours after proposal.
A request can use a custom liveness interval. Gamma also publishes rule
clarifications at `GET /market-clarifications`, filterable by market or
event ID. A clarification has its own text and publication timestamp.

See also PF-95, PF-96.
- **Source:** [Resolution](https://docs.polymarket.com/concepts/resolution.md),
  [Market details](https://docs.polymarket.com/market-data/market-details.md#market-clarifications),
  [UMA custom liveness in seconds](https://github.com/UMAprotocol/uma-docs/blob/master/developers/optimistic-oracle/solidity-examples.md).
  Of the seven Gamma markets in lesson 25, both single-game markets and
  Dallas weather returned `customLiveness` of 900. The others returned zero
  or omitted the field.
  The lesson uses these values as timing assumptions. It did not verify each
  market's deployed oracle settings.
- **Checked:** 2026-11-30

### PF-193

The public market WebSocket at
`wss://ws-subscriptions-clob.polymarket.com/ws/market` accepts a
`market` subscription with a list of outcome token IDs in `assets_ids`.
A `last_trade_price` message reports an execution. It identifies the
outcome by `asset_id` and gives the execution `price`, `size` and Unix
`timestamp` in milliseconds. Its `side` is the taker's side for that
outcome. A `BUY` means the taker bought the reported token.

The channel's `book` message gives total bid and ask size at each price.
A `price_change` message gives updated level sizes. Neither message
identifies individual orders waiting at a level, so the public book
cannot establish a particular maker's place in line.

- **Source:** [Polymarket market WebSocket schema](https://docs.polymarket.com/asyncapi.json)
  and [Real-Time Data](https://docs.polymarket.com/market-data/realtime-data.md).
- **Checked:** 2026-11-30

### PF-194

For a resting limit order, Polymarket's order-placement guide gives the
CLOB book field `min_order_size` in shares of the outcome. Gamma also
publishes a field called `orderMinSize`. Its market-details guide gives
that field in USDC. The book therefore supplies the share quantity used
to size a hypothetical limit order in lesson 32.

- **Source:** [Place a Limit Order](https://docs.polymarket.com/trading/place-orders.md#place-a-limit-order),
  [Market Details, Trading Constraints](https://docs.polymarket.com/market-data/market-details.md#trading-constraints).
- **Checked:** 2026-11-30

### PF-492

Gamma's public `GET /public-search` can return events with their markets,
including closed markets with `keep_closed_markets=1`. A name can match
several questions. The Gamma market ID selects a single question with
`GET /markets/{id}`. CLOB accepts the condition ID at
`GET /markets/{condition_id}`. For Gamma markets 7454116 and 2243499 on
2026-12-01 UTC, the CLOB condition, outcome labels and ordered token IDs
agreed with Gamma and the version-specific IDs in PF-14.

- **Source:** [Gamma search](https://docs.polymarket.com/api-reference/search/search-markets-events-and-profiles.md),
  [Gamma market lookup](https://docs.polymarket.com/api-reference/markets/get-market-by-id.md),
  [Gamma tennis market](https://gamma-api.polymarket.com/markets/7454116)
  and [its CLOB record](https://clob.polymarket.com/markets/0x0f296a38e6d345a696ea35f796dc10464c64267c4ea4584481dceba1cc42e772).
- **Checked:** 2026-12-01

### PF-506

Polymarket's public Data API serves taker-side fills through `GET /v2/trades`.
A query can include up to 20 condition IDs. With this filter the API ignores
`start` and `end`. Keep the same conditions on each cursor request and
filter the returned rows by time. The trade's `timestamp` is the settlement
block time in whole seconds. The row also gives the settlement transaction
hash. The market WebSocket supplies a separate millisecond execution clock
(PF-193).

- **Source:** [Data API v2, trades endpoint and Trade schema](https://data-api.polymarket.com/v2/openapi.json).
- **Checked:** 2026-12-01

## Kalshi

### PF-97

Kalshi serves public market data at `https://external-api.kalshi.com/trade-api/v2`
without an account or authentication header. `GET /events/{event_ticker}`
returns the event and its individual markets. Each market has a ticker,
`rules_primary` and `rules_secondary`. `GET /series/{series_ticker}` supplies
the contract terms URL and the series' settlement sources. The short text
can omit payout conditions that appear in the contract terms.

- **Source:** [Market data quick start](https://docs.kalshi.com/getting_started/quick_start_market_data.md),
  [Get Event](https://docs.kalshi.com/api-reference/events/get-event.md),
  [Get Series](https://docs.kalshi.com/api-reference/market/get-series.md).
  Lesson 25 read seven events and their series anonymously. For example, the
  [title contract](https://assets.kalshi.com/contract_terms/TITLE.pdf)
  explains how a shared title pays out. The Boston market summary omits that clause.
- **Checked:** 2026-11-30

### PF-98

`GET /markets/orderbooks` accepts up to 100 `tickers` query parameters, one
per market. Each reply identifies its ticker. `orderbook_fp.yes_dollars` and
`no_dollars` list bids as decimal-string pairs of dollar price and contract
count, in ascending price order. A bid at `p` on one side offers the same
quantity at `1 - p` on the other. An empty bid ladder therefore leaves the
opposite side without an ask. The response schema has no book timestamp or
sequence number.

- **Source:** [Get Multiple Market Orderbooks](https://docs.kalshi.com/api-reference/market/get-multiple-market-orderbooks.md).
  Lesson 25 read all seven books in one anonymous request per sample.
- **Checked:** 2026-11-30

### PF-99

The general taker fee in dollars before rounding is
`0.07 × multiplier × contracts × price × (1 - price)`, with price in dollars.
The `quadratic` series types, including those with maker fees, use this
general taker schedule. The series supplies `fee_type` and `fee_multiplier`.
An event can override them, and a market can give a fee waiver expiry.

For a fill the trade fee rounds **up** to a millionth of a dollar. A buyer's
total debit then rounds up to the balance precision. This is $0.0001 for a
direct member and $0.01 for a non-direct member. The order carries excess
rounding forward. It rebates whole increments of the balance precision up to
the amount that keeps the current fill's net fee nonnegative.

- **Source:** [Kalshi fee schedule](https://kalshi.com/docs/kalshi-fee-schedule.pdf),
  [Fee Rounding](https://docs.kalshi.com/getting_started/fee_rounding.md),
  [Get Series](https://docs.kalshi.com/api-reference/market/get-series.md),
  [Get Event](https://docs.kalshi.com/api-reference/events/get-event.md).
  The seven events in lesson 25 had no event override or market fee waiver.
  Their series had multiplier 1. The rounding check used the documentation,
  without a trade.
- **Checked:** 2026-11-30

### PF-100

A market's `close_time` is its trading cutoff. `expected_expiration_time`
is an estimate and `latest_expiration_time` is its latest listed expiry.
After determination, a `settlement_timer_seconds` interval allows disputes.
An amended result restarts the timer. Settlement pays positions and sets
`settlement_ts` and the terminal status `finalized`.

On November 30, 2026 the New York and Dallas high-temperature markets both
estimated expiry at 20:00 UTC on December 1 and listed a 300-second timer.
Their `early_close_condition` used the first 7 or 8 am Eastern after the
release of the November 30 data, with a limit of one week after November 30.
These times differ if the report qualifies the next morning. The capture
records the terms and estimate, with no observed determination or payment.

- **Source:** [Get Markets](https://docs.kalshi.com/api-reference/market/get-markets.md),
  [Market Lifecycle](https://docs.kalshi.com/getting_started/market_lifecycle.md),
  [New York market](https://external-api.kalshi.com/trade-api/v2/markets/KXHIGHNY-26NOV30-B61.5),
  [Dallas market](https://external-api.kalshi.com/trade-api/v2/markets/KXHIGHTDAL-26NOV30-B60.5).
- **Checked:** 2026-11-30

### PF-496

Kalshi's GLOBALTEMPERATURE contract lists an expiration time of 10:00 am
ET. The individual November 30 New York and Dallas markets also specify
an early close after the data release (PF-100). The general contract and
the individual fields describe different timing conditions.

- **Source:** [GLOBALTEMPERATURE contract, Expiration time](https://assets.kalshi.com/contract_terms/GLOBALTEMPERATURE.pdf),
  [New York market](https://external-api.kalshi.com/trade-api/v2/markets/KXHIGHNY-26NOV30-B61.5)
  and [Dallas market](https://external-api.kalshi.com/trade-api/v2/markets/KXHIGHTDAL-26NOV30-B60.5).
- **Checked:** 2026-12-01

### PF-497

Kalshi's public `GET /markets/candlesticks` groups candles by market ticker.
For a one-minute interval, each candle gives the period end and the opening,
high, low and closing Yes bids and asks. Traded prices and volume have
separate fields. These aggregates omit the sizes resting at each price and
the order of changes within a minute.

- **Source:** [Batch Get Market Candlesticks, request and response schema](https://docs.kalshi.com/api-reference/market/batch-get-market-candlesticks.md).
- **Checked:** 2026-12-01

## Base

### PF-63

Base mainnet has chain ID 8453 and uses ETH. Its public read endpoint,
`https://mainnet.base.org`, is free and rate limited. It serves a whole
block's receipts with `eth_getBlockReceipts`. Base removed the `debug`
and `trace` namespaces from this endpoint on October 8, 2026. Multicall3
is deployed on Base at the address in PF-22.

On November 30, 2026, the endpoint answered `eth_chainId` with `0x2105`
and returned 11 receipts for block 64190607 without an account or API key.
Its request filter rejected `debug_traceTransaction` for transaction
`0x6a309c14c04fd48757417f7cbdc88f7e82c9f8f449bd6f04fda3a7b5f502aace`
in that block with JSON-RPC error `-32611`.

See also PF-22.
- **Source:** [Base network details](https://docs.base.org/get-started/connect-to-base),
  [block receipts RPC](https://docs.base.org/base-chain/api-reference/ethereum-json-rpc-api/eth_getBlockReceipts),
  [Multicall3 deployment list](https://github.com/mds1/multicall3/blob/main/deployments.json).
- **Checked:** 2026-11-30

### PF-64

For an ordinary transaction, the fee charged on Base in wei is
`gasUsed * effectiveGasPrice + l1Fee + operatorFee`. The receipt's
`effectiveGasPrice` includes the L2 base fee and priority fee. Its
`l1Fee` is the charge for publishing data to Ethereum. From Isthmus until
Jovian, the operator fee was `(gasUsed * operatorFeeScalar) // 1_000_000
+ operatorFeeConstant`, with integer division. On Base mainnet the block
timestamp selects the Jovian formula from Unix time 1764691201
(2025-12-02 16:00:01 UTC). The fee is then
`gasUsed * operatorFeeScalar * 100 + operatorFeeConstant`. Ordinary
receipts after activation also carry the block's `daFootprintGasScalar`.
The receipt includes both operator parameters when either is nonzero and
omits both when they are zero.

Deposits (type `0x7e`) consume block gas and pay zero fees on the L2
side. A user who initiates a deposit on Ethereum pays for the L1 transaction
there.

See also PF-6, PF-65.
- **Source:** [Base network fees](https://docs.base.org/specifications/transactions/network-fees),
  [Jovian activation times](https://docs.base.org/upgrades/jovian/overview#activation-timestamps),
  [Jovian receipts](https://docs.base.org/upgrades/jovian/exec-engine#receipts) and [operator fee](https://docs.base.org/upgrades/jovian/exec-engine#operator-fee),
  [Isthmus receipt fields and deposit exemption](https://docs.base.org/upgrades/isthmus/exec-engine#receipts),
  [deposit execution](https://docs.base.org/specifications/base-protocol/bridging/deposits#execution).
- **Checked:** 2026-11-30

### PF-65

Base mainnet enabled a minimum L2 base fee of 200,000 wei per gas on
December 4, 2025. It raised the floor to 5,000,000 wei per gas
(0.005 gwei) on February 19, 2026. Every unit of gas in an ordinary
transaction incurs at least that floor while the setting is in force,
including when the transaction emits no logs.

See also PF-64.
- **Source:** [Base mainnet configuration changelog](https://docs.base.org/base-chain/network-information/configuration-changelog#base-mainnet),
  [minimum base fee rule](https://docs.base.org/upgrades/jovian/exec-engine#minimum-base-fee).
- **Checked:** 2026-11-30

### PF-66

In July 2025 Base introduced Flashblocks on mainnet. The builder streamed
preconfirmations every 200 milliseconds within a two-second block. Denim
replaced Flashblocks on November 5, 2026 at 18:00 UTC. Each 200-millisecond
step is now a canonical L2 block with its own hash, receipts and state root.
The ordinary block timestamp has whole-second resolution. The optional
`timestampMs` gives the full timestamp in milliseconds. Historical RPC
responses omit it when the block body or BaseTime metadata is unavailable.
The whole-second field alone cannot recover the subsecond part after activation.
In post-Denim blocks the first two transactions carry L1 information and
the BaseTime update, respectively.
Both are protocol deposits.

- **Source:** [Base's Flashblocks launch retrospective](https://www.base.org/blog/flashblocks-deep-dive),
  [Denim mainnet activation](https://docs.base.org/upgrades/denim/overview),
  [Denim block format and RPC timestamps](https://docs.base.org/upgrades/denim/200ms-blocks).
- **Checked:** 2026-11-30. Confirmed the activation time and when historical RPC responses omit `timestampMs`.

### PF-67

An externally owned account on Base can delegate execution to a contract.
Since Isthmus activated on May 9, 2025, the code of such an account can
hold a 23-byte delegation indicator made up of `ef0100` followed by the
20-byte address of the contract whose code will execute. A code lookup
therefore also finds nonempty code at delegated accounts.

- **Source:** [Base Isthmus activation](https://docs.base.org/upgrades/isthmus/overview),
  [EIP-7702 delegation indicator](https://eips.ethereum.org/EIPS/eip-7702#delegation-indicator).
- **Checked:** 2026-11-30

### PF-68

The projects list these pool factories on Base mainnet.

| Deployment | Factory |
|---|---|
| Uniswap V2 | `0x8909Dc15e40173Ff4699343b6eB8132c65e18eC6` |
| Uniswap V3 | `0x33128a8fC17869897dcE68Ed026d694621f6FDfD` |
| PancakeSwap V3 | `0x0BFbCF9fa4f9C56B0F40a671Ad40E0805A091865` |
| Solidly V3 | `0x70Fe4a44EA505cFa3A57b95cF2862D4fd5F0f687` |
| Aerodrome classic | `0x420DD381b31aEf6683db6B902084cB0FFECe40Da` |
| Aerodrome Slipstream, initial | `0x5e7BB104d84c7CB9B682AaC2F3d509f5F406809A` |
| Aerodrome Slipstream, Gauge Caps | `0xaDe65c38CD4849aDBA595a4323a8C7DdfE89716a` |
| Aerodrome Slipstream, Gauges V3 | `0xf8f2eB4940CFE7d13603DDDD87f123820Fc061Ef` |

Uniswap's V2 factory maps the two token addresses to a pool with
`getPair`. Uniswap V3 and PancakeSwap V3 use the tokens and fee tier with
`getPool`. Solidly V3 uses the two tokens and the pool's tick spacing
with `getPool(address,address,int24)`.
The two Aerodrome factory interfaces expose `isPool(address)` to check
whether a pool came from that factory.

Uniswap V4 uses a single PoolManager for its pools on Base,
`0x498581ff718922c3f8e6a244956af099b2652b2b`. A pool ID identifies
the individual pool in the manager's events.

See also PF-2, PF-55, PF-69, PF-80, PF-81, PF-149.
- **Source:** [Uniswap V2 deployments](https://developers.uniswap.org/docs/protocols/v2/deployments),
  [Uniswap V3 Base deployments](https://developers.uniswap.org/docs/protocols/v3/deployments/v3-base-deployments),
  [Uniswap V4 Base deployments](https://developers.uniswap.org/docs/protocols/v4/deployments#base-8453),
  [PancakeSwap V3 deployments](https://developer.pancakeswap.finance/contracts/v3/addresses),
  [Solidly Base deployments](https://docs.solidly.com/resources/contract-addresses.html#base),
  [Aerodrome classic deployments](https://github.com/aerodrome-finance/contracts#deployment),
  [Slipstream deployments](https://github.com/aerodrome-finance/slipstream#deployments).
  The factory interfaces specify the membership checks for
  [Uniswap V2](https://github.com/Uniswap/v2-core/blob/master/contracts/interfaces/IUniswapV2Factory.sol),
  [Uniswap V3](https://github.com/Uniswap/v3-core/blob/main/contracts/interfaces/IUniswapV3Factory.sol),
  [PancakeSwap V3](https://github.com/pancakeswap/pancake-v3-contracts/blob/main/projects/v3-core/contracts/interfaces/IPancakeV3Factory.sol),
  [Solidly V3](https://sourcify.dev/server/v2/contract/8453/0x70Fe4a44EA505cFa3A57b95cF2862D4fd5F0f687?fields=abi),
  [Aerodrome classic](https://github.com/aerodrome-finance/contracts/blob/main/contracts/interfaces/factories/IPoolFactory.sol)
  and [Slipstream](https://github.com/aerodrome-finance/slipstream/blob/main/contracts/core/interfaces/ICLFactory.sol).
- **Checked:** 2026-11-30

### PF-69

Uniswap V2 and Aerodrome classic pairs emit `Swap` with four unsigned
amounts in the data, in the order token0 in, token1 in, token0 out,
token1 out. The recipient appears last in the Uniswap event signature and
second in Aerodrome's, so the first topics differ. On a simple swap,
the nonzero input and output identify the direction. A Uniswap V2 swap
can also have both inputs positive if it passes the pair's balance checks
(PF-150).

Uniswap V3, Solidly V3 and Aerodrome Slipstream use the same `Swap`
event signature.
The first two amounts are signed changes in the pool's balances of token0
and token1. A positive change is input to the pool and a negative change
is output from the pool. PancakeSwap V3 uses the same five data words
followed by the protocol fees in token0 and token1, giving a distinct
seven-word `Swap` event. The pool's `token0()` and `token1()` identify
the assets on each leg. Slipstream and PancakeSwap V3 include the swap
fee in the input owed to the pool. Their settlement transfers already
reflect this fee.

In V4 the manager emits `Swap` with an indexed pool ID and sender.
Its two signed amounts are from the caller's perspective. For the swap,
a negative amount is owed to the manager and a positive amount is due
to the caller. The event precedes the `afterSwap` hook, which can change
the caller's final settlement. The event omits the token addresses.

ERC-20 and ERC-721 share the `Transfer(address,address,uint256)` signature.
Both logs identify the token contract by its emitting address and index the
sender and recipient. ERC-20 puts the amount in one 32-byte data word.
ERC-721 puts the token ID in a fourth topic and leaves the data empty.

See also PF-60, PF-68, PF-74, PF-75, PF-80, PF-125, PF-150.
- **Source:** [Uniswap V2 pair interface](https://github.com/Uniswap/v2-core/blob/master/contracts/interfaces/IUniswapV2Pair.sol),
  [Aerodrome classic pool interface](https://github.com/aerodrome-finance/contracts/blob/main/contracts/interfaces/IPool.sol),
  [Uniswap V3 pool events](https://github.com/Uniswap/v3-core/blob/main/contracts/interfaces/pool/IUniswapV3PoolEvents.sol),
  [PancakeSwap V3 pool events](https://github.com/pancakeswap/pancake-v3-contracts/blob/main/projects/v3-core/contracts/interfaces/pool/IPancakeV3PoolEvents.sol),
  [verified Solidly V3 pool source on Base](https://sourcify.dev/server/v2/contract/8453/0x551a0e3d267bea87048f08cc94cc6035ad99221b?fields=abi,sources),
  [Slipstream pool events](https://github.com/aerodrome-finance/slipstream/blob/main/contracts/core/interfaces/pool/ICLPoolEvents.sol),
  [Uniswap V4 pool events](https://github.com/Uniswap/v4-core/blob/main/src/interfaces/IPoolManager.sol),
  [PoolManager implementation](https://github.com/Uniswap/v4-core/blob/main/src/PoolManager.sol),
  [V4 balance deltas](https://developers.uniswap.org/docs/protocols/v4/guides/flash-accounting),
  [Slipstream swap accounting](https://github.com/aerodrome-finance/slipstream/blob/main/contracts/core/CLPool.sol#L679-L695),
  [PancakeSwap V3 swap accounting](https://github.com/pancakeswap/pancake-v3-contracts/blob/main/projects/v3-core/contracts/PancakeV3Pool.sol#L630-L646),
  [ERC-20 Transfer](https://eips.ethereum.org/EIPS/eip-20#transfer-1),
  [ERC-721 Transfer](https://eips.ethereum.org/EIPS/eip-721#specification),
  [Solidity event encoding](https://docs.soliditylang.org/en/latest/abi-spec.html#events).
- **Checked:** 2026-11-30

### PF-181

On Base mainnet, the wrapped native ETH contract is
`0x4200000000000000000000000000000000000006`. WETH9 credits one raw
WETH unit per wei deposited and redeems each raw unit for one wei.
Circle lists `0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913` as native
USDC on Base. At Base block 64,234,672, the two contracts' `decimals()`
getters returned 18 and 6 respectively.

- **Source:** [Base wrapped native token](https://developers.uniswap.org/docs/protocols/v3/deployments/v3-base-deployments#wrapped-native-token-addresses),
  [WETH9 predeploy](https://specs.optimism.io/protocol/predeploys.html#weth9),
  [WETH9 implementation](https://github.com/ethereum-optimism/optimism/blob/2b1c99b39744579cc226077d356ae9e5f162db4a/packages/contracts-bedrock/src/vendor/WETH9.sol#L18-L52),
  [Circle's Base USDC address](https://developers.circle.com/stablecoins/usdc-contract-addresses#mainnet).
- **Checked:** 2026-11-30

### PF-188

On Base, Uniswap lists WETH at `0x4200000000000000000000000000000000000006`
and QuoterV2 at `0x3d4e44Eb1374240CE5F1B871ab261CD16335B76a`.
Circle lists native USDC at `0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913`.
At Base block 64122122, the PF-68 factory's `getPool(WETH, USDC, 500)`
returned `0xd0b53d9277642d899df5c87a3966a349a798f224`. The pool reported
WETH as token0 and USDC as token1. Their decimals were 18 and 6.
Read in this order, the price in PF-56
is in raw USDC per raw WETH. The single-pool quotes in PF-187 apply.
PF-66 describes Base's header timestamp precision.

- **Source:** [Uniswap Base deployments and pool lookup](https://developers.uniswap.org/docs/protocols/v3/deployments/v3-base-deployments),
  [Circle USDC deployments](https://developers.circle.com/stablecoins/usdc-contract-addresses).
  Lesson 31 read the factory, token order, decimals and fee together at
  block 64122122. The pool quoted 167.809635 USDC to buy exactly 0.1 WETH.
- **Checked:** 2026-11-30

### PF-189

On Base, GasPriceOracle at `0x420000000000000000000000000000000000000F`
provides inputs to the fee calculation in PF-64. Fjord introduced
`getL1FeeUpperBound` at mainnet timestamp 1720627201 (July 10, 2024,
16:00:01 UTC). It takes the unsigned serialized transaction length in
bytes and returns an upper-bound estimate for the L1 fee in wei.
Isthmus introduced the operator fee and `getOperatorFee` at mainnet
timestamp 1746806401 (May 9, 2025, 16:00:01 UTC). The method takes the
execution gas used and returns the operator fee in wei.

- **Source:** Base's [Fjord activation](https://docs.base.org/upgrades/fjord/overview),
  [Fjord oracle changes](https://docs.base.org/upgrades/fjord/predeploys),
  [Isthmus activation](https://docs.base.org/upgrades/isthmus/overview) and
  [Isthmus oracle changes](https://docs.base.org/upgrades/isthmus/predeploys).
  At Base block 20000000 the L1 estimate for 300 unsigned bytes was
  427,331,056,379 wei. At block 64122122 it was 1,092,508,114 wei, with
  a zero operator fee for 150,000 gas.
- **Checked:** 2026-11-30 (added the activation times and verified the pre-Isthmus quote).

## Arbitrum

### PF-86

Arbitrum One (chain ID 42161) launched Timeboost on April 17, 2025. Its
ExpressLaneAuction proxy is `0x5fcb496a31b7AE91e7c9078Ec662bd7A55cd3079`.
Under Timeboost the sequencer ordered transactions by arrival time, with a
nominal 200 ms delay for ordinary transactions. The express lane bypassed
that delay. On September 23, 2026,
Arbitrum One switched to Priority Gas Auctions (PGA). The old auction
contract and its logs remain readable.

See also PF-88.
- **Source:** Offchain Labs' archived [deployment table](https://github.com/OffchainLabs/arbitrum-docs/blob/7e3b438a0b3c36c66af407ec5255986ff3cb696d/arbitrum-docs/how-arbitrum-works/timeboost/how-to-use-timeboost.mdx)
  and [Timeboost introduction](https://github.com/OffchainLabs/arbitrum-docs/blob/7e3b438a0b3c36c66af407ec5255986ff3cb696d/arbitrum-docs/how-arbitrum-works/timeboost/gentle-introduction.mdx),
  the [sequencer ordering policies](https://developer.arbitrum.io/how-arbitrum-works/deep-dives/sequencer-transaction-flow)
  and the [ArbOS 61 notice](https://developer.arbitrum.io/notices/arbos61-upgrade-notice) for the PGA activation date.
- **Checked:** 2026-11-30

### PF-87

The auction sells control for the **next** round. For round `r` the start is
`offsetTimestamp + r * roundDurationSeconds` in Unix seconds. The end in the
events is inclusive, `start + roundDurationSeconds - 1`. On Arbitrum One,
`roundTimingInfo()` returned offset `1741687071` and duration `60` at blocks
422816395, 437054250 (original March scan), 437054251 (March replay),
507945587 and 528801271. Rounds on that clock start at second 51 of each
UTC minute. A change of clock emits
`SetRoundTimingInfo(uint64,int64,uint64,uint64,uint64)`. The two pairs in
`resolvedRounds()` hold the controller and round number for the two most
recent settlements, newest first.

See also PF-89, PF-90.
- **Source:** [Round time calculation](https://github.com/OffchainLabs/nitro-contracts/blob/67487333202561b74492d07de62a4f56be28560e/src/express-lane-auction/RoundTimingInfo.sol),
  [settlement for the next round](https://github.com/OffchainLabs/nitro-contracts/blob/67487333202561b74492d07de62a4f56be28560e/src/express-lane-auction/ExpressLaneAuction.sol),
  [timing event and getter](https://github.com/OffchainLabs/nitro-contracts/blob/67487333202561b74492d07de62a4f56be28560e/src/express-lane-auction/IExpressLaneAuction.sol)
  and [resolved rounds in newest-first order](https://github.com/OffchainLabs/nitro-contracts/blob/67487333202561b74492d07de62a4f56be28560e/src/express-lane-auction/ExpressLaneAuction.sol#L562-L566).
  Lesson 23 read the getter by block hash and checked each sampled award's timestamps.
- **Checked:** 2026-11-30

### PF-88

`reservePrice()` is the active auction's minimum acceptable bid.
`minReservePrice()` is the lower bound for setting that reserve. At Arbitrum
One blocks 422816395, 437054250, 437054251, 507945587 and 528801271 both
getters returned `1000000000000000` wei of WETH (0.001 WETH). At the same
blocks `biddingToken()` returned `0x82af49447d8a07e3bd95bd0d56f35241523fbab1`,
whose `decimals()` was 18. The November block still holds these settings after retirement.
Reserve updates emit `SetReservePrice(uint256,uint256)` (old and new values).

See also PF-86, PF-89.
- **Source:** [Auction interface and getters](https://github.com/OffchainLabs/nitro-contracts/blob/67487333202561b74492d07de62a4f56be28560e/src/express-lane-auction/IExpressLaneAuction.sol)
  and [reserve setter](https://github.com/OffchainLabs/nitro-contracts/blob/67487333202561b74492d07de62a4f56be28560e/src/express-lane-auction/ExpressLaneAuction.sol).
  Lesson 23 read the four getters together at each block using PF-22.
- **Checked:** 2026-11-30

### PF-89

`AuctionResolved(bool,uint64,address,address,uint256,uint256,uint64,uint64)`
records one winning round. After the signature, the three topics are
`isMultiBidAuction`, `firstPriceBidder` and `firstPriceExpressLaneController`.
The data words are `round`, `firstPriceAmount`, `price`, `roundStartTimestamp`
and `roundEndTimestamp`. The contract debits the winning bidder by `price`.
The contract trusts the auctioneer to choose the settlement path based on
the qualifying bids it receives. On the single-bid path the auctioneer
submits the winning bid and the winner pays the reserve. On the multi-bid
path it submits the top two bids and the winner pays the second bid. The
flag records that choice. The event omits the total number of bids the
auctioneer received. `firstPriceAmount` is the winner's offered amount.

See also PF-87, PF-88, PF-90.
- **Source:** [Event declaration](https://github.com/OffchainLabs/nitro-contracts/blob/67487333202561b74492d07de62a4f56be28560e/src/express-lane-auction/IExpressLaneAuction.sol#L83-L104),
  [auctioneer's choice of settlement path](https://github.com/OffchainLabs/nitro-contracts/blob/67487333202561b74492d07de62a4f56be28560e/src/express-lane-auction/IExpressLaneAuction.sol#L400-L420)
  and [charge to the winning bidder and settlement paths](https://github.com/OffchainLabs/nitro-contracts/blob/67487333202561b74492d07de62a4f56be28560e/src/express-lane-auction/ExpressLaneAuction.sol#L349-L503).
- **Checked:** 2026-11-30

### PF-90

`SetExpressLaneController(uint64,address,address,address,uint64,uint64)` has
three indexed addresses in order: previous controller, new controller and
transferor. The data holds the round, start and inclusive end. Settlement
emits this event first, with zero as both previous controller and transferor,
then emits PF-89 in the same transaction. The bidder can nominate a different
controller. A later transfer emits another controller event with the previous
controller and the caller that transferred control. The event has no sale
price or customer transaction list.

See also PF-87, PF-89.
- **Source:** [Controller event](https://github.com/OffchainLabs/nitro-contracts/blob/67487333202561b74492d07de62a4f56be28560e/src/express-lane-auction/IExpressLaneAuction.sol#L106-L121),
  [initial assignment](https://github.com/OffchainLabs/nitro-contracts/blob/67487333202561b74492d07de62a4f56be28560e/src/express-lane-auction/ExpressLaneAuction.sol#L354-L371)
  and [transfer logic](https://github.com/OffchainLabs/nitro-contracts/blob/67487333202561b74492d07de62a4f56be28560e/src/express-lane-auction/ExpressLaneAuction.sol#L522-L559).
- **Checked:** 2026-11-30

### PF-190

On Arbitrum One, Uniswap lists the v3 factory and QuoterV2 at the same
addresses given for Ethereum in PF-55. Its WETH is the address in PF-88.
Circle lists native USDC at `0xaf88d065e77c8cC2239327C5EDb3A432268e5831`.
At Arbitrum One block 528752888 the factory's `getPool(WETH, USDC, 500)`
returned `0xc6962004f452be9203591991d15f6b388e09e8d0`. The pool reported
WETH as token0 and USDC as token1. Their decimals were 18 and 6. Its price and quotes
follow PF-56 and PF-187 with the same units as PF-188.

Arbitrum One's L2 block timestamps can stay equal across successive
blocks. The sequencer normally sets them from its clock, and each timestamp
must be at least the preceding one. A lookup for the last L2 block at or
before a time must therefore include the last block tied at that time.

- **Source:** [Uniswap Arbitrum deployments and pool lookup](https://developers.uniswap.org/docs/protocols/v3/deployments/v3-arbitrum-deployments),
  [Circle USDC deployments](https://developers.circle.com/stablecoins/usdc-contract-addresses)
  and [Arbitrum block timestamps](https://docs.arbitrum.io/time).
  At block 528752888 the pool quoted 167.817412 USDC to buy exactly 0.1 WETH.
- **Checked:** 2026-11-30

### PF-191

On Arbitrum One the second result of `ArbGasInfo.getPricesInWei()` at
`0x000000000000000000000000000000000000006c` gives the posting price
in wei per compressed byte. Nitro prices an ordinary sequencer
transaction using the compressed size of its serialized bytes. It
converts the resulting wei charge to whole L2 gas units by dividing
by the gas price paid, rounding down. For a zero-tip model the divisor
is the block's base fee.

- **Source:** [ArbGasInfo price tuple](https://github.com/OffchainLabs/nitro/blob/consensus-v61/precompiles/ArbGasInfo.go#L23-L60),
  [Nitro poster cost](https://github.com/OffchainLabs/nitro/blob/consensus-v61/arbos/l1pricing/l1pricing.go#L486-L517)
  and [Nitro poster gas calculation](https://github.com/OffchainLabs/nitro/blob/consensus-v61/arbos/tx_processor.go#L449-L518).
  At Arbitrum One block 528752888 the precompile returned 19,674,592
  wei per compressed byte. The block base fee was 20,052,000 wei per gas.
- **Checked:** 2026-11-30
