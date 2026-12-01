"""Offline counterexamples for the scanner's range, receipt and state evidence."""

import unittest
from copy import deepcopy
from unittest.mock import Mock, patch

from chain import pool_ranking, read_logs, word
from costs import block_residual, fetch_cost_block, receipt_fees, transaction_costs
from events import BURN, INITIALIZE, MINT, SWAP
from scan import analyze_block, scan
from test_costs import BLOCK, LP, MINER, POOL, TX, FakeRpc, block, call, receipt
from test_events import raw
from test_scan import address


PARENT = "0x" + "66" * 32
OTHER_TX = "0x" + "77" * 32


def swap(index, tx=TX, slot=0):
    return dict(raw(SWAP, index, [2, 3], [-11, 41, 1 << 96, 1000, 0]),
                blockHash=BLOCK, blockNumber="0x40", transactionHash=tx, transactionIndex=hex(slot))


def evidence(log_groups, number=64):
    receipts = []
    for slot, logs in enumerate(log_groups):
        tx = (TX, OTHER_TX)[slot]
        receipts.append(dict(receipt(), transactionHash=tx, blockNumber=hex(number),
                             transactionIndex=hex(slot), to=MINER, cumulativeGasUsed=hex(32 * (slot + 1)),
                             logsBloom=hex(int(bool(logs))), logs=logs))
    header = dict(block(), number=hex(number), timestamp="0x1", parentHash=PARENT,
                  transactions=[item["transactionHash"] for item in receipts], gasUsed=hex(32 * len(receipts)),
                  logsBloom=hex(int(any(log_groups))))
    return header, receipts


def reader(header, receipts, reference=None, balances=None):
    by_hash = {row["transactionHash"]: row for row in (receipts if reference is None else reference)}
    return FakeRpc(eth_getBlockByNumber=header, eth_getBlockReceipts=receipts,
                   eth_getTransactionReceipt=lambda params: by_hash[params[0]],
                   eth_getBalance=balances or "0x0")


class RangeReader:
    offline = True

    def __init__(self, header, swaps, events, reference_swaps=None, reference_events=None):
        self.header = header
        self.primary = (swaps, events)
        self.reference = (swaps if reference_swaps is None else reference_swaps,
                          events if reference_events is None else reference_events)

    def call(self, method, params, *, independent=False, **options):
        if method == "eth_getBlockByNumber":
            return self.header
        if method != "eth_getLogs":
            raise AssertionError(method)
        rows = self.reference if independent else self.primary
        return rows[0] if params[0]["topics"] == [SWAP] else rows[1]


class RangeTests(unittest.TestCase):
    def test_omitted_mint_checked_before_candidate_selection(self):
        height = 20_000_005
        header, _ = evidence([], height)
        position = [1, -120, 60]
        mint, trade, burn = [
            dict(log, blockNumber=hex(height), blockHash=BLOCK, transactionIndex=hex(index))
            for index, log in enumerate((raw(MINT, 145, position, [2, 100, 20, 200]),
                                         raw(SWAP, 149, [2, 3], [-11, 41, 1 << 96, 1000, 0]),
                                         raw(BURN, 155, position, [100, 10, 230])))
        ]
        rpc = RangeReader(header, [trade], [burn], reference_events=[mint, burn])
        with (patch("scan.pool_ranking", return_value={mint["address"]: {}}),
              self.assertRaisesRegex(ValueError, "range logs disagree")):
            scan(rpc, height, height, 5)

    def test_omitted_swap_checked_before_ranking(self):
        header, _ = evidence([])
        rpc = RangeReader(header, [], [], reference_swaps=[swap(0)])
        with patch("scan.pool_ranking", return_value={}) as ranking:
            with self.assertRaisesRegex(ValueError, "range logs disagree"):
                scan(rpc, 64, 64, 1)
            ranking.assert_not_called()

    def test_wrong_topic_in_swap_or_position_query(self):
        init = dict(raw(INITIALIZE, 0, [], [1 << 96, 0]), blockHash=BLOCK, transactionIndex="0x0")
        for topics in ([SWAP], [[MINT, BURN]]):
            with self.subTest(topics=topics), self.assertRaisesRegex(ValueError, "topic"):
                read_logs(FakeRpc(eth_getLogs=[init]), 42, 42, topics)

    def test_factory_requires_address_word(self):
        pool = address(7)
        getters = ["0x" + word(value).hex() for value in (1, 2, 500)]
        for reply in ("0x01", "0x" + word((1 << 160) + 7).hex()):
            rpc = Mock()
            rpc.multicall.side_effect = [getters, [reply]]
            with self.subTest(reply=reply), self.assertRaisesRegex(ValueError, "factory"):
                pool_ranking(rpc, 64, {pool: 9}, 1)
        rpc.multicall.side_effect = [getters, ["0x" + word(0).hex()]]
        self.assertEqual(pool_ranking(rpc, 64, {pool: 9}, 1), {})

    def test_zero_fee_reaches_factory(self):
        rpc = Mock()
        rpc.multicall.side_effect = [["0x" + word(value).hex() for value in (1, 2, 0)], ["0x" + word(7).hex()]]
        pools = pool_ranking(rpc, 64, {address(7): 9}, 1)
        self.assertEqual(pools[address(7)]["fee"], 0)
        self.assertEqual(len(rpc.multicall.call_args.args[1]), 1)

    def test_numbered_header_must_match_finalized_hash(self):
        header, _ = evidence([])
        rpc = RangeReader(header, [], [])
        rpc.call = Mock(side_effect=lambda method, params, **kw: (
            dict(header, hash=PARENT) if params[0] == "finalized" else
            header if method == "eth_getBlockByNumber" else []
        ))
        with self.assertRaisesRegex(ValueError, "conflicting"):
            scan(rpc, 64, 64, 1)


