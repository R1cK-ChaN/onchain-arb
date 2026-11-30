"""Offline checks for malformed Multicall and pool discovery replies."""

import unittest
from unittest.mock import patch

import census


class DiscoveryTest(unittest.TestCase):
    block_hash = "0x" + census.word(123)
    sushi = "0x" + "11" * 20

    def setUp(self):
        self.replies = {
            census.ALL_PAIRS_LENGTH: "0x" + census.word(1),
            census.ALL_PAIRS: "0x" + census.word(self.sushi),
            census.TOKEN0: "0x" + census.word(2),
            census.TOKEN1: "0x" + census.word(census.WETH),
            census.GET_PAIR: "0x" + census.word(0),
            census.GET_RESERVES: "0x" + census.word(100) * 2 + census.word(123),
        }

    def eth_calls(self, calls, block_hash):
        self.assertEqual(block_hash, self.block_hash)
        return [self.replies[data[:10]] for _, data in calls]

    def test_declared_payload_exceeds_multicall_reply(self):
        result = "0x" + "".join(census.word(n) for n in (32, 1, 32, 1, 64, 64, 4843))
        with self.assertRaisesRegex(ValueError, "Truncated Multicall3 reply"):
            census.decode_aggregate3(result)

    def test_discovery_rejects_nonzero_address_padding(self):
        malformed = "0x" + "ff" * 12 + "11" * 20
        for selector in (census.ALL_PAIRS, census.TOKEN0, census.TOKEN1, census.GET_PAIR):
            with self.subTest(selector=selector), patch.dict(self.replies, {selector: malformed}):
                with self.assertRaisesRegex(RuntimeError, "invalid ABI address"):
                    census.census(self, self.block_hash)

    def test_only_get_pair_can_return_zero(self):
        counts, pairs = census.census(self, self.block_hash)
        self.assertEqual(counts, {"sushi": 1, "against_weth": 1, "on_both": 0})
        self.assertEqual(pairs, [])
        for selector in (census.ALL_PAIRS, census.TOKEN0, census.TOKEN1):
            with self.subTest(selector=selector), patch.dict(self.replies, {selector: "0x" + census.word(0)}):
                with self.assertRaisesRegex(RuntimeError, "zero address"):
                    census.census(self, self.block_hash)

    def test_discovery_rejects_identical_tokens(self):
        self.replies[census.TOKEN0] = self.replies[census.TOKEN1]
        with self.assertRaisesRegex(RuntimeError, "identical"):
            census.census(self, self.block_hash)


if __name__ == "__main__":
    unittest.main()
