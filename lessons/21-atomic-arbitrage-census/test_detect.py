"""Offline receipt fixtures for the atomic arbitrage detector."""

import itertools
import unittest

from detect import V2_TOPIC, V3_TOPIC, candidate_pools, classify_block


def address(i):
    return "0x" + f"{i:040x}"


A, B, C, D = map(address, range(1, 5))
AB, BA, BC, CA, CD, DC = map(address, range(10, 16))
PAIRS = {AB: (A, B), BA: (A, B), BC: (B, C), CA: (A, C), CD: (C, D), DC: (C, D)}


def event(pool, topic, *words):
    return {
        "address": pool,
        "topics": [topic, f"0x{100:064x}", f"0x{101:064x}"],
        "data": "0x" + "".join((i % (1 << 256)).to_bytes(32, "big").hex() for i in words),
    }


def receipt(*logs, status="0x1", sender=address(100), target=address(101)):
    return {"status": status, "logs": list(logs), "from": sender, "to": target}


def classify(tx, pairs):
    return classify_block([tx], pairs)[0]


def two_pool_swaps(initial=100, final=101):
    return event(AB, V2_TOPIC, initial, 0, 0, 200), event(BA, V2_TOPIC, 0, 200, final, 0)


class ClassifyTest(unittest.TestCase):
    def test_two_pool_cycle_keeps_a_one_unit_profit_exact(self):
        initial = 10**24
        logs = two_pool_swaps(initial, initial + 1)
        reason, cycle = classify(receipt(*logs), PAIRS)
        self.assertEqual(reason, "arbitrage")
        self.assertEqual(cycle.start_token, A)
        self.assertEqual(cycle.profit, 1)
        self.assertEqual((cycle.legs[0].amount_in, cycle.legs[-1].amount_out), (initial, initial + 1))

    def test_three_pool_cycle_mixes_dialects_and_follows_callback_flows(self):
        logs = (
            event(AB, V3_TOPIC, 100, -200, 1 << 96, 80_000, -5),
            event(BC, V2_TOPIC, 200, 0, 0, 300),
            event(CA, V3_TOPIC, -110, 300, 1 << 96, 90_000, 40),
        )
        transfer = event(AB, "0x" + "aa" * 32, 100)
        for order in itertools.permutations(logs):
            with self.subTest(order=[log["address"] for log in order]):
                reason, cycle = classify(receipt(transfer, *order), PAIRS)
                self.assertEqual(reason, "arbitrage")
                self.assertEqual((cycle.start_token, cycle.profit), (A, 10))
                self.assertEqual([leg.pool for leg in cycle.legs], [AB, BC, CA])
                self.assertEqual([leg.token_out for leg in cycle.legs], [B, C, A])
                self.assertEqual([leg.amount_in for leg in cycle.legs], [100, 200, 300])

    def test_plain_swap_and_opposite_swaps_in_separate_receipts(self):
        block = [receipt(log) for log in two_pool_swaps()]
        for tx in block:
            self.assertEqual(candidate_pools(tx), set())
        self.assertEqual(classify_block(block, PAIRS), [("fewer_than_two_swaps", None)] * 2)

    def test_multi_hop_trade_does_not_close(self):
        first, _ = two_pool_swaps()
        second = event(BC, V3_TOPIC, 200, -101, 1 << 96, 90_000, 40)
        self.assertEqual(classify(receipt(first, second), PAIRS), ("not_simple_cycle", None))

    def test_loss_and_break_even(self):
        for final in (99, 100):
            with self.subTest(final=final):
                self.assertEqual(classify(receipt(*two_pool_swaps(final=final)), PAIRS), ("no_gain", None))

    def test_mismatched_intermediate_amount(self):
        first, _ = two_pool_swaps()
        for next_input in (199, 201):
            with self.subTest(next_input=next_input):
                second = event(BA, V2_TOPIC, 0, next_input, 101, 0)
                self.assertEqual(classify(receipt(first, second), PAIRS), ("amount_mismatch", None))

    def test_repeated_pool_or_extra_recognized_swap(self):
        first, second = two_pool_swaps()
        self.assertEqual(classify(receipt(first, dict(second, address=AB)), PAIRS), ("not_simple_cycle", None))
        self.assertEqual(classify(receipt(first, second, first), PAIRS), ("not_simple_cycle", None))
        extra = event(CD, V2_TOPIC, 7, 0, 0, 8)
        self.assertEqual(classify(receipt(first, second, extra), PAIRS), ("not_simple_cycle", None))

    def test_two_disjoint_cycles_do_not_make_one_route(self):
        extra = [event(CD, V2_TOPIC, 7, 0, 0, 8), event(DC, V2_TOPIC, 0, 8, 7, 0)]
        self.assertEqual(classify(receipt(*two_pool_swaps(), *extra), PAIRS), ("not_simple_cycle", None))

    def test_multi_sided_malformed_or_zero_swaps_reject_the_receipt(self):
        first, second = two_pool_swaps()
        for invalid in (
            event(BC, V2_TOPIC, 100, 1, 0, 200),
            event(BC, V2_TOPIC, 100, 0, 200, 0),
            event(BC, V2_TOPIC, 100, 0, 0, 0),
            event(BC, V3_TOPIC, 100, 0, 0, 0, 0),
            event(BC, V3_TOPIC, -100, -200, 0, 0, 0),
            event(BC, V3_TOPIC, 100, -200, 1 << 160, 0, 0),
            event(BC, V3_TOPIC, 100, -200, 0, 0, 1 << 23),
            dict(first, data="0x00"),
            dict(first, topics=first["topics"][:2]),
        ):
            with self.subTest(invalid=invalid):
                self.assertEqual(classify(receipt(first, second, invalid), PAIRS), ("unsupported_swap", None))

    def test_unresolved_pool_skips_the_whole_receipt(self):
        first, second = two_pool_swaps()
        extra = event(CD, V2_TOPIC, 100, 0, 0, 200)
        tx = receipt(first, second, extra)
        self.assertEqual(candidate_pools(tx), {AB, BA, CD})
        self.assertEqual(classify(tx, {AB: PAIRS[AB], BA: PAIRS[BA], CD: None}), ("unknown_pool", None))

    def test_failed_receipt_skips_all_swaps(self):
        tx = receipt(*two_pool_swaps(), status="0x0")
        self.assertEqual(candidate_pools(tx), set())
        self.assertEqual(classify(tx, PAIRS), ("failed", None))


