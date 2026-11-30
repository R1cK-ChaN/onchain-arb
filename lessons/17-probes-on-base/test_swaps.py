import unittest

import swaps


def address(number):
    return f"0x{number:040x}"


def word(number):
    return f"{number % (1 << 256):064x}"


TOKEN_A, TOKEN_B, TOKEN_C = map(address, [1, 2, 3])
PAIR_AB, CL_AB, PAIR_BC, CL_AC = map(address, [101, 102, 103, 104])
PANCAKE_AB = address(106)
SOLIDLY_AB = address(107)
POOLS = {
    PAIR_AB: swaps.Pool(swaps.UNISWAP_V2, TOKEN_A, TOKEN_B),
    CL_AB: swaps.Pool(swaps.UNISWAP_V3, TOKEN_A, TOKEN_B),
    PAIR_BC: swaps.Pool(swaps.AERODROME, TOKEN_B, TOKEN_C),
    CL_AC: swaps.Pool(swaps.SLIPSTREAM[0], TOKEN_A, TOKEN_C),
    PANCAKE_AB: swaps.Pool(swaps.PANCAKE_V3, TOKEN_A, TOKEN_B),
    SOLIDLY_AB: swaps.Pool(swaps.SOLIDLY_V3, TOKEN_A, TOKEN_B),
}


def event(pool, *amounts, sender=address(77), recipient=address(88)):
    topic = swaps.SWAP_BY_FACTORY[POOLS[pool].factory]
    values = amounts
    if topic in (swaps.V3_SWAP, swaps.PANCAKE_SWAP):
        values += (100, 500, -1)
    if topic == swaps.PANCAKE_SWAP:
        values += (7, 0)
    return {
        "address": pool,
        "topics": [topic, "0x" + word(int(sender, 16)), "0x" + word(int(recipient, 16))],
        "data": "0x" + "".join(map(word, values)),
    }


def transfer(token, sender, recipient, amount):
    return {
        "address": token,
        "topics": [swaps.TRANSFER, "0x" + word(int(sender, 16)), "0x" + word(int(recipient, 16))],
        "data": "0x" + word(amount),
    }


class FactoryChecks(unittest.TestCase):
    def test_each_factory_must_independently_confirm_the_emitter(self):
        impostor = address(105)
        proposed = {**POOLS, impostor: POOLS[PAIR_AB]}
        responses = {}
        for addr, pool in proposed.items():
            for selector, value in (
                (swaps.FACTORY, pool.factory),
                (swaps.TOKEN0, pool.token0),
                (swaps.TOKEN1, pool.token1),
            ):
                responses[addr, selector] = "0x" + word(int(value, 16))
            responses[addr, swaps.FEE] = "0x" + word(3000)
        responses[swaps.UNISWAP_V2, swaps.GET_PAIR + word(1) + word(2)] = "0x" + word(101)
        responses[swaps.UNISWAP_V3, swaps.GET_POOL + word(1) + word(2) + word(3000)] = (
            "0x" + word(102)
        )
        responses[swaps.AERODROME, swaps.IS_POOL + word(103)] = "0x" + word(1)
        responses[swaps.SLIPSTREAM[0], swaps.IS_POOL + word(104)] = "0x" + word(1)
        responses[swaps.PANCAKE_V3, swaps.GET_POOL + word(1) + word(2) + word(3000)] = (
            "0x" + word(106)
        )
        responses[SOLIDLY_AB, swaps.TICK_SPACING] = "0x" + word(100)
        responses[swaps.SOLIDLY_V3, swaps.GET_POOL_BY_SPACING + word(1) + word(2) + word(100)] = (
            "0x" + word(107)
        )
        batches = []

        def eth_calls(calls):
            batches.append(calls)
            return [responses.get(call) for call in calls]

        self.assertEqual(swaps.verified_pools(proposed, eth_calls), POOLS)
        self.assertEqual(len(batches), 3)
        self.assertIn((SOLIDLY_AB, swaps.TICK_SPACING), batches[1])
        self.assertNotIn((SOLIDLY_AB, swaps.FEE), batches[1])

    def test_missing_metadata(self):
        self.assertEqual(swaps.verified_pools([PAIR_AB], lambda calls: [None] * len(calls)), {})
        with self.assertRaises(ValueError):
            swaps.verified_pools([PAIR_AB], lambda _: [])


