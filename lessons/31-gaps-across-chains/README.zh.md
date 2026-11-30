> 本页译自 [README.md](README.md)，以英文版为准。

# 第 31 课：三条链上的 WETH/USDC 价差

2026 年 11 月 30 日 05:00–11:00 UTC，本课在 Ethereum、Base 和 Arbitrum One 上各选一个 Uniswap V3 池，每五分钟比较一次 WETH/USDC 价格。73 个时刻中，最大的价差也没能覆盖买卖两笔的兑换手续费。按每笔 0.1 WETH 询价，计入估算的 gas 费用后，最小亏损为 0.128951 USDC。

## 运行方法

在仓库根目录运行，需要 Python 3.9 或更高版本。

```bash
L=lessons/31-gaps-across-chains
python3 -B "$L/gaps.py" --start 2026-11-30T05:00:00Z --end 2026-11-30T11:00:00Z --step 300
```

这条命令会采集本课观测时段的数据，包含起止时刻。要改在其他时段采样，选取区块均已最终确认的时段，用 `--start` 和 `--end` 指定带 UTC 偏移量的 ISO 时间戳。当地时间和偏移量都要用整秒。`--step` 指定采样间隔（秒），窗口时长必须能被这个间隔整除。

脚本使用 Ethereum 的 dRPC、Base 的公共主网节点和 Alchemy 的 Arbitrum 公共端点。三者都要能读取所选区块的状态，并能在该区块调用池子和报价合约。Base 的费用估算还要求所选区块已启用 Fjord（2024 年 7 月 10 日 16:00:01 UTC）。[PF-189](../../docs/protocol-facts.md#pf-189)

脚本把用到的区块头和 Multicall3 的原始响应缓存在 Git 忽略的 `data/` 目录中。每条响应的缓存键由链、区块哈希和调用数据组成。脚本还会写入 `data/samples-<start>-<end>-<step>.json`，每个目标时刻一行。文件名中的起止时间是以秒为单位的 Unix 时间戳。中断后重跑会复用已读取的数据。如果旧样本文件缺少分买卖方向的价格，按原窗口重跑即可更新。

## 脚本做了什么

1. 在 Uniswap 各条链的部署页面查找工厂合约、WETH 和 QuoterV2 的地址，从 Circle 的地址列表取得原生 USDC 地址。向每个工厂合约查询费率档位为 500 的 WETH/USDC 池子。在每个采样区块核对池子地址、代币顺序、费率和代币小数位数。下表列出池子合约地址，协议事实条目中有部署页面和工厂查询调用的链接。

   | 链 | 选用的 Uniswap V3 池子 | 部署信息与查询依据 |
   |---|---|---|
   | Ethereum | `0x88e6a0c2ddd26feeb64f039a2c41296fcb3f5640` | [PF-55](../../docs/protocol-facts.md#pf-55)、[PF-187](../../docs/protocol-facts.md#pf-187) |
   | Base | `0xd0b53d9277642d899df5c87a3966a349a798f224` | [PF-188](../../docs/protocol-facts.md#pf-188) |
   | Arbitrum One | `0xc6962004f452be9203591991d15f6b388e09e8d0` | [PF-190](../../docs/protocol-facts.md#pf-190) |

2. 在每条链上，从最新的已最终确认区块往前查找，逐步缩小范围，找到目标时刻前后的两个相邻区块头。核对子区块头中的父区块哈希，并要求 `block time <= target < child time`。时间戳相同时，取区块号最大的一个。Base 从 Denim 起使用毫秒字段。更早的 Base 区块，以及 Ethereum 和 Arbitrum 的区块，使用精确到秒的时间戳。这些时间戳记录的是各链的区块时间，无法据此确定交易者何时能看到相应状态，又何时能据此交易。[PF-66](../../docs/protocol-facts.md#pf-66) · [PF-190](../../docs/protocol-facts.md#pf-190)

3. 从所选区块头读取 `baseFeePerGas`。在同一区块哈希上，用一次 Multicall3 读取池子状态、报价和各条 L2 链的费用预言机数据。把池子记录的价格换算成每个 WETH 对应多少 USDC。用其中的高价除以低价，再减一，得到原始价差。[PF-22](../../docs/protocol-facts.md#pf-22) · [PF-56](../../docs/protocol-facts.md#pf-56) · [PF-187](../../docs/protocol-facts.md#pf-187)

   计算边际收益率时，买卖两个方向各用输入代币的一个最小单位询价，读取报价结束时的价格。如果价格恰好停在 tick 边界，卖出时可能要先越过一段没有流动性的价格区间。对每条路线，用卖出方向首个可成交价除以买入方向首个可成交价，得到 `r`，两者均以 USDC/WETH 计。按 `r × (1 − buy fee) × (1 − sell fee) − 1` 算出费后收益率，取两条路线中较高的一个。价格和收益率都用分数精确计算。买入链相同、收益率连续为正的采样点计为一段，时长从第一个采样点算到最后一个。若一段只有一个采样点，测得的时长就是零。[PF-290](../../docs/protocol-facts.md#pf-290)

4. 另算固定交易量的报价。分别查询在一条链上买入恰好 0.1 WETH 要花多少 USDC，以及在另一条链上卖出恰好 0.1 WETH 能得到多少 USDC。用卖出所得减去买入成本。报价已计入各池子的手续费、整数取整和这笔兑换造成的价格冲击。两个方向都试，取 USDC 余额变化较大的一个。买卖两笔各自使用所在链上选定区块的状态。[PF-59](../../docs/protocol-facts.md#pf-59) · [PF-187](../../docs/protocol-facts.md#pf-187)

5. 假设代币已获授权，优先费为零，每笔兑换按 150,000 执行 gas 和所在区块的基础费估算开销。在 Base 上，加上预言机为一笔 300 字节的未签名交易估算的 L1 费用，从 Isthmus 起再计入运营方费用。在 Arbitrum 上，按压缩后 240 字节估算数据发布费用。gas 用量和字节数都是本次估算的设定值。各条链上的 ETH 费用按本链池子记录的 WETH/USDC 价格折算，每笔费用都以 micro-USDC 为单位向上取整。[PF-6](../../docs/protocol-facts.md#pf-6) · [PF-189](../../docs/protocol-facts.md#pf-189) · [PF-191](../../docs/protocol-facts.md#pf-191)

## 2026 年 11 月 30 日 05:00–11:00 UTC 的观测结果

每隔五分钟采样一次，共 73 个目标时刻。三个池子在每个时刻都返回了两个方向的首个可成交价和固定交易量的买卖报价。在这 219 个池状态中，两个方向的首个可成交价都与池子记录的价格相同。同一目标时刻内，任意两个所选区块的时间戳最多相差一秒。下表的池子余额取自第一个目标时刻，按整枚代币向下取整。

| 链 | 05:00 的起始区块 | 11:00 的结束区块 | 区块时间最多落后目标时刻多久 | 05:00 池中的 WETH | 05:00 池中的 USDC |
|---|---:|---:|---:|---:|---:|
| Ethereum | 26525855 | 26527651 | 1 s | 33,301 | 12,309,257 |
| Base | 64122122 | 64230122 | 0 s | 3,439 | 1,307,356 |
| Arbitrum One | 528752888 | 528825193 | 0 s | 11,915 | 3,095,240 |

下表两列价差数据依次列出同一批 73 个目标时刻的最小值、中位数、第 95 百分位数和最大值，单位为基点。百分位数采用最近秩法。“超过手续费”统计至少一个方向的边际收益率严格大于零的时刻数。

| 链组合 | 原始价差（bp） | 扣除两次兑换手续费后（bp） | 超过手续费 | 同方向连续正收益的段数 |
|---|---|---|---:|---:|
| Ethereum / Base | 0.032 / 0.978 / 3.297 / 3.639 | −9.965 / −9.021 / −6.704 / −6.362 | 0/73 | 0 |
| Ethereum / Arbitrum | 0.010 / 1.074 / 3.066 / 5.649 | −9.987 / −8.924 / −6.935 / −4.354 | 0/73 | 0 |
| Base / Arbitrum | 0.006 / 0.504 / 2.149 / 2.655 | −9.992 / −9.494 / −7.851 / −7.345 | 0/73 | 0 |

买卖两笔各交易 0.1 WETH。下表按每个目标时刻结果较好的方向，列出两条链上的 USDC 余额合计变化了多少，假设跨链桥费用为零。

| 链组合 | 扣除兑换手续费后、扣除 gas 前的中位数 | 扣除 gas 后最差 | 扣除 gas 后中位数 | 扣除 gas 后最佳 | 扣除 gas 后为正 |
|---|---:|---:|---:|---:|---:|
| Ethereum / Base | −0.152001 | −0.224698 | −0.197712 | −0.137768 | 0/73 |
| Ethereum / Arbitrum | −0.149947 | −0.227156 | −0.202016 | −0.128951 | 0/73 |
| Base / Arbitrum | −0.160278 | −0.176101 | −0.166562 | −0.129740 | 0/73 |

![按买卖各 0.1 WETH 估算，在全部 73 个目标时刻，三种链组合扣除 gas 后都亏损。Ethereum 与 Arbitrum 之间的亏损最小，为 0.128951 USDC。](figures/after-gas.svg)

## 如何解读结果

价差最大和估算亏损最小都出现在 10:50 UTC。Ethereum 上的 WETH 价格比 Arbitrum 高 5.649 bp。两边的费率都是 500 ppm，即使交易量趋近于零，卖价也要比买价高约 10.0075 bp 才能打平。

按 Arbitrum 区块 528823207 的报价，买入 0.1 WETH 要花 166.171958 USDC。按 Ethereum 区块 26527601 的报价，卖出同样数量可得 166.098480 USDC，扣 gas 前就亏了 0.073478 USDC。估算的 gas 费用在 Arbitrum 上为 0.005074 USDC，在 Ethereum 上为 0.050399 USDC，总亏损为 **0.128951 USDC**。

![在全部 73 个目标时刻，三种链组合扣除两笔兑换手续费后的边际收益率都低于零。10:50 UTC，Ethereum 与 Arbitrum 的组合最接近盈亏平衡。](figures/gaps.svg)

## 本课无法回答的问题

图中每个点代表 73 个目标时刻中的一次观测。三个链对在这些时刻的边际收益率都没有超过零，因此没有正收益区间可供计时。足以覆盖手续费的价差仍可能在相邻两次观测之间的五分钟内出现又消失。

在一条链上买入会花掉 USDC，买到的 WETH 留在这条链上。在另一条链上卖出会花掉 WETH，换得的 USDC 留在另一条链上。计算假设两边都预先备有代币，两条链上的 USDC 按等值计价。沿同一方向重复交易，会用完相应的库存。把卖出所得转回去需要时间，可能要付跨链桥费用，或再做一次兑换。本课没有测量重新调配库存的费用和耗时，也没有测量持有库存的资金成本。

买卖两笔可能以不同的价格成交。一笔成交后，另一笔仍可能失败。报价无法衡量这种价格风险、交易实际被打包的时间，或特定路线会消耗多少 gas。Öz 等人曾识别出使用预备库存的跨链交易。本课这六小时的池状态无法识别具体的交易者或成交记录。[Öz et al., arXiv:2501.17335](https://arxiv.org/abs/2501.17335)

## 离线检查

在仓库根目录运行测试。

```bash
L=lessons/31-gaps-across-chains
python3 -B -m unittest discover -s "$L" -v
```

测试无需链上数据。测试涵盖时间匹配、带小数秒的 UTC 偏移量、两种代币顺序下按区块哈希读取报价、tick 边界、手续费门槛、连续正收益区间的长度，以及 Base 升级前后的 gas 费用。运行 `python3 -B "$L/figures.py"` 可重画本课的两张图。脚本自带绘图数值，没有样本缓存也能重画。

发布文件和本地缓存都没有保存 JSON-RPC 响应 ID 或 HTTP 响应头，因此无法据此判断 11 月 30 日采样时是否收到过 ID 错误的响应，或是 `Retry-After` 使用日期格式的 429 响应。重试会改变两次请求之间的等待时间，每次读取池子时仍使用选定的区块哈希。

有了这六小时的缓存，就可以重放原始合约响应，并用生成的样本核对两张图。

```bash
python3 -B "$L/gaps.py" --offline --start 2026-11-30T05:00:00Z --end 2026-11-30T11:00:00Z --step 300
python3 -B "$L/figures.py" "$L/data/samples-1796014800-1796036400-300.json" --check
```

重放后，从仓库根目录运行以下命令，可用保存的样本核对买卖两个方向的询价结果，并查到最大价差对应的两个区块。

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
