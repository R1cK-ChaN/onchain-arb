# Lesson 14: why tokens refuse

At block 26499575, none of lesson 10's 28 candidates gained WETH at the input
chosen by the swap formula. Here we test what reaches the buyer and each pool
when the recipient or the amount changes.

## Run it

Run from the repository root with Python 3, Foundry and Solidity 0.8.30.
Block 26527825 is the sample in the tables. The two earlier blocks supply
the comparisons in the text. Each run uses the census input selection from
the published run at that height.

```bash
lesson=lessons/14-why-tokens-refuse
set -e
prefetch=()
for block in 26527825 26527315 26499575; do
  out="$lesson/data/online/$block"
  mkdir -p "$out"
  python3 -B "$lesson/prepare.py" --block "$block" --gas-units 177185 \
    --provider eth.drpc.org --output-dir "$out" > "$out/prepare.txt"
  python3 -B "$lesson/fork_run.py" --block "$block" --sample "$out/sample.json" \
    --provider eth.drpc.org "${prefetch[@]}" > "$out/fork.pending"
  mv "$out/fork.pending" "$out/fork.log"
  python3 -B "$lesson/report.py" "$out/fork.log" > "$out/report.md"
  prefetch=(--prefetch-from 26527825)
done
out="$lesson/data/online/26527825"
python3 -B "$lesson/figures.py" --log "$out/fork.log" --output "$out/payouts-and-gains.svg"
python3 -B "$lesson/evidence.py" --offline > "$lesson/data/online/requests.json"
python3 -B "$lesson/compare.py" --root "$lesson/data/online" > "$lesson/data/online/comparison.tsv"
```

The census and factory queries share the block hash and use Multicall3
(PF-22). With an existing lesson 9 candidates file, pass its path in place
of `--block` and the gas units used to select it. If those units are unknown,
omit `--gas-units` to skip the gas comparison.

The original census used dRPC on November 30, 2026. The rerun uses its free
endpoint. After HTTP 429 the reader backs off and resumes from saved replies.
MEV Blocker's archive timed out during the fork test. PublicNode served the
same header but returned HTTP 403 for historical storage. Forge runs both
tests locally. Swaps and transfers are calls inside the tests, so there are
no transaction send hashes or receipts.

`data/rpc-evidence.sqlite3` stores the raw HTTP response bodies with gzip
compression. Each attempt records the provider, RPC method and parameters,
UTC time, attempt number, HTTP status and any `Retry-After` value.
An interrupted run can reuse its completed requests. For each height,
`data/fork/` holds the Forge test JSON with logs and gas, and a manifest
of the fork reads and block hash. The census files and decoded fork log go
in `data/online/<block>/`. Git ignores all these files.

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
   within the reserve field (PF-23). If the ceiling is zero, there is no
   positive amount to try. Test the census quote if it lies within the
   search range. Starting at the ceiling, divide requests by 16 to look
   for a payout, down to one raw unit if needed. If a larger tested size
   gave no observed credit, bisect between the largest success and the
   nearest such size until they are one unit apart. Every trial
   starts with the same wallet and pool state. The ceiling is a local
   stress test and can require a large amount of made-up ETH.
5. **Follow the tokens.** Measure pool-to-buyer receipts on both venues.
   Use the census quote where it paid, or the first paying size found on
   the descending search. Fund the buyer from the cheaper venue when
   possible. From that same post-buy snapshot, separately try a transfer
   to a second ordinary address and a sale into each pool. Start with the
   full balance increase. If that fails, divide the amount by 16 down to
   one unit. Keep the first sale that returns WETH or the first transfer
   that credits the second address. If none works, prefer a measured positive
   credit, then an accepted transfer with zero or negative credit, then the
   full-size attempt. Read the other pool's balance before and after the buy
   and again after the selected transfer attempt to the second address.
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

## Observed at block 26527825

The 29 rows follow the saved census order. C is the cheaper pool. D is the other pool.
All token amounts are in each token's smallest unit. All WETH amounts are in wei.

- The search observed buyer credits from both pools for 12 tokens, only from C for 1, only from D for 2, and from neither for 14.
- 22 pools paid at the search ceiling. For 5, the largest request observed to credit the buyer was below the ceiling. 31 had no observed credit at the tested sizes.
- For 28 of 29 tokens all pool balances were readable. 0 tokens showed a reserve mismatch and 0 showed a balance change in the empty local step.
- Of 15 funded wallets, 11 sold to C, 9 sold to D, and 12 delivered tokens to the peer.
- At the original input, 0 tokens gained. Across 3,342 route and input combinations, 291 gained, 14 broke even, and 469 completed at a loss. 5 tokens had a gain before gas. 0 cleared the census gas allowance of 36884788025805 wei at this block.
- In the USDC control, both routes returned 11524074941233418 wei from 10000000000000000 wei.