class ReceiptCycles(unittest.TestCase):
    def test_pool_only_cycle_can_join_two_independent_orders(self):
        x, y, router = map(address, (201, 202, 203))
        logs = [
            transfer(TOKEN_A, x, PAIR_AB, 10),
            transfer(TOKEN_B, PAIR_AB, x, 20),
            event(PAIR_AB, 10, 0, 0, 20, sender=router, recipient=x),
            transfer(TOKEN_A, CL_AB, y, 11),
            transfer(TOKEN_B, y, CL_AB, 20),
            event(CL_AB, -11, 20, sender=router, recipient=y),
        ]
        self.assertEqual(swaps.cycle_route(logs, POOLS, router), (TOKEN_A, TOKEN_B, TOKEN_A))

    def test_verified_pool_swap_needs_the_factory_event_layout_but_no_simple_leg(self):
        log = event(CL_AB, 1, 0)
        self.assertTrue(swaps.is_verified_swap(log, POOLS))
        self.assertIsNone(swaps.decode_swap(log, POOLS[CL_AB]))
        for bad in (
            dict(log, address=address(201)),
            dict(log, topics=[swaps.V2_SWAP, *log["topics"][1:]]),
            dict(log, topics=log["topics"][:-1]),
            dict(log, data=log["data"][:-64]),
        ):
            self.assertFalse(swaps.is_verified_swap(bad, POOLS))

    def test_v2_v3_round_trip_and_flash_callback_order(self):
        buy = event(PAIR_AB, 9, 0, 0, 2**190)
        sell = event(CL_AB, -10, 2**190)
        for receipt in ([buy, sell], [sell, buy]):
            self.assertEqual(swaps.cycle_route(receipt, POOLS), (TOKEN_A, TOKEN_B, TOKEN_A))

    def test_pancake_v3_can_complete_a_cycle_but_two_same_direction_swaps_cannot(self):
        buy = event(CL_AB, 9, -20)
        sell = event(PANCAKE_AB, -10, 20)
        same_direction = event(PANCAKE_AB, 7, -15)
        self.assertEqual(swaps.swap_emitters([buy, sell]), {CL_AB, PANCAKE_AB})
        self.assertEqual(swaps.cycle_route([buy, sell], POOLS), (TOKEN_A, TOKEN_B, TOKEN_A))
        self.assertEqual(swaps.cycle_route([buy, same_direction], POOLS), ())
        self.assertEqual(swaps.cycle_route([buy, dict(sell, data=sell["data"][:-128])], POOLS), ())

    def test_three_pools_must_connect_in_receipt_order(self):
        ab = event(PAIR_AB, 9, 0, 0, 11)
        bc = event(PAIR_BC, 11, 0, 0, 22)
        ca = event(CL_AC, -10, 22)
        self.assertEqual(swaps.cycle_route([ab, bc, ca], POOLS),
                         (TOKEN_A, TOKEN_B, TOKEN_C, TOKEN_A))
        self.assertEqual(swaps.cycle_route([ab, ca, bc], POOLS), ())
        self.assertEqual(swaps.cycle_route([ab, bc], POOLS), ())

    def test_other_logs_ignored_unverified_recognized_swap_disqualifies_receipt(self):
        buy = event(PAIR_AB, 100, 0, 0, 120)
        sell = event(CL_AB, -110, 120)
        other = {"topics": ["0x" + word(99)], "address": address(50), "data": "0x"}
        logs = [buy, {"topics": []}, other, sell]
        self.assertEqual(swaps.swap_emitters(logs), {PAIR_AB, CL_AB})
        self.assertEqual(swaps.cycle_route(logs, POOLS), (TOKEN_A, TOKEN_B, TOKEN_A))
        self.assertEqual(swaps.cycle_route([*logs, dict(sell, address=address(55))], POOLS), ())

    def test_repeated_pool_or_intermediate_amount_mismatch(self):
        buy = event(PAIR_AB, 100, 0, 0, 99)
        same_pool = event(PAIR_AB, 0, 99, 101, 0)
        different_size = event(CL_AB, -101, 98)
        self.assertEqual(swaps.cycle_route([buy, same_pool], POOLS), ())
        self.assertEqual(swaps.cycle_route([buy, different_size], POOLS), ())

    def test_ambiguous_directions_and_mismatched_topic(self):
        buy = event(PAIR_AB, 100, 0, 0, 120)
        ambiguous_buy = event(PAIR_AB, 100, 1, 0, 120)
        sell = event(CL_AB, -101, 120)
        wrong_topic = dict(sell, topics=[swaps.AERO_SWAP, *sell["topics"][1:]])
        for logs in ([buy, event(CL_AB, 100, 120)], [ambiguous_buy, sell],
                     [buy, wrong_topic], [buy, dict(sell, data="0x01")]):
            self.assertEqual(swaps.cycle_route(logs, POOLS), ())

    def test_cycle_can_break_even_or_lose(self):
        sell = event(CL_AB, -10, 12)
        for size in (10, 11):
            buy = event(PAIR_AB, size, 0, 0, 12)
            self.assertEqual(swaps.cycle_route([buy, sell], POOLS), (TOKEN_A, TOKEN_B, TOKEN_A))


