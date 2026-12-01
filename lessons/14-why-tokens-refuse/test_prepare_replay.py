"""A one-pair census rebuilt from the exact replies, even over older sample files."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from evidence import Rpc
from prepare import BatchReader, census, original_quote, prepare, run_census


def aggregate(*items):
    heads, tails = [], []
    offset = 32 * len(items)
    for values in items:
        heads.append(census.word(offset))
        data = "".join(census.word(value) for value in values)
        tail = census.word(1) + census.word(64) + census.word(len(data) // 2) + data
        tails.append(tail)
        offset += len(tail) // 2
    return "0x" + census.word(32) + census.word(len(items)) + "".join(heads + tails)


class CensusReplayTest(unittest.TestCase):
    def test_one_pair_online_and_offline_from_raw_replies(self):
        block_hash = "0x" + "7a" * 32
        token = "0x" + "03" * 20
        sushi = "0x" + "04" * 20
        uni = "0x" + "05" * 20
        header = {"number": "0x11", "hash": block_hash, "timestamp": "0x60", "baseFeePerGas": "0x1"}
        replies = iter((
            aggregate((1,)), aggregate((sushi,)), aggregate((token,), (census.WETH,)), aggregate((uni,)),
            aggregate((2, 997, 96), (1, 4_000, 92)), aggregate((sushi,), (uni,)),
        ))

        def post(raw):
            request = json.loads(raw)
            if request["method"] == "eth_getBlockByNumber":
                self.assertEqual(request["params"], ["0x11", False])
                result = header
            else:
                self.assertEqual(request["method"], "eth_call")
                query, selector = request["params"]
                self.assertEqual(query["to"], census.MULTICALL3)
                self.assertEqual(selector, {"blockHash": block_hash})
                result = next(replies)
            return 200, None, json.dumps({"id": request["id"], "jsonrpc": "2.0", "result": result}).encode()

        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp)
            online, replay = data / "online", data / "replay"
            with patch.object(Rpc, "_post", side_effect=post) as sent, patch("prepare.time.sleep"):
                run_census(17, 3, online, BatchReader(Rpc(data)))
                self.assertEqual(sent.call_count, 7)
            replay.mkdir()
            (replay / "sample.json").write_text('{"sushi": ["stale"]}')
            with patch.object(Rpc, "_post", side_effect=AssertionError("unexpected network request")):
                run_census(17, 3, replay, BatchReader(Rpc(data, offline=True), offline=True))
            for name in ("candidates.json", "sample.json", "census.json"):
                self.assertEqual((online / name).read_bytes(), (replay / name).read_bytes())
            sample = json.loads((replay / "sample.json").read_bytes())
            self.assertEqual(sample, {
                "block": 17, "tokens": [token], "inputs": ["1000"], "predicted": ["996"],
                "blockHash": block_hash, "gasUnits": 3, "sushi": [sushi], "uni": [uni],
            })
            self.assertEqual(json.loads((replay / "census.json").read_bytes())["cheapVenue"], ["Sushi"])

    def test_saved_candidate_hash_must_match_the_header(self):
        rpc = Mock()
        rpc.header.return_value = {"hash": "0x" + "11" * 32}
        candidates = {"block": 17, "blockHash": "0x" + "22" * 32, "tokens": [], "inputs": [], "predicted": []}
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "sample.json"
            with self.assertRaisesRegex(ValueError, "candidate block hash differs"):
                prepare(candidates, destination, rpc)
            rpc.eth_calls.assert_not_called()
            self.assertFalse(destination.exists())

    def test_historical_single_input_can_miss_the_later_census_pick(self):
        pools = (997, 2), (4_000, 1)
        self.assertEqual(original_quote(*pools), (0, 0))
        self.assertEqual(census.quote_round_trip(*pools), (1_000, 996))

    def test_reader_rejects_wrong_header_and_missing_batch_item(self):
        transport = Mock()
        rpc = BatchReader(transport, offline=True)
        transport.call.return_value = {"number": "0x12", "hash": "0x" + "ab" * 32}
        with self.assertRaisesRegex(ValueError, "wrong header"):
            rpc.header(17)
        transport.call.return_value = aggregate()
        with self.assertRaisesRegex(ValueError, "asked for 1 calls, got 0"):
            rpc.eth_calls([(census.SUSHISWAP_FACTORY, census.ALL_PAIRS_LENGTH)], "0x" + "ab" * 32)


if __name__ == "__main__":
    unittest.main()
