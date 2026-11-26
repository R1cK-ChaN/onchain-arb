"""Offline checks for outcome_sum.py. Run: python3 -m unittest discover -s lessons/08-outcome-sum"""

import unittest

from outcome_sum import (
    MICRO,
    is_complete,
    longest_run,
    measure_event,
    quantile,
    taker_fee,
    to_micro,
    top_of_book,
)


def leg(bid=None, ask=None, rate="0", size="1000"):
    """One outcome: best YES bid and ask as decimal strings, each for `size` shares."""
    return {
        "rate": to_micro(rate),
        "bid": None if bid is None else (to_micro(bid), to_micro(size)),
        "ask": None if ask is None else (to_micro(ask), to_micro(size)),
    }


def market(active=True, closed=False, accepting=True, prices='["0.5", "0.5"]'):
    return {
        "active": active,
        "closed": closed,
        "acceptingOrders": accepting,
        "enableOrderBook": True,
        "outcomePrices": prices,
    }


class TopOfBookTest(unittest.TestCase):
    def test_best_prices_are_the_last_entries(self):
        book = {
            "bids": [{"price": "0.37", "size": "500"}, {"price": "0.38", "size": "120.5"}],
            "asks": [{"price": "0.41", "size": "900"}, {"price": "0.40", "size": "80"}],
        }
        self.assertEqual(
            top_of_book(book),
            {"bid": (380_000, 120_500_000), "ask": (400_000, 80_000_000)},
        )

    def test_an_empty_side_or_a_missing_book_has_no_best_price(self):
        self.assertEqual(top_of_book({"bids": [], "asks": []}), {"bid": None, "ask": None})
        self.assertEqual(top_of_book(None), {"bid": None, "ask": None})


class SellSideTest(unittest.TestCase):
    def test_bids_above_one_are_a_gain_before_fees(self):
        legs = [leg(bid="0.40"), leg(bid="0.35"), leg(bid="0.30")]
        result = measure_event(legs, complete=False)
        self.assertEqual(result["bid_sum"], MICRO + 50_000)
        self.assertEqual(result["sell_fees"], 0)
        self.assertEqual(result["sell_net"], to_micro("5"))  # 100 sets * 0.05

    def test_the_fee_on_every_leg_comes_off(self):
        legs = [leg(bid=bid, rate="0.05") for bid in ("0.40", "0.35", "0.30")]
        result = measure_event(legs, complete=False)
        # 100 * 0.05 * (0.40*0.60 + 0.35*0.65 + 0.30*0.70) = 3.3875
        self.assertEqual(result["sell_fees"], to_micro("3.3875"))
        self.assertEqual(result["sell_net"], to_micro("1.6125"))

    def test_an_outcome_nobody_bids_for_is_kept_unsold(self):
        legs = [leg(bid="0.60"), leg(bid="0.45"), leg(bid=None)]
        result = measure_event(legs, complete=False)
        self.assertEqual(result["bid_sum"], MICRO + 50_000)
        self.assertEqual(result["bid_legs"], 2)

    def test_the_smallest_bid_limits_how_many_sets_sell(self):
        legs = [leg(bid="0.60", size="800"), leg(bid="0.45", size="7.5")]
        self.assertEqual(measure_event(legs, complete=False)["sell_size"], to_micro("7.5"))


class BuySideTest(unittest.TestCase):
    def test_asks_below_one_on_a_complete_set_are_a_gain_before_fees(self):
        legs = [leg(ask="0.30"), leg(ask="0.30"), leg(ask="0.30")]
        result = measure_event(legs, complete=True)
        self.assertEqual(result["ask_sum"], MICRO - 100_000)
        self.assertEqual(result["buy_net"], to_micro("10"))

    def test_asks_are_not_summed_when_the_outcomes_are_not_a_complete_set(self):
        legs = [leg(ask="0.30"), leg(ask="0.30"), leg(ask="0.30")]
        self.assertIsNone(measure_event(legs, complete=False)["ask_sum"])

    def test_asks_are_not_summed_when_one_outcome_has_no_ask(self):
        legs = [leg(ask="0.30"), leg(ask=None)]
        self.assertIsNone(measure_event(legs, complete=True)["ask_sum"])


class CompleteSetTest(unittest.TestCase):
    def test_every_outcome_listed_and_tradable(self):
        self.assertTrue(is_complete({"negRiskAugmented": False, "markets": [market(), market()]}))

    def test_an_event_that_can_gain_outcomes_is_never_complete(self):
        self.assertFalse(is_complete({"negRiskAugmented": True, "markets": [market(), market()]}))

    def test_an_outcome_that_already_resolved_no_can_be_left_out(self):
        gone = market(closed=True, accepting=False, prices='["0", "1"]')
        self.assertTrue(is_complete({"negRiskAugmented": False, "markets": [market(), gone]}))

    def test_a_closed_outcome_that_did_not_resolve_no_breaks_the_set(self):
        won = market(closed=True, accepting=False, prices='["1", "0"]')
        self.assertFalse(is_complete({"negRiskAugmented": False, "markets": [market(), won]}))

    def test_an_open_outcome_that_cannot_be_traded_breaks_the_set(self):
        paused = market(accepting=False)
        self.assertFalse(is_complete({"negRiskAugmented": False, "markets": [market(), paused]}))


class HelpersTest(unittest.TestCase):
    def test_taker_fee_matches_the_published_table(self):
        self.assertEqual(taker_fee(to_micro("100"), to_micro("0.50"), to_micro("0.05")), 1_250_000)
        self.assertEqual(taker_fee(to_micro("100"), to_micro("0.30"), to_micro("0.01")), 210_000)

    def test_longest_run_counts_consecutive_true_values(self):
        self.assertEqual(longest_run([False, True, True, False, True]), 2)
        self.assertEqual(longest_run([False, False]), 0)

    def test_quantile_returns_an_observed_value(self):
        self.assertEqual([quantile([5, 1, 3, 2, 4], q) for q in (0.5, 0.9)], [3, 5])


if __name__ == "__main__":
    unittest.main()
