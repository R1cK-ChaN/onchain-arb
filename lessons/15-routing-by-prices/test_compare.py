"""Checks for the published fixture and for isolating the two router versions."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import baselines
import compare


class ComparisonTests(unittest.TestCase):
    def test_split_purchase_matches_each_published_value(self):
        for label, published, replayed in compare.fixture_rows():
            with self.subTest(label=label):
                self.assertEqual(published, replayed)

    def test_previous_sources_are_checked_and_run_with_their_own_imports(self):
        sources = {
            "baselines": b"from types import SimpleNamespace\n"
                         b"def cycle_baselines(pools, base): return SimpleNamespace(greedy_profit=7)\n",
            "prices": b"from baselines import cycle_baselines\n"
                      b"def solve(pools, base): return cycle_baselines(pools, base).greedy_profit + 2\n",
            "replay": b"def integer_route(pools, solution, base): return [], {}, {base: solution}, None\n",
        }
        digests = {name: sha256(source).hexdigest() for name, source in sources.items()}
        with TemporaryDirectory() as tmp, patch.object(compare, "PREVIOUS_SOURCES", digests):
            data = Path(tmp)
            with patch("subprocess.check_output", side_effect=list(sources.values())) as git:
                self.assertEqual(compare.previous_gains([], False, data), (7, 9))
                self.assertEqual(git.call_count, 3)
            with patch("subprocess.check_output", side_effect=AssertionError("offline called git")):
                self.assertEqual(compare.previous_gains([], True, data), (7, 9))
                path = data / "router-bcd9557" / "prices.py"
                path.write_text("raise AssertionError('unverified module ran')")
                with self.assertRaisesRegex(ValueError, "source differs"):
                    compare.previous_gains([], True, data)
            self.assertIs(baselines, __import__("baselines"))


if __name__ == "__main__":
    unittest.main()
