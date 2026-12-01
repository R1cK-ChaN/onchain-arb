"""Offline check for the YES basket figure."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import figures


def svg_bytes(directory):
    return {path.name: path.read_bytes() for path in directory.glob("*.svg")}


class FiguresTest(unittest.TestCase):
    def test_rebuilds_from_checked_questions_and_fork_balances(self):
        identity = {"block": 98_218_571, "blockHash": "0x" + "ab" * 32, "eventId": "770450", "questionCount": 5}
        questions = [
            "Decrease interest rates by 50+ bps?", "Decrease interest rates by 25 bps?",
            "No change in Fed interest rates?",
            "Increase interest rates by 25 bps?", "Increase interest rates by 50+ bps?",
        ]
        candidate = {**identity, "questions": [{"question": q} for q in questions]}
        fork = {**identity, "runs": [
            {"splitCount": n, "splitPusd": n * 1_000_000, "returnedPusd": (n - 1) * 1_000_000,
             "finalYes": [1_000_000] * 5, "finalNo": [0] * 5}
            for n in (1, 2)
        ]}
        actual_svg = figures.measured_figure(candidate, fork).encode()
        self.assertEqual(actual_svg, Path(__file__).with_name("figures").joinpath("yes-basket.svg").read_bytes())
        with self.assertRaisesRegex(ValueError, "blockHash"):
            figures.measured_figure(candidate, {**fork, "blockHash": "0x" + "cd" * 32})
        with self.assertRaisesRegex(ValueError, "question differs"):
            figures.measured_figure({**candidate, "questions": list(reversed(candidate["questions"]))}, fork)
        fork["runs"][1]["finalYes"][3] -= 1
        with self.assertRaisesRegex(ValueError, "balances differ"):
            figures.measured_figure(candidate, fork)

    def test_script_reproduces_checked_in_figures(self):
        lesson = Path(__file__).resolve().parent
        expected = svg_bytes(lesson / "figures")
        self.assertTrue(expected, "Missing reference SVGs")
        with tempfile.TemporaryDirectory() as temporary:
            script = Path(temporary) / "lesson" / "figures.py"
            script.parent.mkdir()
            shutil.copyfile(lesson / "figures.py", script)
            for run in (1, 2):
                with self.subTest(run=run):
                    subprocess.run([sys.executable, script], cwd=temporary, check=True)
                    self.assertEqual(svg_bytes(script.parent / "figures"), expected)


if __name__ == "__main__":
    unittest.main()
