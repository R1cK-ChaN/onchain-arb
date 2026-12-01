import io
import json
import os
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout
from functools import partial
from pathlib import Path
from unittest.mock import patch

import routing
import snapshot
from snapshot import MONTH, WETH, filter_pools, load_snapshot


def pool(name, token0, token1, reserve0, reserve1, timestamp):
    return dict(address=name, token0=token0, token1=token1, r0=reserve0, r1=reserve1, ts=timestamp)


class FilterTests(unittest.TestCase):
    def test_depth_uses_deepest_recent_weth_market_in_native_units(self):
        now = 2 * MONTH
        pools = [
            pool("A/W", "A", WETH, 10**23, 10**18, now),
            pool("W/A", WETH, "A", 2 * 10**18, 10**24, now),
            pool("W/B", WETH, "B", 10**18, 10**6, now - MONTH),
            pool("A/B", "A", "B", 5 * 10**23, 10**6, now),
            pool("short A", "A", "B", 5 * 10**23 - 1, 10**6, now),
            pool("short B", "A", "B", 5 * 10**23, 10**6 - 1, now),
            pool("old", WETH, "B", 10**25, 1, now - MONTH - 1),
            pool("empty", "C", WETH, 0, 10**20, now),
            pool("short WETH", WETH, "C", 10**18 - 1, 1, now),
            pool("no reference", "B", "C", 10**20, 10**20, now),
        ]
        kept, counts = filter_pools(pools, now)
        self.assertEqual([p["address"] for p in kept], ["A/W", "W/A", "W/B", "A/B"])
        self.assertEqual(counts, dict(empty=1, stale=1, shallow=3, unpriced=1))
        self.assertEqual(len(kept) + sum(counts.values()), len(pools))

    def test_timestamp_wrapping_and_future_time(self):
        now = 2**32 + 3
        p = pool("wrap", WETH, "A", 10**18, 1, 2**32 - 1)
        future = dict(p, address="future", ts=4)
        self.assertEqual(filter_pools([p, future], now)[0], [p])


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.data = Path(temporary.name)
        self.endpoint = "https://rpc.example.org"

    @staticmethod
    def response(result, reply_id=1):
        response = io.BytesIO(json.dumps({"jsonrpc": "2.0", "id": reply_id, "result": result}).encode())
        response.status = 200
        response.headers = {}
        return response

    @staticmethod
    def aggregate(*results):
        heads, tails = [], []
        offset = 32 * len(results)
        for words in results:
            tail = "".join(snapshot.word(n) for n in (1, 64, 32 * len(words), *words))
            heads.append(snapshot.word(offset))
            tails.append(tail)
            offset += len(tail) // 2
        return "0x" + snapshot.word(32) + snapshot.word(len(results)) + "".join(heads + tails)

    def test_finalized_hash_replaces_stale_decoded_cache(self):
        header = {"number": "0x17", "hash": "0x" + "bb" * 32, "timestamp": "0x123"}
        path = self.data / "pools-23.json"
        path.write_text(json.dumps(dict(block=23, hash="0x" + "aa" * 32, timestamp=1, sushi_count=1, pools=[])))
        replies = [header, header, self.aggregate([0]), header]
        with patch("evidence.open_request", side_effect=[self.response(r) for r in replies]) as request, \
                patch("time.sleep"):
            result = load_snapshot(None, self.data, self.endpoint)
        self.assertEqual(json.loads(path.read_text()), result)
        self.assertEqual((result["hash"], result["sushi_count"]), (header["hash"], 0))
        params = [json.loads(call.args[0].data)["params"] for call in request.call_args_list]
        self.assertEqual(params[0], ["finalized", False])
        self.assertEqual(params[1], params[3])
        self.assertEqual(params[1], ["0x17", False])
        self.assertEqual(params[2][-1], "0x17")
        self.assertEqual(load_snapshot(23, self.data, self.endpoint, offline=True), result)

        changed = dict(header, hash="0x" + "cc" * 32)
        replies = [changed, changed, self.aggregate([0]), changed]
        with patch("evidence.open_request", side_effect=[self.response(r) for r in replies]), patch("time.sleep"):
            newer = load_snapshot(None, self.data, self.endpoint)
        self.assertEqual(newer["hash"], changed["hash"])
        with patch("evidence.open_request", side_effect=AssertionError("unexpected RPC")):
            self.assertEqual(load_snapshot(23, self.data, self.endpoint, offline=True), newer)
        for saved_hash in (result["hash"], newer["hash"]):
            self.assertTrue((self.data / "rpc-23" / saved_hash).is_dir())

    def test_address_rejects_nonzero_padding(self):
        with self.assertRaisesRegex(ValueError, "address"):
            snapshot.address("0x" + "ff" * 12 + "11" * 20)
        self.assertEqual(snapshot.address("0x" + "00" * 12 + "11" * 20), "0x" + "11" * 20)
        self.assertEqual(snapshot.address("0x" + snapshot.word(0)), snapshot.ZERO_ADDRESS)

    def test_discovery_rejects_identical_tokens(self):
        one = "0x" + snapshot.word(1)
        weth = "0x" + snapshot.word(WETH)
        zero = "0x" + snapshot.word(0)
        reserves = "0x" + "".join(snapshot.word(n) for n in (100, 100, 123))
        rpc = snapshot.Rpc(self.endpoint, self.data)
        replies = [[one], [one], [weth, weth], [zero], [reserves]]
        with patch.object(rpc, "eth_calls", side_effect=replies) as calls:
            with self.assertRaisesRegex(RuntimeError, "identical"):
                snapshot.read_pools(rpc, 123)
        self.assertEqual(calls.call_count, 3)

    def test_rpc_url_for_pinned_factory_read(self):
        endpoint = "https://eth.drpc.org"
        block = 26527474
        result = "0x" + "".join(snapshot.word(n) for n in (32, 1, 32, 1, 64, 32, 4843))

        def respond(request):
            if request.full_url != endpoint:
                raise urllib.error.HTTPError(request.full_url, 403, "Forbidden", {}, None)
            body = json.loads(request.data)
            self.assertEqual(body["method"], "eth_call")
            self.assertEqual(body["params"][0]["to"], snapshot.MULTICALL3)
            self.assertEqual(body["params"][1], hex(block))
            return self.response(result, body["id"])

        calls = [(snapshot.SUSHISWAP_FACTORY, snapshot.ALL_PAIRS_LENGTH)]
        with patch.dict(os.environ, RPC_URL=endpoint), patch("time.sleep"), \
                patch("evidence.open_request", side_effect=respond):
            count, = snapshot.Rpc(None, self.data).eth_calls(calls, block)
        self.assertEqual(int(count, 16), 4843)

    def test_cli_rpc_url_overrides_environment(self):
        endpoint = "https://rpc.example.org"
        # Stop at the first header request. No snapshot or live network is needed.
        failure = urllib.error.HTTPError(endpoint, 403, "Forbidden", {}, None)

        with patch.dict(os.environ, RPC_URL="https://other.example.org"), \
                patch("sys.argv", ["routing.py", "--block", "23", "--rpc-url", endpoint]), \
                patch.object(routing, "load_snapshot", partial(load_snapshot, data_dir=self.data)), \
                patch("evidence.open_request", side_effect=failure) as request:
            with self.assertRaisesRegex(RuntimeError, "HTTP 403"):
                routing.main()
        self.assertEqual(request.call_args.args[0].full_url, endpoint)

    def test_truncated_multicall_cannot_change_factory_count(self):
        # One successful allPairsLength() call returns the ABI word for 4,843.
        words = (32, 1, 32, 1, 64, 32, 4843)
        reply = "0x" + "".join(snapshot.word(n) for n in words)
        self.assertEqual(snapshot.decode_aggregate3(reply), ["0x" + snapshot.word(4843)])
        for cut in (1, 32, 33):
            with self.subTest(missing_bytes=cut), self.assertRaisesRegex(ValueError, "Truncated"):
                snapshot.decode_aggregate3(reply[:-2 * cut])

    def test_factory_count_requires_a_full_uint256(self):
        # The bytes field itself is complete, but the count contains only 31 bytes.
        words = (32, 1, 32, 1, 64, 31)
        reply = "0x" + "".join(snapshot.word(n) for n in words) + snapshot.word(4843)[:-2] + "00"
        rpc = snapshot.Rpc(self.endpoint, self.data)
        with patch.object(rpc, "call", side_effect=[reply]) as call, patch("time.sleep"):
            with self.assertRaisesRegex(ValueError, "allPairsLength"):
                snapshot.read_pools(rpc, 23)
            call.assert_called_once()

    def test_http_429_respects_retry_after(self):
        for header, delay in (("120", 120), ("Thu, 01 Jan 1970 00:02:00 GMT", 120), ("invalid", 2)):
            with self.subTest(header=header):
                error = urllib.error.HTTPError(snapshot.DEFAULT_RPC_URL, 429, "", {"Retry-After": header}, None)
                reply = self.response("0x17")
                with patch("evidence.open_request", side_effect=[error, reply]) as request, \
                        patch("time.time", return_value=0), patch("time.sleep") as sleep:
                    rpc = snapshot.Rpc(self.endpoint, self.data / f"case-{delay}-{len(header)}")
                    self.assertEqual(rpc.call("eth_blockNumber", []), "0x17")
                sleep.assert_called_once_with(delay)
                self.assertEqual(request.call_args_list[0], request.call_args_list[1])

    def test_rpc_rejects_wrong_response_id(self):
        for reply_id in (999, "1", True, None):
            with self.subTest(reply_id=reply_id):
                with patch("evidence.open_request", return_value=self.response("0x1", reply_id)) as request:
                    with self.assertRaisesRegex(RuntimeError, "response ID"):
                        snapshot.Rpc(self.endpoint, self.data).call("eth_chainId", [])
                self.assertEqual(json.loads(request.call_args.args[0].data)["id"], 1)

    def test_raw_replay_rebuilds_snapshot_and_report(self):
        block = 23
        header = {"number": hex(block), "hash": "0x" + "bb" * 32, "timestamp": "0x123"}
        pair, token = "0x" + "22" * 20, "0x" + "11" * 20
        replies = [
            header, self.aggregate([1]), self.aggregate([pair]), self.aggregate([token], [WETH]),
            self.aggregate([0]), self.aggregate([200, 10**18, 0x123]), header,
        ]
        with patch("evidence.open_request", side_effect=[self.response(r) for r in replies]) as request, \
                patch("time.sleep"):
            online = load_snapshot(block, self.data, self.endpoint)

        self.assertEqual(online["multicall_batches"], 5)
        calls = [json.loads(c.args[0].data) for c in request.call_args_list]
        self.assertEqual([calls[0]["params"], calls[-1]["params"]], [["0x17", False]] * 2)
        self.assertTrue(all(c["params"][-1] == "0x17" for c in calls[1:-1]))
        expected = pool(pair, token, WETH, 200, 10**18, 0x123)
        self.assertEqual(online["pools"], [dict(expected, venue="SushiSwap")])

        online_bytes = (self.data / "pools-23.json").read_bytes()
        (self.data / "pools-23.json").write_text("invalid derived cache")
        with patch("evidence.open_request", side_effect=AssertionError("unexpected RPC")):
            offline = load_snapshot(block, self.data, self.endpoint, offline=True)
            self.assertEqual(load_snapshot(block, self.data, self.endpoint), online)
        self.assertEqual(offline, online)
        expected_report = io.StringIO()
        with redirect_stdout(expected_report):
            routing.report(online, None, True)
        rebuilt = self.data / "rebuilt.json"
        actual_report = io.StringIO()
        args = ["routing.py", "--block", "23", "--offline", "--rpc-url", self.endpoint,
                "--show-trades", "--pools-output", str(rebuilt)]
        with patch("sys.argv", args), redirect_stdout(actual_report), \
                patch.object(routing, "load_snapshot", partial(load_snapshot, data_dir=self.data)), \
                patch("evidence.open_request", side_effect=AssertionError("unexpected RPC")):
            routing.main()
        self.assertEqual(actual_report.getvalue(), expected_report.getvalue())
        self.assertEqual(rebuilt.read_bytes(), online_bytes)
        self.assertIn("5 Multicall3 batches", actual_report.getvalue())

    def test_offline_does_not_accept_legacy_cache_or_select_finalized(self):
        (self.data / "pools-23.json").write_text(json.dumps({"block": 23, "pools": []}))
        with patch("evidence.open_request", side_effect=AssertionError("unexpected RPC")):
            with self.assertRaisesRegex(ValueError, "evidence"):
                load_snapshot(23, self.data, self.endpoint, offline=True)
            with self.assertRaisesRegex(ValueError, "--block"):
                load_snapshot(None, self.data, self.endpoint, offline=True)

    def test_reorganization_leaves_no_snapshot(self):
        header = {"number": "0x17", "hash": "0x" + "ab" * 32, "timestamp": "0x123"}
        changed = dict(header, hash="0x" + "de" * 32, timestamp="0x125")
        replies = [header, self.aggregate([0]), changed]
        with patch("evidence.open_request", side_effect=[self.response(r) for r in replies]), patch("time.sleep"):
            with self.assertRaisesRegex(RuntimeError, "Block 23 changed"):
                load_snapshot(23, self.data, self.endpoint)
        self.assertFalse((self.data / "pools-23.json").exists())
        with patch("evidence.open_request", side_effect=AssertionError("unexpected RPC")):
            with self.assertRaisesRegex(RuntimeError, "Block 23 changed"):
                load_snapshot(23, self.data, self.endpoint, offline=True)


if __name__ == "__main__":
    unittest.main()
