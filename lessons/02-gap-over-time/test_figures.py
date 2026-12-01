"""Regenerate the lesson figures offline and compare their bytes."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import figures
import replay


class FiguresTest(unittest.TestCase):
    def test_offline_figure_uses_both_log_providers_and_timestamps(self):
        # One excursion crosses a block boundary. A second opens and closes
        # inside the final block, so it changes no block-end gap.
        reserve = 1_000_000_000
        moved = 1_008_000_000
        writes = ((101, 0, moved), (102, 0, reserve), (102, 1, moved), (102, 2, reserve))
        logs = [{
            "address": replay.POOLS[replay.SUSHI], "topics": [replay.SYNC_TOPIC],
            "blockNumber": hex(block), "blockHash": f"0x{block:064x}",
            "transactionHash": f"0x{block * 10 + index:064x}", "transactionIndex": hex(index),
            "logIndex": hex(index), "data": f"0x{usdc:064x}{reserve:064x}",
        } for block, index, usdc in writes]
        rpc, state_rpc, check_rpc = Mock(url="https://primary.example"), Mock(), Mock(url="https://check.example")
        headers = [{"number": hex(block), "timestamp": hex(timestamp)}
                   for block, timestamp in ((100, 60), (102, 5460))]
        rpc.call.side_effect = [logs, *headers]
        check_rpc.call.return_value = logs
        parent = dict.fromkeys(replay.POOLS, (reserve, reserve))
        with (
            patch.object(figures, "FIRST_BLOCK", 100),
            patch.object(figures, "LAST_BLOCK", 102),
            patch.object(replay, "make_clients", return_value=(rpc, state_rpc, check_rpc)) as clients,
            patch.object(replay, "parent_reserves", return_value=parent) as reserves,
        ):
            svg = figures.figure_from_evidence(3)
            self.assertIn("Blocks 100–102 (1.5 hours)", svg)
            self.assertIn("1 of 3 block ends outside the fee band.", svg)
            self.assertIn("1 of 2 excursions closed in the same block.", svg)
            self.assertEqual(svg.count(">0.0</text>"), 1)
            self.assertEqual(svg.count(">80.0</text>"), 3)
            clients.assert_called_once_with(offline=True)
            reserves.assert_called_once_with(state_rpc, 99)
            self.assertEqual(check_rpc.call.call_args, rpc.call.call_args_list[0])

            check_rpc.call.return_value = logs[:-1]
            rpc.call.side_effect = [logs]
            with self.assertRaisesRegex(RuntimeError, "Providers disagree"):
                figures.figure_from_evidence(3)

    def test_script_reproduces_saved_figures(self):
        lesson = Path(__file__).resolve().parent
        expected = {svg.name: svg.read_bytes() for svg in (lesson / "figures").glob("*.svg")}
        self.assertTrue(expected, "No saved SVGs")
        with tempfile.TemporaryDirectory() as directory:
            script = shutil.copy(lesson / "figures.py", directory)
            output = Path(directory) / "figures"
            for run in (1, 2):
                with self.subTest(run=run):
                    subprocess.run([sys.executable, script], cwd=directory, check=True)
                    self.assertEqual({svg.name: svg.read_bytes() for svg in output.glob("*.svg")}, expected)


if __name__ == "__main__":
    unittest.main()