class V4Cycles(unittest.TestCase):
    target = address(201)

    def manager_swap(self, amount0, amount1):
        return {
            "address": swaps.V4_MANAGER,
            "topics": [swaps.V4_SWAP, "0x" + word(321), "0x" + word(int(self.target, 16))],
            "data": "0x" + "".join(map(word, (amount0, amount1, 111, 222, -1, 500))),
        }

    def setUp(self):
        manager = swaps.V4_MANAGER
        self.logs = [
            self.manager_swap(13, -50),
            transfer(TOKEN_A, manager, self.target, 13),
            transfer(TOKEN_B, PANCAKE_AB, manager, 50),
            transfer(TOKEN_A, self.target, PANCAKE_AB, 10),
            event(PANCAKE_AB, 10, -50),
        ]

    def test_manager_returns_starting_token_and_three_transfers_close(self):
        self.assertTrue(swaps.is_verified_swap(self.logs[0], POOLS))
        self.assertEqual(swaps.swap_emitters(self.logs), {PANCAKE_AB})
        self.assertEqual(swaps.cycle_route(self.logs, POOLS, self.target), (TOKEN_A, TOKEN_B, TOKEN_A))

    def test_unrelated_event_preserves_v4_cycle(self):
        other = {"address": address(50), "topics": ["0x" + word(99)], "data": "0x"}
        self.assertEqual(swaps.cycle_route([*self.logs, other], POOLS, self.target),
                         (TOKEN_A, TOKEN_B, TOKEN_A))

    def test_erc721_transfer_preserves_v4_cycle(self):
        nft_transfer = {
            "address": address(50),
            "topics": [swaps.TRANSFER, "0x" + word(51), "0x" + word(52), "0x" + word(1)],
            "data": "0x",
        }
        self.assertEqual(swaps.cycle_route([*self.logs, nft_transfer], POOLS, self.target),
                         (TOKEN_A, TOKEN_B, TOKEN_A))

    def test_v2_sync_before_swap_preserves_v4_cycle(self):
        sync = {
            "address": PAIR_AB,
            "topics": ["0x1c411e9a96e071241c2f21f7726b17ae89e3cab4c78be50e062b03a9fffbbad1"],
            "data": "0x" + word(1010) + word(5015),
        }
        receipt = [
            self.manager_swap(13, -50),
            transfer(TOKEN_A, swaps.V4_MANAGER, self.target, 13),
            transfer(TOKEN_A, self.target, PAIR_AB, 10),
            transfer(TOKEN_B, PAIR_AB, swaps.V4_MANAGER, 50),
            sync,
            event(PAIR_AB, 10, 0, 0, 50),
        ]
        self.assertEqual(swaps.cycle_route(receipt, POOLS, self.target),
                         (TOKEN_A, TOKEN_B, TOKEN_A))

    def test_manager_can_receive_the_initial_payment(self):
        manager = swaps.V4_MANAGER
        receipt = [self.manager_swap(-10, 50), event(PANCAKE_AB, -13, 50),
                   transfer(TOKEN_B, manager, PANCAKE_AB, 50),
                   transfer(TOKEN_A, self.target, manager, 10),
                   transfer(TOKEN_A, PANCAKE_AB, self.target, 13)]
        self.assertEqual(swaps.cycle_route(receipt, POOLS, self.target), (TOKEN_A, TOKEN_B, TOKEN_A))

    def test_requires_unique_target_verified_addresses_and_exact_settlement(self):
        logs = self.logs
        for bad in (
            [dict(logs[0], address=address(333)), *logs[1:]],
            [*logs, logs[0]], [*logs, logs[1]], [*logs, logs[-1]],
            [*logs[:-1], dict(logs[-1], address=address(334))],
            [self.manager_swap(12, -50), *logs[1:]],  # A transfer differs from the event.
            [self.manager_swap(13, -49), *logs[1:]],  # Mismatch between the two swaps.
            [self.manager_swap(-13, 50), *logs[1:]],  # V4 delta signs reversed.
            [logs[0], dict(logs[1], address=TOKEN_C), *logs[2:]],
            [logs[0], *logs[2:]], [logs[0], logs[2], *logs[2:]],
            [logs[0], dict(logs[1], topics=[*logs[1]["topics"], "0x" + word(10)]), *logs[2:]],
        ):
            self.assertEqual(swaps.cycle_route(bad, POOLS, self.target), ())
        self.assertEqual(swaps.cycle_route(logs, POOLS), ())
        self.assertEqual(swaps.cycle_route(logs, POOLS, address(333)), ())

    def test_recognizable_v4_swap_needs_the_manager_and_event_layout(self):
        for log in (
            self.manager_swap(1 << 127, -1),
            dict(self.logs[0], address=address(333)),
            dict(self.logs[0], data=self.logs[0]["data"][:-64]),
            dict(self.logs[0], topics=self.logs[0]["topics"][:-1]),
        ):
            self.assertFalse(swaps.is_verified_swap(log, POOLS))

    def test_one_sided_v4_swap_counts_but_route_requires_opposing_deltas(self):
        self.assertTrue(swaps.is_verified_swap(self.manager_swap(-1, 0), POOLS))
        for deltas in ((-1, 0), (1, 2), (0, 0)):
            logs = [self.manager_swap(*deltas), *self.logs[1:]]
            self.assertEqual(swaps.cycle_route(logs, POOLS, self.target), ())


if __name__ == "__main__":
    unittest.main()
