# Lesson 14: why tokens refuse

Lesson 10 found no gain at the input chosen by the swap formula for any of
its 28 candidates. At the same block, four returned more WETH at a smaller
input. The token, the recipient and the amount all mattered.

## Run it

Run from the repository root with Python 3 and Foundry. These commands
reproduce the sample below. If you already have the candidates file from
lesson 9, pass its path to `prepare.py` and skip the census.

```bash
lesson=lessons/14-why-tokens-refuse
RPC_URL=https://eth.drpc.org python3 lessons/09-long-tail-census/census.py \
  --block 26499575 --top 0 --save "$lesson/data/candidates.json"
python3 "$lesson/prepare.py" "$lesson/data/candidates.json"
~/.foundry/bin/forge test --root "$lesson" -j 1 -vv > "$lesson/data/fork.log"
python3 "$lesson/report.py"
```

The census and the factory lookups use Multicall3 (PF-22). `prepare.py`
reuses lesson 9's batch reader and its retry delay. It caches the two pool
addresses for each token in `data/sample.json`. Forge fetches the storage
it needs for the pinned fork through the free `archive` endpoint in
`foundry.toml`. The tests run serially with a rate limit and retry backoff.
Forge caches fork storage by block. The candidates, sample and raw
measurements stay in the ignored `data/` directory. Once the log exists,
`report.py` needs no endpoint.

On November 30, 2026, PublicNode returned HTTP 403 for state at block
26499575. The free dRPC endpoint served that block, including the full
census. All swaps below took place inside `forge test`.

## What it does

1. **Check the starting state.** Fork the block named in the candidates
   file. Check the tokens of both pairs and reproduce every saved gain at
   its saved input (PF-2, PF-3, PF-4). In a separate test, open a gap on
   USDC with a local swap. Both routes must then return the predicted WETH
   to the last wei.
2. **Read both inventories.** Compare each pool's reported token balance
   with its stored token reserve. Read again after advancing only the local
   block number by one and the clock by 12 seconds. Run no transfers in
   between. Restore the snapshot. An unreadable balance stays unknown.
3. **Ask each pool to pay an ordinary address.** Wrap locally supplied ETH
   (PF-8). For an exact token output, pay the smallest integer WETH input
   that covers it under PF-4, then call the pair's swap (PF-7). Count a
   payout only when the swap succeeds and the buyer's balance increases.
   Record a successful swap with zero credit separately.
4. **Search for a payout boundary.** The ceiling is the token output quoted
   for the largest WETH payment that still leaves the pool's WETH balance
   within the reserve field (PF-23). Try the census quote and the ceiling.
   When larger requests fail, divide by 16 down to one raw token unit or a
   success. Bisect between the largest success and the next tested failure
   until they are one unit apart. Every trial starts with the same wallet
   and pool state. The ceiling is a local stress test and can require a
   large amount of made-up ETH.
5. **Follow the tokens.** Measure pool-to-buyer receipts on both venues.
   Use the census quote where it paid, or the first paying size found on
   the descending search. Fund the buyer from the cheaper venue when
   possible. From that same post-buy snapshot, separately try a transfer
   to a second ordinary address and a sale into each pool. Start with the
   full balance increase. If that fails, divide the amount by 16 down to
   one unit. Keep the first sale that returns WETH, or a measured transfer
   when the sale fails. Watch the pool on the other side of the funding
   buy, both during the buy and during the transfer to the second address.
6. **Try the round trips.** The cheap pool sends either directly to the
   dear pool or to the buyer, who passes on its receipt up to the amount
   requested. The sale quotes WETH against the smaller of the amount sent,
   the new credit, and the balance above the current token reserve. This
   excludes old surplus and caps the credit at the amount sent. A balance
   change during the transfer can still affect the receipt. The probe
   measures the WETH returned and restores the fork after each trial.

The input grid starts at one wei and doubles. It includes the census input,
the last wei below the dear pool's starting WETH reserve, and affordable
inputs at the cheap pool's observed payout boundary and just across it.
The test uses ordinary addresses as the caller and origin of the swaps and
transfers. It obtains every candidate token through a paid swap.
The protocol entries give the contract sources and the dates checked.
[Protocol facts](../../docs/protocol-facts.md)

