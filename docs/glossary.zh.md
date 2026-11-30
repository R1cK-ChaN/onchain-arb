> 本页译自 [glossary.md](glossary.md)，以英文版为准。

# 术语表（Glossary）

## 套利（Arbitrage）

套利利用价差，在一处低价买入资产，再到另一处以更高的价格卖出。课中以两个池子为例，看价差够不够支付两次兑换的手续费和 gas 费。
[第 1 课](../lessons/01-two-pool-gap/README.md)

## 原子性（Atomicity）

一笔交易的各个步骤要么一起生效，要么全部撤销，这就是原子性。本地 fork 测试在一笔亏损的往返交易回滚后，检查交易者的余额和两个池子的储备。
[第 3 课](../lessons/03-atomic-arb/README.md)

## 基础费（Base fee）

网络把交易纳入某个区块时，每单位 gas 收取的 ETH 数量就是该区块的基础费。课中分析交易费用时，分开统计按这个费率销毁的 ETH 和费用接收方收到的 ETH。
[第 5 课](../lessons/05-paying-for-position/README.md)，[PF-6](protocol-facts.md#pf-6)

## 基点（Basis point (bp)）

一个基点等于一个百分点的百分之一。价差和兑换手续费率都用基点表示，就能直接比较。
[第 1 课](../lessons/01-two-pool-gap/README.md)

## 买一价和卖一价（Best bid and best ask）

买一价是当前买方愿意支付的最高价，卖一价是当前卖方愿意接受的最低价。课中根据每档的挂单量，确定有多少份额可以按该档报价计算。
[第 7 课](../lessons/07-yes-no-sum/README.md)，[PF-14](protocol-facts.md#pf-14)

## 区块构建者（Builder）

区块构建者挑选交易，排好顺序，组成候选区块。在分析交易付款的例子里，即使一笔交易的优先费为零，也能从它在区块中的位置推测区块构建者如何排序。
[第 5 课](../lessons/05-paying-for-position/README.md)，[PF-11](protocol-facts.md#pf-11)

## 完整份额（Complete set）

把所有可能结果的份额各取一份，就凑成一套完整份额。在二元市场的例子里，先把一份 YES 和一份 NO 的买价相加，再与两份合并后能换回的抵押品金额比较。
[第 7 课](../lessons/07-yes-no-sum/README.md)，[PF-13](protocol-facts.md#pf-13)

## 环（Cycle）

沿一条兑换路线走完又回到起始代币，这条路线就构成一个环。搜索时在同一区块比较各条路线，例如 WETH → USDC → DAI → WETH。
[第 11 课](../lessons/11-three-hop-cycles/README.md)

## 深度（Depth）

深度表示价格变动达到给定幅度前能成交多少。普查池子时，深度小的池子可能显示出很大的价差，实际能买到并从中获利的代币却很少。
[第 9 课](../lessons/09-long-tail-census/README.md)，[PF-4](protocol-facts.md#pf-4)

## 直接付款（Direct payment）

直接付款是交易执行期间转给该区块费用接收方的 ETH，独立于 gas 费。课中根据费用接收方的余额变化估算整个区块的直接付款总额，无法判断各笔付款分别来自哪笔交易。
[第 5 课](../lessons/05-paying-for-position/README.md)，[PF-6](protocol-facts.md#pf-6)，[PF-12](protocol-facts.md#pf-12)

## 可获利时段（Excursion）

储备变化使一笔往返交易在扣除 gas 费前有利可图时，可获利时段就开始了。此后，第一次让这笔往返交易恰好保本或出现亏损的储备变化，就是这个时段的终点。起止可能都在同一个区块内。
[第 2 课](../lessons/02-gap-over-time/README.md)，[PF-5](protocol-facts.md#pf-5)

## 手续费带（Fee band）

手续费带指价差不足以覆盖一次往返所需兑换手续费的范围。即使价差超出这个范围，一笔给定规模的交易能赚多少，仍取决于池子的深度和 gas 费。
[第 1 课](../lessons/01-two-pool-gap/README.md)，[PF-4](protocol-facts.md#pf-4)

## 费用接收方（Fee recipient）

区块会指定一个地址来收取本区块的优先费，这个地址就是费用接收方。课中分析付款时，跟踪这个地址在整个区块内的收支，把收到和转出的 ETH 都算进去。
[第 5 课](../lessons/05-paying-for-position/README.md)，[PF-6](protocol-facts.md#pf-6)

## 闪电兑换（Flash swap）

闪电兑换允许接收方先使用池子转出的代币，再在同一笔交易内付款。在本地 fork 上，接收方把这些代币拿到第二个池子兑换，用换回的代币向第一个池子结清欠款。
[第 4 课](../lessons/04-flash-swap/README.md)，[PF-9](protocol-facts.md#pf-9)

## gas（Gas）

gas 衡量执行一笔交易需要做多少工作。池子普查用一次往返实测的 gas 用量乘以采样区块的基础费，再从预测收益中扣除这笔费用。
[第 9 课](../lessons/09-long-tail-census/README.md)，[PF-6](protocol-facts.md#pf-6)

## 跳（Hop）

一跳就是沿路线在一个池子里做一次兑换。本地 fork 测试沿环逐跳执行，比较每一跳要求池子转出的数量和实际到账的数量。
[第 11 课](../lessons/11-three-hop-cycles/README.md)，[PF-7](protocol-facts.md#pf-7)

## 流动性提供者（Liquidity provider）

流动性提供者拿出代币供池子完成兑换，并从池子收取的手续费中分得一部分。markout 一课比较手续费收入和池子按滞后的价格成交所付出的成本。
[第 6 课](../lessons/06-pool-vs-exchange/README.md)，[PF-4](protocol-facts.md#pf-4)

## 本地 fork（Local fork）

本地 fork 以选定区块的链上状态为起点运行模拟。fork 测试从同一初始状态重放每笔候选交易，每次尝试结束后都把状态恢复原样。
[第 10 课](../lessons/10-fork-check/README.md)

## LVR（Loss-versus-rebalancing (LVR)）

LVR 衡量池子按滞后的价格成交损失了多少价值，比较的基准是按当前市场价做同样的持仓调整。课中用交易所价格估算这个差额，把兑换手续费另列出来，方便比较两者的金额。
[第 6 课](../lessons/06-pool-vs-exchange/README.md)，[PF-19](protocol-facts.md#pf-19)

## 挂单方（Maker）

挂单方提交的订单会留在订单簿里，等别人来成交。如果挂单卖出多个结果的份额，可能只有部分结果的卖单能成交。
[第 8 课](../lessons/08-outcome-sum/README.md)，[PF-16](protocol-facts.md#pf-16)

## markout（Markout）

计算 markout 时，用指定时刻的参考价分别给一笔交易收到和付出的资产估值。课中从池子的角度计算。markout 为负，就表示按这个参考价算，池子付出的价值高于收到的价值。
[第 6 课](../lessons/06-pool-vs-exchange/README.md)，[PF-19](protocol-facts.md#pf-19)

## 批量读取合约（Multicall3）

用 Multicall3 可以把多次合约读取合并成一次请求。池子普查用它在同一区块分批读取各个池子的状态。
[第 9 课](../lessons/09-long-tail-census/README.md)，[PF-22](protocol-facts.md#pf-22)

## 负风险事件（Negative-risk event）

在 Polymarket 上，一个负风险事件包含多个二元市场，其中恰好有一个结果会胜出。持有某个结果的一份 NO，就能把它换成其余每个结果各一份 YES。只有当纳入计算的份额覆盖所有仍可能胜出的结果时，课中才把 YES 的卖价相加。
[第 8 课](../lessons/08-outcome-sum/README.md)，[PF-17](protocol-facts.md#pf-17)

## 订单簿（Order book）

订单簿列出买卖双方挂单的价格和数量。YES/NO 一课比较二元市场同一本订单簿的两个视图，前提是两者最后一次变动的时间戳相同。
[第 7 课](../lessons/07-yes-no-sum/README.md)，[PF-14](protocol-facts.md#pf-14)

## 固定区块（Pinned block）

固定区块是为一次比较选定的区块，每次读取状态都用这个区块号。池子普查和本地 fork 测试用同一区块，读者就能用同一组储备核对预测结果和实际执行结果。
[第 10 课](../lessons/10-fork-check/README.md)

## 优先费（Priority fee）

从一笔交易支付的 gas 费中扣除按该区块基础费计算的金额，余下付给费用接收方的部分就是优先费。课中分析交易付款时，将每单位 gas 的优先费与该笔交易在区块中的位置作比较。
[第 5 课](../lessons/05-paying-for-position/README.md)，[PF-6](protocol-facts.md#pf-6)

## 探测合约（Probe）

探测合约是个小型测试合约，在本地 fork 上分别执行买入和卖出。它记录要求转出多少代币，以及接收方池子的余额实际变了多少，读者据此就能看出哪一步的结果与预测不符。
[第 10 课](../lessons/10-fork-check/README.md)，[PF-23](protocol-facts.md#pf-23)

## 储备（Reserves）

储备是池子记录的各代币数量，用于计算兑换价格。本地 fork 测试把池子记录的数量与各代币合约报告的池子余额作比较。
[第 10 课](../lessons/10-fork-check/README.md)，[PF-3](protocol-facts.md#pf-3)

## 回滚（Revert）

回滚会终止一次合约调用，撤销这次调用及其子调用造成的状态变化。在原子往返交易中，如果第二次兑换后发现亏损，第一次兑换也会随之回滚。
[第 3 课](../lessons/03-atomic-arb/README.md)

## 往返（Round trip）

往返是先把起始代币换成另一种代币，再换回起始代币。在两个池子的例子中，先比较最后收到的 USDC 和最初投入的 USDC，再扣除 gas 费。
[第 1 课](../lessons/01-two-pool-gap/README.md)，[PF-4](protocol-facts.md#pf-4)

## 买卖价差（Spread）

同一本订单簿里，卖一价减去买一价就是买卖价差。YES/NO 一课先算出 YES 和 NO 的卖一价之和比一套完整份额的价值高出多少，再跟 YES 的买卖价差作比较。
[第 7 课](../lessons/07-yes-no-sum/README.md)，[PF-15](protocol-facts.md#pf-15)

## 储备同步事件（Sync）

`Sync` 是 V2 池对记录更新后储备的事件。按顺序回放这些事件，就能跟踪价差，包括同一区块内两次储备变化之间的价差。
[第 2 课](../lessons/02-gap-over-time/README.md)，[PF-5](protocol-facts.md#pf-5)

## 吃单方（Taker）

吃单方与订单簿里已有的挂单成交。YES/NO 一课按各自的卖一价估算吃单方买入 YES 和 NO 的成本，两笔买入都计入吃单方手续费。
[第 7 课](../lessons/07-yes-no-sum/README.md)，[PF-16](protocol-facts.md#pf-16)

## 虚拟池子（Virtual pool）

虚拟池子是一种数学模型。暂不取整时，它把经过多个恒定乘积池子的整条路线当作一次兑换。搜索环时，先用模型选定投入量，再沿路线计算输出量，每经过一个实际池子都按整数规则取整。
[第 11 课](../lessons/11-three-hop-cycles/README.md)，[PF-4](protocol-facts.md#pf-4)

## 投入量趋于零时的兑换率（Zero-size rate）

投入量趋于零时，每投入一个单位能换回多少，就是这个兑换率。计算时计入兑换手续费，忽略取整和 gas 费。即使池子几乎是空的，兑换率也可能很高。因此课中还分别计算各个环在选定投入量下的收益，并按收益排序。
[第 11 课](../lessons/11-three-hop-cycles/README.md)，[PF-4](protocol-facts.md#pf-4)