class ReceiptTests(unittest.TestCase):
    def test_receipt_log_must_match_its_slot_and_range_row(self):
        trade = swap(0)
        header, original = evidence([[trade], []])
        for change in ("removed", "duplicate", "move", "transactionIndex", "blockNumber", "failed"):
            receipts = deepcopy(original)
            logs = receipts[0]["logs"]
            if change == "duplicate":
                logs.append(logs[0])
            elif change == "move":
                receipts[1]["logs"].append(logs.pop())
            elif change == "failed":
                receipts[0]["status"] = "0x0"
            else:
                logs[0][change] = {"removed": True, "transactionIndex": "0xff", "blockNumber": "0x1"}[change]
            with self.subTest(change=change), self.assertRaises(ValueError):
                analyze_block(reader(header, receipts), 64, [trade], [], {trade["address"]: {}})

    def test_range_receipt_comparison_preserves_location_and_removal(self):
        trade = swap(20)
        header, receipts = evidence([[trade]])
        for field, value in (("transactionIndex", "0xff"), ("blockNumber", "0x1"), ("removed", True)):
            changed = dict(receipts[0], logs=[dict(trade, **{field: value})])
            with (self.subTest(field=field), patch("scan.fetch_cost_block", return_value=(header, {TX: changed}, 0)),
                  self.assertRaises(ValueError)):
                analyze_block(None, 64, [trade], [], {trade["address"]: {}})

    def test_gap_survives_matching_truncated_lists(self):
        logs = [swap(index) for index in range(44) if index != 42]
        header, receipts = evidence([logs])
        with self.assertRaisesRegex(ValueError, "log"):
            analyze_block(reader(header, receipts), 64, logs, [], {logs[0]["address"]: {}})

    def test_receipt_and_header_blooms(self):
        for change in ("receipt", "header"):
            header, receipts = evidence([[swap(0)]])
            (receipts[0] if change == "receipt" else header)["logsBloom"] = "0x0"
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "bloom"):
                fetch_cost_block(reader(header, receipts), 64)

    def test_final_log_checked_from_header_hashes(self):
        header, receipts = evidence([[swap(0)], []])
        for slot in (0, 1):
            reference = deepcopy(receipts)
            reference[slot]["logs"].append(swap(1, header["transactions"][slot], slot))
            rpc = reader(header, receipts, reference)
            with self.subTest(slot=slot), self.assertRaisesRegex(ValueError, "final log"):
                fetch_cost_block(rpc, 64)

    def test_duplicate_header_transaction(self):
        header, receipts = evidence([[]])
        header["transactions"].append(TX)
        with self.assertRaisesRegex(ValueError, "duplicate transaction"):
            fetch_cost_block(reader(header, receipts), 64)

    def test_shifted_gas_with_correct_total(self):
        header, receipts = evidence([[], []])
        receipts[0]["gasUsed"], receipts[1]["gasUsed"] = "0x1f", "0x21"
        with self.assertRaisesRegex(ValueError, "cumulative gas"):
            fetch_cost_block(reader(header, receipts), 64)

    def test_blob_gas_must_match_header(self):
        header, receipts = evidence([[]])
        header["blobGasUsed"] = "0x20000"
        receipts[0].update(type="0x3", blobGasUsed="0x0", blobGasPrice="0x5")
        with self.assertRaisesRegex(ValueError, "blob gas"):
            fetch_cost_block(reader(header, receipts), 64)

    def test_blob_price_requires_quantity(self):
        with self.assertRaises((KeyError, ValueError)):
            receipt_fees(dict(receipt(), blobGasPrice="0x5"), 13)

    def test_withdrawals_root_requires_list(self):
        header = dict(block(), withdrawalsRoot=BLOCK, withdrawals=[{"address": MINER, "amount": "0x1"}])
        self.assertEqual(block_residual(header, [receipt()], 0, 10**9 + 128), 0)
        del header["withdrawals"]
        with self.assertRaises((KeyError, ValueError)):
            block_residual(header, [receipt()], 0, 10**9 + 128)
        del header["withdrawalsRoot"]
        self.assertEqual(block_residual(header, [receipt()], 0, 128), 0)

    def test_trace_root_and_block_must_match_receipt(self):
        record = dict(receipt(), to=MINER)
        for method in ("trace_transaction", "debug_traceTransaction"):
            for sender, target, block_hash in ((MINER, LP, BLOCK), (LP, POOL, BLOCK), (LP, MINER, PARENT)):
                flat = dict(call([], sender, target, 23), blockHash=block_hash)
                nested = dict(flat["action"], type="CALL", transactionHash=TX, blockHash=block_hash)
                rpc = FakeRpc(**{method: [flat] if method == "trace_transaction" else nested})
                with self.subTest(method=method, sender=sender, target=target, block=block_hash):
                    with self.assertRaisesRegex(ValueError, "trace"):
                        transaction_costs(rpc, block(), [record], [TX])

    def test_balances_select_parent_and_child_hashes(self):
        header, receipts = evidence([[]])

        def balance(params):
            selector = params[1]
            if isinstance(selector, str):
                return 100 if selector == "0x3f" else 1234
            self.assertIs(selector["requireCanonical"], True)
            return {PARENT: 100, BLOCK: 241}[selector["blockHash"]]

        self.assertEqual(fetch_cost_block(reader(header, receipts, balances=balance), 64)[2], 13)
