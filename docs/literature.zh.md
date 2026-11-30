# 链上套利的价差由谁赚走？

> 这份文献笔记编于 2026-11-27。2026-11-30 已对照第 1 至 32 课当前的英文 README，逐项核对本文引用的课程观测。文中的证据标签标明哪些文献数字已与原始出处核对。[English version](literature.md)

**证据标签怎么读。**「已核对」表示在所引来源中找到了数字及其适用范围。「仅摘要」「搜索摘要」说明原笔记读到了哪一层材料。「厂商」「从业者」标明测量出自谁手。「推算」表示根据来源中的数字做了计算或推断。标签管同一句或同组数字。其余引自原笔记所读论文全文的数字统一标作**未核对**，除非另有说明。导言和对照表沿用相应正文的标签和时间窗口。此次抽查核实的是来源所报告的结果。

这份调查涵盖五种场景。在原子环形套利中，搜索者先用接近零交易量的汇率找候选环，再用一维搜索或 Uniswap V2 公式定规模，最后模拟执行。Goldphish 对 2020 年 2 月至 2022 年 7 月的研究中，模型收入超过 1 ETH 的 2,062 万个候选，只有 0.51% 在链的本地分叉（fork）上执行成功。[McLaughlin, Kruegel & Vigna](https://www.usenix.org/system/files/usenixsecurity23-mclaughlin.pdf)

谁能决定交易顺序，会影响收入最后归谁。Chi 等人统计了通过私有通道提取 MEV（最大可提取价值）的交易，包括套利和三明治交易。按笔算，搜索者留下的收入比例中位数从 Flashbots 时期的 6.7% 降到样本截至 2023 年 8 月的提议者与构建者分离（PBS）时期的 1.9%。另一份覆盖约 2023 全年的成功套利样本，把收入和利润分别按美元加总，得到 23.5% 的留存比例（推算）。少数高利润交易能抵过许多竞争激烈的小交易。在走量型和混合型策略的尾部合约里，每笔利润中位数约为 0.02 至 1 美元，留存比例约 1%。所引研究没有测出新参与者拿约 1,000 美元入场、扣除成本后能赚多少。[Chi et al.](https://arxiv.org/abs/2405.17944) · [Sarenche & Liu](https://drops.dagstuhl.de/storage/00lipics/lipics-vol395-aft2026/LIPIcs.AFT.2026.21/LIPIcs.AFT.2026.21.pdf)

在中心化交易所（CEX）与去中心化交易所（DEX）的池子之间，Wu 等人估算 2023 年 8 月至 2025 年 3 月收入为 2.338 亿美元。从 2025 年初到样本截止的 3 月 8 日，三家机构占成交量和提取价值约九成。Dencun 之后，低廉的尝试成本让一些二层网络（rollup）上的搜索者能反复探测池子，每笔成功交易只有几美分到约 1 美元。此后的费用下限、Timeboost 和 Flashblocks 改变了尝试成本或排序能带来的优势。[Wu et al.](https://arxiv.org/abs/2507.13023) · [Solmaz et al.](https://arxiv.org/html/2506.14768v2)

在 Polymarket，Saguillo 等人的约 4,000 万美元来自 2024 年 4 月至 2025 年 4 月结算的市场，他们把同一地址约一小时内的成交归在一起。Cheng 等人看的是盘口，在 2026 年一个月的约 7,500 万个 NBA 盘口快照里，只有 7 次单市场机会。 [Saguillo et al.](https://arxiv.org/html/2508.03474v1) · [Cheng et al.](https://arxiv.org/html/2605.00864v1)

仓库课程也从报价追到成交。按储备报价有利可图的往返，代币到了第二个池子可能就会亏损。两个市场的组合即使报价低于一美元，只要结算规则不同，两边都可能不兑付。 [第 10 课](../lessons/10-fork-check/) · [第 25 课](../lessons/25-same-event-two-venues/)

## 原子环形套利，从报价筛选到分叉执行

### 负环筛出候选，池子深度影响利润

文献中的图算法都从交易量趋于零时的汇率出发，给每条边赋权 `−log(汇率)`。有些模型计入手续费。DeFiPoser-ARB 用现货汇率建图，用 Bellman–Ford–Moore 找到负环，再逐步加大输入，直到模型收入不再增长。图中有 25 种资产、94 条边。在区块 9,100,000–10,050,000（2019 年 12 月至 2020 年 5 月）上回放，它找到 2,709 个策略，合计约 4,103 ETH。平均每个区块算 6.43 秒，当时的平均出块间隔是 13.5 秒（已核对）。[DeFiPoser](https://arxiv.org/abs/2103.02228)

Goldphish 直接枚举环。它用事件日志更新池子，只重算含有上一块发生变动的池子的两池环和三池环。先用 1e−8 WETH 绕一圈，返回更少就丢弃，再用二分法找边际回报等于 1 的输入量。在其 2020–2022 年的基准测试中，DeFiPoser 式线性搜索的耗时是它的 44 倍（已核对）。[Goldphish](https://www.usenix.org/system/files/usenixsecurity23-mclaughlin.pdf)

Zhang 等人把手续费放进边权 `−log((1−λ)·r_j/r_i)`，在线图上运行改造过的 Bellman–Ford 算法（MMBF）。2020 年 9 月至 2023 年 10 月的 Uniswap V2 日快照各含 100 种代币、约 400 个池子。模型找出 23,868 条在 gas 前潜在利润超过 1,000 美元的路径。在它检出的所有路径中，最常见的长度是 7 至 11 跳（已核对）。[Zhang et al. 2024a](https://arxiv.org/abs/2406.16573)

这些边权都没有计入深度或 gas。对 V2 式恒定乘积环，gas 前的最大模型利润为 `(a/r)·(√ρ − 1)²`。ρ 是沿环含手续费的边际汇率之积，a 是虚拟池的输入侧储备。这个式子由下文 Wang 等人的公式推算而来。在汇率偏离程度相同时，利润与深度成正比。

在区块 26527857，1,264 对 WETH 池的价差中位数为 954 bps。764 对池子的往返报价有毛利，其中 735 对低于固定的 gas 成本估算。这 735 对的毛利合计为 0.83131 USDC。 [第 9 课](../lessons/09-long-tail-census/)

两项后续路由研究把交易规模放进搜索。Zhang 等人（2025）在线图上传播给定输入的实际输出。ORDER 用汇率和容量构成的阶梯描述每条边。两者处理的都是起点到终点的路由。RICH 证明，判断是否存在恰好 k 跳、总权重低于阈值的简单环是 NP-complete 问题，实际搜索可以通过限制跳数控制规模。[Zhang et al. 2025](https://arxiv.org/abs/2504.15809) · [ORDER](https://raw.githubusercontent.com/Xtra-Computing/ORDER/main/technical_report/ORDER_Technique_Report.pdf) · [RICH](https://www.vldb.org/pvldb/vol18/p4081-luo.pdf)

### 把 n 跳恒定乘积环折成一个虚拟池

Wang、Chen、Deng、Wattenhofer 等人给出了最优输入的闭式。记 `a_{i,j}` 为代币 i 在它与代币 j 共用池中的储备，`r = r₁·r₂`。Uniswap V2 的参数为 r₁ = 0.997、r₂ = 1。将 Algorithm 1 与论文中闭合环路的最后一次兑换合在一起，可按下式计算。[Wang et al. 2021](https://arxiv.org/abs/2105.02784) · [PF-4](protocol-facts.md#pf-4)

```text
x, y = a₁₂, a₂₁
for i = 2 … n−1:
    d = a_{i,i+1} + r·y
    x, y = x·a_{i,i+1}/d, r·y·a_{i+1,i}/d
d = aₙ₁ + r·y
a, a′ = x·aₙ₁/d, r·y·a₁ₙ/d
δ_opt = (√(r·a′·a) − a) / r₁
```

Theorem 1 给出了正输入能产生收益的条件。沿环方向的储备比之积须大于 `1/(r₁ⁿ·r₂ⁿ)`，此时反向没有套利。Engel 和 Herlihy 证明，两个恒定乘积市场串联后的不变量通常不再具有 `x·y = k` 的形式。这里经复合后保持形式的是 V2 的输入输出关系 `r·E₁·δ/(E₀ + r·δ)`。[Wang et al. 2021](https://arxiv.org/abs/2105.02784) · [Engel & Herlihy](https://arxiv.org/abs/2106.00083)

闭式是在实数上推导的。V2 每跳向下取整，几个不同的整数输入可能换回相同数量的中间代币。amm-arb 做连续搜索后会逐个检查附近的整数。转账扣费会破坏上述递推。Goldphish 在每跳乘以代币特定的系数 `f_α` 来模拟扣费。 [amm-arb](https://github.com/PDiTO/amm-arb) · [Goldphish](https://www.usenix.org/system/files/usenixsecurity23-mclaughlin.pdf)

在区块 26527187 的本地分叉上，一笔 5 WETH 的卖单拉开了价差。按两池的整数公式报价，预期毛利与交易者实际增加的余额同为 0.320685892563254695 WETH。分别按选定投入量的 90% 和 110% 交易，收益都较低。测试在读过储备和余额后，测得辅助函数调用用了 156,185 gas，没有记录独立交易的收据。 [第 3 课](../lessons/03-atomic-arb/)

### 凸优化求出一组价格，固定 gas 成本使问题变难

Angeris、Chitra、Evans 和 Boyd（EC 2022）把凹不变量 AMM 网络上的路由写成凸规划。它最大化 `U(Ψ)`，满足净交易 `Ψ = Σ_i A_i(Λ_i − Δ_i)` 和各池的不变量约束 `φ_i(R_i + γ_i Δ_i − Λ_i) ≥ φ_i(R_i)`。最优解可以让资金分流到多个池，单个环是其中一种取法。无套利要求存在一组全局价格 g，落在每个池子的手续费带内，即 `γ_i λ_i P_i ≤ A_iᵀ g ≤ λ_i P_i`。 [Angeris et al.](https://arxiv.org/abs/2204.05238)

在区块 26527856，两个 WETH/USDC 池的价差为 9.11 bps。单是抵消两次兑换费，价差就要达到约 60.27 bps，价格冲击还会影响实际收益。两池的报价可以相距更远。 [第 1 课](../lessons/01-two-pool-gap/)

Diamandis、Resnick、Chitra 和 Angeris（FC 2023）求解对偶问题。每种代币对应一个价格 ν，目标为 `g(ν) = Ū(ν) + Σ_i arb_i(A_iᵀ ν)`。每个池子只需求出面对这组价格时自己的最优交易。对指定方向有利可图的 V2 池，最优输入量是 `δ = (√(γ R₁ R₂ ν₂/ν₁) − R₁)/γ`。各代币的净流量给出梯度，再用 L-BFGS-B 迭代。价格比落在本池买卖价带内的池子可直接跳过。[Diamandis et al.](https://arxiv.org/abs/2302.04938)

每启用一个池子就要付一笔固定成本，问题随之变成混合整数凸规划。Angeris 等人建议在池子少于约十个时穷举 2ᵐ 个启用组合，或先松弛再取整。Xi 和 Moallemi 指出一般的含 gas 问题是 NP-hard。他们对同一交易对的 4 个池子穷举了 15 个非空子集。在 2024 年 3 月至 2025 年 7 月约 298 万笔 WETH–USDC 兑换中，用落后一个区块的状态优化路由，两个基准下的损失分别约为 1.29 和 1.78 bps（笔数、损失已核对）。[Angeris et al.](https://arxiv.org/abs/2204.05238) · [Xi & Moallemi](https://arxiv.org/abs/2607.20762)

在 PRIME 的基准测试中，Gurobi 求解二阶锥松弛在约 20 个池子时用 0.1 秒，约 100 个池子时用 1 秒。Zhang 等人比较了 2023 年 9 月 1 日 Uniswap V2 快照中的 123 个三角环。凸规划允许利润留在多个代币中。以每个代币为起点各算一次再取最优，结果几乎一样。对 10 跳环，后一种方法只要毫秒，凸规划要几秒。本综述未找到同时计入 gas 和 V3 tick 的主网全图凸优化结果，也未找到凸路由器的链上实收利润。Diamandis 等人的实验使用合成池子，绝对求解时间只在图中给出。[PRIME](https://arxiv.org/abs/2603.08337) · [Zhang et al. 2024b](https://arxiv.org/abs/2406.16600) · [Diamandis et al.](https://arxiv.org/abs/2302.04938)

在区块 26,527,857，对筛出的 465 个 V2 池联立求价，所得路线用了 26 个池。按整数重放，比每一步都选当时毛利最高的环路多赚 503,812,604,846 wei，距毛利上界还差 11,030 wei。重放按储备计算，未计 gas，也未检验代币能否实际到账。 [第 15 课](../lessons/15-routing-by-prices/)

### 处理 V3 tick 的三种方法

文献给出了替代恒定乘积环闭式的三种办法。对于给定参考价格的单个池子，各 tick 的有效价格区间互不相交。对排好序的 s 个区间做二分搜索，就能在 O(log s) 时间内找到参考价所在的区间。用闭式求解区间内的交易量，一侧的区间全部耗尽，另一侧不动。这样可在对偶优化的每次迭代中求出单池最优交易。[Diamandis et al.](https://arxiv.org/abs/2302.04938)

对于路径已经确定的环，可以在逐 tick 的精确兑换模拟外面套一维搜索。Goldphish 对边际回报做二分。Wachter 在 ETH Zürich 的论文用三分搜索。amm-arb 移植 v3-core 后，用 2 的幂次定区间，再做黄金分割搜索和最后几档整数检查。连续模型的依据是利润曲线只有一个峰，MEVisor 画出了七条实际路径的曲线（已核对）。逐跳取整时仍需检查峰值附近的整数。[Goldphish](https://www.usenix.org/system/files/usenixsecurity23-mclaughlin.pdf) · [Wachter 2022](https://pub.tik.ee.ethz.ch/students/2022-FS/BA-2022-03.pdf) · [amm-arb](https://github.com/PDiTO/amm-arb) · [MEVisor](https://www.ndss-symposium.org/wp-content/uploads/2026-f93-paper.pdf)

Bancor 的边际价格法把每个 tick 区间当成一条独立的杠杆化恒定乘积曲线，为每种代币求一个价格。作者报告其方法最快比 CVXPY 快 200 倍，而凸规划在一些窄区间市场会不收敛。对 Curve StableSwap，所查文献一般采用凹函数建模或模拟。对于带任意 hook 的 V4 池子，文献给出的通用方法是 EVM 模拟。[Loesch & Richardson](https://arxiv.org/abs/2502.08258)

在区块 19000000，六次 V3 报价的输出量和结束价格都与 QuoterV2 完全吻合，其中输入 1,000,000 USDC 的兑换越过了三个已初始化的 tick。在这一交易对和费率档，与 V2 往返的两个方向都是输入 0 USDC 最优。 [第 16 课](../lessons/16-v3-against-v2/)

在区块 16805001，StableSwap 的 18 个整数报价都与 Curve 3pool 合约的报价吻合到最小单位。用 USDC 买 DAI，两池费前边际报价相差 31.06521 bps，低于先走 Curve 的往返抵消费用所需的 31.09338 bps，两个方向的最大毛利都是 0 USDC。 [第 29 课](../lessons/29-stableswap-against-v2/)

### 扩大搜索范围的方法

SMT 求解、黑盒优化和 GPU 遗传搜索可以涵盖更多策略，包括多笔交易的 bundle 和借贷协议。在纯环形套利上，所查工作没有给出优于枚举加一维定规模的实测结果。对区块 9,100,000–10,050,000 的回放中，DeFiPoser 的 ARB 版本约有 4,103 ETH，SMT 版本有 1,552 ETH。作者称，经过具体执行验证的 SMT 收入约占 Z3 估算收入的 40%（已核对）。这些是历史回放。所查论文未报告其系统的链上实收利润。[DeFiPoser](https://arxiv.org/abs/2103.02228)

### 用事件更新池子，再验证执行结果

常见实现把池子状态放在内存中，由事件日志更新。它预先按池子为经过 WETH 的短环建立索引。池子一变，只重算受影响的路径，先用接近零的输入过滤，再定规模，最后在分叉或 revm 中执行。amm-arb 的局部基准显示，原生实现的 V2 `getAmountOut` 约需 102 纳秒。V3 兑换不跨 tick 时需 0.88 微秒，跨 136 个 tick 时需 73 微秒。项目拟合的 gas 模型为固定 67k，每个 V2 跳另加 47k，每个 V3 跳另加 82k。[amm-arb](https://github.com/PDiTO/amm-arb)

一项从业者测试连续做 100 次 V3 报价，本地节点 `eth_call` 用时 89 毫秒，托管 RPC 用时 4,390 毫秒，revm 加自定义报价合约用时 19 毫秒。一项采用 2026 年 3 月 Polygon 数据的研究将套利归因到触发它的事件，边际价格系数法每个事件耗时 0.8 毫秒，完整模拟耗时 12.3 毫秒（已核对）。本综述未找到从事件更新到环路定规模、执行验证的全程从业者计时。[hotpath.rs](https://hotpath.rs/blog/revm-alloy-anvil-arbitrage) · [Seoev et al.](https://arxiv.org/abs/2604.27979)

### 成交的环以两池和三池为主

McLaughlin、Kruegel 和 Vigna 统计了 2020 年 2 月 28 日至 2022 年 7 月 10 日以太坊约 380 万笔单环套利。用 2 个交易所合约的占 47.3%，3 个占 43.7%，4 个占 7.4%，5 个及以上占 1.6%。在 92.4% 的交易中，WETH 是获取利润的代币（已核对）。Qin 等人在 2018 年 12 月至 2021 年 8 月的样本中测到 40.0% 涉及两个市场，50.8% 涉及三个（已核对）。Wang 等人观察到，2020 年 5 月至 2021 年 4 月 Uniswap V2 内部已成交的环约 85% 长度为三（已核对）。在这一家交易所内，每对代币只有一个池子，环至少要经过三个池子。[Goldphish](https://www.usenix.org/system/files/usenixsecurity23-mclaughlin.pdf) · [Qin et al.](https://arxiv.org/abs/2101.05511) · [Wang et al. 2021](https://arxiv.org/abs/2105.02784)

MEVisor 在 2025 年上半年的 30,646 笔套利中发现，82.21% 涉及少于三家 DEX（已核对）。本综述未能确定作者是按交易所品牌还是池子合约计数，因此无法从该比较确认环路在变短。省略 gas 的模型常找到 7 至 11 跳的长路径。每多一跳就多一笔 gas，也多一个执行可能失败的环节。 [MEVisor](https://www.ndss-symposium.org/wp-content/uploads/2026-f93-paper.pdf)

### 哪些环路报价能在分叉上执行？

在 2020 年 2 月至 2022 年 7 月的研究窗口中，Goldphish 对 94,495 个池子建模，共记录 45.8 亿个候选。在模型收入超过 1 ETH 的 2,062 万个候选中，106,139 个（0.51%）在私有分叉上成功执行。代币回退占全部大额候选的 54.8%，不受交易所支持的代币占 42.8%。另取随机抽出的 30 天，所有规模的候选中有 94.3% 能执行。扣除 gas 后，有利润的候选数减少约 99%。把可执行的大额候选按连续区块归组，从利润峰值起算，机会窗口中位数为 1 个区块，75 分位为 4 个，95 分位为 548 个（已核对）。 Goldphish 覆盖了六类 AMM。 [Goldphish](https://www.usenix.org/system/files/usenixsecurity23-mclaughlin.pdf)

在区块 26527857，SushiSwap 和 Uniswap V2 有 29 对池子的报价超过固定的 gas 估算。回放旧区块 26499575 时，多试几种整数输入后，有毛利的报价从 706 个增至 742 个，超过该块 gas 估算的仍是原来的 28 个。最后一次写入储备的时间不能确定价差从何时开始。 [第 9 课](../lessons/09-long-tail-census/)

在区块 26527251 的本地分叉上，29 个两池候选在执行前都复现了筛选时的储备报价。按记录的金额执行，21 笔在买入时回滚，2 笔在卖出时回滚。完成往返的 6 笔全部亏损，扣除 gas 前 WETH 余额合计变动 -0.000682714027822631。课程没有逐笔测量 gas。 [第 10 课](../lessons/10-fork-check/)

在区块 26527920，以 WETH 起止的三池环路中，2,483 条按试过的整数输入报价有毛利，20 条超过 gas 估算。这 20 条按保存的金额执行，16 条回退，4 条完成但亏损。按零输入时的边际汇率排序，预期毛利最大的路线排第 422。 [第 11 课](../lessons/11-three-hop-cycles/)

amm-arb 的模型给出 67k + 2×47k = 161k gas（推算），其对交易基础开销的处理未说明。 [amm-arb](https://github.com/PDiTO/amm-arb)

第 3 课撤回了用测试内部计数推算整笔交易 gas 的结果。第 28 课在区块 26,499,325 的本地分叉上读取了独立交易的回执。模拟卖单拉开价差后，基准合约用 1 WETH 往返，回执计费 152,974 gas，已计入交易固有开销和退款。 [第 28 课](../lessons/28-gas-of-a-round-trip/) · [勘误记录](corrections.md)

对约有 1,000 美元的参与者，定规模的方法是公开的，闪电兑换可以为两腿提供本金。2020 年 5 月 4 日至 2022 年 3 月 23 日，Weintraub 等人识别出 3,462,678 笔已执行套利，其中 10,155 笔使用闪电贷，占 0.29%（已核对）。Goldphish 的收入中位数 0.03 ETH 衡量的是扣执行费用前的收益。仅凭这个数看不出交易本金，也无法解释使用闪电贷的比例为何很小。 [Weintraub et al.](https://arxiv.org/abs/2206.04185) · [Goldphish](https://www.usenix.org/system/files/usenixsecurity23-mclaughlin.pdf)

在区块 26527219 的分叉上，从模拟卖单成交后的同一组储备出发，自有资金与闪电兑换两种方式的毛利同为 0.320952741832085754 WETH。闪电兑换无需交易者垫付兑换本金，普通交易仍需有人支付 gas。 [第 4 课](../lessons/04-flash-swap/)

在区块 26527187 的分叉上，同样的交易规模，Aave 另收 5 bps 借款费，Balancer 和 Uniswap 闪电兑换没有额外借款费。把模拟卖单缩小到 2.5 WETH 后，Aave 的借款费就超过了往返毛利，Balancer 路线仍能还款。 [第 26 课](../lessons/26-flash-loan-providers/)

## 以太坊主网私有订单流中的利润率

### 识别已执行套利的三种方法

Qin、Zhou 和 Gervais（S&P 2022）筛出同一笔交易内多次兑换首尾成环的记录。2018 年 12 月至 2021 年 8 月，他们测得 1,151,448 笔套利，利润约 2.77 亿美元，涉及 6,753 个地址和 2,016 个合约（已核对）。McLaughlin 等人从 ERC-20 转账事件推断交易所，再用 Johnson 算法在代币图上找环。2020 年 2 月至 2022 年 7 月的样本有约 380 万笔套利、3.21 亿美元利润。人工抽查的 100 笔中有 93 笔完全识别正确。如把 63,257 笔三明治交易的收尾腿算作套利，表观套利利润会虚高 52 亿美元（已核对）。[Qin et al.](https://arxiv.org/abs/2101.05511) · [Goldphish](https://www.usenix.org/system/files/usenixsecurity23-mclaughlin.pdf)

Chi、He、Hu 和 Wang 用净余额变化识别利润，截至 2023 年 8 月共检出 6,331,851 笔套利。在与旧方法重叠的样本中，论文把仅由新方法识别的交易中的约 15%，归因于旧方法对代币数量、交易顺序的两条规则（已核对）。本综述未找到覆盖 2024–2026 年、可作比较的同行评议总量。Bitquery 披露其写作使用过 AI 工具，并自行定义了可信交易的筛选规则。按该报告，以太坊年度套利盈余在 2021 年为 6.55 亿美元，2023 年为 8,600 万美元，2025 年为 3,050 万美元。比较 2021 年和 2026 年前八个月，单笔盈余从 320.47 美元降到 7.74 美元，最忙月份的执行合约数从 592 个升到 919 个（厂商，已核对报告）。[Chi et al.](https://arxiv.org/abs/2405.17944) · [Bitquery](https://bitquery.io/investigations/crypto-arbitrage-69-cents)

在区块 26,527,839–26,527,888，按兑换金额核对 13,068 份回执，找到 10 个简单环路。其中 7 笔经过两个池，3 笔经过三个池。以 WETH 计的盈余有 8 笔超过各自的交易执行费，1 笔低于执行费。余下 1 笔的盈余为 0.107990 USDT。回执无法确定各笔交易另付了多少直接转账。 [第 21 课](../lessons/21-atomic-arbitrage-census/)

### 每笔交易的利润占收入多少

在 Goldphish 的 WETH 计价样本（2020 年 2 月至 2022 年 7 月）中，单笔收入中位数为 0.030 ETH，利润中位数为 0.007 ETH，逐笔利润除以收入的中位数为 28.34%。经 Flashbots 的交易，三项中位数分别为 0.021 ETH、0.002 ETH 和 7.6%。不经 Flashbots 的交易，利润占收入的中位数为 42.39%。费用包括直接转给出块方的 ETH（已核对）。[Goldphish](https://www.usenix.org/system/files/usenixsecurity23-mclaughlin.pdf)

Chi 等人把套利与三明治交易合在一起统计。Flashbots 阶段，来自公开 mempool 和私有通道的 MEV 活动，其利润占收入的中位数分别为 47.1% 和 6.7%。在截至 2023 年 8 月的 PBS 阶段，分别为 66.6% 和 1.9%。同期，来自 mempool 的 MEV 活动从 37.1% 降至 4.7%（已核对）。两个阶段私有通道的中位数取整后约为 2%–7%。Frontier Research 估计，2023 年第一季度原子套利出价给验证者的部分占收入的 91%–99%（从业者，已核对）。[Chi et al.](https://arxiv.org/abs/2405.17944) · [Frontier Research](https://frontier.tech/a-tale-of-two-arbitrages)

按美元加总，权重就变了。Piet 等人在 2022 年 2 月的 12 天观测中发现，扣除销毁费用后，矿工获得套利利润总额的 55.7%（已核对）。Sarenche 和 Liu 使用的 Luo 等人数据覆盖区块 16,308,203–18,908,892，约为 2023 全年。577,264 笔成功交易产生 3,779 万美元收入、888 万美元利润（已核对），合计留存 23.5%（推算）。Bitquery 对截至 2026 年 8 月 29 日的 30 天给出的拆分是出块方 49.3%、销毁 9.4%、机器人所有者留存 41.3%（厂商，已核对）。少量高毛利交易就能把总额留存比例拉高到逐笔中位数之上。数据看不到每笔交易有哪些对手出价。[Piet et al.](https://arxiv.org/abs/2203.15930) · [Sarenche & Liu](https://drops.dagstuhl.de/storage/00lipics/lipics-vol395-aft2026/LIPIcs.AFT.2026.21/LIPIcs.AFT.2026.21.pdf) · [Bitquery](https://bitquery.io/investigations/crypto-arbitrage-69-cents)

### 每类策略的大部分利润集中在少数合约

Sarenche 和 Liu 将同一段 2023 年区块中的 855 个合约按策略分类。每类都有 9 至 26 个头部合约拿走约六成的该类利润。88 个走量型合约做了 510,620 笔交易，占全部利润的 73.57%。其中，11 个头部合约拿到该类利润的 61.65%，每笔利润中位数 128.11 美元，利润占收入的中位数 17.67%。58 个尾部合约做了 357,336 笔，两项中位数为 1.04 美元和 1.26%。693 个混合型合约中，616 个尾部合约对应 0.02 美元和 1.11%。74 个追求高毛利的合约只做了 3,323 笔，其中 48 个尾部合约对应 274.35 美元和 35.66%（已核对论文表 3 和表 4）。[Sarenche & Liu](https://drops.dagstuhl.de/storage/00lipics/lipics-vol395-aft2026/LIPIcs.AFT.2026.21/LIPIcs.AFT.2026.21.pdf)

只有追求高毛利的那一类，尾部合约还能留住较大比例的收入。这与低频机会争抢较少的解释相符。数据只记录胜出的交易，同一运营者也可以部署多个合约。本综述未找到对运营者进入、退出或存活的跟踪，也没有基础设施和失败 bundle 的成本数据。论文报告的利润只扣除了链上支付。[Sarenche & Liu](https://drops.dagstuhl.de/storage/00lipics/lipics-vol395-aft2026/LIPIcs.AFT.2026.21/LIPIcs.AFT.2026.21.pdf)

### 谁在构建区块，区块价值从哪里来

2023 年 10 月至 2024 年 3 月，beaverbuild、rsync、Titan 合计构建了约 80% 的 MEV-Boost 区块。Öz 等人判为独占的订单流消耗 19.6% 的 gas，贡献 66.69% 的区块价值。区块前 10% 的位置平均容纳独占订单流价值的 88.5%。约 99% 的 MEV 订单流直接交给 builder（已核对）。Yang、Nayak 和 Zhang 对 2022 年 9 月至 2024 年 10 月的数据分析显示，到 2024 年 10 月，超过半数区块的私有订单流贡献了八成以上的区块价值（已核对）。[Öz et al. 2024](https://arxiv.org/abs/2407.13931) · [Yang, Nayak, Zhang](https://arxiv.org/abs/2405.01329)

据媒体报道，2026 年 10 月 Titan 约占 MEV-Boost 区块的 52%（媒体，原网页未核对）。Greenfield Capital 报告称，rsync 于 2025 年 12 月停止运营。从 2024 年 1 月至 2026 年年中，验证者获得 13.6 亿美元执行层奖励，builder 留下 4.04 亿美元盈余（厂商，已核对发布方报告）。Greenfield 披露其投资过 Titan 的母公司。2026 年份额未核对 relay 的一手数据。[Crypto Briefing](https://cryptobriefing.com/titan-builder-tops-defillama-revenue-rankings/) · [Greenfield Capital](https://greenfieldcapital.com/?p=4614)

McLaughlin 等人和 searcherbuilder.pics 计算费用时都将直接转给收款方的 ETH 与优先费相加。 [Goldphish](https://www.usenix.org/system/files/usenixsecurity23-mclaughlin.pdf)

在区块 26527294–26527309，区块收款方共收到 0.1462 ETH 优先费。按收据和已知资金流调整余额变动后，剩余净额为 0.0807 ETH，占优先费与剩余净额之和的 35.6%。每块前三个位置有 20.8% 的交易优先费为零，后面的位置为 2.6%。余额差额无法追溯到付款人，区块自报的标签也无法确认构建者身份。 [第 5 课](../lessons/05-paying-for-position/)

Öz 等人测得，2023 年 10 月至 2024 年 3 月三家 builder 的利润大致占区块真实价值的 1%–5%。beaverbuild 为 5.4%，rsync 为 3.25%，Titan 为 1.02%（已核对）。Heimbach 等人称，在 2022 年 9 月至 2023 年 3 月的窗口里，直接转账是区块价值中最小的组成部分。本综述未找到后来按可比口径拆分直接转账和优先费的论文。 [Öz et al. 2024](https://arxiv.org/abs/2407.13931) · [Heimbach et al. 2023](https://arxiv.org/abs/2305.19037)

在连续 500 个区块（26527619–26528118）中，余额变动扣除已知收支后留下的净额，占手续费收款方实测总收入的 41.65%。逐块有放回抽样得到的 95% 区间为 28.69%–54.12%，逐块计算占比的中位数为 11.70%。收款方在其他交易执行期间支出的 ETH 会减少这个净额，仅凭余额无法算出直接转账总额或构建者利润。课程已撤回与第 5 课早期余额估算的比较。 [第 19 课](../lessons/19-direct-payments-over-time/) · [勘误记录](corrections.md)

在区块 26499325 的本地分叉上，先成交的人分别按毛利的 25% 和 75% 出价，两个模拟区块收到的优先费相同，直接收到的 ETH 却不同。顺序由测试指定，无法据此估计真实拍卖的中标价。 [第 27 课](../lessons/27-paying-the-builder-from-profit/)

Berg 等人在 2020 年 9 月 11 日至 10 月 3 日约 14 万个区块中，找到 84 个有主流代币环形机会的区块，机会平均持续 2.33 块（已核对）。 [Berg et al.](https://arxiv.org/abs/2203.07774)

在区块 26518762–26527761，仅 3 个区块结束时两个 WETH/USDC 池的价差仍在费率带外，样本共 9,000 块。在六段有正毛利的时段内，各取一次峰值，合计毛利为 9.411879 USDC。回放没有执行这些交易。 [第 2 课](../lessons/02-gap-over-time/)

### 开放的回跑拍卖与搜索者收入

Flashbots Protect 和 MEV Blocker 都称会把回跑出价的 90% 退给用户。搜索者无需许可即可参加，能收到交易哈希和部分日志等提示。截至 2023 年 8 月，Chi 等人从 MEV-Share、MEV Blocker 分别收集了 589、8,422 笔交易。两项服务中搜索者的回跑收入份额中位数分别为 44.2%、19.8%。两者的搜索者共获得 441.76 ETH，占对照样本回跑提取额的 10.7%（已核对）。[Chi et al.](https://arxiv.org/abs/2405.17944)

CoW DAO 的研究者在 2024 年 12 月至 2025 年 1 月用 273 笔测试交易对照了四家服务，平均回跑价值在 0.00088 至 0.00350 ETH 之间。流动性好的 ETH–USDC 兑换没有产生回跑（已核对）。作者隶属当时 MEV Blocker 的运营方。2023 年 9 月至 2024 年 2 月的 MEV-Share 数据中，多数目标交易只收到零或一个回跑 bundle。测到的价值集中在流动性较弱的兑换上。本综述未找到测量 2023 年 8 月之后这些通道上搜索者利润的论文。[Vinyas & Janicot](https://arxiv.org/abs/2505.19708) · [Mamageishvili et al. 2024](https://arxiv.org/abs/2407.07474)

### 机器人合约和异常代币的实际损失

Yang、Qin、Yaish 和 Zhang 研究了 2021 年 1 月至 2025 年 5 月以太坊上的 6,554 个闭源 MEV 机器人合约。论文第 3 版报告 1,030 个有漏洞合约、51 个恶意合约和 37 个受害机器人合约。修订版将这三项更新为 1,046、50、36。两版都记录了 104 笔攻击交易、约 276 万美元损失，其中 101 笔涉及代币（已核对）。这些案例表明，代币的行为和不充分的调用方校验可以危及机器人合约中的资产，即使它没有在交易结束后持有该代币。更早的 Salmonella 案例记述，代币实际到账量可以只有转账事件所记金额的 10%（从业者）。[Yang, Qin et al.](https://arxiv.org/abs/2504.13398) · [第 3 版](https://arxiv.org/html/2504.13398v3) · [Salmonella](https://github.com/Defi-Cartel/salmonella)

Gan 等人随机抽取 10,000 个 Uniswap V2/V3 池子，在 8,443 个中发现异常行为（已核对）。筛选指标包括限制卖出、隐藏税、黑名单和余额变动异常。只检查最终余额，无法诊断机器人研究所述的全部权限问题。本综述没有找到专门针对纯套利机器人统计的损失金额。 [Gan et al.](https://arxiv.org/abs/2309.13501)

在区块 26527251 的本地分叉上，一笔转账使第二个池的余额增加，增量为请求转账金额的 214.78%。到卖出前，余额超过账面储备的部分只有请求金额的 90.00%。这次往返支出 55 wei 的 WETH，收回 21 wei。 [第 10 课](../lessons/10-fork-check/)

在区块 26527825 的本地 fork 上，29 种代币中有 14 种在测试的每个数量下都未能从任一池转入买方钱包。按普查选定的投入量往返，没有一种获得 WETH 盈余。变换路线和投入量共试了 3,342 次，291 次取得毛利，涉及 5 种代币，均低于预估 gas 费用。在较早的区块 26499575，有一种代币在缩小投入量后，测得的最高毛利超过了当时的 gas 估算。两次试验均未实测该路线的 gas 成本。 [第 14 课](../lessons/14-why-tokens-refuse/)

### 约有 1,000 美元的参与者能从中看出什么

能接触哪些 builder 和订单流，影响参与者看得到的机会。在 Chi 等人截至 2023 年 8 月的 PBS 样本中，只有 4.7% 的 MEV 活动来自公开 mempool（已核对）。Frontier Research 估计，2023 年 4 至 5 月七家 builder 可覆盖约 94% 的 MEV-Boost 区块（从业者，已核对）。据 stakefish 的报告，2026 年 10 月截至 28 日，Titan 与 Quasar 合计构建了 73% 的 MEV-Boost 区块（厂商，已核对报告）。在 Sarenche 和 Liu 的 2023 年成功交易样本中，走量型头部合约的留存比例中位数为 17.67%。走量型和混合型的尾部合约约留存 1%，每笔从几美分到一美元左右。没有来源给出新进入者扣掉运营成本后的净结果。[Chi et al.](https://arxiv.org/abs/2405.17944) · [Frontier Research](https://frontier.tech/builder-dominance-and-searcher-dependence) · [stakefish](https://blog.stake.fish/mev-boost-relays-2026/) · [Sarenche & Liu](https://drops.dagstuhl.de/storage/00lipics/lipics-vol395-aft2026/LIPIcs.AFT.2026.21/LIPIcs.AFT.2026.21.pdf)

## 交易所对池子的套利，到 2025 年初三个搜索者占约九成

### 套利者能留下多少 LVR

Milionis、Moallemi、Roughgarden 和 Zhang 把流动性提供者（LP）的损益拆为再平衡策略的损益，加上手续费，再减去相对再平衡策略的损失（LVR）。在无手续费、可连续套利的恒定乘积池中，单位时间的 LVR 为池子价值的 σ²/8。日波动率为 5% 时，每天损失 3.125 个基点（bp，已核对）。[Milionis et al., 2022](https://arxiv.org/abs/2208.06046)

在引入对数费率 γ 的模型里，区块按泊松过程到达，平均间隔为 Δt。对数价差可以在 [−γ, +γ] 之间变动，套利者无须交易。区块到来时若价差在带外，套利交易就把价差拉回较近的一侧。长期来看，含套利交易的区块比例与池子的曲线形状无关。

`P_trade = 1 / (1 + γ / (σ × √(Δt/2)))`

日波动率 5%、平均出块间隔 12 秒时，1、5、10、30、100 bp 费率对应的交易概率分别为 80.7%、45.6%、29.5%、**12.3%**、4.0%（表 1，已核对）。在低费率、快速出块的近似下，套利利润约为 LVR × P_trade，套利者付给 LP 的手续费约为 LVR × (1 − P_trade)。在费率 30 bp、间隔 12 秒的池子里，再加入相当于 9 bp 错价的固定 gas 成本，套利者留下 LVR 的 7.6%，gas 占 8.3%，其余以手续费形式回到 LP（表 2，已核对）。[Milionis, Moallemi & Roughgarden, FC 2024](https://arxiv.org/abs/2305.14604)

若价格连续变动且可以连续监控，只要费率为正，模型里的套利利润就为零。离散出块给了价差积累的时间。在快速出块的极限下，平均间隔相同时，固定间隔比泊松间隔每块的预期套利利润最多低 17.4%（已核对）。Ladóczki、Rásonyi 和 Tapolcai 认为，几何布朗运动遗漏了价格跳跃时出现的大量套利。他们把 2025 年 9 月 13–29 日 Uniswap V2 ETH–USDT 池的数据与 Binance、KuCoin、Gate.io 的秒级价格相配，用 0、10、20、30 bp 四种交易所侧成本的混合来拟合这个 30 bp 池子的错价分布，拟合权重分别是 19%、19%、28%、34%（已核对）。[Nezlobin & Tassy](https://arxiv.org/abs/2505.05113) · [Ladóczki et al.](https://arxiv.org/abs/2604.15973)

### 已成交交易的估值与区块开始时的模拟套利

在区块 26527329–26527841，每次更新储备后，池价与 Binance 价格相差的中位数为 27.4 bps，接近池子的 30 bps 手续费。用各区块时间戳之前最近的 Binance 收盘价给全部 42 笔兑换估值，池子计入手续费后的净收益为 -1.867612 USDC。取价提前 12 秒时，净收益为 +17.762005 USDC，推迟 12 秒时为 -1.396660 USDC。五个取价时点中，只有提前 12 秒和推迟 1 分钟时池子盈利。 [第 6 课](../lessons/06-pool-vs-exchange/)

用修正后的方法重算前一个窗口（区块 26526129–26527328），按出块时间估值为 +606.596713 USDC，各取价时点的净收益都为正。更早的区块 26490414–26499413 漏计了第一次储备变动，还可能用了估值时尚未收盘的价格。这个窗口没有重算。旧报告对盈亏转向的判断，以及用全池兑换盈亏对照文献 LVR 的比较，均已撤回。 [第 6 课](../lessons/06-pool-vs-exchange/) · [勘误记录](corrections.md)

Wu 等人分别估算各搜索者的 markout，即按指定时点的交易所价格给链上成交估值。论文举例的几个搜索者，中位数毛收益在 slot 开始后 0.5 至 1.5 秒达到峰值。Canidio 和 Pahari 用 2024 年 12 月 3 日八分钟内未获胜的候选区块反推交易所成交价。回归中，只有同期和滞后 1 秒的 Binance 价格与隐含价格显著相关（两篇均已核对）。前一区块的价格漏掉了新区块构建时已有的信息。 [Wu et al.](https://arxiv.org/abs/2507.13023) · [Canidio & Pahari](https://arxiv.org/abs/2506.04940)

Ahlroos 和 Eloranta 估算，2023 年 4 月 30 日至 10 月 31 日，V2 USDC–WETH 池的 LVR 占手续费的 22.3%，6.6% 的区块出现 LVR（从业者，已核对）。Fritsch 和 Canidio 研究的 V2 池在 2023 年的手续费约为模拟套利损失的三倍（已核对）。这两项研究逐块与 Binance 价格比较，在费率带外模拟套利，把套利者扣除池子手续费后的收益计为 LP 损失。在上述模型的对应费率和区块间隔下，八成以上 LVR 会以手续费形式回到 LP。 [Ahlroos & Eloranta](https://hackmd.io/@anteroe/BkIbSfwmJx) · [Fritsch & Canidio](https://arxiv.org/abs/2404.05803)

在区块 26527348–26527847，用出块时已知的 Binance 价格模拟交易，把池价推到手续费带边缘。500 个区块中有 27 个在开头做这笔交易有利可图（5.40%），扣除兑换费后的模拟收益合计为 5.68 USDC，相当于同期实收手续费 81.41 USDC 的 6.98%。用同一组价格给实际兑换估值，池子在手续费前让出了 83.09 USDC，相当于手续费的 102.07%。模拟在每个区块开始时都重新读取实际储备，延续到下一块的价差可能被重复计入。 [第 12 课](../lessons/12-lvr-by-the-book/)

以同样的方法在区块 26490414–26499413 按出块时的价格估值，503 个区块在开始时有利可图，模拟收益共 780.19 USDC。在新采的 500 个区块里，仅将取价推迟一秒，模拟收益就从 5.68 增至 7.60 USDC。这个窗口太短，无法与 2023 年 4 月至 10 月的研究比较套利水平。两者扣费方式也不同，Ahlroos 和 Eloranta 按连续价格变动扣费，课程则将每笔兑换的输出取整。 [第 12 课](../lessons/12-lvr-by-the-book/)

识别私有 CEX–DEX 套利的研究会看一笔兑换是否排在同池同方向的首位、是否在公开 mempool 出现，以及是否向构建者付费。另一项模拟研究采用 2025 年 7–9 月的历史数据作权重。在 Adadurov 等人研究的 Uniswap V3 ETH–USDC 各费率池中，按其规则识别为套利的交易，有 3.7% 来自 30 bp 池（已核对）。 [Adadurov et al.](https://arxiv.org/abs/2601.00738)

### 怎样估算搜索者的成交量和收入

Heimbach、Pahari 和 Schertenleib（S&P 2024）用五条规则识别可能的非原子套利。交易只能有一笔 swap，gas 不超过 40 万，且未被归为其他已识别的 MEV。交易未出现在研究者的 mempool 数据里，直接付款给区块费用收款方或支付至少 1 gwei 的优先费，交换的两种代币均在中心化交易所上市。交易还须在该池该方向排第一，或此前交易的收款地址相同。beaversearchers 的交易若进入自家 builder 的区块，作者放宽了对付款的要求。从 2022 年 9 月以太坊合并至 2023 年 10 月 31 日，五大 DEX 的 4,600 亿美元成交中有 **1,320 亿美元**符合判据，占近 30%。11 个搜索者归属 8 个实体，占识别成交量的八成以上，前两名占 49.2%。这 11 个搜索者平均每笔成交 73,891 美元。每日非原子套利量与 ETH 日波动率的相关系数为 0.725（已核对）。研究没有观察到链下那一腿，也没有估算利润。[Heimbach et al., 2024](https://arxiv.org/abs/2401.01622)

在区块 26527738..26527857，三个池的 99 笔兑换中有 19 笔通过筛选。每笔都是该区块内各自池子同方向的第一笔兑换，交易位置却全在区块前三名之后。它们占 WETH 成交量的 27.9%。加上论文的最低小费和 gas 上限，只剩两笔，占成交量的 3.6%。回执无法证实交易所一侧是否做了对冲。 [第 22 课](../lessons/22-cex-dex-footprints/)

Wu、Sui、Thiery 和 Pai（AFT 2025）估算了 2023 年 8 月 8 日至 2025 年 3 月 8 日的收入。他们用六条规则识别套利，允许一笔交易含有多次 swap。研究按 Binance 中间价估值，把链上买入的代币价值减去卖出的代币价值和交易所吃单费，得到 `MR(t) = x × P_A(t) − y × P_B(t) − 交易所吃单费`。估值时点从 slot 开始前 1 秒扫到开始后 10 秒，每个搜索者单独取中位数毛收益最高的时点。研究假定搜索者享受 Binance 成交量最高等级的费率，即 1.725 bp（PDF 脚注 2，已核对）。[Wu et al.](https://arxiv.org/abs/2507.13023)

这 19 个月里，研究识别出 19 个搜索者的 7,203,560 笔交易，成交量 2,417 亿美元，**估计收入 2.338 亿美元**（已核对），约为成交量的 9.7 bp（推算）。Wintermute、SCP 和代号 Kayle 的搜索者全期合计收入 1.708 亿美元，约占 73%。到样本覆盖的 2025 年一季度，三者占成交量和提取价值的比例都在九成左右。在范围更广的有标签样本里，活跃搜索者从 2024 年 10 月之前的 23 个降至 2025 年一季度的 11 个（已核对）。[Wu et al.](https://arxiv.org/abs/2507.13023)

| 搜索者，2023 年 8 月 8 日至 2025 年 3 月 8 日（表 1，已核对） | 估计收入 | 付给 builder | 估计利润 | 单笔收入中位数 | 单笔利润中位数 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Wintermute | 7,140 万美元 | 4,710 万美元 | 2,430 万美元 | 11.36 美元 | **1.65 美元** |
| SCP | 7,110 万美元 | 5,740 万美元 | 1,370 万美元 | 7.34 美元 | 0.86 美元 |

同一时期，专做流动性较低代币的搜索者，单笔成交额中位数通常低于 5,000 美元，单笔毛收益为 20–120 bp（已核对）。两项研究的识别规则都较严格，会漏掉一部分交易。在假定的对冲方式下，收入和损益估计均为上界。用中间价估值会忽略对冲的价格冲击和库存成本。链下返佣或退款又可能提高搜索者收益、降低 builder 所得。研究者检验了规则对已知一体化搜索者的覆盖率，未给出总体误报率。[Wu et al.](https://arxiv.org/abs/2507.13023)

### 上链后对冲，以及搜索者与 builder 一体化的影响

Wu 等人假定，搜索者提交争取靠前位置的私有 swap，按预期利润付小费，在确认交易被打包后才去交易所对冲。多个搜索者可能竞争同一个池子的机会。这种顺序要求链上与交易所两边预置库存，实际对冲无法从链上观察。Pai 和 Resnick 的模型中，一体化的 builder 合并自己的 bundle 时可以按真实估值出价，到区块拍卖的最后阶段再决定留下多少利润。这对一体化 builder 接近二价拍卖，对独立搜索者则是一价拍卖。竞标期间价格仍在变动，报价慢的一方承受赢家诅咒（仅摘要）。[Wu et al.](https://arxiv.org/abs/2507.13023) · [Pai & Resnick](https://arxiv.org/abs/2311.09083)

Gupta、Pai 和 Resnick 用 2023 年 4 月的区块拟合回归。Binance 价格在之前 12 秒未变时，与高频交易商有关联的 builder 赢得区块的估计概率是 0.306。实际波动率为 1% 和 2% 时，估计概率分别为 0.775 和 0.964（已核对）。在 Wu 等人的样本中，SCP 有 93% 的成交量出现在 beaverbuild 的区块，Wintermute 有 73% 出现在 rsync 的区块（图 7，已核对）。在各自关联的 builder 出的区块里，二者付给该 builder 的金额接近收入的 90%。若按各自全部交易计算，利润率中位数约为 20%，中立搜索者约为 30%–70%。在 rsync 自己产出的区块里，只计 builder 所得，利润率为 −2.24%，加上 Wintermute 后的估计利润率为 27.06%（已核对）。这些研究没有还原搜索者的实际出价函数或对冲场所分布。[Gupta et al.](https://arxiv.org/abs/2305.19150) · [Wu et al.](https://arxiv.org/abs/2507.13023)

在区块 26518762–26527761，六次有毛利的两池报价消失时，结束该次机会的交易都只改变了一个池的储备。在整个窗口中，有 12 笔交易同时改变了两个池的储备。收据能看出哪个池发生变化，查不到交易者瞄准的价格或交易所的对冲成交。 [第 2 课](../lessons/02-gap-over-time/)

### 拍卖、费率和做市设计

一类方案出售优先交易权，把收益分给 LP，包括 McAMM、am-AMM、MEV tax、Angstrom 和 CoW AMM 的批量拍卖。引用的 am-AMM 研究属于理论分析。MEV tax 要求严格按优先费排序且竞争交易不受审查，提出方案的作者认为这一条件在使用 MEV-Boost 的 L1 上难以成立。Canidio 和 Fritsch 模拟了 2023 年 4–10 月的 11 个交易对，在多数交易对上，提供流动性给 FM-AMM 的收益不低于对应的 Uniswap V3 仓位。Ahlroos 和 Eloranta 在 2024 年 CoW AMM WETH–USDC 的小样本里，没有观察到拍卖在全样本中有效地把 LVR 返还给 LP（从业者）。本综述未找到 Angstrom 上线后的成交量、拍卖收入或 LP 收益测量。[Adams et al.](https://arxiv.org/abs/2403.03367) · [Robinson & White](https://www.paradigm.xyz/2024/06/priority-is-all-you-need) · [Canidio & Fritsch](https://arxiv.org/abs/2307.02074) · [Ahlroos & Eloranta](https://hackmd.io/@anteroe/BkIbSfwmJx)

第二类方案调整费率。在 2023 年 4 月 30 日至 10 月 31 日 V2 USDC–WETH 的回测中，固定费率从 30 bp 提至 45 bp，LVR 下降约 60%。平均费率升幅相同时，按波动率或动量调费，LVR 下降超过 80%（从业者，已核对）。[Ahlroos & Eloranta](https://hackmd.io/@anteroe/BkIbSfwmJx)

第三类方案改变出块节奏，或允许做市商主动改价。Base 的 Flashblocks 把有效区块间隔从 2 秒缩短至 200 毫秒。Jia 和 Yu 研究了 Base 上的 WETH–USDC 5 bp 池，以 Arbitrum 为对照，窗口为 2025 年 5 月 16 日至 9 月 15 日，剔除 7 月 7–16 日的上线过渡期。Base 上每日提取的套利毛利下降约 29%，链上费用降得更多，净利上升 40%。套利从每天 683 笔增至 1,728 笔，平均每笔从 22,200 美元降至 7,400 美元。当前价格附近的深度下降约 19%（已核对）。节省的费用流向套利者，被动 LP 面对的市场深度也发生了变化。预付式 Timeboost 拍卖见下一节。[Jia & Yu](https://arxiv.org/abs/2611.13616)

Solmaz、Heimbach 和 Milionis 测量了 2025 年 9 月至 2026 年 8 月的自营 AMM（propAMM）。部分链上线较晚，样本从上线时开始。每家由单一运营者提供库存，通过写入参数更新报价。成交后 2 秒，Solana、Base、Monad 上自营 AMM 的做市方平均毛 markout 分别为 +0.37、+1.19、+1.69 bp，同链同交易对的被动 AMM 分别为 −0.22、−0.62、−2.06 bp（已核对）。[Solmaz, Heimbach & Milionis](https://arxiv.org/abs/2609.38056)

### 约 1,000 美元资金与样本中的成交规模

引用的研究没有给出 CEX–DEX 搜索者可行的最低资金、库存或基础设施成本。上述 2022–2025 年样本能提供规模参照。主流币对单笔约 1 万至 7.5 万美元，两个场所都要备货，单笔毛收益只有几个基点。如果将 60%–90% 的收入付给 builder，交易所又按高于模型所取 1.725 bp 的零售费率收费，这些支出会吃掉大部分价差（推算）。样本中的小搜索者更多出现在流动性较低的代币上，价差较宽、规模较小。按市价估值未计库存风险，活跃的有标签搜索者也在减少。一名与 builder 有专属关系的搜索者，付给 builder 的金额超过估计收入，截至 2025 年 3 月 8 日的 19 个月里估计亏损 17.97 万美元（表 1，已核对）。[Wu et al.](https://arxiv.org/abs/2507.13023)

## 排序规则如何改变各链的套利竞争

一笔套利没做成，搜索者要付多少钱？这有助于解释为什么有些人出钱购买排序优先权，有些人反复发送试探交易，还有些人事先在两条链上备好库存。下表汇集不同时期的研究，沿用各链正文中注明的口径和证据标签。

| 链与排序规则 | 观察到的做法 | 尝试失败的成本 | 利润口径 | 集中度 |
| --- | --- | --- | --- | --- |
| Ethereum L1，builder 拍卖 | 链下发现机会，私有 bundle | 落选且未上链的 bundle 链上费用为零 | 中位数 0.007 ETH（2020–22 年） | 2023 年样本中，每类策略有 9–26 个合约合计获得该类约 60% 的利润。[Goldphish](https://www.usenix.org/system/files/usenixsecurity23-mclaughlin.pdf) · [Sarenche & Liu](https://drops.dagstuhl.de/storage/00lipics/lipics-vol395-aft2026/LIPIcs.AFT.2026.21/LIPIcs.AFT.2026.21.pdf) |
| Arbitrum，先到先得（至 2025 年 4 月 17 日） | 争取更早回跑 | 回滚要付 gas。已识别竞争者发出的交易中有 39% 回滚 | 2021 年 1 月至 2023 年 8 月研究中的中位数为 0.27 美元 | 识别出 873 个套利合约，份额未报告 |
| Arbitrum，Timeboost（2025 年 4 月 17 日至 7 月 31 日） | CEX–DEX 套利者购买快车道，约 90% 的环形套利走普通通道 | 普通通道亏损交易平均亏 0.02 美元 | 普通通道盈利交易平均赚 0.78 美元 | 两家机构赢下 91% 的拍卖轮次 |
| Base 与 OP Mainnet，Dencun 后按优先费排序 | 合约读取池子状态，没有机会就退出 | 2024 年 3 月升级后，L2 单笔 gas 成本平均低于 0.01 美元 | Base 上一笔成功交易赚 0.12 美元。该 bot 平均每成功一次有约 350 次尝试未成交（厂商，2025 年 6 月报告） | 两个搜索者占 Base 被识别的垃圾交易逾 80%（同一厂商） |
| Base，Flashblocks 与费用下限（2026 年 10 月个案） | 链下发现、支付固定优先费，在同一个 flashblock 内成交 | 该从业者的合约检查过期机会并回滚，一笔花 0.05–0.12 美元（从业者） | 未报告这些回跑合约的逐笔利润 | 4 个回跑合约（从业者） |
| Unichain，在可信执行环境内按优先费排序 | 应用可开启回滚保护 | 按 2025 年 5 月公布的设计，受保护的交易若在模拟后被排除，链上费用为零 | 未见测量 | 未见测量。[Uniswap Labs](https://blog.uniswap.org/rollup-boost-is-live-on-unichain) |
| Solana | Jito bundle 支付小费，或直接向 leader 发送 crank 交易 | 未上链的 bundle 费用为零。直接上链后失败，仍按每个签名付 5,000 lamports，加上优先费 | 平均 1.58 美元（厂商，一年，主要是 2024 年） | 所引文献没有同行评议的集中度估计 |
| BSC，获准参与的 builder（2025 年 5–11 月） | builder 自营合约做套利 | 未报告 | 未报告 | 摘要将约 92% 的已测 MEV 利润归于两家 builder，正文归属不一致 |
| Polygon PoS，公开 mempool 与 FastLane | 反复发送回跑交易，占原子套利交易约 95%（2023 年 1 月至 2024 年 10 月） | 未量化 | 至 2023 年中，每笔被识别的 MEV 交易利润中位数为 0.011 美元，包括亏损交易 | 有集中的迹象 |
| 跨链，2023 年 9 月至 2024 年 8 月 | 约三分之二靠预置库存，三分之一过桥 | Dencun 后每笔已执行套利平均花费 4.61 美元，库存风险未计价 | 每笔已执行交易平均净利约 35.67 美元（推算） | 5 个地址做了超过一半的交易 |

### Dencun 后，rollup 上的链上试探成本下降

Ferreira Torres 等人研究了 2021 年 1 月至 2023 年 8 月的交易。Ethereum、Arbitrum、Optimism 的套利利润总额分别约为 2.10 亿、1,742 万、251 万美元，每笔利润中位数依次为 4.80、0.27、0.23 美元。已识别的套利竞争者发出的交易中，三条链的回滚率依次为 8%、39%、29%（已核对论文）。Bagourd 和 Francois 移植 mev-inspect-py，得到的结果小得多。至 2023 年中，其检测器在 Arbitrum 上识别出的**各类 MEV 利润合计**为 25 万美元（已核对论文）。前一项研究的套利利润约为这个数字的 70 倍（推算），两者的数据集、覆盖范围和利润类别均有差异。[Ferreira Torres 等](https://arxiv.org/html/2405.00138v3) · [Bagourd & Francois](https://arxiv.org/pdf/2309.00629)

Gogol、Schneider 和 Tessone 报告，2024 年 3 月 Dencun 升级前，L2 一笔交易常花 0.5–1 美元。升级后，平均 gas 成本降到 0.01 美元以下（已核对论文）。Solmaz、Heimbach、Vonlanthen 和 Wattenhofer 把随之流行的一种做法称作 *optimistic MEV*。bot 发送短小而重复的输入，合约调用 `slot0()` 或 `getReserves()` 等方法读取池子状态，没发现机会就结束交易。2025 年第一季度，环形套利合约发起的交易占 Base、OP Mainnet、Arbitrum 全网 gas 用量的 51%、55%、7%。在 2023 年 8 月至 2025 年 5 月的整体研究窗口，这些合约与 DEX 交互的交易中，有实际成交的比例在 Base 为 6.3%、OP Mainnet 为 12%、Arbitrum 为 52.6%、Ethereum L1 为 95.8%。在 Base 上按 gas 用量排名靠前的合约中，0.58% 的交易有成交，0.005% 回滚（已核对论文）。[Gogol, Schneider & Tessone](https://arxiv.org/html/2506.01462v3) · [Solmaz 等](https://arxiv.org/html/2506.14768v2)

Flashbots 的 Robert Miller 在 2025 年 6 月举过一个 Base 例子，一笔套利赚 0.12 美元，付 0.02 美元手续费。这一 bot 平均每成功一次，有约 350 次尝试未成交，合计消耗约 1.32 亿 gas（厂商，已核对报告）。Wu 和 Öz 在 2025 年 6 月至 2026 年 2 月的 Base 数据中识别出 2,137 万笔成功的环形套利、4,365 个 bot 地址、9.86 亿笔失败尝试。失败尝试包括无成交的试探和回滚。按 bot 计算再取平均，链下发现、链上评估、链上发现三种做法的成功率分别为 42.51%、18.49%、4.58%。链上发现占失败尝试的约 95%，占成功套利的 22.8%（已核对作者报告）。Solmaz 等人以及 Wu 和 Öz 都没有报告逐笔套利利润或每赚一美元所付的费用。Pahari 等人在摘要中指出，计入不改变状态的交易成本后，其他策略的利润高于这类投机性 MEV（仅摘要）。[Flashbots](https://writings.flashbots.net/mev-and-the-limits-of-scaling) · [Wu & Öz](https://collective.flashbots.net/t/to-wait-or-to-probe-arbitrage-competition-on-high-throughput-blockchains/5759) · [Pahari 等](https://arxiv.org/abs/2607.24172)

在 Ethereum L1 上，回滚笔数可以反映一部分竞争。在 Base 和 OP Mainnet 上，许多试探交易没有成交，却会成功结束。要识别这些交易，需要查看调用轨迹，判断是否与 DEX 交互且没有代币转账。只看交易回执会漏掉它们。

在 Base 区块 64,238,268–64,238,567，959 次成功调用合约没有留下日志，耗用了全部区块 gas 的 3.010%。筛查的 16 个常用合约中，只有一个匹配到环路。对它的 7 次调用含 2 次往返兑换和 5 次成功但没有日志的调用。这个窗口只有 59.8 秒，无法与论文比较全链成交比例。公共节点没有提供调用轨迹来确认静默调用的用途。 [第 17 课](../lessons/17-probes-on-base/)

第 30 课比较了 2026 年 11 月 30 日 Base 的区块 64,234,373–64,234,672 和以太坊的区块 26,527,425–26,527,474。按回执筛选，Base 在一分钟内有 4 笔环形套利，以太坊在当天更早的十分钟里有 12 笔，分别为每分钟 4.00 笔和 1.20 笔。按区块计，以太坊每块有 0.24 笔，Base 只有 0.01333 笔。Base 只有一笔交易赚得 WETH，手续费占其毛利的 97.87%。以太坊赚得 WETH 的交易合计有 33.34% 的毛利用于支付手续费。第 21 课此后重测了另一段以太坊区块。第 30 课比较的两个窗口都很短，两条链筛选的交易场所也不同，无法用来判断哪条链平时有更多套利成交。 [第 30 课](../lessons/30-arbitrage-census-on-base/) · [第 21 课后来的以太坊窗口](../lessons/21-atomic-arbitrage-census/)

### 费用下限、区块容量和快车道拍卖

2025 年 6 月，Base 将 gas 目标从 7,000 万降至 5,000 万。调整后 30 天，被归为垃圾交易的日均 gas 用量比此前 30 天低 34%。2025 年 12 月至 2026 年 2 月，随着 Base 分次提高最低 gas 价格，垃圾交易占全网 gas 用量的比例从约 26% 降到 9% 以下（已核对论文）。[Wang, Saraf 等](https://arxiv.org/html/2604.00234v1)

Base 在 2025 年 7 月引入 Flashblocks，把一次 2 秒的拍卖拆成十次 200 毫秒的拍卖。Anchuri 等人估计，搜索者实际支付的优先费降幅相当于调整前均值的 59%。搜索者支付的全部优先费中，花在区块前十分之一 gas 上的份额从 0.98 降到 0.28（仅摘要，已核对）。Wu 和 Öz 比较启用前后各四周，发现采用链上发现的 bot 占活跃 bot 的比例从 63.1% 降至 25.1%，失败尝试总数变化很小（已核对作者报告）。[Anchuri 等](https://arxiv.org/abs/2610.03922) · [Wu & Öz](https://collective.flashbots.net/t/to-wait-or-to-probe-arbitrage-competition-on-high-throughput-blockchains/5759)

Dmitrii Luzin 在 2026 年 10 月的一周观察中发现，Base 上有 4 个合约做回跑。领先的两个一天各成交超过 2,000 笔，极少回滚。固定优先费为 15 gwei。抽查其中一个 bot 的成交，优先费占利润的中位数约为 76%。12 小时中出现的 3,199 个不低于 1 美元的机会，没有一个存续到区块结束。他自己的 bot 有 20 次排进下一个 flashblock 的前三位，20 次全输了（从业者，单人样本，已核对报告）。[Luzin](https://collective.flashbots.net/t/who-actually-captures-mev-on-base-after-flashblocks-one-week-of-measurements/6120)

Arbitrum 从 2025 年 4 月 17 日开始采用 Timeboost，每 60 秒拍卖一次快车道，普通通道交易延迟 200 毫秒。2025 年 4 月 17 日至 7 月 31 日的 151,423 场拍卖中，Selini Capital 和 Wintermute 合计赢下 91% 的轮次。快车道交易主要来自 CEX–DEX 套利，21.75% 的快车道交易回滚。715,450 笔原子环形套利中，90% 走普通通道。其中盈利交易合计赚 433,121 美元，平均每笔赚 0.78 美元。普通通道的亏损交易平均每笔亏 0.02 美元（已核对论文）。把普通通道所有盈利交易的收益摊开，约为所有参与者合计每天 4,100 美元，另列的亏损交易尚未扣除（推算）。[Messias & Torres](https://arxiv.org/html/2509.22143v1)

Mamageishvili 等人的附录覆盖 2025 年 6–8 月。Wintermute 和 Selini 各实际支付约 110 万美元，对应各约 210 万美元的过滤后 5 秒 markout（已核对论文）。该文的主要分析只取 8 月。Öz 等人比较竞标者转向转售中介 Kairos 前后的一段时期，发现实付价格从最高出价的 62.7% 降到 14.8%（仅摘要，已核对）。拍卖能回收多少价值，取决于有多少机构独立竞价。[Mamageishvili 等](https://arxiv.org/html/2511.18328v1) · [Öz 等](https://arxiv.org/abs/2603.20175)

2026 年 9 月 22 日全天 1,440 个拍卖时段中，成交的 268 轮全部由 Kairos 买下，旧合约最后一个成交轮次始于 9 月 23 日 16:08:51 UTC。Arbitrum 改用优先 gas 拍卖（Priority Gas Auctions）后，11 月 30 日 00:00–09:00 UTC 按旧合约时钟走过的 540 个时段都没有中标记录。 [第 23 课](../lessons/23-timeboost-rounds/) · [PF-86](protocol-facts.md#pf-86)

### Solana 的两种执行通道与能自行改价的做市商

Solana 没有公开 mempool。落选且未上链的 Jito bundle 无须在链上付小费。直接发送、上链后失败的交易须按每个签名付 5,000 lamports 基础费，另加优先费。Helius 在 2025 年 1 月的报告中称，过去一年（主要是 2024 年）约有 9,045 万笔套利成功，合计利润 1.428 亿美元，平均每笔 1.58 美元，最大一笔 370 万美元（厂商，已核对报告）。Umbra Research 在 2023 年称，当时约 96% 的原子套利尝试失败，Jito 小费通常占可得 MEV 的 20%–50%（厂商，已核对报告）。同行评议论文测的是交易失败率。2023 年 8 月至 2024 年 7 月的 53 个抽样日中，bot 账户的交易失败率为 58.43%，人类账户为 6.22%。价格或利润未达到交易条件，占失败的 47.99%（已核对论文）。Temporal 在 2026 年 8 月的报告中回看此前 30 天，把 SOL–USDC 两腿原子套利近三分之一的成交量和约 25% 的利润归于未经预先核实机会就发送高计算量交易的 crank bot。样本中多数套利发生在 Jito 拍卖之外（厂商，已核对报告）。[Solana 费用说明](https://solana.com/docs/core/fees/fee-structure) · [Helius](https://www.helius.dev/blog/solana-mev-report) · [Umbra Research](https://www.umbraresearch.xyz/writings/mev-on-solana) · [Zheng 等](https://arxiv.org/html/2504.18055) · [Temporal](https://www.temporal.xyz/writing/motivating-a-resource-and-inclusion-fee)

2025 年 9 月至 2026 年 8 月，Solana 上 SOL/USDC 在自营 AMM（propAMM）的日均成交额为 11.2 亿美元，在普通 AMM 为 2.92 亿美元。各自营 AMM 改一次报价所耗计算单元的中位数介于 485 与 676 之间，做一次 swap 则至少需要 16,938 个计算单元。HumidiFi 上，经聚合器路由的交易实际成交的往返价差中位数为 0.09 bps，其他交易为 0.86 bps（已核对论文）。做市商能在成交前改价，HumidiFi 上的非聚合器交易又面临较宽的价差。这有助于解释为什么寻找环形套利的人可能转向普通 AMM 和长尾代币。[Solmaz, Heimbach & Milionis 摘要](https://arxiv.org/abs/2609.38056) · [论文全文](https://arxiv.org/html/2609.38056)

### BSC、Polygon 与跨链套利

Wang、Li 等人研究了 2025 年 5 月 31 日至 11 月 26 日 BSC 上 builder 自营套利的情况。摘要将超过 96% 的区块和约 92% 的已测 MEV 利润归于获准参与的 48Club 和 Blockrazor 两家 builder。作者观察到，所研究池子的价差持续 150–400 毫秒（已核对论文）。论文对出块时间、48Club 的利润总额，以及 92% 属于一家还是两家的说法前后有出入。Polygon 方面，Vostrikov 等人估计，2023 年 1 月至 2024 年 10 月的原子回跑套利 MEV 约为 1,200 万美元。在提取的原子套利价值中，FastLane 占 13%，验证者通过出价和 gas 获得超过 75%（已核对论文）。作者的论坛摘要给出的数字是，反复发送的回跑交易占原子套利笔数的 94.7%（原调查标为搜索摘要，已核对作者论坛帖）。[Wang, Li 等](https://arxiv.org/html/2602.15395v1) · [Vostrikov 等](https://arxiv.org/html/2508.21473v1) · [Flashbots 论坛](https://collective.flashbots.net/t/mev-trends-on-polygon-a-study-of-atomic-arbitrage/5234)

Öz 等人从 2023 年 9 月至 2024 年 8 月的九条链中，匹配同一实体在不同链上完成的 swap。共识别出 242,535 笔套利、约 8.69 亿美元成交量、865 万美元净利润。66.96% 的交易靠预置库存，两腿之间的时间中位数为 9 秒，使用桥的为 242 秒。最活跃的五个地址完成超过一半的交易，一个地址贡献超过三分之一的成交量。净利润未扣除库存风险（已核对论文）。Mancino 等人在同一年里只识别出 10 笔多跳过桥套利（已核对论文）。两项跨链测量都止于 2024 年 8 月，早于 Timeboost、Flashblocks 以及上文的自营 AMM 样本。[Öz 等](https://arxiv.org/html/2501.17335v2) · [Mancino 等](https://arxiv.org/html/2511.17527v2)

2026 年 11 月 30 日 05:00–11:00 UTC，第 31 课在以太坊、Base 和 Arbitrum One 各选一个 WETH/USDC 池，每五分钟比一次价。任意两条链的价差都未覆盖两边的兑换费（各为 0/73）。最大费前价差为 5.649 bp，出现在以太坊和 Arbitrum 之间。即使交易量趋近于零，价差也要达到约 10.0075 bp 才能回本。假设两边都备有库存，跨桥成本为零，每条腿交易 0.1 WETH，最好的报价在扣除估算的 gas 后仍亏 0.128951 USDC。Öz 等人配对识别的那类跨链成交可能发生在两次采样之间。 [第 31 课](../lessons/31-gaps-across-chains/) · [Öz et al.](https://arxiv.org/html/2501.17335v2)

基于意图的桥也要求求解器（solver）占用库存。2025 年 6–11 月，Across 每笔意图的求解器利润率中位数为 0.018%，意图金额中位数为 73 美元。按设计，回款约需两小时。Across 求解器合计持有的流动性中位数为 890 万美元（已核对论文）。[Augusto 等](https://arxiv.org/html/2602.17805v1)

### 约 1,000 美元的参与者能从数据中看到什么

2024–2025 年 Base 和 OP Mainnet 上的试探、Polygon 上的反复回跑、Solana 的 crank 交易、Arbitrum 普通通道套利，都属于尝试失败成本较低的情形。几项研究观察到单笔利润在几美分到一美元之间。Base 后来提高了试探成本。各项研究对集中度的口径不同。原调查把 Arbitrum 上的 CEX–DEX、BSC、跨链和采用 Flashblocks 后的 Base 概括为两到五个实体占 80%–95%。各处统计的对象不同（这个跨链估计未核对）。跨链研究测得的就是前五个地址合计完成超过一半的交易。

截至 2026 年末编写这份调查时，有两个样本记录了头部运营者以外的参与。2025 年 4–7 月，Arbitrum 普通通道的盈利交易合计每天约赚 4,100 美元（推算）。Base 上两个代币在 2025 年 9 月推出，9 月 7 日至 10 月 4 日共有 504 个链上发现型 bot 活跃。其中 92.1% 首次和最后一次出现都在这段时间内（已核对作者报告）。两项结果都没有测量新加入者扣除全部成本后赚了多少。[Messias & Torres](https://arxiv.org/html/2509.22143v1) · [Wu & Öz](https://collective.flashbots.net/t/to-wait-or-to-probe-arbitrage-competition-on-high-throughput-blockchains/5759)

## Polymarket 的成交记录与订单簿各量到了什么

### 二元市场的订单簿、成交结算与多结果转换

二元市场的 YES 和 NO 展示同一组挂单。一边的 YES 买单也显示为另一边的 NO 卖单。成交时，交易所可以转移现有代币（NORMAL），在互补买单的价格之和为 1 时铸造一组完整份额（MINT），也可以在互补卖单价格之和为 1 时合并销毁份额（MERGE）。NegRisk 事件的各个结果有各自的订单簿。未计转换费时，把 `m` 个结果上各 `a` 份 NO 一起转换，会得到 `(m − 1) × a` 的抵押品，以及其余每个结果各 `a` 份 YES。只转换一个结果的 NO 时，得到的全是其他结果的 YES。适配器支持按市场设置 `feeBips`。 [协议事实 PF-13 至 PF-17](protocol-facts.md#pf-13) · [CTF Exchange Overview](https://raw.githubusercontent.com/Polymarket/ctf-exchange/main/docs/Overview.md) · [NegRiskAdapter.sol](https://raw.githubusercontent.com/Polymarket/neg-risk-ctf-adapter/main/src/NegRiskAdapter.sol)

在 Polygon 区块 98223267，课程另行查询了订单簿样本的 15 个市场 ID，CTF 适配器给出的转换费全是 0 bps。 [第 8 课](../lessons/08-outcome-sum/)

在 Polygon 区块 98218571 的分叉上，美联储利率事件的转换费为 0 bps。一份 NO 换得其余四个结果的 YES，把两个结果的 NO 各一份一起转换则收到 1 pUSD 和其余结果的 YES，课程未卖出整篮子头寸。 [第 13 课](../lessons/13-negrisk-convert-on-fork/)

比较不同年份的研究，要用当时的费率。Polymarket 到 2026 年 1 月 5 日才开始对 15 分钟加密市场收吃单费，同时给挂单方返佣。手续费在 50% 概率处达到 1.56% 的峰值。2 月 12 日上线的 5 分钟加密市场带费，2 月 18 日轮到 NCAAB 和意甲市场，3 月 6 日起扩展到所有新开的加密市场。3 月 30 日的 Fee Structure V2 覆盖了大部分类别，地缘政治仍免费。7 月 10 日体育费率系数从 0.03 提到 0.05。11 月 20 日起，收费类别只有 0.01 和 0.05 两档（已核对，平台文档）。[Polymarket changelog](https://docs.polymarket.com/changelog.md)

按 2026 年 11 月的费率，吃单方以价格 `p` 成交 `C` 份，费用为 `C × feeRate × p × (1 − p)`。体育、选举、金融、科技和 BTC 5 分钟及 15 分钟涨跌市场收 0.05 档。其他加密、选举及地缘政治以外的政治、经济、文化、天气市场收 0.01 档。挂单方不付交易费。4 月 28 日平台更换交易所合约，抵押品由 USDC.e 改为 pUSD。按 Polymarket Protocol V2 公布的时间表，11 月 23 日开始启用新头寸代币，原有 CTF 市场继续使用旧合约。在 2026 全年数据上重复同一项研究，需要识别三代合约上的成交（推算）。[PF-16](protocol-facts.md#pf-16) · [Polymarket fees](https://docs.polymarket.com/trading/fees.md) · [Polymarket changelog](https://docs.polymarket.com/changelog.md) · [Protocol V2 rollout](https://docs.polymarket.com/migrate/polymarket-v2/overview.md)

### Saguillo 等人怎样按地址和一小时窗口归集成交

Saguillo、Ghafouri、Kiffer 和 Suarez-Tangil（AFT 2025）研究了 2024 年 4 月 1 日至 2025 年 4 月 1 日之间结算的市场。8,659 个单条件市场和 1,578 个 NegRisk 市场共含 17,218 个条件，成交约 8,662 万笔。数据包含 OrderFilled、PositionSplit 和 PositionsMerge 事件，不含挂单，也未收集 NegRisk 转换事件。作者按 Polygon 地址归集 950 个区块（约 1 小时）内的成交，去掉不足 2 美元的交易。对买齐互补头寸的策略，最小的那一腿决定保底兑付额，再减去买入成本就得到估算利润。当时尚无交易费（已核对）。[Saguillo et al., *Unravelling the Probabilistic Forest*](https://arxiv.org/html/2508.03474v1)

论文报告各类策略合计 **39,587,585 美元**。单条件约 1,058 万美元，其中买入之和低于 1 的占 590 万，卖出之和高于 1 的占 468 万。同一 NegRisk 事件内跨结果的约 2,902 万美元，其中买 NO 占 1,731 万，买 YES 占 1,109 万。跨市场组合约 9.5 万美元。经大语言模型筛选的 48,627 对市场（推算），只有 13 对符合作者的严格相依条件，全部与 2024 年美国大选有关。最大的账户 4,049 笔成交，估算利润 201 万美元。前十合计占总额的 20.7%（按表 1 推算）。上述取整数字和推算所用数据均已核对。[Saguillo et al.，第 5 至 7 节](https://arxiv.org/html/2508.03474v1)

各腿可以分开成交。作者筛机会时使用区块内成交量加权均价（VWAP）。某个代币没有新成交，旧价最多沿用 2.5 小时，之后记为零。这样筛出的单条件机会全是买入方向，每美元利润的中位数约 0.60 美元。用均价算出的折扣无法说明同一时刻能以什么价格买齐。论文正文取每美元 0.05 美元的门槛，图中用的是 0.02（已核对）。逐项相加比论文报告的总额多 104,787 美元（推算）。论文没有解释差额，也没有专门讨论 YES 和 NO 共用一本簿对结果的影响。[Saguillo et al.，第 6、7 节](https://arxiv.org/html/2508.03474v1)

一种解释是，这套方法也会数到做市商。若一个账户在 YES 和 NO 两边都挂买单，两边先后成交，就能用不到 1 美元买齐一组。先拆分再挂两边的卖单，也可能卖出超过 1 美元。价格变动前后依次建仓同样会被归在一起。论文没有区分这些情形。NegRisk 的 2,902 万美元涉及多个独立订单簿，各结果的 YES 价格之和确实可以偏离 1。这个数字仍按一小时内的零费成交估算，没买的低概率腿按估价补齐，利润集中在 2024 年美国大选和 8 月提名市场。[Saguillo et al.](https://arxiv.org/html/2508.03474v1)

### 盘口快照中有多少深度可以成交

Cheng、Yang 和 Zou 在 2026 年 2 月 4 日至 3 月 4 日，对 173 场 NBA 比赛的 3,042 个市场每隔 3.6 至 5.5 秒采集一次盘口，并考虑了 YES 和 NO 的镜像关系。75,088,497 个快照里，只有 **7 次**单市场机会符合其成交条件，全在比赛进行时。观察到的持续时间中位数为 3.614 秒，每次投入上限 100 美元，测算利润合计 210.19 美元。跨胜负盘和让分盘有 290 次机会，收益率中位数为 101 个基点（bps），按上限合计 559.59 美元。76.9% 的机会用不满 100 美元，平均可成交约 14.79 份合成头寸。这些计算使用了该窗口内 NBA 市场的零交易费（已核对）。[Cheng, Yang & Zou, *Arbitrage Analysis in Polymarket NBA Markets*](https://arxiv.org/html/2605.00864v1)

Dubach 同样描述了订单簿的镜像关系。他从 2026 年 2 月 21 日至 4 月 15 日收集了 302.9 亿条 WebSocket 事件。在成交方向检验中，成交量前 100 个市场、四个各七天窗口里，由公开行情推断的方向与链上 OrderFilled 的方向按成交量加权只有约 59% 一致（原笔记仅读摘要和部分章节，已核对）。Tsang 和 Yang 展示了普通成交也会铸造、销毁份额。2024 年 10 月的Trump 市场，重建后的换手额为 3.91 亿美元，直接加总则为 9.58 亿美元（已核对）。单靠铸造和销毁事件分辨不出套利。[Dubach](https://arxiv.org/html/2604.24366) · [Tsang & Yang](https://arxiv.org/html/2603.03136)

Akey 等人发现，盈利用户里前 1% 拿走了 76.5% 的利润。赢家多用限价单提供流动性，输家多用市价单拿走流动性（仅摘要，已核对，摘要未列样本日期）。Dai、Jia 和 Yu 研究了 2026 年 2 月 12 日至 4 月 8 日的 5 分钟 BTC 合约。做市商在正常周期赚了约 310 万美元。在被研究判定为结算价受到操纵的周期中，约 24.3 万名交易者里的 821 个钱包赚了 820 万美元，均未扣手续费（已核对）。Polymarket 于 8 月 7 日改用 Chainlink 时间加权均价结算。Saguillo 等人识别的套利与做市利润有多少重叠，目前没有测量。关于 15 分钟加密市场的延迟套利，本调查只找到媒体报道。[Akey et al.](https://ideas.repec.org/p/cpr/ceprdp/21615.html) · [Dai, Jia & Yu](https://skbi.smu.edu.sg/sites/skbi.smu.edu.sg/files/Research/Settlement%20Manipulation%20in%20Prediction%20Markets.pdf) · [Polymarket changelog](https://docs.polymarket.com/changelog.md)

即使挂单成交时赚到了半个买卖价差，随后的价格变化也可能把它抵消。2026-11-30 11:32:46.143–12:02:46.516 UTC，按成交价穿过挂单限价推算，4,320 笔假设的 YES 挂单中有 26 笔成交，每笔挂单为五份。每个目标时点一到，课程就用接下来第一次请求取得的盘口估值。以 30 秒为目标，实际收到盘口时距成交已有 31.450–59.737 秒。这 26 笔挂单的半价差平均为每份 +0.23654 美分。从挂单方看，中间价随后的变动平均为 −0.34808 美分，两者相加为每份 −0.11154 美分。60 秒和 180 秒这两档各有 25 笔可估值，按同一方法算出的均值分别为每份 −0.07800 和 −0.16400 美分。这些估值使用短期中间价，未计返佣。Akey 等人按最终兑付结果考察交易者的盈亏。 [第 32 课](../lessons/32-resting-orders-on-polymarket/) · [Akey et al.，摘要](https://ideas.repec.org/p/cpr/ceprdp/21615.html)

Gebele 和 Matthes 对 2018 至 2025 年十个场所的 102,275 个事件进行匹配。可匹配市场之间，考虑成交条件后的价差平均为 2% 至 4%，有时能维持整个重叠期（样本数和均值已核对）。合约的兑付条件可能不同。2024 年大选，Polymarket 以媒体宣布为准，Kalshi 以就职结果为准。两边的资金分别锁到结算，不能跨场所轧差。同一组作者还发现，接近确定的头寸在各期限上都有正的结算折价，与资金锁定和延迟兑付的成本相符。调查没有找到跨市场研究，能给出以 0.95 至 0.99 买入、持有到结算并计入争议结果后的已实现收益。[Gebele & Matthes 2026a](https://arxiv.org/html/2601.01706v1) · [Gebele & Matthes 2026b](https://arxiv.org/html/2605.31431v1)

在原定于 2026-11-24 16:00–22:00 UTC 结束的 Polymarket 市场中，按 0.95 门槛模拟买入的 306 个头寸有 7 个兑付为零。扣除估算手续费后，平均收益率为 0.142%。其中标有争议的 5 个头寸都涉及同一场比赛，平均收益率为 −18.623%。入场价取自历史图表，缺少当时可成交的卖价和挂单量。 [第 24 课](../lessons/24-near-certain-prices/)

2026 年 11 月 30 日 12:00:25.174–12:02:32.414 UTC，按盘口深度和手续费计算在 Polymarket 和 Kalshi 买足 100 组的成本，65 次报价中有 5 次每组低于 1 美元。5 次报的都是同一组纽约最高气温合约，即在 Polymarket 买 No、在 Kalshi 买 Yes 的组合。两份合约采用不同的气象站和温度区间。即使两个站都报 60°F，两腿也都兑付为零。 [第 25 课](../lessons/25-same-event-two-venues/)

### 二元盘口和多结果篮子的报价

2026-11-30 11:45:35–11:46:33 UTC，共有 483 次观测拿到了时间戳相同、买卖报价齐全的 YES 和 NO 盘口，涉及 199 种不同的盘口状态。每次的卖一价之和都比 1 pUSD 高出一个 YES 买卖价差，买一价之和都比 1 pUSD 低同样多。483 次观测中，各档的价格和数量都互为镜像。轮询没有核实成交。 [第 7 课](../lessons/07-yes-no-sum/)

2026 年 11 月 30 日 11:54:07.187–11:59:10.220 UTC，YES 和 NO 订单簿出现 19 次不一致，课程随即复查。两个接口均反复确认、且持续时间达到稳定标准的有 4 次，其中 2 次观察到同一个最优报价上的挂单量差异。另有 1 次在下次读取时已消失，14 次未能判定。这 4 次都没有进入第 7 课可比的样本，该样本要求两边时间戳一致且有报价可对照。 [第 20 课](../lessons/20-mirror-exceptions/)

第 7 课里，时间戳一致的两边盘口各档深度互为镜像，与 Cheng 等人及 Dubach 描述的订单簿结构相符。Saguillo 等人的 1,058 万美元则来自约一小时内逐笔积累的成交。 [Cheng, Yang & Zou, *Arbitrage Analysis in Polymarket NBA Markets*](https://arxiv.org/html/2605.00864v1) · [Dubach](https://arxiv.org/html/2604.24366) · [Saguillo et al.](https://arxiv.org/html/2508.03474v1)

2026-11-30 12:05:44–12:06:45 UTC，450 次事件盘口观测中有 30 次的买一价之和高于 1 pUSD，全部来自同一个 NBA 总冠军市场。这 30 次观测中，有买盘的各条腿都能按所示深度卖出 100 组。即使按最有利的报价卖出并扣掉估算的吃单费，所得现金仍比拆分成本少 2.86007 pUSD，还会留下 6 个结果的 YES 份额。轮询无法确认所有买单曾同时存在。 [第 8 课](../lessons/08-outcome-sum/)

2026-11-30 11:51:14.883–11:53:26.346 UTC，19 次买一价之和高于兑付额，差价都被手续费吃掉。按各腿卖一价买齐整组并计入估算的手续费，有 10 次报价仍低于兑付额。0.01 和 0.05 两个费率档各有一个事件，连续 5 轮都是如此。轮询未能证实各腿可以同时成交。 [第 18 课](../lessons/18-fee-band-by-category/)

逐腿收费给价格之和留出了一段可以长期维持的偏差。Zitzewitz 对 2016 至 2022 年 PredictIt 的研究记录了买价之和长期超过 110 美分的现象，扣费后仍有套利空间，持仓限额也约束了套利（搜索摘要，已与论文摘要核对）。Cheng 等人的 101 bps 中位数测于 NBA 市场不收费时。换用 2026 年 11 月体育市场的 0.05 档，价格接近 0.50 的两腿每腿每份最多付 1.25 美分。对成本约 1 美元的组合，这已超过约 1% 的回报。从一个中位数无法还原整批机会扣费后的收益（推算）。[Zitzewitz](https://www.nber.org/papers/w35845) · [Cheng et al.](https://arxiv.org/html/2605.00864v1)

### 约 1,000 美元的参与者面对什么条件

能成交的深度往往只有几十份，价格几秒就会变化。在 Cheng 等人 2026 年 2 至 3 月的 NBA 样本里，即使每次最多投入 100 美元、每次机会都能成交，手续费前的总收益也不到 800 美元（推算）。按平台 2026 年 11 月的返佣办法，挂单、吃单各自的 30 天加权成交量都要达到 20 万美元才有对应返佣（已核对）。[Cheng et al.](https://arxiv.org/html/2605.00864v1) · [Maker rebates](https://docs.polymarket.com/programs/maker-rebates.md) · [Taker rebates](https://docs.polymarket.com/programs/taker-rebates.md)

按平台文档，无争议时，提出结算结果约 2 小时后可以赎回。有争议时，全程约 4 至 6 天。投票也可能裁定双方各按每份 0.50 美元兑付（平台文档，已核对）。2025 年 3 月，约 700 万美元的乌克兰矿产协议市场在正式协议达成前结算为 Yes。平台承认结果出乎预期，并拒绝退款（媒体报道，已核对）。[Polymarket resolution](https://docs.polymarket.com/concepts/resolution.md) · [The Block](https://www.theblock.co/post/348171)

11 月 27 日的笔记记载，国际站有 36 个辖区在前端和 API 上都只许平仓（当日名单未核对）。到 2026 年 11 月 30 日，平台文档在该栏列了 39 项，含美国、英国、法国、德国、新加坡和台湾（已核对，按表推算）。调查没有找到 2026 年 3 月 30 日改费之后小账户净收益的测量。[Polymarket geographic restrictions](https://docs.polymarket.com/api-reference/geoblock.md)

## 逐课与文献对照

“一致”指课程观察到了文献所述机制或现象。“口径不同”指统计对象、取价或计费方式有差别。“无可比数字”指所引研究没有给出可以直接对照的测量值。文献数字的采样窗口和证据标签见上文。

| 课程 | 仓库观测结果 | 与文献的比较 |
| --- | --- | --- |
| [第 1 课　两个池子的价差](../lessons/01-two-pool-gap/) | 区块 26527856 的价差为 9.11 bps。即使不计价格冲击，价差也要达到 60.27 bps 才能覆盖两次兑换的手续费。 | 与 Wang 等人的结论**一致**。手续费决定盈利门槛，两个池子的报价还可以相差更远。 |
| [第 2 课　价差随时间的变化](../lessons/02-gap-over-time/) | 在区块 26518762–26527761 的 9,000 个区块中，只有 3 个在结束时价差仍在手续费带外。六次偏离各取模拟利润最高点，合计为 9.411879 USDC，未扣 gas。 | 与 Berg 等人的结果**一致**。两个样本中，主流代币到区块结束时仍有套利机会的情形都很少。重放数据无法确定谁能成交。 |
| [第 3 课　原子往返交易](../lessons/03-atomic-arb/) | 在区块 26527187 的本地 fork 上卖出 5 WETH 后，按整数报价算出的毛利与实际余额增量完全相同，均为 0.320685892563254695 WETH，未扣 gas。 | 与 Wang 等人的连续最优解**口径不同**。分叉验证了选定整数投入量的报价，其他投入量仍可能获得更高收益。 |
| [第 4 课　闪电兑换](../lessons/04-flash-swap/) | 在区块 26527219 的本地 fork 上卖出代币后，使用闪电兑换和自有资金做往返，扣除 gas 前各赚 0.320952741832085754 WETH。 | 闪电贷使用率**无可比数字**。Weintraub 等人统计已执行套利中使用闪电贷的比例，本课在 fork 上演示了本金如何筹得。 |
| [第 5 课　为交易位置付费](../lessons/05-paying-for-position/) | 在区块 26527294–26527309，排在每个区块前三位的交易中，20.8% 的优先费为零，后续位置为 2.6%。 | 取得交易位置的成本**无可比数字**。Goldphish 同时计入优先费和直接转账，本课从回执中未能识别直接付款方。 |
| [第 6 课　用交易所价格衡量池子盈亏](../lessons/06-pool-vs-exchange/) | 区块 26527329–26527841 的 42 笔兑换，按出块时间估值，全池净收益为 -1.867612 USDC。改用 12 秒后的价格，结果为 -1.396660 USDC。 | 与文献中的 LVR **口径不同**。全池盈亏包含手续费，计入每笔实际兑换。在这个窗口，取价时点会改变盈亏的正负。 |
| [第 7 课　YES 和 NO](../lessons/07-yes-no-sum/) | 2026-11-30 11:45:35–11:46:33 UTC，483 次时间戳相同、买卖报价齐全的观测中，YES 和 NO 的价格和数量逐档互为镜像，两边卖一价之和均未低于 1 pUSD。 | 与 Cheng 等人及 Dubach 描述的互补订单簿**一致**。定时采样可能漏掉短暂出现的报价。 |
| [第 8 课　互斥结果](../lessons/08-outcome-sum/) | 2026-11-30 12:05:44–12:06:45 UTC，450 次事件盘口观测中有 30 次买一价之和超过 1 pUSD，有买盘的各条腿都能按所示深度卖出 100 组。扣除估算的吃单费后，没有一次能凭卖出所得收回拆分成本。 | 与 Saguillo 等人按小时归集零手续费成交的**口径不同**。未售出的份额到结算时仍可能兑付。 |
| [第 9 课　长尾池对普查](../lessons/09-long-tail-census/) | 区块 26527857 有 764 个池对按报价可获毛利，只有 29 个的毛利超过固定的 gas 费用估算。 | 与 Goldphish 的结果**一致**。计入 gas 后，大多数候选都被筛掉了。本课未逐条路线测量 gas 或检验转账。 |
| [第 10 课　执行长尾池对的往返交易](../lessons/10-fork-check/) | 在区块 26527251 的本地分叉上，按记录的金额执行 29 个候选，21 个在买入时回滚，2 个在卖出时回滚。完成往返的 6 个在扣除 gas 前全部亏损。 | 与 Goldphish 的结果**一致**。部分候选因代币调用回滚而无法成交。该研究筛选高收入候选时采用了不同的收益门槛。 |
| [第 11 课　三池环](../lessons/11-three-hop-cycles/) | 区块 26527920 有 20 条三池路线的报价收益超过了估算的 gas 费用。按记录的投入量执行，16 笔回滚，4 笔完成往返后亏损。 | 与 Goldphish 先算投入量、再用 fork 检验的做法**一致**。只看储备报出的正收益无法判断实际能收回多少。 |
| [第 12 课　按区块开始时的储备估算 LVR](../lessons/12-lvr-by-the-book/) | 区块 26527348–26527847 中，500 个区块有 27 个在开头做模拟交易有利可图（5.40%）。扣除兑换费后的模拟收益合计为 5.68 USDC，相当于实收手续费的 6.98%。 | 与 Ahlroos 和 Eloranta 在手续费处理上**口径不同**。论文在 2023 年 4 月至 10 月估算套利收益占手续费的 22.3%，出现套利的区块占 6.6%。课程的窗口太短，无法比较两个时期的套利水平。 |
| [第 13 课　NegRisk 转换](../lessons/13-negrisk-convert-on-fork/) | 在 Polygon 区块 98218571 的本地 fork 上，该事件的转换费为 0 bps。转换一份 NO 退回 0 pUSD，把两个结果的 NO 各一份一起转换则退回 1 pUSD。两次试验最终都持有每个结果各一份 YES。 | Saguillo 等人的数据没有收录转换事件，故**无可比数字**。 |
| [第 14 课　代币为什么拒绝转账](../lessons/14-why-tokens-refuse/) | 在区块 26527825 的本地 fork 上，3,342 种路线与投入量组合中，291 种在扣除 gas 前盈利，涉及 5 种代币。没有一种超过预估 gas 费用。 | 与 Gan 等人描述的转账限制**一致**。有 5 个池在某一数量下能把代币转给买方，多要一个最小单位，买方就收不到代币。 |
| [第 15 课　用价格求交易路线](../lessons/15-routing-by-prices/) | 在区块 26,527,857，联立求价得到的整数路线用了 26 个池，比每次选取当时毛利最高的环路多赚 503,812,604,846 wei，均未扣 gas。 | 与 Diamandis 等人联立求价的方法**一致**。重放收益比理论上界少 11,030 wei。代币能否实际到账未经检验。 |
| [第 16 课　V3 的兑换计算](../lessons/16-v3-against-v2/) | 区块 19000000 的六个报价全部与 QuoterV2 一致。投入 1,000,000 USDC 的兑换跨过三个已初始化的 tick。两个方向的往返交易都以投入 0 USDC 为最优。 | 与 Goldphish 模拟 V3 兑换的做法**一致**。本课的兑换越过已初始化的边界后，下一步按新的流动性计算。 |
| [第 17 课　Base 上的静默调用](../lessons/17-probes-on-base/) | Base 区块 64,238,268–64,238,567 中，仅一个目标合约有符合筛选条件的环形交易。对它的 7 次调用中，有 2 次环形成交，5 次成功但没有日志。 | 与 Solmaz 等人通过调用轨迹确认 DEX 交互的**口径不同**。回执只记录调用成功且没有日志，无法判断内部调用了什么。 |
| [第 18 课　各费率档的手续费带](../lessons/18-fee-band-by-category/) | 2026-11-30 11:51:14.883–11:53:26.346 UTC，有 10 次买齐全部结果的卖盘报价低于兑付额，折价足以覆盖估算手续费，0.01 和 0.05 两个费率档各有 5 次。 | 与 Saguillo 等人统计零手续费成交的**口径不同**。本课对不同订单簿显示的挂单重复取价。 |
| [第 19 课　直接付款的占比](../lessons/19-direct-payments-over-time/) | 在区块 26527619–26528118，按 500 个区块合计，余额剩余净额占手续费收款方实测总收入的 41.65%。逐块计算占比，中位数为 11.70%。 | 同一窗口的直接付款总额**无可比数字**。Heimbach 等人把直接转账与其余区块价值分开核算。余额剩余净额还会受内部支出影响。 |
| [第 20 课　订单簿的镜像例外](../lessons/20-mirror-exceptions/) | 2026 年 11 月 30 日 11:54:07.187–11:59:10.220 UTC，19 次不一致中有 4 次达到稳定标准，其中 2 次涉及最优报价上的挂单量。 | 挂单量持续不一致的情形**无可比数字**。Cheng 等人按最优报价和该档可成交的数量筛选交易机会。 |
| [第 21 课　已执行的原子套利](../lessons/21-atomic-arbitrage-census/) | 区块 26,527,839–26,527,888 中，有 10 笔交易的回执符合简单环路的条件。7 笔经过两个池，3 笔经过三个池，有 9 笔的盈余是 WETH。 | 与 Goldphish 样本中短环路和 WETH 盈余最常见的观察**一致**。课程统计池地址，论文统计交易场所的合约地址。这个窗口只有 10 分钟，无法比较全市场出现这些交易的频率。 |
| [第 22 课　交易所与池子之间的套利痕迹](../lessons/22-cex-dex-footprints/) | 在区块 26527738..26527857，99 笔兑换中有 19 笔通过筛选，占三个池 WETH 成交量的 27.9%。 | 与 Heimbach 等人的**口径不同**。加上论文的最低小费和 gas 上限后，成交量占比降至 3.6%。数据中看不到交易所的对冲成交。 |
| [第 23 课　快速通道拍卖](../lessons/23-timeboost-rounds/) | 2026 年 9 月 22 日，Kairos 竞得当日全部 268 个已结算轮次。最后一个已结算轮次始于 9 月 23 日。11 月 30 日 00:00–09:00 UTC，已停用的合约在 540 个时段中均未记录竞得者。 | 与 Messias 和 Torres 报告的竞得者高度集中的结果**一致**。竞得份额以已结算的轮次为分母。 |
| [第 24 课　接近确定的价格](../lessons/24-near-certain-prices/) | 在原定于 2026-11-24 16:00–22:00 UTC 结束的市场中，0.95 门槛下的 306 个头寸有 7 个兑付为零。扣除估算手续费后，模拟平均收益率为 0.142%。 | 与 Gebele 和 Matthes 测算结算折价的**口径不同**。历史入场价缺少可成交的卖价和挂单深度可供核对。 |
| [第 25 课　两个平台上的同一事件](../lessons/25-same-event-two-venues/) | 2026 年 11 月 30 日 12:00:25.174–12:02:32.414 UTC，按买足 100 组计算，65 次报价中有 5 次的每组含费成本低于 1 美元。5 次都是在 Polymarket 买纽约 No，在 Kalshi 买纽约 Yes。 | 与 Gebele 和 Matthes 关于结算条件的观察**一致**。两边的温度区间和气象站都不同，两腿可能同时兑付为零。 |
| [第 26 课　往返交易的资金来源](../lessons/26-flash-loan-providers/) | 在区块 26527187 的本地 fork 上，Aave 收取 5 个基点的借款费。使用自有 WETH、Uniswap 闪电兑换和 Balancer 三种方式，扣除 gas 前各赚 0.320685196663856616 WETH。 | 各出借方的收费**无可比数字**。Weintraub 等人统计的是使用闪电贷融资的套利笔数。 |
| [第 27 课　从利润中付款](../lessons/27-paying-the-builder-from-profit/) | 在区块 26499325 的本地 fork 上，把收益的 75% 付给手续费收款方，比出价为零多用 16,477 gas。只有先成交的搜索者拿到了收益。 | 市场实际出价**无可比数字**。Chi 等人统计实际付款，本课的出价和顺序均由测试指定。 |
| [第 28 课　往返交易的 gas](../lessons/28-gas-of-a-round-trip/) | 在区块 26,499,325 的本地 fork 上，基线合约的交易回执计费 152,974 gas，已计入 calldata 开销和退款。汇编版本用了 142,814 gas。 | 与 amm-arb 按固定开销和每跳开销估算 gas 的**口径不同**。回执反映了这笔交易实际涉及的代币和存储访问。 |
| [第 29 课　StableSwap 与 V2](../lessons/29-stableswap-against-v2/) | 区块 16805001 的 18 个 Curve 报价与合约全部一致。边际价差为 31.06521 bps，低于覆盖手续费所需的 31.09338 bps。零投入使利润最大。 | 这个历史区块的两个池子**无可比数字**。所引研究介绍了模拟方法或一般的凹函数模型。 |
| [第 30 课　Base 上的原子套利](../lessons/30-arbitrage-census-on-base/) | 在 Base 区块 64,234,373–64,234,672，4 笔交易构成简单环路。其中 3 笔合计赚得 0.013911 USDC，赚得 WETH 的一笔有 97.87% 的毛利用来支付手续费。 | 与 Solmaz 等人的成功率**口径不同**。论文统计环形套利合约与 DEX 交互后实际兑换的比例，本课从回执统计已完成的环路。 |
| [第 31 课　三条链上的同一代币对](../lessons/31-gaps-across-chains/) | 2026 年 11 月 30 日 05:00–11:00 UTC，任意两条链的 WETH/USDC 价差都未覆盖两边的兑换费（各为 0/73）。每条腿交易 0.1 WETH，计入 gas 后的最小模拟亏损为 0.128951 USDC。 | 与 Öz 等人配对识别跨链成交的**口径不同**。本课只看一个代币对，每五分钟取一次报价，可能漏掉其间的成交。 |
| [第 32 课　Polymarket 的挂单](../lessons/32-resting-orders-on-polymarket/) | 2026-11-30 11:32:46.143–12:02:46.516 UTC，推算有 26 笔 YES 挂单成交。以 30 秒为目标时点，把挂单时的半价差和随后中间价的变动相加，每份平均为 −0.11154 美分。 | 与 Akey 等人按最终兑付结果估算盈亏的**口径不同**。本课用成交后盘口的中间价为假设成交估值，未计返佣。 |

## 结论

多数研究公开了找价差的方法。价差最终归谁，取决于谁拿到订单流、谁决定交易顺序，以及跨场所交易时谁在两边备有库存。几条链上，失败成本低的时候参与者较多，之后有的网络调整了尝试成本。相关机制包括 Base 的 gas target 和费用下限、Arbitrum 的费用下限和 Timeboost、Flashblocks、Solana 的 SIMD-0553 提案，以及 Monad 按 gas limit 收费。各自机制不同，提案也须与已经生效的调整区分。调查估计，在 Base 上以低成本反复上链找机会的时期大致为 2024 年 3 月至 2026 年初。[Base 研究](https://arxiv.org/html/2604.00234v1) · [Timeboost](https://arxiv.org/html/2509.22143v1) · [Solana 厂商报告](https://www.temporal.xyz/writing/motivating-a-resource-and-inclusion-fee) · [SIMD-0553](https://github.com/solana-foundation/solana-improvement-documents/pull/553) · [Monad gas pricing](https://docs.monad.xyz/developer-essentials/gas-pricing)

以太坊 L1 上没赢的私有 bundle 不上链，竞争体现在给出块方的出价上。Goldphish 的 Flashbots 套利样本中，单笔付出去的收入占比中位数超过九成。在 rollup 上，大量小额尝试的 gas 可以把价差耗尽。Arbitrum 提前出售排序优先权后，拍卖集中在两三家买方。Polymarket 在 2026 年也通过逐腿吃单费、吃单延迟和时间加权结算改变了交易条件。[Goldphish](https://www.usenix.org/system/files/usenixsecurity23-mclaughlin.pdf) · [Arbitrum 拍卖](https://arxiv.org/html/2509.22143v1) · [Polymarket changelog](https://docs.polymarket.com/changelog.md)

分叉上逐档改变输入金额，同一条路线的盈亏就可能变化，所以执行结果要与试过的金额一起读。收据则可以用相邻兑换的输入输出核对实际成交的环路。这两类证据都看不到交易所的成交，无法确定另一腿对冲的实际收益。 [第 14 课](../lessons/14-why-tokens-refuse/) · [第 21 课](../lessons/21-atomic-arbitrage-census/) · [第 22 课](../lessons/22-cex-dex-footprints/)
