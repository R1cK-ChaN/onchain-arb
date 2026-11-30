> 本页译自 [README.md](README.md)，以英文版为准。

# onchain-arb

这个项目用一节节短课介绍公链套利。有的课读取实时链上状态，有的读取公开订单簿，还有的在本地 fork 上模拟交易。所有课程都不会向线上网络发送交易。项目规则见 [AGENTS.md](AGENTS.md)。

课程同时发布为网站，有英文和中文两个版本：<https://r1ck-chan.github.io/onchain-arb/zh-cn/>。

每一课写完后都经过一轮独立审查，查出的问题已经修复。各课的 README 写明测了什么、在哪些区块或哪个时间窗口上测的，以及哪些事情它说明不了。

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
| 30 | [Base 上已成交的原子套利普查](lessons/30-arbitrage-census-on-base/) | Python 3 | 可运行 |
| 31 | [跨链的价差](lessons/31-gaps-across-chains/) | Python 3 | 可运行 |
| 32 | [Polymarket 上的挂单](lessons/32-resting-orders-on-polymarket/) | Python 3 | 可运行 |
| 33 | [Uniswap V3 上的即时流动性](lessons/33-jit-liquidity/) | Python 3 | 可运行 |
| 34 | [清算奖励流向哪里](lessons/34-liquidations/) | Python 3 | 可运行 |
| 35 | [价差多快被抹平](lessons/35-how-fast-a-gap-closes/) | Python 3 | 可运行 |

各课用到的协议事实见 [docs/protocol-facts.md](docs/protocol-facts.md)。术语见[术语表](docs/glossary.zh.md)，[docs/literature.zh.md](docs/literature.zh.md) 综述了研究文献如何测量同样的对象。

## 运行课程

每一课的 README 给出自己的命令，都在当前目录下运行。命令有两种形式：

```bash
python3 lessons/01-two-pool-gap/gap.py
```

```bash
~/.foundry/bin/forge test --root lessons/03-atomic-arb -vv
```

Python 课程只需要 Python 3。执行交易的课程需要 [Foundry](https://getfoundry.sh)，并且只在本地 fork 上运行。各课读取的都是无需账户的免费公共端点：Ethereum、Polygon、Base 和 Arbitrum 的 RPC，Binance 的行情数据，以及 Polymarket 和 Kalshi 的公开市场数据。用到 RPC 的课程可以通过 `RPC_URL` 换成别的端点。固定在某个区块上的课程，只有在公共端点还保留该区块状态时才能重跑。

## 检查

```bash
make check
```

这条命令运行每一课的离线测试，检查协议事实和 Markdown 链接，并编译 Solidity 项目，不访问任何端点。新增或更正课程见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 许可证

[MIT](LICENSE)。本项目用于学习，所有内容均不构成财务建议。项目中的程序都不会向线上网络发送交易。
