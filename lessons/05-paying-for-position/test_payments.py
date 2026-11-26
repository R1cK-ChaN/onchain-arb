"""Offline checks for payments.py.

Run: python3 -m unittest discover -s lessons/05-paying-for-position
"""

import unittest

from payments import account_block, position_stats, printable

GWEI = 10**9
ETH = 10**18
BUILDER = "0x" + "b1" * 20
PROPOSER = "0x" + "c2" * 20
ALICE = "0x" + "a1" * 20
BASE_FEE = 10 * GWEI


def tx(tx_hash, sender, to, value=0):
    return {"hash": tx_hash, "from": sender, "to": to, "value": hex(value)}


def receipt(tx_hash, gas_used, price):
    return {"transactionHash": tx_hash, "gasUsed": hex(gas_used), "effectiveGasPrice": hex(price)}


def block(transactions, withdrawals=()):
    return {
        "number": hex(100),
        "miner": BUILDER,
        "baseFeePerGas": hex(BASE_FEE),
        "extraData": "0x" + b"test builder".hex(),
        "transactions": transactions,
        "withdrawals": list(withdrawals),
    }


class AccountBlockTest(unittest.TestCase):
    def test_direct_payment_is_what_priority_fees_do_not_explain(self):
        # Alice pays a 2 gwei tip on 100,000 gas: 0.0002 ETH of priority fee.
        # A searcher pays no tip but its contract sends the builder 0.5 ETH.
        # The builder then sends 0.4 ETH on, at the base fee, using 21,000 gas.
        transactions = [
            tx("0x01", ALICE, PROPOSER),
            tx("0x02", ALICE, ALICE),
            tx("0x03", BUILDER, PROPOSER, value=4 * ETH // 10),
        ]
        receipts = [
            receipt("0x01", 100_000, BASE_FEE + 2 * GWEI),
            receipt("0x02", 300_000, BASE_FEE),
            receipt("0x03", 21_000, BASE_FEE),
        ]
        priority = 100_000 * 2 * GWEI
        direct = 5 * ETH // 10
        builder_spent = 4 * ETH // 10 + 21_000 * BASE_FEE
        before = 10 * ETH
        after = before + priority + direct - builder_spent

        result = account_block(block(transactions), receipts, before, after)

        self.assertEqual(result["priority"], priority)
        self.assertEqual(result["direct"], direct)
        self.assertEqual(result["passed_on"], 4 * ETH // 10)
        self.assertEqual(result["burned"], 421_000 * BASE_FEE)
        self.assertEqual(result["sent_to"][PROPOSER], 4 * ETH // 10)
        self.assertEqual(result["label"], "test builder")

    def test_block_without_direct_payment_balances_to_zero(self):
        transactions = [tx("0x01", ALICE, PROPOSER)]
        receipts = [receipt("0x01", 50_000, BASE_FEE + GWEI)]
        result = account_block(block(transactions), receipts, 0, 50_000 * GWEI)
        self.assertEqual(result["direct"], 0)

    def test_withdrawal_to_the_fee_recipient_is_not_a_payment(self):
        withdrawals = [
            {"address": BUILDER, "amount": hex(3 * GWEI)},  # PF-10: amount is in gwei
            {"address": ALICE, "amount": hex(7 * GWEI)},
        ]
        result = account_block(block([], withdrawals), [], 0, 3 * GWEI * GWEI)
        self.assertEqual(result["direct"], 0)


class PositionStatsTest(unittest.TestCase):
    def test_counts_zero_fee_transactions_at_the_top_and_elsewhere(self):
        def t(sender, per_gas):
            return {"from": sender, "gas_used": 1, "priority": per_gas, "priority_per_gas": per_gas}

        blocks = [{"transactions": [t("s", 0), t("a", 5), t("b", 0), t("c", 3), t("d", 0)]}]
        top, rest, in_fee_order, pairs, senders = position_stats(blocks)
        self.assertEqual(top, {"count": 3, "zero": 2})
        self.assertEqual(rest, {"count": 2, "zero": 1})
        self.assertEqual((in_fee_order, pairs), (2, 4))  # 5>=0 and 3>=0
        self.assertEqual(dict(senders), {"s": 1, "b": 1})


class PrintableTest(unittest.TestCase):
    def test_replaces_control_and_invalid_bytes(self):
        self.assertEqual(printable(b"\x01geth\xff go"), "?geth? go")


if __name__ == "__main__":
    unittest.main()
