import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from rpc import ReadError, Rpc


class CacheTest(unittest.TestCase):
    def test_same_log_range_is_cached_separately_for_each_endpoint(self):
        endpoints = ("https://rpc.mevblocker.io/archive", "https://eth.drpc.org")
        params = [{"fromBlock": hex(20_460_000), "toBlock": hex(20_460_049)}]
        replies = [
            io.BytesIO(b'{"result":[{"transactionIndex":"0x19"}]}'),
            io.BytesIO(b'{"result":[{"transactionIndex":"0x1a"}]}'),
        ]
        with tempfile.TemporaryDirectory() as tmp, patch("rpc.time.sleep"):
            directory = Path(tmp)
            with patch("rpc.urllib.request.urlopen", side_effect=replies) as send:
                first, second = (Rpc(url, directory=directory) for url in endpoints)
                self.assertEqual(first("eth_getLogs", params), [{"transactionIndex": "0x19"}])
                self.assertEqual(second("eth_getLogs", params), [{"transactionIndex": "0x1a"}])
                self.assertEqual([call.args[0].full_url for call in send.call_args_list], list(endpoints))

            for url, index in zip(endpoints, ("0x19", "0x1a")):
                replay = Rpc(url, offline=True, directory=directory)
                self.assertEqual(replay("eth_getLogs", params), [{"transactionIndex": index}])
                self.assertEqual(replay.requests, 0)

    def test_rate_limit_then_cache_replay(self):
        unavailable = HTTPError("https://example.invalid", 429, "Too many requests", {"Retry-After": "4"}, None)
        responses = [unavailable, io.BytesIO(b'{"jsonrpc":"2.0","id":1,"result":[]}')]
        with tempfile.TemporaryDirectory() as tmp, patch("rpc.time.sleep") as sleep:
            directory = Path(tmp)
            params = [{"fromBlock": "0x1", "toBlock": "0x2"}]
            with patch("rpc.urllib.request.urlopen", side_effect=responses):
                live = Rpc(directory=directory)
                self.assertEqual(live("eth_getLogs", params), [])
                self.assertEqual(live.requests, 2)
            sleep.assert_any_call(4)
            replay = Rpc(offline=True, directory=directory)
            self.assertEqual(replay("eth_getLogs", params), [])
            with self.assertRaises(ReadError):
                replay("eth_getLogs", [{"fromBlock": "0x3", "toBlock": "0x4"}])
            self.assertEqual(replay.requests, 0)


if __name__ == "__main__":
    unittest.main()
