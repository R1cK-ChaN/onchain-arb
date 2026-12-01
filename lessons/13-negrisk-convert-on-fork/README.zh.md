> 本页译自 [README.md](README.md)，以英文版为准。

# 第 13 课：在 Polygon 本地 fork 上转换 NO 份额

第 8 课给一篮子份额估了价，里面每个结果各有一份 YES。持有人真能用 1 pUSD 凑齐这一篮子吗？本课在 Polygon 本地 fork 上拆分 pUSD，转换 NO，再逐项核对持有人各个结果代币的余额。

## 运行方法

安装 Foundry 和 Solidity 0.8.30 后，从仓库根目录运行以下命令，复现已发表的测量。

```bash
cd lessons/13-negrisk-convert-on-fork
mkdir -p data
python3 pick_event.py --event-id 770450 --block 98218571 --data-dir data/pinned \
  --output data/candidates.json > data/pinned-online.txt
python3 check_state.py > data/state-online.json
python3 fork_run.py > data/fork-online.json
python3 figures.py --offline --candidate data/candidates.json \
  --fork-result data/fork-online.json --output data/yes-basket-online.svg
```

筛选脚本按 ID 向 Gamma 查询事件，并从 PublicNode 读取 Polygon 区块头。`check_state.py` 把区块哈希传给 RPC，通过 Multicall3 一次读出各项合约状态（PF-22）。`fork_run.py` 使用 Tenderly 的公开 Polygon RPC。Forge 关闭自身的存储缓存，通过本机回环地址上的只读服务读取固定区块的状态。两次转换都在 Forge 测试进程内执行，有调用跟踪和 gas 日志。测试没有发送交易，因此没有交易哈希或收据。

要按当前成交量排名筛选，运行 `python3 pick_event.py --data-dir data/discovery`。两种筛选方式都要求 Gamma 的 `negRiskAugmented` 明确为 `false`。再次运行命令时会复用已保存的回复。给筛选脚本加上 `--refresh` 可以重新采样。要保留某次采样供日后回放，请为新样本另选数据目录。筛选脚本和链上状态检查都接受 `--rpc-url`。运行 `python3 fork_run.py --help` 可查看可用的公开归档节点。此前在区块 98215913 上测试时，PublicNode 读取历史账户状态返回了 HTTP 403。

## 验证过程

