"""Offline checks for pinned reads, event coverage, receipts and rate limits."""

import io
import json
import unittest
import urllib.error
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import chain


def log(index, pool="pool", topic=chain.SYNC_TOPIC):
    return {"address": pool, "topics": [topic], "data": "0x", "blockHash": "block",
            "blockNumber": "0xa", "transactionHash": "tx", "transactionIndex": "0x2",
            "logIndex": hex(index)}


def receipt(logs):
    return {"transactionHash": "tx", "transactionIndex": "0x2", "status": "0x1",
            "blockHash": "block", "blockNumber": "0xa", "from": "user", "to": "router",
            "logs": logs}


class ChainTests(unittest.TestCase):
    def test_rejects_unfinalized_or_conflicting_boundary_headers(self):
        headers = {
            "parent": {"number": 9, "hash": "a", "parentHash": "old"},
            "first": {"number": 10, "hash": "b", "parentHash": "a"},
            "last": {"number": 11, "hash": "c", "parentHash": "b"},
            "finalized": {"number": 11, "hash": "c", "parentHash": "b"},
        }
        chain.check_headers(headers, 10, 11)
        for key, replacement in (("finalized", {"number": 10}),
                                 ("finalized", {"hash": "orphan"}),
                                 ("first", {"parentHash": "wrong"}),
                                 ("last", {"number": 12})):
            changed = {**headers, key: {**headers[key], **replacement}}
            with self.subTest(changed=replacement), self.assertRaises(ValueError):
                chain.check_headers(changed, 10, 11)

    @patch("chain.rpc")
    def test_chunk_coverage_and_log_order(self, rpc):
        rpc.side_effect = [[[log(9), log(2)]], [[]]]
        logs = chain.get_logs(10, 110, {"pool"})
        self.assertEqual(logs, [log(2), log(9)])
        filters = [call.args[0][0][1][0] for call in rpc.call_args_list]
        self.assertEqual([(q["fromBlock"], q["toBlock"]) for q in filters],
                         [("0xa", "0x6d"), ("0x6e", "0x6e")])
        self.assertTrue(all(q["topics"] == [[chain.SYNC_TOPIC, chain.SWAP_TOPIC]]
                            for q in filters))

    @patch("chain.rpc")
    def test_rejects_bad_log_coverage(self, rpc):
        for rows in ([log(1), log(1)], [log(1, "another")],
                     [{**log(1), "removed": True}], [{**log(1), "blockNumber": "0xb"}]):
            rpc.return_value = [rows]
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                chain.get_logs(10, 10, {"pool"})

    def test_receipt_keeps_other_logs_and_matches_the_window(self):
        swap = log(6, topic=chain.SWAP_TOPIC)
        whole = receipt([log(5, "foreign"), swap, log(7, "foreign")])
        self.assertIs(chain.checked_receipt("tx", whole, [swap], {"pool"}), whole)
        for wrong in (receipt([swap, log(8, "foreign")]),
                      {**whole, "transactionIndex": "0x3"},
                      {**whole, "blockHash": "orphan"},
                      receipt([log(5), swap]), receipt([])):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                chain.checked_receipt("tx", wrong, [swap], {"pool"})

    def test_multicall_rejects_missing_or_malformed_answers(self):
        # One (true, bytes) tuple containing a single word.
        encoded = "0x" + "".join(chain.word(n) for n in (32, 1, 32, 1, 64, 32, 9))
        self.assertEqual(chain.decode_multicall(encoded, 1), [(9).to_bytes(32, "big")])
        for reply, count in ((encoded, 2), (encoded[:-2], 1), ("0x", 1)):
            with self.assertRaises(ValueError):
                chain.decode_multicall(reply, count)

    @patch("chain.time.sleep")
    @patch("chain.urllib.request.urlopen")
    def test_429_retry_after_then_out_of_order_batch(self, urlopen, sleep):
        limited = urllib.error.HTTPError(chain.RPC_URL, 429, "busy", {"Retry-After": "7"}, None)
        reply = [{"id": 2, "result": "b"}, {"id": 1, "result": "a"}]
        urlopen.side_effect = [limited, io.BytesIO(json.dumps(reply).encode())]
        self.assertEqual(chain.rpc([("eth_chainId", []), ("eth_chainId", [])]), ["a", "b"])
        sleep.assert_any_call(7)

    @patch("chain.rpc", side_effect=AssertionError("offline must not access the RPC"))
    def test_offline_requires_a_cache(self, rpc):
        with TemporaryDirectory() as directory, patch("chain.DATA", Path(directory)):
            with self.assertRaisesRegex(FileNotFoundError, "run once online"):
                chain.load_window(10, 11, offline=True)


if __name__ == "__main__":
    unittest.main()