## Observed at block 26499575

The 28 rows follow the saved census order. C is the cheaper pool. D is the other pool.
All token amounts are in each token's smallest unit. All WETH amounts are in wei.

- Both pools paid the buyer for 11 tokens. Only C paid for 1, only D for 2, and neither for 14.
- 20 pools paid at the search ceiling. 5 paid at a smaller boundary and failed one unit above it. 31 never credited the buyer at any tested size.
- For 27 of 28 tokens all pool balances were readable. 0 tokens showed a reserve mismatch and 0 showed a balance change in the empty local step.
- Of 14 funded wallets, 10 sold to C, 8 sold to D, and 11 delivered tokens to the peer.
- At the original input, 0 tokens gained. Across 3,210 route and input combinations, 216 gained, 4 broke even, and 431 completed at a loss. 4 tokens had a gain before gas. 1 cleared the census gas allowance of 26203628124940 wei at this block.
- In the USDC control, both routes returned 11548501876064715 wei from 10000000000000000 wei.

![At block 26499575, neither pool paid the buyer at any tested size for 14 of 28 tokens. No token gained WETH at the census input. At smaller inputs, 4 gained before gas and 1 cleared the census gas allowance.](figures/payouts-and-gains.svg)

### Where the tokens arrived

Each column counts tokens. A failed call returned no accepted transfer. An unfunded wallet had no tokens to send. A zero means a successful call left the recipient's balance unchanged.

| Direction | Full | Short | Extra | Zero | Fell | Failed | Unreadable | Unfunded |
|---|---|---|---|---|---|---|---|---|
| C → buyer | 5 | 7 | 0 | 1 | 0 | 15 | 0 | 0 |
| D → buyer | 7 | 6 | 0 | 1 | 0 | 14 | 0 | 0 |
| Buyer → C | 3 | 6 | 1 | 0 | 0 | 4 | 0 | 14 |
| Buyer → D | 4 | 4 | 1 | 0 | 0 | 5 | 0 | 14 |
| Buyer → peer | 5 | 6 | 0 | 0 | 0 | 3 | 0 | 14 |

### Pool inventory and largest payout

Gaps are balance minus reserve before any trade. Idle changes are from the empty local step. Both columns give C / D. `top` reached the search ceiling. A failure beside a positive amount is the result at one more raw unit. For `none`, the label is the result at one unit. A dash marks an unreadable balance.

