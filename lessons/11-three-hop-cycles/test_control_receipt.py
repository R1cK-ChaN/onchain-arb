import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import control_receipt as control
from cycles import GET_PAIR, GET_RESERVES, word


def dummy_hash(number):
    return f"0x{number:064x}"


class LocalResponses:
    """A tiny fork transcript with invented pool addresses and balances."""

    def __init__(self):
        self.height = control.BLOCK
        self.pair = 0
        self.receipts = []
        self.headers = []
        self.trader = "0x" + "11" * 20
        self.seller = "0x" + "22" * 20

    def rpc(self, method, params):
        if method == "eth_chainId":
            return hex(31337)
        if method == "eth_blockNumber":
            return hex(self.height)
        if method == "eth_accounts":
            return [self.trader, self.seller]
        if method == "eth_getBlockByNumber":
            if params == [hex(control.BLOCK), False]:
                return {"number": hex(control.BLOCK), "hash": control.BLOCK_HASH,
                        "timestamp": "0x1", "baseFeePerGas": "0x7"}
            height = int(params[0], 16)
            return self.headers[height - control.BLOCK - 1]
        if method in ("evm_setNextBlockTimestamp", "anvil_setNextBlockBaseFeePerGas"):
            return None
        if method == "eth_sendTransaction":
            self.height += 1
            index = self.height - control.BLOCK
            tx_hash = dummy_hash(index)
            block_hash = dummy_hash(100 + index)
            self.receipts.append({"transactionHash": tx_hash, "status": "0x1",
                                  "blockNumber": hex(self.height), "blockHash": block_hash,
                                  "contractAddress": "0x" + "33" * 20 if index == 1 else None,
                                  "gasUsed": hex(210_603), "logs": [{"data": "0xaabb"}]})
            self.headers.append({"hash": block_hash, "number": hex(self.height),
                                 "parentHash": self.headers[-1]["hash"] if self.headers else control.BLOCK_HASH,
                                 "timestamp": hex(1 + 12 * index), "baseFeePerGas": "0x7",
                                 "transactions": [tx_hash], "gasUsed": hex(210_603)})
            return tx_hash
        if method == "eth_getTransactionReceipt":
            return self.receipts[int(params[0], 16) - 1]
        if method == "eth_call":
            data = params[0]["data"]
            if data.startswith(GET_PAIR):
                self.pair += 1
                return "0x" + word(self.pair)
            if data == GET_RESERVES:
                return "0x" + word(1000) + word(2000) + word(1)
            if data == "0x70a08231" + word(self.trader):
                gain = 39_354_433_997_748_821 if len(self.receipts) == 7 else 0
                return hex(2 * control.WAD + gain)
        raise AssertionError(f"unexpected {method} {params}")


class ControlReceiptTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "evidence.json"
        self.local = LocalResponses()

    def test_save_and_replay_complete_control_without_node_or_network(self):
        report = control.record(self.local.rpc, "0x6000", self.path)
        entries = json.loads(self.path.read_text())
        results = lambda method: [entry["result"] for entry in entries if entry["method"] == method]
        self.assertEqual(results("eth_sendTransaction"), [dummy_hash(n) for n in range(1, 8)])
        self.assertEqual(results("eth_getTransactionReceipt"), self.local.receipts)
        fork, *headers = results("eth_getBlockByNumber")
        self.assertEqual((fork["number"], fork["hash"]), (hex(control.BLOCK), control.BLOCK_HASH))
        self.assertEqual(headers, self.local.headers)
        self.assertEqual(report["gain"], 39_354_433_997_748_821)
        self.assertEqual(report["bytes"], 228)
        self.assertEqual(report["gas"], 210_603)
        online = io.StringIO()
        with patch.object(control, "run_fork", return_value=report), contextlib.redirect_stdout(online):
            control.main([])
        offline = io.StringIO()
        with (patch.object(control, "EVIDENCE", self.path), contextlib.redirect_stdout(offline),
              patch.object(control, "run_fork", side_effect=AssertionError("must not start a node")),
              patch.object(control, "HTTPConnection", side_effect=AssertionError("must not connect"))):
            self.assertEqual(control.replay(self.path), report)
            control.main(["--offline"])
        self.assertEqual(online.getvalue(), offline.getvalue())

    def test_live_capture_stops_at_wrong_receipt(self):
        def wrong_receipt(method, params):
            value = self.local.rpc(method, params)
            if method == "eth_getTransactionReceipt":
                return {**value, "transactionHash": dummy_hash(99)}
            return value

        with self.assertRaisesRegex(ValueError, "receipt hash"):
            control.record(wrong_receipt, "0x6000", self.path)
        self.assertFalse(self.path.exists())
        partial = json.loads(self.path.with_suffix(".partial.json").read_text())
        self.assertEqual(partial[-2]["result"], dummy_hash(1))
        self.assertEqual(partial[-1]["result"]["transactionHash"], dummy_hash(99))

    def test_replay_rejects_changed_receipt_origin_header_or_balance_block(self):
        control.record(self.local.rpc, "0x6000", self.path)
        raw = self.path.read_text()
        for method, occurrence, field, value in (
            ("eth_getBlockByNumber", 0, "hash", dummy_hash(99)),
            ("eth_getBlockByNumber", 0, "number", hex(control.BLOCK - 1)),
            ("eth_getBlockByNumber", 7, "parentHash", dummy_hash(99)),
            ("eth_getBlockByNumber", 7, "transactions", [dummy_hash(99)]),
            ("eth_getBlockByNumber", 7, "gasUsed", hex(210_604)),
            ("eth_getTransactionReceipt", 3, "status", "0x0"),
            ("eth_getTransactionReceipt", 6, "transactionHash", dummy_hash(99)),
            ("eth_getTransactionReceipt", 6, "blockNumber", hex(control.BLOCK + 8)),
            ("eth_getTransactionReceipt", 6, "blockHash", dummy_hash(99)),
            ("eth_call", -1, "balance block tag", "latest"),
        ):
            with self.subTest(method=method, field=field):
                entries = json.loads(raw)
                changed = [e for e in entries if e["method"] == method][occurrence]
                if field == "balance block tag":
                    changed["params"][-1] = value
                else:
                    changed["result"][field] = value
                self.path.write_text(json.dumps(entries))
                with self.assertRaises(ValueError):
                    control.replay(self.path)

    def test_send_to_non_loopback_address_is_rejected_before_connecting(self):
        with patch.object(control, "HTTPConnection", side_effect=AssertionError("must not connect")):
            for url in ("http://192.0.2.1:8545", "http://example.org", "https://127.0.0.1"):
                with self.subTest(url=url), self.assertRaises(ValueError):
                    control.local_rpc(url, "eth_sendTransaction", [{}])


if __name__ == "__main__":
    unittest.main()
