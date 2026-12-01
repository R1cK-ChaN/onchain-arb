import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fork_cache import BLOCK, BLOCK_HASH
from fork_results import MULTICALL, cached_reserves, check_forge, market_quotes, reserve_calldata


class CachedReserveTest(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "mainnet.json"
        self.header = json.dumps(["eth_getBlockByNumber", [hex(BLOCK), False]])
        self.tx = {"to": MULTICALL, "input": reserve_calldata()}
        self.call = json.dumps(["eth_call", [self.tx, hex(BLOCK)]])
        self.words = [32, 2, 64, 256, 1, 64, 96, 7, 8, 10, 1, 64, 96, 11, 12, 13]
        self.cache = {self.header: {"number": hex(BLOCK), "hash": BLOCK_HASH}}

    def read(self):
        self.path.write_text(json.dumps(self.cache))
        return cached_reserves(self.path)

    def set_reply(self):
        self.cache[self.call] = "0x" + "".join(f"{word:064x}" for word in self.words)

    def test_pinned_call_returns_both_pairs_in_order(self):
        self.set_reply()
        self.assertEqual(self.read(), [(7, 8), (11, 12)])

    def test_rejects_wrong_header_and_unpinned_call(self):
        self.set_reply()
        self.cache[self.header]["hash"] = "0x" + "10" * 32
        with self.assertRaisesRegex(ValueError, "header"):
            self.read()
        self.cache[self.header]["hash"] = BLOCK_HASH
        self.cache[json.dumps(["eth_call", [self.tx, "latest"]])] = self.cache.pop(self.call)
        with self.assertRaisesRegex(ValueError, "pinned"):
            self.read()

    def test_requires_the_requested_multicall(self):
        self.set_reply()
        self.tx["input"] = "0x"
        self.cache[json.dumps(["eth_call", [self.tx, hex(BLOCK)]])] = self.cache.pop(self.call)
        with self.assertRaisesRegex(ValueError, "reserve reads"):
            self.read()

    def test_rejects_failed_and_truncated_pool_replies(self):
        self.words[10] = 0
        self.set_reply()
        with self.assertRaisesRegex(ValueError, "getReserves"):
            self.read()
        self.words.pop()
        self.set_reply()
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.read()


class ForkResultsTest(unittest.TestCase):
    def test_quotes_follow_both_changes_to_both_pools(self):
        with patch("fork_results.INPUT", 100), patch("fork_results.SHOCK", 500), patch("fork_results.BREAK_EVEN", 494):
            self.assertEqual(market_quotes([(2000, 1000), (2000, 1000)]), {
                "untouched": 82, "gross": 78, "second": 119,
                "break_even_input": 494, "break_even_middle": 659, "break_even_return": 494,
                "smaller_middle": 659, "smaller_return": 494,
            })

    def test_forge_passes_and_logged_values_are_both_required(self):
        def win(paid):
            return f"  gross WETH wei: 11\n  paid ETH wei: {paid}\n  kept WETH wei: {11 - paid}\n"

        def passed(name):
            return f"[PASS] test_{name}() (gas: 123)\n"

        second = "  losing quote WETH wei: 32\n"
        summary = "Suite result: ok. 7 passed; 0 failed; 0 skipped; finished in 1ms\n"
        report = (
            passed("EitherOrderPaysOnlyTheFirstBid") + win(2) + second + win(8) + second
            + passed("ExactBreakEvenRevertsAndOneWeiProfitSucceeds")
            + passed("InvalidShareReverts") + passed("LossPaysNothing") + "  losing quote WETH wei: 31\n"
            + passed("OneWeiAboveNetRollsEverythingBack") + win(8)
            + passed("RecipientRejectsEthAndUndoesTheTrade") + passed("ZeroAndFullShare") + win(0) + win(11)
            + summary
        )
        quotes = {"untouched": 31, "gross": 11, "second": 32, "break_even_input": 12,
                  "break_even_middle": 6, "smaller_middle": 6, "break_even_return": 12, "smaller_return": 12}
        check_forge(report, quotes)
        for corrupted in (
            report.replace("wei: 31", "wei: 32"), report.replace("[PASS] test_Exact", "[FAIL] test_Exact"),
            report.removesuffix(summary), report.replace("ok. 7 passed; 0 failed", "FAILED. 6 passed; 1 failed"),
        ):
            with self.subTest(corrupted=corrupted), self.assertRaisesRegex(ValueError, "Forge"):
                check_forge(corrupted, quotes)
        with self.assertRaisesRegex(ValueError, "one-wei"):
            check_forge(report, {**quotes, "smaller_return": 11})


if __name__ == "__main__":
    unittest.main()
