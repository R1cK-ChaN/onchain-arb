# Glossary

## Arbitrage

Arbitrage uses a difference in prices to buy an asset more cheaply than it
can be sold elsewhere. The two-pool lesson asks whether the difference is
large enough to pay for both swaps and the gas they use.
[Lesson 1](../lessons/01-two-pool-gap/README.md)

## Atomicity

A trade is atomic when all its steps take effect together or all of them are
undone. The fork test checks the trader's balance and both pools' reserves
after a losing round trip reverts. [Lesson 3](../lessons/03-atomic-arb/README.md)

## Base fee

The base fee is the amount of ETH per unit of gas that the network charges
for including a transaction in a particular block. The payments lesson
separates the ETH burned at that rate from the ETH the fee recipient
receives. [Lesson 5](../lessons/05-paying-for-position/README.md), [PF-6](protocol-facts.md#pf-6)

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
block. In the payment lesson, a transaction's position gives a clue to the
builder's ordering choices even when its priority fee is zero.
[Lesson 5](../lessons/05-paying-for-position/README.md), [PF-11](protocol-facts.md#pf-11)

## Complete set

A complete set holds a share for every possible outcome. In a binary market
the lesson prices a YES share and a NO share together, then compares their
total cost with the collateral the pair can be merged into.
[Lesson 7](../lessons/07-yes-no-sum/README.md), [PF-13](protocol-facts.md#pf-13)

## Cycle

A cycle is a swap route that ends in the token it started with. The search
compares routes such as WETH to USDC to DAI and back to WETH at the same
block. [Lesson 11](../lessons/11-three-hop-cycles/README.md)

## Depth

Depth describes how much can be traded before the price moves by a given
amount. In the pool census, a shallow pool can show a wide price gap while
offering very little to buy at a gain.
[Lesson 9](../lessons/09-long-tail-census/README.md), [PF-4](protocol-facts.md#pf-4)

## Direct payment

A direct payment is ETH transferred to the block's fee recipient during
transaction execution, separately from gas fees. The lesson estimates these
transfers for a whole block from the recipient's balance change and cannot
attribute them to individual transactions.
[Lesson 5](../lessons/05-paying-for-position/README.md), [PF-6](protocol-facts.md#pf-6), [PF-12](protocol-facts.md#pf-12)

## Excursion

An excursion starts when a change in reserves makes a round trip profitable
before gas. It ends at the first change that makes the trip break even or
lose money, which may happen within the same block.
[Lesson 2](../lessons/02-gap-over-time/README.md), [PF-5](protocol-facts.md#pf-5)

## Fee band

The fee band is the range of price gaps too small to cover the swap fees on
a round trip. Outside that band, pool depth and gas still determine how much
a trade of a given size could earn.
[Lesson 1](../lessons/01-two-pool-gap/README.md), [PF-4](protocol-facts.md#pf-4)

## Fee recipient

The fee recipient is the address named in a block to receive its priority
fees. The payment lesson tracks that address across a block and accounts for
ETH it sends out as well as ETH it receives.
[Lesson 5](../lessons/05-paying-for-position/README.md), [PF-6](protocol-facts.md#pf-6)

## Flash swap

A flash swap lets the recipient use a pool's output before paying for it
within the same transaction. On the fork, the recipient swaps that output
in a second pool and uses the proceeds to settle with the first.
[Lesson 4](../lessons/04-flash-swap/README.md), [PF-9](protocol-facts.md#pf-9)

## Gas

Gas measures the work a transaction uses. The census prices the gas measured
for a round trip at the sampled block's base fee and subtracts that cost
from the predicted gain.
[Lesson 9](../lessons/09-long-tail-census/README.md), [PF-6](protocol-facts.md#pf-6)

## Hop

A hop is one swap through one pool along a route. Walking a cycle one hop
at a time lets the fork test compare what each pool was asked to send with
what arrived. [Lesson 11](../lessons/11-three-hop-cycles/README.md), [PF-7](protocol-facts.md#pf-7)

## Liquidity provider

A liquidity provider supplies the tokens that a pool uses to fill swaps
and shares in the pool's fees. The markout lesson asks how the value of
those fees compares with the cost of filling trades at stale prices.
[Lesson 6](../lessons/06-pool-vs-exchange/README.md), [PF-4](protocol-facts.md#pf-4)

## Local fork

A local fork starts a simulation from the chain's state at a chosen block.
The fork check replays each candidate from the same starting state and
discards the changes after each attempt.
[Lesson 10](../lessons/10-fork-check/README.md)

## Loss-versus-rebalancing (LVR)

LVR is the value a pool gives up by trading at stale prices compared with
making the same inventory changes at current market prices. The lesson
estimates the difference using an exchange price and shows swap fees
separately so readers can compare the two amounts.
[Lesson 6](../lessons/06-pool-vs-exchange/README.md), [PF-19](protocol-facts.md#pf-19)

## Maker

A maker places an order that waits in the book for someone else to match
it. A maker offering shares across several outcomes may get a fill on just
some of them.
[Lesson 8](../lessons/08-outcome-sum/README.md), [PF-16](protocol-facts.md#pf-16)

## Markout

A markout values what a trade received and gave up at a reference price
from a specified time. The lesson takes the pool's side, so a negative
markout means the pool gave up more value than it received at that price.
[Lesson 6](../lessons/06-pool-vs-exchange/README.md), [PF-19](protocol-facts.md#pf-19)

## Multicall3

Multicall3 lets a reader group many contract reads into one request. The
census uses it to read pools in batches at one block.
[Lesson 9](../lessons/09-long-tail-census/README.md), [PF-22](protocol-facts.md#pf-22)

## Negative-risk event

A negative-risk event on Polymarket groups binary markets so that exactly
one outcome wins. Holding NO on one outcome lets a trader convert that share
into YES on each of the others. The lesson adds the YES asks only when the
shares included cover every outcome that can still win.
[Lesson 8](../lessons/08-outcome-sum/README.md), [PF-17](protocol-facts.md#pf-17)

## Order book

An order book lists the prices and quantities at which people have offered
to buy or sell. The YES/NO lesson compares the two views of a binary
market's book only when their last-change timestamps match.
[Lesson 7](../lessons/07-yes-no-sum/README.md), [PF-14](protocol-facts.md#pf-14)

## Pinned block

A pinned block is the block number chosen for every state read in a
comparison. Using it for both the census and its fork check lets readers
compare predictions and execution against the same reserves.
[Lesson 10](../lessons/10-fork-check/README.md)

## Priority fee

The priority fee is the part of a transaction's gas payment above the
block's base fee that goes to the fee recipient. The payment lesson
compares this fee per unit of gas with the transaction's position in the
block. [Lesson 5](../lessons/05-paying-for-position/README.md), [PF-6](protocol-facts.md#pf-6)

## Probe

The probe is a small test contract that runs the buy and sell steps
separately on a local fork. It records the requested transfer and the
receiving pool's balance change so a reader can see where a prediction
breaks down. [Lesson 10](../lessons/10-fork-check/README.md), [PF-23](protocol-facts.md#pf-23)

## Reserves

Reserves are the amounts of each token a pool has recorded for pricing
swaps. The fork check compares those stored amounts with the balances the
tokens themselves report.
[Lesson 10](../lessons/10-fork-check/README.md), [PF-3](protocol-facts.md#pf-3)

## Revert

A revert stops a contract call and undoes the changes made by that call and
the calls it made. In the atomic round trip, a loss detected after the
second swap undoes the first swap as well.
[Lesson 3](../lessons/03-atomic-arb/README.md)

## Round trip

A round trip exchanges a starting token for another and trades back into
the starting token. The two-pool lesson compares USDC received at the end
with USDC put in at the start, before subtracting gas.
[Lesson 1](../lessons/01-two-pool-gap/README.md), [PF-4](protocol-facts.md#pf-4)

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

A taker trades against an order already waiting in the book. The YES/NO
lesson prices a taker buying each side at the best ask and includes the
taker fee on both purchases.
[Lesson 7](../lessons/07-yes-no-sum/README.md), [PF-16](protocol-facts.md#pf-16)

## Virtual pool

A virtual pool is a mathematical model that represents a route through
several constant-product pools as one swap before rounding. The cycle search
uses it to choose an input size, then calculates the output with integer
rounding at each real pool. [Lesson 11](../lessons/11-three-hop-cycles/README.md), [PF-4](protocol-facts.md#pf-4)

## Zero-size rate

The zero-size rate is the return per unit as the input shrinks toward zero,
counting swap fees and ignoring rounding and gas. A high rate can occur in
a nearly empty pool, which is why the lesson also ranks cycles by the gain
at their chosen input size.
[Lesson 11](../lessons/11-three-hop-cycles/README.md), [PF-4](protocol-facts.md#pf-4)
