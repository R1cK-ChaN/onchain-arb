> 本页译自 [README.md](README.md)，以英文版为准。

# onchain-arb

这个项目用一节节短课介绍公链套利。有的课读取实时链上状态，有的读取公开订单簿，还有的在本地 fork 上模拟交易。所有课程都不会向线上网络发送交易。项目规则见 [AGENTS.md](AGENTS.md)。

## 课程

| # | 课程 | 所需工具 | 状态 |
|---|---|---|---|
| 1 | [两个池子之间的价差](lessons/01-two-pool-gap/) | Python 3 | 可运行 |
| 2 | [价差如何变化，又是谁消除了价差？](lessons/02-gap-over-time/) | Python 3 | 可运行 |
| 3 | [在本地 fork 上执行原子往返交易](lessons/03-atomic-arb/) | Foundry | 可运行 |
| 4 | [手里没有资金，也能做同一笔交易（闪电兑换）](lessons/04-flash-swap/) | Foundry | 可运行 |
| 5 | [为交易在区块中的位置付费](lessons/05-paying-for-position/) | Python 3 | 可运行 |
| 6 | [池子与交易所的比较（LVR）](lessons/06-pool-vs-exchange/) | Python 3 | 可运行 |
| 7 | [在 Polymarket 上，买入 YES + NO 的总价会低于 1 吗？](lessons/07-yes-no-sum/) | Python 3 | 可运行 |
| 8 | [互斥结果的价格之和等于 1 吗？](lessons/08-outcome-sum/) | Python 3 | 可运行 |
| 9 | [长尾池对普查](lessons/09-long-tail-census/) | Python 3 | 可运行 |
| 10 | [执行长尾池对的往返交易](lessons/10-fork-check/) | Python 3, Foundry | 可运行 |
| 11 | [三池环的投入量与排名](lessons/11-three-hop-cycles/) | Python 3, Foundry | 可运行 |
| 12 | [按论文口径计算 LVR](lessons/12-lvr-by-the-book/) | Python 3 | 可运行 |
| 13 | [在 Polygon fork 上转换 NO 份额](lessons/13-negrisk-convert-on-fork/) | Python 3, Foundry | 可运行 |
| 14 | [代币为什么拒绝转账](lessons/14-why-tokens-refuse/) | Python 3, Foundry | 可运行 |
| 15 | [用价格求全图最优路由](lessons/15-routing-by-prices/) | Python 3 | 可运行 |
| 16 | [Uniswap V3 池子对比 V2](lessons/16-v3-against-v2/) | Python 3, Foundry | 可运行 |
| 17 | [Base 上的静默调用与套利成交](lessons/17-probes-on-base/) | Python 3 | 可运行 |
| 18 | [各结果的价格之和贴着手续费带吗？](lessons/18-fee-band-by-category/) | Python 3 | 可运行 |
| 19 | [持续记录直接付款](lessons/19-direct-payments-over-time/) | Python 3 | 可运行 |
| 20 | [YES 和 NO 的订单簿什么时候对不上](lessons/20-mirror-exceptions/) | Python 3 | 可运行 |
| 21 | [已成交的原子套利普查](lessons/21-atomic-arbitrage-census/) | Python 3 | 可运行 |
| 22 | [交易所对池子套利留下的痕迹](lessons/22-cex-dex-footprints/) | Python 3 | 可运行 |
| 23 | [谁赢得了 Arbitrum 的快车道？](lessons/23-timeboost-rounds/) | Python 3 | 可运行 |
| 24 | [买入接近确定的 Polymarket 结果](lessons/24-near-certain-prices/) | Python 3 | 可运行 |
| 25 | [同一事件在两个平台上](lessons/25-same-event-two-venues/) | Python 3 | 可运行 |
| 26 | [同一笔往返的四种资金来源](lessons/26-flash-loan-providers/) | Foundry | 可运行 |
| 27 | [从利润里付钱给区块构建者](lessons/27-paying-the-builder-from-profit/) | Python 3, Foundry | 可运行 |
| 28 | [一次往返的 gas 花在哪里](lessons/28-gas-of-a-round-trip/) | Python 3, Foundry | 可运行 |
| 29 | [Curve StableSwap 对比 Uniswap V2](lessons/29-stableswap-against-v2/) | Python 3, Foundry | 可运行 |

各课用到的协议事实见 [docs/protocol-facts.md](docs/protocol-facts.md)。

## 运行课程

在当前目录下运行以下命令。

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

以上命令都使用免费的 Ethereum 公共 RPC 端点。设置 `RPC_URL` 可以换用其他端点。

```bash
python3 lessons/07-yes-no-sum/yes_no.py
```

```bash
python3 lessons/08-outcome-sum/outcome_sum.py
```

第 7 课和第 8 课读取 Polymarket 的公开市场列表和订单簿，无需账户。两课都不会下单。

## 许可证

[MIT](LICENSE)。本项目用于学习，所有内容均不构成财务建议。项目中的程序都不会向线上网络发送交易。
