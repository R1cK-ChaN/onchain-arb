import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from rpc_evidence import sha256
from test_rpc_evidence import response

import chain_state as chain


def aggregate(rows):
    heads, items = [], []
    offset = len(rows) * 32
    for row in rows:
        heads.append(offset)
        item = [1, 64, len(row) * 32, *row]
        items.extend(item)
        offset += len(item) * 32
    return "0x" + b"".join(chain.word(value) for value in [32, len(rows), *heads, *items]).hex()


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
            bits, net = chain.read_ticks(None, 123, chain.V3_FACTORY, -5, 10)
        self.assertEqual(bits, {-1: 1 << 255, 0: 1})
        self.assertEqual(net, {-10: -3, 0: 5})
        tick_calls = [chain.call(chain.V3_FACTORY, "f30dba93", t) for t in [-10, 0]]
        self.assertEqual(read.call_args.args, (None, 123, tick_calls))

    def test_snapshot_replays_raw_batches_and_distinct_closing_header(self):
        header = {"number": "0x7b", "hash": "0x" + "11" * 32, "timestamp": "0x10", "baseFeePerGas": "0x2"}
        token0, token1 = int(chain.USDC, 16), int(chain.WETH, 16)
        state = [[100, (1 << 256) - 5], [88], [10], [chain.FEE], [token0], [token1],
                 [token0], [token1], [12, 34, 0]]
        results = [
            header, aggregate([[1], [2]]), aggregate(state), aggregate([[1 << 255], [1]]),
            aggregate([[5, net, 0, 0, 0, 0, 0, 1] for net in [-3, 5]]),
            aggregate([[12, 99, 0, 888]] * len(chain.SAMPLES)), header,
        ]
        opener = Mock()
        opener.open.side_effect = [response(result=result) for result in results]
        with tempfile.TemporaryDirectory() as tmp, patch.object(chain, "DATA_DIR", Path(tmp)), \
             patch.dict("os.environ", {"RPC_URL": "https://example.org"}):
            # The decoded snapshot can survive the maintainer's cache overlay.
            (Path(tmp) / "snapshot-123.json").write_text('{"block":123,"pool":{}}')
            with self.assertRaises(FileNotFoundError):
                chain.load_snapshot(123, offline=True)
            with patch("rpc_evidence.build_opener", return_value=opener):
                online = chain.load_snapshot(123)
            self.assertEqual(opener.open.call_count, 7)
            self.assertEqual(online["pool"]["liquidity_net"], {-10: -3, 0: 5})
            self.assertEqual(online["pool"]["bitmap"], {-1: 1 << 255, 0: 1})
            with patch("rpc_evidence.build_opener", side_effect=AssertionError("network offline")):
                self.assertEqual(chain.load_snapshot(123, offline=True), online)
                for path in Path(tmp).rglob("request.json"):
                    record = json.loads(path.read_bytes())
                    if record["slot"] == "closing":
                        # Put a different valid block header in the closing exchange.
                        raw = response(result={**header, "hash": "0x" + "22" * 32}).read()
                        attempt = record["attempts"][0]
                        attempt["body_sha256"] = sha256(raw)
                        path.write_text(json.dumps(record))
                        (path.parent / attempt["body"]).write_bytes(gzip.compress(raw))
                        break
                with self.assertRaisesRegex(ValueError, "changed during sampling"):
                    chain.load_snapshot(123, offline=True)


if __name__ == "__main__":
    unittest.main()
