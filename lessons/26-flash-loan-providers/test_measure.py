import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from contextlib import nullcontext

import measure
from test_results import forge_fixture


class MeasurementTest(unittest.TestCase):
    def test_allocation_preserves_zero_values_and_pads_storage_slots(self):
        block = hex(measure.BLOCK)
        account = "0x" + "ab" * 20
        records = [
            ("eth_getBalance", [account, block], "0x0"),
            ("eth_getTransactionCount", [account, block], "0x1"),
            ("eth_getCode", [account, block], "0x60"),
            ("eth_getStorageAt", [account, "0x11", block], "0x" + "00" * 32),
            ("eth_getCode", [measure.CHEATCODES, block], "0x"),
        ]
        alloc = measure.allocations(records)["alloc"]
        self.assertEqual(alloc, {account: {"balance": "0x0", "nonce": "0x1", "code": "0x60",
                                           "storage": {"0x" + "00" * 31 + "11": "0x" + "00" * 32}}})
        with self.assertRaisesRegex(ValueError, "different block"):
            measure.allocations([("eth_getBalance", [account, "latest"], "0x0")])

    def test_capture_and_replay_keep_the_forge_bytes_and_check_both_executions(self):
        state, forge = forge_fixture()
        raw = json.dumps(forge, indent=1).encode() + b"\n"
        evidence = Mock(provider=measure.PUBLIC_RPC)
        evidence.endpoint.return_value = nullcontext("http://127.0.0.1:1234")
        evidence.verify.return_value = {"requests": 1, "successful_reads": 1, "sha256": "fixture"}
        evidence.reads.return_value = [("eth_getCode", ["0x" + "12" * 20, hex(measure.BLOCK)], "0x60")]
        evidence.read.return_value = {"miner": "0x" + "11" * 20, "mixHash": "0x" + "00" * 32,
                                      "gasLimit": "0x1", "timestamp": "0x2", "baseFeePerGas": "0x3",
                                      "difficulty": "0x0"}

        directory = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(measure, "DATA", directory))
        self.enterContext(patch.object(measure, "forge_version", return_value="fixture"))
        runner = self.enterContext(patch.object(measure, "run_forge", return_value=raw))
        self.assertEqual(measure.capture(evidence, directory), raw)
        self.assertEqual(gzip.decompress((directory / measure.FORGE_OUTPUT).read_bytes()), raw)
        manifest = json.loads((directory / measure.MANIFEST).read_bytes())
        expected = measure.summarize(forge, state)
        with patch("socket.socket", side_effect=AssertionError("offline socket")):
            self.assertEqual(measure.replay(evidence, directory, state, manifest), expected)
        self.assertEqual(evidence.endpoint.call_count, 1)
        self.assertEqual(runner.call_args.kwargs, {"allocs": directory / "allocs.json"})

        # A dropped (even zero-valued) input must fail before loading the allocation.
        evidence.verify.return_value = dict(manifest["rpc"], sha256="missing input")
        with self.assertRaisesRegex(ValueError, "Saved fork reads"):
            measure.replay(evidence, directory, state, manifest)
        self.assertEqual(runner.call_count, 2)

        evidence.verify.return_value = manifest["rpc"]
        (directory / measure.FORGE_OUTPUT).write_bytes(gzip.compress(raw + b" "))
        with self.assertRaisesRegex(ValueError, "Forge output"):
            measure.replay(evidence, directory, state, manifest)


if __name__ == "__main__":
    unittest.main()
