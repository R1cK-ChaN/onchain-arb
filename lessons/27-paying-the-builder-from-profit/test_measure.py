import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from fork_cache import BLOCK, BLOCK_HASH, cached_endpoint, fetch, pinned_read
from measure import ALICE, BOB, RECIPIENT, account_block


class BlockAccountingTest(unittest.TestCase):
    def setUp(self):
        self.block = {"miner": RECIPIENT, "baseFeePerGas": hex(10), "withdrawals": []}
        self.receipts = [
            {"from": ALICE, "gasUsed": hex(21_000), "effectiveGasPrice": hex(12), "status": "0x1"},
            {"from": BOB, "gasUsed": hex(22_000), "effectiveGasPrice": hex(13), "status": "0x0"},
        ]

    def test_both_tips_and_only_the_unexplained_balance(self):
        before = 2**80 + 9
        tips = 108_000
        for payment in (0, 1, 2**70 + 3):
            with self.subTest(payment=payment):
                self.assertEqual(
                    account_block(self.block, self.receipts, before, before + tips + payment), (tips, payment)
                )

    def test_mined_floor_revert_pays_only_the_tip(self):
        # Bob alone in local block 26499332, one wei above his 75% bid's net profit.
        block = {"miner": RECIPIENT, "baseFeePerGas": hex(10**9), "withdrawals": []}
        receipt = {"from": BOB, "gasUsed": hex(181_632), "effectiveGasPrice": hex(2 * 10**9), "status": "0x0"}
        before, after = 881_109_000_000_001, 1_062_741_000_000_001
        self.assertEqual(account_block(block, [receipt], before, after), (181_632_000_000_000, 0))

    def test_recipient_debits_and_withdrawals_require_adjustments(self):
        with self.assertRaises(ValueError):
            account_block(self.block, [{**self.receipts[0], "from": RECIPIENT}], 0, 0)
        self.block["withdrawals"] = [{"address": RECIPIENT, "amount": "0x1"}]
        with self.assertRaises(ValueError):
            account_block(self.block, self.receipts, 0, 0)


class ForkCacheTest(unittest.TestCase):
    def test_only_pinned_public_reads(self):
        self.assertTrue(pinned_read("eth_getStorageAt", [ALICE, "0x0", {"blockHash": BLOCK_HASH}]))
        self.assertFalse(pinned_read("eth_getBalance", [ALICE, "latest"]))
        self.assertFalse(pinned_read("eth_getBlockByNumber", [hex(BLOCK + 1), False]))
        self.assertFalse(pinned_read("eth_sendTransaction", [{"from": ALICE}]))

    def test_rate_limit_backs_off(self):
        limited = HTTPError("example", 429, "rate limit", {}, None)
        success = io.BytesIO(b'{"result":"0x1"}')
        with patch("fork_cache.urlopen", side_effect=[limited, success]), patch("fork_cache.time.sleep") as sleep:
            self.assertEqual(fetch("eth_chainId", [])["result"], "0x1")
            sleep.assert_called_once_with(1)

    def test_fresh_directory_then_offline_replay(self):
        call = {"id": 7, "jsonrpc": "2.0", "method": "eth_getBalance", "params": [ALICE, hex(BLOCK)]}

        def balance(endpoint):
            with urlopen(Request(endpoint, json.dumps(call).encode()), timeout=2) as response:
                return json.load(response)["result"]

        with tempfile.TemporaryDirectory() as directory, patch("fork_cache.DATA", Path(directory) / "data"):
            with patch("fork_cache.fetch", return_value={"result": "0x9"}) as upstream:
                with cached_endpoint(False) as endpoint:
                    self.assertEqual(balance(endpoint), "0x9")
                    self.assertEqual(balance(endpoint), "0x9")
                upstream.assert_called_once()
            with patch("fork_cache.fetch", side_effect=AssertionError("offline contacted upstream")):
                with cached_endpoint(True) as endpoint:
                    self.assertEqual(balance(endpoint), "0x9")


if __name__ == "__main__":
    unittest.main()
