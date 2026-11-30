> 本页译自 [glossary.md](glossary.md)，以英文版为准。

# 术语表（Glossary）

## 套利（Arbitrage）

套利利用价差，在一处低价买入资产，再到另一处以更高的价格卖出。课中以两个池子为例，看价差够不够支付两次兑换的手续费和 gas 费。
[第 1 课](../lessons/01-two-pool-gap/README.md)

## 原子性（Atomicity）

一笔交易的各个步骤要么一起生效，要么全部撤销，这就是原子性。原子套利把各次兑换放在同一笔交易里。本地 fork 测试在一笔亏损的往返交易回滚后，检查交易者的余额和两个池子的储备。
[第 3 课](../lessons/03-atomic-arb/README.md)，[第 30 课](../lessons/30-arbitrage-census-on-base/README.md)，[PF-123](protocol-facts.md#pf-123)

## 基础费（Base fee）

在以太坊上，每用一个单位的执行 gas，就按区块的基础费销毁相应数量的 ETH。第 1 课用这个费率估算一笔交易的 gas 开销，第 5 课则从实际交易中分别算出销毁的 ETH 和付出的小费。
[第 1 课](../lessons/01-two-pool-gap/README.md)，[第 5 课](../lessons/05-paying-for-position/README.md)，[PF-6](protocol-facts.md#pf-6)

## 基点（Basis point (bp)）

一个基点等于一个百分点的百分之一。价差和兑换手续费率都用基点表示，就能直接比较。
[第 1 课](../lessons/01-two-pool-gap/README.md)

## 买一价和卖一价（Best bid and best ask）

买一价是当前买方愿意支付的最高价，卖一价是当前卖方愿意接受的最低价。课中根据每档的挂单量，确定有多少份额可以按该档报价计算。
[第 7 课](../lessons/07-yes-no-sum/README.md)，[PF-14](protocol-facts.md#pf-14)

## 区块构建者（Builder）

区块构建者挑选交易，排好顺序，组成候选区块。第 5 课比较每单位 gas 的优先费与交易在区块中的位置。只知道位置，无法判断由谁排序、谁为这个位置付了款。
[第 5 课](../lessons/05-paying-for-position/README.md)，[PF-11](protocol-facts.md#pf-11)

## 完整份额（Complete set）

把所有可能结果的份额各取一份，就凑成一套完整份额。在二元市场的例子里，先按两侧的卖一价算出买入一份 YES 和一份 NO 的总成本，再与两份合并后能换回的抵押品金额比较。
[第 7 课](../lessons/07-yes-no-sum/README.md)，[PF-13](protocol-facts.md#pf-13)

## 环（Cycle）

环是一条最终换回起始代币的兑换路线，例如 WETH → USDC → DAI → WETH。第 21 和 30 课在单笔交易回执中寻找简单环。沿途每个池子只经过一次，回到起点前也不重复经过同一种代币。中间每一跳收到的数量必须与下一跳投入的数量完全相等，只有一种代币有盈余。
[第 11 课](../lessons/11-three-hop-cycles/README.md)，[第 21 课](../lessons/21-atomic-arbitrage-census/README.md)，[第 30 课](../lessons/30-arbitrage-census-on-base/README.md)，[PF-74](protocol-facts.md#pf-74)，[PF-75](protocol-facts.md#pf-75)

## 深度（Depth）

深度表示价格变动达到给定幅度前能成交多少。订单簿里按卖一价最多能买多少，取决于该档的挂单量。普查池子时，深度小的池子可能显示出很大的价差，实际能买到并从中获利的代币却很少。
[第 7 课](../lessons/07-yes-no-sum/README.md)，[第 9 课](../lessons/09-long-tail-census/README.md)，[PF-14](protocol-facts.md#pf-14)，[PF-4](protocol-facts.md#pf-4)

## 直接付款（Direct payment）

直接付款是指在 gas 费之外转给区块费用接收方的 ETH。第 5 课从接收方的余额变化中扣除优先费和协议提款，再加回接收方自己支付的费用及通过成功的顶层交易转出的 ETH。所得净额也可能包含普通转账。第 34 课则沿调用记录逐笔查找清算交易中的直接付款。
[第 5 课](../lessons/05-paying-for-position/README.md)，[第 34 课](../lessons/34-liquidations/README.md)，[PF-6](protocol-facts.md#pf-6)，[PF-12](protocol-facts.md#pf-12)

## 固定输入与固定输出（Exact input and exact output）

固定输入报价回答“花这么多能买到多少”，固定输出报价回答“要买到这么多得花多少”。第 31 课分别询价，算出在一条链上买入指定数量的 WETH 需要多少 USDC，以及在另一条链上卖出等量 WETH 能收回多少 USDC。
[第 16 课](../lessons/16-v3-against-v2/README.md)，[第 31 课](../lessons/31-gaps-across-chains/README.md)，[PF-59](protocol-facts.md#pf-59)，[PF-187](protocol-facts.md#pf-187)

## 可获利时段（Excursion）

第 2 课按 USDC 的最小单位试算投入量。只要有一个投入量在扣除兑换手续费、两跳分别取整后还有正的毛利，就处于可获利时段。这里尚未扣除 gas 费。同一区块内的两次储备变化就能让机会出现又消失。
[第 2 课](../lessons/02-gap-over-time/README.md)，[PF-4](protocol-facts.md#pf-4)，[PF-5](protocol-facts.md#pf-5)

## 手续费带（Fee band）

手续费带是两个池子相对价格的一段范围。在带内，即使投入量趋近于零，往返兑换扣完两次手续费也没有盈余。边界上恰好保本。即使价格越过边界，交易能赚多少仍受价格冲击、取整和 gas 费影响。
[第 1 课](../lessons/01-two-pool-gap/README.md)，[PF-4](protocol-facts.md#pf-4)，[PF-133](protocol-facts.md#pf-133)

## 费用接收方（Fee recipient）

费用接收方是区块指定的优先费收款地址。第 5 课比较这个地址在区块开始和结束时的余额，并计入它自己支付的费用和通过成功的顶层交易转出的 ETH。
[第 5 课](../lessons/05-paying-for-position/README.md)，[PF-6](protocol-facts.md#pf-6)，[PF-82](protocol-facts.md#pf-82)，[PF-123](protocol-facts.md#pf-123)

## 闪电贷（Flash loan）

闪电贷允许借款人先使用资金，条件是在同一笔交易内归还本金并付清约定的费用。第 26 课在本地 fork 上比较放款方。第 34 课检查哪些清算交易的回执里有放款方的闪电贷事件。有些清算用的是兑换池先转出的代币，池子随后才在回调中收款。
[第 26 课](../lessons/26-flash-loan-providers/README.md)，[第 34 课](../lessons/34-liquidations/README.md)，[PF-104](protocol-facts.md#pf-104)，[PF-280](protocol-facts.md#pf-280)，[PF-281](protocol-facts.md#pf-281)

## 闪电兑换（Flash swap）

闪电兑换允许接收方先使用池子转出的代币，再在同一笔交易内付款。在本地 fork 上，接收方把这些代币拿到第二个池子兑换，用换回的代币向第一个池子结清欠款。
[第 4 课](../lessons/04-flash-swap/README.md)，[PF-9](protocol-facts.md#pf-9)

## 价差越过手续费带的时段（Gap episode）

第 35 课在每次储备更新后检查两个池子的价格比。它一旦越过手续费带，这一时段就开始，首次回到带内或边界时结束。即使取整后最好的报价也只能保本，仍算越界。只改变其中一个池子的价格，就可能让价格比回到带内。
[第 35 课](../lessons/35-how-fast-a-gap-closes/README.md)，[PF-5](protocol-facts.md#pf-5)，[PF-133](protocol-facts.md#pf-133)

## gas（Gas）

gas 衡量执行一笔交易需要做多少工作。第 1 课假设一个 gas 用量，按所选区块的基础费估算成本。第 9 课根据本地 fork 上的一笔对照交易估算用量，用同一数值筛选各个池对。
[第 1 课](../lessons/01-two-pool-gap/README.md)，[第 9 课](../lessons/09-long-tail-census/README.md)，[PF-6](protocol-facts.md#pf-6)

## 毛利（Gross gain）

往返兑换收回的数量比投入多出的部分就是毛利，以赚到的代币计。兑换数量里已经扣了池子的手续费。第 1 课算的是报价。第 30 课跟踪实际兑换，把 WETH 盈余与整笔 Base 交易的费用比较。交易中的其他转账也会影响最后到手的金额。
[第 1 课](../lessons/01-two-pool-gap/README.md)，[第 30 课](../lessons/30-arbitrage-census-on-base/README.md)，[PF-4](protocol-facts.md#pf-4)，[PF-64](protocol-facts.md#pf-64)

## 健康因子（Health factor）

Aave 先按每种资产的清算阈值给抵押品价值加权，再除以借款人的债务价值，得到健康因子。健康因子低于 1 是触发清算的条件之一。第 34 课从清算前一个区块往回数，看有多少个连续区块在结束时该值都低于 1。如果它在同一区块内跌破 1 后又恢复，这种读法就会错过。
[第 34 课](../lessons/34-liquidations/README.md)，[PF-279](protocol-facts.md#pf-279)

## 跳（Hop）

一跳就是沿路线在一个池子里做一次兑换。第 1 课把每一跳的输出取整后作为下一跳的输入。第 11 课的本地 fork 测试逐跳比较要求池子转出的数量和实际到账的数量。
[第 1 课](../lessons/01-two-pool-gap/README.md)，[第 11 课](../lessons/11-three-hop-cycles/README.md)，[PF-4](protocol-facts.md#pf-4)，[PF-7](protocol-facts.md#pf-7)

## 跨链库存套利（Inventory arbitrage across chains）

交易者预先在两条链上备好资产。第 31 课估算在便宜的一侧花 USDC 买 WETH、在较贵的一侧卖出已有 WETH 的收支。两笔兑换可能只成交一边。反复沿同一方向交易会耗尽一侧的 USDC 和另一侧的 WETH。报价没有计入把资金调回去的成本和耗时。
[第 31 课](../lessons/31-gaps-across-chains/README.md)

## 即时流动性（Just-in-time liquidity）

流动性提供者在兑换前不久加入流动性，又在兑换后不久撤出，希望分得手续费。第 33 课按所有者和价格区间识别头寸，从流动性为零时建仓，跟踪到它在同一区块内首次归零。其间必须有一笔同池兑换，发送方与建仓、清仓两笔交易的发送方都不同。课中再重放兑换，检查这笔流动性是否参与了成交。
[第 33 课](../lessons/33-jit-liquidity/README.md)，[PF-270](protocol-facts.md#pf-270)，[PF-271](protocol-facts.md#pf-271)

## L1 数据费（L1 data fee）

Base 将交易数据发布到以太坊主网（L1），为此收取 L1 数据费。第 30 课从回执读取这笔钱，再加上交易在 Base（L2）执行的费用和适用的运营方费用，算出整笔交易的成本。第 31 课给假想交易报价时，数据费取估算值。
[第 17 课](../lessons/17-probes-on-base/README.md)，[第 30 课](../lessons/30-arbitrage-census-on-base/README.md)，[第 31 课](../lessons/31-gaps-across-chains/README.md)，[PF-64](protocol-facts.md#pf-64)，[PF-189](protocol-facts.md#pf-189)

## 清算（Liquidation）

清算时，清算人替借款人偿还符合清算条件的债务，并取得对方的一部分抵押品。第 34 课从 Aave 的清算事件读取实际偿债额和取得的抵押品数量。一笔交易可以包含多次清算，gas 费按整笔交易计算。
[第 34 课](../lessons/34-liquidations/README.md)，[PF-276](protocol-facts.md#pf-276)，[PF-279](protocol-facts.md#pf-279)

## 清算奖励（Liquidation bonus）

清算奖励是清算人取得的抵押品价值超出偿债额的部分。第 34 课用清算所在区块结束时的预言机价格给两边估值，再从抵押品价值中减去债务价值。事件记录的抵押品已扣除协议金库的份额。清算人最终拿到多少，还受 gas 费、直接付款和卖出抵押品时的价格影响。
[第 34 课](../lessons/34-liquidations/README.md)，[PF-277](protocol-facts.md#pf-277)，[PF-278](protocol-facts.md#pf-278)

## 流动性提供者（Liquidity provider）

流动性提供者把代币存入池子供人兑换，可以分得一部分手续费。第 6 课把整个池子的手续费收入与按滞后价格成交所损失的价值作比较。第 33 课追踪单个头寸的流动性参与成交时分得的手续费。
[第 6 课](../lessons/06-pool-vs-exchange/README.md)，[第 33 课](../lessons/33-jit-liquidity/README.md)，[PF-4](protocol-facts.md#pf-4)，[PF-126](protocol-facts.md#pf-126)，[PF-272](protocol-facts.md#pf-272)

## 本地 fork（Local fork）

本地 fork 以选定区块的链上状态为起点运行模拟。第 3 课在 fork 上执行两次兑换。第 10 课每试完一笔交易就恢复初始状态，使各笔候选交易互不影响。
[第 3 课](../lessons/03-atomic-arb/README.md)，[第 10 课](../lessons/10-fork-check/README.md)

## 日志索引（Log index）

日志索引是事件在整个区块所有日志中的位置，从零开始。价差在同一区块内出现又消失时，第 35 课用结束日志的索引减去开始日志的索引，中间其他合约的日志也算在内。跨区块时则取两个区块号之差。这两种距离都无法给出两次事件相隔的秒数。
[第 2 课](../lessons/02-gap-over-time/README.md)，[第 35 课](../lessons/35-how-fast-a-gap-closes/README.md)，[PF-134](protocol-facts.md#pf-134)，[PF-179](protocol-facts.md#pf-179)

## 相对再平衡策略的损失（Loss-versus-rebalancing (LVR)）

池子按滞后价格成交，与按当前市场价做同样的持仓调整相比，少得到的价值就是这项损失。第 12 课在区块开始时检查池价。如果池价在手续费带外，就估算一笔把池价推回带边或刚越过边缘的交易能赚多少。课中也用同一套交易所参考价给池子的实际兑换估值。
[第 12 课](../lessons/12-lvr-by-the-book/README.md)，[PF-4](protocol-facts.md#pf-4)，[PF-84](protocol-facts.md#pf-84)

## 挂单方（Maker）

挂单方把限价单留在订单簿里，等别人来成交。买单限价是愿付的最高价，卖单限价是愿收的最低价。第 32 课每次读到可用的 YES 报价，就按最小下单量模拟挂一笔买单和一笔卖单。
[第 32 课](../lessons/32-resting-orders-on-polymarket/README.md)，[PF-16](protocol-facts.md#pf-16)，[PF-194](protocol-facts.md#pf-194)

## 按参考价估值（Markout）

选定一个时刻，用该时刻的参考价给交易估值，就是 markout。第 6 课采用当时币安最近的收盘价，从池子收到的代币价值中减去付出的代币价值，其中已含兑换手续费。第 32 课的 markout 一列只算从挂单时到后续估值时的中间价变动，上涨对买方有利，下跌对卖方有利。加上挂单时的半价差，才是按后续中间价估算的这笔模拟成交的盈亏。
[第 6 课](../lessons/06-pool-vs-exchange/README.md)，[第 32 课](../lessons/32-resting-orders-on-polymarket/README.md)，[PF-19](protocol-facts.md#pf-19)，[PF-84](protocol-facts.md#pf-84)

## 中间价（Midpoint）

中间价是买一价与卖一价的平均值。两边报价到中间价的距离都是买卖价差的一半，简称半价差。第 32 课先给模拟成交计入挂单时的半价差，再用后续中间价估算这笔买入或卖出到那时的盈亏。
[第 24 课](../lessons/24-near-certain-prices/README.md)，[第 32 课](../lessons/32-resting-orders-on-polymarket/README.md)，[PF-14](protocol-facts.md#pf-14)，[PF-94](protocol-facts.md#pf-94)

## 添加、撤出与领取（Mint, burn and collect）

在 Uniswap V3 中，mint 为头寸添加流动性。burn 撤出流动性时，把应返还的本金记在头寸名下。如果撤出量为零，这次 burn 只更新已有头寸的应收手续费。collect 把可领的代币转出，其中可能既有本金也有手续费。第 33 课从领取额中扣除返还的本金，计算能归到该头寸的手续费。
[第 33 课](../lessons/33-jit-liquidity/README.md)，[PF-270](protocol-facts.md#pf-270)，[PF-271](protocol-facts.md#pf-271)，[PF-272](protocol-facts.md#pf-272)

## 批量读取合约（Multicall3）

Multicall3 能把多次合约读取合并成一次请求。第 1 课用它按同一个区块哈希读取两个池子，第 9 课用同样的方法分批读取普查中的各个池子。
[第 1 课](../lessons/01-two-pool-gap/README.md)，[第 9 课](../lessons/09-long-tail-census/README.md)，[PF-22](protocol-facts.md#pf-22)

## 负风险事件（Negative-risk event）

在 Polymarket 上，一个负风险事件包含多个二元市场，其中恰好有一个结果会胜出。一个结果的 NO 份额可以换成其余各结果的 YES 份额。第 8 课估算卖出所得时假设转换不扣费。估算买入成本时，只选结果名单固定、且每个仍可能胜出的结果都有卖价的事件。
[第 8 课](../lessons/08-outcome-sum/README.md)，[PF-17](protocol-facts.md#pf-17)，[PF-40](protocol-facts.md#pf-40)

## 订单簿（Order book）

订单簿列出买卖双方挂单的价格和数量。第 7 课比较 YES 和 NO 两边的盘口时，要求两边都有非空的状态哈希，而且最后一次变动的时间戳相同。
[第 7 课](../lessons/07-yes-no-sum/README.md)，[PF-14](protocol-facts.md#pf-14)

## 固定区块（Pinned block）

固定区块就是选定同一个链上状态，供一次比较中的各次读取使用。第 1 课按区块哈希读取，因为链重组可能替换同一高度上的区块。第 31 课按同一个目标时刻在每条链上各选一个区块，再按各自的区块哈希读取池子。
[第 1 课](../lessons/01-two-pool-gap/README.md)，[第 31 课](../lessons/31-gaps-across-chains/README.md)，[PF-200](protocol-facts.md#pf-200)

## 价格冲击（Price impact）

兑换会消耗当前价位的流动性，推动池子价格变化。因此，大额兑换的平均成交价可能比小额兑换差。第 31 课在每条链上按固定的 WETH 数量报价，估算这一规模下买入需要多少 USDC、卖出又能换回多少 USDC。
[第 1 课](../lessons/01-two-pool-gap/README.md)，[第 31 课](../lessons/31-gaps-across-chains/README.md)，[PF-4](protocol-facts.md#pf-4)，[PF-59](protocol-facts.md#pf-59)

## 价格预言机（Price oracle）

价格预言机向协议提供资产估值用的参考价格。第 34 课读取 Aave 预言机在清算所在区块结束时的价格。从清算执行到区块结束，预言机价格可能已经变动，卖出抵押品时的成交价也可能不同。
[第 34 课](../lessons/34-liquidations/README.md)，[PF-278](protocol-facts.md#pf-278)

## 优先费（Priority fee）

在以太坊上，执行 gas 的实际单价超出基础费的部分按用量付给区块的费用接收方，这笔钱就是优先费，也叫小费。第 1 课估算报价时假设优先费为零，第 5 课比较每单位 gas 的优先费与交易在区块中的位置。
[第 1 课](../lessons/01-two-pool-gap/README.md)，[第 5 课](../lessons/05-paying-for-position/README.md)，[PF-6](protocol-facts.md#pf-6)

## 探测合约（Probe）

探测合约是个小型测试合约，在本地 fork 上分别执行买入和卖出。它记录要求转出多少代币，以及接收方池子的余额实际变了多少，读者据此就能看出哪一步的结果与预测不符。
[第 10 课](../lessons/10-fork-check/README.md)，[PF-23](protocol-facts.md#pf-23)

## 排队位置（Queue position）

排队位置反映同一价位上排在这笔订单前面的挂单总量。Polymarket 的公开订单簿只显示每档的总量。如果成交价刚好触及模拟订单的限价，排在前面的挂单就可能已经用完这笔成交量。
[第 32 课](../lessons/32-resting-orders-on-polymarket/README.md)，[PF-193](protocol-facts.md#pf-193)

## 储备（Reserves）

储备是池子记录的各代币数量，用于计算兑换价格。第 1 课用两个 V2 池子的储备估算一次往返能换回多少。第 10 课把池子记录的数量与各代币合约报告的池子余额作比较。
[第 1 课](../lessons/01-two-pool-gap/README.md)，[第 10 课](../lessons/10-fork-check/README.md)，[PF-3](protocol-facts.md#pf-3)

## 回滚（Revert）

回滚会终止一次合约调用，撤销这次调用及其子调用造成的状态变化。第 3 课中，如果第二次兑换收回的代币只够保本或出现亏损，整笔往返就会回滚，第一次兑换也随之撤销。
[第 3 课](../lessons/03-atomic-arb/README.md)，[PF-123](protocol-facts.md#pf-123)

## 往返（Round trip）

往返是先把起始代币换成另一种代币，再换回起始代币。在两个池子的例子中，先比较最后收到的 USDC 和最初投入的 USDC，再扣除 gas 费。
[第 1 课](../lessons/01-two-pool-gap/README.md)，[PF-4](protocol-facts.md#pf-4)

## 夹击交易（Sandwich）

夹击交易中，交易者在别人的兑换前建立头寸，再在其后反向交易，利用中间那笔兑换造成的价格变化获利。第 21 和 30 课在同一区块的回执中筛查这种模式，以免把收尾交易的收益单独算作一次套利。
[第 21 课](../lessons/21-atomic-arbitrage-census/README.md)，[第 30 课](../lessons/30-arbitrage-census-on-base/README.md)

## 买卖价差（Spread）

同一本订单簿里，卖一价减去买一价就是买卖价差。YES/NO 一课先算出 YES 和 NO 的卖一价之和比一套完整份额的价值高出多少，再跟 YES 的买卖价差作比较。
[第 7 课](../lessons/07-yes-no-sum/README.md)，[PF-15](protocol-facts.md#pf-15)

## 储备同步事件（Sync）

`Sync` 是 V2 池对记录更新后储备的事件。按顺序回放这些事件，就能跟踪价差，包括同一区块内两次储备变化之间的价差。
[第 2 课](../lessons/02-gap-over-time/README.md)，[PF-5](protocol-facts.md#pf-5)

## 吃单方（Taker）

吃单方与订单簿里已有的挂单成交。第 7 课在 YES 和 NO 的卖一档都有足够份额、且已知费率时，按两侧的卖一价估算买入成本，两笔买入都计入吃单方手续费。
[第 7 课](../lessons/07-yes-no-sum/README.md)，[PF-16](protocol-facts.md#pf-16)

## 价格刻度区间（Tick range）

在 Uniswap V3 中，每个价格刻度（tick）对应一个价位。流动性提供者为头寸选择上下两个刻度。池子的当前刻度大于等于下界、且小于上界时，这个头寸的流动性参与兑换。一笔兑换可以跨过多个区间，各段可用的流动性可能不同。
[第 16 课](../lessons/16-v3-against-v2/README.md)，[第 33 课](../lessons/33-jit-liquidity/README.md)，[PF-56](protocol-facts.md#pf-56)，[PF-58](protocol-facts.md#pf-58)，[PF-270](protocol-facts.md#pf-270)

## 穿过限价成交（Trade-through）

第 32 课推定挂单成交时，要求一笔 YES 成交的数量足以覆盖整笔模拟订单，而且吃单卖出的价格低于挂单买价，或吃单买入的价格高于挂单卖价。成交发生和收到成交消息都必须在挂单有效期间。模拟成交按挂单方的限价记账。
[第 32 课](../lessons/32-resting-orders-on-polymarket/README.md)，[PF-193](protocol-facts.md#pf-193)

## 交易回执（Transaction receipt）

交易回执记录一笔已打包交易的执行结果、gas 用量和执行期间发出的事件。第 2 课用回执计算价差出现和消失时两笔交易各自的费用。第 30 课沿同一份成功回执里的兑换事件追踪代币流向，判断交易是否构成原子套利环。
[第 2 课](../lessons/02-gap-over-time/README.md)，[第 30 课](../lessons/30-arbitrage-census-on-base/README.md)，[PF-6](protocol-facts.md#pf-6)，[PF-82](protocol-facts.md#pf-82)，[PF-123](protocol-facts.md#pf-123)

## 虚拟池子（Virtual pool）

虚拟池子是一种数学模型。暂不取整时，它把经过多个恒定乘积池子的整条路线当作一次兑换。搜索环时，先从模型算出的最佳投入量出发，再试几个以最小单位计的整数投入量，每一跳的输出都按实际池子的规则向下取整。
[第 11 课](../lessons/11-three-hop-cycles/README.md)，[PF-4](protocol-facts.md#pf-4)

## 投入量趋于零时的兑换率（Zero-size rate）

投入量趋于零时，每投入一个单位能换回多少，就是这个兑换率。计算时计入兑换手续费，忽略取整和 gas 费。第 11 课还用整数投入量报价，看路线在现有深度下能赚多少。第 31 课计算跨链边际收益率时，在每个兑换方向上取最先遇到流动性时的价格。
[第 11 课](../lessons/11-three-hop-cycles/README.md)，[第 31 课](../lessons/31-gaps-across-chains/README.md)，[PF-4](protocol-facts.md#pf-4)，[PF-290](protocol-facts.md#pf-290)