### Where the tokens arrived

Each column counts tokens. A failed call returned no accepted transfer. An unfunded wallet had no tokens to send. A zero means a successful call left the recipient's balance unchanged. Untried means the search ceiling was zero.

| Direction | Full | Short | Extra | Zero | Fell | Failed | Unreadable | Unfunded | Untried |
|---|---|---|---|---|---|---|---|---|---|
| C → buyer | 6 | 7 | 0 | 1 | 0 | 15 | 0 | 0 | 0 |
| D → buyer | 7 | 7 | 0 | 1 | 0 | 14 | 0 | 0 | 0 |
| Buyer → C | 4 | 6 | 1 | 0 | 0 | 4 | 0 | 14 | 0 |
| Buyer → D | 4 | 5 | 1 | 0 | 0 | 5 | 0 | 14 | 0 |
| Buyer → peer | 6 | 6 | 0 | 0 | 0 | 3 | 0 | 14 | 0 |

### Pool inventory and largest payout

Gaps are balance minus reserve before any trade. Idle changes are from the empty local step. Both columns give C / D. `top` reached the search ceiling. Any other label beside a positive amount is the result at one more raw unit. For `none`, the label is the result at one unit. A dash marks an unreadable balance.

| # | Token | C | Reserve gap C / D | Idle C / D | Largest C | Largest D |
|---|---|---|---|---|---|---|
| 1 | `0x9ea3b5b4ec044b70375236a281986106457b20ef` | Uni | 0 / 0 | 0 / 0 | none (pair-transfer) | 5408081793676300606615707 (top) |
| 2 | `0xdada00a9c23390112d08a1377cc59f7d03d9df55` | Uni | 0 / 0 | 0 / 0 | 4866210761026789081794597251968349 (top) | 5192274319421088878587501448432099 (top) |
| 3 | `0x368335dff7107a8de1c7e8ca8fd7490c56b187d1` | Uni | 0 / 0 | 0 / 0 | none (pair-transfer) | none (pair-transfer) |
| 4 | `0x5a970c3b3d601494bc6f98d2a3ad94b393174ff4` | Uni | 0 / 0 | 0 / 0 | none (pair-transfer) | none (pair-transfer) |
| 5 | `0x2123fc8d0d36fbb1bd75b30417689d157fe06017` | Uni | 0 / 0 | 0 / 0 | none (pair-transfer) | none (pair-transfer) |
| 6 | `0x62cf65a6c6a4568820489facaf659ba6b878d902` | Uni | 0 / 0 | 0 / 0 | none (pair-transfer) | none (pair-transfer) |
| 7 | `0x1300f2855a1f4a6a45eccb3d01a69d722ffb4d89` | Uni | 0 / 0 | 0 / 0 | 420000000000000 (pair-transfer) | 419994493980063 (top) |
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
| 20 | `0x8b937af714ac7e2129bd33d93641f52b665ca352` | Sushi | 0 / 0 | 0 / 0 | 761630431198863494188393 (top) | 24438038905466708617378809861 (top) |
| 21 | `0x9010a15184da16e3a7c5b4aa50094dfe3bb36989` | Sushi | 0 / 0 | 0 / 0 | 22392399555610109964834839538 (top) | 266973593911183035973750039822 (top) |
| 22 | `0x5c8de9de80ded341ba03f81927ced88f17179119` | Uni | 0 / 0 | 0 / 0 | 20000000000000000000000000000 (pair-transfer) | 20000000000000000000000000000 (pair-transfer) |
| 23 | `0xa74a05b17d72e9b0781d973e7963dfaacd266b94` | Sushi | 0 / 0 | 0 / 0 | 107560728070184418 (top) | 11655965839413400651 (top) |
| 24 | `0xe253a8c7ace13be372f3934addec95faf61aa5ef` | Sushi | 0 / 0 | 0 / 0 | 185389200759764989312 (top) | 10330391 (top) |
| 25 | `0xc12d1c73ee7dc3615ba4e37e4abfdbddfa38907e` | Sushi | 0 / 0 | 0 / 0 | none (pair-transfer) | none (pair-transfer) |
| 26 | `0x3d113440db67caf7819d85de16ae4ead7aa9cae8` | Uni | 0 / 0 | 0 / 0 | 750000000000000000000000 (pair-transfer) | none (pair-transfer) |
| 27 | `0x1321f1f1aa541a56c31682c57b80ecfccd9bb288` | Sushi | 0 / 0 | 0 / 0 | none (pair-transfer) | none (pair-transfer) |
| 28 | `0x8762db106b2c2a0bccb3a80d1ed41273552616e8` | Sushi | 0 / 0 | 0 / 0 | none (pair-transfer) | none (pair-transfer) |
| 29 | `0xc50ef449171a51fbeafd7c562b064b6471c36caa` | Sushi | 0 / 0 | 0 / 0 | 80181705788372353350 (top) | 275801596415250801234004 (top) |

