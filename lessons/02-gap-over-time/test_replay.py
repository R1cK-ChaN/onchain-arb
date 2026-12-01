"""Offline checks for replay.py. Run: python3 -m unittest discover -s lessons/02-gap-over-time"""

import unittest

from replay import LOWER_BPS, SUSHI, UNI, UPPER_BPS, replay, time_weighted_quantiles

USDC = 10**6
WETH = 10**18


def event(block, log_index, pool, price):
    """A Sync that leaves the pool with 1,000 WETH at `price` USDC per WETH."""
    return {
        "block": block,
        "log_index": log_index,
        "tx_index": log_index,
        "tx": f"0x{block:04x}{log_index:04x}",
        "pool": pool,
        "usdc": price * 1_000 * USDC,
        "weth": 1_000 * WETH,
    }


def parent_state(sushi_price=2000):
    return {
        UNI: (2000 * 1000 * USDC, 1000 * WETH),
        SUSHI: (sushi_price * 1000 * USDC, 1000 * WETH),
    }


class ReplayTest(unittest.TestCase):
    def test_zero_reserve_stops_replay(self):
        parent = {UNI: (1, 1), SUSHI: (1, 1)}
        for pool in (UNI, SUSHI):
            for reserves in ((1, 0), (0, 1)):
                with self.subTest(pool=pool, reserves=reserves, at="entry"):
                    with self.assertRaisesRegex(ValueError, "zero reserve"):
                        replay([], {**parent, pool: reserves}, 11)
                write = {**event(11, 0, pool, 1), "usdc": reserves[0], "weth": reserves[1]}
                restore = {**write, "log_index": 1, "usdc": 1, "weth": 1}
                with self.subTest(pool=pool, reserves=reserves, at="Sync"):
                    with self.assertRaisesRegex(ValueError, "zero reserve"):
                        replay([write, restore], parent, 11)

    def test_inherited_excursion_has_no_opening_reserves(self):
        parent = {UNI: (1000, 2000), SUSHI: (1000, 1000)}
        _, (excursion,) = replay([], parent, 11)
        self.assertIsNone(excursion["open"])
        self.assertIsNone(excursion["uni_at_open"])
        self.assertEqual(excursion["uni_at_peak"], parent[UNI])

    def test_first_249_quiet_blocks_count_toward_the_distribution(self):
        first, last = 26490264, 26499263
        events = [event(first + 249, 0, SUSHI, 2002)]
        gaps, _ = replay(events, parent_state(), first)
        total, *_ = time_weighted_quantiles(gaps, last)
        self.assertEqual(total, 9000)

    def test_first_profitable_event_does_not_open_an_inherited_excursion(self):
        events = [event(10, 0, UNI, 2000), event(10, 1, SUSHI, 2040)]
        _, excursions = replay(events, parent_state(sushi_price=2040), 10)
        self.assertEqual(len(excursions), 1)
        self.assertIsNone(excursions[0]["open"])

    def test_window_without_logs_carries_the_parent_state_to_every_block_end(self):
        gaps, excursions = replay([], parent_state(sushi_price=1998), 10)
        self.assertEqual(time_weighted_quantiles(gaps, 12), (3, [10, 10, 10], 10, 0))
        self.assertEqual(excursions, [])

    def test_negative_sixty_bps_is_outside_and_profitable(self):
        events = [event(1, 0, UNI, 2000), event(1, 1, SUSHI, 1988)]
        gaps, excursions = replay(events, parent_state(), 1)
        self.assertEqual(excursions[0]["profit"], 20)
        self.assertEqual(time_weighted_quantiles(gaps, 1)[-1], 1)

    def test_exact_fee_boundaries_are_inside(self):
        for uni_usdc, sushi_usdc, boundary in (
            (997**2, 1000**2, UPPER_BPS), (1000**2, 997**2, LOWER_BPS)
        ):
            with self.subTest(boundary=boundary):
                initial = {UNI: (uni_usdc, WETH), SUSHI: (sushi_usdc, WETH)}
                gaps, excursions = replay([], initial, 1)
                self.assertEqual(gaps, [(1, boundary)])
                self.assertEqual(time_weighted_quantiles(gaps, 1)[-1], 0)
                self.assertEqual(excursions, [])

    def test_one_unit_above_upper_boundary_is_outside(self):
        events = [event(1, 0, UNI, 2000), event(1, 1, SUSHI, 2000)]
        events[0]["usdc"] = 997**2 * 10**10
        events[1]["usdc"] = 1000**2 * 10**10 + 1
        initial = {pool: (events[0]["usdc"], events[0]["weth"]) for pool in (UNI, SUSHI)}
        gaps, _ = replay(events, initial, 1)
        self.assertEqual(time_weighted_quantiles(gaps, 1)[-1], 1)

    def test_widest_gap_can_come_after_the_most_profitable_event(self):
        thinner = event(6, 0, SUSHI, 2100)
        thinner["usdc"] //= 1000
        thinner["weth"] //= 1000
        events = [event(1, 0, UNI, 2000), event(5, 0, SUSHI, 2040), thinner]
        _, excursions = replay(events, parent_state(), 1)
        self.assertEqual(excursions[0]["peak_gap"], 500)
        self.assertEqual(excursions[0]["peak_block"], 5)

    def test_gap_inside_the_fee_band_is_not_an_excursion(self):
        events = [event(1, 0, UNI, 2000), event(1, 1, SUSHI, 2010)]  # 50 bps
        block_gaps, excursions = replay(events, parent_state(), 1)
        self.assertEqual(excursions, [])
        self.assertAlmostEqual(block_gaps[0][1], 50.0, places=6)

    def test_excursion_records_the_opening_and_closing_events(self):
        events = [
            event(1, 0, UNI, 2000),
            event(1, 1, SUSHI, 2000),
            event(5, 0, SUSHI, 2040),  # 200 bps: opens
            event(5, 1, SUSHI, 2050),  # wider: new peak
            event(7, 3, UNI, 2048),  # back inside: closes
        ]
        block_gaps, excursions = replay(events, parent_state(), 1)
        self.assertEqual(len(excursions), 1)
        excursion = excursions[0]
        self.assertEqual(excursion["open"]["tx"], events[2]["tx"])
        self.assertEqual(excursion["uni_at_open"], parent_state()[UNI])
        self.assertEqual(excursion["close"]["tx"], events[4]["tx"])
        self.assertAlmostEqual(excursion["peak_gap"], 250.0, places=6)
        self.assertGreater(excursion["profit"], 0)
        # Block 5 is recorded once, with the gap after its last event.
        self.assertEqual([block for block, _ in block_gaps], [1, 5, 7])
        self.assertAlmostEqual(block_gaps[1][1], 250.0, places=6)

    def test_excursion_still_open_at_the_end_has_no_close(self):
        events = [event(1, 0, UNI, 2000), event(1, 1, SUSHI, 2040)]
        _, excursions = replay(events, parent_state(), 1)
        self.assertIsNone(excursions[0]["close"])

    def test_quantiles_weight_each_gap_by_the_blocks_it_lasted(self):
        # 10 bps for blocks 1..8, 90 bps for blocks 9..10.
        total, (p50, p90, p99), largest, outside = time_weighted_quantiles(
            [(1, 10), (9, -90)], last_block=10
        )
        self.assertEqual(total, 10)
        self.assertEqual((p50, p90, p99, largest), (10.0, 90.0, 90.0, 90.0))
        self.assertEqual(outside, 2)


if __name__ == "__main__":
    unittest.main()
