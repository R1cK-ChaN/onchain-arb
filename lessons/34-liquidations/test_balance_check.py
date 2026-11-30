import unittest

from balance_check import change, check_payment


SENDER = "0x" + "12" * 20
RECIPIENT = "0x" + "34" * 20
EXECUTOR = "0x" + "56" * 20
TX = "0x" + "78" * 32


class BalanceCheckTests(unittest.TestCase):
    def setUp(self):
        self.receipt = {"from": SENDER, "to": EXECUTOR, "transactionHash": TX}
        self.block = {"miner": RECIPIENT}
        self.trace = [
            {"type": "call", "traceAddress": [], "subtraces": 1, "transactionHash": TX,
             "action": {"callType": "call", "from": SENDER, "to": EXECUTOR, "value": "0x0"}},
            {"type": "call", "traceAddress": [0], "subtraces": 0, "transactionHash": TX,
             "action": {"callType": "call", "from": EXECUTOR, "to": RECIPIENT, "value": "0x7"}},
        ]
        self.accounts = {SENDER: {"nonce": {"*": {"from": "0x0", "to": "0x1"}}},
                         RECIPIENT: {"balance": {"*": {"from": "0x5", "to": "0x10"}}}}
        self.replay = {"transactionHash": TX, "stateDiff": self.accounts}
        self.summary = {"tip_wei": 4, "direct_wei": 7}

    def payment(self):
        return check_payment(self.receipt, self.block, self.trace, self.replay, self.summary)

    def test_transaction_balance_delta_less_only_the_tip(self):
        self.assertEqual(self.payment(), 7)
        self.accounts[RECIPIENT]["balance"] = {"+": "0xb"}
        self.assertEqual(self.payment(), 7)
        self.assertEqual(change({"-": "0x7"}), -7)

    def test_unchanged_or_omitted_recipient(self):
        self.trace = [{**self.trace[0], "subtraces": 0}]
        self.summary = {"tip_wei": 0, "direct_wei": 0}
        self.accounts[RECIPIENT]["balance"] = "="
        self.assertEqual(self.payment(), 0)
        del self.accounts[RECIPIENT]
        self.assertEqual(self.payment(), 0)
        del self.accounts[SENDER]
        with self.assertRaises(ValueError):
            self.payment()

    def test_mismatch_hash_fees_and_outgoing_value(self):
        self.replay["transactionHash"] = "0x" + "ff" * 32
        with self.assertRaisesRegex(ValueError, "different transaction"):
            self.payment()
        self.replay["transactionHash"] = TX
        self.summary["tip_wei"] = 5
        with self.assertRaisesRegex(ValueError, "disagree"):
            self.payment()
        self.summary["tip_wei"] = 4
        self.trace[1]["subtraces"] = 1
        self.trace.append({"type": "call", "traceAddress": [0, 0], "subtraces": 0,
                           "action": {"callType": "call", "from": RECIPIENT, "to": EXECUTOR, "value": "0x1"}})
        with self.assertRaisesRegex(ValueError, "sent ETH"):
            self.payment()
        self.block["miner"] = SENDER
        with self.assertRaisesRegex(ValueError, "paid this transaction"):
            self.payment()


if __name__ == "__main__":
    unittest.main()
