"""Offline checks for the pinned public reads used by the replay."""

import io
import json
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import replay


def word(value):
    return f"{value:064x}"


def sync(block, usdc, weth):
    return {
        "blockNumber": hex(block), "blockHash": f"0x{block:064x}", "logIndex": "0x2",
        "transactionIndex": "0x1", "transactionHash": f"0x{block + 10:064x}",
        "address": replay.POOLS[replay.UNI], "topics": [replay.SYNC_TOPIC],
        "data": "0x" + word(usdc) + word(weth),
    }


def response(result=None, *, reply_id=1, error=None):
    payload = {"result": result} if error is None else {"error": error}
    return io.BytesIO(json.dumps({"jsonrpc": "2.0", "id": reply_id, **payload}).encode())


class RpcTest(unittest.TestCase):
    def test_missing_intermediate_sync_stops_the_report(self):
        parent = {pool: (1000, 1000) for pool in replay.POOLS}
        logs = [sync(11, 1200, 1000), sync(12, 1200, 1200)]
        for stream, expected in ((logs, (1, 1)), (logs[1:], (0, 0))):
            rpc = Mock()
            rpc.call.return_value = stream
            events = replay.read_events(rpc, 11, 12, 2)
            gaps, excursions = replay.replay(events, parent, 11)
            self.assertEqual((len(excursions), replay.time_weighted_quantiles(gaps, 12)[-1]), expected)

        primary, secondary = "https://primary.invalid", "https://secondary.invalid"

        def call(client, method, params):
            if method == "eth_getLogs":
                return {primary: logs[1:], secondary: logs}[client.url]
            self.assertEqual(method, "eth_getBlockByNumber")
            return {"timestamp": "0x0"}

        with (
            patch.dict("os.environ", {"RPC_URL": primary, "CHECK_RPC_URL": secondary}),
            patch("sys.argv", ["replay.py", "--to-block", "12", "--blocks", "2"]),
            patch.object(replay, "parent_reserves", return_value=parent),
            patch.object(replay.Rpc, "call", call),
            redirect_stdout(io.StringIO()),
            self.assertRaisesRegex(RuntimeError, "disagree"),
        ):
            replay.main()

    @patch("urllib.request.urlopen")
    def test_log_check_reuses_separate_caches_and_compares_reserves(self, urlopen):
        logs = [sync(11, 1200, 1000), sync(12, 1200, 1200)]
        changed = [sync(11, 1000, 1000), logs[1]]
        for secondary_logs in (logs[::-1], changed):
            with self.subTest(secondary=secondary_logs), tempfile.TemporaryDirectory() as directory:
                primary = replay.Rpc("https://primary.invalid", Path(directory))
                secondary = replay.Rpc("https://secondary.invalid", Path(directory))
                urlopen.side_effect = [response(logs), response(secondary_logs)]
                replay.read_events(primary, 11, 12, 2)
                for _ in range(2):
                    if secondary_logs == changed:
                        with self.assertRaisesRegex(RuntimeError, "disagree"):
                            replay.fetch_events(primary, secondary, 11, 12, 2)
                    else:
                        rows = replay.fetch_events(primary, secondary, 11, 12, 2)
                        self.assertEqual([row["block"] for row in rows], [11, 12])
                self.assertEqual([args.args[0].full_url for args in urlopen.call_args_list],
                                 [primary.url, secondary.url])
                urlopen.reset_mock()

    def test_log_check_rejects_a_second_url_on_the_same_host(self):
        primary = Mock(url="https://primary.invalid")
        secondary = Mock(url="https://PRIMARY.invalid/")
        with self.assertRaisesRegex(ValueError, "different log providers"):
            replay.fetch_events(primary, secondary, 11, 12, 2)
        primary.call.assert_not_called()
        secondary.call.assert_not_called()

    @patch("urllib.request.urlopen")
    def test_repeated_pinned_headers_are_read_from_disk(self, urlopen):
        urlopen.return_value = response({"number": "0x7"})
        with tempfile.TemporaryDirectory() as directory:
            for _ in range(2):
                rpc = replay.Rpc("https://example.invalid", Path(directory))
                self.assertEqual(rpc.call("eth_getBlockByNumber", ["0x7", False]), {"number": "0x7"})
        urlopen.assert_called_once()

    @patch("urllib.request.urlopen")
    def test_finalized_head_is_read_again(self, urlopen):
        urlopen.side_effect = [response({"number": "0x8"}), response({"number": "0x9"}, reply_id=2)]
        with tempfile.TemporaryDirectory() as directory:
            rpc = replay.Rpc("https://example.invalid", Path(directory))
            for number in ("0x8", "0x9"):
                self.assertEqual(rpc.call("eth_getBlockByNumber", ["finalized", False])["number"], number)

    @patch("time.sleep")
    @patch("urllib.request.urlopen")
    def test_http_429_honors_retry_after(self, urlopen, sleep):
        for header, seconds in (
            ("120", 120), ("Thu, 01 Jan 1970 00:02:00 GMT", 120),
            ("Thu, 01 Jan 1970 00:00:00 GMT", 5), ("invalid", 5), (None, 5),
        ):
            with self.subTest(header=header), tempfile.TemporaryDirectory() as directory:
                headers = {"Retry-After": header} if header else {}
                urlopen.side_effect = [
                    urllib.error.HTTPError("https://example.invalid", 429, "Too Many Requests", headers, io.BytesIO()),
                    response([]),
                ]
                rpc = replay.Rpc("https://example.invalid", Path(directory))
                with patch("time.time", return_value=0):
                    self.assertEqual(replay.read_events(rpc, 7, 7, 1), [])
                sleep.assert_called_once_with(seconds)
            sleep.reset_mock()

    @patch("urllib.request.urlopen")
    def test_rpc_rejects_a_reply_for_another_request(self, urlopen):
        rpc = replay.Rpc("https://example.invalid")
        urlopen.side_effect = [response("0x1", reply_id=999), response("0x1", reply_id=1)]
        for request_id in (1, 2):
            with self.subTest(request_id=request_id):
                with self.assertRaisesRegex(RuntimeError, "id"):
                    rpc.call("eth_chainId", [])
                self.assertEqual(json.loads(urlopen.call_args.args[0].data)["id"], request_id)

    @patch("time.sleep")
    @patch("urllib.request.urlopen")
    def test_rpc_429_retries_before_returning_the_result(self, urlopen, sleep):
        urlopen.side_effect = [response(error={"code": 429, "message": "busy"}), response("0x1")]
        rpc = replay.Rpc("https://example.invalid")
        self.assertEqual(rpc.call("eth_chainId", []), "0x1")
        sleep.assert_called_once_with(5)
        self.assertEqual(urlopen.call_count, 2)

    @patch("time.sleep")
    @patch("urllib.request.urlopen")
    def test_rpc_retries_stop_at_the_attempt_limit(self, urlopen, sleep):
        error = {"code": -32000, "message": "too many requests"}
        urlopen.side_effect = [response(error=error) for _ in range(4)]
        with self.assertRaisesRegex(RuntimeError, "too many requests"):
            replay.Rpc("https://example.invalid").call("eth_chainId", [])
        self.assertEqual([args.args[0] for args in sleep.call_args_list], [5, 10, 20])
        self.assertEqual(urlopen.call_count, 4)

    @patch("time.sleep")
    @patch("urllib.request.urlopen")
    def test_rpc_other_errors_fail_immediately(self, urlopen, sleep):
        error = {"code": -32602, "message": "invalid parameter", "data": "0x429"}
        urlopen.side_effect = [response(error=error) for _ in range(4)]
        with self.assertRaisesRegex(RuntimeError, "invalid parameter"):
            replay.Rpc("https://example.invalid").call("eth_chainId", [])
        sleep.assert_not_called()
        urlopen.assert_called_once()

    def test_reserves_of_both_pools_are_read_at_one_parent_block(self):
        def reserves(usdc, weth):
            return "".join(word(n) for n in (1, 64, 96, usdc, weth, 99))

        rpc = Mock()
        heads = "".join(word(n) for n in (32, 2, 64, 256))
        rpc.call.return_value = "0x" + heads + reserves(3, 4) + reserves(5, 6)
        self.assertEqual(replay.parent_reserves(rpc, 42), {replay.UNI: (3, 4), replay.SUSHI: (5, 6)})
        rpc.call.assert_called_once()
        method, (call, block) = rpc.call.call_args.args
        self.assertEqual((method, block), ("eth_call", "0x2a"))
        self.assertEqual(call["to"].lower(), "0xca11bde05977b3631167028862be2a173976ca11")
        self.assertTrue(call["data"].startswith("0x82ad56cb"))
        for address in replay.POOLS.values():
            self.assertIn(address[2:], call["data"])
        self.assertEqual(call["data"].count("0902f1ac"), 2)

    def test_each_log_chunk_filters_both_pool_addresses(self):
        primary = Mock(url="https://primary.invalid")
        secondary = Mock(url="https://secondary.invalid")
        primary.call.return_value = secondary.call.return_value = []
        replay.fetch_events(primary, secondary, 7, 207, 200)
        for rpc, bounds in ((primary, [(7, 206), (207, 207)]),
                            (secondary, [(7, 106), (107, 206), (207, 207)])):
            expected = [
                {"fromBlock": hex(low), "toBlock": hex(high), "address": list(replay.POOLS.values()),
                 "topics": [replay.SYNC_TOPIC]}
                for low, high in bounds
            ]
            self.assertEqual([args.args for args in rpc.call.call_args_list],
                             [("eth_getLogs", [query]) for query in expected])
