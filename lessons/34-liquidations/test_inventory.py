import copy
import gzip
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import measure
from flows import WITHDRAWAL
from rpc import ReadError, Rpc
from state import WETH
from test_flows import log as flow_log
from test_state import DEBT, LIQUIDATOR, USER, make_log


class Window:
    def __init__(self, number, slots, last_gas=21_000):
        self.number = number
        hashes = [f"0x{index + 1:064x}" for index in range(max(slots) + 1)]
        self.block = {"number": hex(number), "hash": f"0x{number:064x}", "transactions": hashes,
                      "baseFeePerGas": "0x7", "miner": WETH}
        self.receipts = []
        self.scan = []
        gas = 0
        for index, tx_hash in enumerate(hashes):
            identity = dict(blockHash=self.block["hash"], blockNumber=hex(number),
                            transactionHash=tx_hash, transactionIndex=hex(index))
            logs = []
            if index in slots:
                logs.append({**make_log(), **identity, "logIndex": hex(len(self.scan))})
                self.scan.extend(copy.deepcopy(logs))
            used = last_gas if index == len(hashes) - 1 else 21_000
            gas += used
            self.receipts.append({**identity, "from": USER, "to": DEBT, "status": "0x1",
                                  "gasUsed": hex(used), "cumulativeGasUsed": hex(gas),
                                  "effectiveGasPrice": "0x7", "logs": logs,
                                  "logsBloom": f"0x{int(bool(logs)):0512x}"})
        self.block["gasUsed"] = hex(gas)
        self.primary = copy.deepcopy(self.receipts)
        self.batch = self.receipts[::-1]
        self.individual = []

    def client(self, name):
        def rpc(method, params, *, fresh=False, decode=lambda value: value):
            if method == "eth_chainId":
                result = "0x1"
            elif method == "eth_getBlockByNumber":
                result = self.block
            elif method == "eth_getLogs":
                result = self.scan
            elif method == "eth_getBlockReceipts":
                if isinstance(self.batch, ReadError):
                    raise self.batch
                result = self.batch
            elif method == "eth_getTransactionReceipt":
                self.individual.append((name, params[0]))
                rows = self.primary if name == "primary" else self.receipts
                result = rows[self.block["transactions"].index(params[0])]
            elif method == "trace_transaction":
                result = [{"type": "call", "traceAddress": [], "subtraces": 0,
                           "action": {"from": USER, "to": DEBT, "callType": "call", "value": "0x0"}}]
            elif method == "trace_replayTransaction":
                result = {"stateDiff": {USER: {"nonce": {"+": "0x1"}}}}
            else:
                raise AssertionError(method)
            return decode(result)

        rpc.url = name
        return rpc

    def run(self, primary=None, secondary=None):
        market = {"base_currency": measure.USD, "base_unit": 10**8, "assets": {
            WETH: {"decimals": 18, "price": 10**18, "symbol": "WETH"},
            DEBT: {"decimals": 6, "price": 10**8, "symbol": "USDC"},
        }}
        with (patch.object(measure, "FIRST", self.number), patch.object(measure, "LAST", self.number),
              patch.object(measure, "ANCHORS", {self.number: self.block["hash"]}),
              patch.object(measure, "health_history", return_value={(self.number, USER): {"status": "within_block"}}),
              patch.object(measure, "read_market", return_value=market)):
            return measure.measure(primary or self.client("primary"), secondary or self.client("secondary"))


class InventoryTest(unittest.TestCase):
    def test_missing_final_withdrawal(self):
        window = Window(20_460_019, [25])
        receipt = window.receipts[25]
        withdrawal = {**receipt["logs"][0], **flow_log(WETH, WITHDRAWAL, [LIQUIDATOR], 3_039_256_658),
                      "logIndex": "0x1"}
        receipt["logs"].append(withdrawal)
        window.primary[25] = copy.deepcopy(receipt)
        self.assertTrue(window.run()["transactions"][0]["balance_checked"])
        window.primary[25]["logs"].pop()
        with self.assertRaisesRegex(ValueError, "log"):
            window.run()

    def test_both_scans_omit_transaction(self):
        window = Window(20_460_155, [1, 2, 3, 4, 5])
        self.assertEqual(window.run()["summary"]["transactions"], 5)
        window.scan.pop(0)
        with self.assertRaisesRegex(ValueError, "scan"):
            window.run()

    def test_cached_receipts_are_compared_on_replay(self):
        window = Window(20_460_019, [25])
        receipt = window.receipts[25]
        receipt["logs"].append({**receipt["logs"][0], **flow_log(WETH, WITHDRAWAL, [LIQUIDATOR], 11),
                                "logIndex": "0x1"})
        window.primary[25] = copy.deepcopy(receipt)
        urls = ("https://primary.invalid", "https://secondary.invalid")
        sources = {url: window.client(name) for url, name in zip(urls, ("primary", "secondary"))}

        def transport(request, **kwargs):
            message = json.loads(request.data)
            result = sources[request.full_url](message["method"], message["params"])
            return io.BytesIO(json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": result}).encode())

        with tempfile.TemporaryDirectory() as tmp, patch("rpc.time.sleep"):
            def clients(offline):
                return [Rpc(url, directory=Path(tmp), offline=offline) for url in urls]

            with patch("rpc.urllib.request.urlopen", side_effect=transport):
                expected = window.run(*clients(False))
            primary, secondary = clients(True)
            with patch("rpc.urllib.request.urlopen", side_effect=AssertionError("offline transport")):
                self.assertEqual(window.run(primary, secondary), expected)
                path, = primary.directory.glob("eth_getTransactionReceipt-*.json.gz")
                with gzip.open(path, "rt") as stream:
                    cached = json.load(stream)
                cached["logs"].pop()
                with gzip.open(path, "wt") as stream:
                    json.dump(cached, stream)
                with self.assertRaisesRegex(ValueError, "logs disagree"):
                    window.run(primary, secondary)
                self.assertEqual(primary.requests + secondary.requests, 0)

    def test_fill_missing_receipts_by_hash(self):
        for batch in ([], ReadError("method unavailable")):
            with self.subTest(batch=batch):
                window = Window(20_460_155, [1, 2])
                if isinstance(batch, list):
                    batch = [window.receipts[2], window.receipts[0]]
                window.batch = batch
                self.assertEqual(window.run()["summary"]["transactions"], 2)
                required = [1] if isinstance(batch, list) else [0, 1, 2]
                self.assertCountEqual([tx for source, tx in window.individual if source == "secondary"],
                                      [window.block["transactions"][index] for index in required])

    def test_removed_independent_log(self):
        window = Window(20_460_019, [25])
        window.receipts[25]["logs"][0]["removed"] = True
        with self.assertRaisesRegex(ValueError, "removed"):
            window.run()

    def test_receipt_gas_and_block_total(self):
        for field in ("primary gas", "cumulative gas", "block total"):
            window = Window(20_460_189, [61], last_gas=765_217)
            if field == "block total":
                window.block["gasUsed"] = hex(int(window.block["gasUsed"], 16) + 1)
            else:
                window.primary[61]["gasUsed"] = hex(765_218)
                if field == "cumulative gas":
                    window.receipts[61]["gasUsed"] = hex(765_218)
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "gas"):
                window.run()
