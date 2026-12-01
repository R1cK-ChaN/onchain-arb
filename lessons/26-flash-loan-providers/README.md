# Lesson 26: four ways to fund the same round trip

In lesson 3, the trader paid WETH to Uniswap before Uniswap sent USDC to
SushiSwap. In lesson 4, the flash-swap trader took USDC first and paid
Uniswap with WETH from SushiSwap. Those trades used different amounts.
This lesson compares both routes with loans from Aave and Balancer. All
four trials use the same starting reserves and trade size.

## Run it

From the repository root, use Python 3, Foundry 1.10.0 and a locally installed
Solidity 0.8.30.

```bash
cd lessons/26-flash-loan-providers
python3 -B measure.py
python3 -B figures.py --offline --report data/measurement.json --output data/funding-costs.svg
```

The measurement reads Ethereum block 26527187 from the free dRPC endpoint.
One Multicall3 request reads both pools' reserves, Aave's premium, the
Vault's fee collector and its rate. Forge gets its fork state through a
read-only recorder. All token transfers take place inside Forge. Run the
same command to resume after an interruption. To use a different public
archive, select it with `measure.py --provider`. Each provider has a
separate set of replies. PublicNode served the original run and later
returned HTTP 403 for the same historical state. [PF-22](../../docs/protocol-facts.md#pf-22).

## What it does

The test wraps locally supplied ETH and sells 5 WETH into the SushiSwap
WETH/USDC pool, just as in lessons 3 and 4. WETH becomes cheaper there.
Each of the four trials starts just after that sale and uses the
4.411703929376820811 WETH input from lesson 4's fork of block 26499359.
It sells WETH on Uniswap V2 and buys it back with USDC on SushiSwap.
The self-funded trader starts with the input. The other trader starts
with zero WETH and zero USDC.
[Lesson 3](../03-atomic-arb/) and [lesson 4](../04-flash-swap/).

| Funding | What arrives first | How the trade settles |
|---|---|---|
| Own WETH | The trader already holds WETH | Pay Uniswap, send its USDC output straight to SushiSwap and keep the WETH that comes back. |
| Uniswap V2 flash swap | Uniswap sends the first leg's USDC to the trader | During the callback, swap the USDC at SushiSwap and send the WETH input to Uniswap. |
| Aave V3 Core | Aave lends WETH | Make both swaps, approve the Pool, then let it collect WETH plus its premium. |
| Balancer V2 Vault | The Vault lends WETH | Make both swaps and transfer WETH plus the fee to the Vault before the callback returns. |

Each trial checks both pools' final reserves against the same two integer
quotes. It measures profit from the trader's WETH balance and checks how
much WETH the lenders and fee collector actually kept. See the
[four routes](src/FundingComparison.sol) and [fork tests](test/FundingComparison.t.sol).
Pool addresses, fees and callback rules are in [PF-4](../../docs/protocol-facts.md#pf-4),
[PF-9](../../docs/protocol-facts.md#pf-9) and
[PF-103 through PF-105](../../docs/protocol-facts.md#pf-103).

## Observed on a fork of block 26527187

At this block (2026-11-30 09:26:47 UTC), the simulated 5 WETH sale paid
7,667.011989 USDC. In each trial, Uniswap then sent 7,270.682712 USDC and
SushiSwap returned 4.732389126040677427 WETH. Aave's Pool reported a
5 basis point premium. The Vault's fee collector reported zero.

| Funding | Extra lender fee (WETH) | Profit after fee, before gas (WETH) | Gas used |
|---|---:|---:|---:|
| Own WETH | 0 | 0.320685196663856616 | 135,849 |
| Uniswap V2 flash swap | 0 | 0.320685196663856616 | 162,544 |
| Aave V3 Core | 0.002205851964688411 | 0.318479344699168205 | 266,341 |
| Balancer V2 Vault | 0 | 0.320685196663856616 | 192,151 |

![On the fork of block 26527187, using the trader's own WETH took the least gas (135,849). Aave V3 Core took the most (266,341) and was the only route with an extra lender fee.](figures/funding-costs.svg)

Both swap fees are already in the outputs. Uniswap is also the lender in
the flash-swap row. It receives exactly the same WETH for the same USDC as
in the self-funded row. The first swap's 0.3% fee amounts to about
0.01323511 WETH on this input, in every row. Aave's extra fee is visible
as an increase in the WETH held by its reserve's aToken. [PF-103](../../docs/protocol-facts.md#pf-103)
and [PF-104](../../docs/protocol-facts.md#pf-104).

Gas is for one isolated `run` transaction in Foundry 1.10.0. The number
includes intrinsic gas and calldata, with transaction refunds applied.
Deployment, wrapping WETH, the made-up sale and the test assertions are
outside that measurement. [Foundry gas snapshots](https://getfoundry.sh/reference/cheatcodes/gas-snapshots/).

## Reading the result

Each lender can advance funds without collateral because a failed
repayment check rolls back its swap or loan and the trades made inside
that call. The three unpaid trials at block 26527187 show where each
lender checked repayment.

- **Uniswap** sent USDC to the trader before calling it back. In the
  callback, the trader sent that USDC to SushiSwap, made the second swap
  and returned without paying WETH. The original Uniswap swap then
  reverted with `UniswapV2: INSUFFICIENT_INPUT_AMOUNT`. If input arrives,
  the pair also checks the fee-adjusted product of its balances.
  [PF-7](../../docs/protocol-facts.md#pf-7) and [PF-9](../../docs/protocol-facts.md#pf-9).
- **Aave** lent WETH. The trader made both swaps in the callback and had
  enough WETH to repay, but returned without approving the Pool. The Pool
  called `transferFrom` for principal plus premium. WETH9 reverted with
  empty data. The test contract caught the failed borrower call and
  continued to check the reserves and balances. [PF-104](../../docs/protocol-facts.md#pf-104).
- **Balancer** lent WETH. The trader made both swaps in the callback and
  returned without repaying the Vault. The Vault compared its WETH balance
  with the one recorded before the loan. The missing principal triggered
  `BAL#515`. A successful repayment must also cover the fee.
  [PF-105](../../docs/protocol-facts.md#pf-105).

After each revert, both pools had their post-sale reserves, the lenders
had their pre-loan WETH balances and the borrower held neither token.
The earlier 5 WETH sale remained in place.

Two tests set the Vault fee getter to 1 basis point on the same fork.
In the 5 WETH sale experiment, the Vault rounded the loan fee up to
441,170,392,937,683 wei of WETH. The collector received that amount and
the Vault ended with its starting WETH balance. On a loan of 1 wei of
WETH, the fee rounded up to 1 wei. The recipient returned the principal
alone and the Vault reverted with `BAL#602`. The table uses the block's
observed rate of zero.

A small gap pays only if the gain after both swap fees covers the lender
fee **and** gas. A fork test at block 26527187 kept the same input and
cut the made-up sale to 2.5 WETH. The two swap quotes gave a gain of
0.001884119428790362 WETH. Aave's premium exceeded that by
0.000321732535898049 WETH before gas. The trader reverted with
`no WETH profit` before calling the second swap. From the same post-sale
reserves, the zero-fee Balancer route paid back the Vault and kept the
quoted gain. For example, at an assumed 1 gwei per gas, the 192,151 gas
measured above would cost 0.000192151 ETH. At that price and gas use,
the smaller gap still covers Balancer. [PF-6](../../docs/protocol-facts.md#pf-6).

## What this lesson cannot tell

The sale is invented. This block does not establish how often a gap occurs
or what it costs to win its position. The comparison holds the input fixed
and does not optimize it for each lender. Gas was measured for the
5 WETH comparison only.

## Offline checks

On 2026-12-01 UTC we repeated the measurement from an empty cache at block
26527187, hash `0x2409bfa3982787f9a2a103f145214740aaab8a32c6868d59f77b33d3a07865ba`.
dRPC answered 108 requests successfully and returned HTTP 429 on 27 attempts.
After backoff and a restart, all 11 Forge tests passed. The four gas readings,
fees and profits, both swap outputs, the smaller sale, the rounded fees and
the reverts matched the published results. The hypothetical gas cost and the
figure also matched. Only dRPC supplied the historical state.

`data/fork-rpc.sqlite3` holds the compressed raw response bodies for all
135 attempts, with the host, method, parameters, UTC time, attempt number,
HTTP status and any Retry-After value. `data/forge-26527187.json.gz` holds
the original Forge JSON with logs, gas snapshots and call traces.
`data/run-26527187.json` identifies the inputs and Forge output by digest.
The tests sent no RPC transactions. The traces record the calls and each of
the four routes has an isolated gas snapshot. The supplied cache location
had no evidence directory from the original run.

From the lesson directory, replay the measurement with the same Foundry and
Solidity versions installed. The replay reads the saved header, accounts
and storage, runs the same Solidity tests, and recomputes both swaps using
the reserves from Multicall3. It needs no network connection or local node.

```bash
python3 -B measure.py --offline > data/replay.json
cmp data/measurement.json data/replay.json
python3 -B figures.py --offline --report data/replay.json --output data/replay.svg
cmp data/funding-costs.svg data/replay.svg
cmp figures/funding-costs.svg data/replay.svg
```

With networking disabled, the replay produced a byte-identical report and
SVG. From the repository root, `sh lessons/26-flash-loan-providers/data/replay.sh`
repeats both comparisons with the online files. From the lesson directory,
the following checks also work with an empty `data/` directory.

```bash
python3 -B -m unittest discover -v
~/.foundry/bin/forge fmt --check
~/.foundry/bin/forge test --offline --match-contract FundingMathTest -vv
```
