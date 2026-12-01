"""Hand-made receipts for the two-pool specialization of lesson 21."""

import unittest

from attribution import V2_TOPIC, V3_TOPIC, classify_closers, receipt_cycle, receipt_hashes


def address(i):
    return f"0x{i:040x}"


ETH, USD, UNI, SUSHI, OTHER, BOT, VICTIM, ROUTER = map(address, range(1, 9))
SLOTS = {UNI: (USD, ETH), SUSHI: (USD, ETH)}
POOLS = set(SLOTS)


def swap(pool, *amounts, topic=V2_TOPIC):
    return {
        "address": pool,
        "topics": [topic, f"0x{100:064x}", f"0x{101:064x}"],
        "data": "0x" + "".join(f"{x:064x}" for x in amounts),
    }


def clockwise(initial, final, intermediate=7_000):
    # ETH -> USD -> ETH
    return [swap(UNI, 0, initial, intermediate, 0), swap(SUSHI, intermediate, 0, 0, final)]


def reverse(initial, final, intermediate=6_000):
    return [swap(SUSHI, 0, initial, intermediate, 0), swap(UNI, intermediate, 0, 0, final)]


def receipt(index, logs, block=10, sender=BOT, target=ROUTER):
    meta = {
        "transactionIndex": hex(index),
        "transactionHash": f"0x{block * 1000 + index:064x}",
        "blockNumber": hex(block),
    }
    return {
        **meta, "from": sender, "to": target, "status": "0x1",
        "logs": [dict(log, **meta) for log in logs],
    }


def selected_and_classified(receipts, closers):
    txs = {tx["transactionHash"]: tx for tx in receipts}
    logs = [log for tx in receipts for log in tx["logs"] if log["address"] in POOLS]
    needed = receipt_hashes(logs, [tx["transactionHash"] for tx in closers], POOLS)
    return classify_closers({h: txs[h] for h in needed}, SLOTS, POOLS)


class AttributionTest(unittest.TestCase):
    def test_integer_one_wei_gain_and_out_of_order_callback(self):
        before = 10**24
        sale, buy = clockwise(before, before + 1)
        tx = receipt(2, [buy, sale])
        result = selected_and_classified([tx], [tx])[tx["transactionHash"]]
        self.assertEqual(result, {
            "pool_count": 2,
            "classification": "arbitrage",
            "gain_raw": 1,
            "gain_token": ETH,
            "input_pools": {ETH: UNI, USD: SUSHI},
        })

    def test_unique_surplus_is_in_quote_base_units(self):
        # One micro-USD left over and no ETH left over.
        tx = receipt(3, [swap(UNI, 0, 10**18, 25_000_001, 0),
                         swap(SUSHI, 25_000_000, 0, 0, 10**18)])
        result = selected_and_classified([tx], [tx])[tx["transactionHash"]]
        self.assertEqual((result["gain_token"], result["gain_raw"]), (USD, 1))
        self.assertEqual(result["input_pools"][ETH], UNI)

    def test_one_pool_and_no_swap_have_no_measurable_cycle_profit(self):
        a, b = clockwise(100, 101)
        single = receipt(1, [a, dict(b, address=OTHER)])
        sync_only = receipt(2, [dict(b, topics=["0xother"])])
        txs = [single, sync_only]
        results = selected_and_classified(txs, txs)
        self.assertEqual([results[t["transactionHash"]]["pool_count"] for t in txs], [1, 0])
        self.assertTrue(all(r["gain_raw"] is None for r in results.values()))

    def test_malformed_single_swap_has_no_pool_coverage(self):
        for event in (swap(UNI, 100, 0, 0, 0), dict(swap(UNI, 100, 0, 0, 90), topics=[V2_TOPIC])):
            with self.subTest(event=event):
                self.assertEqual(receipt_cycle(receipt(3, [event]), SLOTS, POOLS)[:2],
                                 (0, "unsupported_swap"))
        first, second = clockwise(100, 101)
        malformed = dict(second, topics=[V2_TOPIC])
        self.assertEqual(receipt_cycle(receipt(3, [first, malformed]), SLOTS, POOLS)[:2],
                         (1, "unsupported_swap"))

    def test_both_pools_can_fail_the_census_rule(self):
        first, second = clockwise(100, 101)
        for logs, reason in (
            ([first, swap(SUSHI, 6_999, 0, 0, 101)], "amount_mismatch"),
            ([first, swap(SUSHI, 0, 100, 101, 0)], "not_simple_cycle"),
            ([first, swap(SUSHI, 1, 1, 0, 101)], "unsupported_swap"),
            ([first, second, first], "extra_swaps"),
            ([first, second, swap(OTHER, 0, 0, 0, 0, 0, topic=V3_TOPIC)], "extra_swaps"),
            (clockwise(100, 100), "no_gain"),
            (clockwise(101, 100), "no_gain"),
        ):
            with self.subTest(reason=reason, logs=logs):
                tx = receipt(1, logs)
                result = selected_and_classified([tx], [tx])[tx["transactionHash"]]
                self.assertEqual((result["classification"], result["pool_count"]), (reason, 2))
                self.assertIsNone(result["gain_raw"])

    def test_all_possible_sandwich_witnesses_and_prior_winners_are_selected(self):
        loss = receipt(2, clockwise(100, 90))
        middle = receipt(3, [swap(UNI, 0, 50, 400, 0)], sender=VICTIM)
        first_win = receipt(5, reverse(90, 110))
        second_win = receipt(8, reverse(90, 110))
        # Unsorted input with an unrelated block and swaps outside the necessary interval.
        receipts = [second_win, receipt(0, [swap(UNI, 0, 1, 2, 0)]), first_win, loss, middle,
                    receipt(10, clockwise(110, 105)), receipt(4, clockwise(100, 90), block=9)]
        results = selected_and_classified(receipts, [second_win])
        self.assertEqual(set(results), {tx["transactionHash"] for tx in (loss, middle, first_win, second_win)})
        self.assertEqual(results[first_win["transactionHash"]]["classification"], "sandwich_unwind")
        self.assertEqual(results[second_win["transactionHash"]]["classification"], "arbitrage")

    def test_cross_sender_same_target_requires_the_openings_exact_final_amount(self):
        opening = receipt(1, clockwise(100, 90))
        middle = receipt(4, [swap(UNI, 0, 10, 7, 0)], sender=VICTIM)
        for initial, expected in [(90, "sandwich_unwind"), (89, "arbitrage")]:
            with self.subTest(initial=initial):
                closing = receipt(10, reverse(initial, 110), sender=address(40))
                results = selected_and_classified([closing, middle, opening], [closing])
                self.assertEqual(results[closing["transactionHash"]]["classification"], expected)

    def test_cross_block_or_wrong_victim_direction_cannot_link_the_outer_transactions(self):
        closing = receipt(9, reverse(90, 100))
        for middle, opening in (
            (receipt(3, [swap(UNI, 0, 50, 400, 0)], sender=VICTIM), receipt(2, clockwise(100, 90), block=9)),
            (receipt(3, [swap(UNI, 50, 0, 0, 400)], sender=VICTIM), receipt(2, clockwise(100, 90))),
        ):
            results = selected_and_classified([middle, opening, closing], [closing])
            self.assertEqual(results[closing["transactionHash"]]["classification"], "arbitrage")


if __name__ == "__main__":
    unittest.main()
