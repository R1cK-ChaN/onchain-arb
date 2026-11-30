"""Offline regression checks for the transaction order and fee report."""

import io
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

import replay


def event(block, tx_index, log_index, pool, usdc, weth):
    return {
        "block": block,
        "tx_index": tx_index,
        "log_index": log_index,
        "pool": pool,
        "usdc": usdc,
        "weth": weth,
        "tx": f"0x{block:08x}{tx_index:04x}",
    }


def report(events, parent, base_fees, receipt_prices):
    first, last = events[0]["block"], events[-1]["block"]

    def call(method, params):
        if method == "eth_getBlockByNumber":
            block = int(params[0], 16)
            return {
                "number": hex(block),
                "timestamp": hex(12 * block),
                "baseFeePerGas": hex(base_fees.get(block, 0)),
            }
        if method == "eth_getTransactionReceipt":
            gas, price = receipt_prices[params[0]]
            return {
                "from": "sender",
                "to": "target",
                "gasUsed": hex(gas),
                "effectiveGasPrice": hex(price),
                "logs": [],
            }
        raise AssertionError(method)

    output = io.StringIO()
    args = ["replay.py", "--to-block", str(last), "--blocks", str(last - first + 1)]
    with (
        patch.object(sys, "argv", args),
        patch.object(replay, "Rpc", return_value=Mock(call=call)),
        patch.object(replay, "parent_reserves", return_value=parent),
        patch.object(replay, "fetch_events", return_value=events),
        redirect_stdout(output),
    ):
        replay.main()
    return output.getvalue()


class HistoryTest(unittest.TestCase):
    def test_receipt_fee_includes_blob_gas(self):
        receipt = {
            "type": "0x3",
            "from": "sender",
            "to": "target",
            "gasUsed": hex(21_000),
            "effectiveGasPrice": hex(10**9),
            "blobGasUsed": hex(131_072),
            "blobGasPrice": hex(10**9),
            "logs": [],
        }
        rpc = Mock()
        rpc.call.side_effect = [receipt, {"baseFeePerGas": hex(10**9)}]
        reserves = (2000 * 10**6, 10**18)  # 2,000 USDC per ETH
        info = replay.describe_transaction(rpc, {"tx": "blob", "block": 100}, reserves)
        self.assertEqual(info["fee"], 304_144)  # micro-USDC

    def test_same_sender_pairs_can_have_intervening_transactions(self):
        depth = 1000 * 10**18
        stable = 2000 * 1000 * 10**6
        parent = {pool: (stable, depth) for pool in replay.POOLS}
        # The first three pairs use the transaction indices of the three
        # same-sender pairs in the audited window. All reserves are synthetic.
        for block, start, end, expected in (
            (26490745, 1, 2, "adjacent transactions"),
            (26492961, 29, 31, "1 intervening transaction"),
            (26495724, 1, 2, "adjacent transactions"),
            (26492826, 3, 23, "19 intervening transactions"),
            (100, 7, 7, "same transaction"),
        ):
            with self.subTest(block=block):
                events = [
                    event(block - 1, 0, 0, replay.UNI, stable, depth),
                    event(block - 1, 1, 1, replay.SUSHI, stable, depth),
                    event(block, start, 2, replay.SUSHI, stable * 102 // 100, depth),
                    event(block, end, 3, replay.SUSHI, stable, depth),
                ]
                receipts = {row["tx"]: (21000, 0) for row in events}
                self.assertIn(expected, report(events, parent, {}, receipts))

    def test_peak_and_receipt_fees_use_their_own_block_and_reserves(self):
        # Excursion 5. A second Uniswap Sync in the peak block changed the
        # conversion price again before the closing transaction in the next block.
        parent = {
            replay.UNI: (8362453511218, 4942416307895108503832),
            replay.SUSHI: (109317883297, 64899231639322926843),
        }
        events = [
            event(26495441, 8, 184, replay.SUSHI, 109435915945, 64829444018643118941),
            event(26495462, 128, 406, replay.UNI, 8395166777384, 4923214852921756015407),
            event(26495462, 140, 508, replay.UNI, 8385487525835, 4928914751003619214326),
            event(26495463, 288, 67, replay.UNI, 8372110985074, 4936813637211899315190),
        ]
        base_fees = {26495462: 48991566, 26495463: 51400297}
        receipts = {
            events[1]["tx"]: (263266, 48991566),
            events[3]["tx"]: (116856, 51405437),
        }
        output = report(events, parent, base_fees, receipts)
        self.assertIn("0.016708 USDC", output)  # 200,000 gas at the profit peak
        self.assertIn("fee 0.021993 USDC", output)
        self.assertIn("fee 0.010187 USDC", output)

    def test_repeated_reserves_do_not_count_as_changes(self):
        stable, depth = 2000 * 10**6, 10**18
        parent = {pool: (stable, depth) for pool in replay.POOLS}
        events = [
            event(10, 1, 0, replay.UNI, stable, depth),
            event(10, 1, 1, replay.SUSHI, stable, depth),
        ]
        output = report(events, parent, {}, {})
        for pool in parent:
            self.assertRegex(output, rf"{pool}\s+0 reserve changes")
        self.assertIn("0 transactions, 0 of them change both pools", output)

        events.extend([
            event(10, 2, 2, replay.SUSHI, stable + 1, depth),
            event(10, 3, 3, replay.SUSHI, stable + 1, depth),
            event(10, 3, 4, replay.UNI, stable, depth + 1),
        ])
        output = report(events, parent, {}, {})
        for pool in parent:
            self.assertRegex(output, rf"{pool}\s+1 reserve changes")
        self.assertIn("2 transactions, 0 of them change both pools", output)
