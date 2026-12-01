"""Small fixtures for the published census source and pinned batch reads."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import census_evidence as census
from rpc_evidence import Evidence, PUBLIC_RPC


class CensusEvidenceTest(unittest.TestCase):
    def test_verified_source_survives_offline_without_git(self):
        script = b"ROUND_TRIP_GAS = 123\n"
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            census.SHA256, {"fixture": hashlib.sha256(script).hexdigest()}
        ):
            data = Path(tmp)
            with patch.object(census.subprocess, "check_output", return_value=script) as git:
                online = census.source_module(data, "fixture", offline=False)
                git.assert_called_once()
            with patch.object(census.subprocess, "check_output", side_effect=AssertionError):
                offline = census.source_module(data, "fixture", offline=True)
                self.assertEqual(offline.ROUND_TRIP_GAS, online.ROUND_TRIP_GAS)
                (data / "census/sources/fixture.py").write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "source digest"):
                    census.source_module(data, "fixture", offline=True)

    def test_census_rebuild_checks_each_subcall_online_and_offline(self):
        # One pool lookup succeeds and one reserve tuple comes back truncated.
        source = SimpleNamespace(
            CALLS_PER_REQUEST=1, PAUSE=0, MULTICALL3="multicall", GET_RESERVES="reserves",
            encode_aggregate3=json.dumps, decode_aggregate3=json.loads,
        )
        word = "0x" + "0" * 64
        for cached in (False, True):
            with self.subTest(cached=cached):
                rpc = Mock()
                rpc.http_count = 0
                def call(method, params):
                    if not cached:
                        rpc.http_count += 1
                    return json.dumps([word])
                rpc.call.side_effect = call
                reads = census.PoolReads(source, rpc, 42)
                with patch.object(census.time, "sleep") as pause:
                    with self.assertRaisesRegex(ValueError, "incomplete reserves"):
                        reads.eth_calls([("factory", "lookup"), ("pool", "reserves")], 42)
                    self.assertEqual(pause.call_count, int(not cached))
                self.assertEqual(
                    [call.args[1][1] for call in rpc.call.call_args_list], ["0x2a", "0x2a"]
                )
                with self.assertRaisesRegex(ValueError, "changed block"):
                    reads.eth_calls([], 43)

    def test_census_requires_its_pinned_header(self):
        rpc = Mock()
        rpc.header.return_value = {"number": "0x29"}
        with self.assertRaisesRegex(ValueError, "header changed block"):
            census.rebuild(Mock(), rpc, 42)

    def test_saved_requests_rebuild_candidate_and_summary_bytes(self):
        block = 42
        token = "0x" + "12" * 20
        source = SimpleNamespace(
            CALLS_PER_REQUEST=300, PAUSE=0, ROUND_TRIP_GAS=3, MULTICALL3=token,
            GET_RESERVES="0x0902f1ac", encode_aggregate3=lambda calls: "0x1234",
            decode_aggregate3=lambda result: [result],
        )

        def discover(reader, number):
            result, = reader.eth_calls([(token, source.GET_RESERVES)], number)
            reserves = [int(result[2 + i:66 + i], 16) for i in (0, 64, 128)]
            return {"on_both": 1}, [
                {"token": token, "sushi_reserves": reserves, "uni_reserves": reserves}
            ]

        source.census = discover
        source.measure_pair = lambda sushi, uni, now, gas: {"profit": sushi[1] - gas}
        source.candidates = lambda rows, number: {
            "block": number, "tokens": [rows[0]["token"]], "inputs": ["1"],
            "predicted": [str(rows[0]["profit"])],
        }
        header = {"number": "0x2a", "hash": "0x" + "ab" * 32,
                  "timestamp": "0x15", "baseFeePerGas": "0x2"}
        replies = [header, "0x" + "".join(f"{n:064x}" for n in (400, 106, 12))]

        def post(payload):
            request = json.loads(payload)
            body = json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": replies.pop(0)})
            return 200, None, body.encode()

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(census.SAMPLES, {"fixture": (block, census.SINGLE_INPUT)}),
            patch.object(census, "source_module", return_value=source),
        ):
            data = Path(tmp)
            with patch.object(Evidence, "_post", side_effect=post) as online:
                summary = census.run(data, "fixture", PUBLIC_RPC, offline=False)
            self.assertEqual(online.call_count, 2)
            self.assertEqual(summary["quoted_gain_wei"], 100)
            with patch.object(Evidence, "_post", side_effect=AssertionError):
                census.run(data, "fixture", PUBLIC_RPC, offline=True)
            for name in ("candidates.json", "summary.json"):
                self.assertEqual((data / "census/fixture" / name).read_bytes(),
                                 (data / "census-replay/fixture" / name).read_bytes())


if __name__ == "__main__":
    unittest.main()
