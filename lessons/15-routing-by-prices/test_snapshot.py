import io
import json
import os
import tempfile
import unittest
import urllib.error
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
    def test_rpc_url_for_pinned_factory_read(self):
        endpoint = "https://eth.drpc.org"
        block = 26527474
        result = "0x" + "".join(snapshot.word(n) for n in (32, 1, 32, 1, 64, 32, 4843))

        def respond(request, timeout):
            if request.full_url != endpoint:
                raise urllib.error.HTTPError(request.full_url, 403, "Forbidden", {}, None)
            body = json.loads(request.data)
            self.assertEqual(body["method"], "eth_call")
            self.assertEqual(body["params"][0]["to"], snapshot.MULTICALL3)
            self.assertEqual(body["params"][1], hex(block))
            return io.BytesIO(json.dumps({"result": result}).encode())

        calls = [(snapshot.SUSHISWAP_FACTORY, snapshot.ALL_PAIRS_LENGTH)]
        with patch.dict(os.environ, RPC_URL=endpoint), patch("time.sleep"), \
                patch("urllib.request.urlopen", side_effect=respond):
            count, = snapshot.Rpc().eth_calls(calls, block)
        self.assertEqual(int(count, 16), 4843)

    def test_cli_rpc_url_overrides_environment(self):
        endpoint = "https://rpc.example.org"
        # Stop at the first header request. No snapshot or live network is needed.
        failure = urllib.error.HTTPError(endpoint, 403, "Forbidden", {}, None)
        with patch.dict(os.environ, RPC_URL="https://other.example.org"), \
                patch("sys.argv", ["routing.py", "--rpc-url", endpoint]), \
                patch("urllib.request.urlopen", side_effect=failure) as request:
            with self.assertRaises(urllib.error.HTTPError):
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
        rpc = snapshot.Rpc()
        with patch.object(rpc, "call", side_effect=[reply]) as call, patch("time.sleep"):
            with self.assertRaisesRegex(ValueError, "allPairsLength"):
                snapshot.read_pools(rpc, 23)
            call.assert_called_once()

    def test_http_429_respects_retry_after(self):
        error = urllib.error.HTTPError(snapshot.DEFAULT_RPC_URL, 429, "rate limit", {"Retry-After": "7"}, None)
        reply = io.BytesIO(b'{"jsonrpc":"2.0","id":1,"result":"0x17"}')
        with patch("urllib.request.urlopen", side_effect=[error, reply]) as request, \
                patch("time.sleep") as sleep:
            self.assertEqual(snapshot.Rpc().call("eth_blockNumber", []), "0x17")
        sleep.assert_called_once_with(7)
        self.assertEqual(request.call_count, 2)

    def test_load_verifies_header_and_reuses_cache_offline(self):
        header = {"number": "0x17", "hash": "0xabc", "timestamp": "0x123"}
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            with patch.object(snapshot.Rpc, "call", return_value=header) as rpc, \
                    patch.object(snapshot, "read_pools", return_value=(0, [])) as read:
                result = load_snapshot(None, data_dir)
                self.assertEqual(read.call_args.args[1], 23)
                self.assertEqual(result["timestamp"], 0x123)
                self.assertEqual([c.args[1] for c in rpc.call_args_list],
                                 [["finalized", False], ["0x17", False], ["0x17", False]])
            with patch.object(snapshot.Rpc, "call", side_effect=AssertionError("unexpected RPC")):
                self.assertEqual(load_snapshot(23, data_dir), result)

    def test_reorganization_leaves_no_snapshot(self):
        headers = [
            {"number": "0x17", "hash": "0xabc", "timestamp": "0x123"},
            {"number": "0x17", "hash": "0xdef", "timestamp": "0x125"},
        ]
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            with patch.object(snapshot.Rpc, "call", side_effect=headers), \
                    patch.object(snapshot, "read_pools", return_value=(0, [])):
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    load_snapshot(23, data_dir)
            self.assertEqual(list(data_dir.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
