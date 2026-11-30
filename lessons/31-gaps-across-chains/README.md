# Lesson 31: WETH/USDC gaps across three chains

On November 30, 2026, from 05:00 to 11:00 UTC, we compared WETH/USDC in
one Uniswap V3 pool each on Ethereum, Base and Arbitrum One. At the 73
five-minute targets, no gap covered the two swap fees combined.
For 0.1 WETH per leg, the smallest loss after modeled gas was 0.128951 USDC.

## Run it

Run from the repository root with Python 3.9 or later.

```bash
L=lessons/31-gaps-across-chains
python3 -B "$L/gaps.py" --start 2026-11-30T05:00:00Z --end 2026-11-30T11:00:00Z --step 300
```

This command samples both ends of the published window. To sample another
finalized interval, set `--start` and `--end` to ISO timestamps with UTC
offsets, and `--step` to the interval in seconds. Use whole seconds for both
the clock and the offset. The step must divide the window evenly.
The script uses Ethereum dRPC, Base's public mainnet node and Alchemy's public
Arbitrum endpoint. All three must serve the selected state and the pool and
quoter contracts at that state. The Base fee estimate also needs a block
from Fjord onward (July 10, 2024, 16:00:01 UTC). [PF-189](../../docs/protocol-facts.md#pf-189)

The script caches block headers and raw Multicall3 replies in the ignored
`data/` directory. It checks each batch before saving the reply under its
chain, block hash and call data. An online rerun fetches a fresh reply if
a cached one fails validation. It also writes `data/samples-<start>-<end>-<step>.json`
with one row per target time. Start and end in this filename are Unix seconds.
A repeat run reuses valid reads, including after an interruption. To update
an older samples file that lacks the directional prices, rerun the same window.

## What it does

1. Find the factory, WETH and QuoterV2 on each chain's Uniswap deployment page.
   Take native USDC from Circle's address list. Ask each factory for the
   WETH/USDC pool at fee tier 500. At every sampled block, check its address,
   token order, fee and decimals. The pool contracts are listed below. The
   fact entries link to the deployment pages and discovery calls.

   | Chain | Selected Uniswap V3 pool | Deployment and lookup |
   |---|---|---|
   | Ethereum | `0x88e6a0c2ddd26feeb64f039a2c41296fcb3f5640` | [PF-55](../../docs/protocol-facts.md#pf-55), [PF-187](../../docs/protocol-facts.md#pf-187) |
   | Base | `0xd0b53d9277642d899df5c87a3966a349a798f224` | [PF-188](../../docs/protocol-facts.md#pf-188) |
   | Arbitrum One | `0xc6962004f452be9203591991d15f6b388e09e8d0` | [PF-190](../../docs/protocol-facts.md#pf-190) |

2. For each chain, save the finalized head as the upper bound the first time
   an end time is requested. Reuse that bound on later runs with the same end
   time. Narrow the search until two adjacent headers bracket each target.
   Check the child's parent hash and require `block time <= target < child time`.
   Ties go to the highest block number. Use Base's millisecond field from
   Denim onward. Earlier Base headers and the other two chains give whole
   seconds. The three clocks describe recorded block times.
   They do not establish when a trader could have seen or acted on each state.
   [PF-66](../../docs/protocol-facts.md#pf-66) · [PF-190](../../docs/protocol-facts.md#pf-190)

3. Take `baseFeePerGas` from each selected block header. At that same hash,
   one Multicall3 reads the pool, quotes and any rollup fee oracles. Convert
   stored prices to USDC per WETH. The raw gap is the higher stored price
   divided by the lower one, minus one. [PF-22](../../docs/protocol-facts.md#pf-22) · [PF-56](../../docs/protocol-facts.md#pf-56) · [PF-187](../../docs/protocol-facts.md#pf-187)

   For the marginal return, quote one input atom in each direction and read
   the ending price. Even if the current tick has zero liquidity, a quote
   can reach a liquid range in its direction. For each route, let `r` be the
   first liquid sell price divided by the first liquid buy price, both in
   USDC per WETH. Keep the larger `r × (1 − buy fee) × (1 − sell fee) − 1`.
   Use exact fractions.
   Count consecutive positive samples as one run while the buy chain stays
   the same. Measure the span from the first positive sample to the last.
   A single positive sample has a span of zero. [PF-290](../../docs/protocol-facts.md#pf-290)

4. Price a fixed trade separately. Ask for the USDC needed to buy exactly
   0.1 WETH on one chain and the USDC returned by selling exactly 0.1 WETH
   on the other. Subtract the buy cost from the sale proceeds. These quotes
   include each pool's fee, integer rounding and price impact. Try both
   directions and keep the larger USDC balance change. Each leg uses its
   own pinned state. [PF-59](../../docs/protocol-facts.md#pf-59) · [PF-187](../../docs/protocol-facts.md#pf-187)

5. Budget 150,000 execution gas per leg at its block's base fee, with prior
   token approvals and zero tip. On Base, add the oracle's L1 fee estimate
   for a 300-byte unsigned transaction. Add the operator fee from Isthmus
   onward. On Arbitrum, allow 240 compressed bytes for posting. Gas use and byte lengths are
   scenario inputs. Value each chain's ETH charge at its own WETH/USDC
   stored price, rounding each cost up to the next micro-USDC when needed.
   [PF-6](../../docs/protocol-facts.md#pf-6) · [PF-189](../../docs/protocol-facts.md#pf-189) · [PF-191](../../docs/protocol-facts.md#pf-191)

## Observed on November 30, 2026, 05:00–11:00 UTC

Replaying the cached replies gave both directional prices and both size
quotes for all three pools at all 73 targets, five minutes apart.
All 219 pool states had positive liquidity at the starting tick, and both
probes returned the stored price in every state. At each target we compared
the three selected block timestamps. The largest difference within a target
was one second.
The balances are rounded down to whole tokens at the first target.

| Chain | First block at 05:00 | Last block at 11:00 | Largest lag behind target | WETH in pool at 05:00 | USDC in pool at 05:00 |
|---|---:|---:|---:|---:|---:|
| Ethereum | 26525855 | 26527651 | 1 s | 33,301 | 12,309,257 |
| Base | 64122122 | 64230122 | 0 s | 3,439 | 1,307,356 |
| Arbitrum One | 528752888 | 528825193 | 0 s | 11,915 | 3,095,240 |

The gap columns give minimum, median, 95th percentile and maximum, in
basis points, over the same 73 targets. The percentiles use nearest rank.
“Above fees” counts a strictly positive marginal return in either direction.

| Chain pair | Raw gap (bp) | After both swap fees (bp) | Above fees | Same-direction positive runs |
|---|---|---|---:|---:|
| Ethereum / Base | 0.032 / 0.978 / 3.297 / 3.639 | −9.965 / −9.021 / −6.704 / −6.362 | 0/73 | 0 |
| Ethereum / Arbitrum | 0.010 / 1.074 / 3.066 / 5.649 | −9.987 / −8.924 / −6.935 / −4.354 | 0/73 | 0 |
| Base / Arbitrum | 0.006 / 0.504 / 2.149 / 2.655 | −9.992 / −9.494 / −7.851 / −7.345 | 0/73 | 0 |

![All three pairs stay below zero after both swap fees at all 73 targets. Ethereum and Arbitrum come closest at 10:50 UTC.](figures/gaps.svg)

<details>
<summary>Marginal returns after both swap fees (bp) at all 73 targets on November 30, 2026</summary>

| Target (UTC) | Ethereum / Base | Ethereum / Arbitrum | Base / Arbitrum |
|---|---:|---:|---:|
| 05:00 | −9.800316 | −9.689257 | −9.492067 |
| 05:05 | −9.892185 | −9.859230 | −9.964545 |
| 05:10 | −9.463907 | −9.491415 | −9.969993 |
| 05:15 | −9.505189 | −9.112499 | −9.604829 |
| 05:20 | −9.774828 | −9.680261 | −9.457582 |
| 05:25 | −9.374447 | −8.703344 | −9.326439 |
| 05:30 | −9.381792 | −8.878380 | −9.494119 |
| 05:35 | −8.406266 | −9.002027 | −9.401798 |
| 05:40 | −9.847853 | −9.471075 | −9.620728 |
| 05:45 | −9.049028 | −8.948205 | −9.896687 |
| 05:50 | −9.164027 | −9.734372 | −8.900877 |
| 05:55 | −9.490651 | −9.586559 | −9.901597 |
| 06:00 | −7.030997 | −8.192628 | −8.836079 |
| 06:05 | −6.680889 | −7.775742 | −8.902890 |
| 06:10 | −8.966986 | −7.819973 | −8.850605 |
| 06:15 | −9.020825 | −8.924127 | −9.900812 |
| 06:20 | −8.301516 | −7.851672 | −9.547733 |
| 06:25 | −9.713088 | −9.220341 | −9.504767 |
| 06:30 | −9.335036 | −9.710059 | −9.047575 |
| 06:35 | −8.962972 | −9.770728 | −8.736177 |
| 06:40 | −8.336401 | −8.789139 | −9.544816 |
| 06:45 | −9.699750 | −9.036601 | −8.738822 |
| 06:50 | −6.997807 | −6.934951 | −9.934663 |
| 06:55 | −9.060222 | −8.645475 | −9.582791 |
| 07:00 | −9.015507 | −8.768082 | −9.750099 |
| 07:05 | −9.047974 | −9.586439 | −8.636873 |
| 07:10 | −9.381456 | −9.276285 | −9.892336 |
| 07:15 | −8.817428 | −8.846942 | −9.967989 |
| 07:20 | −9.853660 | −9.293823 | −9.149972 |
| 07:25 | −8.461681 | −7.946339 | −9.482237 |
| 07:30 | −9.417715 | −8.796407 | −9.376228 |
| 07:35 | −6.774255 | −6.780253 | −9.991504 |
| 07:40 | −9.566453 | −9.818050 | −9.745908 |
| 07:45 | −7.853619 | −8.938594 | −8.912640 |
| 07:50 | −8.607110 | −9.368163 | −7.977685 |
| 07:55 | −6.361811 | −8.201198 | −8.158444 |
| 08:00 | −9.218545 | −9.987075 | −9.228971 |
| 08:05 | −7.869546 | −7.713701 | −9.841688 |
| 08:10 | −8.781843 | −6.576701 | −7.792626 |
| 08:15 | −8.555015 | −8.704633 | −9.847901 |
| 08:20 | −9.957939 | −8.806069 | −8.766503 |
| 08:25 | −9.917208 | −9.904199 | −9.984492 |
| 08:30 | −8.544714 | −8.879030 | −9.663222 |
| 08:35 | −8.804728 | −8.859708 | −9.942526 |
| 08:40 | −9.254492 | −9.098425 | −9.841444 |
| 08:45 | −9.081943 | −9.393247 | −9.686214 |
| 08:50 | −8.296495 | −9.091906 | −7.390747 |
| 08:55 | −9.847737 | −9.408502 | −9.558272 |
| 09:00 | −9.487040 | −9.362569 | −9.873035 |
| 09:05 | −9.731488 | −7.611104 | −7.345028 |
| 09:10 | −8.465317 | −8.483176 | −9.979643 |
| 09:15 | −8.973457 | −9.677295 | −8.653220 |
| 09:20 | −8.594945 | −9.376923 | −9.215570 |
| 09:25 | −9.782321 | −9.059056 | −9.274250 |
| 09:30 | −7.587068 | −6.988144 | −9.398720 |
| 09:35 | −7.614398 | −8.844075 | −8.767965 |
| 09:40 | −8.456937 | −8.697521 | −9.756947 |
| 09:45 | −8.250431 | −8.851668 | −9.396332 |
| 09:50 | −9.082518 | −8.650391 | −9.565412 |
| 09:55 | −9.931072 | −9.062254 | −8.995820 |
| 10:00 | −8.980486 | −8.649715 | −9.666762 |
| 10:05 | −7.386200 | −8.175222 | −9.208622 |
| 10:10 | −7.132214 | −8.282963 | −8.846948 |
| 10:15 | −9.965162 | −9.962300 | −9.929962 |
| 10:20 | −8.048811 | −8.857115 | −9.189288 |
| 10:25 | −6.703721 | −8.536612 | −8.164877 |
| 10:30 | −9.928586 | −9.877724 | −9.946638 |
| 10:35 | −7.966388 | −8.815128 | −9.148860 |
| 10:40 | −9.543051 | −9.578110 | −9.962442 |
| 10:45 | −9.898915 | −9.605987 | −9.704575 |
| 10:50 | −6.501630 | −4.354250 | −7.850871 |
| 10:55 | −8.833385 | −8.539687 | −9.703836 |
| 11:00 | −9.578051 | −9.926214 | −9.649339 |

</details>

For 0.1 WETH per leg, the table shows the change in USDC across both chains,
in the better direction at each target. It assumes zero bridging cost.

| Chain pair | Median after swap fees, before gas | After gas, worst | After gas, median | After gas, best | Positive after gas |
|---|---:|---:|---:|---:|---:|
| Ethereum / Base | −0.152001 | −0.224698 | −0.197712 | −0.137768 | 0/73 |
| Ethereum / Arbitrum | −0.149947 | −0.227156 | −0.202016 | −0.128951 | 0/73 |
| Base / Arbitrum | −0.160278 | −0.176101 | −0.166562 | −0.129740 | 0/73 |

![For 0.1 WETH per leg, every pair lost money after modeled gas at all 73 targets. The smallest loss was 0.128951 USDC between Ethereum and Arbitrum.](figures/after-gas.svg)

## Reading the result

The widest gap and smallest modeled loss both occurred at 10:50 UTC.
Ethereum priced WETH 5.649 bp above Arbitrum. With both fees at 500 ppm,
the sell price would need to exceed the buy price by about 10.0075 bp
to break even at vanishing size.

Arbitrum quoted 166.171958 USDC to buy 0.1 WETH at block 528823207.
Ethereum quoted 166.098480 USDC to sell the same amount at block 26527601.
The shortfall was already 0.073478 USDC before gas. Modeled gas added
0.005074 USDC on Arbitrum and 0.050399 USDC on Ethereum, bringing the
loss to **0.128951 USDC**.

## What this lesson cannot tell

Each dot represents one of the 73 targets. No pair had a positive marginal
return at any target, so there was no positive run to time. A gap could
have opened and closed between two five-minute observations.

Buying on one chain uses USDC and leaves WETH there. Selling on the other
uses WETH and leaves USDC there. The calculation assumes inventory on both
sides and values the two USDC balances at par. Repeating the same direction
uses up that inventory. Returning the proceeds takes time and may incur a
bridge fee or another swap. This lesson measures neither the rebalancing
cost and delay nor the capital cost of holding inventory.

The two fills can occur at different prices, and one leg can fail after the
other has filled. The quotes do not measure that price risk, actual
inclusion times, or the gas a particular route would consume. Öz et al.
identified cross-chain trades that used inventory already in place. The
pool snapshots in this six-hour window identify no individual trader or fill.
[Öz et al., arXiv:2501.17335](https://arxiv.org/abs/2501.17335)

## Offline checks

Run the tests from the repository root.

```bash
L=lessons/31-gaps-across-chains
python3 -B -m unittest discover -s "$L" -v
```

The tests need no chain data. They cover time matching, fractional UTC
offsets, hash-pinned pool quotes in both token orders, tick boundaries,
fee thresholds, run lengths and gas across Base upgrades. Run
`python3 -B "$L/figures.py"` to redraw both published figures. The script
includes the plot values, so this also works without cached samples.

The published files and the local cache omit JSON-RPC response IDs and HTTP
headers. Neither can show whether the November 30 run received a reply with
the wrong ID or a 429 with a date in `Retry-After`. A retry changes the wait
between requests. Each pool read still uses the selected block hash.

With the six-hour window cached, replay the original contract replies and
check both figures against the resulting samples.

```bash
python3 -B "$L/gaps.py" --offline --start 2026-11-30T05:00:00Z --end 2026-11-30T11:00:00Z --step 300
python3 -B "$L/figures.py" "$L/data/samples-1796014800-1796036400-300.json" --check
```

After the replay, use the saved samples to check the directional probes
and inspect the two blocks at the widest gap. Start at the repository root.

```bash
cd lessons/31-gaps-across-chains
python3 -B - <<'PY'
import json
from fractions import Fraction
from math import ceil
from analysis import compare, price_atoms, usdc, utc
from figures import DEFAULT_SAMPLES, PAIRS

rows = json.loads(DEFAULT_SAMPLES.read_text())
pools = [p for row in rows for p in row["chains"].values()]
same = sum(p["buy_sqrt_price_x96"] == p["sqrt_price_x96"] == p["sell_sqrt_price_x96"]
           for p in pools)
print(f"Both probes matched the stored price at {same}/{len(pools)} pool states")
gap, target, pair = max((compare(row["chains"], *pair).raw_bps, row["target"], pair)
                        for row in rows for pair in PAIRS)
print(utc(target), pair, f"{float(gap):.3f} bp")
chains = next(row["chains"] for row in rows if row["target"] == target)
retained = Fraction(1)
for chain in pair:
    p = chains[chain]
    retained *= Fraction(1_000_000 - p["fee"], 1_000_000)
    print(chain, p["block"], usdc(ceil(price_atoms(p) * p["gas_wei"])), "USDC gas")
print(f"Break-even gap: {float((1 / retained - 1) * 10_000):.4f} bp")
PY
```