1. 按 24 小时成交量降序，从 Gamma 读取一页共 50 个开放事件（PF-14、PF-18）。取第一个非增补型的 CTF 负风险事件，要求有三至八个编号连续的问题，且每个问题都接受下单。如果某个问题的代币 ID 无法解码为恰有两个元素的数组，就跳过该事件，继续检查下一个。保存事件 ID、市场 ID、各个问题、代币 ID，以及已最终确认的 Polygon 区块。两个数据源的时间戳各自独立。
2. 在保存的区块上创建本地 fork，核对区块哈希。将 Gamma 的问题数和每个问题的条件 ID、YES 代币 ID、NO 代币 ID 与 Neg Risk Adapter 逐项核对（PF-39）。检查所有条件都尚未结算。读取该事件的转换手续费，单位为基点（PF-40）。
3. 在本地 fork 上以一名 USDC.e 持有人的身份给测试账户转入资金，再通过抵押品入口合约把 USDC.e 包装成 pUSD。通过 CTF 抵押品适配器，为第一个问题拆分 1 pUSD，检查 YES 和 NO 是否都已到账。转换这份 NO，再逐一检查所有 YES、所有 NO 和 pUSD 的余额。
4. 重新从同一区块开始，为两个问题各拆分 1 pUSD。在一次调用中转换两份 NO，测量持有人收回多少抵押品。CTF 事件涉及的合约地址和 pUSD 流转路径见 [PF-38](../../docs/protocol-facts.md#pf-38)。

## Polygon 区块 98218571 的观测结果

2026-11-30 10:09:01 UTC，筛选脚本找到了“Fed Decision in December?”（Gamma 事件 `770450`）。Gamma 将五个市场都标为 `v1`。固定区块的时间戳为 10:08:58 UTC。此时，CTF Neg Risk Adapter 上五个条件 ID 和十个结果代币 ID 全部与 Gamma 一致。事件结果尚未确定，各条件也都尚未结算。对这个事件调用适配器的 `getFeeBips`，返回 **0 bps**。

| 本地 fork 上的份额和 pUSD | 转换一份 NO | 转换两份 NO |
|---|---:|---:|
| 拆分的 pUSD | 1 | 2 |
| 拆分后保留的 YES 份额 | 第一个结果 1 份 | 前两个结果各 1 份 |
| 转换所得的 YES 份额 | 其余 4 个结果各 1 份 | 其余 3 个结果各 1 份 |
| 所有结果的 NO 最终总余额 | 0 | 0 |
| 转换退回的 pUSD | 0 | 1 |

前两个结果分别是降息至少 50 个基点和恰好降息 25 个基点。其余三个结果分别是利率不变、加息 25 个基点和加息至少 50 个基点。两次运行中，每个结果的 YES 最终余额都恰好是 1,000,000 个最小单位。

![在 Polygon 区块 98218571 的本地 fork 上，两次运行最终都拿到了五个结果各一份 YES。转换一份 NO 退回 0 pUSD，转换两份 NO 退回 1 pUSD。](figures/yes-basket.svg)

| 区块 98218571 的 gas 用量 | 转换一份 NO | 转换两份 NO |
|---|---:|---:|
| 拆分调用 | 412,597 | 727,390 |
| 转换调用 | 879,095 | 809,648 |
| **拆分与转换合计** | **1,291,692** | **1,537,038** |

两列分别独立运行，起始资金都是 2 pUSD。只拆分一次时，有 1 pUSD 没花。对每次适配器调用，测试都用调用前的 `gasleft()` 减去调用后的读数。同一列里的调用共享已经访问过的账户和存储槽，后续访问按热访问计费。转入资金、授权和检查余额都在测量区间之外。表中数值不含交易的固有 gas，也尚未扣除存储退款。

## 如何解读

拆分得到第一个结果的 YES 和对应的 NO。转换这份 NO，就能补齐其余四个结果的 YES，份额没有损失。第 8 课为这种篮子估过价，[公开结果](../08-outcome-sum/README.zh.md)中没有列出事件 `770450`。要卖出这五份 YES，每份都要有买家，还要支付适用的交易手续费（PF-16）。

转换两份 NO 的情形解释了为什么会退回抵押品。如果前两个结果之一成真，对应这两个结果的 NO 中有一份兑付。如果其余三个结果之一成真，两份 NO 都兑付。现在拿到 1 pUSD，再持有其余三个结果各一份 YES，无论哪个结果成真，兑付总额都与原来的两份 NO 相同。因此，从两次拆分开始，最后拿到的仍是同样的五份 YES，还收回了第二个 pUSD。

## 本课的局限

本地 fork 只覆盖一个区块上的一个开放事件。没有测试 Protocol V2、转换手续费大于零的情况、增补型事件中后来加入的结果，或已有问题结算的事件。测试没有下单，也没有测量卖出这篮子 YES 的收入。

2026-12-01 UTC，我们从空的课程缓存开始重跑。按 ID 查询 Gamma，得到事件 `770450`。按适配器中的顺序排列，五个问题与原文相符，版本均为 `v1`。PublicNode 返回的区块号为 98218571，时间戳为 2026-11-30 10:08:58 UTC，区块哈希为 `0xff0784834459ddd87bbf6866ad05895d3effa779786e4218124d75c73381282e`。固定到该哈希后，向 Tenderly 发起一次调用，核对了五个条件 ID 和十个代币 ID。五个条件的兑付分母都为零，事件结果尚未确定，转换手续费为 0 bps。本地 fork 使用同一个状态提供方。两次测试的调用跟踪复现了原文的每项余额和六个 gas 数值。根据这些余额和五个问题的标签重绘的 SVG 与原图逐字节相同。

原课程数据目录不存在。课程目录外还留有 2026-11-30 的 Foundry 缓存。重跑结束后，我们将旧缓存中已解码的状态与新回复逐项核对。区块哈希、13 个账户各自的代码、nonce 和余额，以及全部 79 个存储槽的值均相同。2026-11-30 10:09:01 UTC 的原始 Gamma 页面和请求记录均未留存。按 ID 查询可以找回标识符，无法还原当时的排名、各市场是否接受下单，或原始回复中 `negRiskAugmented` 的取值。当时的 RPC 批量回复 ID 和重试响应头也无从核实。

## 离线检查

证据文件就位后，从仓库根目录运行以下命令。脚本在 `data/replayed/` 下重建两份筛选结果、链上状态报告、fork 报告和 SVG，再与联网运行保存的文件逐字节比较。

```bash
sh lessons/13-negrisk-convert-on-fork/data/replay.sh
```

也可以在本课目录用 Python 3 分别运行以下命令。脚本读取保存的 HTTP 回复正文和 Forge 的原始 JSON，包括两项测试的日志和调用跟踪。无需联网或启动节点，即可核对读取的状态、拆分和转换调用，以及各个结果的余额。

```bash
mkdir -p data/replayed
python3 pick_event.py --offline --event-id 770450 --block 98218571 --data-dir data/pinned \
  --output data/replayed/candidates.json
python3 check_state.py --offline --candidate data/replayed/candidates.json
python3 fork_run.py --offline --candidate data/replayed/candidates.json > data/replayed/fork.json
python3 figures.py --offline --candidate data/replayed/candidates.json \
  --fork-result data/replayed/fork.json --output data/replayed/yes-basket.svg
python3 pick_event.py --offline --data-dir data/discovery --output data/replayed/discovery.json
```

**单独采样于 2026-12-01 UTC。** 我们按原参数读取了一页 50 个开放事件，按 24 小时成交量降序排列。10:39:17 UTC，事件 `770450` 排在页首，满足筛选条件。五个市场都是 `v1`，Gamma 明确将事件标为非增补型。PublicNode 当时返回的已最终确认区块为 98277380（10:39:14 UTC）。原始页面和区块头保存在 `data/discovery/requests/`。

这次单独采样和历史核查合计发出 99 次公开 HTTP 请求，均在第一次尝试时成功。Gamma 和 PublicNode 各收到 2 次，Tenderly 收到 95 次，其中 94 次用于本地 fork。每个 `request.json` 都记录提供方、请求内容、UTC 时间、尝试次数、HTTP 状态、正文编码、`Retry-After` 和正文校验值。同目录的 `.body` 文件保存收到的原始字节。`data/fork/forge.json.gz` 保存测试输出，`data/fork/manifest.json` 列出测试所用的读取记录。离线回放的输出与联网运行保存的文件逐字节相同。

安装 Solidity 0.8.30 后，在本课目录下运行以下命令。舍入测试核对 fork 测试用来判断余额的计算方法。按 1 bp 对 19,999 个最小单位收费，手续费向下取整为 1 个单位，持有人剩下 19,998 个单位。如果手续费四舍五入，就只剩 19,997 个单位。

```bash
python3 -m unittest discover
~/.foundry/bin/forge fmt --check
~/.foundry/bin/forge build --offline
~/.foundry/bin/forge test --offline --match-contract FeeRoundingTest -vv
```

在本课目录下运行 `python3 figures.py` 重新生成图表。