| # | Token | C | Reserve gap C / D | Idle C / D | Largest C | Largest D |
|---|---|---|---|---|---|---|
| 1 | `0x9ea3b5b4ec044b70375236a281986106457b20ef` | Uni | 0 / 0 | 0 / 0 | none (pair-transfer) | 5404670600866258487081578 (top) |
| 2 | `0xdada00a9c23390112d08a1377cc59f7d03d9df55` | Uni | 0 / 0 | 0 / 0 | 4866210761026789081794597251968349 (top) | 5192274319421088878587501448432099 (top) |
| 3 | `0x368335dff7107a8de1c7e8ca8fd7490c56b187d1` | Uni | 0 / 0 | 0 / 0 | none (pair-transfer) | none (pair-transfer) |
| 4 | `0x5a970c3b3d601494bc6f98d2a3ad94b393174ff4` | Uni | 0 / 0 | 0 / 0 | none (pair-transfer) | none (pair-transfer) |
| 5 | `0x2123fc8d0d36fbb1bd75b30417689d157fe06017` | Uni | 0 / 0 | 0 / 0 | none (pair-transfer) | none (pair-transfer) |
| 6 | `0x62cf65a6c6a4568820489facaf659ba6b878d902` | Uni | 0 / 0 | 0 / 0 | none (pair-transfer) | none (pair-transfer) |
| 7 | `0x1300f2855a1f4a6a45eccb3d01a69d722ffb4d89` | Uni | 0 / 0 | 0 / 0 | 420000000000000 (pair-transfer) | 419726597555322 (top) |
| 8 | `0x824a50df33ac1b41afc52f4194e2e8356c17c3ac` | Sushi | 0 / 0 | 0 / 0 | none (pair-transfer) | none (pair-transfer) |
| 9 | `0xcccb6460bc41a6db9c830b8318f3557baff0dfd1` | Uni | 0 / 0 | 0 / 0 | 27313349693923079605967 (top) | 19459701913693061724575 (top) |
| 10 | `0xd63c80d2bf14706a1e8555ca6a9496d167dd5841` | Uni | 0 / 0 | 0 / 0 | none (pair-transfer) | none (pair-transfer) |
| 11 | `0xbc4b615c6c1bd10bc4e93a55eee7688a7c42e5cb` | Uni | 0 / 0 | 0 / 0 | 3902866971074920852880 (top) | 28376099916815292 (top) |
| 12 | `0xb1f4b66104353ec63d8d59d3da42c0b4fb06e7f3` | Uni | — / — | — / — | none (swap-revert) | none (pair-transfer) |
| 13 | `0xb4d930279552397bba2ee473229f89ec245bc365` | Uni | 0 / 0 | 0 / 0 | none (pair-transfer) | none (pair-transfer) |
| 14 | `0xb5585afebbb9d955da797845b3e0c41b3ff047ce` | Sushi | 0 / 0 | 0 / 0 | 3873131820695681368638295691 (top) | 27664227325238234366435767 (top) |
| 15 | `0x1aceb72687b62d7fc8589e56a7db055119d2ae6c` | Sushi | 0 / 0 | 0 / 0 | none (pair-transfer) | none (pair-transfer) |
| 16 | `0xc7924bf912ebc9b92e3627aed01f816629c7e400` | Sushi | 0 / 0 | 0 / 0 | none (zero-credit) | none (zero-credit) |
| 17 | `0xab1c02c7d5ebfddbb8824ccd193e7df59b34a841` | Uni | 0 / 0 | 0 / 0 | none (pair-transfer) | 1687236361899531338 (top) |
| 18 | `0x8689d850cdf3b74a1f6a5eb60302c785b71c2fc7` | Uni | 0 / 0 | 0 / 0 | 10515311396180958979063860543408 (top) | 25000000000000000000000000000000 (pair-transfer) |
| 19 | `0xa4eed63db85311e22df4473f87ccfc3dadcfa3e3` | Uni | 0 / 0 | 0 / 0 | none (pair-transfer) | none (pair-transfer) |
| 20 | `0x5c8de9de80ded341ba03f81927ced88f17179119` | Uni | 0 / 0 | 0 / 0 | 20000000000000000000000000000 (pair-transfer) | 20000000000000000000000000000 (pair-transfer) |
| 21 | `0x8b937af714ac7e2129bd33d93641f52b665ca352` | Sushi | 0 / 0 | 0 / 0 | 761630431198863494188393 (top) | 24438038905466708617378809861 (top) |
| 22 | `0x9010a15184da16e3a7c5b4aa50094dfe3bb36989` | Sushi | 0 / 0 | 0 / 0 | 22392399555610109964834839538 (top) | 266973593911183035973750039822 (top) |
| 23 | `0xa74a05b17d72e9b0781d973e7963dfaacd266b94` | Sushi | 0 / 0 | 0 / 0 | 107560728070184418 (top) | 11655965839413400651 (top) |
| 24 | `0xe253a8c7ace13be372f3934addec95faf61aa5ef` | Sushi | 0 / 0 | 0 / 0 | 185389200759764989312 (top) | 10330391 (top) |
| 25 | `0xc12d1c73ee7dc3615ba4e37e4abfdbddfa38907e` | Sushi | 0 / 0 | 0 / 0 | none (pair-transfer) | none (pair-transfer) |
| 26 | `0x3d113440db67caf7819d85de16ae4ead7aa9cae8` | Uni | 0 / 0 | 0 / 0 | 750000000000000000000000 (pair-transfer) | none (pair-transfer) |
| 27 | `0x1321f1f1aa541a56c31682c57b80ecfccd9bb288` | Sushi | 0 / 0 | 0 / 0 | none (pair-transfer) | none (pair-transfer) |
| 28 | `0x8762db106b2c2a0bccb3a80d1ed41273552616e8` | Sushi | 0 / 0 | 0 / 0 | none (pair-transfer) | none (pair-transfer) |

