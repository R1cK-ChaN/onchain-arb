"""Offline comparisons using small receipts and hand-built classifier sources."""

import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import audit
import swaps


def address(n):
    return f"0x{n:040x}"


def transfer(token, sender, recipient, amount):
    return {"address": token, "topics": [swaps.TRANSFER, "0x" + swaps.address_word(sender),
                                         "0x" + swaps.address_word(recipient)],
            "data": f"0x{amount:064x}"}


class AuditTests(unittest.TestCase):
    def test_three_transfers_follow_endpoints_and_preserve_raw_integers(self):
        target, manager, pool, first, second = map(address, range(1, 6))
        mid = 2**80 + 57
        logs = [transfer(first, pool, target, 110), transfer(first, target, manager, 101),
                transfer(second, manager, pool, mid)]
        tx = SimpleNamespace(target=target, logs=logs)
        self.assertEqual(audit.circuit(tx),
                         [(manager, first, 101), (pool, second, mid), (target, first, 110)])
        tx.logs[-1] = transfer(second, manager, address(99), mid)
        self.assertEqual(audit.circuit(tx), [])

    def test_missing_and_different_values_remain_visible(self):
        report = audit.Comparison()
        audit.compare_earlier(report, [], {}, {}, {})
        rows = {r["measurement"]: r for r in report.rows}
        self.assertEqual(rows[audit.POOL_CYCLE + " position"],
                         {"measurement": audit.POOL_CYCLE + " position", "published": 6,
                          "measured": None, "match": False})
        self.assertEqual(rows["3d2a936 target fills / attempts / rate"]["measured"],
                         [0, 0, "n/a"])
        self.assertFalse(rows["3d2a936 target fills / attempts / rate"]["match"])

    def test_archived_sources_are_reused_offline_and_checked_before_execution(self):
        sources = {"swaps.py": b"VALUE = 73\n",
                   "probes.py": b"from swaps import VALUE\ndef classify():\n    return VALUE\n"}
        checksums = {key: hashlib.sha256(value).hexdigest() for key, value in sources.items()}
        with tempfile.TemporaryDirectory() as folder, patch.object(audit, "SOURCE_HASH", checksums):
            data = Path(folder)
            with patch("subprocess.check_output", side_effect=lambda cmd, **kw:
                       sources[cmd[-1].split("/")[-1]]):
                self.assertEqual(audit.previous_classifier(data, False)(), 73)
            with patch("subprocess.check_output", side_effect=AssertionError("touched Git")):
                self.assertEqual(audit.previous_classifier(data, True)(), 73)
                (data / "classifier-3d2a936" / "probes.py").write_bytes(b"raise AssertionError()")
                with self.assertRaisesRegex(ValueError, "digest differs"):
                    audit.previous_classifier(data, True)
        self.assertIs(audit.swaps, swaps)
