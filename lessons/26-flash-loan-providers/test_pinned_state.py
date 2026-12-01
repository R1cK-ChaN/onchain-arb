import unittest
from unittest.mock import Mock

import pinned_state as state


def return_data(words):
    return "0x" + "".join(n.to_bytes(32, "big").hex() for n in words)


class PinnedStateTest(unittest.TestCase):
    header = {"number": hex(26_527_187), "hash": "0x" + "11" * 32, "timestamp": "0x123"}
    # Five ABI (success, bytes) tuples. Offsets are relative to the first
    # element offset, excluding the return offset and array length.
    getters = [
        32, 5, 160, 352, 544, 672, 800,
        1, 64, 96, 23, 24, 10,
        1, 64, 96, 31, 32, 11,
        1, 64, 32, 7,
        1, 64, 32, int("ce88686553686da562ce7cea497ce749da109f9f", 16),
        1, 64, 32, 15,
    ]

    def test_reads_two_pinned_requests_and_decodes_each_field(self):
        call = Mock(side_effect=[self.header, return_data(self.getters)])
        result = state.read_state(call)
        self.assertEqual(result, {
            "block_number": 26_527_187, "block_hash": self.header["hash"], "timestamp": 291,
            "uni_usdc": 23, "uni_weth": 24, "sushi_usdc": 31, "sushi_weth": 32,
            "aave_bps": 7, "collector": state.COLLECTOR, "balancer_rate": 15,
        })
        first, second = call.call_args_list
        self.assertEqual(first.args, ("eth_getBlockByNumber", [hex(26_527_187), False]))
        method, (tx, block) = second.args
        self.assertEqual((method, block, tx["to"]), ("eth_call", hex(26_527_187), state.MULTICALL3))
        self.assertEqual(tx["data"][:10], "0x82ad56cb")
        payload = bytes.fromhex(tx["data"][10:])
        words = [int.from_bytes(payload[i:i + 32], "big") for i in range(0, len(payload), 32)]
        self.assertEqual(words[:7], [32, 5, 160, 320, 480, 640, 800])
        for index, (target, selector, _) in enumerate(state.GETTERS):
            start = 7 + 5 * index
            self.assertEqual(words[start:start + 5], [int(target, 16), 0, 96, 4, int(selector, 16) << 224])

    def test_rejects_other_block_before_querying_getters(self):
        call = Mock(return_value={**self.header, "number": "0x1"})
        with self.assertRaisesRegex(ValueError, "expected the block"):
            state.read_state(call)
        self.assertEqual(call.call_count, 1)

    def test_rejects_wrong_collector_even_if_fee_reply_was_successful(self):
        words = self.getters.copy()
        words[-5] = 123
        call = Mock(side_effect=[self.header, return_data(words)])
        with self.assertRaisesRegex(ValueError, "Vault returned collector"):
            state.read_state(call)

    def test_rejects_incomplete_failed_and_malformed_multicall_results(self):
        for index, replacement in ((1, 4), (2, 192), (7, 0), (9, 32), (10, 2 ** 112)):
            words = self.getters.copy()
            words[index] = replacement
            with self.subTest(index=index), self.assertRaises(ValueError):
                state.decode_getters(return_data(words))
        for words in (self.getters[:-1], self.getters + [0]):
            with self.subTest(length=len(words)), self.assertRaises(ValueError):
                state.decode_getters(return_data(words))


if __name__ == "__main__":
    unittest.main()
