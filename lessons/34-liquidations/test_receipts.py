import unittest

import receipts as r


SENDER, RECIPIENT, ROUTER = [f"0x{i:040x}" for i in (1, 2, 3)]
BLOCK, FIRST, SECOND = [f"0x{i:064x}" for i in (100, 101, 102)]


def event(topic, emitter, indexed, amounts):
    return {
        "address": emitter,
        "topics": [topic] + [f"0x{i:064x}" for i in range(1, indexed + 1)],
        "data": "0x" + "".join(f"{value:064x}" for value in amounts),
    }


def parity_call(path, children=0, kind="call", sender=ROUTER, to=RECIPIENT, value=0, **kwargs):
    return {
        "type": "call", "traceAddress": path, "subtraces": children,
        "action": {"callType": kind, "from": sender, "to": to, "value": hex(value)},
        "blockHash": BLOCK, "transactionHash": SECOND, **kwargs,
    }


class ReceiptTest(unittest.TestCase):
    def setUp(self):
        self.block = {
            "hash": BLOCK, "number": "0xa", "baseFeePerGas": "0xb", "miner": RECIPIENT,
            "transactions": [FIRST, SECOND], "withdrawals": [],
        }
        self.receipt = {
            "transactionHash": SECOND, "blockHash": BLOCK, "blockNumber": "0xa",
            "transactionIndex": "0x1", "from": SENDER, "to": ROUTER,
            "status": "0x1", "gasUsed": "0x5208", "effectiveGasPrice": "0xe", "logs": [],
            "logsBloom": "0x" + "00" * 256,
        }

    def set_logs(self, logs):
        identity = {key: self.receipt[key] for key in ("blockNumber", "blockHash", "transactionHash", "transactionIndex")}
        self.receipt["logs"] = [{**row, **identity, "logIndex": hex(index)} for index, row in enumerate(logs)]
        self.receipt["logsBloom"] = "0x" + "01" * 256

    def test_position_cost_and_missing_trace(self):
        row = r.receipt_summary(self.receipt, self.block)
        self.assertEqual((row["tx_index"], row["block_tx_count"]), (1, 2))
        self.assertEqual(row["gas_fee_wei"], 21_000 * 14)
        self.assertEqual(row["burn_wei"], 21_000 * 11)
        self.assertEqual(row["tip_wei"], 21_000 * 3)
        self.assertIsNone(row["direct_wei"])
        self.assertIsNone(row["v3_swap_callback_liquidation"])
        self.assertEqual(row["flash_evidence"], [])
        self.assertEqual(row["swap_evidence"], [])
        for changed in ({"transactionIndex": "0x0"}, {"blockHash": FIRST}, {"blockNumber": "0x9"}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                r.receipt_summary({**self.receipt, **changed}, self.block)

    def test_blob_burn_is_not_a_tip(self):
        row = r.receipt_summary(
            {**self.receipt, "type": "0x3", "blobGasUsed": hex(131072), "blobGasPrice": "0x7"},
            self.block,
        )
        self.assertEqual(row["burn_wei"], 21_000 * 11 + 131072 * 7)
        self.assertEqual(row["tip_wei"], 21_000 * 3)
        self.assertEqual(row["gas_fee_wei"], row["burn_wei"] + row["tip_wei"])

    def test_removed_swap(self):
        self.set_logs([{**event(r.V2_SWAP, ROUTER, 2, [4, 0, 0, 3]), "removed": True}])
        with self.assertRaisesRegex(ValueError, "removed"):
            r.receipt_summary(self.receipt, self.block)

    def test_nonpositive_receipt_gas(self):
        with self.assertRaisesRegex(ValueError, "gas"):
            r.receipt_summary({**self.receipt, "gasUsed": "0x0"}, self.block)

    def test_swap_abi_widths(self):
        amounts = [4, 2**256 - 3, 1, 2, 0, 1, 0]
        for topic in (r.V3_SWAP, r.PANCAKE_V3_SWAP):
            for index, invalid in ((2, 2**160), (3, 2**128), (4, 2**23), (4, 2**24 - 1),
                                   (5, 2**128), (6, 2**128)):
                words = amounts.copy() if topic == r.PANCAKE_V3_SWAP else amounts[:5]
                if index < len(words):
                    words[index] = invalid
                    with self.subTest(topic=topic, index=index, value=invalid):
                        self.assertEqual(r.receipt_evidence([event(topic, ROUTER, 2, words)]), ([], []))
            row = event(topic, ROUTER, 2, amounts if topic == r.PANCAKE_V3_SWAP else amounts[:5])
            row["topics"][1] = "0x01" + row["topics"][1][4:]
            with self.subTest(topic=topic, field="address"):
                self.assertEqual(r.receipt_evidence([row]), ([], []))
        row = event(r.V3_SWAP, ROUTER, 2, [4, 2**256 - 3, 1, 2, 2**256 - 1])
        self.assertEqual(r.receipt_evidence([row]), ([], ["V3-style Swap"]))

    def test_funding_and_swap_signatures_are_independent(self):
        self.set_logs([
            event(r.MORPHO_FLASH, r.MORPHO, 2, [2**200]),
            event(r.BALANCER_FLASH, r.BALANCER_VAULT, 2, [1, 1]),
            event(r.AAVE_FLASH, r.POOL, 3, [1, 7, 0, 2]),
            event(r.V3_FLASH, ROUTER, 2, [0, 5, 0, 1]),
            event(r.V2_SWAP, ROUTER, 2, [4, 0, 0, 3]),
            event(r.V3_SWAP, ROUTER, 2, [4, 2**256 - 3, 1, 2, 0]),
            event(r.BALANCER_SWAP, r.BALANCER_VAULT, 3, [5, 4]),
        ])
        row = r.receipt_summary(self.receipt, self.block)
        self.assertEqual(row["flash_evidence"], ["Aave V3 Core", "Balancer V2", "Morpho Blue", "V3-style Flash"])
        self.assertEqual(row["swap_evidence"], ["Balancer V2", "V2-style Swap", "V3-style Swap"])

    def test_wrong_emitter_incomplete_layout_debt_opening_and_zero_flash(self):
        logs = [
            event(r.AAVE_FLASH, ROUTER, 3, [1, 7, 0, 2]),
            event(r.AAVE_FLASH, r.POOL, 3, [1, 7, 2, 0]),
            event(r.BALANCER_FLASH, ROUTER, 2, [1, 0]),
            event(r.MORPHO_FLASH, r.MORPHO, 1, [1]),
            event(r.V3_FLASH, ROUTER, 2, [0, 0, 7, 0]),
            event(r.V3_SWAP, ROUTER, 2, [1, 2]),
            {"address": ROUTER, "topics": [], "data": "0x"},
        ]
        self.assertEqual(r.receipt_evidence(logs), ([], []))

    def test_pancake_v3_swap_log_requires_seven_words(self):
        # Pool log 226 at 20460189/61 and log 86 at 20460190/4 share this layout.
        topic = "0x19b47279256b2a23a1665c810c8d55a1758940ee09377d4f8d26497a3577dc83"
        amounts = [4, 2**256 - 3, 1, 2, 0, 1, 0]
        self.assertEqual(r.receipt_evidence([event(topic, ROUTER, 2, amounts)]), ([], ["V3-style Swap"]))
        for indexed, words in [(1, amounts), (2, amounts[:5])]:
            self.assertEqual(r.receipt_evidence([event(topic, ROUTER, indexed, words)]), ([], []))

    def test_sums_committed_values_and_rejects_missing_or_mismatched_trace(self):
        frames = [
            parity_call([], 6, sender=SENDER, to=ROUTER),
            parity_call([0], 1, error="Reverted"),
            parity_call([0, 0], value=19),
            parity_call([1], kind="delegatecall", value=99),
            parity_call([2], value=2**100 + 5),
            parity_call([4], kind="callcode", value=7),
            parity_call([5], sender=RECIPIENT, value=101),
            {"type": "suicide", "traceAddress": [3], "subtraces": 0,
             "action": {"address": ROUTER, "refundAddress": RECIPIENT, "balance": "0xa"}},
        ]
        self.assertEqual(r.receipt_summary(self.receipt, self.block, frames[::-1])["direct_wei"], 2**100 + 15)
        for wrong in (frames[:-1], [*frames[:-1], frames[1]], [{**frames[0], "transactionHash": FIRST}, *frames[1:]]):
            with self.assertRaises(ValueError):
                r.receipt_summary(self.receipt, self.block, wrong)

    def test_liquidation_in_committed_swap_callback(self):
        frames = [
            parity_call([], 1, sender=SENDER, to=ROUTER),
            parity_call([0], 1, sender=ROUTER, to=RECIPIENT),
            parity_call([0, 0], 1, sender=RECIPIENT, to=ROUTER),
            parity_call([0, 0, 0], sender=ROUTER, to=r.POOL),
        ]
        for frame, selector in zip(frames[1:], [r.V3_SWAP_CALL, r.V3_SWAP_CALLBACK, r.LIQUIDATION_CALL]):
            frame["action"]["input"] = selector

        def observed(trace):
            return r.receipt_summary(self.receipt, self.block, trace)["v3_swap_callback_liquidation"]

        self.assertIs(observed(frames[::-1]), True)
        for index, changes in [(1, {"input": "0x"}), (2, {"from": SENDER}),
                               (2, {"to": SENDER}), (3, {"callType": "delegatecall"}),
                               (3, {"to": SENDER})]:
            with self.subTest(index=index, changes=changes):
                altered = frames.copy()
                altered[index] = {**frames[index], "action": {**frames[index]["action"], **changes}}
                self.assertIs(observed(altered), False)
        for index in (1, 2, 3):
            reverted = frames.copy()
            reverted[index] = {**frames[index], "error": "Reverted"}
            self.assertIs(observed(reverted), False)
        siblings = [frames[0], {**frames[1], "subtraces": 2}, {**frames[2], "subtraces": 0},
                    {**frames[3], "traceAddress": [0, 1]}]
        self.assertIs(observed(siblings), False)

    def test_pancake_callback_and_overlapping_callbacks(self):
        # Relevant committed calls from 20460189/61 and 20460190/4.
        def call(src, dst, selector):
            return {"type": "call", "action": {"callType": "call", "from": src, "to": dst, "input": selector}}

        frames = {
            (0,): call(ROUTER, RECIPIENT, r.V3_SWAP_CALL),
            (0, 3): call(RECIPIENT, ROUTER, "0x23a69e75"),
            (0, 3, 1): call(ROUTER, r.POOL, r.LIQUIDATION_CALL),
        }
        self.assertIs(r.v3_callback_liquidation(frames), True)

        # At 20460032/2 a Pancake callback was nested inside a Uniswap callback.
        nested = {
            (1,): call(ROUTER, SENDER, r.V3_SWAP_CALL),
            (1, 2): call(SENDER, ROUTER, r.V3_SWAP_CALLBACK),
            (1, 2, 0): frames[(0,)],
            (1, 2, 0, 4): frames[(0, 3)],
            (1, 2, 0, 4, 0): frames[(0, 3, 1)],
        }
        self.assertIs(r.v3_callback_liquidation(nested), True)

if __name__ == "__main__":
    unittest.main()