### Receipts and sales

Percentages are the change in the recipient's balance divided by the amount requested, truncated toward zero to two decimal places. Inequality signs distinguish a tiny change from zero and a small excess from exactly 100%. The two sell columns give the transfer share and sale outcome. An `@` marks the smaller raw amount used when the full wallet failed. The watch column shows the change at the untouched pool during the funding buy and across the selected peer transfer attempt. A dash marks a missing measurement. This table includes tokens with a measured buyer receipt, including zero or a decrease.

| # | C → buyer | D → buyer | Funding pool | Buyer → C / sell | Buyer → D / sell | Buyer → peer | Untouched pool, buy / peer |
|---|---|---|---|---|---|---|---|
| 1 | — | 10% | D | token-refused / token-refused | 100% / ok | 10% | 0 / 0 |
| 2 | 100% | 100% | C | 100% / ok | 100% / ok @ 4373417013259618944295851842 | 100% | 0 / 0 |
| 7 | 99% | 100% | C | 125.02% / ok | 100% / ok @ 2963858549 | 100% | 0 / 0 |
| 9 | 8.99% | 8.99% | C | 8.99% / ok | 8.99% / ok | 8.99% | 0 / 0 |
| 11 | 0.99% | 0.99% | C | 0.99% / ok | 0.99% / ok | 0.99% | 0 / 0 |
| 14 | 100% | 100% | C | 100% / ok | 100% / dust @ 38461595414 | 100% | 0 / 0 |
| 16 | 0% | 0% | — | — | — | — | — |
| 17 | — | 100% | D | token-refused / token-refused | token-refused / token-refused | token-refused | 0 / 0 |
| 18 | 78% | 78% | C | 78% / ok | 78.09% / ok | 78% | +706171556654103045036250719 / +550937724540811569086741600 |
| 20 | 100% | 100% | C | token-refused / token-refused | token-refused / token-refused | token-refused | 0 / 0 |
| 21 | 100% | 100% | C | 100% / ok | token-refused / token-refused | 100% | 0 / 0 |
| 22 | 100% | 100% | C | token-refused / token-refused | token-refused / token-refused | token-refused | 0 / 0 |
| 23 | 95% | 95% | C | 95% / ok | 1301913023.85% / ok | 95% | 0 / 0 |
| 24 | 90% | 90% | C | 90% / ok | 90% / ok | 90% | +20598800084418245958 / 0 |
| 26 | 95% | — | C | 95% / ok | token-refused / token-refused | 100% | 0 / 0 |
| 29 | 100% | 88% | C | 100% / ok | 88% / ok | 100% | +910174715331778920 / 0 |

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
| 7 | 32/60 | +162923799927 @ 137438953472 | 32/60 | +162923799927 @ 137438953472 |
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
| 20 | 0/65 | — | 0/65 | — |
| 21 | 0/56 | — | 0/56 | — |
| 22 | 39/52 | +16280789438542 @ 139788460406 | 0/52 | — |
| 23 | 33/56 | -8388607 @ 8388608 | 33/56 | -8388607 @ 8388608 |
| 24 | 48/49 | -1 @ 2 | 48/49 | -1 @ 2 |
| 25 | 0/64 | — | 0/64 | — |
| 26 | 0/53 | — | 0/53 | — |
| 27 | 0/51 | — | 0/51 | — |
| 28 | 0/69 | — | 0/69 | — |
| 29 | 67/67 | +1563452107892 @ 70368744177664 | 67/67 | +1563452107892 @ 70368744177664 |

The fixed-share upper bound is at most one on direct rows 11, 18 and via-buyer rows 9, 11, 18. Its assumptions are in **Reading the result**.

