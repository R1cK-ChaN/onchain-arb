import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fork_check import CHEATCODES, allocation, block_options, forge


class ForkReplayTest(unittest.TestCase):
    def test_allocation_preserves_zero_reads_and_zero_pads_the_slot(self):
        addr = "0x" + "ab" * 20
        tag = "0x11"
        zero = "0x" + "00" * 32
        reads = [
            ("eth_getStorageAt", [addr, "0xb", tag], zero),
            ("eth_getCode", [addr, tag], "0x6000"),
            ("eth_getBalance", [addr, tag], "0x0"),
            ("eth_getTransactionCount", [addr, tag], "0x1"),
            ("eth_getCode", [CHEATCODES, tag], "0x"),
        ]
        self.assertEqual(allocation(reads), {"alloc": {addr: {
            "code": "0x6000", "balance": "0x0", "nonce": "0x1",
            "storage": {"0x" + "0" * 63 + "b": zero},
        }}})
        with self.assertRaisesRegex(ValueError, "No fork state"):
            allocation([])

    def test_offline_forge_uses_header_and_allocations_without_rpc(self):
        header = dict(miner="0x" + "23" * 20, mixHash="0x" + "01" * 32, number="0x11",
                      timestamp="0x20", baseFeePerGas="0x2", gasLimit="0xf0", difficulty="0x0")
        self.assertEqual(block_options(header), [
            "--chain-id", "1", "--block-coinbase", header["miner"], "--block-prevrandao", header["mixHash"],
            "--block-number", "17", "--block-timestamp", "32", "--block-base-fee-per-gas", "2",
            "--block-gas-limit", "240", "--block-difficulty", "0",
        ])
        with tempfile.TemporaryDirectory() as tmp, patch("fork_check.subprocess.run") as process:
            folder = Path(tmp)
            process.return_value.stdout = b'{ "suite": {} }\n'
            process.return_value.returncode = 0
            result = forge(folder / "candidates.json", folder / "forge.json", folder,
                           header=header, allocs=folder / "allocs.json")
            args, kwargs = process.call_args
            self.assertNotIn("--fork-url", args[0])
            self.assertNotIn("RPC_URL", kwargs["env"])
            self.assertEqual(kwargs["env"]["FORK_CHECK_ALLOCS"], str(folder / "allocs.json"))
            self.assertEqual(result, json.loads(process.return_value.stdout))
            self.assertEqual((folder / "forge.json").read_bytes(), process.return_value.stdout)


if __name__ == "__main__":
    unittest.main()
