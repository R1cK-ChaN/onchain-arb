"""Offline checks for the block accounting and the state used by each read."""

import unittest
from unittest.mock import Mock

from measure import MULTICALL3, account_block, decode_balances, measure, measure_pair


RECIPIENT = "0x" + "aa" * 20
SENDER = "0x" + "bb" * 20
PARENT = "0x" + "12" * 32
BLOCK = "0x" + "34" * 32
GAS = 21_000
WEI = 10**18


def header(*transactions):
    return {
        "number": "0x64", "hash": BLOCK, "parentHash": PARENT, "timestamp": "0x81",
        "miner": RECIPIENT, "baseFeePerGas": "0x5", "extraData": "0xff4142",
        "gasUsed": hex(GAS * len(transactions)), "transactions": list(transactions),
        "withdrawals": [{"address": RECIPIENT, "amount": "0x3"}, {"address": SENDER, "amount": "0x1"}],
    }


def tx(index, sender, dest, value, tx_type=2):
    return {
        "hash": f"0x{index:064x}", "from": sender, "to": dest,
        "value": hex(value), "type": hex(tx_type),
    }


def receipt(transaction, price, status=1):
    return {
        "blockHash": BLOCK, "blockNumber": "0x64", "transactionHash": transaction["hash"],
        "gasUsed": hex(GAS), "effectiveGasPrice": hex(price), "status": hex(status),
    }


