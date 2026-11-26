"""Offline checks for replay.py. Run: python3 -m unittest discover -s lessons/02-gap-over-time"""

import unittest

from replay import SUSHI, UNI, replay, time_weighted_quantiles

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


class ReplayTest(unittest.TestCase):
    def test_gap_inside_the_fee_band_is_not_an_excursion(self):
        events = [event(1, 0, UNI, 2000), event(1, 1, SUSHI, 2010)]  # 50 bps
        block_gaps, excursions = replay(events)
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
        block_gaps, excursions = replay(events)
        self.assertEqual(len(excursions), 1)
        excursion = excursions[0]
        self.assertEqual(excursion["open"]["tx"], events[2]["tx"])
        self.assertEqual(excursion["close"]["tx"], events[4]["tx"])
        self.assertAlmostEqual(excursion["peak_gap"], 250.0, places=6)
        self.assertGreater(excursion["profit"], 0)
        # Block 5 is recorded once, with the gap after its last event.
        self.assertEqual([block for block, _ in block_gaps], [1, 5, 7])
        self.assertAlmostEqual(block_gaps[1][1], 250.0, places=6)

    def test_excursion_still_open_at_the_end_has_no_close(self):
        events = [event(1, 0, UNI, 2000), event(1, 1, SUSHI, 2040)]
        _, excursions = replay(events)
        self.assertIsNone(excursions[0]["close"])

    def test_quantiles_weight_each_gap_by_the_blocks_it_lasted(self):
        # 10 bps for blocks 1..8, 90 bps for blocks 9..10.
        total, (p50, p90, p99), largest, outside = time_weighted_quantiles(
            [(1, 10.0), (9, -90.0)], last_block=10, fee_band_bps=60.0
        )
        self.assertEqual(total, 10)
        self.assertEqual((p50, p90, p99, largest), (10.0, 90.0, 90.0, 90.0))
        self.assertEqual(outside, 2)


if __name__ == "__main__":
    unittest.main()
