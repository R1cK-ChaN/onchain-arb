> 本页译自 [README.md](README.md)，以英文版为准。

# 第 26 课：同一笔往返交易的四种资金来源

第 3 课中，交易者先向 Uniswap 支付 WETH，Uniswap 再把 USDC 转给 SushiSwap。第 4 课中，交易者通过闪电兑换先拿到 USDC，再用从 SushiSwap 换回的 WETH 偿付 Uniswap。两课的交易金额不同。本课把这两种做法与向 Aave、Balancer 借款的做法放在一起比较。四组实验的起始储备和交易规模都相同。

## 运行方法

使用 Python 3、Foundry 1.10.0 和本机已安装的 Solidity 0.8.30，从仓库根目录运行以下命令。

```bash
cd lessons/26-flash-loan-providers
python3 -B measure.py
python3 -B figures.py --offline --report data/measurement.json --output data/funding-costs.svg
```

脚本从免费的 dRPC 节点读取 Ethereum 区块 26527187。一次 Multicall3 请求就能读到两个池子的储备、Aave 的借款费率、Vault 的收费合约地址及其费率。Forge 通过只读代理获取并记录本地 fork 所需的状态，所有代币转账都在 Forge 内完成。运行中断后，再执行同一条命令就能接着读取。用 `measure.py --provider` 可以选择其他公共归档节点。不同节点的回复分开保存。PublicNode 在最初的实验中提供了数据，后来再读取同一历史状态时返回了 HTTP 403。见 [PF-22](../../docs/protocol-facts.md#pf-22)。

## 实验步骤

与第 3、4 课一样，测试把本地提供的 ETH 封装成 WETH，再向 SushiSwap 的 WETH/USDC 池子卖出 5 WETH。这个池子里的 WETH 随之变便宜。四组实验都从这笔卖出刚完成时的状态开始，沿用第 4 课在区块 26499359 的 fork 上投入的 4.411703929376820811 WETH，在 Uniswap V2 卖出 WETH，再用 USDC 到 SushiSwap 买回 WETH。使用自有资金的交易者一开始就持有这笔 WETH。另一名交易者的 WETH 和 USDC 初始余额都为零。见[第 3 课](../03-atomic-arb/)和[第 4 课](../04-flash-swap/)。

| 资金来源 | 最先到手的资金 | 如何结算 |
|---|---|---|
| 自有 WETH | 交易者已持有 WETH | 向 Uniswap 付款，让它把换出的 USDC 直接发给 SushiSwap，收下换回的 WETH。 |
| Uniswap V2 闪电兑换 | Uniswap 把第一笔兑换的 USDC 发给交易者 | 在回调中到 SushiSwap 兑换这笔 USDC，再把第一笔兑换应付的 WETH 发给 Uniswap。 |
| Aave V3 Core | Aave 借出 WETH | 完成两次兑换后向 Pool 授权，由它扣取 WETH 本金和借款费。 |
| Balancer V2 Vault | Vault 借出 WETH | 完成两次兑换，在回调返回前把 WETH 本金和借款费转给 Vault。 |

每组实验都用同样的两个整数报价核对两个池子的最终储备，根据交易者的 WETH 余额计算利润，并核对出借方和费用收取合约实际留下了多少 WETH。见[四种交易路径的实现](src/FundingComparison.sol)和[fork 测试](test/FundingComparison.t.sol)。池子地址、费率和回调规则见 [PF-4](../../docs/protocol-facts.md#pf-4)、[PF-9](../../docs/protocol-facts.md#pf-9) 和 [PF-103 至 PF-105](../../docs/protocol-facts.md#pf-103)。

## 区块 26527187 的本地 fork 观测结果

在这个区块（2026-11-30 09:26:47 UTC），模拟卖出 5 WETH 得到 7,667.011989 USDC。随后，每组实验中 Uniswap 都转出 7,270.682712 USDC，SushiSwap 都返还 4.732389126040677427 WETH。Aave 的 Pool 报出的借款费率为 5 个基点，Vault 的费用收取合约报出的费率为零。

| 资金来源 | 额外借款费（WETH） | 扣除借款费、未扣 gas 的利润（WETH） | gas 用量 |
|---|---:|---:|---:|
| 自有 WETH | 0 | 0.320685196663856616 | 135,849 |
| Uniswap V2 闪电兑换 | 0 | 0.320685196663856616 | 162,544 |
| Aave V3 Core | 0.002205851964688411 | 0.318479344699168205 | 266,341 |
| Balancer V2 Vault | 0 | 0.320685196663856616 | 192,151 |

![在区块 26527187 的本地 fork 上，使用自有 WETH 的 gas 用量最少（135,849）。Aave V3 Core 的 gas 用量最多（266,341），也只有这条路径额外收取借款费。](figures/funding-costs.svg)

两次兑换的手续费都已计入各自的输出量。在闪电兑换一行中，Uniswap 也是出借方。它收取的 WETH 和付出的 USDC 都和自有资金一行完全相同。按这个投入量，四条路径的第一笔兑换都要付 0.3% 的手续费，约合 0.01323511 WETH。Aave 储备对应的 aToken 合约持有的 WETH 增加了，增加额就是 Aave 另收的借款费。见 [PF-103](../../docs/protocol-facts.md#pf-103) 和 [PF-104](../../docs/protocol-facts.md#pf-104)。

表中的 gas 用量来自 Foundry 1.10.0 中单独执行的一笔 `run` 交易。读数包括交易的固有 gas 和 calldata 的 gas 开销，已扣除交易的 gas 退款。部署、把 ETH 封装成 WETH、模拟卖出和测试断言都在测量范围之外。见 [Foundry gas 快照](https://getfoundry.sh/reference/cheatcodes/gas-snapshots/)。

## 如何解读结果

交易者向这三个出借方借款都无须提供抵押品。还款检查一旦失败，这次闪电兑换或贷款就会回滚，在这次调用中完成的交易也会一并撤销。区块 26527187 的三组不还款实验显示了各个出借方在哪一步检查还款。

- **Uniswap** 先把 USDC 转给交易者，再调用交易者的回调。交易者在回调中把这笔 USDC 转给 SushiSwap，完成第二次兑换，随后直接返回，没有支付 WETH。最初的 Uniswap 兑换此时以 `UniswapV2: INSUFFICIENT_INPUT_AMOUNT` 回滚。如果收到了输入，池子还会检查扣除手续费后的两项余额的乘积。见 [PF-7](../../docs/protocol-facts.md#pf-7) 和 [PF-9](../../docs/protocol-facts.md#pf-9)。
- **Aave** 借出 WETH。交易者在回调中完成两次兑换，手里的 WETH 足以还款，但返回前没有给 Pool 授权。Pool 调用 `transferFrom` 扣取本金和借款费时，WETH9 回滚，未返回错误数据。外层的测试合约捕获了借款调用的失败，随后继续核对池子储备和各方余额。见 [PF-104](../../docs/protocol-facts.md#pf-104)。
- **Balancer** 借出 WETH。交易者在回调中完成两次兑换，随后直接返回，没有向 Vault 还款。Vault 将当前的 WETH 余额与放款前记录的余额比较。本金未到账，触发了 `BAL#515`。成功还款还需付清借款费。见 [PF-105](../../docs/protocol-facts.md#pf-105)。

每次回滚后，两个池子的储备都恢复到卖出后的水平，出借方的 WETH 余额恢复到放款前的水平，借款方的两种代币余额仍为零。之前卖出 5 WETH 的交易仍然有效。

另有两个测试在同一 fork 上让 Vault 查询费率时得到 1 个基点。在卖出 5 WETH 的实验中，Vault 将借款费向上取整，得到 441,170,392,937,683 wei 的 WETH。费用收取合约收到了这笔费用，Vault 的 WETH 余额回到放款前的水平。另一次只借了 1 wei 的 WETH，费用向上取整后也是 1 wei。借款方只还了本金，Vault 以 `BAL#602` 回滚。表中使用的是该区块实际读到的零费率。

如果价差很小，扣除两次兑换手续费后的收益必须能支付借款费**和** gas，交易才有利可图。在区块 26527187 的 fork 上，另一组测试保持投入量相同，把模拟卖出的规模减到 2.5 WETH。按两次兑换的报价，收益为 0.001884119428790362 WETH。还没扣 gas，Aave 的借款费就已比收益高出 0.000321732535898049 WETH。交易者合约在发起第二次兑换前以 `no WETH profit` 回滚。从同样的卖出后储备出发，使用 Balancer 零费率贷款的交易者还清了本金，实际留下的收益与报价相符。例如，假设每单位 gas 的价格为 1 gwei，按上面测得的 192,151 gas 计算，成本就是 0.000192151 ETH。按这个价格和用量，即使价差较小，收益仍能覆盖 Balancer 路径的成本。见 [PF-6](../../docs/protocol-facts.md#pf-6)。

## 本课无法回答的问题

卖出交易是模拟的。单凭这个区块，无法判断价差多久会出现一次，也无法判断抢到利用价差的交易顺位要花多少钱。比较时固定了投入量，没有针对各个出借方分别优化。只有卖出 5 WETH 后的四条路径对比测量了 gas。

## 离线检查

2026-12-01 UTC，我们从空缓存开始，复跑了区块 26527187，区块哈希为 `0x2409bfa3982787f9a2a103f145214740aaab8a32c6868d59f77b33d3a07865ba`。dRPC 成功响应了 108 次请求，另有 27 次返回 HTTP 429。等待重试并从断点续跑后，11 项 Forge 测试全部通过。四条路径的 gas、费用、利润，两次兑换的输出量、小额卖出的结果、向上取整的费用和各项回滚结果均与原文一致。按假定 gas 价格算出的成本和图也一致。历史状态只取自 dRPC。

`data/fork-rpc.sqlite3` 压缩保存了 135 次请求的原始回复，并记录主机名、方法、参数、UTC 时间、尝试次数、HTTP 状态和节点返回的 Retry-After 值。`data/forge-26527187.json.gz` 保存 Forge 输出的原始 JSON，含日志、gas 快照和调用轨迹。`data/run-26527187.json` 保存输入和 Forge 输出的校验值。测试通过 RPC 发送的交易数为零，每次隔离执行的调用都有 Forge 轨迹，四条路径各有 gas 快照。指定的旧缓存位置没有原实验的证据目录。

安装相同版本的 Foundry 和 Solidity 后，在本课目录执行以下命令。重放会读取保存的区块头、账户和合约存储，重新运行同一组 Solidity 测试，并根据 Multicall3 读到的储备重算两次兑换。整个过程无需联网或启动本地节点。

```bash
python3 -B measure.py --offline > data/replay.json
cmp data/measurement.json data/replay.json
python3 -B figures.py --offline --report data/replay.json --output data/replay.svg
cmp data/funding-costs.svg data/replay.svg
cmp figures/funding-costs.svg data/replay.svg
```

断网重放生成的报告和 SVG 均与在线结果逐字节一致。在仓库根目录运行 `sh lessons/26-flash-loan-providers/data/replay.sh` 即可重复这两项比较。以下检查在本课目录运行，即使 `data/` 是空的也能执行。

```bash
python3 -B -m unittest discover -v
~/.foundry/bin/forge fmt --check
~/.foundry/bin/forge test --offline --match-contract FundingMathTest -vv
```
