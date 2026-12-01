import gzip
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fork_replay
import fork_rpc
from evidence import Evidence
from snapshot import BLOCK, BLOCK_HASH, RPC


class ForkReplayTests(unittest.TestCase):
    def test_records_whole_batch_and_revalidates_its_exact_bytes_offline(self):
        address = "0x" + "12" * 20
        rows = [
            ("eth_chainId", [], "0x1"),
            ("eth_getBlockByHash", [BLOCK_HASH, False], {"number": hex(BLOCK), "hash": BLOCK_HASH}),
            ("eth_getCode", [address, {"blockHash": BLOCK_HASH}], "0x6060"),
            ("eth_getBalance", [address, "latest"], "0x0"),
            ("eth_getTransactionCount", [address, hex(BLOCK)], "0x3"),
            ("eth_getStorageAt", [address, "0x5", hex(BLOCK)], "0x" + "ab" * 32),
        ]
        requests = [{"jsonrpc": "2.0", "id": n, "method": method, "params": params}
                    for n, (method, params, _) in enumerate(rows, 7)]
        results = []
        for _, _, value in rows:
            body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": value}, indent=2).encode()
            response = io.BytesIO(body)
            response.status = 200
            response.headers = {}
            results.append(response)
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            path = data / "loopback.jsonl.gz"
            batch = json.dumps(requests, indent=2).encode() + b"\n"
            with patch("evidence.build_opener") as http, gzip.open(path, "wt") as tape:
                http.return_value.open.side_effect = results
                evidence = Evidence(RPC, data)
                sent = fork_rpc.record_exchange(batch, evidence, set(), tape)
                self.assertEqual(evidence.network_requests, len(requests))
            record = json.loads(gzip.decompress(path.read_bytes()))
            self.assertEqual(record["request"].encode(), batch)
            self.assertEqual(record["response"].encode(), sent)
            self.assertEqual(json.loads(sent)[-1], {"jsonrpc": "2.0", "id": 12, "result": rows[-1][-1]})
            with patch("evidence.build_opener", side_effect=AssertionError("unexpected network")):
                cached = Evidence(RPC, data, offline=True)
                fork_rpc.check_transcript(path, cached)
                record["response"] = record["response"].replace("0x6060", "0x60ff")
                path.write_bytes(gzip.compress(json.dumps(record).encode()))
                with self.assertRaisesRegex(ValueError, "differs"):
                    fork_rpc.check_transcript(path, cached)

    def test_accepts_only_pinned_state_and_read_methods(self):
        addr = "0x" + "13" * 20
        cases = [
            ("eth_getBlockByNumber", [hex(BLOCK - 1), False]),
            ("eth_getStorageAt", [addr, "0x1", "pending"]),
            ("eth_getBalance", [addr, {"blockHash": BLOCK_HASH, "unknown": "ignored"}]),
            ("eth_sendTransaction", [{}]),
        ]
        probe = {"jsonrpc": "2.0", "id": 10, "method": "anvil_nodeInfo", "params": None}
        self.assertEqual(fork_rpc.answer(probe, None, set())["error"]["code"], -32601)
        for method, params in cases:
            with self.subTest(method=method), self.assertRaises(ValueError):
                fork_rpc.pinned(method, params)
        with self.assertRaisesRegex(ValueError, "header"):
            fork_rpc.check_read("eth_getBlockByNumber", {"number": hex(BLOCK), "hash": "0xdead"})

    def test_dust_simulation_cannot_be_skipped_or_run_at_another_height(self):
        tests = {name: {"status": "Success", "fork_block_number": BLOCK}
                 for name in (*fork_replay.ROUTES.values(), fork_replay.DUST)}

        def check():
            return fork_replay.check_forge(json.dumps({fork_replay.SUITE: {"test_results": tests}}))

        tests[fork_replay.DUST]["status"] = "Skipped"
        with self.assertRaisesRegex(ValueError, "DustBoundary"):
            check()
        tests[fork_replay.DUST] = {"status": "Success", "fork_block_number": BLOCK - 1}
        with self.assertRaisesRegex(ValueError, "DustBoundary"):
            check()


if __name__ == "__main__":
    unittest.main()