### Receipts and sales

Percentages are the change in the recipient's balance divided by the amount requested, rounded down to two decimal places. The two sell columns give the transfer share and sale outcome. An `@` marks the smaller raw amount used when the full wallet failed. The watch column shows the change at the untouched pool during the funding buy and during the measured transfer to the peer. A dash marks a missing measurement. Tokens absent here had no accepted payout to measure.

| # | C → buyer | D → buyer | Funding pool | Buyer → C / sell | Buyer → D / sell | Buyer → peer | Untouched pool, buy / peer |
|---|---|---|---|---|---|---|---|
| 1 | — | 10% | D | token-refused / token-refused | 100% / ok | 10% | 0 / 0 |
| 2 | 100% | 100% | C | 100% / ok | 100% / ok @ 4373417013259619010875789479 | 100% | 0 / 0 |
| 7 | 99% | 100% | C | 124.99% / ok | 100% / ok @ 47486563411 | 100% | 0 / 0 |
| 9 | 8.99% | 8.99% | C | 8.99% / ok | 8.99% / ok | 8.99% | 0 / 0 |
| 11 | 0.99% | 0.99% | C | 0.99% / ok | 0.99% / ok | 0.99% | 0 / 0 |
| 14 | 100% | 100% | C | 100% / ok | 100% / dust @ 38461595414 | 100% | 0 / 0 |
| 16 | 0% | 0% | — | — | — | — | — |
| 17 | — | 100% | D | token-refused / token-refused | token-refused / token-refused | token-refused | 0 / — |
| 18 | 78% | 78% | C | 78% / ok | 78.09% / ok | 78% | +706171556654103270060359087 / +550937724540811744684522860 |
| 20 | 100% | 100% | C | token-refused / token-refused | token-refused / token-refused | token-refused | 0 / — |
| 21 | 100% | 100% | C | token-refused / token-refused | token-refused / token-refused | token-refused | 0 / — |
| 22 | 100% | 100% | C | 100% / ok | token-refused / token-refused | 100% | 0 / 0 |
| 23 | 95% | 95% | C | 95% / ok | 1287097022.93% / ok | 95% | 0 / 0 |
| 24 | 90% | 90% | C | 90% / ok | 90% / ok | 90% | +20598800084418245958 / 0 |
| 26 | 95% | — | C | 95% / ok | token-refused / token-refused | 100% | 0 / 0 |

### Round trips by input size

Each count gives completed / tried. Best is the largest signed WETH change before gas, followed by its input. A dash means the route never returned WETH.

| # | Direct | Best wei @ input | Via buyer | Best wei @ input |
|---|---|---|---|---|
| 1 | 0/73 | — | 0/73 | — |
| 2 | 30/60 | +571495292816 @ 536870912 | 30/60 | +571495292816 @ 536870912 |
| 3 | 0/57 | — | 0/57 | — |
| 4 | 0/56 | — | 0/56 | — |
| 5 | 0/60 | — | 0/60 | — |
| 6 | 0/58 | — | 0/58 | — |
| 7 | 38/60 | +10441896013899 @ 8796093022208 | 38/60 | +10441896013899 @ 8796093022208 |
| 8 | 0/59 | — | 0/59 | — |
| 9 | 54/54 | +985423253238 @ 17592186044416 | 50/54 | -15 @ 16 |
| 10 | 0/56 | — | 0/56 | — |
| 11 | 51/52 | -1 @ 2 | 44/52 | -255 @ 256 |
| 12 | 0/58 | — | 0/58 | — |
| 13 | 0/58 | — | 0/58 | — |
| 14 | 0/52 | — | 0/52 | — |
| 15 | 0/59 | — | 0/59 | — |
| 16 | 0/53 | — | 0/53 | — |
| 17 | 0/51 | — | 0/51 | — |
| 18 | 58/59 | -1 @ 2 | 58/59 | -1 @ 2 |
| 19 | 0/54 | — | 0/54 | — |
| 20 | 38/53 | +46102904821720 @ 107727669224 | 0/53 | — |
| 21 | 0/65 | — | 0/65 | — |
| 22 | 0/56 | — | 0/56 | — |
| 23 | 33/56 | -8388607 @ 8388608 | 33/56 | -8388607 @ 8388608 |
| 24 | 48/49 | -1 @ 2 | 48/49 | -1 @ 2 |
| 25 | 0/64 | — | 0/64 | — |
| 26 | 0/53 | — | 0/53 | — |
| 27 | 0/51 | — | 0/51 | — |
| 28 | 0/69 | — | 0/69 | — |

