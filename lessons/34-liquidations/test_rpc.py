import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from rpc import ReadError, Rpc


class CacheTest(unittest.TestCase):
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
