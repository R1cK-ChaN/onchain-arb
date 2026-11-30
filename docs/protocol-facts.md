# Protocol facts

Statements about how a protocol or chain behaves, each with its source and
the date it was checked. Lessons cite an entry by id. Ids are permanent: never
renumber or reuse one. All entries are for Ethereum mainnet unless they say
otherwise.

### PF-1

USDC is the ERC-20 at `0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48` with 6
decimals. WETH is the ERC-20 at `0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2`
with 18 decimals.

- **Source:** `symbol()` and `decimals()` read from both contracts at block
  26499215. The addresses themselves were not compared with the issuers'
  published lists.
- **Checked:** 2026-11-26

### PF-2

The Uniswap V2 factory is `0x5C69bEe701ef814a2B6a3EDD4B1652CB9cc5aA6f` and the
SushiSwap V2 factory is `0xC0AEe478e3658e2610c5F7A4A2E1777cE9e4f2Ac`. Each
factory's `getPair(tokenA, tokenB)` returns the address of the pool for that
token pair, or the zero address if none exists.

- **Source:** [Uniswap V2 deployments](https://docs.uniswap.org/contracts/v2/reference/smart-contracts/v2-deployments),
  [Sushi CPAMM contracts](https://docs.sushi.com/contracts/cpamm); `getPair`
  for USDC/WETH read at block 26499213.
- **Checked:** 2026-11-26

### PF-3

A V2 pair exposes `token0()` and `getReserves()`. `getReserves()` returns
`reserve0` and `reserve1` in the smallest units of `token0` and `token1`. For
the USDC/WETH pairs of both factories in PF-2, `token0` is USDC.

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

- **Source:** [UniswapV2Pair.sol](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol)
  (`_update` emits `Sync` and is called from `mint`, `burn`, `swap` and
  `sync`); for both pairs in PF-3, the data of the last `Sync` at block
  26499246 compared with `getReserves()` at that block, equal.
- **Checked:** 2026-11-26

### PF-6

A transaction pays `gasUsed * effectiveGasPrice`. The block's base fee per gas
is burned. The remainder, `effectiveGasPrice - baseFeePerGas` per gas, is the
priority fee and goes to the block's fee recipient. A receipt does not show
any other payment a transaction makes to the fee recipient, such as a direct
ETH transfer from a contract.

- **Source:** [EIP-1559](https://eips.ethereum.org/EIPS/eip-1559). The last
  sentence follows from what a receipt contains and was not checked against a
  trace.
- **Checked:** 2026-11-26

### PF-7

A V2 pair's `swap(amount0Out, amount1Out, to, data)` pays out first and then
looks at its own token balances. Whatever its balance of a token exceeds the
stored reserve by is that token's input, so the input must already have been
transferred to the pair, or be transferred during the callback that `swap`
makes to `to` when `data` is not empty. The call reverts unless some input
arrived and the product of the balances, each reduced by 0.3% of its input,
is at least the product of the old reserves. Anyone may call `swap`.

- **Source:** [UniswapV2Pair.sol](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol)
  (`swap`, the `INSUFFICIENT_INPUT_AMOUNT` and `K` checks); swaps made this
  way against both pairs in PF-3 on a local fork of block 26499325 succeeded
  with the output of PF-4.
- **Checked:** 2026-11-26

### PF-8

Sending ETH to `deposit()` on the WETH contract in PF-1 credits the caller
with the same amount of WETH.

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

- **Source:** [Understanding bundles](https://docs.flashbots.net/flashbots-auction/advanced/understanding-bundles),
  [Coinbase payments](https://docs.flashbots.net/flashbots-auction/advanced/coinbase-payment)
- **Checked:** 2026-11-26

### PF-20

The third value `getReserves()` returns from a V2 pair, `blockTimestampLast`,
is the timestamp of the last block in which the pair stored new reserves,
modulo 2^32. It is set by the same `_update` that emits `Sync` (PF-5), so a
pair whose `blockTimestampLast` is `t` has had the same reserves since `t`.

- **Source:** [UniswapV2Pair.sol](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol)
  (`_update`, `getReserves`); for both pairs in PF-3 at block 26499575, the
  value compared with the timestamp of the block of the pair's last `Sync`
  (blocks 26499518 and 26499465), equal. Not checked on any other pair.
- **Checked:** 2026-11-26

### PF-21

A V2 factory keeps every pair it has created in `allPairs`, readable by
index, and `allPairsLength()` returns their number. A pair is added once, when
it is created, and is never removed. At block 26499575 the SushiSwap factory
in PF-2 had 4,843 pairs and the Uniswap V2 factory 528,717.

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

- **Source:** [mds1/multicall3 README](https://github.com/mds1/multicall3/blob/main/README.md)
  for the address and the interface; at block 26499575, `getReserves()` of
  both pairs in PF-3 read directly and through `aggregate3`, equal.
- **Checked:** 2026-11-26

### PF-23

A V2 pair sends tokens with a low-level call to the token's
`transfer(to, amount)` and reverts with `UniswapV2: TRANSFER_FAILED` if that
call reverts or returns `false`; the token's own revert message is not passed
on. In `swap`, a zero output reverts with
`UniswapV2: INSUFFICIENT_OUTPUT_AMOUNT`, an input of zero (PF-7) with
`UniswapV2: INSUFFICIENT_INPUT_AMOUNT`, and a failed balance check with
`UniswapV2: K`. Storing a balance above 2^112 - 1 reverts with
`UniswapV2: OVERFLOW`. The pair never asks the token how much actually moved:
it reads its own balances afterwards (PF-7).

- **Source:** [UniswapV2Pair.sol](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol)
  (`_safeTransfer`, `_update`, `swap`). `TRANSFER_FAILED`, `OVERFLOW` and
  `INSUFFICIENT_OUTPUT_AMOUNT` were each seen on a local fork of block
  26499575 in lesson 10; the other two were not.
- **Checked:** 2026-11-26

### PF-24

A V2 factory sorts the two token addresses when it creates a pair: `token0`
is the lower address and `token1` the higher. The pair of two tokens
therefore has the same `token0` on Uniswap V2 and on SushiSwap.

- **Source:** [UniswapV2Factory.sol](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Factory.sol)
  (`createPair`). Lesson 11 orients 6,778 pools by this rule at block
  26503367, and for all 41 cycles it saved, the swap formula evaluated on a
  local fork with `token0()` read from each pair gave the same number. That
  the SushiSwap factory is the same code was not checked.
- **Checked:** 2026-11-27

### PF-25

DAI is the ERC-20 at `0x6B175474E89094C44Da98b954EedeAC495271d0F` with 18
decimals. Uniswap V2 has a USDC/DAI pair at
`0xAE461cA67B15dc8dc81CE7615e0320dA1A9aB8D5`.

- **Source:** `decimals()` and `symbol()` ("DAI") read from the contract, and
  `getPair(DAI, USDC)` read from the Uniswap V2 factory in PF-2, all at block
  26503367. The address was not compared with the
  issuer's published list.
- **Checked:** 2026-11-27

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

- **Source:** [Positions & Tokens](https://docs.polymarket.com/concepts/positions-tokens.md),
  [Prices & Orderbook](https://docs.polymarket.com/concepts/prices-orderbook.md),
  [Order Lifecycle](https://docs.polymarket.com/concepts/order-lifecycle.md).
  Taken from the documentation; not checked against the settlement contracts.
- **Checked:** 2026-11-26

### PF-14

Two public endpoints need no account or key.

`GET https://gamma-api.polymarket.com/markets` lists markets. A market's two
outcome identifiers are the JSON-encoded string `clobTokenIds` when `version`
is `v1` and the array `positionIds` when it is `v2`; index 0 is YES and index
1 is NO. `feesEnabled` and `feeSchedule` carry the fee parameters (PF-16).

`POST https://clob.polymarket.com/books` with a body of
`[{"token_id": "..."}, ...]` (at most 500) returns one book per identifier:
`bids` in ascending price, `asks` in descending price, prices and sizes as
decimal strings, a `hash` of the book state and a `timestamp` in milliseconds.
The timestamp is the time the book last changed, not the time of the read. The
two outcomes of a market normally carry the same timestamp. A market that is
not accepting orders is left out of the response.

- **Source:** [Market Details](https://docs.polymarket.com/market-data/market-details.md),
  [Prices and Order Books](https://docs.polymarket.com/market-data/prices-order-books.md).
  The last three sentences are observations, not documentation: over four
  reads two seconds apart of 11 markets, a book's timestamp changed exactly
  when its hash changed and otherwise stayed in the past (up to 119 seconds);
  in 15,000 pairs read by lesson 7, the two timestamps differed in 127. Only
  `v1` markets were observed; the `v2` identifier rule is from the
  documentation.
- **Checked:** 2026-11-26

### PF-15

The NO book of a market is its YES book seen from the other side: a YES bid
at `p` for `n` shares appears as a NO ask at `1 - p` for `n` shares, and a YES
ask at `p` as a NO bid at `1 - p`. There is one set of resting orders, not
two. It follows that the best YES ask plus the best NO ask equals 1 plus the
YES spread, and the best YES bid plus the best NO bid equals 1 minus it.

- **Source:** observation by lesson 7 on 2026-11-26, comparing every price
  level of both books. 12:18:05 to 12:19:04 UTC, 20 markets: 443 of 443 pairs
  equal. 12:28:44 to 12:38:43 UTC, 50 markets: 12,218 of 12,227 pairs equal;
  in the other nine, one level showed a different size in the two views and
  the prices agreed. The cause of those nine was not established. The two
  sums equalled 1 plus and minus the YES spread in all 12,227. The
  documentation does not state the mirror; it is what the matching rule in
  PF-13 implies.
- **Checked:** 2026-11-26

### PF-16

A taker pays a fee of `C * rate * p * (1 - p)` pUSD, where `C` is the number
of shares and `p` the price. Makers pay nothing. `rate` is set per market
(`feeSchedule.rate`; between 0 and 0.05 in the published table, by category)
and the fee is kept to 5 decimal places, with anything smaller than
0.00001 pUSD charged as zero. `feeSchedule.exponent` is described as an
exponent applied to the price component; the published formula has none, and
every market observed had `exponent` 1.

- **Source:** [Fees](https://docs.polymarket.com/trading/fees.md),
  [Market Details](https://docs.polymarket.com/market-data/market-details.md#trading-fees).
  The documentation says "rounded to 5 decimal places" without a direction;
  lesson 7 rounds down, which is the reading consistent with "anything smaller
  rounds to zero". Not checked against a settled trade.
- **Checked:** 2026-11-26

### PF-17

A negative-risk event groups binary markets whose outcomes exclude each other.
Exactly one market in the group resolves YES and every other one resolves NO;
there is no partial payout. One NO share of any market in the group can be
converted, atomically, into one YES share of every other market in the group.
Together with a split (PF-13), `1 pUSD` therefore becomes one YES of every
outcome: split it into YES and NO of one market, then convert that NO.

An augmented negative-risk event can gain outcomes after trading starts. It
has named outcomes, placeholder outcomes that may be named later, and one
"Other" outcome that wins when no named outcome does and whose meaning narrows
each time a placeholder is named. The documentation says to trade named
outcomes only.

- **Source:** [Negative Risk Markets](https://docs.polymarket.com/concepts/negative-risk.md),
  [Markets & Events](https://docs.polymarket.com/concepts/markets-events.md),
  [Positions & Tokens](https://docs.polymarket.com/concepts/positions-tokens.md).
  Taken from the documentation; the conversion was not checked against the
  contracts, and whether it costs a fee or works while some markets of the
  group are already resolved was not checked. The documentation describes the
  conversion from NO to YES only; no way to turn one YES of every outcome
  back into pUSD before resolution was found in it.
- **Checked:** 2026-11-26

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

- **Source:** [List events](https://docs.polymarket.com/api-reference/events/list-events.md)
  for the endpoint. The compression rule is the endpoint's own error message
  (`gzip_required`) on a request for 100 events. The second paragraph is one
  response read at about 12:42 UTC; reading placeholders as the markets that
  are neither `active` nor `closed` is an inference from those counts and
  PF-17, not a documented rule.
- **Checked:** 2026-11-26

### PF-19

Binance serves spot candlesticks without an account at
`GET /api/v3/klines`, with `symbol`, `interval` (the shortest is `1s`),
`startTime` in milliseconds and `limit`. Klines are identified by their open
time. The host `data-api.binance.vision` serves public market data only. In
each returned row, element 0 is the open time in milliseconds and element 4
is the close price as a decimal string. A second without trades still has a
row.

- **Source:** [Binance spot REST API, market data endpoints](https://github.com/binance/binance-spot-api-docs/blob/master/rest-api.md)
  for the endpoint, parameters and host. The row layout and the rows for
  seconds without trades were observed on ETHUSDC on 2026-11-26 (1,000
  consecutive seconds, no gaps, 495 with zero volume) and not compared with
  the documentation's response example.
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

- **Source:** [Polymarket contract deployments](https://docs.polymarket.com/resources/contracts.md)
  for the table and the two position systems. The underlying tokens also
  match the [adapter's Polygon deployment file](https://github.com/Polymarket/neg-risk-ctf-adapter/blob/f78b35b0863b4308a431ca307d06f49b2ea65e78/addresses.json).
  The [split](https://github.com/Polymarket/ctf-exchange-v2/blob/ccc0596074f4dfd62c944fbca4de252893b82b4b/src/adapters/CtfCollateralAdapter.sol#L54-L75)
  and [conversion](https://github.com/Polymarket/ctf-exchange-v2/blob/ccc0596074f4dfd62c944fbca4de252893b82b4b/src/adapters/NegRiskCtfCollateralAdapter.sol#L57-L90)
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

- **Source:** [NegRiskIdLib](https://github.com/Polymarket/neg-risk-ctf-adapter/blob/f78b35b0863b4308a431ca307d06f49b2ea65e78/src/libraries/NegRiskIdLib.sol),
  [NegRiskAdapter ID functions](https://github.com/Polymarket/neg-risk-ctf-adapter/blob/f78b35b0863b4308a431ca307d06f49b2ea65e78/src/NegRiskAdapter.sol#L70-L92).
  For Gamma event 770450 at block 98215913, the question count, all five
  condition IDs and all ten position IDs matched the adapter.
- **Checked:** 2026-11-30

### PF-40

For a CTF conversion of `a` smallest units of NO in each of `k` distinct
questions, let `fee = (a * getFeeBips(marketId)) // 10_000`, rounded down.
The adapter delivers `a - fee` YES units of each remaining question. It
also releases `(k - 1) * (a - fee)` collateral units. When the fee is
positive, the vault receives the withheld shares and collateral.

- **Source:** [NegRiskAdapter.convertPositions](https://github.com/Polymarket/neg-risk-ctf-adapter/blob/f78b35b0863b4308a431ca307d06f49b2ea65e78/src/NegRiskAdapter.sol#L212-L322).
  At Polygon block 98215913 the adapter returned zero fee bps for Gamma
  event 770450. Fork conversions with one and two NO positions each left
  one full YES share in all five questions after the initial splits. The
  conversions returned zero and one pUSD respectively. A positive fee was
  checked in source only.
- **Checked:** 2026-11-30