class MeasureTest(unittest.TestCase):
    def test_reconciles_withdrawals_tips_direct_and_recipient_spending(self):
        paying = tx(1, SENDER, RECIPIENT, WEI)
        outgoing = tx(2, RECIPIENT, SENDER, 2 * WEI)
        block = header(paying, outgoing)
        receipts = [receipt(outgoing, 5), receipt(paying, 7)]
        before = 10 * WEI + 17
        spent = 2 * WEI + GAS * 5
        after = before + WEI + GAS * 2 + 3 * 10**9 - spent

        rpc = Mock()
        rpc.call.return_value = block
        rpc.batch.return_value = [receipts, hex(before), hex(after)]
        row = measure(rpc, 100)
        rpc.call.assert_called_once_with("eth_getBlockByNumber", ["0x64", True])
        rpc.batch.assert_called_once_with([
            ("eth_getBlockReceipts", [BLOCK]),
            ("eth_getBalance", [RECIPIENT, {"blockHash": PARENT, "requireCanonical": True}]),
            ("eth_getBalance", [RECIPIENT, {"blockHash": BLOCK, "requireCanonical": True}]),
        ])
        self.assertEqual((row["number"], row["hash"], row["parent_hash"]), (100, BLOCK, PARENT))
        self.assertEqual((row["timestamp"], row["label"], row["status"]), (129, "?AB", "ok"))
        self.assertEqual((row["burned"], row["priority"], row["direct"]), (GAS * 10, GAS * 2, WEI))
        self.assertEqual((row["recipient_spent"], row["withdrawn"]), (spent, 3 * 10**9))

    def test_failed_value_self_transfer_and_blob_fee_leave_zero(self):
        failed = tx(1, RECIPIENT, SENDER, WEI, tx_type=3)
        self_transfer = tx(2, RECIPIENT, RECIPIENT, WEI)
        block = header(failed, self_transfer)
        block["blobGasUsed"] = "0x20000"
        block["withdrawals"] = []
        failed_receipt = dict(receipt(failed, 8, status=0), blobGasUsed="0x20000", blobGasPrice="0x3")
        receipts = [failed_receipt, receipt(self_transfer, 6)]
        spent = GAS * (8 + 6) + 131072 * 3
        priority = GAS * (3 + 1)
        row = account_block(block, receipts, WEI, WEI + priority - spent)
        self.assertEqual((row["direct"], row["recipient_spent"]), (0, spent))
        self.assertEqual(row["burned"], GAS * 10 + 131072 * 3)

    def test_third_party_blob_fee_is_burned(self):
        blob = tx(1, SENDER, RECIPIENT, 0, tx_type=3)
        block = header(blob)
        block["blobGasUsed"] = "0x20000"
        block["withdrawals"] = []
        paid = dict(receipt(blob, 8), blobGasUsed="0x20000", blobGasPrice="0x3")
        priority = GAS * 3
        row = account_block(block, [paid], WEI, WEI + priority)
        self.assertEqual(row["burned"], 498_216)
        self.assertEqual(row["blob_burned"], 393_216)
        self.assertEqual((row["priority"], row["recipient_spent"], row["direct"]), (priority, 0, 0))

    def test_receipt_blob_gas_total_must_match_header(self):
        # Blob gas and price from the five blob receipts in block 26527992.
        gas_used = [393_216, 524_288, 655_360, 786_432, 131_072]
        blobs = [tx(i, SENDER, RECIPIENT, 0, tx_type=3) for i in range(len(gas_used))]
        block = dict(header(*blobs), blobGasUsed=hex(2_490_368))
        receipts = [dict(receipt(blob, 8), blobGasUsed=hex(gas), blobGasPrice=hex(14_413_666))
                    for blob, gas in zip(blobs, gas_used)]
        row = account_block(block, receipts, 0, 0)
        self.assertEqual(row["blob_burned"], 2_490_368 * 14_413_666)
        receipts[0]["blobGasUsed"] = hex(393_216 - 131_072)
        with self.assertRaisesRegex(ValueError, "blob gas total"):
            account_block(block, receipts, 0, 0)

    def test_blob_receipt_requires_header_blob_gas(self):
        blob = tx(1, SENDER, RECIPIENT, 0, tx_type=3)
        paid = dict(receipt(blob, 8), blobGasUsed="0x20000", blobGasPrice="0x3")
        with self.assertRaisesRegex(ValueError, "blob gas total"):
            account_block(header(blob), [paid], 0, 0)

    def test_incomplete_third_party_blob_receipt_is_rejected(self):
        blob = tx(1, SENDER, RECIPIENT, 0, tx_type=3)
        rpc = Mock()
        rpc.call.return_value = header(blob)
        for fields in ({"blobGasUsed": "0x20000"}, {"blobGasPrice": "0x3"}):
            rpc.batch.return_value = [[dict(receipt(blob, 8), **fields)], "0x0", "0x0"]
            with self.subTest(fields=fields), self.assertRaisesRegex(RuntimeError, "blobGas"):
                measure(rpc, 100)

    def test_negative_remainder_is_preserved(self):
        row = account_block(header(), [], 10, 3 * 10**9 + 7)
        self.assertEqual(row["direct"], -3)

    def test_invalid_receipt_set_or_chain_is_rejected(self):
        first = tx(1, SENDER, RECIPIENT, 0)
        second = tx(2, SENDER, RECIPIENT, 0)
        block = header(first, second)
        a, b = receipt(first, 7), receipt(second, 5)
        for receipts in ([a], [a, a], [a, b, b], [a, dict(b, blockHash=PARENT)],
                         [a, dict(b, blockNumber="0x65")], [a, dict(b, gasUsed="0x0")]):
            with self.subTest(receipts=receipts), self.assertRaises(ValueError):
                account_block(block, receipts, 7, 7)

    def test_unavailable_state_cannot_be_measured_as_zero(self):
        rpc = Mock()
        rpc.call.return_value = header()
        rpc.batch.return_value = [[], None, "0x0"]
        with self.assertRaisesRegex(RuntimeError, "block 100"):
            measure(rpc, 100)
        rpc.call.return_value = None
        with self.assertRaisesRegex(RuntimeError, "block 100"):
            measure(rpc, 100)
        self.assertEqual(rpc.batch.call_count, 1)


def pair_headers(second_recipient):
    first = header()
    first["withdrawals"] = []
    second = dict(first, miner=second_recipient, number="0x65", hash="0x" + "56" * 32,
                  parentHash=BLOCK, timestamp="0x8d")
    return first, second


def balance_reply(end_first, start_second):
    words = [32, 2, 64, 192, 1, 64, 32, end_first, 1, 64, 32, start_second]
    return "0x" + "".join(f"{word:064x}" for word in words)


