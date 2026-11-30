"""Offline checks for the balance snapshots and the reported window."""

import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from figures import PRIORITY_WEI, RESIDUAL_WEI
from payments import MULTICALL3, eth, read_window


class WindowTest(unittest.TestCase):
    def test_report_distinguishes_tips_only_difference_from_adjusted_residual(self):
        # Sums in wei from blocks 26527910..26527999.
        balance_change = 1_691_281_075_394_597_161
        withdrawals = 0
        recipient_fees = 1_197_481_050_077_939
        outgoing_value = 1_785_625_027_757_059_582
        less_tips = balance_change - PRIORITY_WEI
        adjusted = less_tips - withdrawals + recipient_fees + outgoing_value
        self.assertEqual(adjusted, RESIDUAL_WEI)

        for filename, heading in (("README.md", "Reading the result"),
                                  ("README.zh.md", "如何解读结果")):
            with self.subTest(filename=filename):
                report = Path(__file__).with_name(filename).read_text(encoding="utf-8")
                reading = report.split("## " + heading + "\n", 1)[1].split("\n## ", 1)[0]
                amounts = re.findall(r"([+-]?\d+\.\d+)\s+ETH", reading.replace("−", "-"))
                self.assertIn(eth(less_tips), amounts)
                self.assertIn(eth(adjusted), amounts)

    def test_shared_state_is_batched_and_the_window_replays_offline(self):
        miner_a, miner_b = "0x" + "11" * 20, "0x" + "22" * 20
        first = {"number": "0x1", "parentHash": "h0", "hash": "h1",
                 "miner": miner_b, "transactions": []}
        last = {"number": "0x2", "parentHash": "h1", "hash": "h2",
                "miner": miner_a, "transactions": []}

        def reply(*words):
            return "0x" + "".join(f"{word:064x}" for word in words)

        # At h1 both recipients are read, sorted by address: A=22, B=33.
        rpc = Mock()
        rpc.call.side_effect = [
            first, last,
            reply(32, 1, 32, 1, 64, 32, 11),
            reply(32, 2, 64, 192, 1, 64, 32, 22, 1, 64, 32, 33),
            reply(32, 1, 32, 1, 64, 32, 44),
            [], [],
        ]
        with tempfile.TemporaryDirectory() as directory:
            rows = read_window(rpc, 1, 2, Path(directory))
            self.assertEqual([row[2:] for row in rows], [[11, 33], [22, 44]])
            for call, state in zip(rpc.call.call_args_list[2:5], ("h0", "h1", "h2")):
                method, (request, block_id) = call.args
                self.assertEqual((method, request["to"], block_id),
                                 ("eth_call", MULTICALL3, {"blockHash": state}))
            calldata = rpc.call.call_args_list[3].args[1][0]["data"]
            self.assertLess(calldata.index(miner_a[2:]), calldata.index(miner_b[2:]))
            offline = Mock()
            self.assertEqual(read_window(offline, 1, 2, Path(directory)), rows)
            offline.call.assert_not_called()
