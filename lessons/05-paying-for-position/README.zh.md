> 本页译自 [README.md](README.md)，以英文版为准。

# 第 5 课：为区块中的交易位置付费

在 Ethereum 区块 26527910..26527999 中，每个区块的前三笔交易合计有 33.7% 没付优先费，后续位置的这一比例为 3.1%。按交易回执计算，这 90 个区块的费用接收方共收到 1.0797 ETH 优先费。从余额变动中扣除优先费和提款，再加回接收方自己支付的交易费用和转出的 ETH，还有 2.3984 ETH 净流入。

## 运行方法

在仓库根目录运行以下命令，即可复算本文的观测窗口。

```bash
RPC_URL=https://rpc.mevblocker.io python3 lessons/05-paying-for-position/payments.py --blocks 90 --to-block 26527999
```

脚本把区块、整块交易回执和余额存入本课的 `data/blocks-26527910-26527999.json.gz`。Git 会忽略这个缓存文件。首次运行需要使用仍能提供这些历史状态的免费端点。缓存就绪后，同一条命令可离线运行。

2026-11-30 采样时，`ethereum-rpc.publicnode.com` 提供了区块和回执。它返回的 `finalized` 区块高度已超过窗口末尾。查询区块 26527910 的期初余额时，PublicNode 返回了 HTTP 403。这个窗口的期初和期末余额都取自 `rpc.mevblocker.io`，查询使用 PublicNode 提供的区块哈希。

## 脚本做什么

对每个区块，分别读取费用接收方在父区块结束时和本区块结束时的余额。同一个区块哈希下的余额用 Multicall3 批量读取（PF-22）。脚本对每个区块调用一次 `eth_getBlockReceipts`，用整块回执计算优先费（PF-6）。区块里列出了发往接收方的提款（PF-10）。式中各项都用整数 wei 计算。如果回执中的 gas 用量之和与区块头的 `gasUsed` 不符，或有一笔交易的有效 gas 价格低于本区块的基础费，脚本就会报错。

```
residual = closing balance - opening balance - priority fees - withdrawals
           + fees paid by the recipient + value sent by the recipient
```

从期末与期初的余额差中扣除优先费和提款，再加回接收方自己支付的费用和转出的金额，得到调整后的余额余数。接收方签发交易所付的费用包括执行费和 blob 费，执行回滚也要支付（PF-6）。转出金额只计成功交易在顶层发往其他地址的 ETH（PF-123），包括创建合约时转给新合约的 ETH。脚本还统计所有交易销毁的执行基础费和 blob 基础费。

余数表示上述各项之外的 ETH 净流量。例如，合约收到 5 ETH，又通过内部调用转出 3 ETH。假设没有其他收支，余数就是 2 ETH，记入顶层转出的金额是 0 ETH。别人给费用接收方的一笔普通转账也会计入余数。余数为零，可能是没有其他收支，也可能是收支相抵。

在每个区块内，脚本把前三笔交易和其余交易分开，分别统计优先费为零的笔数。它还逐对比较相邻交易每单位 gas 支付的优先费。协议来源见[协议事实表](../../docs/protocol-facts.md)。

## 区块 26527910..26527999 的观测结果

这 90 个连续且已最终确定的区块共有 27,784 笔交易。首尾区块的时间分别为 2026-11-30 11:51:59 和 12:09:47 UTC。以 ETH 表示的金额四舍五入到小数点后四位，百分比按原始 wei 金额或笔数计算。

| 90 个区块的合计 | ETH |
|---|---:|
| 销毁的执行基础费和 blob 基础费 | 0.6302 |
| 优先费 | 1.0797 |
| 调整后的余额余数 | 2.3984 |
| 优先费与余数之和 | 3.4781 |
| 费用接收方在自己签发的交易中转到其他地址的金额 | 1.7856 |

- 229 笔 blob 交易共销毁 1,168,649,047,506,944 wei 的 blob 费。这些交易的签发地址均与所在区块的费用接收地址不同。因此，这些 blob 费计入了销毁总额，费用接收方自己支付的费用中没有这部分。
- 83 个区块的余数为正，7 个为零，0 个为负。整个窗口的余数占优先费与余数之和的 69.0%。
- 这 90 个区块中，有 83 个出现了费用接收方向其他地址转出 ETH 的交易。转出金额占优先费与余数之和的 51.3%。收到转账最多的地址是 `0xfeeeeee44046c3f61a8cc081e0918ef0de0a7ffc`，共收到 1.6004 ETH，占转出总额 1.7856 ETH 的 89.6%。
- 出现次数最多的费用接收地址是 `0x4838b106fce9647bdf1e7877bf73ce8b0bad5f97`，在 90 个区块中占 54 个。它首次出现在区块 26527910，该区块的 `extraData` 字段里自行填写的文本是 `Titan (titanbuilder.xyz)`。

| 交易在这 90 个区块中的位置 | 优先费为零的笔数 | 交易总笔数 | 占比 |
|---|---:|---:|---:|
| 各区块的前三笔 | 91 | 270 | 33.7% |
| 各区块的后续位置 | 842 | 27,514 | 3.1% |

