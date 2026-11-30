"""Hand-made Base receipts for the simple-cycle and sandwich filters."""

import itertools
import unittest

from detect import candidate_pools, classify_block
from pools import (
    AERODROME, PANCAKE_V3, SLIPSTREAM, SWAP_BY_FACTORY, TRANSFER, UNISWAP_V2,
    V4_MANAGER, V4_SWAP, Pool,
)


def address(i):
    return f"0x{i:040x}"


def word(n):
    return f"{n % (1 << 256):064x}"


A, B, C, D = map(address, range(1, 5))
AB, BA, BC, CA, CD, DC = map(address, range(10, 16))
POOLS = {
    AB: Pool(UNISWAP_V2, A, B), BA: Pool(AERODROME, A, B),
    BC: Pool(SLIPSTREAM[0], B, C), CA: Pool(PANCAKE_V3, A, C),
    CD: Pool(UNISWAP_V2, C, D), DC: Pool(UNISWAP_V2, C, D),
}
TARGET, SENDER, THIRD = map(address, range(100, 103))


def event(pool, *values, recipient=SENDER):
    return {
        "address": pool,
        "topics": [SWAP_BY_FACTORY[POOLS[pool].factory], "0x" + word(100),
                   "0x" + word(int(recipient, 16))],
        "data": "0x" + "".join(map(word, values)),
    }


def receipt(*logs, sender=SENDER, target=TARGET, status="0x1"):
    return {"status": status, "logs": list(logs), "from": sender, "to": target}


def round_trip(initial, final):
    return receipt(event(AB, initial, 0, 0, 200), event(BA, 0, 200, final, 0))


def unwind(initial):
    return receipt(event(BA, initial, 0, 0, 210), event(AB, 0, 210, initial + 20, 0))


def classify(tx):
    return classify_block([tx], POOLS)[0]


class SimpleCycles(unittest.TestCase):
    def test_one_unit_gain_rotates_cycle_to_surplus_token(self):
        initial = 10**24
        tx = round_trip(initial, initial + 1)
        tx["logs"].reverse()
        reason, cycle = classify(tx)
        self.assertEqual(reason, "arbitrage")
        self.assertEqual((cycle.start_token, cycle.profit), (A, 1))
        self.assertEqual([leg.pool for leg in cycle.legs], [AB, BA])
        self.assertEqual([leg.amount_in for leg in cycle.legs], [initial, 200])

    def test_three_pool_cycle_in_all_callback_orders(self):
        swaps = (event(AB, 100, 0, 0, 111),
                 event(BC, 111, -122, 1 << 96, 10, -1),
                 event(CA, -103, 122, 1 << 96, 10, -5, 1, 0))
        for order in itertools.permutations(swaps):
            with self.subTest(pools=[log["address"] for log in order]):
                reason, cycle = classify(receipt(*order))
                self.assertEqual(reason, "arbitrage")
                self.assertEqual((cycle.start_token, cycle.profit), (A, 3))
                self.assertEqual([leg.pool for leg in cycle.legs], [AB, BC, CA])

    def test_break_even_and_loss(self):
        for final in (99, 100):
            self.assertEqual(classify(round_trip(100, final)), ("no_gain", None))

    def test_separate_receipts_in_one_block_do_not_form_a_cycle(self):
        txs = [receipt(log) for log in round_trip(100, 101)["logs"]]
        for tx in txs:
            self.assertEqual(candidate_pools(tx), set())
        self.assertEqual(classify_block(txs, POOLS), [("fewer_than_two_swaps", None)] * 2)

    def test_independent_beneficiaries_can_form_a_pool_only_cycle(self):
        x, y = address(201), address(202)
        tx = receipt(
            transfer(A, x, AB, 100), transfer(B, AB, x, 200),
            event(AB, 100, 0, 0, 200, recipient=x),
            transfer(B, y, BA, 200), transfer(A, BA, y, 101),
            event(BA, 0, 200, 101, 0, recipient=y),
        )
        reason, cycle = classify(tx)
        self.assertEqual(reason, "arbitrage")
        self.assertEqual((cycle.start_token, cycle.profit), (A, 1))

    def test_failed_unknown_or_invalid_swap_rejects_the_receipt(self):
        first, second = round_trip(100, 101)["logs"]
        failed = receipt(first, second, status="0x0")
        self.assertEqual(candidate_pools(failed), set())
        self.assertEqual(classify(failed), ("failed", None))
        unknown = receipt(first, second, dict(first, address=address(99)))
        self.assertEqual(candidate_pools(unknown), {AB, BA, address(99)})
        self.assertEqual(classify(unknown), ("unknown_pool", None))
        self.assertEqual(classify(receipt(first, second, dict(first, data="0x"))),
                         ("unsupported_swap", None))
        self.assertEqual(classify(receipt(first, second, event(BA, 0, 20, 5, 1))),
                         ("unsupported_swap", None))

    def test_mismatch_repeated_pool_open_path_or_disjoint_cycles(self):
        first, second = round_trip(100, 101)["logs"]
        self.assertEqual(classify(receipt(first, event(BA, 0, 199, 101, 0))),
                         ("amount_mismatch", None))
        for logs in (
            [first, event(AB, 0, 200, 101, 0)], [first, second, first],
            [first, event(BC, 200, -101, 1 << 96, 10, -1)],
            [first, second, event(CD, 10, 0, 0, 20), event(DC, 0, 20, 10, 0)],
        ):
            self.assertEqual(classify(receipt(*logs)), ("not_simple_cycle", None))


