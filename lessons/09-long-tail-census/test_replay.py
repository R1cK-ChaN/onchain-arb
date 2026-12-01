"""Run the census CLI from the HTTP boundary through the candidate export."""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import census
from test_census import BLOCK_HASH, aggregate_reply
from test_rpc_evidence import Response


class CensusReplayTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.data = Path(temporary.name)
        self.header = {"number": "0x7b", "hash": BLOCK_HASH, "timestamp": "0x7b", "baseFeePerGas": "0x1"}

    def run_census(self, candidate_file, *args):
        argv = ["census.py", "--block", "123", "--gas-units", "1", "--evidence-dir", str(self.data),
                "--save", str(candidate_file), *args]
        with (
            patch("sys.argv", argv),
            patch.dict(os.environ, {"RPC_URL": "https://example.invalid"}),
            patch.object(census.time, "sleep"),
            redirect_stdout(io.StringIO()) as output,
        ):
            census.main()
        return output.getvalue()

    def exchange(self, request):
        message = json.loads(request.data)
        if message["method"] == "eth_getBlockByNumber":
            self.assertEqual(message["params"], ["0x7b", False])
            result = self.header
        else:
            self.assertEqual(message["method"], "eth_call")
            call, selector = message["params"]
            self.assertEqual(selector, {"blockHash": BLOCK_HASH})
            self.assertEqual(call["to"], census.MULTICALL3)
            result = next(self.batches)
        body = {"jsonrpc": "2.0", "id": message["id"], "result": result}
        return Response(json.dumps(body).encode())

    def test_rebuilds_report_and_candidates_with_legacy_summary_present(self):
        symbol = int.from_bytes(b"USDC".ljust(32, b"\0"), "big")
        self.batches = iter([
            aggregate_reply((1,)),
            aggregate_reply((0x1111,)),
            aggregate_reply((int(census.USDC, 16),), (int(census.WETH, 16),)),
            aggregate_reply((0x2222,)),
            aggregate_reply((2, 997, 121), (1, 4000, 120)),
            aggregate_reply((symbol,)),
        ])
        online = self.data / "online.json"
        with patch("rpc_evidence.open_request", side_effect=self.exchange) as send:
            report = self.run_census(online)
        self.assertEqual(send.call_count, 7)
        self.assertIn(census.USDC, report)
        self.assertEqual(json.loads(online.read_bytes()), {
            "block": 123, "tokens": [census.USDC], "inputs": ["1000"], "predicted": ["996"],
        })

        # Install an incompatible pre-evidence summary beside the new capture.
        (self.data / "candidates.json").write_text('{"block":0,"tokens":[]}')
        replay = self.data / "offline.json"
        with patch("rpc_evidence.open_request", side_effect=AssertionError("offline network request")):
            self.assertEqual(self.run_census(replay, "--offline"), report)
        self.assertEqual(replay.read_bytes(), online.read_bytes())

    def test_rechecks_header_height_offline(self):
        self.header["number"] = "0x7c"
        output = self.data / "candidates.json"
        with (
            patch("rpc_evidence.open_request", side_effect=self.exchange) as send,
            self.assertRaises((ValueError, RuntimeError)) as online,
        ):
            self.run_census(output)
        send.assert_called_once()
        with (
            patch("rpc_evidence.open_request", side_effect=AssertionError("offline network request")),
            self.assertRaises(type(online.exception)) as replay,
        ):
            self.run_census(output, "--offline")
        self.assertEqual(str(replay.exception), str(online.exception))
        self.assertFalse(output.exists())
