"""The census allowance follows the selected sample into the fork report."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from prepare import prepare
from census import candidates
from report import parse, render
from test_lesson import fork_log, record


class CensusGasTest(unittest.TestCase):
    def test_custom_allowance_from_selection_to_report(self):
        block, base_fee, gas_units = 26_499_575, 147_888_524, 350_000
        largest_gain = 46_102_904_821_720
        allowance = base_fee * gas_units
        rows = [
            {"token": f"0x{address:040x}", "input": 2, "profit": profit, "net": profit - allowance}
            for address, profit in [(10, allowance + 1), (11, allowance)]
        ]
        chosen = candidates(rows, block)
        self.assertEqual(chosen["tokens"], [f"0x{10:040x}"])
        rpc = Mock()
        rpc.header.return_value = {"hash": f"0x{block:064x}"}
        rpc.eth_calls.return_value = ["0x" + "00" * 12 + "cd" * 20, "0x" + "00" * 12 + "ef" * 20]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.json"
            prepare(chosen, path, rpc, gas_units)
            sample = json.loads(path.read_text())
            lines = fork_log()
            lines[1] = record("sample", sample["block"], 1000, base_fee, 1)
            lines[2] = record("token", 10, 1, 1, 100, 5, 10, 2, int(sample["predicted"][0]))
            lines[6] = record("trip", 1, 0, "sell", 20, "ok", 1, 1 + largest_gain)
            lines[-1] = record("control", block, 10, 11)
            lines.insert(2, record("gasUnits", sample["gasUnits"]))
            result = render(*parse(lines))
            self.assertIn("0 cleared the census gas allowance of 51760983400000 wei", result)

    def test_log_without_allowance_does_not_count_gas_clearances(self):
        result = render(*parse(fork_log()))
        self.assertIn("Census gas units were not recorded", result)
        self.assertNotIn("cleared the census gas allowance", result)

    def test_rebuilt_sample_uses_only_the_selected_gas_units(self):
        candidates = {"block": 17, "tokens": ["0x" + "ab" * 20], "inputs": ["1"], "predicted": ["5"]}
        rpc = Mock()
        rpc.header.return_value = {"hash": f"0x{17:064x}"}
        rpc.eth_calls.return_value = ["0x" + "00" * 12 + "cd" * 20, "0x" + "00" * 12 + "ef" * 20]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.json"
            prepare(candidates, path, rpc)
            prepare(dict(candidates, gasUnits=350_000), path, rpc)
            self.assertEqual(json.loads(path.read_text())["gasUnits"], 350_000)
            prepare(candidates, path, rpc)
            self.assertNotIn("gasUnits", json.loads(path.read_text()))
            self.assertEqual(rpc.eth_calls.call_count, 3)
