"""Offline checks for outcome_sum.py. Run: python3 -m unittest discover -s lessons/08-outcome-sum"""

import gzip
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from evidence import Evidence
from outcome_sum import (
    CLOB_URL,
    FEE_STEP,
    GAMMA_URL,
    MICRO,
    fee_rate,
    is_complete,
    is_tradable,
    longest_run,
    measure_event,
    observe,
    quantile,
    read_books,
    report,
    run_sample,
    select_events,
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


def market(active=True, closed=False, accepting=True, prices='["0.5", "0.5"]', **fields):
    return {
        "active": active,
        "closed": closed,
        "acceptingOrders": accepting,
        "enableOrderBook": True,
        "outcomes": '["Yes", "No"]',
        "outcomePrices": prices,
        **fields,
    }


def observed(*reads):
    event = {
        "title": "Fixture",
        "complete": True,
        "outcomes": [{"token": token, "rate": 0} for token in ("A", "B")],
    }
    reads = [(books, ["start", "end"]) for books in reads]
    with patch("outcome_sum.read_books", side_effect=reads):
        observe([event], polls=len(reads) - 1, interval=0, store=Mock(offline=True))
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
        self.assertIn("event polls with a hash for every selected book   0 of 1", text)
        self.assertNotIn("bid sum minus 1:", text)

    def test_one_missing_book_breaks_the_event_and_both_adjacent_matches(self):
        empty = {"hash": "a", "bids": [], "asks": []}
        full = {"A": empty, "B": dict(empty, hash="b")}
        event = observed(full, {"A": empty}, full, full)
        self.assertEqual([state["bid_sum"] for state in event["states"]], [0, None, 0])
        self.assertEqual([state["held"] for state in event["states"]], [False, False, True])

    def test_unpinned_quotes_break_price_runs_and_hash_matches(self):
        book = {
            "bids": [{"price": "0.60", "size": "100"}],
            "asks": [{"price": "0.61", "size": "100"}],
        }
        pinned = {"A": dict(book, hash="a"), "B": dict(book, hash="b")}
        for other in (book, pinned["B"]):
            with self.subTest(other_hash=other.get("hash")):
                event = observed(pinned, {"A": book, "B": other}, pinned, pinned)
                states = event["states"]
                self.assertEqual([s["bid_sum"] for s in states], [1_200_000, None, 1_200_000])
                self.assertIsNone(states[1]["ask_sum"])
                self.assertEqual([s["held"] for s in states], [False, False, True])
                text = report_text(event)
                self.assertIn("event polls with a hash for every selected book   2 of 3", text)
                row = next(line for line in text.splitlines() if "Fixture" in line)
                self.assertEqual(row.split()[-3:-1], ["2", "1"])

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
        store = Mock()
        store.json.return_value = []
        store.window.side_effect = [("a", "b"), ("c", "d")]
        self.assertEqual(read_books(tokens, store, poll=7), ({}, ["a", "d"]))
        calls = store.json.call_args_list
        self.assertEqual([len(call.args[2]) for call in calls], [500, 1])
        self.assertEqual(
            calls[-1].args, ("books-0007-0500", f"{CLOB_URL}/books", [{"token_id": "500"}])
        )

    def test_a_run_requires_a_bid_sum_strictly_above_one(self):
        def books(second_bid):
            def book(token, price):
                return {"hash": token + price, "bids": [{"price": price, "size": "5"}], "asks": []}

            return {"A": book("A", "0.50"), "B": book("B", second_bid)}

        polls = [books(p) for p in ("0.51", "0.50", "0.51", "0.49", "0.51", "0.51")]
        event = observed(*polls)
        row = next(line for line in report_text(event).splitlines() if "Fixture" in line)
        self.assertEqual(row.split()[-3:-1], ["3", "1"])


class SampleReplayTest(unittest.TestCase):
    def test_missing_manifest_never_falls_back_to_a_live_read(self):
        with (
            tempfile.TemporaryDirectory() as temporary,
            patch("evidence.open_request", side_effect=AssertionError("network")),
            self.assertRaises(FileNotFoundError),
        ):
            run_sample(Path(temporary), 1, 1, 2, offline=True)

    def test_replays_the_entire_report_from_recorded_requests(self):
        def response(data):
            result = io.BytesIO(json.dumps(data).encode())
            result.headers = {}
            result.status = 200
            return result

        markets = [
            market(version="v1", clobTokenIds=[yes, no], feesEnabled=False,
                   negRisk=True, negRiskMarketID="group")
            for yes, no in (("11", "12"), ("21", "22"))
        ]
        listed = [{"title": "Fixture", "negRisk": True, "negRiskMarketID": "group",
                   "negRiskAugmented": False, "markets": markets}]
        books = [
            {"asset_id": token, "hash": token, "bids": [{"price": "0.6", "size": "5"}], "asks": []}
            for token in ("11", "21")
        ]
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            replies = [response(listed), response(books), response(books)]
            with (
                patch("evidence.open_request", side_effect=replies) as read,
                patch("outcome_sum.time.sleep"),
                redirect_stdout(io.StringIO()) as online,
            ):
                run_sample(directory, 1, 1, 2, offline=False)
            self.assertEqual(read.call_count, 3)
            with (
                patch("evidence.open_request", side_effect=AssertionError("network")),
                patch("outcome_sum.time.sleep", side_effect=AssertionError("sleep")),
                redirect_stdout(io.StringIO()) as replay,
            ):
                run_sample(directory, 1, 1, 2, offline=True)
            self.assertEqual(online.getvalue(), replay.getvalue())
            self.assertIn("all hashes matched at the next read    1 of 1", replay.getvalue())
            path = directory / "window.json"
            metadata = json.loads(path.read_bytes())
            metadata["book_read_windows"].reverse()
            path.write_text(json.dumps(metadata))
            with self.assertRaisesRegex(ValueError, "recorded read windows"):
                run_sample(directory, 1, 1, 2, offline=True)


class TopOfBookTest(unittest.TestCase):
    def test_best_quote_requires_positive_size(self):
        book = {
            "bids": [{"price": "0.70", "size": "0"}],
            "asks": [{"price": "0.30", "size": "0"}, {"price": "0.60", "size": "100"}],
        }
        self.assertEqual(top_of_book(book), {"bid": None, "ask": (600_000, 100_000_000)})

    def test_best_prices_and_sizes_in_the_guide_order(self):
        book = {
            "bids": [{"price": "0.37", "size": "500"}, {"price": "0.38", "size": "120.5"}],
            "asks": [{"price": "0.41", "size": "900"}, {"price": "0.40", "size": "80"}],
        }
        self.assertEqual(
            top_of_book(book),
            {"bid": (380_000, 120_500_000), "ask": (400_000, 80_000_000)},
        )

    def test_best_prices_and_sizes_in_the_batch_schema_order(self):
        book = {
            "bids": [{"price": "0.45", "size": "100"}, {"price": "0.44", "size": "200"}],
            "asks": [{"price": "0.46", "size": "150"}, {"price": "0.47", "size": "250"}],
        }
        self.assertEqual(
            top_of_book(book),
            {"bid": (450_000, 100_000_000), "ask": (460_000, 150_000_000)},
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
        prices = ("0.006", "0.047", "0.948")
        for size, expected in (("100", -40), ("5", 20)):
            with self.subTest(size=size):
                legs = [leg(bid=bid, rate="0.01", size=size) for bid in prices]
                self.assertEqual(measure_event(legs, complete=True)["sell_net"], expected)

        legs = [leg(bid=bid, rate="0.01", size="5") for bid in prices]
        result = measure_event(legs, complete=True)
        gross = result["sell_net"] + result["sell_fees"]
        self.assertEqual(gross, to_micro("0.00500"))
        self.assertEqual(result["sell_fees"], to_micro("0.00498"))
        nearest_fees = 0
        for outcome in legs:
            price, shares = outcome["bid"]
            numerator = shares * outcome["rate"] * price * (MICRO - price)
            denominator = MICRO**3 * FEE_STEP
            nearest_fees += ((numerator + denominator // 2) // denominator) * FEE_STEP
        self.assertEqual(nearest_fees, to_micro("0.00500"))
        self.assertEqual(gross - nearest_fees, 0)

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


class SelectionTest(unittest.TestCase):
    def setUp(self):
        self.first = market(
            version="v1", clobTokenIds='["11","12"]', positionIds=["21", "22"],
            feesEnabled=False, negRisk=True, negRiskMarketID="group",
        )
        self.second = dict(self.first, clobTokenIds='["13","14"]', positionIds=["23", "24"])

    def select(self, *markets):
        event = {
            "title": "Fixture", "negRisk": True, "negRiskMarketID": "group",
            "negRiskAugmented": False, "markets": markets,
        }
        return select_events([event], 1)

    def test_duplicate_yes_cannot_turn_one_60_pusd_bid_into_a_surplus(self):
        selected = self.select(self.first, dict(self.first))
        self.assertEqual(selected, [])

    def test_yes_id_follows_label_and_version(self):
        second = dict(self.second, version="v2", outcomes='["No", "Yes"]')
        (event,) = self.select(self.first, second)
        self.assertEqual([o["token"] for o in event["outcomes"]], ["11", "24"])
        self.assertTrue(event["complete"])

    def test_unsupported_and_missing_versions_do_not_enter_the_cohort(self):
        missing = self.first.copy()
        del missing["version"]
        for entry in (dict(self.first, version="v3"), missing):
            with self.subTest(entry=entry):
                self.assertEqual(self.select(entry, self.second), [])

    def test_unidentified_positions_and_ambiguous_labels_do_not_enter_the_cohort(self):
        for fields in (
            {"version": "v2", "positionIds": [None, "23"]},
            {"outcomes": '["Yes", "Yes"]'},
            {"outcomes": None},
        ):
            with self.subTest(fields=fields):
                self.assertEqual(self.select(dict(self.first, **fields), self.second), [])

    def test_only_markets_from_the_same_negative_risk_group_form_a_basket(self):
        self.assertEqual(self.select(self.first, dict(self.second, negRiskMarketID="other")), [])


class CompleteSetTest(unittest.TestCase):
    def test_trading_flags_require_explicit_booleans(self):
        flags = {"active": True, "acceptingOrders": True, "enableOrderBook": True}
        for row in (
            flags,
            market(closed=0),
            market(active=1),
            market(accepting="true"),
            market(enableOrderBook="false"),
        ):
            with self.subTest(row=row):
                self.assertFalse(is_tradable(row))
                self.assertFalse(is_complete({"negRiskAugmented": False, "markets": [market(), row]}))

    def test_missing_augmentation_flag_cannot_establish_completeness(self):
        self.assertFalse(is_complete({"markets": [market(), market()]}))

    def test_closed_prices_follow_the_order_of_the_yes_no_labels(self):
        for prices, expected in (('["1", "0"]', True), ('["0", "1"]', False)):
            gone = market(closed=True, accepting=False, outcomes='["No", "Yes"]', prices=prices)
            with self.subTest(prices=prices):
                event = {"negRiskAugmented": False, "markets": [market(), gone]}
                self.assertEqual(is_complete(event), expected)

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
    def test_negative_fee_rate_is_ineligible(self):
        schedule = {"exponent": 1, "rate": "-0.05"}
        self.assertIsNone(fee_rate({"feesEnabled": True, "feeSchedule": schedule}))

    def test_fee_rate_distinguishes_disabled_from_unknown(self):
        self.assertEqual(fee_rate({"feesEnabled": False}), 0)
        schedule = {"rate": "0.01", "exponent": 1}
        self.assertEqual(fee_rate({"feesEnabled": True, "feeSchedule": schedule}), 10_000)
        for metadata in (
            {},
            {"feesEnabled": True},
            {"feesEnabled": True, "feeSchedule": {"exponent": 1}},
            {"feesEnabled": True, "feeSchedule": {"exponent": 2, "rate": "0.05"}},
            {"feesEnabled": True, "feeSchedule": {"exponent": 1, "rate": "Infinity"}},
            {"feesEnabled": True, "feeSchedule": {"exponent": True, "rate": "0.05"}},
            {"feesEnabled": True, "feeSchedule": ["0.05"]},
        ):
            with self.subTest(metadata=metadata):
                self.assertIsNone(fee_rate(metadata))

    def test_rate_is_parsed_from_the_exact_cached_response(self):
        raw = b'{"feesEnabled":true,"feeSchedule":{"exponent":1,"rate":0.049999999999999999999999999999999999}}'
        encoded = gzip.compress(raw)
        response = io.BytesIO(encoded)
        response.headers = {"Content-Encoding": "gzip"}
        response.status = 200
        with tempfile.TemporaryDirectory() as directory:
            url = f"{GAMMA_URL}/events"
            with patch("evidence.open_request", return_value=response):
                metadata = Evidence(directory).json("events", url)
            saved = Path(directory) / "raw/gamma-api.polymarket.com/events/attempt-001.body.gz"
            self.assertEqual(gzip.decompress(saved.read_bytes()), encoded)
            with patch("evidence.open_request", side_effect=AssertionError("network")):
                self.assertEqual(Evidence(directory, offline=True).json("events", url), metadata)
        self.assertIsNone(fee_rate(metadata))

    def test_millionths_are_exact_beyond_default_decimal_precision(self):
        with self.assertRaises(ValueError):
            to_micro("0.049999999999999999999999999999999999")
        self.assertEqual(to_micro("0.050000000000000000000000000000000000"), 50_000)

    def test_429_honors_retry_after(self):
        url = f"{CLOB_URL}/books"
        for header, delay in (
            ("120", 120),
            ("Thu, 01 Jan 1970 00:02:00 GMT", 120),
            ("Thu, 01 Jan 1970 00:00:01 GMT", 2),
            ("invalid", 2),
        ):
            with self.subTest(header=header):
                limited = HTTPError(url, 429, "rate limited", {"Retry-After": header}, None)
                response = io.BytesIO(b"[]")
                response.headers = {}
                response.status = 200
                with (
                    tempfile.TemporaryDirectory() as directory,
                    patch("evidence.open_request", side_effect=[limited, response]),
                    patch("time.time", return_value=0),
                    patch("time.sleep") as wait,
                ):
                    self.assertEqual(Evidence(directory).json("books", url, []), [])
                wait.assert_called_once_with(delay)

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
