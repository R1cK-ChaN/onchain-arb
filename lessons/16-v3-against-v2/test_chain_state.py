import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import call, patch

import chain_state as chain


def rpc_reply(request_id=1, **fields):
    return io.BytesIO(json.dumps({"jsonrpc": "2.0", "id": request_id, **fields}).encode())


class ChainReads(unittest.TestCase):
    def test_signed_tick_calldata(self):
        _, payload = chain.call(chain.V3_FACTORY, "f30dba93", -10)
        self.assertEqual(payload.hex(), "f30dba93" + "ff" * 31 + "f6")
        self.assertEqual(chain.signed(int.from_bytes(payload[4:], "big")), -10)

    def test_multicall_reply_offsets_and_lengths(self):
        # Two ABI tuples with return payloads of unequal lengths.
        fields = [32, 2, 64, 192, 1, 64, 32, 75, 1, 64, 64, 102, 83]
        reply = "0x" + b"".join(chain.word(x) for x in fields).hex()
        self.assertEqual(chain.decode_aggregate(reply, 2), [[75], [102, 83]])
        with self.assertRaisesRegex(ValueError, "incomplete Multicall3 batch"):
            chain.decode_aggregate(reply, 3)
        with self.assertRaisesRegex(ValueError, "invalid Multicall3 result"):
            chain.decode_aggregate(reply[:-2], 2)

    def test_reads_initialized_ticks_on_both_sides_of_word_zero(self):
        # The last bit of word -1 is tick -10, the first bit of word 0 is tick 0.
        negative_net = (1 << 256) - 3
        rows = [[5, n, 0, 0, 0, 0, 0, 1] for n in [negative_net, 5]]
        with patch.object(chain, "read_many", side_effect=[[[1 << 255], [1]], rows]) as read:
            bits, net = chain.read_ticks(123, chain.V3_FACTORY, -5, 10)
        self.assertEqual(bits, {-1: 1 << 255, 0: 1})
        self.assertEqual(net, {-10: -3, 0: 5})
        tick_calls = [chain.call(chain.V3_FACTORY, "f30dba93", t) for t in [-10, 0]]
        self.assertEqual(read.call_args.args, (123, tick_calls))

    def test_http_429_retries_after_the_requested_delay(self):
        date = "Thu, 01 Jan 1970 00:02:00 GMT"
        cases = [
            ("120", 0, 120), ("120 ", 0, 120), (date, 0, 120), (date, 30, 90),
            ("Thu Jan  1 00:02:00 1970", 0, 120), (date, 121, 1), ("invalid", 0, 1),
        ]
        for header, now, wait in cases:
            limited = urllib.error.HTTPError("", 429, "", {"Retry-After": header}, None)
            replies = [limited, rpc_reply(result="0x1")]
            with self.subTest(header=header, now=now), \
                 patch.object(chain.urllib.request, "urlopen", side_effect=replies), \
                 patch.object(chain.time, "time", return_value=now), patch.object(chain.time, "sleep") as sleep:
                self.assertEqual(chain.rpc("eth_chainId", []), "0x1")
                sleep.assert_called_once_with(wait)

    def test_rpc_rejects_wrong_response_id(self):
        with patch.object(chain.urllib.request, "urlopen", return_value=rpc_reply(999, result="0x1")):
            with self.assertRaisesRegex(RuntimeError, "ID"):
                chain.rpc("eth_chainId", [])

    def test_rpc_rate_limit_retries(self):
        for error in ({"code": 429}, {"code": -32005, "message": "Rate limit exceeded"},
                      {"code": -32000, "message": "Too many requests"}):
            replies = [rpc_reply(error=error), rpc_reply(result="0x1")]
            with self.subTest(error=error), patch.object(chain.urllib.request, "urlopen", side_effect=replies), \
                 patch.object(chain.time, "sleep") as sleep:
                self.assertEqual(chain.rpc("eth_chainId", []), "0x1")
                sleep.assert_called_once_with(1)

    def test_rpc_rate_limit_stops_after_five_attempts(self):
        replies = [rpc_reply(error={"code": 429}) for _ in range(5)]
        with patch.object(chain.urllib.request, "urlopen", side_effect=replies), \
             patch.object(chain.time, "sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "429"):
                chain.rpc("eth_chainId", [])
        self.assertEqual(sleep.call_args_list, [call(1), call(2), call(4), call(8)])

    def test_other_rpc_errors_stop_immediately(self):
        error = rpc_reply(error={"code": -32000, "message": "execution reverted", "data": "0x4290"})
        with patch.object(chain.urllib.request, "urlopen", side_effect=[error]) as open_url, \
             patch.object(chain.time, "sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "execution reverted"):
                chain.rpc("eth_chainId", [])
        open_url.assert_called_once()
        sleep.assert_not_called()

    def test_cache_replays_integer_word_and_tick_keys_offline(self):
        example = {"block": 123, "pool": {"bitmap": {-1: 1}, "liquidity_net": {-2560: 8}}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(chain, "DATA_DIR", Path(tmp)), \
             patch.object(chain, "fetch_snapshot", return_value=example) as fetch:
            with self.assertRaises(FileNotFoundError):
                chain.load_snapshot(123, offline=True)
            self.assertEqual(chain.load_snapshot(123), example)
            self.assertEqual(chain.load_snapshot(123, offline=True), example)
            fetch.assert_called_once_with(123)


if __name__ == "__main__":
    unittest.main()
