> 本页译自 [protocol-facts.md](protocol-facts.md)，以英文版为准。

# Protocol facts

这里记录协议和链的行为。每条都注明来源和核查日期，课程按编号引用。编号永久保留，不得重排或复用。除非条目另有说明，均指 Ethereum 主网。

### PF-1

USDC 是 ERC-20 代币，合约地址为 `0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48`，有 6 位小数。WETH 也是 ERC-20 代币，合约地址为 `0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2`，有 18 位小数。

另见 PF-103、PF-117。
- **Source:** 在区块 26499215 读取了两个合约的 `symbol()` 和 `decimals()`。未与发行方公布的地址清单核对。
- **Checked:** 2026-11-26

### PF-2

Uniswap V2 的工厂合约地址为 `0x5C69bEe701ef814a2B6a3EDD4B1652CB9cc5aA6f`，SushiSwap V2 的工厂合约地址为 `0xC0AEe478e3658e2610c5F7A4A2E1777cE9e4f2Ac`。两个工厂的 `getPair(tokenA, tokenB)` 都返回这对代币的池地址。如果池不存在，就返回零地址。

另见 PF-25、PF-68、PF-81、PF-149。
- **Source:** [Uniswap V2 部署清单](https://docs.uniswap.org/contracts/v2/reference/smart-contracts/v2-deployments)、[Sushi CPAMM 合约](https://docs.sushi.com/contracts/cpamm)。在区块 26499213 调用 `getPair` 查询了 USDC/WETH。
- **Checked:** 2026-11-26

### PF-3

V2 交易对合约提供 `token0()` 和 `getReserves()`。`getReserves()` 返回 `reserve0` 和 `reserve1`，分别以 `token0` 和 `token1` 的最小单位计量。PF-2 所列两个工厂的 USDC/WETH 交易对都以 USDC 为 `token0`。

另见 PF-5、PF-20、PF-24、PF-81、PF-149。
- **Source:** 在区块 26499213 读取了两个交易对的 `token0()` 和 `getReserves()`。
- **Checked:** 2026-11-26

### PF-4

投入 `amountIn` 进行兑换时，若两种代币的储备分别为 `reserveIn` 和 `reserveOut`，则输出量按下式计算。

```
amountOut = (amountIn * 997 * reserveOut) / (reserveIn * 1000 + amountIn * 997)
```

计算采用整数运算，结果向下取整。池子收取输入量的 0.3% 作为手续费。SushiSwap V2 池采用相同的公式和费率。

另见 PF-7、PF-9、PF-103、PF-126、PF-133。
- **Source:** [UniswapV2Library.getAmountOut](https://github.com/Uniswap/v2-periphery/blob/master/contracts/libraries/UniswapV2Library.sol)。在区块 26499215 取三个输入量，将公式结果分别与 Uniswap V2 路由合约（`0x7a250d5630B4cF539739dF2C5dAcb4c659F2488D`）和 SushiSwap 路由合约（`0xd9e1cE17f2641f24aE83637ab66a2cca9C378B9F`）的 `getAmountOut` 返回值比较，结果均相同。未与公开清单核对这两个路由地址。
- **Checked:** 2026-11-26

### PF-5

V2 交易对每次写入新储备时都会发出 `Sync(uint112 reserve0, uint112 reserve1)` 事件，包括兑换、铸造、销毁和调用 `sync()` 之后。事件记录更新后的储备，日志主题为 `0x1c411e9a96e071241c2f21f7726b17ae89e3cab4c78be50e062b03a9fffbbad1`。同一交易对在一个区块内可以多次发出 `Sync`，最后一次记录的储备与该区块的 `getReserves()` 返回值相同。

另见 PF-3、PF-20、PF-80、PF-125、PF-150。
- **Source:** [UniswapV2Pair.sol](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol) 的 `_update` 发出 `Sync`，`mint`、`burn`、`swap` 和 `sync` 都会调用它。在区块 26499246，PF-3 所列两个交易对各自最后一次 `Sync` 的数据均与同一区块的 `getReserves()` 返回值相同。
- **Checked:** 2026-11-26

### PF-6

RPC 回执给出执行消耗的 gas 和实际单价。发送方支付的执行费为 `gasUsed * effectiveGasPrice`。其中按区块基础费率计算的 `gasUsed * baseFeePerGas` 会被销毁，余款作为优先费支付给该区块的费用接收方。对于 blob 交易，回执还给出 `blobGasUsed` 和 `blobGasPrice`。两者相乘就是要销毁的金额，单位为 wei。即使执行失败，发送方也要承担这笔费用。回执中没有列出内部 ETH 转账的字段。

另见 PF-12、PF-64、PF-123。
- **Source:** [EIP-1559](https://eips.ethereum.org/EIPS/eip-1559)、[EIP-4844 的 gas 计费规则](https://eips.ethereum.org/EIPS/eip-4844#gas-accounting)、[Ethereum 执行层 API 的回执字段](https://ethereum.github.io/execution-apis/api/methods/eth_getTransactionReceipt/)。
- **Checked:** 2026-11-30

### PF-7

任何人都可以调用 V2 交易对的 `swap(amount0Out, amount1Out, to, data)`。交易对先转出请求的数量。如果 `data` 非空，交易对就回调 `to`。最后交易对读取自身余额。对每种代币，交易对按 `amountIn = max(balance - (oldReserve - amountOut), 0)` 计算输入量。在输出为零的一侧，余额超出原储备的部分全都计入输入。输入代币可以在调用前或回调期间转入。

至少一种代币的输入量必须大于零。交易对分别计算两种代币的 `adjusted = 1000 * balance - 3 * amountIn`。如果两个调整后余额的乘积小于 `1000 * 1000 * oldReserve0 * oldReserve1`，调用就会回滚。

另见 PF-4、PF-9、PF-23、PF-74、PF-103、PF-125、PF-150。
- **Source:** [UniswapV2Pair.sol](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol) 中的 `swap`。此处的输入量计算现已计入同种代币的转出量。在区块 26499325 的本地分叉上，按 PF-4 算出的输出量在 PF-3 的两个交易对中都成功完成了兑换。
- **Checked:** 2026-11-30

### PF-8

调用 PF-1 中 WETH 合约的 `deposit()` 并转入 ETH，调用方会获得等量的 WETH。

另见 PF-103、PF-109。
- **Source:** 在区块 26499325 的本地分叉上，调用 `deposit()` 后，存入的金额可以全额以 WETH 转出。未查阅合约源码。
- **Checked:** 2026-11-26

### PF-9

调用 Uniswap V2 交易对的 `swap`（PF-7）且 `data` 非空时，交易对先向 `to` 转出请求的数量，再调用 `to` 的 `uniswapV2Call(sender, amount0Out, amount1Out, data)`。其中 `sender` 是调用 `swap` 的地址。回调返回后，交易对才执行 PF-7 中的付款检查。因此可以先使用转出的代币，再在回调结束前付清。两种代币都可以用来付款。如果检查失败，整个调用都会回滚，包括先前的转出。Uniswap 称这种操作为闪电兑换。

另见 PF-4、PF-7、PF-23、PF-74、PF-103、PF-125、PF-150。
- **Source:** [UniswapV2Pair.sol](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol) 中的 `swap`、[闪电兑换指南](https://docs.uniswap.org/contracts/v2/guides/smart-contract-integration/using-flash-swaps)。在区块 26499359 的本地分叉上，从 PF-3 的 Uniswap 交易对取出 USDC，在回调内用 WETH 按 PF-4 的价格偿还，交易对接受了这笔付款。少付 1% 时，调用回滚并报错 `UniswapV2: K`。未在 SushiSwap 交易对上测试。
- **Checked:** 2026-11-26

### PF-10

信标链提款会在交易之外直接增加接收地址的余额，无需满足其他条件。区块会列出其中的提款。每笔都有一个 `address` 和一个以 gwei 计量的 `amount`。

- **Source:** [EIP-4895](https://eips.ethereum.org/EIPS/eip-4895)
- **Checked:** 2026-11-26

### PF-11

专门的区块构建者负责排列交易并组装成完整区块。使用 MEV-Boost 时，构建者把区块发给中继，验证者从构建者市场选取区块，无须自行构建。

- **Source:** [ethereum.org 的最大可提取价值说明](https://ethereum.org/en/developers/docs/mev/)、[Flashbots 的 MEV-Boost 简介](https://docs.flashbots.net/flashbots-mev-boost/introduction)。
- **Checked:** 2026-11-26

### PF-12

一个交易包由一笔或多笔交易组成，提交给构建者，指定目标区块，并按给定顺序执行。包内任一交易回滚，整个包就会失效，无法入块。例外是该交易的哈希已列入允许回滚的清单。对于交易直接转给区块费用接收方（`block.coinbase`）的 ETH，Flashbots 构建者按与交易费中的 ETH 相同的方式计入。未查阅其他构建者的规则。

另见 PF-6。
- **Source:** [交易包说明](https://docs.flashbots.net/flashbots-auction/advanced/understanding-bundles)、[向区块费用接收方付款](https://docs.flashbots.net/flashbots-auction/advanced/coinbase-payment)。
- **Checked:** 2026-11-26

### PF-20

V2 交易对的 `getReserves()` 返回的第三个值是 `blockTimestampLast`，即该交易对最近一次写入新储备时所在区块的时间戳对 2^32 取模的结果。写入储备的 `_update` 也会发出 `Sync`（PF-5）。设当前区块的时间戳为 `now`，`(now - blockTimestampLast) mod 2^32` 就是自上次写入以来经过的秒数对 2^32 取模的结果。仅凭存储的值无法区分相隔一个完整时间戳周期的两次写入。

另见 PF-3、PF-5。
- **Source:** [UniswapV2Pair.sol](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol) 中的 `_update` 和 `getReserves`。在区块 26499575 读取 PF-3 所列两个交易对的该字段，并与它们各自最后一次 `Sync` 所在区块（26499518 和 26499465）的时间戳比较，结果均相同。未在其他交易对上核查。
- **Checked:** 2026-11-30（根据合约源码说明了时间戳回绕时如何计算经过的时间）。

### PF-21

V2 工厂把它创建的每个交易对都存入 `allPairs`。可以按下标读取交易对，用 `allPairsLength()` 读取总数。每个交易对只在创建时加入一次，此后永不移除。在区块 26499575，PF-2 的 SushiSwap 工厂有 4,843 个交易对，Uniswap V2 工厂有 528,717 个。

另见 PF-24。
- **Source:** [UniswapV2Factory.sol](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Factory.sol) 中的 `createPair`。分别调用两个工厂的 `allPairsLength()` 读取总数。只核实了 SushiSwap 工厂支持相同的调用，未比对两个工厂的代码。
- **Checked:** 2026-11-26

### PF-22

Multicall3 的合约地址为 `0xcA11bde05977b3631167028862bE2a173976CA11`。它的 `aggregate3((address target, bool allowFailure, bytes callData)[])` 按给定顺序执行各个调用，为每个调用返回 `(bool success, bytes returnData)`。用 `eth_call` 指定区块，一次请求就能读取多个合约在该区块的状态。

另见 PF-63。
- **Source:** 地址和接口见 [mds1/multicall3 的 README](https://github.com/mds1/multicall3/blob/main/README.md)。在区块 26499575 对 PF-3 的两个交易对分别直接调用 `getReserves()`，再通过 `aggregate3` 调用，两种方式的结果相同。
- **Checked:** 2026-11-26

### PF-23

V2 交易对通过底层调用执行代币合约的 `transfer(to, amount)` 来发送代币。如果该调用回滚或返回 `false`，交易对就回滚并报错 `UniswapV2: TRANSFER_FAILED`。交易对会丢弃代币合约返回的回滚原因。在 `swap` 中，若请求的两个输出量都为零，交易对就回滚并报错 `UniswapV2: INSUFFICIENT_OUTPUT_AMOUNT`。若根据余额算出的两个输入量都为零（PF-7），就回滚并报错 `UniswapV2: INSUFFICIENT_INPUT_AMOUNT`。若按手续费调整后的余额乘积小于 PF-7 要求的值，则报错 `UniswapV2: K`。若要存储的余额超过 2^112 - 1，就回滚并报错 `UniswapV2: OVERFLOW`。

另见 PF-7、PF-9。
- **Source:** [UniswapV2Pair.sol](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol) 中的 `_safeTransfer`、`_update` 和 `swap`。在区块 26499575 的本地分叉上，第 10 课观察到其中三种错误，即 `TRANSFER_FAILED`、`OVERFLOW` 和 `INSUFFICIENT_OUTPUT_AMOUNT`。两种金额为零的错误都要求交易对两侧的相应金额同时为零。
- **Checked:** 2026-11-30

### PF-24

Uniswap V2 和 SushiSwap V2 的工厂在创建交易对时都会对两个代币地址排序。地址较小的是 `token0`，较大的是 `token1`，所以同一组代币在两个平台上的顺序相同。

在区块 26503367，第 11 课读取了全部 4,843 个 SushiSwap 池的 `token0()` 和 `token1()`。对于 1,935 个 Uniswap 池，该课采用查询 `getPair` 时的代币顺序。如果 SushiSwap 有相同的交易对，就沿用 SushiSwap 的顺序。其余 WETH 交易对按地址排序。

另见 PF-3、PF-21、PF-81、PF-149。
- **Source:** [Uniswap 工厂](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Factory.sol)和 [SushiSwap 工厂](https://github.com/sushiswap/v2-core/blob/master/contracts/UniswapV2Factory.sol)中的 `createPair`。搜索覆盖 6,778 个池，[第 11 课的分叉比对](../lessons/11-three-hop-cycles/README.md)只核对了已保存的 41 条路径的报价。该课在同一区块逐跳读取 `token0()` 和储备。使用已保存的输入量时，全部 41 个报价均与搜索结果相同。
- **Checked:** 2026-11-30

### PF-25

DAI 是 ERC-20 代币，合约地址为 `0x6B175474E89094C44Da98b954EedeAC495271d0F`，有 18 位小数。Uniswap V2 的 USDC/DAI 交易对地址为 `0xAE461cA67B15dc8dc81CE7615e0320dA1A9aB8D5`。

另见 PF-2、PF-117。
- **Source:** 在区块 26503367 读取了合约的 `decimals()` 和 `symbol()`（“DAI”），也读取了 PF-2 中 Uniswap V2 工厂的 `getPair(DAI, USDC)`。未与发行方公布的清单核对代币地址。
- **Checked:** 2026-11-27

### PF-55

Ethereum 上的 Uniswap V3 工厂地址为 `0x1F98431c8aD98523631AE4a59f267346ea31F984`。它的 `getPool` 接受两个代币地址和以百万分之一为单位的费率，两个地址可按任意顺序传入。在区块 19000000，用 USDC、WETH 和费率 500 查询，返回的池地址为 `0x88e6A0c2dDD26FEEb64F039a2c41296FcB3f5640`。该池返回的 token0 是 USDC，token1 是 WETH，tick 间距为 10。主网 QuoterV2 的地址为 `0x61fFE014bA17989E743c5F6cB21bF9697530B21e`。

另见 PF-57、PF-68、PF-81。
- **Source:** 主网地址见 [Uniswap 的 Ethereum 部署清单](https://developers.uniswap.org/docs/protocols/v3/deployments/v3-ethereum-deployments)。两种查询顺序见 [UniswapV3Factory.createPool](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Factory.sol)。第 16 课在区块 19000000 读取了工厂和池合约。
- **Checked:** 2026-11-30

### PF-56

在 V3 中，将 token1/token0 的价格按两种代币的最小单位表示，取平方根再乘以 2^96，就得到 `slot0.sqrtPriceX96`。将这个值平方后除以 2^192，就能还原价格。tick `t` 对应的价格在取整前为 `1.0001^t`。`TickMath.getSqrtRatioAtTick` 使用固定的整数因子计算，在将平方根转换为 Q64.96 时向上取整。`slot0.tick` 记录边界哪一侧的区间当前有效。价格恰好位于边界时，仅从价格推算 tick 可能会选错一侧。

另见 PF-57、PF-58、PF-75。
- **Source:** [IUniswapV3PoolState.slot0](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/interfaces/pool/IUniswapV3PoolState.sol) 和 [TickMath](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/libraries/TickMath.sol)。
- **Checked:** 2026-11-30

### PF-57

在指定输入量的兑换中，V3 每一步先将扣除费用后可用的输入量向下取整。设当前有效流动性为 `L`，两个已缩放的平方根价格满足 `a <= b`，则 token0 的数量变化为 `L * 2^96 * (b-a) / (a*b)`，token1 的数量变化为 `L * (b-a) / 2^96`。输入量向上取整，输出量向下取整。如果净输入足以达到目标价格，费用为 `ceil(inputUsed * fee / (1000000 - fee))`。如果这一步在区间内部结束，设 `s` 为起始的已缩放平方根价格，`n` 为净输入，且 `k = L * 2^96`。输入 token0 时，结束时的缩放平方根价格为 `ceil(k*s / (k+n*s))`。如果分母会溢出 256 位，核心合约改用 `ceil(k / (floor(k/s)+n))`。输入 token1 时，结束时的缩放平方根价格为 `s + floor(n*2^96/L)`。从这一步的总输入量中扣除实际价格变动所用的输入量，余下的就是费用。

另见 PF-55、PF-56。
- **Source:** [SwapMath.computeSwapStep](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/libraries/SwapMath.sol) 和 [SqrtPriceMath](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/libraries/SqrtPriceMath.sol)。第 16 课在区块 19000000 将六组指定输入量的输出及结束价格与 QuoterV2 的结果作了比较。
- **Checked:** 2026-11-30

### PF-58

V3 每次搜索位图中一个 256 位的字。将 tick 除以池的 tick 间距，就能确定它在位图中的位置。查询时，负 tick 的除法结果向下取整。池的 `liquidity()` 返回当前 tick 上有效的流动性。一步兑换可以在一个已初始化的 tick 结束，也可以在当前字中没有合适的位时停在该字的边缘。到达已初始化的 tick 时，若价格上升，就把该 tick 的有符号 `liquidityNet` 加到有效流动性上。若价格下降，就减去这个值。继续向上搜索时，从刚到达的 tick 开始。向下搜索时，从低一个 tick 的位置开始。

另见 PF-56、PF-59、PF-75。
- **Source:** [TickBitmap.nextInitializedTickWithinOneWord](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/libraries/TickBitmap.sol) 和 [UniswapV3Pool.swap](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Pool.sol)。
- **Checked:** 2026-11-30

### PF-59

QuoterV2 的 `quoteExactInputSingle` 调用池的兑换函数，在回调中通过回滚把收到的数量和结束价格传回报价合约。价格限制为零时，采用协议价格边界内侧一个单位处的极限价格。报价合约还根据起止 tick 下标之间的位图统计 tick 数量。端点取整可能把实际价格路径之外的位也计入。在区块 19000000，对 PF-55 的池输入 1,000,000 USDC 时，计数包含 tick 197780，而兑换实际在 tick 197789 结束。

另见 PF-58、PF-60。
- **Source:** [QuoterV2](https://github.com/Uniswap/v3-periphery/blob/v1.3.0/contracts/lens/QuoterV2.sol) 和 [PoolTicksCounter](https://github.com/Uniswap/v3-periphery/blob/v1.3.0/contracts/libraries/PoolTicksCounter.sol)。第 16 课在区块 19000000 将返回的计数与兑换实际到达的已初始化边界作了比较。
- **Checked:** 2026-11-30

### PF-60

在 V3 兑换中，池先将输出代币转给指定接收方，再调用发起方的 `uniswapV3SwapCallback`。某种代币的数量变化为正，表示调用方应付的数量。池会检查输入代币的余额增量是否至少达到该数量。QuoterV2 通过回滚结束回调，并在回滚数据中给出报价。它的 gas 估算只计量这次尝试调用池合约的消耗。实际支付输入代币以及走完两跳路径的 gas 消耗需要另行测量。

另见 PF-59、PF-69、PF-75、PF-80。
- **Source:** [UniswapV3Pool.swap](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Pool.sol) 和 [QuoterV2.quoteExactInputSingle](https://github.com/Uniswap/v3-periphery/blob/v1.3.0/contracts/lens/QuoterV2.sol)。第 16 课在区块 19000000 的本地分叉上，分别用两种代币在回调中完成了付款。
- **Checked:** 2026-11-30

### PF-74

Uniswap V2 交易对在兑换时发出 `Swap(address,uint256,uint256,uint256,uint256,address)` 事件。日志的第一个主题是
`0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822`。接下来的两个主题分别记录调用方（`sender`）和输出代币的接收方（`to`）。
数据区的四个无符号整数依次为 `amount0In`、`amount1In`、`amount0Out` 和 `amount1Out`。下标对应交易对的 `token0()` 和 `token1()`。交易对根据余额推算输入量（PF-7）。输出量是交易对要求代币合约转出的数量。如果兑换触发了回调，交易对会等回调返回后再发出事件。

另见 PF-7、PF-9、PF-69、PF-80、PF-125、PF-150。
- **Source:** [UniswapV2Pair.sol，v1.0.1](https://github.com/Uniswap/v2-core/blob/v1.0.1/contracts/UniswapV2Pair.sol)（`Swap`、`swap`、`token0`、`token1`）。日志主题用 `cast keccak` 算出。
- **Checked:** 2026-11-30

### PF-75

Uniswap V3 池在兑换时发出 `Swap(address,address,int256,int256,uint160,uint128,int24)` 事件。日志的第一个主题是
`0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67`。接下来的两个主题分别记录调用方（`sender`）和输出代币的接收方（`recipient`）。
数据区的前两个字分别记录池中 `token0()` 和 `token1()` 的有符号数量。正数表示应付给池的数量。负数的绝对值是池付出的数量。其余字段记录兑换结束时的价格 `sqrtPriceX96`、活跃流动性和 tick。池在兑换回调结束后发出事件。

另见 PF-56、PF-58、PF-60、PF-69、PF-80。
- **Source:** [IUniswapV3PoolEvents.sol，v1.0.0](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/interfaces/pool/IUniswapV3PoolEvents.sol)、[池的代币查询函数](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/interfaces/pool/IUniswapV3PoolImmutables.sol)和 [UniswapV3Pool.swap](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Pool.sol)。日志主题用 `cast keccak` 算出。
- **Checked:** 2026-11-30

### PF-76

Tether 在 Ethereum 上的 USD₮ 合约地址为 `0xdac17f958d2ee523a2206206994597c13d831ec7`。合约返回的代币符号为 `USDT`，小数位数为 6。

另见 PF-81、PF-116、PF-117。
- **Source:** [Tether 支持的协议中关于 Ethereum 网络的说明](https://tether.to/en/supported-protocols/)列出了该地址。在区块 26527180（`0xdaf88386ab49598c79a7f4e263658493f2223abf4d1bba7fdb5672888de859e5`），一次 Multicall3 调用（PF-22）读到 `symbol()` 返回 `USDT`，`decimals()` 返回 6。
- **Checked:** 2026-11-30

### PF-80

Uniswap V2 交易对发出的 `Swap` 事件在数据区记录四个无符号数量，依次是 `amount0In`、`amount1In`、`amount0Out`、`amount1Out`。对吃单方来说，每种代币的净收入等于输出量减去输入量。V3 的 `Swap` 事件用前两个数据字记录池中两种代币余额的有符号变化。分别取相反数，就得到吃单方对这两种代币的净收支。V4 由 PoolManager 发出 `Swap` 事件，日志主题也不同。ERC-20 的转账和授权、WETH 的存入和提取，以及 V2 交易对的 `Sync`（PF-5），各有独立的事件签名。

另见 PF-5、PF-60、PF-68、PF-69、PF-74、PF-75、PF-125、PF-150。
- **Source:** [V2 交易对](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol)、[V3 池事件](https://github.com/Uniswap/v3-core/blob/main/contracts/interfaces/pool/IUniswapV3PoolEvents.sol)、[V4 PoolManager](https://github.com/Uniswap/v4-core/blob/main/src/interfaces/IPoolManager.sol)、[ERC-20 事件](https://eips.ethereum.org/EIPS/eip-20#events)、[WETH9](https://github.com/gnosis/canonical-weth/blob/master/contracts/WETH9.sol)。第 22 课在区块 26526888..26527187 将 V2 和 V3 的池日志与交易回执逐一对应。V4 的事件主题仅用于统计额外的兑换次数。
- **Checked:** 2026-11-30

### PF-81

USDT 的地址是 `0xdac17f958d2ee523a2206206994597c13d831ec7`，小数位数为 6。Uniswap V3 工厂 `0x1f98431c8ad98523631ae4a59f267346ea31f984` 按代币对和费率档位返回池地址。档位 500 表示 0.05%。下表中的工厂查询结果和代币顺序均读取于区块 26527187。

| 池 | 地址 | token0 | token1 |
|---|---|---|---|
| Uniswap V2 USDC/WETH | `0xb4e16d0168e52d35cacd2c6185b44281ec28c9dc` | USDC | WETH |
| Uniswap V3 USDC/WETH 500 | `0x88e6a0c2ddd26feeb64f039a2c41296fcb3f5640` | USDC | WETH |
| Uniswap V3 WETH/USDT 500 | `0x11b815efb8f581194ae79006d24e0d814b7697f6` | WETH | USDT |

另见 PF-2、PF-3、PF-24、PF-55、PF-68、PF-76、PF-103、PF-116、PF-117、PF-149。
- **Source:** [Tether 支持的协议](https://tether.to/en/supported-protocols/)、[Uniswap V3 部署地址](https://developers.uniswap.org/docs/protocols/v3/deployments/v3-ethereum-deployments)、[V3 工厂接口](https://github.com/Uniswap/v3-core/blob/main/contracts/interfaces/IUniswapV3Factory.sol)。第 22 课读取了 `getPair`（PF-2）、`getPool`、每个池的两个代币地址，以及三种代币的 `decimals()`。这些结果通过 PF-22 的方法一次取得。
- **Checked:** 2026-11-30

### PF-82

在执行层 RPC 的返回结果中，`receipt.from` 表示交易发送方。`receipt.logs` 包含整笔交易发出的事件。`logIndex` 表示日志在区块中的位置，`transactionIndex` 表示交易在区块中的位置，从零开始计数。区块的 `miner` 字段给出执行层费用的接收方。`extraData` 可以存放任意数据，其中可能包含标签。`parentHash` 标识上一个区块。逐块核对父哈希与前一区块头的哈希，就能确认窗口内的区块都在以末块结尾的同一条链上。

另见 PF-134、PF-179。
- **Source:** [执行层 API 的交易回执](https://github.com/ethereum/execution-apis/blob/main/src/schemas/receipt.yaml)、[区块字段定义](https://github.com/ethereum/execution-apis/blob/main/src/schemas/block.yaml)、[Ethereum JSON-RPC](https://ethereum.org/en/developers/apis/json-rpc/)。第 22 课在区块 26526888..26527187 将回执中的交易哈希、交易索引和区块哈希与所选池日志作了核对。该课还核对了区块 26527738..26527857 之间全部 119 组父子关系。
- **Checked:** 2026-11-30

### PF-83

对于 Fulu 区块，Beacon API 的 `GET /eth/v1/beacon/blinded_blocks/{slot}` 在同一条区块消息中返回验证者的 `proposer_index` 和执行载荷头的 `block_hash`。在第 22 课观察的主网时间段内，`(timestamp - genesis_time) / SECONDS_PER_SLOT` 给出时隙编号。创世时间为 1606824023，每个时隙为 12 秒。

- **Source:** [Beacon API 的盲化区块接口](https://github.com/ethereum/beacon-APIs/blob/master/apis/beacon/blocks/blinded_block.yaml)、[共识层时隙时钟](https://github.com/ethereum/consensus-specs/blob/master/specs/bellatrix/beacon-chain.md#compute_timestamp_at_slot)。第 22 课读取了 `/eth/v1/beacon/genesis` 和 `/eth/v1/config/spec`。在区块 26526888..26527187 中，含候选交易的 65 个执行层区块哈希全部匹配。
- **Checked:** 2026-11-30

### PF-103

对于 PF-1 中的两种代币，Uniswap V2 的 USDC/WETH 交易对地址是 `0xB4e16d0168e52d35CaCD2c6185b44281Ec28C9Dc`，SushiSwap V2 的交易对地址是 `0x397FF1542f962076d0BFE58eA045FfA2d347ACa0`。从 Uniswap 交易对取出 USDC，在回调期间用 WETH 偿还（PF-9），按普通兑换价格计价（PF-4）。输入量已包含交易对的手续费，无需另付借款费。

另见 PF-1、PF-4、PF-7、PF-8、PF-9、PF-81、PF-149。
- **Source:** [Circle 公布的主网 USDC 地址](https://developers.circle.com/stablecoins/usdc-contract-addresses)和[已验证的 WETH9 部署合约](https://eth.blockscout.com/address/0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2?tab=contract)确认了 PF-1 中的两种代币。WETH9 的 `deposit` 展示了 PF-8 中的封装操作。[Uniswap 交易对](https://eth.blockscout.com/address/0xB4e16d0168e52d35CaCD2c6185b44281Ec28C9Dc?tab=contract)和 [SushiSwap 交易对](https://eth.blockscout.com/address/0x397FF1542f962076d0BFE58eA045FfA2d347ACa0?tab=contract)已验证的合约源码中，`swap` 给出了手续费的检查方法。还款价格见 [Uniswap 用另一种代币偿还闪电兑换的指南](https://developers.uniswap.org/docs/protocols/v2/guides/flash-swaps#multi-token)。
- **Checked:** 2026-11-30

### PF-104

Aave V3 Ethereum Core Pool 的地址为 `0x87870Bca3F3fD6335C3F4ce8392D69350B4fA4E2`。`flashLoanSimple` 把资产从该储备的 aToken 合约转给接收方。随后，Pool 调用接收方的 `executeOperation(asset, amount, premium, initiator, params)`，要求它返回真值，再通过 `transferFrom` 把本金和费用从接收方划回 aToken 合约。回调返回时，接收方必须持有足够的余额，并已授权 Pool 划款。如果 WETH 的授权额度不足，WETH9 会回滚并返回空数据。Pool 将这次失败向上传递，贷款和回调中的操作都会回滚。这种贷款无需抵押，也不会建立债务头寸。

在区块 26527187，Pool 的 `FLASHLOAN_PREMIUM_TOTAL()` 返回 5 个基点。WETH 借款金额以 wei 计时，费用也以 wei 计，等于 `amount * premiumBps / 10000` 向上取整。`getReserveAToken(asset)` 返回还款的目标地址。

另见 PF-105。
- **Source:** [Aave Ethereum 地址簿](https://github.com/aave-dao/aave-address-book/blob/638316332f5dbf5ac7ad16383bcd9b6d7ff6c4bf/src/AaveV3Ethereum.sol)、[Aave 闪电贷指南](https://aave.com/docs/aave-v3/guides/flash-loans)、[已验证的 Pool 实现](https://eth.blockscout.com/address/0x4295Fe69b3e978Eb511e4558B4407AD871612fCb?tab=contract)、[简单闪电贷和还款逻辑](https://github.com/aave-dao/aave-v3-origin/blob/8305565ae342f1773c42cd2e4593f175fe5968a0/src/contracts/protocol/libraries/logic/FlashLoanLogic.sol#L167-L244)、[已验证的 WETH9 源码](https://eth.blockscout.com/address/0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2?tab=contract)。在区块 26527187 读取了 Pool 的费率查询函数和代理合约的实现地址存储槽。该槽指向上面链接的实现合约。
- **Checked:** 2026-11-30

### PF-105

Balancer V2 Vault 的地址是 `0xBA12222222228d8Ba445958a75a0704d566BF2C8`。调用 `flashLoan` 时，Vault 先记录自己持有的每种代币的余额，再将各笔本金转给接收方。随后，它把所有金额和费用传给 `receiveFlashLoan(tokens, amounts, feeAmounts, userData)`。接收方在回调内将本金和费用转回 Vault。回调返回后，Vault 先检查每种代币的余额是否至少恢复到起始值（错误码 `BAL#515`），再检查余额增量是否足以支付费用（错误码 `BAL#602`）。任一检查失败，贷款和回调都会回滚。Vault 因此无需抵押也可放款。

WETH 借款金额以 wei 计时，费用也以 wei 计，等于 `amount * getFlashLoanFeePercentage() / 10^18` 向上取整。在区块 26527187，Vault 的 `getProtocolFeesCollector()` 返回 `0xce88686553686DA562CE7Cea497CE749DA109f9F`，该合约的 `getFlashLoanFeePercentage()` 返回零。

另见 PF-104。
- **Source:** [Balancer V2 在 Ethereum 上的部署](https://github.com/balancer/balancer-deployments/blob/b55dc2b8a46bce8f27aed5a3b03f719f662f860a/v2/tasks/20210418-vault/output/mainnet.json)、[Vault 的还款检查](https://github.com/balancer/balancer-v2-monorepo/blob/e91a2b643a49856f51a648d175667c1b48cf3377/pkg/vault/contracts/FlashLoans.sol#L47-L82)、[Vault 的费用计算](https://github.com/balancer/balancer-v2-monorepo/blob/e91a2b643a49856f51a648d175667c1b48cf3377/pkg/vault/contracts/Fees.sol#L55-L61)、[定点数乘法](https://github.com/balancer/balancer-v2-monorepo/blob/e91a2b643a49856f51a648d175667c1b48cf3377/pkg/solidity-utils/contracts/math/FixedPoint.sol)、[Balancer 错误码](https://github.com/balancer/balancer-v2-monorepo/blob/e91a2b643a49856f51a648d175667c1b48cf3377/pkg/interfaces/contracts/solidity-utils/helpers/BalancerErrors.sol)。费用收取合约地址和费率均读取于区块 26527187。
- **Checked:** 2026-11-30

### PF-109

PF-1 中 WETH 合约的 `withdraw(wad)` 会从调用方的 WETH 余额扣除 `wad`，并向调用方发送 `wad` wei 的 ETH。

另见 PF-8。
- **Source:** [WETH9.sol 的 `withdraw`](https://github.com/gnosis/canonical-weth/blob/master/contracts/WETH9.sol)。在区块 26499325 的本地分叉上，提取 244384180092141387 个最小单位后，WETH 合约的 ETH 余额减少了同样数量的 wei。调用合约把这笔 ETH 全额转给测试中的费用接收方。
- **Checked:** 2026-11-30

### PF-113

按 Ethereum 的 Osaka 规则，访问列表为空的普通调用交易需支付 21,000 gas 的基础费用。令 `t` 为调用数据中的零字节数加上非零字节数的四倍。对于第 28 课中的普通调用，回执记录的 gas 用量是 `21,000 + max(4*t + net_execution, 10*t)`。其中净执行用量等于执行消耗的 gas 减去实际抵扣的退款。每单位 gas 的支付价格见 PF-6。

另见 PF-115、PF-121、PF-135。
- **Source:** [EIP-7623](https://eips.ethereum.org/EIPS/eip-7623)（调用数据的常规收费和下限）。
- **Checked:** 2026-11-30

### PF-114

账户和存储槽的预热状态仅在一笔交易内有效。交易开始时，发送方、目标地址、预编译合约和区块费用接收方已经处于热状态。对于第 28 课中的调用和账户查询，访问冷账户比访问热账户多消耗 2,500 gas。对冷存储槽执行 `SLOAD` 比读取热存储槽多消耗 2,000 gas。对冷存储槽执行 `SSTORE`，除写入开销外还需支付 2,100 gas。存储槽的冷热状态归属于持有该槽的账户，执行 `DELEGATECALL` 时也如此。

另见 PF-135。
- **Source:** [EIP-2929](https://eips.ethereum.org/EIPS/eip-2929)（已访问的地址和存储键）、[EIP-3651](https://eips.ethereum.org/EIPS/eip-3651)（预热费用接收方）。
- **Checked:** 2026-11-30

### PF-115

用 `SSTORE` 把原先非零的存储槽恢复到原值，可以获得 gas 退款。退款额取决于该槽的原值、当前值和新值。实际可抵扣的退款最多为退款前 gas 消耗量的五分之一。第 28 课在区块 26,499,325 的分叉上观察到，每个交易对都恢复了自己的兑换锁，每次恢复都产生了 2,800 gas 的实际退款。

另见 PF-113、PF-121、PF-135。
- **Source:** [EIP-2200](https://eips.ethereum.org/EIPS/eip-2200)（恢复原值）、[EIP-2929](https://eips.ethereum.org/EIPS/eip-2929)（写入和热读取的 gas 开销）、[EIP-3529](https://eips.ethereum.org/EIPS/eip-3529)（退款上限）。两次对锁的写入均已在本地基准运行的执行轨迹中核对。
- **Checked:** 2026-11-30

### PF-116

Curve 列出的 Ethereum 3pool 兑换合约是 `0xbEbc44782C7dB0a1A60Cb6fe97d0b483032FF1C7`。`coins(uint256)` 和 `balances(uint256)` 用代币索引查询，0 对应 DAI，1 对应 USDC，2 对应 USDT（`0xdAC17F958D2ee523a2206206994597C13D831ec7`）。兑换计算使用这些已存储的余额。公开查询函数 `A()` 和 `fee()` 分别返回当前的放大系数和兑换费率。`get_dy(int128,int128,uint256)` 按第一种代币的输入量报出第二种代币的输出量，两者都以各自代币的最小单位计。`exchange(int128,int128,uint256,uint256)` 接收相同的输入参数，另外还接收最低输出量，执行代币转账后没有返回值。

另见 PF-76、PF-81、PF-117、PF-119。
- **Source:** [Curve 部署清单中的 Base Pools](https://curve.readthedocs.io/ref-addresses.html#base-pools)、[已验证的 3pool 合约和 ABI](https://etherscan.io/address/0xbEbc44782C7dB0a1A60Cb6fe97d0b483032FF1C7#code)。在区块 16805000 读取了代币地址、小数位数、合约存储的余额、A 和费率。DAI 与 USDC 的两个兑换方向都在本地分叉上执行过。
- **Checked:** 2026-11-30

### PF-117

这个 3pool 把余额和兑换输入量统一换算为 18 位小数。对 DAI，换算因子 `RATES / PRECISION` 为 1，对 USDC 和 USDT 则均为 10^12。如果放大系数按计划逐步调整，`A()` 会计入截至该区块时间戳的调整。不变量计算使用 `Ann = 3 * A()`。费率为 `fee() / 10^10`。

另见 PF-1、PF-25、PF-76、PF-81、PF-116、PF-118、PF-119。
- **Source:** [已验证的 3pool 合约](https://etherscan.io/address/0xbEbc44782C7dB0a1A60Cb6fe97d0b483032FF1C7#code)（`RATES`、`_xp`、`_A`、`get_D`、`FEE_DENOMINATOR`）。在区块 16805000，三个 ERC-20 合约的 `decimals()` 分别返回 18、6 和 6。
- **Checked:** 2026-11-30

### PF-118

设 `x` 为换算后均为正数的三个代币余额，并令 `S = sum(x)`。连续不变量满足 `Ann*S = (Ann-1)*D + D^4/(27*product(x))`。合约从 `D = S` 开始计算。每轮迭代先取 `P = D`，再按索引顺序对每种代币将 `P` 更新为 `P*D // (3*x[k])`。随后将 `D` 更新为 `(Ann*S + 3*P)*D // ((Ann-1)*D + 4*P)`。

给兑换定价时，保持算出的 D 不变，将换算后的输入量加到输入代币的余额上。跳过输出代币，把其余两个余额相加得到 `T`。从 D 开始，按上面计算 P 时的顺序逐项计算 `c`，同样跳过输出代币。接下来计算 `c = c*D // (3*Ann)` 和 `b = T + D // Ann`。从 `y = D` 开始，反复更新 `y = (y*y + c) // (2*y + b - D)`。两个循环都在相邻两次取值相差不超过一时停止，最多迭代 255 次。各步更新中的除法均向下取整。

另见 PF-117、PF-119、PF-120。
- **Source:** [已验证的 3pool 合约](https://etherscan.io/address/0xbEbc44782C7dB0a1A60Cb6fe97d0b483032FF1C7#code)（`get_D`、`get_y`）、[Curve 对不变量的推导](https://docs.curve.finance/assets/pdf/whitepaper_stableswap.pdf)。按此方法计算的报价与区块 16805000 抽样的全部 18 次调用结果一致。
- **Checked:** 2026-11-30

### PF-119

3pool 先从输出代币余额的减少量中减去一个换算后的最小单位，得到扣费前的输出量。`get_dy` 先把该数量换算为输出代币自身的最小单位，再扣除向下取整的费用。`exchange` 先在统一精度下扣除向下取整的费用，再把剩余数量换算为代币自身的最小单位。输出代币有六位小数时，两种运算顺序可能得到不同结果。管理方的分成来自已收取的费用。

另见 PF-116、PF-117、PF-118。
- **Source:** [已验证的 3pool 合约](https://etherscan.io/address/0xbEbc44782C7dB0a1A60Cb6fe97d0b483032FF1C7#code)（`get_dy`、`exchange`）。在区块 16805000，输入 1000 DAI 再加 37 个 DAI 最小单位，查询函数返回 1020683101 个 USDC 最小单位。同一输入按实际兑换的运算顺序计算，结果为 1020683100。
- **Checked:** 2026-11-30

### PF-120

当换算后的代币余额接近相等时，StableSwap 的放大机制让边际汇率在一定交易量范围内保持接近一。输出代币越稀缺，再投入同样的数量能换到的输出就越少。要计算每单位代币 i 能换到多少代币 j 的连续、无手续费边际价格，可以固定 D 和第三种代币的余额，对 PF-118 的不变量求导。记 `P = D^4/(27*product(x))`，以换算后的单位计，结果为 `-dx[j]/dx[i] = (Ann + P/x[i]) / (Ann + P/x[j])`。

另见 PF-118。
- **Source:** [Curve StableSwap 论文的图 1–2 和不变量](https://docs.curve.finance/assets/pdf/whitepaper_stableswap.pdf)。对不变量求导得到上述公式，它描述的是整数取整和扣费前的极限。
- **Checked:** 2026-11-30

### PF-121

在区块 16805000，普通 Ethereum 调用交易的固有 gas 从 21,000 起算，另计调用数据和访问列表的费用。退款最多可抵扣总 gas 用量的五分之一。即使只按基础用量算并抵扣到上限，本课一笔交易实际计费的 gas 也至少为 16,800。

另见 PF-113、PF-115、PF-135。
- **Source:** [EIP-1559 规范](https://eips.ethereum.org/EIPS/eip-1559#specification)、[EIP-3529 的退款上限](https://eips.ethereum.org/EIPS/eip-3529#specification)。
- **Checked:** 2026-11-30

### PF-123

回执状态 `0x0` 表示顶层执行失败。顶层 ETH 转账随之回滚，发送方仍需支付 PF-6 所述的费用。状态 `0x1` 表示成功。发送方和目标地址相同时，顶层转账从同一余额扣款，再将同一金额计入该余额。

另见 PF-6。
- **Source:** [EIP-658 的回执状态](https://eips.ethereum.org/EIPS/eip-658)、[EIP-140 的回滚规则](https://eips.ethereum.org/EIPS/eip-140)、[Geth 的 `Transfer`](https://github.com/ethereum/go-ethereum/blob/v1.15.11/core/evm.go)。
- **Checked:** 2026-11-30

### PF-125

一次成功的 Uniswap V2 兑换先发出一个 `Sync`（PF-5），再发出一个 `Swap`。`Swap` 的四个数据字依次为 `amount0In`、`amount1In`、`amount0Out` 和 `amount1Out`。每种代币流入交易对的净额等于输入量减去输出量。闪电兑换可以用取出的同一种代币偿还，另一种代币的净流入量可以为零。还款也可以使两种代币的储备都增加，同时满足计入手续费后的不变量条件。`Swap` 的日志主题为
`0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822`。

另见 PF-5、PF-7、PF-9、PF-69、PF-74、PF-80、PF-150。
- **Source:** [UniswapV2Pair.sol](https://github.com/Uniswap/v2-core/blob/816075049f811f1b061bca81d5d040b96f4c07eb/contracts/UniswapV2Pair.sol#L159-L170)（`Swap`、`_update`、`swap`）和 [Uniswap 的单代币闪电兑换示例](https://developers.uniswap.org/docs/protocols/v2/guides/flash-swaps#single-token)。日志主题根据事件签名算出。
- **Checked:** 2026-11-30

### PF-126

添加或移除流动性时，Uniswap V2 交易对的 `_mintFee` 会从工厂读取 `feeTo`。如果 `feeTo` 和上次保存的储备乘积 `kLast` 均非零，交易对分别取当前储备乘积和上次保存的储备乘积的平方根，再比较两者。如果增长足够，交易对就向 `feeTo` 增发 LP 代币，现有流动性提供者在池中的份额随之下降。计算每位流动性提供者能分得多少交易费（PF-4）时，要计入这些新增代币。

另见 PF-4。
- **Source:** [UniswapV2Pair.sol](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol)（`_mintFee`、`mint`、`burn`）。
- **Checked:** 2026-11-30

### PF-133

设 `r` 为 SushiSwap 上每 WETH 的 USDC 价格除以 Uniswap V2 上的同一价格。暂不计取整和价格冲击，每投入一个单位，两个方向的往返兑换分别收回 `(997/1000)² × r` 和 `(997/1000)² / r`（PF-4）。当 `(997/1000)² ≤ r ≤ (1000/997)²` 时，两者都不超过一。以 `10,000 × (r − 1)` 衡量价差，该区间为 −59.91 至约 +60.271084 个基点。即使超出区间，以整数数量成交也要覆盖两次兑换的取整损失和价格冲击才有利润。

另见 PF-4。
- **Source:** 根据 [UniswapV2Library.getAmountOut](https://github.com/Uniswap/v2-periphery/blob/master/contracts/libraries/UniswapV2Library.sol) 和 PF-4 中两种交易对的费率推导。
- **Checked:** 2026-11-30

### PF-134

Ethereum 按交易在区块中的索引顺序执行。每笔交易完成并产生全部日志后，下一笔交易才会运行。同一笔交易的两条日志之间，不会插入另一笔交易的执行。

另见 PF-82、PF-179。
- **Source:** [Ethereum 执行规范](https://github.com/ethereum/execution-specs/blob/master/src/ethereum/forks/osaka/fork.py)中的 `apply_body` 和 `process_transaction`。
- **Checked:** 2026-11-30

### PF-135

类型 2 的交易调用合约时，固有 gas 包含基础开销和调用数据的开销。在执行期间，如果本笔交易已经访问过某个账户或存储位置，再次访问时开销可能更低。gas 退款在执行结束后抵扣。因此，仅凭调用期间两次读取 `gasleft()` 的结果，无法算出整笔交易的 gas 用量。

另见 PF-113、PF-114、PF-115、PF-121。
- **Source:** [EIP-1559 规范](https://eips.ethereum.org/EIPS/eip-1559#specification)、[EIP-2929 对存储读取的调整](https://eips.ethereum.org/EIPS/eip-2929#storage-read-changes)、[EIP-3529 的向后兼容性说明](https://eips.ethereum.org/EIPS/eip-3529#backwards-compatibility)。
- **Checked:** 2026-11-30

### PF-137

执行 EIP-1559 交易前，发送方持有的 ETH 必须足以覆盖转出的金额和 `gas_limit * max_fee_per_gas` 之和。执行期间赚到的 ETH 或代币无法用于通过这项事前检查。

- **Source:** [EIP-1559 规范](https://eips.ethereum.org/EIPS/eip-1559#specification)中 `execute_transaction` 之前对发送方余额的检查。
- **Checked:** 2026-11-30

### PF-149

对于 Ethereum 主网的 USDC 和 WETH（PF-1），PF-2 中的 Uniswap V2 工厂返回了池地址 `0xb4e16d0168e52d35cacd2c6185b44281ec28c9dc`。这是在区块 26527347 调用 `getPair(USDC,WETH)` 得到的结果。同一区块中，该交易对的 `token0()` 返回 USDC，`token1()` 返回 WETH。

另见 PF-2、PF-3、PF-24、PF-68、PF-81、PF-103。
- **Source:** 通过 MEV Blocker，把一次 Multicall3 `eth_call`（PF-22）固定在区块 26527347，完成上述三次合约读取。
- **Checked:** 2026-11-30

### PF-150

在一次兑换中，Uniswap V2 交易对发出 `Sync` 后立即发出 `Swap`。`Swap` 的四个数据字依次是 `amount0In`、`amount1In`、`amount0Out` 和 `amount1Out`。手续费检查按每种代币的输入总量计算。如果用取出的同一种代币还款（PF-9），另一种代币的储备可以保持不变。

另见 PF-5、PF-7、PF-9、PF-69、PF-74、PF-80、PF-125。
- **Source:** [UniswapV2Pair 的事件定义](https://github.com/Uniswap/v2-core/blob/816075049f811f1b061bca81d5d040b96f4c07eb/contracts/UniswapV2Pair.sol#L44-L54)、[储备更新](https://github.com/Uniswap/v2-core/blob/816075049f811f1b061bca81d5d040b96f4c07eb/contracts/UniswapV2Pair.sol#L73-L79)、[兑换核算与事件顺序](https://github.com/Uniswap/v2-core/blob/816075049f811f1b061bca81d5d040b96f4c07eb/contracts/UniswapV2Pair.sol#L159-L170)。
- **Checked:** 2026-11-30

### PF-179

Ethereum 对区块内所有回执中的日志统一从零编号。回执的 `logsBloom` 为每条日志的发出地址和主题设置相应的位。当且仅当回执中没有日志时，该字段为零。重复的日志可以设置相同的位，因此无法从布隆过滤器算出日志数量。区块头的布隆过滤器由所有回执的布隆过滤器按位或得到。以交易哈希读取的回执包含区块哈希、交易索引和日志。

另见 PF-82、PF-134。
- **Source:** Geth v1.16.5 的[日志编号](https://github.com/ethereum/go-ethereum/blob/v1.16.5/core/types/receipt.go#L353-L375)和[布隆过滤器构造方法](https://github.com/ethereum/go-ethereum/blob/v1.16.5/core/types/bloom9.go#L99-L125)，以及 Ethereum 执行层 API 的[回执字段定义](https://github.com/ethereum/execution-apis/blob/main/src/schemas/receipt.yaml)。
- **Checked:** 2026-11-30

### PF-187

Uniswap 的 Ethereum 部署清单和 Circle 的主网清单分别给出了 PF-1 中 WETH 和原生 USDC 的地址。PF-55 列出了这对代币在费率档位 500 的池地址和 QuoterV2 地址。对这个池子，PF-56 的价格表示每个 USDC 最小单位对应多少个 WETH 最小单位。QuoterV2 的 `quoteExactOutputSingle` 报出池子兑出指定数量所需的输入量。价格限制设为零时，它会检查实际输出量是否达到指定数量。这一报价和 PF-59 的固定输入量报价都按指定区块状态下池子的费率和流动性计算。按 EIP-1898，`eth_call` 可以通过区块哈希指定要查询的状态。将 `requireCanonical` 设为 true，节点就应拒绝查询不在其主链上的区块。

- **Source:** [Uniswap 在 Ethereum 的部署清单](https://developers.uniswap.org/docs/protocols/v3/deployments/v3-ethereum-deployments)、[Circle 的 USDC 部署清单](https://developers.circle.com/stablecoins/usdc-contract-addresses)、[QuoterV2](https://github.com/Uniswap/v3-periphery/blob/v1.3.0/contracts/lens/QuoterV2.sol)、[EIP-1898](https://eips.ethereum.org/EIPS/eip-1898)。在 Ethereum 区块 26525855，工厂返回了 PF-55 中的池地址。要在该池恰好买入 0.1 WETH，报价为 167.812340 USDC。
- **Checked:** 2026-11-30

### PF-200

链发生重组时，同一高度的区块可能被另一个区块替换。在 `eth_call` 的区块参数中传入 `blockHash`，就能选定该区块的状态。使用 `requireCanonical: true` 时，如果该哈希对应的区块在调用时不在节点的主链上，节点应返回错误。

- **Source:** [EIP-1898](https://eips.ethereum.org/EIPS/eip-1898#specification)。
- **Checked:** 2026-11-30

### PF-236

自 EIP-4844 生效以来，区块头的 `blobGasUsed` 等于区块内所有交易消耗的 blob gas 之和。执行层 RPC 在每笔 blob 交易回执的 `blobGasUsed` 字段中给出该笔交易的用量。按 PF-6 用回执计算销毁量前，可以先核对回执用量之和与区块头记录的总量是否一致。

- **Source:** [EIP-4844 执行层验证规则](https://eips.ethereum.org/EIPS/eip-4844#execution-layer-validation)、[Ethereum 执行层 API 的回执字段](https://ethereum.github.io/execution-apis/api/methods/eth_getTransactionReceipt/)。
- **Checked:** 2026-11-30

### PF-237

未配置额外数据时，Geth v1.17.3 会将打包后的客户端版本号、字符串 `geth`、Go 运行时版本和操作系统依次组成列表，再用 RLP 编码。如果额外数据超过大小限制，Geth 就将其丢弃。

- **Source:** [Geth v1.17.3 的 `makeExtraData`](https://github.com/ethereum/go-ethereum/blob/v1.17.3/eth/backend.go#L375-L389)。
- **Checked:** 2026-11-30

### PF-248

Kalshi 所有开放交易的预测市场都接受以 0.01 份合约为单位的下单量。订单价格以美元计，最多有四位小数。用这样的价格乘以符合要求的数量，得到的总价一定是百万分之一美元的整数倍。

- **Source:** [定点数表示](https://docs.kalshi.com/getting_started/fixed_point_migration.md#fractional-contracts)、[API 更新日志](https://docs.kalshi.com/changelog.md)。April 17, 2026 的更新记录确认，所有开放交易的预测市场都支持按非整数份合约下单。
- **Checked:** 2026-11-30

### PF-249

在 2027 年 NBA 总冠军市场，如果多支球队并列夺冠，Polymarket 会按市场所列队名的字母顺序，将排在最前的并列冠军判为赢家。Kalshi 则将一美元按并列冠军数平分，每支并列冠军球队的每份 Yes 按平分后的金额向下取整到美分兑付。该队每份 No 的兑付额等于一美元减去这笔 Yes 兑付额。如果另外两支球队在规定时间内并列夺冠，波士顿队的 Yes 在两个平台的兑付额都为零。

- **Source:** [Polymarket 的波士顿市场](https://gamma-api.polymarket.com/markets/2243297)、[Kalshi 冠军合约条款，第 1 页](https://assets.kalshi.com/contract_terms/TITLE.pdf#page=1)。
- **Checked:** 2026-11-30

### PF-266

在 PancakeSwap V3 的兑换过程中，池会调用兑换发起方的 `pancakeV3SwapCallback(int256,int256,bytes)`（选择器 `0x23a69e75`）。确认收款后，池发出 `Swap(address,address,int256,int256,uint160,uint128,int24,uint128,uint128)` 事件，主题为 `0x19b47279256b2a23a1665c810c8d55a1758940ee09377d4f8d26497a3577dc83`。发送方和接收方是索引字段。数据区有七个字，最后两个是以 token0 和 token1 计的协议费。

- **Source:** [PancakeSwap V3 兑换结算](https://github.com/pancakeswap/pancake-v3-contracts/blob/986847948755cba528324d41be19480731c36c2a/projects/v3-core/contracts/PancakeV3Pool.sol#L802-L817)、[回调接口](https://github.com/pancakeswap/pancake-v3-contracts/blob/986847948755cba528324d41be19480731c36c2a/projects/v3-core/contracts/interfaces/callback/IPancakeV3SwapCallback.sol#L16-L20)和[池事件声明](https://github.com/pancakeswap/pancake-v3-contracts/blob/986847948755cba528324d41be19480731c36c2a/projects/v3-core/contracts/interfaces/pool/IPancakeV3PoolEvents.sol#L74-L84)。选择器和主题用 `cast sig` 和 `cast keccak` 计算。
- **Checked:** 2026-11-30

### PF-270

V3 池会发出 `Mint(address,address,int24,int24,uint128,uint256,uint256)` 事件，主题为 `0x7a53080ba414158be7ec69b987b5fb7d07dee101fe85488f0853ae16239d0bde`。索引字段依次为仓位所有者、下界 tick 和上界 tick。数据区的四个字依次记录池的调用方、增加的流动性，以及所需的 token0 和 token1 数量。调用方可以为他人的仓位添加流动性。当 `tickLower <= currentTick < tickUpper` 时，新增的流动性计入池的有效流动性。

另见 PF-56、PF-58、PF-75。

- **Source:** [V3 池事件](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/interfaces/pool/IUniswapV3PoolEvents.sol)和 [UniswapV3Pool.mint 与 _modifyPosition](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Pool.sol)。第 33 课用 `cast keccak` 核对了事件签名。
- **Checked:** 2026-11-30

### PF-271

`Burn(address,int24,int24,uint128,uint256,uint256)` 的事件主题为 `0x0c396cd989a39f4459b5fa1aed6a9a8dcdbc45908acfd67e028cd568da98982c`。索引字段与 PF-270 相同。数据区的三个字依次记录撤出的流动性，以及记入仓位的 token0 和 token1 本金。撤出的流动性为零时，burn 也会更新已有仓位的手续费。

在每个池中，`positions(bytes32)` 的键按以下方式计算。先取 20 字节的所有者地址，依次拼接下界和上界 tick，每个 tick 都是三字节有符号整数，再对拼接结果取 Keccak-256 摘要。查询结果包括流动性、两种代币上次记录的手续费累计增长值，以及各自的待领金额。同一所有者在相同上下界多次存入流动性，共用这份余额。

- **Source:** [V3 池事件](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/interfaces/pool/IUniswapV3PoolEvents.sol)、[UniswapV3Pool.burn](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Pool.sol) 和 [Position.get 与 update](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/libraries/Position.sol)。第 33 课用 `cast keccak` 核对了事件签名和两个按上述方式拼接后算出的仓位键。
- **Checked:** 2026-11-30

### PF-272

`Collect(address,address,int24,int24,uint128,uint128)` 的事件主题为 `0x70935338e69775456a85ddef226c395fb668b63fa0115f5f20610b388e6ca9c0`。索引字段包括所有者和上下界 tick。数据区记录接收方和两种代币各自的转账数量。领取每种代币时，池按请求金额和待领金额中的较小值支付，剩余的待领金额留在仓位中。

添加或撤出流动性时，池按该区间内手续费累计增长值的变化，将手续费记入仓位。每种代币分别计算，用该变化量乘以变动前的仓位流动性，再除以 2^128，向下取整。领取时，池支付已记入仓位的金额，其中可能包含之前的余额和 PF-271 中的本金。如果一个仓位可以单独核算，起初为空，最后已撤出全部流动性并收回本金，那么每种代币的领取总额减去对应本金，就是实际领到的手续费。

- **Source:** [V3 池事件](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/interfaces/pool/IUniswapV3PoolEvents.sol)、[UniswapV3Pool.collect](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Pool.sol) 和 [Position.update](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/libraries/Position.sol)。第 33 课用 `cast keccak` 核对了事件签名。
- **Checked:** 2026-11-30

### PF-273

`Initialize(uint160,int24)` 的事件主题为 `0x98636036cb66a9c19a37435efc1e90142190214e8abeb821bdba3f2990dd4c95`。该事件没有索引参数。数据区的两个字依次记录初始平方根价格和初始 tick。在仓位边界，`liquidityGross` 统计所有以该 tick 为边界的流动性。移除一个仓位时，只有该边界剩余的流动性总量为零，位图中的对应位才会清零。多个仓位共用一个已初始化的边界时，该边界的净流动性可以为零。

调用池的 `swap` 时，要指定兑换方向、带正负号的数量和平方根价格限制。正数表示固定输入量，负数表示固定输出量。触及价格限制时，请求可能只成交一部分。PF-75 的事件记录实际成交后两种代币的数量变化。原始请求和价格限制可从池的调用数据中读取。

若固定输出量的一步兑换在区间内结束，设 `q` 为仍需兑出的数量，`s` 为起始的已缩放平方根价格，`L` 为当前有效流动性，`k = L * 2^96`。兑出 token1 时，结束时的缩放平方根价格为 `s - ceil(q * 2^96 / L)`。兑出 token0 时，该价格为 `ceil(k * s / (k - q * s))`。这一步也可能先到达 tick 边界或价格限制。核心合约将这一步的输出量限制在请求尚未成交的数量以内，并将输入量和相应的手续费向上取整（PF-57）。

- **Source:** [V3 池事件](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/interfaces/pool/IUniswapV3PoolEvents.sol)、[Tick.update](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/libraries/Tick.sol)、[UniswapV3Pool.swap](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Pool.sol)、[SwapMath](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/libraries/SwapMath.sol) 和 [SqrtPriceMath](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/libraries/SqrtPriceMath.sol)。第 33 课用 `cast keccak` 核对了事件签名。
- **Checked:** 2026-11-30

### PF-274

要计算 Ethereum 合并（Merge）后一个执行层区块内费用接收方的 ETH 净流入，先取该地址从父区块末到本区块末的 ETH 余额变化。减去所有交易的优先费（PF-6）和转入该地址的信标链提款（一 gwei 等于 10^9 wei），再加回该地址发起交易时支付的 gas 费用，包括 blob 费用。所得差额是整个区块内流入该地址的 ETH 净额。其他交易也可以向该地址付款，或从该地址收到 ETH。

有了完整的交易调用轨迹，就可以单独计算该笔交易的流入和流出。对成功执行的调用、合约创建和合约自毁，统计转入或转出费用接收方账户的金额。若某次调用回滚，应排除该调用及其所有子调用。`DELEGATECALL` 和 `CALLCODE` 在调用方的账户上下文中执行代码。`STATICCALL` 不转移 ETH。

另见 PF-82、PF-179。

- **Source:** [合并后的区块与叔块奖励](https://eips.ethereum.org/EIPS/eip-3675#block-and-ommer-rewards)、[提款](https://eips.ethereum.org/EIPS/eip-4895)、[blob gas 核算](https://eips.ethereum.org/EIPS/eip-4844#gas-accounting)、[执行层系统指令](https://github.com/ethereum/execution-specs/blob/master/src/ethereum/forks/cancun/vm/instructions/system.py)和 [Geth callTracer](https://geth.ethereum.org/docs/developers/evm-tracing/built-in-tracers#calltracer)。
- **Checked:** 2026-11-30

### PF-275

在 Ethereum 区块 20002047，用下表的代币地址和费率档位查询 PF-55 中的工厂，返回了表中的五个池。表中按区块 20000000 至 20002047（含首尾）内的兑换次数从多到少排列。WETH 和 USDC 的地址见 PF-1，USDT 的地址见 PF-76。在同一区块调用 `symbol()`，地址 `0x382ea807a61a418479318efd96f1efbc5c1f2c21` 返回 PEW，地址 `0x8a915282bab9985ea4c13ad35b53403644ebeace` 返回 PEPEW。两个代币合约的 `decimals()` 都返回 18。

| 池地址 | token0 | token1 | 费率（百万分之一） |
|---|---|---|---:|
| `0x757d8d585ee1488097305bcb0fcec1ac4a55e9d6` | `0x382ea807a61a418479318efd96f1efbc5c1f2c21` | WETH | 10000 |
| `0x88e6a0c2ddd26feeb64f039a2c41296fcb3f5640` | USDC | WETH | 500 |
| `0x11b815efb8f581194ae79006d24e0d814b7697f6` | WETH | USDT | 500 |
| `0x0b8383c2187d809bffcdce04c0d8f13312ffe6a9` | `0x8a915282bab9985ea4c13ad35b53403644ebeace` | WETH | 10000 |
| `0x37ea8f1188ab0fae47cba3469a295e8da5442189` | `0x382ea807a61a418479318efd96f1efbc5c1f2c21` | WETH | 3000 |

- **Source:** 第 33 课在区块 20002047 读取了各池的 `token0()`、`token1()` 和 `fee()`，随后在同一区块按 PF-22 的方法调用 `getPool(token0, token1, fee)` 核对了池地址。见 [Uniswap V3 工厂](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Factory.sol)。
- **Checked:** 2026-11-30

### PF-276

PF-104 中的 Aave V3 Ethereum Core Pool 会发出 `LiquidationCall(address,address,address,uint256,uint256,address,bool)` 事件。第一个日志主题是 `0xe413a321e8681d831f4dbccbca790d2952b56f977908e45be37335533e005286`。随后的三个索引主题依次标识抵押资产、债务资产和借款人。四个数据字依次记录实际偿还的债务数量、清算人获得的抵押品数量、Pool 调用方和 `receiveAToken` 标志。两个数量都以各自标的代币的最小单位计。标志为 true 表示清算人收到 aToken，为 false 表示收到标的代币。Pool 的调用方可以是交易发送方调用的合约。

- **Source:** [Aave Ethereum 地址簿（August 2024）](https://github.com/aave-dao/aave-address-book/blob/19649cad1cbf51d22a978770e03aac99721b0cfa/src/AaveV3Ethereum.sol#L8-L17)、[V3.1 Pool 事件声明](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/interfaces/IPool.sol#L167-L186)、[发出事件的代码](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/protocol/libraries/logic/LiquidationLogic.sol#L215-L241)。
- **Checked:** 2026-11-30

### PF-277

在 Aave V3.1 中，Pool 先按预言机价格把偿还的债务折算为抵押品数量，再乘以该抵押资产在储备配置中的清算奖励系数。系数包含本金。例如，系数为 10,500 个基点时，扣费前清算人可额外获得 5% 的抵押品。如果抵押品属于借款人已启用的高效模式类别，清算奖励按该类别的配置计算。V3.1 也可以使用为该类别配置的价格来源。清算人获得的抵押品以借款人可用的抵押品为上限。若按上述方法算出的数量超过上限，Pool 会相应调低还债金额。

按储备配置收取的清算协议费只适用于奖励部分。PF-276 的事件记录的是 Pool 扣费后的抵押品数量，Pool 将费用单独划给协议金库。因此，按预言机价格用事件中的抵押品价值减去偿债价值，就能算出扣除协议费后的奖励价值。这个数还未计入交易上链或兑换的成本。

- **Source:** [Aave 版本发布日期](https://aave.com/docs/resources/changelog#aave-v31)、[V3.1 选择奖励系数和价格来源的逻辑](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/protocol/libraries/logic/LiquidationLogic.sol#L399-L432)、[债务、抵押品和费用的计算](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/protocol/libraries/logic/LiquidationLogic.sol#L467-L525)、[向协议金库划款](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/protocol/libraries/logic/LiquidationLogic.sol#L199-L218)、[基点运算](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/protocol/libraries/math/PercentageMath.sol#L7-L16)。
- **Checked:** 2026-11-30

### PF-278

Ethereum Core Pool 的地址提供合约是 `0x2f39d218133AFaB8F2B819B1066c7E434Ad94E9e`。调用它的 `getPriceOracle()` 可查到指定区块上该市场使用的预言机。预言机的 `getAssetPrice(asset)` 返回一个完整代币的价格，以该预言机的计价货币表示，并按 `BASE_CURRENCY_UNIT()` 放大。`BASE_CURRENCY()` 返回零地址表示以 USD 计价，每美元对应 100,000,000 个价格单位。普通的 `eth_call` 指定区块后，读取的是该区块内所有交易执行完毕时的状态。同一区块内，若预言机在清算后更新价格，按区块结束时的价格算出的估值就可能与清算时不同。

- **Source:** [Aave 的 Ethereum 地址清单](https://github.com/aave-dao/aave-address-book/blob/19649cad1cbf51d22a978770e03aac99721b0cfa/src/AaveV3Ethereum.sol#L8-L27)、[地址提供合约](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/interfaces/IPoolAddressesProvider.sol#L168-L172)、[Aave 预言机文档](https://aave.com/docs/aave-v3/smart-contracts/oracles#getassetprice)、[计价货币和单位的接口](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/interfaces/IPriceOracleGetter.sol#L9-L29)、[Geth 选择区块的方法](https://geth.ethereum.org/docs/interacting-with-geth/rpc/ns-eth#eth_call)、[Ethereum 区块的状态根](https://ethereum.org/developers/docs/blocks/)。
- **Checked:** 2026-11-30

### PF-279

Pool 的 `getUserAccountData(user)` 返回的第六项是健康因子。它将账户的抵押品价值按各自的清算阈值加权，再与债务价值相比。Aave V3.1 要求健康因子严格小于 `10**18` 才允许清算。借款人必须已将选定资产启用为抵押品，并且在所选债务资产上仍有欠款。Pool 还会检查储备状态、清算宽限期，以及已配置的预言机哨兵。PF-276 的事件记录一次成功的清算。事件字段没有记录最早在哪个区块满足了这些条件。

- **Source:** [Aave V3.1 账户数据](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/interfaces/IPool.sol#L477-L497)、[健康因子的计算](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/protocol/libraries/logic/GenericLogic.sol#L163-L176)、[健康因子阈值](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/protocol/libraries/logic/ValidationLogic.sol#L43-L51)、[清算条件检查](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/protocol/libraries/logic/ValidationLogic.sol#L519-L557)。
- **Checked:** 2026-11-30

### PF-280

Aave V3 Pool 的 `FlashLoan` 事件包含利率模式和闪电贷费用。模式为零表示借款在同一笔交易内还清。PF-105 中的 Balancer V2 Vault 发出的 `FlashLoan` 事件记录接收方、代币、数量和费用。Ethereum 上的 Morpho Blue 位于 `0xBBBBBbbBBb9cC5e90e3b3Af64bdAF62C37EEFFCb`，它发出的 `FlashLoan` 事件记录调用方、代币和数量。Uniswap V3 池发出的 `Flash` 事件记录两种代币各自的借出数量和偿还数量。其他合约也能发出签名相同的事件。要确认事件来自某个 V3 部署，需要核对发出事件的合约地址。

- **Source:** [Aave V3.1 Pool 事件](https://github.com/aave-dao/aave-v3-origin/blob/e627c7428cbb358b9c84b601a009a86b4b871c08/src/core/contracts/interfaces/IPool.sol#L147-L165)、[Balancer V2 Vault 事件](https://github.com/balancer/balancer-v2-monorepo/blob/e91a2b643a49856f51a648d175667c1b48cf3377/pkg/interfaces/contracts/vault/IVault.sol#L668-L676)、[Morpho 在 Ethereum 上的部署和事件](https://github.com/morpho-org/blue-points-subgraph/blob/main/subgraph.yaml)、[Morpho Blue 事件声明](https://github.com/morpho-org/morpho-blue/blob/main/src/libraries/EventsLib.sol)、[Uniswap V3 池事件](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/interfaces/pool/IUniswapV3PoolEvents.sol#L80-L96)。
- **Checked:** 2026-11-30

### PF-281

PF-105 中的 Balancer V2 Vault 发出的 `Swap` 事件用池 ID、输入代币和输出代币作索引，随后是两种代币各自的数量。PF-74 和 PF-75 分别列出 V2 和 V3 的兑换事件。V2 闪电兑换完成回调后，可以发出与普通兑换相同的 `Swap` 事件（PF-9）。

在 Uniswap V3 兑换中，如果需要支付输出代币，池子会先把输出代币发给指定接收方，再调用兑换发起方的 `uniswapV3SwapCallback`。随后，池子检查自己的输入代币余额是否至少增加了应收数量，再发出 `Swap`。因此，兑换发起方可以在回调期间先使用输出代币，例如用它执行清算，再结清应付的输入代币。

- **Source:** [Balancer V2 Vault 兑换事件](https://github.com/balancer/balancer-v2-monorepo/blob/e91a2b643a49856f51a648d175667c1b48cf3377/pkg/interfaces/contracts/vault/IVault.sol#L594-L604)、[Uniswap V3 兑换结算](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Pool.sol#L767-L787)。
- **Checked:** 2026-11-30

### PF-290

在费率大于零的 Uniswap V3 池中，把输入量指定为代币的一个最小单位，就能用报价找出沿兑换方向最先遇到流动性的价格。扣费后可用的输入量向下取整为零（PF-57）。兑换可以越过当前价格所在的 tick，也可以穿过没有流动性的区间，这两个过程都不消耗输入（PF-58）。一旦到达首个宽度大于零且有流动性的区间，这一步就将全部输入收作手续费，价格停在区间起点。QuoterV2 返回的输出量为零，同时给出结束时的平方根价格。如果达到指定的价格限制时仍未遇到流动性，报价合约会拒绝两种代币数量变化均为零的回调。

- **Source:** [SwapMath.computeSwapStep](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/libraries/SwapMath.sol)、[UniswapV3Pool.swap](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Pool.sol#L640-L730) 和 [QuoterV2 回调](https://github.com/Uniswap/v3-periphery/blob/v1.3.0/contracts/lens/QuoterV2.sol#L40-L83)。
- **Checked:** 2026-11-30

### PF-296

标准 V3 池只能初始化一次。初始化会解锁池子。只有池子已解锁，才能执行 mint、burn 和 collect。因此，池子发出 `Initialize` 事件（PF-273）时，每个仓位的流动性和待领代币数量都为零。在本次观测的 mint 发生前，池内后续事件仍可能改变仓位余额。

- **Source:** [池锁](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Pool.sol#L91-L99)、[initialize](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Pool.sol#L248-L265)、[mint、collect 和 burn](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Pool.sol#L419-L497)。
- **Checked:** 2026-11-30

### PF-297

在 Ethereum 区块 20002247，PF-55 中的工厂合约确认了 PF-275 所列的三个池，即 WETH/USDT 500、USDC/WETH 500 和 PEW/WETH 3000。它还确认 WETH/USDT 100 的池地址为 `0xc7bbec68d12a0d1830360f8ec58fa599ba1b0e9b`，TURBO/WETH 3000 的池地址为 `0x8107fca5494375fc743a9fc4d4844353a1af3d94`。费率档位以百万分之一为单位。在该区块，后一个池的 token0 合约（`0xa35923162c49cf95e6bf26623385eb431ad920d3`）的 `symbol()` 返回 `TURBO`，`decimals()` 返回 18。

- **Source:** 第 33 课在[区块 20002247](https://etherscan.io/block/20002247) 通过 PF-22 读取了池合约的字段、工厂 `getPool` 的返回值和代币元数据。
- **Checked:** 2026-11-30

### PF-434

Uniswap V3 工厂合约的所有者可以启用一个此前未使用的费率，费率可以为零，对应的 tick 间距须为正且小于 16,384。池创建后，`getPool` 按代币对和费率返回池地址。返回零地址表示工厂中没有这个键对应的池。另见 PF-55。

- **Source:** [Uniswap V3 工厂 v1.0.0，创建池与启用费率](https://github.com/Uniswap/v3-core/blob/v1.0.0/contracts/UniswapV3Factory.sol#L35-L72)。
- **Checked:** 2026-12-01

### PF-435

按交易顺序，以太坊每张收据的 `cumulativeGasUsed` 包含该笔交易以及同一区块内此前所有交易的执行 gas。Geth 用它减去前一张收据的累计值得到 `gasUsed`，第一笔交易从零起算。另见 PF-6 和 PF-236。

- **Source:** [Geth v1.16.5，按交易顺序推导收据 gas](https://github.com/ethereum/go-ethereum/blob/v1.16.5/core/types/receipt.go#L389-L403)。
- **Checked:** 2026-12-01

### PF-436

以太坊区块中最后一张收据的 `cumulativeGasUsed` 等于区块头的 `gasUsed`：区块头的总量与各笔交易实际用掉的 gas 不符时，Geth 会拒绝这个区块。结合 PF-435，读取方可以用相邻收据核对每张收据的 `gasUsed`，再用区块头核对最后的累计值。blob gas 另行计费，见 PF-6。

- **Source:** Geth v1.16.5 [收据 gas 的推导](https://github.com/ethereum/go-ethereum/blob/v1.16.5/core/types/receipt.go#L388-L401)和[区块 gas 校验](https://github.com/ethereum/go-ethereum/blob/v1.16.5/core/block_validator.go#L127-L133)。
- **Checked:** 2026-12-01

### PF-456

以太坊的 `eth_getBlockReceipts` 接受区块号或区块哈希，返回该区块全部交易的收据。每张收据都写明所在区块和交易在区块中的位置（PF-82）。读取方把 `eth_getBlockByNumber` 的第二个参数设为 `false`，可以取得按顺序排列的交易哈希，再与这些收据逐一对照。日志查询没有返回匹配兑换的区块，也可以这样核对。

- **Source:** [以太坊执行层 API 的区块方法](https://github.com/ethereum/execution-apis/blob/main/src/eth/block.yaml)。
- **Checked:** 2026-12-01

### PF-457

Fulu 版本的 Beacon 盲化区块（blinded block）响应除签名区块外，还带有 `finalized` 和 `execution_optimistic` 两个字段。第 22 课要求窗口末尾历史时隙的这两个字段分别为 `true` 和 `false`，并核对载荷头中的执行层区块号和区块哈希（PF-83）。

- **Source:** [Beacon API 的盲化区块响应](https://github.com/ethereum/beacon-APIs/blob/master/apis/beacon/blocks/blinded_block.yaml)。
- **Checked:** 2026-12-01

### PF-482

在以太坊区块 26527857，地址 `0x557b933a7c2c45672b610f8954a3deb39a51a8ca` 的代币对 `symbol()` 返回 `REVV`，对 `decimals()` 返回 18。

- **Source:** 两次调用放在同一个固定区块的 Multicall3 请求中（PF-22），由[第 15 课的元数据读取脚本](../lessons/15-routing-by-prices/revv.py)发出。
- **Checked:** 2026-12-01

## Binance

本节记录 Binance 交易所的公开现货行情。读取这些链下数据无需账户。

### PF-19

无需账户即可通过 `GET /api/v3/klines` 读取 Binance 现货 K 线。参数包括 `symbol`、`interval`（最短为 `1s`）、`startTime`、`endTime`（后两者均以毫秒计）和 `limit`。每根 K 线由开盘时间标识。主机 `data-api.binance.vision` 只提供公开行情。返回的每一行中，元素 0 是开盘时间，单位为毫秒。元素 4 是收盘价，用十进制字符串表示。元素 6 是收盘时间，单位为毫秒。即使某一秒没有成交，也会返回一行。

另见 PF-84。
- **Source:** [Binance 现货 REST API](https://github.com/binance/binance-spot-api-docs/blob/master/rest-api.md#klinecandlestick-data) 列出了接口、参数、主机和各列的含义。2026-11-26 的 ETHUSDC 样本覆盖连续 1,000 秒，中间没有缺行。其中 495 行的成交量为零。
- **Checked:** 2026-11-30（补充了结束时间参数和收盘时间字段）。

### PF-84

PF-19 中的现货 REST K 线按列从零编号，时间戳默认以毫秒计。第 6 列是收盘时间，该时刻仍在这根 K 线的区间内。第 8 列是成交笔数。在 Unix 时间 `s` 秒开盘的一秒 K 线于 `1000*s + 999` 毫秒收盘，到下一整秒才能使用它的收盘价。现货 `bookTicker` 接口接受交易对代码，返回当前最高买价和最低卖价。该接口没有历史时间参数。Binance 的公开现货数据归档文档列出了逐笔成交、聚合成交和 K 线。

另见 PF-19。
- **Source:** [Binance 现货市场数据](https://github.com/binance/binance-spot-api-docs/blob/master/rest-api.md#market-data-endpoints)、[Binance 公开数据归档](https://github.com/binance/binance-public-data#spot)。第 22 课核查了 ETHUSDC 和 ETHUSDT 的开盘、收盘时间戳。每个交易对各取连续 3,599 根一秒 K 线，开盘时间从 2026-11-30 08:26:58 到 09:26:56 UTC。
- **Checked:** 2026-11-30

## Polymarket

本节介绍 Polymarket。运营方在链下维护订单簿，交易在 Polygon 上结算。本节不涉及 Ethereum 主网。

### PF-13

每个二元市场都有 YES 和 NO 两种结果代币。`1 pUSD` 抵押品可拆分为一份 YES 和一份 NO，一份 YES 加一份 NO 又可合并为 `1 pUSD`。订单在链下签名，由运营方撮合，最终在链上结算。结算时可以转移已有代币，也可以用 pUSD 拆出整套结果代币，或将整套代币合并为 pUSD。因此，出价 `p` 买 YES 的订单可与出价 `1 - p` 买 NO 的订单撮合。买方合计支付的 `1 pUSD` 会拆出一套新的结果代币。

另见 PF-15、PF-17、PF-38。
- **Source:** [持仓与代币](https://docs.polymarket.com/concepts/positions-tokens.md)、[价格与订单簿](https://docs.polymarket.com/concepts/prices-orderbook.md)、[订单生命周期](https://docs.polymarket.com/concepts/order-lifecycle.md)。本条依据文档，未与结算合约核对。
- **Checked:** 2026-11-26

### PF-14

这些公开请求无需账户或密钥。

`GET https://gamma-api.polymarket.com/markets` 列出市场。每个市场有两个结果标识符。`version` 为 `v1` 时，它们存放在用 JSON 编码的字符串 `clobTokenIds` 中。版本为 `v2` 时，它们存放在数组 `positionIds` 中。这两个字段可能同时有值。其他版本不受支持。标识符与结果标签的顺序一致。第 7 课将第一个结果称为 YES，第二个称为 NO。标签为队名的市场也沿用此约定。`feesEnabled` 和 `feeSchedule` 给出手续费参数（PF-16）。

`GET https://clob.polymarket.com/book?token_id=...` 返回单个代币的订单簿，其中包括 `asset_id`、`bids`、`asks`、`timestamp` 和 `hash`。

`POST https://clob.polymarket.com/books` 接受形如 `[{"token_id": "..."}, ...]` 的请求体，最多可传 500 个标识符。返回的订单簿用十进制字符串表示价格和数量，`hash` 表示订单簿状态，`timestamp` 以毫秒计。批量接口规范将买单按价格从高到低排列，卖单按价格从低到高排列。订单簿指南给出的顺序正好相反。最优买价是最高买价，最优卖价是最低卖价。在下述观察中，时间戳记录了订单簿上次变动的时间。同一市场的两种结果通常有相同的时间戳。批量响应中略去了已停止接单的市场。

另见 PF-15、PF-16、PF-93、PF-94。
- **Source:** [市场详情](https://docs.polymarket.com/market-data/market-details.md)、[获取订单簿](https://docs.polymarket.com/api-reference/market-data/get-order-book.md)、[批量获取订单簿](https://docs.polymarket.com/api-reference/market-data/get-order-books-request-body.md)、[价格与订单簿](https://docs.polymarket.com/market-data/prices-order-books.md)。每隔两秒读取一次 11 个市场的订单簿，共读四次。订单簿的哈希和时间戳总是同时变化。其余时候时间戳保持原值，最多比读取时间早 119 秒。第 7 课读取了 15,000 对订单簿，其中 127 对的两个时间戳不同。样本中只见到 `v1` 市场，`v2` 的标识符规则取自文档。
- **Checked:** 2026-11-30（补充了单个订单簿的请求和响应字段，说明了不支持的版本及结果标签的命名，并根据两份文档修正了价格排序的说明）。

### PF-15

2026-11-26 12:28:44 至 12:38:43 UTC，第 7 课比较了 50 个市场的 12,227 对 YES 和 NO 订单簿。每对订单簿的时间戳相同，买卖两侧都有挂单。在所有样本中，NO 的最低卖价都等于 `1 - best YES bid`，NO 的最高买价都等于 `1 - best YES ask`。因此，两侧最低卖价之和等于 1 加上 YES 的买卖价差，两侧最高买价之和等于 1 减去该价差。12,218 对订单簿在每个互补价位的挂单量都相同。其余九对各只有一个价位的挂单量不同。

另见 PF-13、PF-14。
- **Source:** [第 7 课](../lessons/07-yes-no-sum/README.md) 记录了这 50 个市场在上述时段的结果。当天更早的 12:18:05 至 12:19:04 UTC，同一课观察了 20 个市场，全部 443 对订单簿的对应挂单量都相同。[第 20 课](../lessons/20-mirror-exceptions/README.md) 在 2026-11-30 09:12 至 09:42 UTC 观察到，31,849 对可比订单簿中有 11 对各有一个价位的挂单量不同。这些观察纠正了早先关于互补订单（PF-13）深度总是相同的说法。
- **Checked:** 2026-11-30

### PF-16

Polymarket 按 `C * rate * p * (1 - p)` 计算以 USDC 计价的吃单手续费，其中 `C` 是份数，`p` 是每份价格。挂单方免交易手续费。公布的各类别费率从 0 到 0.05。各市场的 `feeSchedule.rate` 给出费率，`feeSchedule.exponent` 给出价格项的指数。第 7 课在 2026-11-26 观察到的所有费率表中，`exponent` 均为 1。若 `feesEnabled` 为假，手续费为零。若为真，但缺少费率表或费率，就无法确定手续费。

手续费取整到小数点后五位。最低收费为 0.00001 USDC，低于此数的手续费按零计。对于高于最低收费的金额，文档没有规定向哪个方向取整。

另见 PF-14、PF-93。
- **Source:** [手续费](https://docs.polymarket.com/trading/fees.md)、[市场详情](https://docs.polymarket.com/market-data/market-details.md#trading-fees)。文档给出的手续费单位是 USDC，本条早期版本写成了 pUSD。第 7 课和第 8 课假定超过最低收费时向下取整，尚未用已结算的交易验证这个假设。
- **Checked:** 2026-11-30

### PF-17

一个负风险事件包含多个二元市场，它们的结果互斥。组内恰有一个市场判定为 YES，其余全部为 NO。没有部分兑付。若对每个可能获胜的结果各持有一份 YES，结果确定后合计可兑付 `1 pUSD`。在选定市场拆分抵押品（PF-13），可得到该市场的一份 YES 和一份 NO。这份 NO 可在一次原子操作中换成其他每个市场的 YES。只有转换扣费为零，才能从其余每个市场各得到完整的一份 YES。PF-40 说明了 CTF 适配器如何按市场扣费。

增补型负风险事件在开盘后还可以增加结果。它包含已命名的结果、以后可能命名的占位结果，以及一个“Other”结果。当已命名的结果都未胜出时，“Other”胜出。每命名一个占位结果，“Other”涵盖的范围就相应缩小。文档要求只交易已命名的结果。

另见 PF-13、PF-18、PF-38、PF-40。
- **Source:** [负风险市场](https://docs.polymarket.com/concepts/negative-risk.md)、[市场与事件](https://docs.polymarket.com/concepts/markets-events.md)、[持仓与代币](https://docs.polymarket.com/concepts/positions-tokens.md)、[CTF 适配器的扣费与 YES 转账](https://github.com/Polymarket/neg-risk-ctf-adapter/blob/f78b35b0863b4308a431ca307d06f49b2ea65e78/src/NegRiskAdapter.sol#L330-L355)。适配器源码显示转换可能扣费，本条据此修正了早先关于一比一转换的说法。未核查组内部分市场已确定结果时的转换。文档只描述了从 NO 到 YES 的转换。
- **Checked:** 2026-11-30

### PF-18

`GET https://gamma-api.polymarket.com/events` 列出事件，每个事件都含有 `markets`。请求无需账户或密钥。只有发送 `Accept-Encoding: gzip` 的请求，才能在一页中取得超过 50 个事件。PF-17 所述事件的 `negRisk` 为真，增补型事件的 `negRiskAugmented` 也为真。其“Other”市场的 `negRiskOther` 为真。

2026-11-26 交易量最高的 50 个开放事件中，有 17 个负风险事件，其中 12 个为增补型。每个增补型事件恰有一个“Other”市场，这 12 个市场均未标为 `active`。既未标为 `active` 也未标为 `closed` 的 395 个市场全部属于增补型事件。全部 17 个标为 `closed` 的市场，其 `outcomePrices` 均为 `["0", "1"]`，即结果已判定为 NO。

另见 PF-17。
- **Source:** [列出事件](https://docs.polymarket.com/api-reference/events/list-events.md) 说明了该接口。压缩要求来自请求 100 个事件时接口返回的错误消息（`gzip_required`）。第二段的数据来自约 12:42 UTC 读取的一次响应。根据这些计数和 PF-17，可以推测，既未标为 `active` 也未标为 `closed` 的市场是占位市场。文档没有给出这条规则。
- **Checked:** 2026-11-26

### PF-38

在 Polygon（链 ID 137）上，CTF 负风险事件可以通过下列合约使用 pUSD。Conditional Tokens 记录各结果代币的余额。Protocol V2 市场由 PositionManager 记录这些余额，NegRiskModule 处理负风险头寸。两套系统都使用 pUSD。

| CTF 路径上的合约 | Polygon 地址 |
|---|---|
| pUSD（代理） | `0xC011a7E12a19f7B1f670d46F03B03f3342E82DFB` |
| CollateralOnramp | `0x93070a847efEf7F70739046A929D47a521F5B8ee` |
| NegRiskCtfCollateralAdapter（pUSD 入口） | `0xadA2005600Dec949baf300f4C6120000bDB6eAab` |
| Neg Risk Adapter（转换头寸） | `0xd91E80cF2E7be2e162c6513ceD06f1dD0dA35296` |
| Conditional Tokens | `0x4D97DCd97eC945f40cF65F87097ACe5EA0476045` |

拆分时，pUSD 入口合约将 pUSD 解包为 USDC.e。转换头寸时，它把退回的 USDC.e 重新封装成 pUSD。底层 Neg Risk Adapter 的 `col()` 返回 USDC.e 的地址（`0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174`），`wcol()` 返回封装抵押品的地址（`0x3A3BD7bb9528E159577F7C2e685CC81A765002E2`）。

另见 PF-13、PF-17、PF-39、PF-40、PF-96。
- **Source:** 合约表和两套持仓系统的说明来自 [Polymarket 合约部署清单](https://docs.polymarket.com/resources/contracts.md)。底层代币也与[适配器的 Polygon 部署文件](https://github.com/Polymarket/neg-risk-ctf-adapter/blob/f78b35b0863b4308a431ca307d06f49b2ea65e78/addresses.json)一致。[拆分代码](https://github.com/Polymarket/ctf-exchange-v2/blob/ccc0596074f4dfd62c944fbca4de252893b82b4b/src/adapters/CtfCollateralAdapter.sol#L54-L75)和[转换时封装 USDC.e 的代码](https://github.com/Polymarket/ctf-exchange-v2/blob/ccc0596074f4dfd62c944fbca4de252893b82b4b/src/adapters/NegRiskCtfCollateralAdapter.sol#L86-L97)展示了 pUSD 的流向。在区块 98215913，pUSD 适配器的查询函数返回的地址与 Conditional Tokens、Neg Risk Adapter、pUSD 及两种底层代币的地址一致。pUSD 代理报告的精度为六位小数。
- **Checked:** 2026-11-30

### PF-39

CTF 负风险市场 ID 的最低字节为零。将该字节设为问题索引，即可得到对应的问题 ID。转换掩码的第 `i` 位选中第 `i` 个问题的 NO。Neg Risk Adapter 使用自己的地址作为预言机地址，推导二元条件 ID。它用封装抵押品推导 YES 和 NO 的代币 ID。

另见 PF-38、PF-40。
- **Source:** [NegRiskIdLib](https://github.com/Polymarket/neg-risk-ctf-adapter/blob/f78b35b0863b4308a431ca307d06f49b2ea65e78/src/libraries/NegRiskIdLib.sol)、[计算条件 ID 和头寸 ID 的函数](https://github.com/Polymarket/neg-risk-ctf-adapter/blob/f78b35b0863b4308a431ca307d06f49b2ea65e78/src/NegRiskAdapter.sol#L79-L103)。在区块 98215913，Gamma 事件 770450 的问题数、全部五个条件 ID 和全部十个头寸 ID 均与适配器一致。
- **Checked:** 2026-11-30

### PF-40

在 CTF 转换中，若从 `k` 个不同问题中各取 `a` 个最小单位的 NO，扣费为 `fee = (a * getFeeBips(marketId)) // 10_000`，向下取整。适配器为其余每个问题各交付 `a - fee` 单位的 YES，同时释放 `(k - 1) * (a - fee)` 单位的抵押品。若扣费大于零，扣下的份额和抵押品归入金库。

另见 PF-17、PF-38、PF-39。
- **Source:** [`NegRiskAdapter.convertPositions` 中的扣费计算、抵押品释放和 YES 转账](https://github.com/Polymarket/neg-risk-ctf-adapter/blob/f78b35b0863b4308a431ca307d06f49b2ea65e78/src/NegRiskAdapter.sol#L330-L355)。在 Polygon 区块 98215913，适配器为 Gamma 事件 770450 返回的费率是零个基点。在本地分叉上，先拆分，再分别用一个和两个 NO 头寸转换。两次试验中，五个问题都各留有完整的一份 YES。两种转换分别退回零和一份 pUSD。扣费大于零的情形只核查了源码。
- **Checked:** 2026-11-30

### PF-93

Gamma 的公开接口 `GET /markets/keyset` 接受 `closed`、`end_date_min`、`end_date_max` 和排序方式。读取下一页时，保留原来的筛选条件，把返回的 `next_cursor` 作为 `after_cursor` 发送。`endDate` 和 `closedTime` 记录不同的时间。对于 Gamma 市场 4518081，前者与预定开球时间 2026-11-24 19:45 UTC 相同。Gamma 记录的关闭时间为 22:05:13 UTC。第 24 课按结果标签在数组中的顺序，将标签与 PF-14 的标识符配对。队名和 Up/Down 标签也按此顺序处理。

另见 PF-14、PF-16。
- **Source:** [Gamma 市场列表](https://docs.polymarket.com/api-reference/markets/list-markets-keyset-pagination.md)。上述时间和标签均来自实际响应。核查当日，市场 4518081 的 Gamma 费率表也与 CLOB 市场的 `fd` 参数一致，费率为 0.05，指数为 1，仅对吃单方收费。详见 PF-16 和[市场详情](https://docs.polymarket.com/market-data/market-details.md)。
- **Checked:** 2026-11-30

### PF-94

公开的 CLOB 接口 `GET /prices-history` 用 `market` 指定一个结果代币，`startTs` 和 `endTs` 使用以秒计的 Unix 时间戳。批量接口 `POST /batch-prices-history` 的 `markets` 最多接受 20 个代币 ID，JSON 请求体使用 `start_ts` 和 `end_ts`。`fidelity` 的单位是分钟。每个代币各有一组 `{t, p}` 观测值。响应中没有买价、卖价或单笔成交数量，也没有标记 `p` 的来源。时间戳可能偏离整分，最后一个观测值也可能重复出现。

在以下核查中，图表采样的是订单簿买卖报价的中间价。2026-11-30，市场 666611 在 09:38:18 和 09:42:16 UTC 两次读取的订单簿哈希相同。买价为 0.010，卖价为 0.032，最近成交价为 0.026。两次读取之间的所有图表点均为 0.021。市场 2998861 的订单簿于 09:46:31 UTC 读取，上次变动在 09:43:10 UTC。买价为 0.62，卖价为 0.74，最近成交价为 0.40。从 09:43:12 到 09:46:23 UTC 的四个图表点均为 0.68。按网站文档，买卖价差超过 0.10 时切换到最近成交价。用这条规则计算，第二个例子会得到另一个价格。对于已确定结果的市场 4518081，2026-11-23 20:00–21:00 UTC 每个代币各有 12 个五分钟观测值，公开成交数据在这段时间内没有成交记录。

另见 PF-14。
- **Source:** [单个代币的历史价格](https://docs.polymarket.com/api-reference/markets/get-prices-history.md)、[批量历史价格](https://docs.polymarket.com/api-reference/markets/get-batch-prices-history.md)、[显示价格](https://docs.polymarket.com/concepts/prices-orderbook.md)及公开的 [Data API 成交数据](https://data-api.polymarket.com/v2/openapi.json)。上述图表对比来自第 24 课的观察。API 规范没有说明在其他盘口条件下如何取价。
- **Checked:** 2026-11-30

### PF-95

`GET https://data-api.polymarket.com/v2/resolutions?condition=...` 最多接受 20 个用逗号分隔的条件 ID。已进入终态的条件记录可以按结果顺序提供 `payouts`，以百万分之一为单位记录每份的兑付比例，同时给出 `resolved_at` 和 `resolved_block`。已确定结果的 UMA 生命周期记录可能省略这三个字段，其中的 `last_update_timestamp` 记录生命周期更新的时间。遇到这种情况，第 24 课会单独查找兑付事件（PF-96）。

`was_disputed` 描述 Data API 记录的争议历史。Gamma 另提供 `umaResolutionStatuses` 数组。2026-11-24 至 2026-11-30 UTC 期间，第 24 课确认兑付的市场中，有 13 个在该数组中出现 `disputed`，但 Data API 对相同条件返回 `false`。仅凭一条 `proposed` 记录或重复提议，无法断定曾发生争议。

另见 PF-96、PF-101。
- **Source:** [结果判定状态](https://docs.polymarket.com/api-reference/markets/get-resolution-state.md)、[Data API 字段定义](https://data-api.polymarket.com/v2/openapi.json)和 [Gamma 响应结构](https://docs.polymarket.com/api-reference/markets/list-markets-keyset-pagination.md)。两者的差异来自第 24 课记录的成对响应。
- **Checked:** 2026-11-30

### PF-96

Polygon 上的 v1 Conditional Tokens 合约地址为 `0x4d97dcd97ec945f40cf65f87097ace5ea0476045`。合约先记录各结果的兑付分子，再发出 `ConditionResolution` 事件。条件 ID 是第一个带索引的参数。事件数据包含结果槽位数和兑付分子数组。每个结果的兑付比例等于其分子除以所有分子之和。这条日志所在的区块标明从何时起可以按该比例兑付。此前的预言机事件或条件准备事件可能出现在更早的区块。

另见 PF-38、PF-95、PF-101。
- **Source:** [Polymarket 合约](https://docs.polymarket.com/resources/contracts.md)和 [ConditionalTokens.reportPayouts](https://github.com/gnosis/conditional-tokens-contracts/blob/master/contracts/ConditionalTokens.sol)。通过 Polygon 的公开 `eth_getLogs` 接口查询市场 7295971，得到区块 97914763 的 `[0, 1]`，时间为 2026-11-25 03:33:34 UTC。其 UMA 生命周期记录所列交易位于区块 97847423，其中记录的是条件准备。
- **Checked:** 2026-11-30

### PF-101

对于通过 UMA 判定结果的预测市场，提交结果提议即进入异议期。结果确定后，胜出份额即可兑付。按 Polymarket 的说明，在没有异议时，从提议到确定结果默认约需两小时。每个请求可自定义异议期长度。Gamma 也通过 `GET /market-clarifications` 发布规则说明，可按市场或事件 ID 筛选。每条说明都有自己的正文和发布时间戳。

另见 PF-95、PF-96。
- **Source:** [结果判定](https://docs.polymarket.com/concepts/resolution.md)、[市场详情](https://docs.polymarket.com/market-data/market-details.md#market-clarifications)、[UMA 以秒计的自定义异议期](https://github.com/UMAprotocol/uma-docs/blob/master/developers/optimistic-oracle/solidity-examples.md)。第 25 课查看了七个 Gamma 市场。两个单场比赛市场和达拉斯天气市场返回的 `customLiveness` 均为 900，其余市场返回零或省略该字段。课程用这些值估算时间，未逐个核实各市场实际部署的预言机设置。
- **Checked:** 2026-11-30

### PF-193

公开行情 WebSocket `wss://ws-subscriptions-clob.polymarket.com/ws/market` 接受 `market` 订阅。订阅时在 `assets_ids` 中列出结果代币 ID。每条 `last_trade_price` 消息报告一笔成交。`asset_id` 标识对应的结果代币，`price` 和 `size` 给出成交价格和数量，`timestamp` 是以毫秒计的 Unix 时间戳。`side` 表示吃单方对该代币的买卖方向。`BUY` 表示吃单方买入了该代币。

该频道的 `book` 消息分别列出每个价位买单和卖单的总量。`price_change` 消息给出各变动价位更新后的挂单量。这两种消息都无法区分同一价位上的各笔挂单，因此无法从公开订单簿确定某个挂单方排在队列的什么位置。

- **Source:** [Polymarket 行情 WebSocket 规范](https://docs.polymarket.com/asyncapi.json)、[实时数据](https://docs.polymarket.com/market-data/realtime-data.md)。
- **Checked:** 2026-11-30

### PF-194

Polymarket 的下单指南说明，对于挂在订单簿上的限价单，CLOB 订单簿字段 `min_order_size` 以对应结果代币的份数计。Gamma 也提供 `orderMinSize` 字段，其市场详情指南给出的单位是 USDC。因此，第 32 课使用订单簿给出的份数来设定假想限价单的下单量。

- **Source:** [提交限价单](https://docs.polymarket.com/trading/place-orders.md#place-a-limit-order)、[市场详情中的交易限制](https://docs.polymarket.com/market-data/market-details.md#trading-constraints)。
- **Checked:** 2026-11-30

### PF-492

Gamma 的公开接口 `GET /public-search` 可以返回事件及其下的市场，加上 `keep_closed_markets=1` 时也包括已关闭的市场。同一个名称可能匹配多个问题。用 Gamma 市场 ID 调用 `GET /markets/{id}` 可以选定单个问题。CLOB 的 `GET /markets/{condition_id}` 接受条件 ID。2026-12-01（UTC）查询 Gamma 市场 7454116 和 2243499 时，CLOB 返回的条件 ID、结果标签和按顺序排列的代币 ID 都与 Gamma 一致，也符合 PF-14 中各版本的 ID 规则。

- **Source:** [Gamma 搜索](https://docs.polymarket.com/api-reference/search/search-markets-events-and-profiles.md)、[Gamma 市场查询](https://docs.polymarket.com/api-reference/markets/get-market-by-id.md)、[Gamma 上的网球市场](https://gamma-api.polymarket.com/markets/7454116)及[它在 CLOB 的记录](https://clob.polymarket.com/markets/0x0f296a38e6d345a696ea35f796dc10464c64267c4ea4584481dceba1cc42e772)。
- **Checked:** 2026-12-01

### PF-506

Polymarket 的公开 Data API 通过 `GET /v2/trades` 提供吃单方一侧的成交。一次查询最多可带 20 个条件 ID。使用这个筛选条件时，接口忽略 `start` 和 `end`，所以每次带游标翻页都要保持同一组条件，再按时间筛选返回的行。成交的 `timestamp` 是结算区块的时间，精确到秒。每行还给出结算交易的哈希。市场 WebSocket 另有一个毫秒级的撮合时间（PF-193）。

- **Source:** [Data API v2 的 trades 接口和 Trade 结构](https://data-api.polymarket.com/v2/openapi.json)。
- **Checked:** 2026-12-01

## Kalshi

### PF-97

Kalshi 在 `https://external-api.kalshi.com/trade-api/v2` 提供公开行情，无需账户或认证请求头。`GET /events/{event_ticker}` 返回事件及其下属的各个市场。每个市场都有交易代码、`rules_primary` 和 `rules_secondary`。`GET /series/{series_ticker}` 提供合约条款的网址和该系列用于结算的信息来源。市场规则摘要有时会省略合约条款中的兑付条件。

- **Source:** [市场数据入门](https://docs.kalshi.com/getting_started/quick_start_market_data.md)、[查询事件](https://docs.kalshi.com/api-reference/events/get-event.md)、[查询系列](https://docs.kalshi.com/api-reference/market/get-series.md)。第 25 课匿名读取了七个事件及其所属系列。例如，[冠军合约](https://assets.kalshi.com/contract_terms/TITLE.pdf)说明了并列夺冠时如何兑付，波士顿市场的摘要省略了这一条款。
- **Checked:** 2026-11-30

### PF-98

`GET /markets/orderbooks` 最多接受 100 个 `tickers` 查询参数，每个参数对应一个市场。每份返回结果都标有对应的交易代码。`orderbook_fp.yes_dollars` 和 `no_dollars` 按价格从低到高列出买单。每个价位用两个十进制字符串分别表示美元报价和合约数量。一侧价格为 `p` 的买单，同时也是另一侧价格为 `1 - p`、数量相同的卖单。因此，一侧没有买单，另一侧就没有卖单。返回数据没有订单簿时间戳或序列号。

- **Source:** [批量查询市场订单簿](https://docs.kalshi.com/api-reference/market/get-multiple-market-orderbooks.md)。第 25 课每次采样都用一次匿名请求读取全部七个订单簿。
- **Checked:** 2026-11-30

### PF-99

常规吃单手续费在取整前为 `0.07 × multiplier × contracts × price × (1 - price)`，价格和手续费都以美元计。`quadratic` 类型的系列均按此规则收取吃单费，包括对挂单也收费的系列。系列给出 `fee_type` 和 `fee_multiplier`。单个事件可以覆盖这两项设置，市场也可以指定手续费减免的到期时间。

每笔成交的手续费都**向上**取整，精确到百万分之一美元。随后，买方应扣的总额再按账户余额的最小单位向上取整。直接会员的最小单位为 $0.0001，非直接会员为 $0.01。同一订单会把取整时多扣的金额结转到后续成交，按余额最小单位的整数倍返还。返还后，本笔成交的净手续费最低为零。

- **Source:** [Kalshi 费率表](https://kalshi.com/docs/kalshi-fee-schedule.pdf)、[手续费取整规则](https://docs.kalshi.com/getting_started/fee_rounding.md)、[查询系列](https://docs.kalshi.com/api-reference/market/get-series.md)、[查询事件](https://docs.kalshi.com/api-reference/events/get-event.md)。第 25 课观察的七个事件均沿用系列设置，各市场均无手续费减免。所属系列的倍率都是 1。取整规则依据文档核对，未做实际交易。
- **Checked:** 2026-11-30

### PF-100

市场的 `close_time` 是交易截止时间。`expected_expiration_time` 是预计到期时间，`latest_expiration_time` 是市场列出的最迟到期时间。结果判定后，可在 `settlement_timer_seconds` 指定的时限内提出异议。如果结果修订，这段时间重新起算。结算时按持仓兑付，写入 `settlement_ts`，并将市场状态设为终态 `finalized`。

November 30, 2026 当天，纽约和达拉斯的最高气温市场都预计在 December 1 的 20:00 UTC 到期，列出的异议期均为 300 秒。两者的 `early_close_condition` 都规定，November 30 的数据发布后，以随后第一个美东时间早上 7 点或 8 点为提前收盘时间，最迟到 November 30 后一周。如果报告在次日早晨符合条件，按条款得出的时间便与预计到期时间不同。本次采集记录了条款和预计时间，未观察到结果判定或兑付。

- **Source:** [查询市场](https://docs.kalshi.com/api-reference/market/get-markets.md)、[市场生命周期](https://docs.kalshi.com/getting_started/market_lifecycle.md)、[纽约市场](https://external-api.kalshi.com/trade-api/v2/markets/KXHIGHNY-26NOV30-B61.5)、[达拉斯市场](https://external-api.kalshi.com/trade-api/v2/markets/KXHIGHTDAL-26NOV30-B60.5)。
- **Checked:** 2026-11-30

### PF-496

Kalshi 的 GLOBALTEMPERATURE 合约条款把到期时间列为美国东部时间上午 10:00。11 月 30 日纽约和达拉斯的两个具体市场另外规定，数据发布后可以提前收盘（PF-100）。合约通则和具体市场的字段描述的是两种不同的时间条件。

- **Source:** [GLOBALTEMPERATURE 合约条款的到期时间](https://assets.kalshi.com/contract_terms/GLOBALTEMPERATURE.pdf)、[纽约市场](https://external-api.kalshi.com/trade-api/v2/markets/KXHIGHNY-26NOV30-B61.5)和[达拉斯市场](https://external-api.kalshi.com/trade-api/v2/markets/KXHIGHTDAL-26NOV30-B60.5)。
- **Checked:** 2026-12-01

### PF-497

Kalshi 的公开接口 `GET /markets/candlesticks` 按市场代码分组返回 K 线。间隔为一分钟时，每根 K 线给出该时段的结束时间，以及 Yes 买价和卖价各自的开盘、最高、最低和收盘值。成交价和成交量另有字段。这些汇总数据不包含各价位上的挂单量，也不包含一分钟内各次变动的先后顺序。

- **Source:** [批量获取市场 K 线的请求和响应结构](https://docs.kalshi.com/api-reference/market/batch-get-market-candlesticks.md)。
- **Checked:** 2026-12-01

## Base

### PF-63

Base 主网的链 ID 为 8453，使用 ETH。可通过公共节点 `https://mainnet.base.org` 免费读取数据，节点有请求频率限制。`eth_getBlockReceipts` 可一次返回整块的交易回执。Base 于 October 8, 2026 从该节点移除了 `debug` 和 `trace` 命名空间。Multicall3 在 Base 上的部署地址见 PF-22。

在 November 30, 2026，无需账户或 API 密钥，该节点对 `eth_chainId` 返回 `0x2105`，并返回了区块 64190607 的 11 份回执。对该区块内的交易 `0x6a309c14c04fd48757417f7cbdc88f7e82c9f8f449bd6f04fda3a7b5f502aace` 调用 `debug_traceTransaction` 时，节点的请求过滤器拒绝了该请求，返回 JSON-RPC 错误 `-32611`。

另见 PF-22。
- **Source:** [Base 网络信息](https://docs.base.org/get-started/connect-to-base)、[整块回执 RPC](https://docs.base.org/base-chain/api-reference/ethereum-json-rpc-api/eth_getBlockReceipts)、[Multicall3 部署清单](https://github.com/mds1/multicall3/blob/main/deployments.json)。
- **Checked:** 2026-11-30

### PF-64

Base 普通交易的手续费以 wei 计，等于 `gasUsed * effectiveGasPrice + l1Fee + operatorFee`。回执中的 `effectiveGasPrice` 包含 L2 基础费和优先费，`l1Fee` 是将数据发布到 Ethereum 的费用。从 Isthmus 启用到 Jovian 启用前，运营方费用按 `(gasUsed * operatorFeeScalar) // 1_000_000
+ operatorFeeConstant` 计算，使用整数除法。Jovian 将公式改为 `gasUsed * operatorFeeScalar * 100 + operatorFeeConstant`，并在回执中新增 `daFootprintGasScalar` 字段。两个运营方费用参数只要有一个非零，回执就列出两者。两者都为零时，回执将它们一并省略。

存入交易（类型 `0x7e`）占用区块 gas，在 L2 一侧的费用为零。用户从 Ethereum 发起存入时，在 L1 支付那笔交易的费用。

另见 PF-6、PF-65。
- **Source:** [Base 网络费用](https://docs.base.org/specifications/transactions/network-fees)、[Jovian 的运营方费用](https://docs.base.org/upgrades/jovian/exec-engine#operator-fee)、[Isthmus 的回执字段与存入交易费用豁免](https://docs.base.org/upgrades/isthmus/exec-engine#receipts)、[存入交易的执行](https://docs.base.org/specifications/base-protocol/bridging/deposits#execution)。
- **Checked:** 2026-11-30

### PF-65

Base 主网于 December 4, 2025 将 L2 基础费下限设为每单位 gas 200,000 wei。Base 于 February 19, 2026 将下限提高到每单位 gas 5,000,000 wei（0.005 gwei）。在该设置生效期间，每笔普通交易消耗的每单位 gas 都至少按此下限收费，即使该笔交易没有产生日志。

另见 PF-64。
- **Source:** [Base 主网配置变更记录](https://docs.base.org/base-chain/network-information/configuration-changelog#base-mainnet)、[基础费下限规则](https://docs.base.org/upgrades/jovian/exec-engine#minimum-base-fee)。
- **Checked:** 2026-11-30

### PF-66

Base 于 July 2025 在主网引入 Flashblocks。当时每个区块用时两秒，构建者在此期间每隔 200 毫秒推送一次预确认。Denim 于 November 5, 2026 的 18:00 UTC 取代 Flashblocks。此后，每个 200 毫秒的时段对应一个 L2 规范链上的区块，拥有自己的哈希、回执和状态根。常规区块时间戳精确到整秒，可选字段 `timestampMs` 给出以毫秒计的完整时间戳。查询历史区块时，如果缺少区块体或 BaseTime 元数据，RPC 响应就会省略这个字段。Denim 启用后，仅凭整秒字段无法还原时间戳的毫秒部分。此后每个区块的前两笔交易分别携带 L1 信息和 BaseTime 更新。两笔都是协议存入交易。

- **Source:** [Base 对 Flashblocks 上线的回顾](https://www.base.org/blog/flashblocks-deep-dive)、[Denim 主网启用说明](https://docs.base.org/upgrades/denim/overview)、[Denim 区块格式与 RPC 时间戳](https://docs.base.org/upgrades/denim/200ms-blocks)。
- **Checked:** 2026-11-30。核实了 Denim 的启用时间，以及历史区块的 RPC 响应在什么情况下省略 `timestampMs`。

### PF-67

Base 上的外部账户可以委托合约执行代码。自 Isthmus 于 May 9, 2025 启用以来，这类账户的代码可以存放一个 23 字节的委托标记，由 `ef0100` 和随后的 20 字节地址组成。该地址指向提供执行代码的合约。因此，查询代码时，也会在已设置委托的账户上查到非空代码。

- **Source:** [Base 启用 Isthmus 的说明](https://docs.base.org/upgrades/isthmus/overview)、[EIP-7702 委托标记](https://eips.ethereum.org/EIPS/eip-7702#delegation-indicator)。
- **Checked:** 2026-11-30

### PF-68

各项目公布的 Base 主网池子工厂如下。

| 部署 | 工厂地址 |
|---|---|
| Uniswap V2 | `0x8909Dc15e40173Ff4699343b6eB8132c65e18eC6` |
| Uniswap V3 | `0x33128a8fC17869897dcE68Ed026d694621f6FDfD` |
| PancakeSwap V3 | `0x0BFbCF9fa4f9C56B0F40a671Ad40E0805A091865` |
| Solidly V3 | `0x70Fe4a44EA505cFa3A57b95cF2862D4fd5F0f687` |
| Aerodrome classic | `0x420DD381b31aEf6683db6B902084cB0FFECe40Da` |
| Aerodrome Slipstream，初始部署 | `0x5e7BB104d84c7CB9B682AaC2F3d509f5F406809A` |
| Aerodrome Slipstream，Gauge Caps | `0xaDe65c38CD4849aDBA595a4323a8C7DdfE89716a` |
| Aerodrome Slipstream，Gauges V3 | `0xf8f2eB4940CFE7d13603DDDD87f123820Fc061Ef` |

Uniswap V2 工厂用 `getPair` 按两个代币地址查询池子。Uniswap V3 和 PancakeSwap V3 用 `getPool` 按两个代币和费率档位查找。Solidly V3 用 `getPool(address,address,int24)` 按两个代币和池子的 tick 间距查找。Aerodrome 的两种工厂接口都提供 `isPool(address)`，可查明某个池子是否由该工厂创建。

Uniswap V4 在 Base 上的全部池子由同一个 PoolManager 管理，地址为 `0x498581ff718922c3f8e6a244956af099b2652b2b`。管理合约发出的事件用池 ID 区分各个池子。

另见 PF-2、PF-55、PF-69、PF-80、PF-81、PF-149。
- **Source:** [Uniswap V2 部署清单](https://developers.uniswap.org/docs/protocols/v2/deployments)、[Uniswap V3 在 Base 的部署](https://developers.uniswap.org/docs/protocols/v3/deployments/v3-base-deployments)、[Uniswap V4 在 Base 的部署](https://developers.uniswap.org/docs/protocols/v4/deployments#base-8453)、[PancakeSwap V3 部署清单](https://developer.pancakeswap.finance/contracts/v3/addresses)、[Solidly 在 Base 的部署](https://docs.solidly.com/resources/contract-addresses.html#base)、[Aerodrome classic 部署清单](https://github.com/aerodrome-finance/contracts#deployment)、[Slipstream 部署清单](https://github.com/aerodrome-finance/slipstream#deployments)。各工厂如何核验池子归属，见 [Uniswap V2](https://github.com/Uniswap/v2-core/blob/master/contracts/interfaces/IUniswapV2Factory.sol)、[Uniswap V3](https://github.com/Uniswap/v3-core/blob/main/contracts/interfaces/IUniswapV3Factory.sol)、[PancakeSwap V3](https://github.com/pancakeswap/pancake-v3-contracts/blob/main/projects/v3-core/contracts/interfaces/IPancakeV3Factory.sol)、[Solidly V3](https://sourcify.dev/server/v2/contract/8453/0x70Fe4a44EA505cFa3A57b95cF2862D4fd5F0f687?fields=abi)、[Aerodrome classic](https://github.com/aerodrome-finance/contracts/blob/main/contracts/interfaces/factories/IPoolFactory.sol) 和 [Slipstream](https://github.com/aerodrome-finance/slipstream/blob/main/contracts/core/interfaces/ICLFactory.sol) 的接口。
- **Checked:** 2026-11-30

### PF-69

Uniswap V2 和 Aerodrome classic 的交易对都发出 `Swap` 事件。事件数据有四个无符号金额，依次为 token0 输入、token1 输入、token0 输出、token1 输出。收款人在 Uniswap 事件签名中是最后一个参数，在 Aerodrome 中是第二个，因此两者的首个日志主题不同。在简单兑换中，看哪个代币的输入和哪个代币的输出非零，就能判断兑换方向。Uniswap V2 的兑换也允许两种代币的输入量都为正，前提是通过交易对的余额检查（PF-150）。

Uniswap V3、Solidly V3 和 Aerodrome Slipstream 使用相同的 `Swap` 事件签名。前两个金额是池内 token0 和 token1 余额的有符号变化量。正数表示代币流入池子，负数表示代币流出池子。PancakeSwap V3 的前五个数据字相同，随后还有以 token0 和 token1 计的协议费，因此它的 `Swap` 事件有七个数据字，签名也不同。可通过池子的 `token0()` 和 `token1()` 确认两侧各是哪种资产。Slipstream 和 PancakeSwap V3 都把兑换手续费计入应付给池子的输入量。结算时实际转入的金额已包含这笔费用。

在 V4 中，管理合约发出的 `Swap` 事件将池 ID 和调用者地址列为索引参数。两个有符号金额从调用者的角度记账。负数表示调用者在这笔兑换中应付给管理合约的金额，正数表示调用者应收的金额。事件在 `afterSwap` 钩子之前发出，该钩子还能改变调用者的最终结算额。事件中没有代币地址。

ERC-20 和 ERC-721 使用相同的 `Transfer(address,address,uint256)` 事件签名。两种日志都以发出日志的地址标识代币合约，并将发送方和接收方列为索引参数。ERC-20 将金额写入一个 32 字节的数据字。ERC-721 将代币 ID 写入第四个主题，数据部分留空。

另见 PF-60、PF-68、PF-74、PF-75、PF-80、PF-125、PF-150。
- **Source:** [Uniswap V2 交易对接口](https://github.com/Uniswap/v2-core/blob/master/contracts/interfaces/IUniswapV2Pair.sol)、[Aerodrome classic 池子接口](https://github.com/aerodrome-finance/contracts/blob/main/contracts/interfaces/IPool.sol)、[Uniswap V3 池子事件](https://github.com/Uniswap/v3-core/blob/main/contracts/interfaces/pool/IUniswapV3PoolEvents.sol)、[PancakeSwap V3 池子事件](https://github.com/pancakeswap/pancake-v3-contracts/blob/main/projects/v3-core/contracts/interfaces/pool/IPancakeV3PoolEvents.sol)、[Base 上经过验证的 Solidly V3 池子源码](https://sourcify.dev/server/v2/contract/8453/0x551a0e3d267bea87048f08cc94cc6035ad99221b?fields=abi,sources)、[Slipstream 池子事件](https://github.com/aerodrome-finance/slipstream/blob/main/contracts/core/interfaces/pool/ICLPoolEvents.sol)、[Uniswap V4 池子事件](https://github.com/Uniswap/v4-core/blob/main/src/interfaces/IPoolManager.sol)、[PoolManager 实现](https://github.com/Uniswap/v4-core/blob/main/src/PoolManager.sol)、[V4 余额变化量](https://developers.uniswap.org/docs/protocols/v4/guides/flash-accounting)、[Slipstream 兑换的记账方式](https://github.com/aerodrome-finance/slipstream/blob/main/contracts/core/CLPool.sol#L679-L695)、[PancakeSwap V3 兑换的记账方式](https://github.com/pancakeswap/pancake-v3-contracts/blob/main/projects/v3-core/contracts/PancakeV3Pool.sol#L630-L646)、[ERC-20 Transfer 事件](https://eips.ethereum.org/EIPS/eip-20#transfer-1)、[ERC-721 Transfer 事件](https://eips.ethereum.org/EIPS/eip-721#specification)、[Solidity 事件编码](https://docs.soliditylang.org/en/latest/abi-spec.html#events)。
- **Checked:** 2026-11-30

### PF-181

Base 主网上封装原生 ETH 的合约地址为 `0x4200000000000000000000000000000000000006`。每存入一个 wei，WETH9 就记入一个最小单位的 WETH。每个最小单位的 WETH 可赎回一个 wei。Circle 公布的 Base 原生 USDC 地址为 `0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913`。在 Base 区块 64,234,672，两个合约的 `decimals()` 分别返回 18 和 6。

- **Source:** [Base 上封装原生 ETH 的代币地址](https://developers.uniswap.org/docs/protocols/v3/deployments/v3-base-deployments#wrapped-native-token-addresses)、[WETH9 预部署合约](https://specs.optimism.io/protocol/predeploys.html#weth9)、[WETH9 合约实现](https://github.com/ethereum-optimism/optimism/blob/2b1c99b39744579cc226077d356ae9e5f162db4a/packages/contracts-bedrock/src/vendor/WETH9.sol#L18-L52)、[Circle 公布的 Base USDC 地址](https://developers.circle.com/stablecoins/usdc-contract-addresses#mainnet)。
- **Checked:** 2026-11-30

### PF-188

Uniswap 公布的 Base 部署地址中，WETH 为 `0x4200000000000000000000000000000000000006`，QuoterV2 为 `0x3d4e44Eb1374240CE5F1B871ab261CD16335B76a`。Circle 公布的原生 USDC 地址为 `0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913`。在 Base 区块 64122122，调用 PF-68 所列工厂的 `getPool(WETH, USDC, 500)`，返回 `0xd0b53d9277642d899df5c87a3966a349a798f224`。池子的 token0 是 WETH，token1 是 USDC，两者的小数位数分别为 18 和 6。按此顺序，PF-56 的价格表示每个 WETH 最小单位对应多少个 USDC 最小单位。PF-187 的单池报价方法适用于这个池子。Base 区块头时间戳的精度见 PF-66。

- **Source:** [Uniswap 在 Base 的部署和池子查询方法](https://developers.uniswap.org/docs/protocols/v3/deployments/v3-base-deployments)、[Circle 的 USDC 部署清单](https://developers.circle.com/stablecoins/usdc-contract-addresses)。第 31 课在区块 64122122 一并查询了工厂、代币顺序、小数位数和费率。要恰好买入 0.1 WETH，池子的报价为 167.809635 USDC。
- **Checked:** 2026-11-30

### PF-189

Base 上的 GasPriceOracle 地址为 `0x420000000000000000000000000000000000000F`，它提供 PF-64 计算费用所需的数据。Fjord 在主网时间戳 1720627201（July 10, 2024, 16:00:01 UTC）引入了 `getL1FeeUpperBound`。该函数接受未签名交易序列化后的字节数，返回 L1 费用的估算上限，单位为 wei。Isthmus 在主网时间戳 1746806401（May 9, 2025, 16:00:01 UTC）引入了运营方费用和 `getOperatorFee`。该函数接受交易执行消耗的 gas 量，返回以 wei 计的运营方费用。

- **Source:** Base 的 [Fjord 启用说明](https://docs.base.org/upgrades/fjord/overview)、[Fjord 对预言机的改动](https://docs.base.org/upgrades/fjord/predeploys)、[Isthmus 启用说明](https://docs.base.org/upgrades/isthmus/overview)和 [Isthmus 对预言机的改动](https://docs.base.org/upgrades/isthmus/predeploys)。对于序列化后长 300 字节的未签名交易，Base 区块 20000000 的 L1 费用估算上限为 427,331,056,379 wei。在区块 64122122，同一字节数的估算上限为 1,092,508,114 wei，消耗 150,000 gas 的运营方费用为零。
- **Checked:** 2026-11-30（补充了两次升级的启用时间，并核实了 Isthmus 启用前的费用估算）。

## Arbitrum

### PF-86

Arbitrum One（链 ID 为 42161）于 April 17, 2025 启用 Timeboost，ExpressLaneAuction 代理合约地址为 `0x5fcb496a31b7AE91e7c9078Ec662bd7A55cd3079`。在 Timeboost 机制下，排序器按交易抵达时间确定顺序，普通交易有 200 ms 的名义延迟。通过快速通道提交的交易可跳过这一延迟。Arbitrum One 于 September 23, 2026 切换到 Priority Gas Auctions (PGA)。原拍卖合约及其日志仍可读取。

另见 PF-88。
- **Source:** Offchain Labs 归档的[部署表](https://github.com/OffchainLabs/arbitrum-docs/blob/7e3b438a0b3c36c66af407ec5255986ff3cb696d/arbitrum-docs/how-arbitrum-works/timeboost/how-to-use-timeboost.mdx)和 [Timeboost 简介](https://github.com/OffchainLabs/arbitrum-docs/blob/7e3b438a0b3c36c66af407ec5255986ff3cb696d/arbitrum-docs/how-arbitrum-works/timeboost/gentle-introduction.mdx)，以及[排序器的交易排序规则](https://developer.arbitrum.io/how-arbitrum-works/deep-dives/sequencer-transaction-flow)。PGA 的启用日期见 [ArbOS 61 公告](https://developer.arbitrum.io/notices/arbos61-upgrade-notice)。
- **Checked:** 2026-11-30

### PF-87

每次拍卖出售的是**下一轮**的控制权。第 `r` 轮的开始时间为 `offsetTimestamp + r * roundDurationSeconds`，以 Unix 秒计。事件中的结束时间为 `start + roundDurationSeconds - 1`，该秒也属于本轮。在 Arbitrum One 区块 422816395、437054250（三月首次扫描）、437054251（三月重放）、507945587 和 528801271，`roundTimingInfo()` 返回的偏移为 `1741687071`，轮长为 `60`。按此计算，每当 UTC 时钟的秒数到 51，新一轮就开始。计时设置变更时，合约发出 `SetRoundTimingInfo(uint64,int64,uint64,uint64,uint64)`。`resolvedRounds()` 返回两组数据，分别给出最近两次结算的控制者和轮次编号，最近的一次排在前面。

另见 PF-89、PF-90。
- **Source:** [轮次时间的计算](https://github.com/OffchainLabs/nitro-contracts/blob/67487333202561b74492d07de62a4f56be28560e/src/express-lane-auction/RoundTimingInfo.sol)、[为下一轮结算](https://github.com/OffchainLabs/nitro-contracts/blob/67487333202561b74492d07de62a4f56be28560e/src/express-lane-auction/ExpressLaneAuction.sol)、[计时事件与查询函数](https://github.com/OffchainLabs/nitro-contracts/blob/67487333202561b74492d07de62a4f56be28560e/src/express-lane-auction/IExpressLaneAuction.sol)、[按从新到旧顺序返回已结算轮次](https://github.com/OffchainLabs/nitro-contracts/blob/67487333202561b74492d07de62a4f56be28560e/src/express-lane-auction/ExpressLaneAuction.sol#L562-L566)。第 23 课按区块哈希调用查询函数，核对了样本中每次中标的时间戳。
- **Checked:** 2026-11-30

### PF-88

`reservePrice()` 是当前拍卖可接受的最低出价，`minReservePrice()` 是设置该底价时允许的下限。在 Arbitrum One 区块 422816395、437054250、437054251、507945587 和 528801271，这两个查询函数都返回以 WETH 计的 `1000000000000000` wei（0.001 WETH）。在同一组区块，`biddingToken()` 返回 `0x82af49447d8a07e3bd95bd0d56f35241523fbab1`，该代币的 `decimals()` 为 18。十一月观测的区块位于拍卖停用之后，仍保留这些设置。底价更新时，合约发出 `SetReservePrice(uint256,uint256)`，分别记录旧值和新值。

另见 PF-86、PF-89。
- **Source:** [拍卖接口及查询函数](https://github.com/OffchainLabs/nitro-contracts/blob/67487333202561b74492d07de62a4f56be28560e/src/express-lane-auction/IExpressLaneAuction.sol)、[设置底价的函数](https://github.com/OffchainLabs/nitro-contracts/blob/67487333202561b74492d07de62a4f56be28560e/src/express-lane-auction/ExpressLaneAuction.sol)。第 23 课在每个区块都用 PF-22 的方法一次读取四个查询结果。
- **Checked:** 2026-11-30

### PF-89

`AuctionResolved(bool,uint64,address,address,uint256,uint256,uint64,uint64)` 记录一轮拍卖的中标结果。签名主题之后的三个主题依次为 `isMultiBidAuction`、`firstPriceBidder`、`firstPriceExpressLaneController`。数据字依次为 `round`、`firstPriceAmount`、`price`、`roundStartTimestamp`、`roundEndTimestamp`。合约从中标人余额中扣除 `price`。合约信任拍卖人，由拍卖人根据收到的有效出价选择结算方式。按单笔出价结算时，拍卖人提交中标人的出价，中标人支付底价。按多笔出价结算时，拍卖人提交最高的两笔出价，中标人支付第二高的出价。事件中的标志位记录拍卖人选择的结算方式。事件不记录拍卖人收到的出价总数。`firstPriceAmount` 是中标人自己的出价。

另见 PF-87、PF-88、PF-90。
- **Source:** [事件声明](https://github.com/OffchainLabs/nitro-contracts/blob/67487333202561b74492d07de62a4f56be28560e/src/express-lane-auction/IExpressLaneAuction.sol#L83-L104)、[拍卖人选择结算方式的规则](https://github.com/OffchainLabs/nitro-contracts/blob/67487333202561b74492d07de62a4f56be28560e/src/express-lane-auction/IExpressLaneAuction.sol#L400-L420)、[中标人扣款与结算逻辑](https://github.com/OffchainLabs/nitro-contracts/blob/67487333202561b74492d07de62a4f56be28560e/src/express-lane-auction/ExpressLaneAuction.sol#L349-L503)。
- **Checked:** 2026-11-30

### PF-90

`SetExpressLaneController(uint64,address,address,address,uint64,uint64)` 有三个索引地址，依次为前任控制者、新控制者和转让方。事件数据记录轮次、开始时间和结束时间，结束的那一秒也计入该轮。结算时，合约先发出此事件，前任控制者和转让方均为零地址，再在同一笔交易中发出 PF-89 所述事件。出价人可以指定其他人担任控制者。如果之后再转让控制权，合约会再次发出控制者变更事件，记录前任控制者和发起转让的调用者。该事件不含成交价或客户交易清单。

另见 PF-87、PF-89。
- **Source:** [控制者变更事件](https://github.com/OffchainLabs/nitro-contracts/blob/67487333202561b74492d07de62a4f56be28560e/src/express-lane-auction/IExpressLaneAuction.sol#L106-L121)、[初次分配控制权](https://github.com/OffchainLabs/nitro-contracts/blob/67487333202561b74492d07de62a4f56be28560e/src/express-lane-auction/ExpressLaneAuction.sol#L354-L371)、[转让逻辑](https://github.com/OffchainLabs/nitro-contracts/blob/67487333202561b74492d07de62a4f56be28560e/src/express-lane-auction/ExpressLaneAuction.sol#L522-L559)。
- **Checked:** 2026-11-30

### PF-190

Uniswap 公布的 Arbitrum One v3 工厂和 QuoterV2 地址与 PF-55 所列的 Ethereum 地址相同。Arbitrum One 的 WETH 地址见 PF-88。Circle 公布的原生 USDC 地址为 `0xaf88d065e77c8cC2239327C5EDb3A432268e5831`。在 Arbitrum One 区块 528752888，工厂的 `getPool(WETH, USDC, 500)` 返回 `0xc6962004f452be9203591991d15f6b388e09e8d0`。池子的 token0 是 WETH，token1 是 USDC，两者的小数位数分别为 18 和 6。池子的价格和报价分别按 PF-56 和 PF-187 计算，单位与 PF-188 相同。

Arbitrum One 上连续的 L2 区块可以有相同的时间戳。排序器通常按自己的时钟设置时间戳，每个区块的时间戳都必须大于或等于前一个区块的时间戳。查找截至某个时刻的最后一个 L2 区块时，如果多个区块的时间戳都等于该时刻，就取其中最后一个。

- **Source:** [Uniswap 在 Arbitrum 的部署和池子查询方法](https://developers.uniswap.org/docs/protocols/v3/deployments/v3-arbitrum-deployments)、[Circle 的 USDC 部署清单](https://developers.circle.com/stablecoins/usdc-contract-addresses)、[Arbitrum 区块时间戳](https://docs.arbitrum.io/time)。在区块 528752888，要恰好买入 0.1 WETH，池子的报价为 167.817412 USDC。
- **Checked:** 2026-11-30

### PF-191

在 Arbitrum One 上，调用 `ArbGasInfo.getPricesInWei()`（地址为 `0x000000000000000000000000000000000000006c`），第二个返回值是发布数据的单价，单位为 wei，按压缩后的字节数计费。对排序器接收的普通交易，Nitro 按交易序列化并压缩后的字节数计算发布费用。它将以 wei 计的费用除以实际支付的 gas 单价，向下取整，换算为整数单位的 L2 gas。如果模型假定优先费为零，除数就是该区块的基础费率。

- **Source:** [ArbGasInfo 返回的价格元组](https://github.com/OffchainLabs/nitro/blob/consensus-v61/precompiles/ArbGasInfo.go#L23-L60)、[Nitro 的数据发布费用](https://github.com/OffchainLabs/nitro/blob/consensus-v61/arbos/l1pricing/l1pricing.go#L486-L517)、[Nitro 的数据发布 gas 计算方法](https://github.com/OffchainLabs/nitro/blob/consensus-v61/arbos/tx_processor.go#L449-L518)。在 Arbitrum One 区块 528752888，预编译合约返回的价格为压缩后每字节 19,674,592 wei。该区块的基础费率为每单位 gas 20,052,000 wei。
- **Checked:** 2026-11-30
