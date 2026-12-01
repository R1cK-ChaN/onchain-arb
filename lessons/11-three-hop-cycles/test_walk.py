import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import walk


class WalkReplayTest(unittest.TestCase):
    def test_rebuilds_allocations_and_rejects_changed_input(self):
        header = {"number": hex(walk.BLOCK), "hash": walk.BLOCK_HASH, "timestamp": "0x1", "baseFeePerGas": "0x7",
                  "gasLimit": "0x1234", "difficulty": "0x0", "miner": "0x" + "aa" * 20, "mixHash": "0x" + "bb" * 32}
        address = "0x" + "11" * 20
        reads = [("eth_getBlockByNumber", [hex(walk.BLOCK), False], header),
                 ("eth_getCode", [address, hex(walk.BLOCK)], "0x00"),
                 ("eth_getBalance", [address, hex(walk.BLOCK)], "0x0"),
                 ("eth_getStorageAt", [address, "0x3", hex(walk.BLOCK)], "0x" + "00" * 32)]
        logs = {test: {"events": [], "lines": ["fork block: 26527920"]} for test in walk.TESTS}
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            cache, candidates, report = (data / name for name in ("reads.db", "candidates.json", "walk.json"))
            candidates.write_text(json.dumps({"block": walk.BLOCK}))
            with closing(sqlite3.connect(cache)) as db, db:
                db.execute("CREATE TABLE reads (request TEXT PRIMARY KEY, result TEXT)")
                db.executemany("INSERT INTO reads VALUES (?,?)", [
                    (json.dumps([method, params]), json.dumps(result)) for method, params, result in reads
                ])

            def offline_forge(env, options):
                self.assertEqual(set(env), {"WALK_ALLOCS"})
                alloc = json.loads(Path(env["WALK_ALLOCS"]).read_text())["alloc"][address]
                self.assertEqual(alloc["storage"], {f"0x{3:064x}": "0x" + "00" * 32})
                self.assertEqual(alloc["code"], "0x00")
                self.assertIn(str(walk.BLOCK), options)
                return logs

            with patch.multiple(walk, DATA=data, CACHE=cache, CANDIDATES=candidates, REPORT=report):
                with patch("sys.argv", ["walk.py"]), patch.object(walk, "measure", return_value=logs):
                    with redirect_stdout(io.StringIO()) as online:
                        walk.main()
                self.assertEqual(json.loads(report.read_text())["logs"], logs)
                with (patch("sys.argv", ["walk.py", "--offline"]),
                      patch.object(walk, "upstream_reads", side_effect=AssertionError("unexpected RPC")),
                      patch.object(walk, "forge", side_effect=offline_forge)):
                    with redirect_stdout(io.StringIO()) as offline:
                        walk.main()
                    self.assertEqual(online.getvalue(), offline.getvalue())

                    with closing(sqlite3.connect(cache)) as db, db:
                        db.execute("DELETE FROM reads WHERE request LIKE '%eth_getStorageAt%'")
                    with self.assertRaisesRegex(ValueError, "inputs"):
                        walk.main()


if __name__ == "__main__":
    unittest.main()
