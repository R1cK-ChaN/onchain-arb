"""Offline checks for RPC response matching and rate limits."""

import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError

import markout


def response(request_id, **fields):
    return io.BytesIO(json.dumps({"jsonrpc": "2.0", "id": request_id, **fields}).encode())


class TransportTest(unittest.TestCase):
    def setUp(self):
        self.rpc = markout.Rpc("https://rpc.invalid")
        self.endpoint = self.enterContext(patch.object(markout.urllib.request, "urlopen"))
        self.sleep = self.enterContext(patch.object(markout.time, "sleep"))

    def test_rejects_another_rpc_id(self):
        self.endpoint.return_value = response(999, result="0x1")
        with self.assertRaisesRegex(RuntimeError, "ID"):
            self.rpc.call("eth_chainId", [])
        request = self.endpoint.call_args.args[0]
        self.assertEqual(json.loads(request.data)["id"], 1)
        self.sleep.assert_not_called()

    def test_retries_rpc_429_until_success(self):
        self.endpoint.side_effect = [
            response(1, error={"code": 429, "message": "busy"}),
            response(1, result="0x1"),
        ]
        self.assertEqual(self.rpc.call("eth_chainId", []), "0x1")
        self.sleep.assert_called_once_with(1)
        self.assertEqual(self.endpoint.call_count, 2)

    def test_other_rpc_errors_fail_without_retry(self):
        error = {"code": -32602, "message": "invalid block 429"}
        self.endpoint.side_effect = [response(1, error=error)]
        with self.assertRaisesRegex(RuntimeError, "invalid block 429"):
            self.rpc.call("eth_getBlockByNumber", ["0x1ad", False])
        self.sleep.assert_not_called()

    def test_log_cache_separates_sources_and_filters(self):
        query = {"fromBlock": "0xa", "toBlock": "0xb", "address": markout.POOL,
                 "topics": [[markout.SYNC_TOPIC, markout.SWAP_TOPIC]]}
        for url, changes in [
            ("https://other.invalid", {}),
            (self.rpc.url, {"address": "0x" + "1" * 40}),
            (self.rpc.url, {"topics": [[markout.SYNC_TOPIC]]}),
        ]:
            with self.subTest(url=url, changes=changes), TemporaryDirectory() as directory:
                first, second = markout.Rpc(self.rpc.url), markout.Rpc(url)
                original, changed = [{"logIndex": "0x1"}], [{"logIndex": "0x2"}]
                other_query = {**query, **changes}
                self.endpoint.side_effect = [response(1, result=original), response(1, result=changed)]
                with patch.object(markout, "DATA_DIR", Path(directory)):
                    self.assertEqual(first.call("eth_getLogs", [query]), original)
                    self.assertEqual(second.call("eth_getLogs", [other_query]), changed)
                    self.assertEqual(first.call("eth_getLogs", [dict(reversed(query.items()))]), original)
                    self.assertEqual(second.call("eth_getLogs", [other_query]), changed)

    def test_log_cache_ignores_legacy_range_only_pages(self):
        cache = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(markout, "DATA_DIR", cache))
        legacy = cache / "usdc-weth-sync-swap-0xa-0xb.json"
        legacy.write_text(json.dumps({"result": [{"logIndex": "0x1"}]}))
        self.endpoint.return_value = response(1, result=[{"logIndex": "0x2"}])
        self.assertEqual(self.rpc.call("eth_getLogs", [{"fromBlock": "0xa", "toBlock": "0xb"}]),
                         [{"logIndex": "0x2"}])
        self.endpoint.assert_called_once()

    def test_only_matched_log_replies_are_saved_for_replay(self):
        cache = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(markout, "DATA_DIR", cache))
        params = [{"fromBlock": "0x7b", "toBlock": "0x7b"}]
        self.endpoint.side_effect = [response(999, result=[]), response(2, result=[])]
        with self.assertRaisesRegex(RuntimeError, "ID"):
            self.rpc.call("eth_getLogs", params)
        self.assertFalse(list(cache.iterdir()))
        self.assertEqual(self.rpc.call("eth_getLogs", params), [])
        self.assertEqual(self.rpc.call("eth_getLogs", params), [])
        self.assertEqual(self.endpoint.call_count, 2)

    def test_honors_retry_after_seconds_and_http_date(self):
        self.enterContext(patch.object(markout.time, "time", return_value=0))
        for header in ("120", "Thu, 01 Jan 1970 00:02:00 GMT"):
            with self.subTest(header=header):
                self.sleep.reset_mock()
                error = HTTPError(self.rpc.url, 429, "Too Many Requests",
                                  {"Retry-After": header}, io.BytesIO())
                self.endpoint.side_effect = [error, io.BytesIO(b"[]")]
                self.assertEqual(markout.http_json(self.rpc.url), [])
                self.sleep.assert_called_once_with(120)


if __name__ == "__main__":
    unittest.main()