The fixed-share upper bound is at most one on direct rows 11, 18 and via-buyer rows 9, 11, 18. Its assumptions are in **Reading the result**.

## Reading the result

At this block, the largest candidate in lesson 9 (row 1) had a refused buy
on the cheap side. Its dear pool could pay the same buyer, who received
10% of the request. Row 16 shows a different failure. A swap could finish
without putting even one unit in the buyer's wallet. On row 7 the cheap
pool paid a request for 420,000,000,000,000 raw units and refused a request
for one more. A trial at just the larger size would miss that distinction.

Row 9 shows why the route matters. About 9% arrived on each of its measured
transfers. At the census input even the direct swap lost WETH. At a
smaller input the direct route gained before gas. Sending through the buyer
added a second short transfer and produced no gain in the sweep. On row 20
neither sale from the buyer worked, yet a smaller direct round trip did.
Its best observed gain was 0.000046102904821720 WETH. This was the only
token to clear the census allowance of 177,185 gas at the block's base
fee. The actual gas cost of that route was not measured.

On rows 18 and 24, the dear pool's balance increased while the cheap pool
was paying the buyer. On row 18 it increased again during a transfer between
the two ordinary addresses. All their initial balances matched reserves,
and all stood still in the empty local step. An extra credit during a
transfer is a different observation from a balance that ticks up with time.
Row 12 returned no readable pool balance on either side.

For a size-independent estimate, let `r` be the largest measured ratio
of usable input at D to token output requested from C on a route that
reached the sell step. With the starting reserves, PF-4 gives an upper
bound on WETH returned per WETH spent:

```text
r × (997/1000)² × (token reserve at C / WETH reserve at C)
                × (WETH reserve at D / token reserve at D)
```

Both price impact and integer rounding reduce the return. If this ratio is
at most one, no positive size gains under those shares. This argument
assumes that other sizes never deliver a larger share and that token
transfers leave the quoted reserves intact until the sale. The fork
results in the tables use actual receipts and WETH repayments at each size.

## What this lesson cannot tell

- `pair-transfer` is the pair's `TRANSFER_FAILED` (PF-23). The pair hides
  the token's own error. `token-refused` means the direct wallet call
  reverted or gave an unsuccessful return. `dust` means the WETH quote
  rounded to zero. These outcomes locate a failed step. They do not
  identify a pause, a wallet rule, a blacklist or the author's intent.
- The largest payout is the largest **request** observed to credit this
  buyer. A limit per transfer and a limit on the buyer's holdings can give
  the same boundary. Interpreting an adjacent pass and fail as a global cap assumes
  larger requests keep failing. An isolated paying size between samples,
  a different recipient or a wallet with a prior balance could behave
  differently. The round-trip grid likewise gives a best tested input.
- The idle step has no real intervening transactions. Only the original
  28 after-gas candidates, two venues, one fork block and one buy direction
  were tested. Actual gas, ordering, other callers and later blocks were
  not checked.

## Offline checks

Regenerate the figure with `python3 lessons/14-why-tokens-refuse/figures.py`.

```bash
lesson=lessons/14-why-tokens-refuse
python3 -m unittest discover -s "$lesson"
~/.foundry/bin/forge fmt --root "$lesson" --check
~/.foundry/bin/forge test --root "$lesson" --offline --match-contract SearchTest -vv
```

The Solidity checks need the pinned compiler (0.8.30) already installed.
They cover integer funding, payout boundaries, short and zero transfers,
old pool balances, clock changes and rollback. The Python checks cover
batch caching, missing readings, complete size sweeps and the report.
With the original block's `data/fork.log`, also run:

```bash
python3 "$lesson/report.py" --check
```
