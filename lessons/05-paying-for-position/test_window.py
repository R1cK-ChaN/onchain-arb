"""Offline checks for the balance snapshots and the reported window."""

import gzip
import io
import json
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from figures import PRIORITY_WEI, RESIDUAL_WEI
from payments import MULTICALL3, check_receipts, eth, main, read_window


def abi_reply(*words):
    return "0x" + "".join(f"{word:064x}" for word in words)


class WindowTest(unittest.TestCase):
    def test_report_distinguishes_tips_only_difference_from_adjusted_residual(self):
        # Sums in wei from blocks 26527910..26527999.
        balance_change = 1_691_281_075_394_597_161
        withdrawals = 0
        recipient_fees = 1_197_481_050_077_939
        outgoing_value = 1_785_625_027_757_059_582
        less_tips = balance_change - PRIORITY_WEI
        adjusted = less_tips - withdrawals + recipient_fees + outgoing_value
        self.assertEqual(adjusted, RESIDUAL_WEI)

        for filename, heading in (("README.md", "Reading the result"),
                                  ("README.zh.md", "如何解读结果")):
            with self.subTest(filename=filename):
                report = Path(__file__).with_name(filename).read_text(encoding="utf-8")
                reading = report.split("## " + heading + "\n", 1)[1].split("\n## ", 1)[0]
                amounts = re.findall(r"([+-]?\d+\.\d+)\s+ETH", reading.replace("−", "-"))
                self.assertIn(eth(less_tips), amounts)
                self.assertIn(eth(adjusted), amounts)

    def test_shared_state_is_batched(self):
        miner_a, miner_b = "0x" + "11" * 20, "0x" + "22" * 20
        first = {"number": "0x1", "parentHash": "h0", "hash": "h1",
                 "miner": miner_b, "transactions": []}
        last = {"number": "0x2", "parentHash": "h1", "hash": "h2",
                "miner": miner_a, "transactions": []}

        # At h1 both recipients are read, sorted by address: A=22, B=33.
        rpc = Mock()
        rpc.call.side_effect = [
            first, last,
            abi_reply(32, 1, 32, 1, 64, 32, 11),
            abi_reply(32, 2, 64, 192, 1, 64, 32, 22, 1, 64, 32, 33),
            abi_reply(32, 1, 32, 1, 64, 32, 44),
            [], [],
        ]
        rows = list(read_window(rpc, 1, 2))
        self.assertEqual([row[2:] for row in rows], [(11, 33), (22, 44)])
        for call, state in zip(rpc.call.call_args_list[2:5], ("h0", "h1", "h2")):
            method, (request, block_id) = call.args
            self.assertEqual((method, request["to"], block_id),
                             ("eth_call", MULTICALL3, {"blockHash": state}))
        calldata = rpc.call.call_args_list[3].args[1][0]["data"]
        self.assertLess(calldata.index(miner_a[2:]), calldata.index(miner_b[2:]))

    def test_receipts_match_transaction_positions_even_when_returned_out_of_order(self):
        common = {"from": "sender", "blockHash": "block"}
        txs = [dict(common, hash=h, transactionIndex=hex(i)) for i, h in enumerate(("a", "b"))]
        receipts = [dict(common, transactionHash=h, transactionIndex=hex(i)) for i, h in enumerate(("a", "b"))]
        block = {"number": "0x1", "hash": "block", "transactions": txs}
        check_receipts(block, list(reversed(receipts)))
        for item in (txs[0], receipts[0]):
            with self.subTest(item=item), patch.dict(item, transactionIndex="0x1"):
                with self.assertRaisesRegex(ValueError, "does not match position"):
                    check_receipts(block, receipts)

    def test_main_replays_raw_replies_from_both_providers_and_checks_finality(self):
        miner = "0x" + "11" * 20
        block = {"number": "0x1", "parentHash": "h0", "hash": "h1", "miner": miner,
                 "baseFeePerGas": "0x1", "gasUsed": "0x1", "timestamp": "0x1", "extraData": "0x",
                 "transactions": [{"hash": "tx", "blockHash": "h1", "transactionIndex": "0x0",
                                   "from": "sender", "to": miner, "value": "0x0"}]}
        receipts = [{"transactionHash": "tx", "blockHash": "h1", "transactionIndex": "0x0",
                     "from": "sender", "gasUsed": "0x1", "effectiveGasPrice": "0x2", "status": "0x1"}]
        urls = {"RPC_URL": "https://blocks.invalid", "STATE_RPC_URL": "https://balances.invalid"}
        raw_replies = []
        finalized = {"number": "0x2", "hash": "h2"}

        def open_fixture(request):
            payload = json.loads(request.data)
            method, params = payload["method"], payload["params"]
            if method == "eth_call":
                self.assertEqual(request.full_url, urls["STATE_RPC_URL"])
                balance = {"h0": 7, "h1": 12}[params[1]["blockHash"]]
                result = abi_reply(32, 1, 32, 1, 64, 32, balance)
            else:
                self.assertEqual(request.full_url, urls["RPC_URL"])
                result = {
                    ("eth_getBlockByNumber", ("finalized", False)): finalized,
                    ("eth_getBlockByNumber", ("0x1", True)): block,
                    ("eth_getBlockReceipts", ("0x1",)): receipts,
                }[method, tuple(params)]
            raw = json.dumps({"jsonrpc": "2.0", "id": payload["id"], "result": result}, indent=1).encode() + b"\n"
            raw_replies.append(raw)
            response = io.BytesIO(raw)
            response.status = 200
            response.headers = {}
            return response

        def run(path, *options):
            args = ["payments.py", "--blocks", "1", "--to-block", "1", "--check-finalized",
                    "--figure", str(path), *options]
            with patch("sys.argv", args), redirect_stdout(io.StringIO()) as output:
                main()
            return output.getvalue()

        with tempfile.TemporaryDirectory() as directory, patch.dict("os.environ", urls):
            data = Path(directory)
            (data / "blocks-1-1.json.gz").write_bytes(b"unusable legacy cache")
            with patch("payments.DATA", data):
                with patch("rpc_evidence.open_request", side_effect=open_fixture) as fetch:
                    online = run(data / "online.svg")
                    self.assertEqual(fetch.call_count, 5)
                self.assertIn("balance change: 5 wei", online)
                self.assertIn("residual: 4 wei", online)
                self.assertCountEqual(raw_replies, [
                    gzip.decompress(body.read_bytes()) for body in data.rglob("*.body.gz")
                ])
                with patch("rpc_evidence.open_request", side_effect=AssertionError("unexpected network request")):
                    self.assertEqual(run(data / "offline.svg", "--offline"), online)
                    self.assertEqual((data / "offline.svg").read_bytes(), (data / "online.svg").read_bytes())

                finalized["number"] = "0x0"
                with patch("rpc_evidence.open_request", side_effect=open_fixture) as fetch:
                    with self.assertRaisesRegex(ValueError, "finalized head does not cover block 1"):
                        run(data / "online.svg")
                    self.assertEqual(fetch.call_count, 1)
                with patch("rpc_evidence.open_request", side_effect=AssertionError("unexpected network request")):
                    with self.assertRaisesRegex(ValueError, "finalized head does not cover block 1"):
                        run(data / "offline.svg", "--offline")
