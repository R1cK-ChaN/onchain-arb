"""Exercise the capture/replay boundary with small local replies."""

from contextlib import nullcontext, redirect_stderr
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import measure


class MeasureTest(unittest.TestCase):
    def test_empty_forge_selection_cannot_be_saved_as_a_success(self):
        completed = subprocess.CompletedProcess([], 0, stdout=b"{}\n")
        with patch("measure.subprocess.run", return_value=completed) as run:
            with self.assertRaisesRegex(ValueError, "ran no tests"):
                measure.run_forge("forge", measure.LESSON, measure.EARLIER, "http://127.0.0.1:1", "rounded")
        command = run.call_args.args[0]
        self.assertEqual(command[command.index("--match-test") + 1], r"^test_FlashAndFundedRoutesMatch\(\)$")

    def test_replay_uses_raw_reads_and_saved_test_output(self):
        address = "0x" + "12" * 20
        reserve_words = [32, 2, 64, 256, 1, 64, 96, 11, 12, 0, 1, 64, 96, 21, 22, 0]
        replies = {
            "eth_call": "0x" + "".join(f"{word:064x}" for word in reserve_words),
            "eth_chainId": "0x1", "eth_getCode": "0xab", "eth_getBalance": "0x0",
            "eth_getTransactionCount": "0x0", "eth_getStorageAt": "0x" + "00" * 32,
        }

        def fetch(reads, method, params):
            if method == measure.HEADER:
                result = {"number": params[0], "hash": "0x" + "02" * 32}
            else:
                result = replies[method]
            body = json.dumps({"id": 1, "jsonrpc": "2.0", "result": result}, indent=1).encode()
            return 200, None, body

        def fork(reads):
            for method in ("eth_getCode", "eth_getBalance", "eth_getTransactionCount"):
                reads.read(method, [address, hex(reads.block)])
            reads.read("eth_getStorageAt", [address, "0x0", hex(reads.block)])
            return nullcontext("http://127.0.0.1:1")

        # The report parser has separate amount/trace tests. Here its inputs are the outputs to compare.
        with tempfile.TemporaryDirectory() as folder, patch.object(measure.legacy, "prepare", return_value={}), \
                patch.object(measure, "compare", side_effect=lambda *inputs: inputs):
            data = Path(folder)
            provider = measure.PROVIDERS[0]
            with patch.object(measure.ForkReads, "_fetch", fetch), patch.object(measure.ForkReads, "endpoint", fork), \
                    patch.object(measure.subprocess, "check_output", return_value="forge fixture"), \
                    patch.object(measure, "run_forge", side_effect=lambda *args: json.dumps({"test": args[-1]}).encode()):
                with redirect_stderr(io.StringIO()):
                    online = measure.capture(data, provider)

            (data / "unrelated-old-file.json").write_text("{}")
            with patch("fork_reads.HTTPSConnection", side_effect=AssertionError("offline network access")), \
                    patch.object(measure, "run_forge", side_effect=AssertionError("offline Forge invocation")):
                self.assertEqual(measure.replay(data), online)
                self.assertEqual(online[1][measure.CURRENT], (11, 12, 21, 22))

            # Omitting a zero-valued slot would otherwise leave the integer quotes unchanged.
            with sqlite3.connect(data / f"fork-{measure.CURRENT}.sqlite3") as db:
                db.execute("DELETE FROM attempts WHERE method='eth_getStorageAt'")
            with self.assertRaisesRegex(ValueError, "missing fork state"):
                measure.replay(data)


if __name__ == "__main__":
    unittest.main()
