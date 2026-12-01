"""A small Forge recording can be replayed with files alone."""

from contextlib import contextmanager
import gzip
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import MagicMock, Mock, patch

from fork_run import ForkReads, HEADER, TESTS, offline, online, pinned_read, prefetch, run_forge
from test_lesson import fork_log


BLOCK = 100
HASH = "0x" + "de" * 32
SLOT = ["0x" + "12" * 20, "0x0", hex(BLOCK)]


class ForkRunTest(unittest.TestCase):
    def setUp(self):
        self.sample = {"block": BLOCK, "blockHash": HASH, "tokens": [f"0x{10:040x}"], "inputs": ["2"], "predicted": ["1"],
                       "sushi": [f"0x{11:040x}"], "uni": [f"0x{12:040x}"]}
        self.header = {"number": hex(BLOCK), "hash": HASH, "timestamp": hex(1000), "baseFeePerGas": "0x7"}
        self.rpc = Mock()
        self.rpc.call.side_effect = lambda method, params: self.header if method == HEADER else "0x01"
        lines = [line.strip() for line in fork_log()]
        results = {}
        for index, test in enumerate(TESTS):
            results[test] = {"status": "Success", "fork_block_number": BLOCK, "reason": None, "kind": {"Unit": {"gas": 1}},
                             "decoded_logs": lines[1:-2] if index == 0 else lines[-1:]}
        self.raw = json.dumps({"test/Refusals.t.sol:RefusalsTest": {"test_results": results}}, indent=1).encode() + b"\n"

    def test_online_capture_replayed_without_forge_or_socket(self):
        @contextmanager
        def fixture_endpoint(reads):
            reads.for_forge("eth_getStorageAt", SLOT)
            reads.for_forge("eth_getCode", [SLOT[0], hex(BLOCK)])
            yield "http://127.0.0.1:1234", Event()

        with TemporaryDirectory() as name:
            directory = Path(name)
            with (patch("fork_run.run_forge", return_value=(0, self.raw)),
                  patch("fork_run.endpoint", fixture_endpoint)):
                output = online(directory, directory / "sample.json", self.sample, "eth.drpc.org", self.rpc)
            self.assertEqual(gzip.decompress((directory / "forge.json.gz").read_bytes()), self.raw)
            self.rpc.reset_mock()
            with (patch("fork_run.run_forge", side_effect=AssertionError("unexpected Forge")),
                  patch("fork_run.endpoint", side_effect=AssertionError("unexpected socket"))):
                self.assertEqual(offline(directory, self.sample, "eth.drpc.org", self.rpc), output)
            self.assertEqual(self.rpc.call.call_count, 3)
            self.assertEqual(self.rpc.call.call_args.args, ("eth_getStorageAt", SLOT))
            self.rpc.call.side_effect = lambda method, params: self.header if method == HEADER else "0x02"
            with self.assertRaisesRegex(ValueError, "changed fork reply"):
                offline(directory, self.sample, "eth.drpc.org", self.rpc)
            # Keep a valid header and storage read, but remove the bytecode read.
            path = directory / "reads.json"
            manifest = json.loads(path.read_bytes())
            manifest["reads"] = [r for r in manifest["reads"] if r["method"] != "eth_getCode"]
            path.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "read list checksum"):
                offline(directory, self.sample, "eth.drpc.org", self.rpc)

    def test_wrong_hash_at_same_height_stops_before_prefetch_or_replay(self):
        sample = dict(self.sample, blockHash="0x" + "ef" * 32)
        with TemporaryDirectory() as folder:
            directory = Path(folder)
            with self.assertRaisesRegex(ValueError, "census blockHash"):
                online(directory, directory / "sample.json", sample, "eth.drpc.org", self.rpc)
            with self.assertRaisesRegex(ValueError, "census blockHash"):
                offline(directory, sample, "eth.drpc.org", self.rpc)
        self.rpc.prefetch.assert_not_called()

    def test_proxy_restricts_chain_block_and_method(self):
        reads = ForkReads(self.rpc, self.sample)
        for selector in ("latest", {"blockHash": HASH}, hex(BLOCK)):
            self.assertEqual(pinned_read("eth_getStorageAt", [*SLOT[:-1], selector], BLOCK, HASH),
                             ("eth_getStorageAt", SLOT))
        for method, params in (("eth_getBlockByNumber", ["safe", False]),
                               ("eth_getStorageAt", [*SLOT[:-1], "0x61"]),
                               ("eth_sendTransaction", [{}]), ("eth_accounts", [])):
            with self.subTest(method=method), self.assertRaisesRegex(ValueError, "unsupported"):
                reads.for_forge(method, params)
        self.assertEqual(self.rpc.call.call_count, 1)
        with self.assertRaisesRegex(ValueError, "wrong fork chain"):
            reads.for_forge("eth_chainId", [])

    def test_prefetch_uses_only_contracts_in_the_target_sample_or_control(self):
        token = self.sample["tokens"][0]
        previous = {"block": 50, "reads": [
            {"method": "eth_getStorageAt", "params": [token, "0x17", "0x32"]},
            {"method": "eth_getStorageAt", "params": [f"0x{13:040x}", "0x22", "0x32"]},
            {"method": HEADER, "params": ["0x32", False]},
        ]}
        prefetch(self.rpc, previous, self.sample)
        calls, = self.rpc.prefetch.call_args.args
        self.assertIn(("eth_getCode", [token, hex(BLOCK)]), calls)
        self.assertIn(("eth_getBalance", [self.sample["sushi"][0], hex(BLOCK)]), calls)
        self.assertIn(("eth_getTransactionCount", [self.sample["uni"][0], hex(BLOCK)]), calls)
        self.assertEqual([params for method, params in calls if method == "eth_getStorageAt"],
                         [[token, "0x17", hex(BLOCK)]])
        self.assertTrue(all(params[-1] == hex(BLOCK) for _, params in calls))

    def test_forge_stops_when_proxy_exhausts_retries(self):
        failed = Event()
        failed.set()
        process = MagicMock(returncode=-9)
        process.__enter__.return_value = process
        process.communicate.side_effect = [subprocess.TimeoutExpired(["forge"], 0.5), (b"", None)]
        with patch("fork_run.subprocess.Popen", return_value=process):
            self.assertEqual(run_forge(["forge"], {}, failed), (-9, b""))
        process.kill.assert_called_once_with()