class MeasurePairTest(unittest.TestCase):
    def test_different_recipients_use_multicall_at_the_shared_state(self):
        first, second = pair_headers(SENDER)
        before, end_first, start_second, after = (10**20 + i for i in (3, 6, 10, 15))
        rpc = Mock()
        rpc.batch.side_effect = [
            [first, second], [[], [], hex(before), balance_reply(end_first, start_second), hex(after)],
        ]
        rows = measure_pair(rpc, 100)
        self.assertEqual(rows, [account_block(first, [], before, end_first),
                                account_block(second, [], start_second, after)])
        self.assertEqual([row["direct"] for row in rows], [3, 5])
        self.assertEqual(rpc.batch.call_args_list[0].args[0], [
            ("eth_getBlockByNumber", ["0x64", True]), ("eth_getBlockByNumber", ["0x65", True]),
        ])
        receipts1, receipts2, left, middle, right = rpc.batch.call_args_list[1].args[0]
        self.assertEqual([receipts1, receipts2], [
            ("eth_getBlockReceipts", [BLOCK]), ("eth_getBlockReceipts", [second["hash"]]),
        ])
        self.assertEqual(left, ("eth_getBalance", [RECIPIENT, {"blockHash": PARENT, "requireCanonical": True}]))
        self.assertEqual(right, ("eth_getBalance", [SENDER, {"blockHash": second["hash"], "requireCanonical": True}]))
        method, (call, state) = middle
        self.assertEqual((method, call["to"], state), ("eth_call", MULTICALL3, {
            "blockHash": BLOCK, "requireCanonical": True,
        }))
        calldata = bytes.fromhex(call["data"][2:])
        self.assertEqual(calldata[:4].hex(), "82ad56cb")
        data = calldata[4:]
        def abi_word(offset):
            return int.from_bytes(data[offset:offset + 32], "big")
        self.assertEqual([abi_word(i) for i in (0, 32, 64, 96)], [32, 2, 64, 256])
        for offset, address in ((128, RECIPIENT), (320, SENDER)):
            self.assertEqual([abi_word(offset + i) for i in (0, 32, 64, 96)], [int(MULTICALL3, 16), 0, 96, 36])
            self.assertEqual(data[offset + 128:offset + 132].hex(), "4d2301cc")
            self.assertEqual(abi_word(offset + 132), int(address, 16))

    def test_same_recipient_reuses_one_shared_balance(self):
        first, second = pair_headers(RECIPIENT.upper().replace("0X", "0x"))
        rpc = Mock()
        rpc.batch.side_effect = [[first, second], [[], [], "0x2", "0x5", "0xa"]]
        rows = measure_pair(rpc, 100)
        self.assertEqual([row["direct"] for row in rows], [3, 5])
        calls = rpc.batch.call_args_list[1].args[0]
        self.assertEqual([method for method, _ in calls], ["eth_getBlockReceipts"] * 2 + ["eth_getBalance"] * 3)
        self.assertEqual(calls[3][1], [RECIPIENT, {"blockHash": BLOCK, "requireCanonical": True}])

    def test_invalid_multicall_output_or_failed_subcall(self):
        good = balance_reply(7, 8)
        failed = good[:2 + 4 * 64] + "0" * 64 + good[2 + 5 * 64:]
        for bad in (None, "0x", good[:-2], good + "00", good[2:], "0xzz" + good[4:], failed):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                decode_balances(bad)
        rpc = Mock()
        rpc.batch.side_effect = [pair_headers(SENDER), [[], [], "0x0", failed, "0x1"]]
        with self.assertRaisesRegex(RuntimeError, "Multicall3"):
            measure_pair(rpc, 100)

    def test_wrong_height_or_broken_link_fails_before_reading_receipts(self):
        first, second = pair_headers(SENDER)
        for other in (dict(second, number="0x66"), dict(second, parentHash=PARENT)):
            rpc = Mock()
            rpc.batch.return_value = [first, other]
            with self.assertRaises(RuntimeError):
                measure_pair(rpc, 100)
            self.assertEqual(rpc.batch.call_count, 1)


if __name__ == "__main__":
    unittest.main()