class SandwichFilters(unittest.TestCase):
    def setUp(self):
        self.middle = receipt(event(BA, 0, 40, 15, 0), sender=THIRD)
        self.opening = round_trip(1000, 100)
        self.closing = unwind(100)

    def test_last_qualifying_opening_is_used_only_once(self):
        later_opening = round_trip(1000, 50)
        other_sender = dict(self.closing, **{"from": address(103)})
        block = [self.opening, later_opening, self.middle, self.closing, other_sender, other_sender]
        reasons = [reason for reason, _ in classify_block(block, POOLS)]
        self.assertEqual(reasons[-3:], ["sandwich_unwind", "sandwich_unwind", "arbitrage"])

    def test_distinct_sender_needs_shared_target_and_exact_continuation(self):
        for tx, expected in (
            (dict(self.closing, **{"from": address(103)}), "sandwich_unwind"),
            (dict(self.closing, **{"from": address(103), "to": address(104)}), "arbitrage"),
            (dict(unwind(99), **{"from": address(103)}), "arbitrage"),
        ):
            self.assertEqual(classify_block([self.opening, self.middle, tx], POOLS)[-1][0], expected)

    def test_loss_and_gain_must_be_in_the_same_token(self):
        opening = round_trip(100, 98)
        gain_in_b = receipt(event(AB, 0, 200, 98, 0), event(BA, 98, 0, 0, 205))
        for closing, expected in ((unwind(98), "sandwich_unwind"), (gain_in_b, "arbitrage")):
            self.assertEqual(classify_block([opening, self.middle, closing], POOLS)[-1][0], expected)

    def test_intervening_swap_requires_its_own_sender_direction_and_success(self):
        closing = dict(self.closing, **{"from": address(103)})
        for middle in ([], [dict(self.middle, **{"from": SENDER})],
                       [dict(self.middle, **{"from": closing["from"]})],
                       [dict(self.middle, status="0x0")],
                       [receipt(event(BA, 15, 0, 0, 40), sender=THIRD)]):
            self.assertEqual(classify_block([self.opening, *middle, closing], POOLS)[-1][0],
                             "arbitrage")

    def test_intervening_v2_direction_uses_net_pool_amounts(self):
        for amounts, expected in (
            ((102, 0, 0, 99), "sandwich_unwind"),
            ((102, 1, 0, 100), "sandwich_unwind"),
            ((1, 102, 100, 0), "arbitrage"),
            ((102, 100, 0, 100), "arbitrage"),
        ):
            with self.subTest(amounts=amounts):
                middle = receipt(event(AB, *amounts), sender=THIRD)
                self.assertEqual(classify_block([self.opening, middle, self.closing], POOLS)[-1][0],
                                 expected)


def manager_swap(pool_id, delta0, delta1):
    return {"address": V4_MANAGER, "topics": [V4_SWAP, pool_id, "0x" + word(int(TARGET, 16))],
            "data": "0x" + "".join(map(word, (delta0, delta1, 1 << 96, 20, -1, 500)))}


def transfer(token, sender, recipient, amount):
    return {"address": token,
            "topics": [TRANSFER, "0x" + word(int(sender, 16)), "0x" + word(int(recipient, 16))],
            "data": "0x" + word(amount)}


class ManagerCycles(unittest.TestCase):
    pool_id = "0x" + word(1000)

    def setUp(self):
        self.opening = receipt(
            event(AB, 1000, 0, 0, 200), manager_swap(self.pool_id, 100, -200),
            transfer(A, TARGET, AB, 1000), transfer(B, AB, V4_MANAGER, 200),
            transfer(A, V4_MANAGER, TARGET, 100),
        )
        self.closing = receipt(
            manager_swap(self.pool_id, -100, 210), event(AB, 0, 210, 120, 0),
            transfer(A, TARGET, V4_MANAGER, 100), transfer(B, V4_MANAGER, AB, 210),
            transfer(A, AB, TARGET, 120),
        )

    def test_transfer_confirmed_v4_cycle_uses_pool_id(self):
        self.assertEqual(candidate_pools(self.closing), {AB})
        reason, cycle = classify(self.closing)
        self.assertEqual(reason, "arbitrage")
        self.assertEqual([leg.pool for leg in cycle.legs], [self.pool_id, AB])
        self.assertEqual((cycle.start_token, cycle.profit), (A, 20))

    def test_unrelated_erc721_transfer_preserves_v4_gain(self):
        nft = {"address": address(50), "data": "0x",
               "topics": [TRANSFER, *["0x" + word(i) for i in (51, 52, 1)]]}
        self.assertEqual(classify(receipt(*self.closing["logs"], nft)), classify(self.closing))
        extra_data = dict(nft, data="0x" + word(1))
        self.assertEqual(classify(receipt(*self.closing["logs"], extra_data)), ("unresolved_v4", None))

    def test_ambiguous_v4_path_is_excluded(self):
        logs = self.closing["logs"]
        wrong_manager = dict(logs[0], address=address(105))
        for invalid in (logs[:-1], logs + [logs[0]], logs + [logs[1]], logs + [logs[-1]],
                        [wrong_manager, *logs[1:]]):
            self.assertEqual(classify(receipt(*invalid)), ("unresolved_v4", None))

    def test_intervening_manager_swap_uses_pool_id_and_direction(self):
        for middle, expected in (
            (manager_swap(self.pool_id, 40, -70), "sandwich_unwind"),
            (manager_swap(self.pool_id, -40, 70), "arbitrage"),
            (manager_swap("0x" + word(1001), 40, -70), "arbitrage"),
            (dict(manager_swap(self.pool_id, 40, -70), address=address(105)), "arbitrage"),
        ):
            txs = [self.opening, receipt(middle, sender=THIRD), self.closing]
            self.assertEqual(classify_block(txs, POOLS)[-1][0], expected)


if __name__ == "__main__":
    unittest.main()
