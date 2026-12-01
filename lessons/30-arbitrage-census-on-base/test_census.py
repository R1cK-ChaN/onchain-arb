"""Check the accounting and the report on small, hand-made Base receipts."""

import re
import unittest
from pathlib import Path
from unittest.mock import ANY, patch

import census
import pools


TOKEN = '0x' + 'f' * 40
SENDER = '0x' + '1' * 40
TARGET = '0x' + '2' * 40
POOL_A = '0x' + 'a' * 40
POOL_B = '0x' + 'b' * 40


def receipt(index, token, amount, gain):
    def swap(addr, values):
        return {"address": addr, "topics": [pools.AERO_SWAP, '0x' + '0' * 64, '0x' + '0' * 64],
                "data": '0x' + ''.join(f'{n:064x}' for n in values)}

    tx = {"type": "0x2", "gasUsed": "0x2", "effectiveGasPrice": "0x3", "l1Fee": "0x7",
          "transactionHash": f"0x{index:064x}", "transactionIndex": hex(index),
          "status": "0x1", "from": SENDER, "to": TARGET,
          "logs": [swap(POOL_A, (amount, 0, 0, 25)), swap(POOL_B, (0, 25, amount + gain, 0))]}
    return tx, dict.fromkeys([POOL_A, POOL_B], pools.Pool(pools.AERODROME, token, TOKEN))