class SandwichTest(unittest.TestCase):
    def setUp(self):
        self.opening = receipt(*two_pool_swaps(1_000, 100))
        self.middle = receipt(event(BA, V2_TOPIC, 0, 40, 15, 0), sender=address(102))
        self.unwind = receipt(event(BA, V2_TOPIC, 100, 0, 0, 210), event(AB, V2_TOPIC, 0, 210, 1_010, 0))

    def test_loss_victim_and_reverse_unwind_in_one_block(self):
        reasons = [r for r, _ in classify_block([self.opening, self.middle, self.unwind], PAIRS)]
        self.assertEqual(reasons, ["no_gain", "fewer_than_two_swaps", "sandwich_unwind"])

    def test_shared_target_across_senders_requires_exact_pivot_amount(self):
        unwind = {**self.unwind, "from": address(103)}
        self.assertEqual(classify_block([self.opening, self.middle, unwind], PAIRS)[-1], ("sandwich_unwind", None))
        unwind["logs"] = [event(BA, V2_TOPIC, 99, 0, 0, 210), self.unwind["logs"][1]]
        self.assertEqual(classify_block([self.opening, self.middle, unwind], PAIRS)[-1][0], "arbitrage")

    def test_one_opening_cannot_remove_two_winning_transactions(self):
        block = [self.opening, self.middle, self.unwind, self.unwind]
        reasons = [reason for reason, _ in classify_block(block, PAIRS)]
        self.assertEqual(reasons[-2:], ["sandwich_unwind", "arbitrage"])

    def test_resembling_a_sandwich_does_not_suffice(self):
        for block in (
            [self.middle, self.unwind],  # Opening in a previous block.
            [self.opening, self.unwind],  # No intervening transaction.
            [self.opening, self.middle, receipt(*two_pool_swaps(100, 1_010))],  # Same direction.
            [self.opening, {**self.middle, "from": self.opening["from"]}, self.unwind],
            [self.opening, dict(self.middle, status="0x0"), self.unwind],
            [self.opening, receipt(event(BA, V2_TOPIC, 15, 0, 0, 40), sender=address(102)), self.unwind],
            [self.opening, self.middle, {**self.unwind, "from": address(103), "to": address(104)}],
        ):
            with self.subTest(block=block):
                self.assertEqual(classify_block(block, PAIRS)[-1][0], "arbitrage")


if __name__ == "__main__":
    unittest.main()
