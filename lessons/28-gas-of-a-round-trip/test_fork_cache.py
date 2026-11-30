import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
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
            with patch.dict(os.environ, FORK_CACHE_ONLY="1"), cache.fork_cache() as url:
                self.assertEqual(query(url, "0x1234")["result"], "0x19")
                self.assertIn("cache miss", query(url, "0x5678")["error"]["message"])
            fetch.assert_called_once_with("eth_getBalance", ["0x1234", hex(cache.BLOCK)])

    def test_retries_http_and_rpc_rate_limits(self):
        http_limit = HTTPError(cache.PUBLIC_RPC, 429, "Too Many Requests", {"Retry-After": "3"}, None)
        rpc_limit = io.BytesIO(b'{"error": {"code": -32005, "message": "rate limit exceeded"}}')
        success = io.BytesIO(b'{"result": "0x1"}')
        with patch.object(cache, "urlopen", side_effect=[http_limit, rpc_limit, success]), patch.object(cache.time, "sleep") as sleep:
            self.assertEqual(cache.fetch("eth_getBalance", ["0x1234", hex(cache.BLOCK)]), "0x1")
            self.assertEqual([call.args for call in sleep.call_args_list], [(3,), (2,)])


if __name__ == "__main__":
    unittest.main()
