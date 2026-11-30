"""Offline check for balance snapshots at adjacent block boundaries."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from payments import MULTICALL3, read_window


class WindowTest(unittest.TestCase):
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
