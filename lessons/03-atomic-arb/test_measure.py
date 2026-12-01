"""Connect file capture and replay with a small RPC script and a stand-in for Forge."""

from contextlib import closing, contextmanager, redirect_stderr
import gzip
from io import StringIO
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import measure


BLOCK = measure.results.MAIN_BLOCK
PROVIDER = "https://rpc.mevblocker.io/archive"
HASH = "0x" + "23" * 32
FORGE_OUTPUT = b'{ "balance": 5 }\n'
WORDS = (32, 2, 64, 256, 1, 64, 96, 7, 9, 1, 1, 64, 96, 11, 13, 2)
RESERVES = "0x" + "".join(f"{word:064x}" for word in WORDS)


class MeasureTest(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("socket.socket", side_effect=AssertionError("opened a socket")))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("started a subprocess")))

        # Check that the driver gives the comparison both independent inputs.
        # The Solidity scenarios and their arithmetic have separate tests.
        def compare(block, forge, reply):
            self.assertEqual(block, BLOCK)
            pairs = measure.results.decode_reserves(reply)
            return [{"balance": forge["balance"], "first_usdc_reserve": pairs[0][0]}]

        self.enterContext(patch("measure.results.compare", side_effect=compare))

    def capture_fixture(self):
        def post(provider, body):
            self.assertEqual(provider, PROVIDER)
            call = json.loads(body)
            self.assertEqual(call["params"][0] if call["method"] == "eth_getBlockByNumber"
                             else call["params"][-1], hex(BLOCK))
            result = {
                "eth_getBlockByNumber": {"number": hex(BLOCK), "hash": HASH},
                "eth_call": RESERVES,
                "eth_getBalance": "0x5",
            }[call["method"]]
            return 200, None, json.dumps({"jsonrpc": "2.0", "id": call["id"], "result": result}).encode()

        @contextmanager
        def endpoint(cache):
            # A read that only the simulated Forge process needs.
            self.assertEqual(cache.read("eth_getBalance", ["0x" + "12" * 20, hex(BLOCK)]), "0x5")
            yield "http://127.0.0.1:1"

        forge = subprocess.CompletedProcess(["forge", "test"], 0, stdout=FORGE_OUTPUT)
        with (
            patch("fork_cache.post", side_effect=post),
            patch("fork_cache.time.sleep"),
            patch.object(measure.ForkCache, "endpoint", endpoint),
            patch("subprocess.check_output", return_value="forge fixture\n"),
            patch("subprocess.run", return_value=forge),
            redirect_stderr(StringIO()),
        ):
            return measure.capture(self.directory, BLOCK, PROVIDER)

    def test_capture_and_replay_without_sockets_or_subprocesses(self):
        online = self.capture_fixture()
        path = self.directory / f"forge-{BLOCK}.json.gz"
        self.assertEqual(gzip.decompress(path.read_bytes()), FORGE_OUTPUT)
        with patch("fork_cache.post", side_effect=AssertionError("attempted an RPC read")):
            replay = measure.read_block(self.directory, BLOCK)
        self.assertEqual(replay["measurements"], [{"balance": 5, "first_usdc_reserve": 7}])
        self.assertEqual(replay["hash"], HASH)
        self.assertEqual(replay["rpc_requests"], 3)
        self.assertEqual(measure.json_bytes(online), measure.json_bytes(replay))

    def test_replay_rejects_changed_forge_and_missing_fork_read(self):
        self.capture_fixture()
        path = self.directory / f"forge-{BLOCK}.json.gz"
        original = path.read_bytes()
        path.write_bytes(gzip.compress(b'{"balance": 6}'))
        with self.assertRaisesRegex(ValueError, "Forge output differs"):
            measure.read_block(self.directory, BLOCK)
        path.write_bytes(original)

        with closing(sqlite3.connect(self.directory / f"fork-{BLOCK}.sqlite3")) as db, db:
            cursor = db.execute("DELETE FROM attempts WHERE id = (SELECT MAX(id) FROM attempts)")
            self.assertEqual(cursor.rowcount, 1)
        with self.assertRaisesRegex(ValueError, "RPC evidence differs"):
            measure.read_block(self.directory, BLOCK)


if __name__ == "__main__":
    unittest.main()