排在前三位且优先费为零的 91 笔交易来自 17 个发送地址。笔数最多的三个地址分别发了 25、24 和 21 笔。27,694 对相邻交易中，有 22,206 对（80.2%）是前一笔每单位 gas 支付的优先费大于或等于后一笔。

![在区块 26527910–26527999，调整后的余额余数占优先费与余数之和的 69.0%。前三个位置上有 33.7% 的交易没付优先费，后续位置为 3.1%。](figures/payments-and-position.svg)

## 如何解读结果

在区块 26527910..26527999，从费用接收方的余额变动中扣除优先费，还剩 0.6115 ETH。这个差额已经反映了接收方的支出。加回接收方自己支付的费用和转出的金额，调整后的余额余数为 2.3984 ETH。下表按 wei 列出每一项。

| 90 个区块的合计 | wei |
|---|---:|
| 期末余额减期初余额 | 1,691,281,075,394,597,161 |
| 扣除优先费 | −1,079,743,694,734,015,683 |
| 扣除发往接收方的提款 | 0 |
| 加回接收方自己支付的费用 | 1,197,481,050,077,939 |
| 加回接收方转到其他地址的金额 | 1,785,625,027,757,059,582 |
| 调整后的余额余数 | 2,398,359,889,467,718,999 |

在这 90 个区块里，不付优先费的交易在前三个位置更常见。逐对看相邻交易，多数是前一笔每单位 gas 支付的优先费高于或等于后一笔。如果按每单位 gas 的优先费从高到低排序，凡是后一笔付得更高的，两笔交易的先后顺序就会颠倒。

直接向 `block.coinbase` 转账，是 Flashbots 交易包争取上链时可以采用的一种付款方式（PF-12）。如果某笔交易发生了交易包规则不允许的回滚，导致整包未被纳入，这个交易包就没有链上 gas 支出。交易包也可以指定允许回滚的交易。该交易一旦被纳入，即使回滚也要为实际用掉的 gas 付费（PF-6、PF-12）。

## 本课无法回答的问题

- 在区块 26527910..26527999，余额快照只能给出各接收方的净流量。要逐笔追查其中的内部转账，需要用到执行轨迹，本课没有读取这类数据。
- 区块的 `miner` 字段给出费用接收地址，`extraData` 可以包含自行填写的标签（PF-82）。仅凭地址出现次数和标签，无法确认谁构建了区块，也看不出验证者是否在本地构建了这个区块（PF-11）。本课没有查中继记录、目的地址的代码或地址归属。
- 接收方转出的 ETH 可能来自期初余额。仅凭这 90 个区块的 2.3984 ETH 余数和零优先费交易的笔数，无法确认谁买了交易位置、付了多少钱，也算不出构建者的收益。

## 离线检查

缓存就绪后，在本课目录中运行以下命令。它先输出观测报告，再列出余额计算的精确金额和正文用到的各项计数。

```bash
python3 -B - --blocks 90 --to-block 26527999 <<'PYTHON'
import gzip
import json
from datetime import datetime, timezone
from payments import DATA, account_block, eth, main, position_stats

with gzip.open(DATA / "blocks-26527910-26527999.json.gz", "rt") as saved:
    main()
    rows = json.load(saved)
blocks = [account_block(*row) for row in rows]
change = sum(after - before for _, _, before, after in rows)
tips = sum(b["priority"] for b in blocks)
sent = sum(b["passed_on"] for b in blocks)
residual = sum(b["residual"] for b in blocks)
withdrawals = own_fees = blobs = own_blobs = 0
for block, receipts, _, _ in rows:
    recipient = block["miner"].lower()
    for w in block["withdrawals"]:
        if w["address"].lower() == recipient:
            withdrawals += int(w["amount"], 16) * 10**9
    for r in receipts:
        blob_gas = int(r.get("blobGasUsed") or "0x0", 16)
        blobs += blob_gas > 0
        if r["from"].lower() == recipient:
            own_blobs += blob_gas > 0
            own_fees += int(r["gasUsed"], 16) * int(r["effectiveGasPrice"], 16)
            own_fees += blob_gas * int(r.get("blobGasPrice") or "0x0", 16)
assert change - tips - withdrawals + own_fees + sent == residual
for label, amount in zip(("balance change", "less priority fees", "less withdrawals",
                          "own fees", "outgoing value", "residual"),
                         (change, -tips, -withdrawals, own_fees, sent, residual)):
    print(f"{label}: {amount:,} wei")
print("Balance change minus tips:", eth(change - tips), "ETH")
print("Blob transactions:", blobs, "signed by the recipient:", own_blobs)
print("Distinct senders with zero tips in the first three:", len(position_stats(blocks)[-1]))
for block, *_ in (rows[0], rows[-1]):
    print(datetime.fromtimestamp(int(block["timestamp"], 16), timezone.utc).isoformat())
PYTHON
```

在仓库根目录运行以下命令，执行测试并重新生成图表。

```bash
python3 -B -m unittest discover -s lessons/05-paying-for-position
python3 -B lessons/05-paying-for-position/figures.py
```
