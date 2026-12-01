"""Offline checks for the pinned public reads used by the replay."""

import hashlib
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
    return http_body(json.dumps({"jsonrpc": "2.0", "id": reply_id, **payload}).encode())


def http_body(body):
    response = io.BytesIO(body)
    response.status = 200
    response.headers = {}
    return response


class RpcTest(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_whole_report_replays_from_raw_files_and_rechecks_receipts(self):
        logs = [sync(11, 1200, 1000), sync(12, 1000, 1000)]
        params = ["replay.py", "--to-block", "12", "--blocks", "2"]
        exchanges = []
        primary, check = "https://primary.invalid", "https://check.invalid"

        def serve(post, timeout):
            request = json.loads(post.data)
            method, args = request["method"], request["params"]
            exchanges.append((post.full_url, method))
            if method == "eth_call":
                self.assertEqual(args[1], "0xa")
                pair = [1, 64, 96, 1000, 1000, 0]
                result = "0x" + "".join(map(word, [32, 2, 64, 256] + pair + pair))
            elif method == "eth_getLogs":
                result = logs
            elif method == "eth_getBlockByNumber":
                block = int(args[0], 16)
                result = {"number": args[0], "hash": f"0x{block:064x}",
                          "timestamp": hex(block * 12), "baseFeePerGas": "0x1"}
            else:
                self.assertEqual(method, "eth_getTransactionReceipt")
                event = next(log for log in logs if log["transactionHash"] == args[0])
                result = {"transactionHash": args[0], "blockHash": event["blockHash"], "type": "0x2",
                          "from": "sender", "to": "pool", "logs": [], "gasUsed": "0x5208",
                          "effectiveGasPrice": "0x2"}
            return response(result, reply_id=request["id"])

        def run(*extra):
            output = io.StringIO()
            with patch("sys.argv", params + list(extra)), redirect_stdout(output):
                status = replay.main()
            return status, output.getvalue()

        rpc_class = replay.Rpc
        self.enterContext(patch.object(replay, "Rpc", side_effect=lambda url, offline:
                                       rpc_class(url, self.directory, offline=offline)))
        self.enterContext(patch.dict("os.environ", {"RPC_URL": primary, "STATE_RPC_URL": check,
                                                   "CHECK_RPC_URL": check}))
        with patch("urllib.request.urlopen", side_effect=serve):
            online = run()
        self.assertEqual(online[0], 0)
        self.assertIn("2 were type 2 with no blob fee", online[1])
        self.assertCountEqual(exchanges, [(check, "eth_call"), (check, "eth_getLogs"), (primary, "eth_getLogs")]
                              + 2 * [(primary, "eth_getBlockByNumber"), (primary, "eth_getTransactionReceipt")])
        with patch("urllib.request.urlopen", side_effect=AssertionError("offline HTTP request")):
            self.assertEqual(run("--offline"), online)
            for path in self.directory.rglob("request.json"):
                record = json.loads(path.read_bytes())
                if record["request"]["method"] == "eth_getTransactionReceipt":
                    body = path.parent / record["attempts"][-1]["body"]
                    envelope = json.loads(body.read_bytes())
                    envelope["result"]["transactionHash"] = "wrong"
                    body.write_text(json.dumps(envelope))
                    break
            status, output = run("--offline")
            self.assertNotEqual(status, 0)
            self.assertIn("receipt transaction hash does not match", output)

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
            self.assertEqual(len(list(Path(directory).rglob("request.json"))), 2)
            offline = replay.Rpc(rpc.url, Path(directory), offline=True)
            self.assertEqual(offline.call("eth_getBlockByNumber", ["finalized", False])["number"], "0x9")
            self.assertEqual(urlopen.call_count, 2)

    @patch("time.sleep")
    @patch("urllib.request.urlopen")
    def test_raw_bodies_and_retry_history_replay_without_http(self, urlopen, sleep):
        url = "https://example.invalid"
        method, params = "eth_getBlockByNumber", ["0x7", False]
        rpc_error = b'{"id":1,"error":{"code":429,"message":"busy"}}'
        success = b'{ "jsonrpc": "2.0", "id": 1, "result": {"number": "0x7"} }\r\n'
        urlopen.side_effect = [
            urllib.error.HTTPError(url, 429, "Too Many Requests", {"Retry-After": "12"},
                                   io.BytesIO(b"busy!\xff")),
            http_body(rpc_error),
            http_body(success),
        ]
        online = replay.Rpc(url, self.directory)
        self.assertEqual(online.call(method, params), {"number": "0x7"})
        self.assertEqual(online.network_requests, 3)
        self.assertEqual([args.args[0] for args in sleep.call_args_list], [12, 10])
        path, = self.directory.rglob("request.json")
        record = json.loads(path.read_bytes())
        self.assertTrue(record["complete"])
        self.assertEqual(record["provider"], "example.invalid")
        self.assertEqual(record["request"], json.loads(urlopen.call_args.args[0].data))
        self.assertEqual(record["attempts"], [
            {"number": 1, "http_status": 429, "retry_after": "12", "body": "1.body"},
            {"number": 2, "http_status": 200, "retry_after": None, "body": "2.body"},
            {"number": 3, "http_status": 200, "retry_after": None, "body": "3.body"},
        ])
        bodies = [path.parent / a["body"] for a in record["attempts"]]
        self.assertEqual([p.read_bytes() for p in bodies], [b"busy!\xff", rpc_error, success])

        urlopen.reset_mock()
        urlopen.side_effect = AssertionError("attempted network access during replay")
        sleep.reset_mock()
        offline = replay.Rpc(url, self.directory, offline=True)
        self.assertEqual(offline.call(method, params), {"number": "0x7"})
        self.assertEqual(offline.network_requests, 0)
        bodies[1].write_bytes(rpc_error.replace(b'"id":1', b'"id":9'))
        with self.assertRaisesRegex(RuntimeError, "expected reply id 1"):
            offline.call(method, params)
        urlopen.assert_not_called()
        sleep.assert_not_called()

    @patch("urllib.request.urlopen")
    def test_saved_response_id_and_request_are_rechecked_on_cache_hits(self, urlopen):
        url, method, params = "https://example.invalid", "eth_getBlockByNumber", ["0x7", False]
        raw = b'{"id":1,"result":{"number":"0x7"}}'
        urlopen.return_value = http_body(raw)
        replay.Rpc(url, self.directory).call(method, params)
        path, = self.directory.rglob("request.json")
        body = path.parent / "1.body"
        body.write_bytes(raw.replace(b'"id":1', b'"id":true'))
        for offline in (False, True):
            with self.assertRaisesRegex(RuntimeError, "expected reply id 1"):
                replay.Rpc(url, self.directory, offline=offline).call(method, params)
        body.write_bytes(raw)
        record = json.loads(path.read_bytes())
        record["request"]["params"][0] = "0x8"
        path.write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError, "does not match"):
            replay.Rpc(url, self.directory, offline=True).call(method, params)
        urlopen.assert_called_once()

    @patch("urllib.request.urlopen")
    def test_legacy_result_only_cache_cannot_supply_a_reply(self, urlopen):
        url, method, params = "https://example.invalid", "eth_getBlockByNumber", ["0x7", False]
        key = json.dumps([url, method, params], sort_keys=True).encode()
        legacy = self.directory / f"{method}-{hashlib.sha256(key).hexdigest()}.json"
        legacy.write_text('{"number":"0x8"}')
        with self.assertRaisesRegex(RuntimeError, "Missing complete offline evidence"):
            replay.Rpc(url, self.directory, offline=True).call(method, params)
        urlopen.assert_not_called()
        urlopen.return_value = response({"number": "0x7"})
        self.assertEqual(replay.Rpc(url, self.directory).call(method, params)["number"], "0x7")
        urlopen.assert_called_once()

    @patch("time.sleep", side_effect=KeyboardInterrupt)
    @patch("urllib.request.urlopen")
    def test_resume_reuses_completed_pages_and_keeps_interrupted_retry(self, urlopen, sleep):
        url = "https://example.invalid"
        busy = response(error={"code": 429}, reply_id=2)
        urlopen.side_effect = [response([sync(11, 10, 11)]), busy, response([sync(12, 13, 14)])]
        online = replay.Rpc(url, self.directory)
        with self.assertRaises(KeyboardInterrupt):
            replay.read_events(online, 11, 12, 1)
        self.assertEqual(online.network_requests, 2)
        with self.assertRaisesRegex(RuntimeError, "Missing complete offline evidence"):
            replay.read_events(replay.Rpc(url, self.directory, offline=True), 11, 12, 1)
        resumed = replay.Rpc(url, self.directory)
        rows = replay.read_events(resumed, 11, 12, 1)
        self.assertEqual([row["block"] for row in rows], [11, 12])
        self.assertEqual(resumed.network_requests, 1)
        records = [json.loads(p.read_bytes()) for p in self.directory.rglob("request.json")]
        self.assertEqual(sorted(record["complete"] for record in records), [False, True, True])
        self.assertEqual(sum(len(record["attempts"]) for record in records), 3)
        self.assertEqual(replay.read_events(replay.Rpc(url, self.directory, offline=True), 11, 12, 1), rows)
        self.assertEqual(urlopen.call_count, 3)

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
        rpc = replay.Rpc("https://example.invalid", self.directory)
        urlopen.side_effect = [response("0x1", reply_id=999), response("0x1", reply_id=1)]
        for request_id in (1, 2):
            with self.subTest(request_id=request_id):
                with self.assertRaisesRegex(RuntimeError, "id"):
                    rpc.call("eth_chainId", [])
                self.assertEqual(json.loads(urlopen.call_args.args[0].data)["id"], request_id)
        paths = sorted(self.directory.rglob("request.json"))
        self.assertEqual(len(paths), 2)
        for path, expected_id, returned_id in zip(paths, (1, 2), (999, 1)):
            record = json.loads(path.read_bytes())
            self.assertFalse(record["complete"])
            self.assertEqual(record["request"]["id"], expected_id)
            self.assertEqual(json.loads((path.parent / "1.body").read_bytes())["id"], returned_id)

    @patch("time.sleep")
    @patch("urllib.request.urlopen")
    def test_rpc_429_retries_before_returning_the_result(self, urlopen, sleep):
        urlopen.side_effect = [response(error={"code": 429, "message": "busy"}), response("0x1")]
        rpc = replay.Rpc("https://example.invalid", self.directory)
        self.assertEqual(rpc.call("eth_chainId", []), "0x1")
        sleep.assert_called_once_with(5)
        self.assertEqual(urlopen.call_count, 2)

    @patch("time.sleep")
    @patch("urllib.request.urlopen")
    def test_rpc_retries_stop_at_the_attempt_limit(self, urlopen, sleep):
        error = {"code": -32000, "message": "too many requests"}
        urlopen.side_effect = [response(error=error) for _ in range(4)]
        with self.assertRaisesRegex(RuntimeError, "too many requests"):
            replay.Rpc("https://example.invalid", self.directory).call("eth_chainId", [])
        self.assertEqual([args.args[0] for args in sleep.call_args_list], [5, 10, 20])
        self.assertEqual(urlopen.call_count, 4)

    @patch("time.sleep")
    @patch("urllib.request.urlopen")
    def test_rpc_other_errors_fail_immediately(self, urlopen, sleep):
        error = {"code": -32602, "message": "invalid parameter", "data": "0x429"}
        urlopen.side_effect = [response(error=error) for _ in range(4)]
        with self.assertRaisesRegex(RuntimeError, "invalid parameter"):
            replay.Rpc("https://example.invalid", self.directory).call("eth_chainId", [])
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
