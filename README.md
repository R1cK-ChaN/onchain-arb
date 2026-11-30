# onchain-arb

A learning project about arbitrage on public blockchains, worked through one
small lesson at a time. Everything here reads live chain state, reads a
public order book, or simulates on a local fork. Nothing sends a transaction
to a live network. See [AGENTS.md](AGENTS.md) for the rules.

## Lessons

| # | Lesson | Needs | Status |
|---|--------|-------|--------|
| 1 | [Price gap between two pools](lessons/01-two-pool-gap/) | Python 3 | ready |
| 2 | [The gap over time, and who closes it](lessons/02-gap-over-time/) | Python 3 | ready |
| 3 | [An atomic round trip on a local fork](lessons/03-atomic-arb/) | Foundry | ready |
| 4 | [The same trade with nothing in hand (flash swap)](lessons/04-flash-swap/) | Foundry | ready |
| 5 | [Paying for a place in the block](lessons/05-paying-for-position/) | Python 3 | ready |
| 6 | [The pool against the exchange (LVR)](lessons/06-pool-vs-exchange/) | Python 3 | ready |
| 7 | [Does YES + NO ever cost less than 1 on Polymarket?](lessons/07-yes-no-sum/) | Python 3 | ready |
| 8 | [Do the prices of exclusive outcomes sum to 1?](lessons/08-outcome-sum/) | Python 3 | ready |
| 9 | [A census of the long tail](lessons/09-long-tail-census/) | Python 3 | ready |
| 10 | [Executing the long-tail round trips](lessons/10-fork-check/) | Python 3, Foundry | ready |
| 11 | [Cycles of three pools, sized and ranked](lessons/11-three-hop-cycles/) | Python 3, Foundry | ready |
| 12 | [LVR by the book](lessons/12-lvr-by-the-book/) | Python 3 | ready |
| 13 | [Converting NO shares on a Polygon fork](lessons/13-negrisk-convert-on-fork/) | Python 3, Foundry | ready |
| 14 | [Why tokens refuse](lessons/14-why-tokens-refuse/) | Python 3, Foundry | ready |
| 15 | [Routing by prices](lessons/15-routing-by-prices/) | Python 3 | ready |
| 16 | [A Uniswap V3 pool against V2](lessons/16-v3-against-v2/) | Python 3, Foundry | ready |
| 17 | [Silent calls and arbitrage fills on Base](lessons/17-probes-on-base/) | Python 3 | ready |
| 18 | [Do outcome prices sit at the edge of their fee band?](lessons/18-fee-band-by-category/) | Python 3 | ready |
| 19 | [Direct payments over time](lessons/19-direct-payments-over-time/) | Python 3 | ready |
| 20 | [When the YES and NO books disagree](lessons/20-mirror-exceptions/) | Python 3 | ready |
| 21 | [A census of executed atomic arbitrage](lessons/21-atomic-arbitrage-census/) | Python 3 | ready |
| 22 | [CEX-DEX arbitrage footprints](lessons/22-cex-dex-footprints/) | Python 3 | ready |
| 23 | [Who won Arbitrum's express lane?](lessons/23-timeboost-rounds/) | Python 3 | ready |
| 24 | [Buying a near-certain Polymarket outcome](lessons/24-near-certain-prices/) | Python 3 | ready |
| 25 | [The same event on two venues](lessons/25-same-event-two-venues/) | Python 3 | ready |
| 26 | [Four ways to fund the same round trip](lessons/26-flash-loan-providers/) | Foundry | ready |
| 27 | [Paying the builder from profit](lessons/27-paying-the-builder-from-profit/) | Python 3, Foundry | ready |
| 28 | [The gas of a round trip](lessons/28-gas-of-a-round-trip/) | Python 3, Foundry | ready |
| 29 | [Curve StableSwap against Uniswap V2](lessons/29-stableswap-against-v2/) | Python 3, Foundry | ready |

Protocol facts the lessons rely on are in
[docs/protocol-facts.md](docs/protocol-facts.md).

## Running a lesson

Run from this directory:

```bash
python3 lessons/01-two-pool-gap/gap.py
```

```bash
python3 lessons/02-gap-over-time/replay.py
```

```bash
~/.foundry/bin/forge test --root lessons/03-atomic-arb -vv
```

```bash
~/.foundry/bin/forge test --root lessons/04-flash-swap -vv
```

```bash
python3 lessons/05-paying-for-position/payments.py
```

```bash
python3 lessons/06-pool-vs-exchange/markout.py
```

```bash
python3 lessons/09-long-tail-census/census.py
```

```bash
python3 lessons/09-long-tail-census/census.py --save lessons/10-fork-check/data/candidates.json
```

```bash
~/.foundry/bin/forge test --root lessons/10-fork-check -vv
```

```bash
python3 lessons/11-three-hop-cycles/cycles.py --save lessons/11-three-hop-cycles/data/candidates.json
```

```bash
~/.foundry/bin/forge test --root lessons/11-three-hop-cycles -vv
```

All use a free public Ethereum RPC endpoint. Set `RPC_URL` to use another.

```bash
python3 lessons/07-yes-no-sum/yes_no.py
```

```bash
python3 lessons/08-outcome-sum/outcome_sum.py
```

Lessons 7 and 8 read Polymarket's public market lists and order books, which
need no account. They place no order.

## License

[MIT](LICENSE). This is a learning project. Nothing in it is financial
advice, and nothing in it sends a transaction to a live network.