![At block 26527825, neither pool credited the buyer for 14 of the 29 tokens. Five tokens gained WETH at a smaller input. None cleared the census gas allowance.](figures/payouts-and-gains.svg)

## Reading the result

At this block, the largest candidate in lesson 9 (row 1) had a refused buy
on the cheap side. Its dear pool could pay the same buyer, who received
10% of the request. Row 16 shows a different failure. A swap could finish
without putting even one unit in the buyer's wallet. On row 7 the cheap
pool paid a request for 420,000,000,000,000 raw units and refused a request
for one more. A trial at just the larger size would miss that distinction.

On row 9, about 9% of each measured transfer reached the recipient.
At block 26527825 the direct route spent the census input of
507,911,645,800,098 wei and returned 257,141,421,891,991 wei, a loss of
250,770,223,908,107 wei. At a smaller
input the direct route gained before gas. Sending through the buyer added
a second short transfer and produced no gain in the sweep.

On row 22 both sales from the buyer failed. A smaller direct round trip
gained 16,280,789,438,542 wei, the largest gain at block 26527825. The
census allowed 177,185 gas at 208,171,053 wei per gas, or 36,884,788,025,805 wei.
Five of 29 tokens gained before gas, up from four of 27 at block 26527315.
None cleared its block's allowance in either sample. At block 26499575,
the token now on row 22 gained 46,102,904,821,720 wei and was the only one
to clear that block's allowance of 26,203,628,124,940 wei. The actual gas
cost of either route was not measured.

On rows 18, 24 and 29, the dear pool's balance increased while the cheap pool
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
  reverted or gave an unsuccessful return. In the round-trip log, `dust` at
  the buy step means the quote rounded to zero raw token units. At the sell
  step it means the WETH quote rounded to zero wei. At block 26527825 the
  log contained 46 buy-stage and 60 sell-stage `dust` results. These outcomes locate a failed step. They do not
  identify a pause, a wallet rule, a blacklist or the author's intent.
- The largest payout is the largest **request** observed to credit this
  buyer. A limit per transfer and a limit on the buyer's holdings can give
  the same boundary. Interpreting an adjacent pass and fail as a global cap assumes
  larger requests keep failing. An isolated paying size between samples,
  a different recipient or a wallet with a prior balance could behave
  differently. The round-trip grid likewise gives a best tested input.
- The idle step has no real intervening transactions. Only the
  29 after-gas candidates at block 26527825, two venues and one buy direction
  were tested. Actual gas, ordering, other callers and later blocks were
  not checked.
- At block 26527825, the fork checked the tokens in all 58 pools and
  reproduced the saved quote for each of the 29 candidates. No raw factory
  reply from the original run was available here. The rerun checks each
  returned address word for zero padding and saves the reply.

## Offline checks

On 2026-12-01 UTC we started with an empty evidence directory. We read
blocks 26527825, 26527315 and 26499575 again and ran both Forge tests at
each block. From 10:55 to 11:29 UTC the recorder logged 2,364 public HTTP
attempts, including retries and provider checks. It saved 2,358 raw replies.
Six attempts timed out without a response body. All 567 entries in
`data/online/comparison.tsv` matched, including every published table cell,
the two earlier comparisons and the figure. The file-only replay matched
the online files byte for byte with networking disabled. Running the EVM
again from the saved reads also matched the gas and logs of all six tests.

With the evidence installed under `data/`, run the replay script from the repository root.

```bash
lesson=lessons/14-why-tokens-refuse
sh "$lesson/data/replay.sh"
```

The script checks the HTTP bodies and request history against the online
digest. It rebuilds the census and pool addresses from the replies and
checks the fork reads against their manifest. It decodes the saved
Forge results, then compares the rebuilt outputs with the saved online
files using `cmp`. This replay needs Python 3, no node or network.
To inspect the published and measured values side by side, run
`python3 "$lesson/compare.py" --offline`. Each row names its source file.

```bash
python3 -m unittest discover -s "$lesson"
~/.foundry/bin/forge fmt --root "$lesson" --check
~/.foundry/bin/forge test --root "$lesson" --offline --match-contract SearchTest -vv
```

The Solidity checks need compiler 0.8.30 already installed. They cover
integer funding, payout boundaries, both units of `dust`, receipt selection,
old pool balances, clock changes and rollback. Python tests check the raw
reply cache, offline replay, reporting and byte-for-byte figure generation.
