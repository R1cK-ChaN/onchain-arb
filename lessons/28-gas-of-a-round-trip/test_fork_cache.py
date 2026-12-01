from collections import Counter
from contextlib import redirect_stderr
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import ANY, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import fork_cache as cache


class ForkCacheTest(unittest.TestCase):
    def test_accepts_only_reads_for_the_pinned_block(self):
        block = hex(cache.BLOCK)
        for tag in (block, "latest", {"blockHash": cache.BLOCK_HASH}):
            self.assertEqual(cache.pinned_read("eth_getCode", ["0x1234", tag]), ("eth_getCode", ["0x1234", block]))
        self.assertEqual(
            cache.pinned_read("eth_getBlockByHash", [cache.BLOCK_HASH, False]),
            ("eth_getBlockByNumber", [block, False]),
        )
        for method, params in [
            ("eth_getCode", ["0x1234", hex(cache.BLOCK + 1)]),
            ("eth_getCode", ["0x1234"]),
            ("eth_getBlockByHash", ["0xother", False]),
            ("anvil_mine", []),
        ]:
            with self.subTest(method=method, params=params), self.assertRaises(ValueError):
                cache.pinned_read(method, params)

    def test_warm_cache_replays_and_cache_only_reports_a_miss(self):
        def query(url, address):
            body = {"id": 7, "method": "eth_getBalance", "params": [address, "latest"], "jsonrpc": "2.0"}
            request = Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
            with urlopen(request) as response:
                return json.load(response)

        with TemporaryDirectory() as work, patch.object(cache, "ROOT", Path(work)), patch.object(cache, "fetch") as fetch:
            fetch.return_value = "0x19"
            with patch.dict(os.environ, FORK_CACHE_ONLY="0"), cache.fork_cache() as url:
                self.assertEqual(query(url, "0x1234")["result"], "0x19")
            for flag, env_value in [(True, "0"), (False, "1")]:
                with self.subTest(offline=flag, env=env_value), redirect_stderr(io.StringIO()) as log:
                    with patch.dict(os.environ, FORK_CACHE_ONLY=env_value), cache.fork_cache(offline=flag) as url:
                        self.assertEqual(query(url, "0x1234")["result"], "0x19")
                        self.assertIn("cache miss", query(url, "0x5678")["error"]["message"])
                    self.assertIn("0 upstream HTTP requests, 1 cache hits, 1 cache misses", log.getvalue())
            fetch.assert_called_once_with("eth_getBalance", ["0x1234", hex(cache.BLOCK)], ANY)

    def test_retries_http_and_rpc_rate_limits(self):
        http_limit = HTTPError(cache.PUBLIC_RPC, 429, "Too Many Requests", {"Retry-After": "3"}, None)
        rpc_limit = io.BytesIO(b'{"jsonrpc":"2.0","id":1,"error":{"code":-32005,"message":"rate limit exceeded"}}')
        success = io.BytesIO(b'{"jsonrpc":"2.0","id":1,"result":"0x1"}')
        counts = Counter()
        with patch.object(cache, "urlopen", side_effect=[http_limit, rpc_limit, success]), patch.object(cache.time, "sleep") as sleep:
            self.assertEqual(cache.fetch("eth_getBalance", ["0x1234", hex(cache.BLOCK)], counts), "0x1")
            self.assertEqual([call.args for call in sleep.call_args_list], [(3,), (2,)])
            self.assertEqual(counts["upstream"], 3)

    def test_pinned_header_requires_both_block_number_and_hash(self):
        for block, block_hash in [(cache.BLOCK + 1, cache.BLOCK_HASH), (cache.BLOCK, "0xwrong")]:
            result = {"number": hex(block), "hash": block_hash}
            reply = {"id": 1, "result": result}
            with self.subTest(result=result), patch.object(cache, "urlopen", return_value=io.BytesIO(json.dumps(reply).encode())):
                with self.assertRaisesRegex(ValueError, "pinned hash"):
                    cache.fetch("eth_getBlockByNumber", [hex(cache.BLOCK), False])

    def test_http_retry_after(self):
        for header, wait in (
            ("120", 120),
            ("Thu, 01 Jan 1970 00:02:00 GMT", 120),
            ("Thu Jan  1 00:02:00 1970", 120),
            ("Wed, 31 Dec 1969 23:59:59 GMT", 1),
            ("invalid", 1),
        ):
            with self.subTest(header=header):
                limit = HTTPError(cache.PUBLIC_RPC, 429, "Too Many Requests", {"Retry-After": header}, None)
                success = io.BytesIO(b'{"jsonrpc":"2.0","id":1,"result":"0x1"}')
                with (
                    patch.object(cache, "urlopen", side_effect=[limit, success]),
                    patch.object(cache.time, "time", return_value=0),
                    patch.object(cache.time, "sleep") as sleep,
                ):
                    self.assertEqual(cache.fetch("eth_chainId", []), "0x1")
                    sleep.assert_called_once_with(wait)

    def test_rejects_unmatched_reply_id(self):
        for fields in ({"id": 999}, {"id": "1"}, {"id": True}, {}):
            with self.subTest(fields=fields):
                reply = {"jsonrpc": "2.0", **fields, "result": "0x1"}
                with patch.object(cache, "urlopen", return_value=io.BytesIO(json.dumps(reply).encode())) as open_url:
                    with self.assertRaisesRegex(ValueError, "response ID"):
                        cache.fetch("eth_chainId", [])
                    self.assertEqual(json.loads(open_url.call_args.args[0].data)["id"], 1)


if __name__ == "__main__":
    unittest.main()
