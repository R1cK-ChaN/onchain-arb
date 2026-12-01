import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import detect
import evidence
import historical as h
import pools


def address(n):
    return f"0x{n:040x}"


def digest(n):
    return f"0x{n:064x}"


# The archive fixture recognizes two V2 swaps in one receipt.
def candidate_pools(receipt):
    return {log["address"] for log in receipt["logs"]}


def receipt_cycle(receipt, pairs):
    legs = []
    for log in receipt["logs"]:
        tokens = pairs[log["address"]]
        legs.append(pools.decode_swap(log, pools.Pool(pools.UNISWAP_V2, *tokens)))
    return detect.simple_cycle(legs)


def classify_block(receipts, pairs):
    results = []
    for receipt in receipts:
        reason, cycle = receipt_cycle(receipt, pairs)
        results.append((reason, cycle if reason == "arbitrage" else None))
    return results


class RecordedRowTest(unittest.TestCase):
    def setUp(self):
        self.tx = digest(15)
        other = address(1)
        self.pool1, self.pool2 = address(2), address(3)
        self.sender, self.target = address(4), address(5)
        self.parent = {"number": "0xc7", "hash": digest(9), "parentHash": digest(8),
                       "timestamp": "0x330", "transactions": []}
        self.block = {"number": "0xc8", "hash": digest(10), "parentHash": digest(9),
                      "timestamp": "0x33c", "transactions": [self.tx], "gasUsed": "0x5", "logsBloom": "0x1"}
        self.receipt = {
            "blockHash": digest(10), "blockNumber": "0xc8", "transactionHash": self.tx,
            "transactionIndex": "0x0", "from": self.sender, "to": self.target, "status": "0x1",
            "type": "0x2", "logsBloom": "0x1", "gasUsed": "0x5", "cumulativeGasUsed": "0x5", "effectiveGasPrice": "0x2", "logs": [],
        }
        identity = {k: self.receipt[k] for k in ("blockHash", "blockNumber", "transactionHash",
                                                 "transactionIndex")}
        for i, (pool, amounts) in enumerate(((self.pool1, (100, 0, 0, 200)),
                                              (self.pool2, (0, 200, 110, 0)))):
            self.receipt["logs"].append(dict(
                identity, address=pool, data="0x" + "".join(map(pools.word, amounts)),
                topics=[pools.V2_SWAP, digest(1), digest(2)], logIndex=hex(i),
            ))
        tokens = [h.WETH, other, h.WETH, other]
        words = [32, 4] + [128 + i * 128 for i in range(4)]
        for token in tokens:
            words.extend([1, 64, 32, int(token, 16)])
        self.multicall = "0x" + "".join(map(pools.word, words))
        archive_row = (f"| 200 | 1/1 | [tx](https://etherscan.io/tx/{self.tx}) | 2 | "
                       f"0.000000000000000010 WETH | 10 | [a](https://etherscan.io/address/{self.sender}) "
                       f"| [a](https://etherscan.io/address/{self.target}) |")
        self.files = {"transactions.md": archive_row.encode(),
                      "README.md": b"No amount-matched loop broke even or lost.",
                      "detect.py": b"from test_historical import candidate_pools, receipt_cycle, classify_block"}

    def reply(self, request):
        payload = json.loads(request.data)
        replies = []
        for msg in payload if isinstance(payload, list) else [payload]:
            method, params = msg["method"], msg["params"]
            if method == "eth_chainId":
                value = "0x1"
            elif method == "eth_getBlockByNumber":
                value = {self.parent["number"]: self.parent, self.block["number"]: self.block}[params[0]]
            elif method == "eth_getBlockReceipts":
                self.assertEqual(params, [self.block["number"]])
                value = [self.receipt]
            elif method == "eth_getTransactionReceipt":
                self.assertEqual(params, [self.tx])
                value = self.receipt
            elif method == "eth_call":
                self.assertEqual(params[1], {"blockHash": self.block["hash"], "requireCanonical": True})
                self.assertEqual(params[0]["to"], pools.MULTICALL3)
                value = self.multicall
            else:
                self.fail(f"unexpected RPC request: {method}")
            replies.append({"jsonrpc": "2.0", "id": msg["id"], "result": value})
        response = io.BytesIO(json.dumps(replies if isinstance(payload, list) else replies[0]).encode())
        response.status = 200
        response.headers = {}
        return response

    def test_exact_archived_row_rebuilt_from_raw_replies(self):
        file_hashes = {name: hashlib.sha256(data).hexdigest() for name, data in self.files.items()}
        with TemporaryDirectory() as tmp, patch.multiple(
            h, ARCHIVE_FILES=file_hashes, FIRST=200, LAST=200, FIRST_HASH=digest(10), LAST_HASH=digest(10),
        ):
            data = Path(tmp)
            with patch.object(h.subprocess, "check_output", side_effect=lambda cmd, **kw: self.files[cmd[-1].split("/")[-1]]), patch.object(
                evidence, "open_request", side_effect=self.reply
            ), patch.object(evidence.time, "sleep"):
                observed = h.run(data, h.RECEIPT_URL, h.STATE_URL, False)
                full = h.run(data, h.RECEIPT_URL, h.STATE_URL, False, True)
            self.assertEqual(full["receipts_by_result"], {"arbitrage": 1})
            self.assertEqual(full["losing_openings"], 0)
            self.assertEqual(full["transactions"], observed["transactions"])
            self.assertEqual(observed["archive_comparison"], [])
            self.assertEqual(observed["transactions"][0]["gross_raw"], 10)
            self.assertEqual(observed["arbitrages_per_minute"], "5")
            with patch.object(h.subprocess, "check_output", side_effect=AssertionError("git")), patch.object(
                evidence, "open_request", side_effect=AssertionError("network")
            ):
                self.assertEqual(h.run(data, h.RECEIPT_URL, h.STATE_URL, True), observed)
                self.assertEqual(h.run(data, h.RECEIPT_URL, h.STATE_URL, True, True), full)
                row_path = data / "archived" / h.REVISION[:7] / "transactions.md.source"
                row_path.write_bytes(row_path.read_bytes().replace(b"1/1", b"1/2"))
                with self.assertRaisesRegex(ValueError, "archived file differs"):
                    h.run(data, h.RECEIPT_URL, h.STATE_URL, True)

    def test_rows_report_published_value_and_new_value(self):
        rows = h.archived_rows(self.files["transactions.md"].decode())
        changed = dict(rows[0], total_fee_wei=8)
        extra = dict(rows[0], hash=digest(16))
        differences = h.compare_all(rows, [changed, extra])
        self.assertEqual(differences, [{"hash": self.tx, "field": "total_fee_wei",
                                       "published": 10, "rechecked": 8},
                                      {"hash": digest(16), "field": "matched",
                                       "published": False, "rechecked": True}])

    def test_full_window_counts_a_losing_opening(self):
        self.receipt["logs"][1]["data"] = "0x" + "".join(map(pools.word, (0, 200, 90, 0)))
        detector = SimpleNamespace(candidate_pools=candidate_pools, receipt_cycle=receipt_cycle,
                                   classify_block=classify_block)
        receipts, state = Mock(), Mock()
        receipts.batch.side_effect = [[self.receipt], [[self.receipt]]]
        state.batch.return_value = [self.multicall]
        with patch.multiple(h, FIRST=200, LAST=200):
            transactions, details = h.full_census({200: self.block}, receipts, state, detector)
        self.assertEqual(transactions, [])
        self.assertEqual(details, {"receipts": 1, "receipts_by_result": {"no_gain": 1},
                                   "losing_openings": 1})

    def test_header_and_log_identities(self):
        self.block["transactions"] = [digest(17)]
        with self.assertRaisesRegex(ValueError, "receipt does not match"):
            h.check_receipt(self.tx, self.receipt, self.block)
        self.block["transactions"] = [self.tx]
        self.receipt["logs"][0]["blockHash"] = digest(11)
        with self.assertRaisesRegex(ValueError, "wrong log identity"):
            h.check_receipt(self.tx, self.receipt, self.block)


if __name__ == "__main__":
    unittest.main()
