"""Check that the report and SVG use the same measured window."""

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from figures import render
from report import WEI, print_report


class ReportTest(unittest.TestCase):
    def test_figure_can_show_an_empty_block(self):
        svg = render(1, 1, 0, 0, (0, 0), (0, 0))
        self.assertIn("priority fees plus the residual totalled zero", svg)
        self.assertEqual(svg.count(">n/a</text>"), 2)

    def test_report_and_figure_follow_measured_values(self):
        block = {
            "number": 12,
            "timestamp": 12,
            "label": "sample builder",
            "recipient": "miner",
            "transactions": [
                {"from": "s", "priority_per_gas": rate} for rate in (1, 0, 2, 0)
            ],
            "priority": 3 * WEI,
            "residual": WEI,
            "balance_change": 7 * WEI // 2,
            "withdrawn": WEI // 2,
            "recipient_fees": WEI // 4,
            "passed_on": 3 * WEI // 4,
            "sent_to": {"payee": 3 * WEI // 4},
            "burned": WEI,
            "blob_burned": 12_345,
            "blob_count": 2,
            "recipient_blob_count": 1,
        }
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(output):
            figure_path = Path(directory) / "replay.svg"
            print_report([block], figure_path)
            svg = figure_path.read_text(encoding="utf-8")
        for fact in ("Blocks 12–12", "3.0000 ETH", "1.0000 ETH", "25.0% of total",
                     ">33.3%</text>", ">100.0%</text>", "Zero tips by transaction position"):
            self.assertIn(fact, svg)
        for fact in ("1970-01-01T00:00:12+00:00", "balance change minus priority fees: 0.5000 ETH",
                     "less withdrawals: -500,000,000,000,000,000 wei",
                     "of which blob fees: 12,345 wei", "blob transactions: 2, signed by the fee recipient: 1",
                     "senders paying zero priority fee in the first 3 positions: 1"):
            self.assertIn(fact, output.getvalue())
