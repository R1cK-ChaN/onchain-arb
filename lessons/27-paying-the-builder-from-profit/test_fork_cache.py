import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from fork_cache import BLOCK, BLOCK_HASH, cached_endpoint


class MissingHeaderTest(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("fork_cache.DATA", directory))
        self.path = directory / f"mainnet-{BLOCK}.json"
        self.method = "eth_getBlockByNumber"
        self.params = [hex(BLOCK), False]
        self.header = {"number": hex(BLOCK), "hash": BLOCK_HASH}

    def read_header(self, endpoint):
        call = {"jsonrpc": "2.0", "id": 1, "method": self.method, "params": self.params}
        with urlopen(Request(endpoint, json.dumps(call).encode()), timeout=2) as response:
            return json.load(response)["result"]

    def test_online_retry_recovers_after_null_header(self):
        with patch("fork_cache.fetch", return_value={"result": None}):
            with cached_endpoint(offline=False) as endpoint:
                self.assertIsNone(self.read_header(endpoint))
        cache_after_miss = json.loads(self.path.read_text())

        with patch("fork_cache.fetch", return_value={"result": self.header}) as recovered:
            with cached_endpoint(offline=False) as endpoint:
                self.assertEqual(self.read_header(endpoint), self.header)
            recovered.assert_called_once_with(self.method, self.params)
        self.assertEqual(cache_after_miss, {})
        with cached_endpoint(offline=True) as endpoint:
            self.assertEqual(self.read_header(endpoint), self.header)

    def test_wrong_header_is_not_cached(self):
        wrong = {**self.header, "hash": "0x" + "11" * 32}
        with patch("fork_cache.fetch", side_effect=[{"result": wrong}, {"result": self.header}]) as upstream:
            with cached_endpoint(offline=False) as endpoint:
                with self.assertRaises(HTTPError) as rejected:
                    self.read_header(endpoint)
                self.assertEqual(rejected.exception.code, 502)
            self.assertEqual(json.loads(self.path.read_text()), {})
            with cached_endpoint(offline=False) as endpoint:
                self.assertEqual(self.read_header(endpoint), self.header)
            self.assertEqual(upstream.call_count, 2)
        with cached_endpoint(offline=True) as endpoint:
            self.assertEqual(self.read_header(endpoint), self.header)

    def test_legacy_wrong_header_is_refetched(self):
        self.method = "eth_getBlockByHash"
        self.params = [BLOCK_HASH, False]
        key = json.dumps([self.method, self.params])
        for wrong in ({**self.header, "hash": "0x" + "11" * 32}, {**self.header, "number": hex(BLOCK + 1)}):
            with self.subTest(wrong=wrong), patch("fork_cache.fetch", return_value={"result": self.header}) as upstream:
                self.path.write_text(json.dumps({key: wrong}))
                with cached_endpoint(offline=True) as endpoint:
                    with self.assertRaises(HTTPError) as rejected:
                        self.read_header(endpoint)
                    self.assertEqual(rejected.exception.code, 502)
                upstream.assert_not_called()
                with cached_endpoint(offline=False) as endpoint:
                    self.assertEqual(self.read_header(endpoint), self.header)
                upstream.assert_called_once_with(self.method, self.params)
                self.assertEqual(json.loads(self.path.read_text())[key], self.header)

    def test_legacy_null_header_is_a_cache_miss(self):
        key = json.dumps([self.method, self.params])
        self.path.write_text(json.dumps({key: None}))

        with patch("fork_cache.fetch") as upstream:
            with cached_endpoint(offline=True) as endpoint:
                with self.assertRaises(HTTPError) as missing:
                    self.read_header(endpoint)
            self.assertEqual(missing.exception.code, 502)
            upstream.assert_not_called()

            upstream.return_value = {"result": self.header}
            with cached_endpoint(offline=False) as endpoint:
                self.assertEqual(self.read_header(endpoint), self.header)
            upstream.assert_called_once_with(self.method, self.params)


if __name__ == "__main__":
    unittest.main()
