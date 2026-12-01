"""Offline check for the payment and position figure."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from figures import main


def svg_bytes(directory):
    return {path.name: path.read_bytes() for path in directory.glob("*.svg")}


class FiguresTest(unittest.TestCase):
    def test_offline_requires_evidence_and_keeps_the_published_figure(self):
        with tempfile.TemporaryDirectory() as temporary:
            lesson = Path(temporary)
            reference = lesson / "figures" / "payments-and-position.svg"
            reference.parent.mkdir()
            reference.write_bytes(b"published figure")
            custom = lesson / "custom.svg"
            with (patch("payments.DATA", lesson / "data"),
                  patch("figures.__file__", str(lesson / "figures.py")),
                  patch.dict("os.environ", {"RPC_URL": "https://blocks.invalid",
                                            "STATE_RPC_URL": "https://balances.invalid"}),
                  patch("rpc_evidence.open_request", side_effect=AssertionError("unexpected network request"))):
                for options in ([], ["--output", str(custom)]):
                    with self.subTest(options=options), self.assertRaisesRegex(RuntimeError, "offline evidence"):
                        main(["--offline", *options])
            self.assertEqual(reference.read_bytes(), b"published figure")
            self.assertFalse((lesson / "data" / "offline.svg").exists())
            self.assertFalse(custom.exists())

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