class ReportTests(unittest.TestCase):
    def test_unverified_emitters_count_even_after_an_earlier_rejection(self):
        tx, known = receipt(0, census.WETH, 100, 1)
        first, second = tx["logs"]
        unknown = dict(second, address="0x" + "c" * 40)
        v4 = dict(first, address=pools.V4_MANAGER, topics=[pools.V4_SWAP])
        # The shapes of Base 64,255,512 position 57 and 64,255,779 position 29.
        unresolved = dict(tx, logs=[v4, unknown, unknown])
        unsupported = dict(tx, logs=[dict(first, data="0x"), unknown, second])
        receipts = [unresolved, unsupported, dict(tx, logs=[first, unknown]),
                    dict(tx, logs=[unknown]), dict(unresolved, status="0x0")]
        parent = {"number": 12, "timestampMs": 1000, "hash": "parent"}
        block = {"number": 13, "timestampMs": 1200, "hash": "first", "receipts": receipts}
        with patch.object(census.chain, "load_window", return_value=(parent, [block])), \
             patch.object(pools, "get_pools", return_value=known):
            report = census.scan(13, 13, offline=True)
        reasons = {"unresolved_v4": 1, "unsupported_swap": 1, "unknown_pool": 1}
        self.assertEqual(report["receipts_by_result"], {**reasons, "failed": 1, "fewer_than_two_swaps": 1})
        self.assertEqual(report["candidates_with_unverified_pool_by_result"], reasons)
        self.assertEqual(report["unresolved_with_only_unofficial_v4"], 0)

    def test_single_unofficial_manager_and_losing_openings_are_counted_separately(self):
        loss, known = receipt(0, census.WETH, 100, -2)
        even, _ = receipt(1, census.WETH, 100, 0)
        first, last = loss["logs"]
        fake = dict(first, topics=[pools.V4_SWAP])
        rejected = dict(loss, logs=[fake, first, last])
        parent = {"number": 1, "timestampMs": 1000, "hash": "parent"}
        block = {"number": 2, "timestampMs": 1200, "hash": "child", "receipts": [loss, even, rejected]}
        with patch.object(census.chain, "load_window", return_value=(parent, [block])), \
             patch.object(pools, "get_pools", return_value=known):
            report = census.scan(2, 2, offline=True)
        self.assertEqual(report["unresolved_with_only_unofficial_v4"], 1)
        self.assertEqual(report["losing_openings"], 1)
        self.assertEqual(report["receipts_by_result"], {"no_gain": 2, "unresolved_v4": 1})
        self.assertEqual(report["blocks_with_two_leading_deposits"], 0)

    def test_ethereum_comparison_uses_archived_window(self):
        archived_rows = (
            "https://github.com/R1cK-ChaN/onchain-arb/blob/"
            "272b8b7f225ab57963e237c9da44d30bfd1b3662/"
            "lessons/21-atomic-arbitrage-census/transactions.md"
        )
        for name in ("README.md", "README.zh.md"):
            with self.subTest(name=name):
                report = Path(__file__).with_name(name).read_text(encoding="utf-8")
                row_links = re.findall(r"\]\(([^)\s]*transactions\.md)\)", report)
                self.assertEqual(set(row_links), {archived_rows})
                introduction = report.partition("\n## ")[0]
                self.assertIn("26,527,425–26,527,474", introduction)

    def test_run_with_deposits_usdc_and_a_subsecond_window(self):
        parent = {"number": 12, "timestampMs": 1000, "hash": "parent"}
        tx, known = receipt(2, census.USDC, 5_000_000, 11_123)
        deposit = dict(tx, type="0x7e", logs=[])
        block = {"number": 13, "timestamp": 1, "timestampMs": 1200, "hash": "first",
                 "receipts": [dict(deposit, transactionIndex="0x0"),
                              dict(deposit, transactionIndex="0x1"), tx]}
        with patch.object(census.chain, 'load_window', return_value=(parent, [block])), \
             patch.object(pools, 'get_pools', return_value=known) as read:
            report = census.scan(13, 13, offline=True)
        read.assert_called_once_with(block, set(known), ANY)
        self.assertEqual(report['receipts_by_result'], {'fewer_than_two_swaps': 2, 'arbitrage': 1})
        self.assertEqual(report["blocks_with_two_leading_deposits"], 1)
        self.assertEqual(report["matched_signature_groups"], {"other_base": 1})
        self.assertEqual(report['elapsed_ms'], 200)
        self.assertEqual(report['arbitrages_per_minute'], '300')
        self.assertEqual(report['arbitrages_per_block'], '1')
        self.assertEqual(report['transactions_by_target'], {TARGET: 1})
        self.assertEqual(report['transactions_by_sender'], {SENDER: 1})
        self.assertEqual(report['transactions_by_pool_count'], {2: 1})
        row, = report['transactions']
        self.assertEqual((row['position'], row['transactions_in_block']), (3, 3))
        self.assertEqual(report['position_counts'], {'first': 0, 'first_three': 1, 'first_tenth': 0})
        self.assertEqual((row['gross_usdc'], row['gross_weth']), ('0.011123', None))
        self.assertEqual((row['l2_execution_wei'], row['l1_data_wei'], row['operator_wei'], row['total_fee_wei']),
                         (6, 7, 0, 13))
        self.assertIsNone(report['weth_routes']['fees_as_pct_of_total_gain'])

    def test_operator_regimes_and_missing_fee_fields(self):
        tx, _ = receipt(0, census.WETH, 100, 20)
        tx.update(operatorFeeScalar=hex(750_000), operatorFeeConstant='0xa')
        self.assertEqual(census.fee_parts(tx, census.chain.JOVIAN - 1), (6, 7, 11))
        jovian_tx = dict(tx, daFootprintGasScalar='0x0')
        self.assertEqual(census.fee_parts(jovian_tx, census.chain.JOVIAN), (6, 7, 150_000_010))
        self.assertEqual(census.fee_parts({'type': '0x7e'}, census.chain.JOVIAN), (0, 0, 0))
        del tx['operatorFeeConstant']
        with self.assertRaises(ValueError):
            census.fee_parts(tx, census.chain.JOVIAN - 1)
        del tx['l1Fee']
        with self.assertRaises(KeyError):
            census.fee_parts(tx, census.chain.JOVIAN - 1)

    def test_fees_as_share_of_weth_gain_and_exact_medians(self):
        tx, known = receipt(10, census.WETH, 100, 20)
        _, cycle = census.detect.receipt_cycle(tx, known)
        row = census.transaction({'number': 12, 'timestamp': 1, 'receipts': [None] * 101}, tx, cycle)
        self.assertEqual(row['gross_weth'], '0.00000000000000002')
        other = dict(row, gross_raw=80, position=12, total_fee_wei=21, l1_data_wei=15)
        usdc = dict(row, start_token=census.USDC, gross_raw=10**6, block=13)
        report = census.summarize([row, other, usdc], 3, 900)
        self.assertEqual(report['weth_routes'], {'count': 2, 'total_fee_wei': 34,
                         'gross_above_own_fee': 2, 'fees_as_pct_of_total_gain': '34',
                         'median_fee_as_pct_of_own_gain': '45.625'})
        self.assertEqual(report['gains_by_start_token'][census.WETH]['median_raw'], '50')
        self.assertEqual(report['gains_by_start_token'][census.WETH]['median'], '0.00000000000000005')
        self.assertEqual(census.token_gains(census.USDC, [1, 2])['median'], '0.0000015')
        self.assertNotIn('symbol', census.token_gains(TOKEN, [1]))
        self.assertEqual(report['blocks_by_arbitrage_count'], {0: 1, 1: 1, 2: 1})
        self.assertEqual(report['position_counts']['first_tenth'], 2)
        self.assertEqual(census.median_text([2**80, 2**80 + 1]), f'{2**80}.5')

    def test_operator_fee_uses_block_time(self):
        tx, known = receipt(0, census.WETH, 100, 20)
        tx.update(gasUsed='0x1', operatorFeeScalar='0x1', operatorFeeConstant='0x2')
        _, cycle = census.detect.receipt_cycle(tx, known)
        block = {'number': 12, 'timestamp': 1_764_691_203, 'receipts': [tx]}
        self.assertEqual(census.transaction(block, tx, cycle)['operator_wei'], 102)

    def test_empty_window_of_matches_has_counts_but_no_medians(self):
        report = census.summarize([], 2, 400)
        self.assertEqual(report['arbitrages_per_minute'], '0')
        self.assertEqual(report['blocks_by_arbitrage_count'], {0: 2})
        self.assertEqual(report['fee_totals_wei']['total_fee_wei'], 0)
        self.assertIsNone(report['median_fee_wei'])
        self.assertIsNone(report['weth_routes']['median_fee_as_pct_of_own_gain'])


if __name__ == '__main__':
    unittest.main()
