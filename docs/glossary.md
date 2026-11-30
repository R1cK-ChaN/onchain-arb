# Glossary

## Arbitrage

Arbitrage uses a difference in prices to buy an asset more cheaply than it
can be sold elsewhere. The two-pool lesson asks whether the difference is
large enough to pay for both swaps and the gas they use.
[Lesson 1](../lessons/01-two-pool-gap/README.md)

## Atomicity

A trade is atomic when all its steps take effect together or all of them are
undone. Atomic arbitrage puts the swaps in one transaction. The fork test
checks the trader's balance and both pools' reserves after a losing round
trip reverts.
[Lesson 3](../lessons/03-atomic-arb/README.md), [Lesson 30](../lessons/30-arbitrage-census-on-base/README.md), [PF-123](protocol-facts.md#pf-123)

## Base fee

On Ethereum the execution base fee is the ETH burned per unit of execution
gas used. Lesson 1 uses the block's base fee to price an assumed gas bill.
Lesson 5 adds up the burn and the tips from actual transactions.
[Lesson 1](../lessons/01-two-pool-gap/README.md), [Lesson 5](../lessons/05-paying-for-position/README.md), [PF-6](protocol-facts.md#pf-6)

## Basis point (bp)

A basis point is one hundredth of a percentage point. Expressing both the
price gap and the swap fees in basis points makes them easy to compare.
[Lesson 1](../lessons/01-two-pool-gap/README.md)

## Best bid and best ask

The best bid is the highest price someone currently offers to pay, and the
best ask is the lowest price someone currently offers to accept. The size
quoted at each price tells the lesson how many shares it can price at that
level. [Lesson 7](../lessons/07-yes-no-sum/README.md), [PF-14](protocol-facts.md#pf-14)

## Builder

A block builder chooses transactions and arranges them into a candidate
block. Lesson 5 compares tips per unit of gas with transaction positions. A
position alone does not reveal who arranged or paid for it.
[Lesson 5](../lessons/05-paying-for-position/README.md), [PF-11](protocol-facts.md#pf-11)

## Complete set

A complete set holds a share for every possible outcome. In a binary market
the lesson prices a YES share and a NO share together, then compares their
total cost with the collateral the pair can be merged into.
[Lesson 7](../lessons/07-yes-no-sum/README.md), [PF-13](protocol-facts.md#pf-13)

## Cycle

A cycle is a swap route that ends in the token it started with, such as WETH
to USDC to DAI and back to WETH. Lessons 21 and 30 look for simple cycles in
a single receipt. Each pool is visited once, as is each token before the
return to the start. Each intermediate output must match the next input
exactly, with a surplus in just one token.
[Lesson 11](../lessons/11-three-hop-cycles/README.md), [Lesson 21](../lessons/21-atomic-arbitrage-census/README.md), [Lesson 30](../lessons/30-arbitrage-census-on-base/README.md), [PF-74](protocol-facts.md#pf-74), [PF-75](protocol-facts.md#pf-75)

## Depth

Depth describes how much can be traded before the price moves by a given
amount. In an order book, the size at the best ask limits how much can be
bought there. In the pool census, a shallow pool can show a wide price gap
while offering very little to buy at a gain.
[Lesson 7](../lessons/07-yes-no-sum/README.md), [Lesson 9](../lessons/09-long-tail-census/README.md), [PF-14](protocol-facts.md#pf-14), [PF-4](protocol-facts.md#pf-4)

## Direct payment

A direct payment sends ETH to a block's fee recipient separately from gas
fees. Lesson 5 measures the balance change left after accounting for tips,
withdrawals and the recipient's own fees and outgoing top-level transfers.
Ordinary transfers can also contribute. Lesson 34 traces payments in
individual liquidation transactions.
[Lesson 5](../lessons/05-paying-for-position/README.md), [Lesson 34](../lessons/34-liquidations/README.md), [PF-6](protocol-facts.md#pf-6), [PF-12](protocol-facts.md#pf-12)

## Exact input and exact output

An exact-input quote asks how much a given amount will buy. An exact-output
quote asks how much it will cost to receive a given amount. Lesson 31 quotes
the cost of buying a fixed amount of WETH on one chain and the proceeds from
selling that much on another. Both answers are in USDC.
[Lesson 16](../lessons/16-v3-against-v2/README.md), [Lesson 31](../lessons/31-gaps-across-chains/README.md), [PF-59](protocol-facts.md#pf-59), [PF-187](protocol-facts.md#pf-187)

## Excursion

In lesson 2 an excursion lasts while some USDC input, measured in the
token's smallest units, earns a positive round-trip gain after swap fees and
rounding at both pools. Gas is excluded. Two reserve changes in the same
block can open and close an excursion.
[Lesson 2](../lessons/02-gap-over-time/README.md), [PF-4](protocol-facts.md#pf-4), [PF-5](protocol-facts.md#pf-5)

## Fee band

The fee band is the range of pool prices relative to each other where even a
vanishingly small round trip cannot gain after both swap fees. The edges are
break-even prices. Outside the band, price impact, rounding and gas still
affect what a trader could earn.
[Lesson 1](../lessons/01-two-pool-gap/README.md), [PF-4](protocol-facts.md#pf-4), [PF-133](protocol-facts.md#pf-133)

## Fee recipient

The fee recipient is the address named in a block to receive its priority
fees. Lesson 5 compares that address's opening and closing balances. It
accounts for fees the address paid and ETH it sent in successful top-level
transactions.
[Lesson 5](../lessons/05-paying-for-position/README.md), [PF-6](protocol-facts.md#pf-6), [PF-82](protocol-facts.md#pf-82), [PF-123](protocol-facts.md#pf-123)

## Flash loan

A flash loan makes funds available on condition that the borrower returns
them, plus any fee, within the same transaction. Lesson 26 compares lenders
on a fork. Lesson 34 checks which liquidation receipts contain a lender's
flash-loan event. Some liquidations instead use tokens sent by a swap pool
before its callback collects payment.
[Lesson 26](../lessons/26-flash-loan-providers/README.md), [Lesson 34](../lessons/34-liquidations/README.md), [PF-104](protocol-facts.md#pf-104), [PF-280](protocol-facts.md#pf-280), [PF-281](protocol-facts.md#pf-281)

## Flash swap

A flash swap lets the recipient use a pool's output before paying for it
within the same transaction. On the fork, the recipient swaps that output
in a second pool and uses the proceeds to settle with the first.
[Lesson 4](../lessons/04-flash-swap/README.md), [PF-9](protocol-facts.md#pf-9)

## Gap episode

Lesson 35 follows a gap from the reserve update that first puts prices
outside the two-pool fee band to the first update back inside or on an edge.
An episode can open even if the best rounded quote only breaks even. A swap
on just one watched pool can close it.
[Lesson 35](../lessons/35-how-fast-a-gap-closes/README.md), [PF-5](protocol-facts.md#pf-5), [PF-133](protocol-facts.md#pf-133)

## Gas

Gas measures the work a transaction uses. Lesson 1 estimates a cost by
pricing an assumed gas allowance at the pinned block's base fee. Lesson 9
uses one allowance based on a fork control trade for every pair it screens.
[Lesson 1](../lessons/01-two-pool-gap/README.md), [Lesson 9](../lessons/09-long-tail-census/README.md), [PF-6](protocol-facts.md#pf-6)

## Gross gain

Gross gain is the amount a round trip returns above its input, in the token
earned. Pool swap fees are already in the amounts exchanged. Lesson 1
calculates a quote. Lesson 30 follows actual swaps and compares WETH
surpluses with the fee for the whole Base transaction. Other transfers can
change what the trader keeps.
[Lesson 1](../lessons/01-two-pool-gap/README.md), [Lesson 30](../lessons/30-arbitrage-census-on-base/README.md), [PF-4](protocol-facts.md#pf-4), [PF-64](protocol-facts.md#pf-64)

## Health factor

Aave divides a borrower's collateral value, weighted by each asset's
liquidation threshold, by the value of their debt. A health factor below one
is one condition for liquidation. Lesson 34 looks back over consecutive
block ends below one. This can miss a crossing and recovery inside a block.
[Lesson 34](../lessons/34-liquidations/README.md), [PF-279](protocol-facts.md#pf-279)

## Hop

A hop is one swap through one pool along a route. Lesson 1 rounds the output
of each swap before using it as the next input. In lesson 11 the fork test
compares what each pool was asked to send with what arrived.
[Lesson 1](../lessons/01-two-pool-gap/README.md), [Lesson 11](../lessons/11-three-hop-cycles/README.md), [PF-4](protocol-facts.md#pf-4), [PF-7](protocol-facts.md#pf-7)

## Inventory arbitrage across chains

A trader holds funds on both chains in advance. Lesson 31 quotes a WETH
purchase with USDC on the cheaper chain and a sale of WETH already held on
the dearer chain. One leg can fill while the other fails. Repeating the
trade runs down USDC on the buy chain and WETH on the sell chain. The quotes
exclude the cost and delay of moving funds back.
[Lesson 31](../lessons/31-gaps-across-chains/README.md)

## Just-in-time liquidity

A provider adds liquidity shortly before a swap and removes it shortly
afterward, aiming to earn swap fees. Lesson 33 looks for one owner's
liquidity at one tick range to rise from zero and first return to zero in
the same block. A swap in that pool must fall between those events, with a
sender different from both the opening and closing senders. The replay
checks whether the position supplied liquidity during that swap.
[Lesson 33](../lessons/33-jit-liquidity/README.md), [PF-270](protocol-facts.md#pf-270), [PF-271](protocol-facts.md#pf-271)

## L1 data fee

Base charges an L1 data fee for publishing transaction data to Ethereum
(layer 1). This is one part of the cost of a Base transaction. Lesson 30
takes it from the receipt and adds the cost of running the transaction on
Base (layer 2) and any operator fee. Lesson 31 estimates the data charge for
a quoted trade.
[Lesson 17](../lessons/17-probes-on-base/README.md), [Lesson 30](../lessons/30-arbitrage-census-on-base/README.md), [Lesson 31](../lessons/31-gaps-across-chains/README.md), [PF-64](protocol-facts.md#pf-64), [PF-189](protocol-facts.md#pf-189)

## Liquidation

A liquidator repays eligible debt for a borrower and receives some of the
borrower's collateral in return. Lesson 34 reads Aave's liquidation event
for the debt actually repaid and the collateral awarded. One transaction can
contain several liquidations and pay gas for them together.
[Lesson 34](../lessons/34-liquidations/README.md), [PF-276](protocol-facts.md#pf-276), [PF-279](protocol-facts.md#pf-279)

## Liquidation bonus

The bonus is the extra collateral value a liquidator receives above the debt
repaid. Lesson 34 values both amounts at the oracle prices at the end of the
liquidation block and subtracts the debt value. The collateral in the event
already excludes the treasury's share. Gas, direct payments and the price
received on resale affect what the liquidator keeps.
[Lesson 34](../lessons/34-liquidations/README.md), [PF-277](protocol-facts.md#pf-277), [PF-278](protocol-facts.md#pf-278)

## Liquidity provider

A liquidity provider supplies tokens for a pool's swaps and can earn a share
of the swap fees. Lesson 6 compares the whole pool's fees with the value it
gives up trading at stale prices. Lesson 33 follows the fees of an
individual position while its liquidity is active.
[Lesson 6](../lessons/06-pool-vs-exchange/README.md), [Lesson 33](../lessons/33-jit-liquidity/README.md), [PF-4](protocol-facts.md#pf-4), [PF-126](protocol-facts.md#pf-126), [PF-272](protocol-facts.md#pf-272)

## Local fork

A local fork starts a simulation from the chain's state at a chosen block.
Lesson 3 runs both swaps there. Lesson 10 restores the starting state
between attempts so one candidate's trades cannot change another's result.
[Lesson 3](../lessons/03-atomic-arb/README.md), [Lesson 10](../lessons/10-fork-check/README.md)

## Log index

A log index is an event's position among all logs in its block, starting at
zero. For a gap that opens and closes in one block, lesson 35 subtracts the
two indices. This counts log positions, including other contracts' logs.
Across blocks it reports the difference in block numbers. Neither measure
gives the time between events in seconds.
[Lesson 2](../lessons/02-gap-over-time/README.md), [Lesson 35](../lessons/35-how-fast-a-gap-closes/README.md), [PF-134](protocol-facts.md#pf-134), [PF-179](protocol-facts.md#pf-179)

## Loss-versus-rebalancing (LVR)

LVR measures the value a pool gives up filling trades at stale prices
compared with making the same inventory changes at current market prices.
Lesson 12 prices a hypothetical trade that reaches or just crosses the
fee-band edge when the block opens outside it. It also values the pool's
actual swaps at the same exchange reference prices.
[Lesson 12](../lessons/12-lvr-by-the-book/README.md), [PF-4](protocol-facts.md#pf-4), [PF-84](protocol-facts.md#pf-84)

## Maker

A maker leaves a limit order in the book for someone else to fill. The limit
sets the most the maker will pay or the least they will accept. Lesson 32
models a bid and an ask for the minimum order size at each usable YES quote.
[Lesson 32](../lessons/32-resting-orders-on-polymarket/README.md), [PF-16](protocol-facts.md#pf-16), [PF-194](protocol-facts.md#pf-194)

## Markout

A markout uses a reference price at a chosen time to value a trade. Lesson 6
values what the pool received minus what it paid out, including fees, at the
latest Binance close available by that time. In lesson 32 the markout column
measures the midpoint move since order placement. A rise helps a buyer and a
fall helps a seller. Adding the opening half-spread gives the fill's value
at the later midpoint.
[Lesson 6](../lessons/06-pool-vs-exchange/README.md), [Lesson 32](../lessons/32-resting-orders-on-polymarket/README.md), [PF-19](protocol-facts.md#pf-19), [PF-84](protocol-facts.md#pf-84)

## Midpoint

The midpoint is halfway between the best bid and best ask. The distance from
either quote to that midpoint is the half-spread. Lesson 32 credits a
hypothetical maker fill with the opening half-spread, then uses a later
midpoint to value the purchase or sale.
[Lesson 24](../lessons/24-near-certain-prices/README.md), [Lesson 32](../lessons/32-resting-orders-on-polymarket/README.md), [PF-14](protocol-facts.md#pf-14), [PF-94](protocol-facts.md#pf-94)

## Mint, burn and collect

In Uniswap V3 a mint adds liquidity. A burn credits the principal for any
liquidity removed. A burn of zero updates the fees owed on an existing
position. A collect transfers amounts owed, which can include both principal
and fees. Lesson 33 subtracts the returned principal to find the fees it can
attribute to the position.
[Lesson 33](../lessons/33-jit-liquidity/README.md), [PF-270](protocol-facts.md#pf-270), [PF-271](protocol-facts.md#pf-271), [PF-272](protocol-facts.md#pf-272)

## Multicall3

Multicall3 groups many contract reads into one request. Lesson 1 uses it to
read both pools at the same block hash. Lesson 9 batches the same kind of
reads across the pools in its census.
[Lesson 1](../lessons/01-two-pool-gap/README.md), [Lesson 9](../lessons/09-long-tail-census/README.md), [PF-22](protocol-facts.md#pf-22)

## Negative-risk event

On Polymarket a negative-risk event groups binary markets so that exactly
one outcome wins. A NO share on one outcome can be converted into YES on
each of the others. Lesson 8 assumes zero conversion deduction when pricing
a sale. It prices a purchase only for events with a fixed outcome list and
asks for every outcome that could still win.
[Lesson 8](../lessons/08-outcome-sum/README.md), [PF-17](protocol-facts.md#pf-17), [PF-40](protocol-facts.md#pf-40)

## Order book

An order book lists the prices and quantities at which people have offered
to buy or sell. Lesson 7 compares the YES and NO views only when each has a
nonblank state hash and their last-change timestamps match.
[Lesson 7](../lessons/07-yes-no-sum/README.md), [PF-14](protocol-facts.md#pf-14)

## Pinned block

Pinning a block means choosing one chain state for the reads in a
comparison. Lesson 1 pins reads by block hash because a reorganization can
replace a block at the same height. Lesson 31 selects a block on each chain
for the same target time and reads each pool at its own block hash.
[Lesson 1](../lessons/01-two-pool-gap/README.md), [Lesson 31](../lessons/31-gaps-across-chains/README.md), [PF-200](protocol-facts.md#pf-200)

## Price impact

A swap changes the pool price as it uses the available liquidity. A larger
order can therefore get a worse average price than a tiny one. Lesson 31
quotes a fixed WETH amount on each chain to measure what the two legs would
cost and return at that size.
[Lesson 1](../lessons/01-two-pool-gap/README.md), [Lesson 31](../lessons/31-gaps-across-chains/README.md), [PF-4](protocol-facts.md#pf-4), [PF-59](protocol-facts.md#pf-59)

## Price oracle

A price oracle supplies the reference prices a protocol uses to value
assets. Lesson 34 reads Aave's oracle at the end of the liquidation block.
The price can change between execution and the block end, and a sale of the
collateral can fetch a different price.
[Lesson 34](../lessons/34-liquidations/README.md), [PF-278](protocol-facts.md#pf-278)

## Priority fee

The priority fee, or tip, is the part of an Ethereum transaction's execution
fee above the base fee that goes to the block's fee recipient. Lesson 1
assumes a zero tip for a quote. Lesson 5 compares the tip per unit of gas
with the transaction's position in the block.
[Lesson 1](../lessons/01-two-pool-gap/README.md), [Lesson 5](../lessons/05-paying-for-position/README.md), [PF-6](protocol-facts.md#pf-6)

## Probe

The probe is a small test contract that runs the buy and sell steps
separately on a local fork. It records the requested transfer and the
receiving pool's balance change so a reader can see where a prediction
breaks down. [Lesson 10](../lessons/10-fork-check/README.md), [PF-23](protocol-facts.md#pf-23)

## Queue position

An order's queue position tells how much at the same price can fill ahead of
it. Polymarket's public book shows only the total size at each price. When a
trade just touches a hypothetical order's limit, the orders ahead could have
taken the whole fill.
[Lesson 32](../lessons/32-resting-orders-on-polymarket/README.md), [PF-193](protocol-facts.md#pf-193)

## Reserves

Reserves are the amounts of each token a pool has recorded for pricing
swaps. Lesson 1 uses two V2 pools' reserves to quote a round trip. Lesson 10
compares the stored amounts with the balances the tokens themselves report.
[Lesson 1](../lessons/01-two-pool-gap/README.md), [Lesson 10](../lessons/10-fork-check/README.md), [PF-3](protocol-facts.md#pf-3)

## Revert

A revert stops a contract call and undoes the changes made by that call and
the calls it made. In lesson 3 the round trip reverts if the second swap
returns only the amount spent or less. That undoes the first swap as well.
[Lesson 3](../lessons/03-atomic-arb/README.md), [PF-123](protocol-facts.md#pf-123)

## Round trip

A round trip exchanges a starting token for another and trades back into
the starting token. The two-pool lesson compares USDC received at the end
with USDC put in at the start, before subtracting gas.
[Lesson 1](../lessons/01-two-pool-gap/README.md), [PF-4](protocol-facts.md#pf-4)

## Sandwich

In a sandwich, a trader takes a position before someone else's swap and
reverses it afterward to benefit from the price move. Lessons 21 and 30
screen receipts for this pattern in the same block so that the gain on the
closing leg is not counted as a separate arbitrage.
[Lesson 21](../lessons/21-atomic-arbitrage-census/README.md), [Lesson 30](../lessons/30-arbitrage-census-on-base/README.md)

## Spread

The spread is the difference between the best ask and best bid in the same
order book. The YES/NO lesson compares the YES spread with the amount by
which the two best asks together exceed the value of a complete set.
[Lesson 7](../lessons/07-yes-no-sum/README.md), [PF-15](protocol-facts.md#pf-15)

## Sync

`Sync` is the V2 pair event that records its updated reserves. Reading those
events in order lets the replay follow the price gap even between two
changes within the same block.
[Lesson 2](../lessons/02-gap-over-time/README.md), [PF-5](protocol-facts.md#pf-5)

## Taker

A taker trades against an order already waiting in the book. Lesson 7 prices
a purchase of YES and NO at their best asks when both have enough shares for
the modeled order and the fee rate is known. It includes the taker fee on
both purchases.
[Lesson 7](../lessons/07-yes-no-sum/README.md), [PF-16](protocol-facts.md#pf-16)

## Tick range

A tick is a numbered price level in Uniswap V3. Providers choose a lower and
an upper tick for a position. Its liquidity is active while the pool's
current tick is at or above the lower tick and below the upper one. A swap
can pass through several ranges, using different liquidity at each step.
[Lesson 16](../lessons/16-v3-against-v2/README.md), [Lesson 33](../lessons/33-jit-liquidity/README.md), [PF-56](protocol-facts.md#pf-56), [PF-58](protocol-facts.md#pf-58), [PF-270](protocol-facts.md#pf-270)

## Trade-through

Lesson 32 infers a fill only if one YES trade covers the hypothetical
order's full size at a price strictly beyond its limit. That means a taker
sale below a resting bid or a taker purchase above a resting ask. The trade
must occur, and its message must reach the recorder, while the order is
still open. The model books the fill at the maker's limit.
[Lesson 32](../lessons/32-resting-orders-on-polymarket/README.md), [PF-193](protocol-facts.md#pf-193)

## Transaction receipt

A receipt records the result of an included transaction, its gas use and the
events emitted during execution. Lesson 2 uses receipts to calculate fees
for the transactions that open and close a gap. Lesson 30 uses the swap
events in one successful receipt to follow the tokens around an atomic
arbitrage loop.
[Lesson 2](../lessons/02-gap-over-time/README.md), [Lesson 30](../lessons/30-arbitrage-census-on-base/README.md), [PF-6](protocol-facts.md#pf-6), [PF-82](protocol-facts.md#pf-82), [PF-123](protocol-facts.md#pf-123)

## Virtual pool

A virtual pool is a mathematical model that represents a route through
several constant-product pools as one swap before rounding. The cycle search
uses its best input as a starting point, tests several inputs in the
starting token's smallest units and rounds the output down at each real
pool.
[Lesson 11](../lessons/11-three-hop-cycles/README.md), [PF-4](protocol-facts.md#pf-4)

## Zero-size rate

The zero-size rate is the amount returned per unit as the input shrinks
toward zero, counting swap fees and ignoring rounding and gas. Lesson 11
also quotes trades at specific input sizes to see how much the route can
earn at its available depth. For its cross-chain marginal return, lesson 31
uses the first price with liquidity in each trade direction.
[Lesson 11](../lessons/11-three-hop-cycles/README.md), [Lesson 31](../lessons/31-gaps-across-chains/README.md), [PF-4](protocol-facts.md#pf-4), [PF-290](protocol-facts.md#pf-290)
