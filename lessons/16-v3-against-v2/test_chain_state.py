import io
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

import chain_state as chain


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
        limited = urllib.error.HTTPError("", 429, "", {"Retry-After": "7"}, None)
        ok = io.BytesIO(b'{"jsonrpc":"2.0","id":1,"result":"0x1"}')
        with patch.object(chain.urllib.request, "urlopen", side_effect=[limited, ok]), \
             patch.object(chain.time, "sleep") as sleep:
            self.assertEqual(chain.rpc("eth_chainId", []), "0x1")
        sleep.assert_called_once_with(7)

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
