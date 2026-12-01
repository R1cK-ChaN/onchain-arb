"""Conditional hold estimates use the published purchase instant and saved fields."""

import unittest

from audit import compare_range, hold_estimates, scheduled_open, weather_payouts, weather_scenarios
from compare import stamp


class EstimateTest(unittest.TestCase):
    def test_each_leg_and_later_hold_use_the_selected_markets_timer(self):
        purchase = stamp("2026-11-30T12:00:26.548Z")
        pair = {"poly_reference": "2026-11-30T22:00:00Z"}
        kalshi = {"expected_expiration_time": "2026-11-30T23:00:00Z",
                  "settlement_timer_seconds": 300}
        self.assertEqual(
            hold_estimates(pair, {"customLiveness": 900}, kalshi, purchase),
            ("10h 14m", "11h 4m", "11h 4m"),
        )
        kalshi["expected_expiration_time"] = None
        self.assertEqual(hold_estimates(pair, {}, kalshi, purchase), ("11h 59m", None, None))

    def test_earliest_weather_scenarios_are_conditional_on_the_written_rule(self):
        purchase = stamp("2026-11-30T12:00:26.548Z")
        kalshi = {"early_close_condition": "First of 7 or 8 AM ET after release, or one week later.",
                  "settlement_timer_seconds": 300}
        self.assertEqual(weather_scenarios(kalshi, purchase),
                         ["12:05 UTC (1d 0h 4m)", "13:05 UTC (1d 1h 4m)"])
        kalshi["early_close_condition"] = "After release"
        self.assertIsNone(weather_scenarios(kalshi, purchase))

    def test_candle_range_does_not_establish_an_instantaneous_quote_or_missing_side(self):
        self.assertEqual(compare_range(".40", ["0.4", "0.4"]), ("0.4", "fixed candle matches"))
        self.assertEqual(compare_range(".42", ["0.4", "0.4"])[1], "differs")
        self.assertEqual(compare_range(".42", ["0.4", "0.44"])[1], "within minute range")
        self.assertEqual(compare_range(".39", ["0.4", "0.44"])[1], "outside minute range")
        self.assertEqual(compare_range("—", None), (None, "no candle evidence"))
        self.assertNotIn("matches", compare_range("—", ["0.4", "0.4"])[1])

    def test_weather_scenario_requires_the_right_stations_and_brackets(self):
        poly = {"groupItemTitle": "60-61°F", "description": "Use KDAL"}
        kalshi = {"rules_primary": "Use CLIDFW", "strike_type": "between", "floor_strike": 60,
                  "cap_strike": 61}
        self.assertEqual(weather_payouts(poly, kalshi, 60, 62, "KDAL", "CLIDFW"), "0 / 0")
        self.assertEqual(weather_payouts(poly, kalshi, 62, 61, "KDAL", "CLIDFW"), "1 / 1")
        self.assertIsNone(weather_payouts(poly, kalshi, 60, 62, "KLGA", "CLINYC"))

    def test_opening_and_closing_fields_must_cover_the_full_request_interval(self):
        start = "2026-11-30T12:00:08.565Z"
        poly = {"acceptingOrdersTimestamp": start, "closed": False}
        kalshi = {"open_time": start, "close_time": "2026-11-30T12:00:30Z"}
        self.assertTrue(scheduled_open(poly, kalshi))
        poly["closed"] = True
        self.assertIsNone(scheduled_open(poly, kalshi))
        poly["closedTime"] = "2026-11-30T12:00:18Z"
        self.assertFalse(scheduled_open(poly, kalshi))


if __name__ == "__main__":
    unittest.main()
