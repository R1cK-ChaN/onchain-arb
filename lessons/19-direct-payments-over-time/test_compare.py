"""Check the comparison against hand-made blocks, independent of the RPC cache."""

import csv
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from compare import BUILDER_PLUS, FIRST_BLOCK, LAST_BLOCK, LESSON


def uniform_recording():
    rows = []
    for n in range(FIRST_BLOCK, LAST_BLOCK + 1):
        rows.append(dict(status="ok", number=n, parent_hash=hex(n - 1), hash=hex(n),
                         timestamp=1000 + n, transactions=1, recipient="A", label=BUILDER_PLUS,
                         extra_data="0x", burned=4, blob_burned=0, priority=3,
                         direct=1, withdrawn=0, recipient_spent=0, balance_after=4, balance_before=0))
    return rows


class ComparisonTest(unittest.TestCase):
    def test_disagreements_are_reported_and_svg_uses_measured_shares(self):
        with tempfile.TemporaryDirectory() as tmp:
            recording = Path(tmp) / "rows.jsonl"
            svg = Path(tmp) / "direct-share.svg"
            rows = uniform_recording()
            recording.write_text("".join(json.dumps(b) + "\n" for b in rows))
            command = [sys.executable, LESSON / "compare.py", recording, "--figure", svg]
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1, result.stderr)
            checks = {r["field"]: r for r in csv.DictReader(io.StringIO(result.stdout), delimiter="\t")}
            self.assertEqual(checks["measured blocks"]["status"], "match")
            self.assertEqual(checks["remainder share"]["rebuilt"], "25.00%")
            self.assertEqual(checks["remainder share"]["status"], "mismatch")
            self.assertEqual(checks["Builder+ addresses"]["rebuilt"], "1")
            self.assertEqual(checks[BUILDER_PLUS + " / blocks"]["rebuilt"], "500")
            self.assertEqual(checks["blocks to half of positive remainders"]["rebuilt"], "250")
            self.assertEqual(checks["direct-share.svg SHA-256"]["status"], "mismatch")
            self.assertIn("25.00%–25.00%", svg.read_text())

            recording.write_text(json.dumps(rows[0]) + "\n")
            incomplete = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(incomplete.returncode, 2, incomplete.stderr)
            self.assertIn("comparison requires blocks", incomplete.stderr)
            self.assertFalse(incomplete.stdout)


if __name__ == "__main__":
    unittest.main()
