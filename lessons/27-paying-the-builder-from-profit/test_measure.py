import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from fork_cache import BLOCK, BLOCK_HASH, DATA, cached_endpoint, fetch, pinned_read
from measure import ALICE, BOB, GWEI, RECIPIENT, SUSHI, UNI, account_block, main, prepare_market


class MarketSetupTest(unittest.TestCase):
    def test_rejects_receipt_for_another_transaction(self):
        sent_hash = f"0x{1:064x}"
        receipt = {
            "transactionHash": f"0x{2:064x}", "status": "0x1", "blockNumber": hex(BLOCK + 1),
            "effectiveGasPrice": hex(2 * GWEI), "contractAddress": "0x" + "ab" * 20,
        }

        def rpc(method, *params):
            if method == "eth_sendTransaction":
                return sent_hash
            if method == "eth_getTransactionReceipt":
                self.assertEqual(params, (sent_hash,))
                return receipt

        with patch("measure.Path.read_text", return_value='{"bytecode":{"object":"0x00"}}'), \
             patch("measure.cast", return_value="0x"), self.assertRaisesRegex(RuntimeError, "hash"):
            prepare_market(rpc)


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

    @unittest.skipUnless((DATA / f"mainnet-{BLOCK}.json").is_file(), "requires the pinned fork inputs")
    def test_mined_floor_revert_pays_only_the_tip(self):
        with tempfile.TemporaryDirectory() as directory, patch("measure.DATA", Path(directory)):
            with patch("sys.argv", ["measure.py", "--offline"]):
                main()
            path = Path(directory) / "floor-blocks.json"
            self.assertTrue(path.exists(), "expected receipts for both mined floors")
            exact, higher = json.loads(path.read_text())

        self.assertEqual(exact["block"]["parentHash"], higher["block"]["parentHash"])
        self.assertEqual(exact["balanceBefore"], higher["balanceBefore"])
        kept = 81_461_393_364_047_130
        cases = (
            (exact, kept, "0x1", 171_581, 244_384_180_092_141_387),
            (higher, kept + 1, "0x0", 181_632, 0),
        )
        for record, floor, status, gas, payment in cases:
            with self.subTest(floor=floor):
                block = record["block"]
                transaction, = block["transactions"]
                receipt, = record["receipts"]
                self.assertEqual(transaction["from"].lower(), BOB)
                self.assertEqual(int(transaction["input"][-128:-64], 16), 7500)
                self.assertEqual(int(transaction["input"][-64:], 16), floor)
                self.assertEqual(receipt["status"], status)
                self.assertEqual(int(receipt["gasUsed"], 16), gas)
                self.assertEqual(record["balanceAfter"] - record["balanceBefore"], gas * 10**9 + payment)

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
        for header, wait in ((None, 1), ("invalid", 1), ("0", 1), ("120", 120),
                             ("Thu, 01 Jan 1970 00:02:00 GMT", 120)):
            with self.subTest(header=header):
                headers = {"Retry-After": header} if header is not None else {}
                limited = HTTPError("example", 429, "rate limit", headers, None)
                success = io.BytesIO(b'{"jsonrpc":"2.0","id":1,"result":"0x1"}')
                with patch("fork_cache.urlopen", side_effect=[limited, success]), \
                     patch("fork_cache.time.time", return_value=0), patch("fork_cache.time.sleep") as sleep:
                    self.assertEqual(fetch("eth_chainId", [])["result"], "0x1")
                    sleep.assert_called_once_with(wait)

    def test_rejects_foreign_response_id(self):
        for reply_id in (999, None, True, "1"):
            with self.subTest(reply_id=reply_id):
                reply = {"jsonrpc": "2.0", "id": reply_id, "result": "0x1"}
                with patch("fork_cache.urlopen", return_value=io.BytesIO(json.dumps(reply).encode())):
                    with self.assertRaisesRegex(RuntimeError, "ID"):
                        fetch("eth_chainId", [])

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


class PairSourceTest(unittest.TestCase):
    def test_pair_addresses_match_the_cited_fact(self):
        lesson = Path(__file__).resolve().parent
        facts = (lesson.parents[1] / "docs/protocol-facts.md").read_text()
        entry = facts.split("### PF-103\n", 1)[1].split("\n### ", 1)[0]
        contract = (lesson / "src/ProfitBid.sol").read_text()
        for address in (UNI, SUSHI):
            self.assertIn(address, entry)
            self.assertIn(address, contract)
        for name in ("measure.py", "src/ProfitBid.sol", "README.md", "README.zh.md"):
            with self.subTest(source=name):
                self.assertTrue("PF-103" in (lesson / name).read_text(), f"{name} should cite the pair addresses")


if __name__ == "__main__":
    unittest.main()
