"""Offline checks for outcome_sum.py. Run: python3 -m unittest discover -s lessons/08-outcome-sum"""

import gzip
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from outcome_sum import (
    MICRO,
    fee_rate,
    fetch_json,
    is_complete,
    is_tradable,
    longest_run,
    measure_event,
    observe,
    quantile,
    read_books,
    report,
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


def observed(*reads):
    event = {
        "title": "Fixture",
        "complete": True,
        "outcomes": [{"token": token, "rate": 0} for token in ("A", "B")],
    }
    with patch("outcome_sum.read_books", side_effect=reads):
        observe([event], polls=len(reads) - 1, interval=0)
    return event


def report_text(event):
    with redirect_stdout(io.StringIO()) as output:
        report([event], interval=2)
    return output.getvalue()


class ObservationTest(unittest.TestCase):
    def test_two_omissions_supply_neither_a_bid_sum_nor_a_hash_match(self):
        event = observed({}, {})
        (state,) = event["states"]
        self.assertEqual((state["bid_sum"], state["ask_sum"], state["held"]), (None, None, False))
        text = report_text(event)
        self.assertIn("event polls with every selected book   0 of 1", text)
        self.assertNotIn("bid sum minus 1:", text)

    def test_one_missing_book_breaks_the_event_and_both_adjacent_matches(self):
        empty = {"hash": "a", "bids": [], "asks": []}
        full = {"A": empty, "B": dict(empty, hash="b")}
        event = observed(full, {"A": empty}, full, full)
        self.assertEqual([state["bid_sum"] for state in event["states"]], [0, None, 0])
        self.assertEqual([state["held"] for state in event["states"]], [False, False, True])

    def test_a_returned_book_without_a_hash_can_quote_but_never_match(self):
        empty = {"bids": [], "asks": []}
        full = {"A": empty, "B": dict(empty, hash="b")}
        (state,) = observed(full, full)["states"]
        self.assertEqual(state["bid_sum"], 0)
        self.assertFalse(state["held"])

    def test_one_positive_poll_reports_one_read_even_if_next_hash_changes(self):
        book = {"hash": "a", "bids": [{"price": "0.60", "size": "5"}], "asks": []}
        full = {"A": book, "B": dict(book, hash="b")}
        event = observed(full, dict(full, B=dict(book, hash="changed")))
        self.assertFalse(event["states"][0]["held"])
        row = next(line for line in report_text(event).splitlines() if "Fixture" in line)
        self.assertEqual(row.split()[-3:-1], ["1", "1"])

    def test_a_missing_poll_breaks_a_positive_run(self):
        book = {"hash": "a", "bids": [{"price": "0.60", "size": "5"}], "asks": []}
        full = {"A": book, "B": dict(book, hash="b")}
        event = observed(full, {}, full, full)
        row = next(line for line in report_text(event).splitlines() if "Fixture" in line)
        self.assertEqual(row.split()[-3:-1], ["2", "1"])

    def test_501_tokens_take_two_batches(self):
        tokens = [str(number) for number in range(501)]
        with patch("outcome_sum.fetch_json", return_value=[]) as fetch:
            read_books(tokens)
        self.assertEqual([len(call.args[1]) for call in fetch.call_args_list], [500, 1])
        self.assertEqual(fetch.call_args_list[-1].args[1], [{"token_id": "500"}])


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
        self.assertEqual(result["sell_net"] + to_micro("100"), to_micro("105"))

    def test_the_smallest_bid_limits_how_many_sets_sell(self):
        legs = [leg(bid="0.60", size="800"), leg(bid="0.45", size="7.5")]
        result = measure_event(legs, complete=False)
        self.assertEqual(result["sell_size"], to_micro("7.5"))
        self.assertEqual(result["sell_net"], to_micro("0.375"))

    def test_per_leg_fee_rounding_can_change_the_sign_at_five_sets(self):
        for size, expected in (("100", -40), ("5", 20)):
            with self.subTest(size=size):
                legs = [leg(bid=bid, rate="0.01", size=size) for bid in ("0.006", "0.047", "0.948")]
                self.assertEqual(measure_event(legs, complete=True)["sell_net"], expected)

    def test_three_skewed_bids_can_cost_less_in_fees_than_two_even_bids(self):
        cases = [(("0.50", "0.50"), "2.50"), (("0.98", "0.01", "0.01"), "0.1970")]
        for bids, expected in cases:
            with self.subTest(bids=bids):
                result = measure_event([leg(bid=bid, rate="0.05") for bid in bids], complete=True)
                self.assertEqual(result["bid_sum"], MICRO)
                self.assertEqual(result["sell_fees"], to_micro(expected))


class BuySideTest(unittest.TestCase):
    def test_asks_below_one_on_a_complete_set_are_a_gain_before_fees(self):
        legs = [leg(ask="0.30"), leg(ask="0.30"), leg(ask="0.30")]
        result = measure_event(legs, complete=True)
        self.assertEqual(result["ask_sum"], MICRO - 100_000)
        self.assertEqual(result["buy_net"], to_micro("10"))

    def test_buy_cost_and_fees_use_the_smallest_ask(self):
        legs = [leg(ask="0.4", rate="0.05"), leg(ask="0.4", size="7.5", rate="0.05")]
        result = measure_event(legs, complete=True)
        self.assertEqual(result["buy_fees"], to_micro("0.18"))
        self.assertEqual(result["buy_net"], to_micro("1.32"))

    def test_fractional_leg_receipts_round_down_and_payments_round_up(self):
        legs = [leg(bid="0.55", ask="0.45", size="0.000005") for _ in range(2)]
        result = measure_event(legs, complete=True)
        self.assertEqual(result["sell_net"], -1)
        self.assertEqual(result["buy_net"], -1)

    def test_asks_are_not_summed_when_the_outcomes_are_not_a_complete_set(self):
        legs = [leg(ask="0.40"), leg(ask="0.40")]
        self.assertEqual(sum(outcome["ask"][0] for outcome in legs), to_micro("0.80"))
        self.assertIsNone(measure_event(legs, complete=False)["ask_sum"])

    def test_asks_are_not_summed_when_one_outcome_has_no_ask(self):
        legs = [leg(ask="0.30"), leg(ask=None)]
        self.assertIsNone(measure_event(legs, complete=True)["ask_sum"])


class CompleteSetTest(unittest.TestCase):
    def test_every_outcome_listed_and_tradable(self):
        self.assertTrue(is_complete({"negRiskAugmented": False, "markets": [market(), market()]}))

    def test_an_event_that_can_gain_outcomes_is_never_complete(self):
        self.assertFalse(is_complete({"negRiskAugmented": True, "markets": [market(), market()]}))

    def test_other_can_pass_the_trading_flags_in_an_augmented_event(self):
        other = dict(market(), negRiskOther=True)
        self.assertTrue(is_tradable(other))
        self.assertFalse(is_complete({"negRiskAugmented": True, "markets": [market(), other]}))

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
    def test_fee_rate_distinguishes_disabled_from_unknown(self):
        self.assertEqual(fee_rate({"feesEnabled": False}), 0)
        schedule = {"rate": "0.01", "exponent": 1}
        self.assertEqual(fee_rate({"feesEnabled": True, "feeSchedule": schedule}), 10_000)
        for metadata in (
            {},
            {"feesEnabled": True},
            {"feesEnabled": True, "feeSchedule": {"exponent": 1}},
            {"feesEnabled": True, "feeSchedule": {"exponent": 2, "rate": "0.05"}},
        ):
            with self.subTest(metadata=metadata):
                self.assertIsNone(fee_rate(metadata))

    def test_rate_is_parsed_from_the_exact_cached_response(self):
        raw = b'{"feesEnabled":true,"feeSchedule":{"exponent":1,"rate":0.049999999999999999}}'
        response = io.BytesIO(gzip.compress(raw))
        response.headers = {"Content-Encoding": "gzip"}
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "events.json.gz"
            with patch("urllib.request.urlopen", return_value=response):
                metadata = fetch_json("https://example.invalid/events", cache_file=target)
            self.assertEqual(gzip.decompress(target.read_bytes()), raw)
        self.assertIsNone(fee_rate(metadata))

    def test_429_waits_before_retrying(self):
        url = "https://example.invalid/books"
        limited = HTTPError(url, 429, "rate limited", {"Retry-After": "9"}, None)
        response = io.BytesIO(b"[]")
        response.headers = {}
        with patch("urllib.request.urlopen", side_effect=[limited, response]), patch("time.sleep") as wait:
            self.assertEqual(fetch_json(url, []), [])
        wait.assert_called_once_with(9)

    def test_taker_fee_matches_the_published_table(self):
        self.assertEqual(taker_fee(to_micro("100"), to_micro("0.50"), to_micro("0.05")), 1_250_000)
        self.assertEqual(taker_fee(to_micro("100"), to_micro("0.30"), to_micro("0.01")), 210_000)

    def test_longest_run_counts_consecutive_true_values(self):
        self.assertEqual(longest_run([False, True, True, False, True]), 2)
        self.assertEqual(longest_run([False, False]), 0)

    def test_quantile_returns_an_observed_value(self):
        self.assertEqual([quantile([5, 1, 3, 2, 4], q) for q in (0.5, 0.9)], [3, 5])
        self.assertEqual(quantile(range(1, 61), 0.5), 30)


if __name__ == "__main__":
    unittest.main()
