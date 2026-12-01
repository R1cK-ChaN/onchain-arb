"""Offline checks for payments.py.

Run: python3 -m unittest discover -s lessons/05-paying-for-position
"""

import unittest

from payments import account_block, position_stats, printable, share

GWEI = 10**9
ETH = 10**18
BUILDER = "0x" + "b1" * 20
PROPOSER = "0x" + "c2" * 20
ALICE = "0x" + "a1" * 20
BASE_FEE = 10 * GWEI


def tx(tx_hash, sender, to, value=0):
    return {"hash": tx_hash, "from": sender, "to": to, "value": hex(value)}


def receipt(tx_hash, gas_used, price, status=1):
    return {
        "transactionHash": tx_hash,
        "gasUsed": hex(gas_used),
        "effectiveGasPrice": hex(price),
        "status": hex(status),
    }


def block(transactions, gas_used, withdrawals=()):
    return {
        "number": hex(100),
        "timestamp": hex(1_700_000_000),
        "miner": BUILDER,
        "baseFeePerGas": hex(BASE_FEE),
        "gasUsed": hex(gas_used),
        "extraData": "0x" + b"test builder".hex(),
        "transactions": transactions,
        "withdrawals": list(withdrawals),
    }


class AccountBlockTest(unittest.TestCase):
    def test_rejects_inconsistent_receipt(self):
        header = block([tx("0x01", ALICE, PROPOSER)], 21_000)
        header["baseFeePerGas"] = hex(5)
        for gas_used, price in ((1, 7), (21_000, 4)):
            with self.subTest(gas_used=gas_used, price=price), self.assertRaises(ValueError):
                account_block(header, [receipt("0x01", gas_used, price)], 0, 42_000)

    def test_residual_equals_known_payment_when_all_outflows_are_accounted_for(self):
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

        result = account_block(block(transactions, 421_000), receipts, before, after)

        self.assertEqual(result["priority"], priority)
        self.assertEqual(result["residual"], direct)
        self.assertEqual(result["passed_on"], 4 * ETH // 10)
        self.assertEqual(result["burned"], 421_000 * BASE_FEE)
        self.assertEqual(result["sent_to"][PROPOSER], 4 * ETH // 10)
        self.assertEqual(result["label"], "test builder")

    def test_block_without_direct_payment_balances_to_zero(self):
        transactions = [tx("0x01", ALICE, PROPOSER)]
        receipts = [receipt("0x01", 50_000, BASE_FEE + GWEI)]
        result = account_block(block(transactions, 50_000), receipts, 0, 50_000 * GWEI)
        self.assertEqual(result["residual"], 0)

    def test_withdrawal_to_the_fee_recipient_is_not_a_payment(self):
        withdrawals = [
            {"address": BUILDER, "amount": hex(3 * GWEI)},  # PF-10: amount is in gwei
            {"address": ALICE, "amount": hex(7 * GWEI)},
        ]
        result = account_block(block([], 0, withdrawals), [], 0, 3 * GWEI * GWEI)
        self.assertEqual(result["residual"], 0)

    def test_reverted_recipient_transfer_pays_only_fees(self):
        transactions = [tx("0x01", BUILDER, PROPOSER, ETH)]
        receipts = [receipt("0x01", 35_000, BASE_FEE, status=0)]
        before = 10 * ETH
        result = account_block(block(transactions, 35_000), receipts, before, before - 35_000 * BASE_FEE)
        self.assertEqual((result["residual"], result["passed_on"], result["sent_to"]), (0, 0, {}))

    def test_successful_self_transfer_pays_only_fees(self):
        transactions = [tx("0x01", BUILDER, "0x" + BUILDER[2:].upper(), ETH)]
        receipts = [receipt("0x01", 21_000, BASE_FEE)]
        before = 10 * ETH
        result = account_block(block(transactions, 21_000), receipts, before, before - 21_000 * BASE_FEE)
        self.assertEqual((result["residual"], result["passed_on"], result["sent_to"]), (0, 0, {}))

    def test_successful_contract_creation_records_endowment_at_created_address(self):
        transactions = [tx("0x01", BUILDER, None, ETH)]
        receipts = [dict(receipt("0x01", 80_000, BASE_FEE), contractAddress=PROPOSER)]
        before = 10 * ETH
        after = before - ETH - 80_000 * BASE_FEE
        result = account_block(block(transactions, 80_000), receipts, before, after)
        self.assertEqual(result["residual"], 0)
        self.assertEqual(result["sent_to"], {PROPOSER: ETH})
        self.assertEqual(result["passed_on"], ETH)

    def test_blob_fee_is_burned_and_debited_only_to_its_sender(self):
        fees = 21_000 * BASE_FEE + 131_072 * 7
        for sender in (BUILDER, ALICE):
            with self.subTest(sender=sender):
                transactions = [dict(tx("0x01", sender, PROPOSER), type="0x3")]
                charged = receipt("0x01", 21_000, BASE_FEE)
                charged.update(blobGasUsed=hex(131_072), blobGasPrice=hex(7))
                before = 10 * ETH
                after = before - fees if sender == BUILDER else before
                result = account_block(block(transactions, 21_000), [charged], before, after)
                self.assertEqual((result["residual"], result["burned"]), (0, 210_000_000_917_504))
                self.assertEqual(result["blob_burned"], 917_504)
                self.assertEqual(result["priority"], 0)

    def test_residual_nets_internal_inflow_and_outflow(self):
        # A contract recipient receives 5 ETH and sends 3 ETH during Alice's call.
        transactions = [tx("0x01", ALICE, BUILDER, 5 * ETH)]
        receipts = [receipt("0x01", 60_000, BASE_FEE)]
        result = account_block(block(transactions, 60_000), receipts, 0, 2 * ETH)
        self.assertEqual(result["residual"], 2 * ETH)
        self.assertEqual(result["direct"], result["residual"])
        self.assertEqual((result["passed_on"], result["sent_to"]), (0, {}))


class PositionStatsTest(unittest.TestCase):
    def test_fee_order_compares_tips_per_gas_and_counts_ties(self):
        transactions = [
            {
                "from": ALICE,
                "priority_per_gas": rate,
                "gas_used": gas_used,
                "priority": rate * gas_used,
            }
            for rate, gas_used in [(2, 21_000), (1, 100_000), (1, 21_000)]
        ]
        _, _, in_fee_order, pairs, _ = position_stats([{"transactions": transactions}])
        self.assertEqual((in_fee_order, pairs), (2, 2))

    def test_counts_zero_fee_transactions_at_the_top_and_elsewhere(self):
        def t(sender, per_gas):
            return {"from": sender, "gas_used": 1, "priority": per_gas, "priority_per_gas": per_gas}

        blocks = [{"transactions": [t("s", 0), t("a", 5), t("b", 0), t("c", 3), t("d", 0)]}]
        top, rest, in_fee_order, pairs, senders = position_stats(blocks)
        self.assertEqual(top, {"count": 3, "zero": 2})
        self.assertEqual(rest, {"count": 2, "zero": 1})
        self.assertEqual((in_fee_order, pairs), (2, 4))  # 5>=0 and 3>=0
        self.assertEqual(dict(senders), {"s": 1, "b": 1})


class ShareTest(unittest.TestCase):
    def test_small_positive_share_is_distinct_from_zero(self):
        self.assertEqual(share(1, 10_000), "<0.1%")
        self.assertEqual(share(0, 10_000), "0.0%")
        self.assertEqual(share(10, 10_000), "0.1%")
        self.assertEqual(share(0, 0), "n/a")


class PrintableTest(unittest.TestCase):
    def test_replaces_control_and_invalid_bytes(self):
        self.assertEqual(printable(b"\x01geth\xff go"), "?geth? go")


if __name__ == "__main__":
    unittest.main()
