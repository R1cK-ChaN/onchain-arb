"""Offline checks for lesson 25, using invented books and one mocked HTTP retry."""

import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from urllib.error import HTTPError

import capture
import compare
from evidence import Evidence


AS_OF = "2026-11-30T12:00:00Z"


def batch(data, end=AS_OF):
    return {"start": AS_OF, "end": end, "data": data}


def poly_row(identifier, price):
    return {
        "asset_id": identifier, "timestamp": "42", "hash": f"h-{identifier}", "min_order_size": "5",
        "bids": [], "asks": [{"price": price, "size": "100"}],
    }


def sample():
    return {
        "poly": batch([poly_row("away", ".35"), poly_row("home", ".68")]),
        "kalshi": batch({"orderbooks": [{"ticker": "GAME-26-HOME", "orderbook_fp": {
            "yes_dollars": [[".70", "100"]], "no_dollars": [[".25", "200"]],
        }}]}),
    }


def metadata():
    pair = {
        "name": "Home wins", "gamma_id": "44", "poly_yes": "Home", "kalshi_ticker": "GAME-26-HOME",
        "kalshi_yes": "Home", "sources": "Two results services.", "deadline": "End of the day.",
        "exception": "Draws differ.", "hedge": "Assume a winner.", "poly_reference": AS_OF,
        "reference_basis": "Illustrative result time.",
    }
    market = {
        "id": "44", "question": "Who wins?", "description": "Read the final score.",
        "active": True, "closed": False, "acceptingOrders": True, "feesEnabled": False,
        "outcomes": '["Away", "Home"]', "version": "v1", "clobTokenIds": '["away", "home"]',
    }
    kalshi = {
        "ticker": pair["kalshi_ticker"], "yes_sub_title": "Home", "title": "Home to win",
        "status": "active", "rules_primary": "Use the league result.", "rules_secondary": "A tie pays half.",
        "close_time": "2026-12-01T12:00:00Z", "latest_expiration_time": "2026-12-02T12:00:00Z",
        "expected_expiration_time": "2026-12-01T12:00:00Z", "settlement_timer_seconds": 300,
    }
    event = {"series_ticker": "GAME", "fee_multiplier_override": 0}
    series = {"fee_type": "quadratic", "fee_multiplier": 1, "contract_terms_url": "example.pdf"}
    return {
        "pairs": [pair], "gamma": batch([market]),
        "events": {"GAME-26": batch({"markets": [kalshi], "event": event})},
        "series": {"GAME": batch({"series": series})},
    }


def replay(meta, samples, summary=False):
    with TemporaryDirectory() as directory, patch("urllib.request.urlopen", side_effect=AssertionError):
        root = Path(directory)
        capture.save(root / "metadata.json.gz", meta)
        for index, books in enumerate(samples, 1):
            capture.save(root / f"sample-{index:03d}.json.gz", books)
        with redirect_stdout(io.StringIO()) as output:
            compare.report(root, summary=summary)
        return output.getvalue()


class OrdersTest(unittest.TestCase):
    def test_named_outcome_can_be_the_second_token_on_either_api_version(self):
        market = metadata()["gamma"]["data"][0]
        self.assertEqual(compare.aligned_tokens(market, "Home"), ("home", "away"))
        market.update(version="v2", positionIds=["red", "blue"], outcomes=["Yes", "No"])
        self.assertEqual(compare.aligned_tokens(market, "No"), ("blue", "red"))
        with self.assertRaises(ValueError):
            compare.aligned_tokens(market, "Home")

    def test_kalshi_opposite_bids_give_asks_in_price_order_with_their_sizes(self):
        yes, no = compare.kalshi_books({
            "yes_dollars": [[".5012", "3.25"], [".3", "50"]],
            "no_dollars": [[".42", "14"], [".22", "90"]],
        })
        self.assertEqual(yes.top(), "0.5012/0.58")
        self.assertEqual(no.top(), "0.42/0.4988")
        self.assertEqual(no.asks, [(498_800, 3_250_000), (700_000, 50_000_000)])

    def test_poly_best_price_is_independent_of_wire_order(self):
        raw = poly_row("home", ".68")
        raw["asks"].extend([{"price": ".12", "size": "15"}, {"price": ".11", "size": "0"}])
        raw["bids"] = [{"price": ".10", "size": "12"}, {"price": ".08", "size": "8"}]
        self.assertEqual(compare.poly_book(raw).top(), "0.1/0.12")

    def test_depth_walk_uses_part_of_second_level_and_fees_per_venue(self):
        poly = compare.Book(None, [(400_000, 25_500_000), (600_000, 100_000_000)])
        kalshi = compare.Book(None, [(500_000, 150_000_000)])
        total = compare.route(poly, kalshi, 50_000, compare.UNIT)
        self.assertEqual(total, compare.Total(104_900_000, 1_200_000, 1_750_000))
        self.assertEqual(compare.per_share(total.cost), "1.0785")
        self.assertEqual(compare.top_only(poly, kalshi, 50_000, compare.UNIT), "0.92950196 (25.5 units at the top)")

    def test_dallas_best_asks_charge_fees_on_the_matched_quantity(self):
        poly = compare.Book(None, [(630_000, 150 * compare.UNIT)], 5 * compare.UNIT)
        for available, expected in (
            (10, "0.967571 (10 units at the top)"),
            (150, "0.967563 (100 units at the top)"),
            (4, "-"),
        ):
            with self.subTest(available=available):
                kalshi = compare.Book(None, [(320_000, available * compare.UNIT)])
                self.assertEqual(compare.top_only(poly, kalshi, 10_000, compare.UNIT), expected)

    def test_best_ask_size_obeys_contract_precision_even_with_exact_cash(self):
        poly = compare.Book(None, [(480_000, 5_123_400)], 5_000_000)
        kalshi = compare.Book(None, [(500_000, 100_000_000)])
        self.assertEqual(compare.top_only(poly, kalshi, 0, 0), "0.98 (5.12 units at the top)")

    def test_rounded_best_ask_size_must_be_positive_and_meet_the_minimum(self):
        kalshi = compare.Book(None, [(500_000, 100_000_000)])
        for available, minimum in ((5_123_400, 5_121_000), (9_000, 0)):
            with self.subTest(available=available):
                poly = compare.Book(None, [(500_000, available)], minimum)
                self.assertEqual(compare.top_only(poly, kalshi, 0, 0), "-")

    def test_insufficient_depth_or_minimum_prevents_a_full_sweep(self):
        book = compare.Book(None, [(500_000, 99_990_000)])
        self.assertIsNone(compare.buy(compare.Book(None, []), 0, "K"))
        self.assertIsNone(compare.buy(book, 0, "P"))
        self.assertIsNone(compare.buy(compare.Book(None, book.asks, 5_000_000), 0, "P", contracts=1))

    def test_finer_precision_is_not_silently_truncated(self):
        with self.assertRaises(ValueError):
            compare.units(".0000007")
        with self.assertRaisesRegex(ValueError, "finer than a millionth"):
            compare.buy(compare.Book(None, [(500_000, 1)]), 0, "P")


class FeesTest(unittest.TestCase):
    def test_equivalent_json_exponents_have_the_same_rate(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "market.json.gz"
            for exponent in (1, 1.0):
                with self.subTest(exponent=exponent):
                    schedule = {"exponent": exponent, "rate": "0.01", "takerOnly": True}
                    capture.save(path, {"feesEnabled": True, "feeSchedule": schedule})
                    self.assertEqual(compare.poly_rate(compare.read(path)), 10_000)

    def test_poly_fees_floor_at_five_decimal_places(self):
        self.assertEqual(compare.poly_fee(1_000, compare.UNIT, 10_000), 0)
        self.assertEqual(compare.poly_fee(1_000, 2 * compare.UNIT, 10_000), 10)
        self.assertEqual(compare.poly_rate({"feesEnabled": False}), 0)
        with self.assertRaises(ValueError):
            compare.poly_rate({"feesEnabled": True, "feeSchedule": {"exponent": 2, "rate": ".01"}})

    def test_direct_member_rounding_accumulates_and_rebates_within_the_order(self):
        fee, carry = compare.kalshi_fee(5_000, compare.UNIT, compare.UNIT, 5_000, 0)
        self.assertEqual((fee, carry), (400, 51))
        self.assertEqual(compare.kalshi_fee(5_000, compare.UNIT, compare.UNIT, 5_000, carry), (300, 2))

    def test_rounding_aligns_cost_plus_fee_including_fractional_fills(self):
        fee, carry = compare.kalshi_fee(127_400, 10_000, compare.UNIT, 1_274, 0)
        self.assertEqual((fee, carry), (126, 48))
        self.assertEqual(1_274 + fee, 1_400)

    def test_zero_override_waiver_and_unsupported_fee_schedule(self):
        series = {"fee_type": "quadratic_with_maker_fees", "fee_multiplier": ".5"}
        as_of = compare.stamp(AS_OF)
        self.assertEqual(compare.kalshi_multiplier(series, {}, {}, as_of), 500_000)
        self.assertEqual(compare.kalshi_multiplier(series, {"fee_multiplier_override": 0}, {}, as_of), 0)
        self.assertEqual(compare.kalshi_multiplier(series, {}, {"fee_waiver_expiration_time": AS_OF}, as_of), 500_000)
        waiver = {"fee_waiver_expiration_time": "2026-12-01T00:00:00Z"}
        self.assertEqual(compare.kalshi_multiplier(series, {}, waiver, as_of), 0)
        with self.assertRaises(ValueError):
            compare.kalshi_multiplier(series, {"fee_type_override": "flat"}, {}, as_of)


class CaptureTest(unittest.TestCase):
    def test_429_honors_retry_after_and_keeps_the_read_anonymous(self):
        date = "Thu, 01 Jan 1970 00:02:00 GMT"
        for header, now, delay in (("120", 0, 120), (date, 0, 120), (date, 90, 30), (date, 125, 2), ("invalid", 0, 2)):
            with self.subTest(header=header, now=now):
                limit = HTTPError(capture.KALSHI, 429, "rate limit", {"Retry-After": header}, None)
                reply = io.BytesIO(b'{"price":0.0251}')
                reply.status = 200
                reply.headers = {}
                with (
                    TemporaryDirectory() as directory,
                    patch("evidence.open_request", side_effect=[limit, reply]) as opened,
                    patch("time.time", return_value=now),
                    patch("time.sleep") as sleep,
                ):
                    result = Evidence(directory).read(capture.KALSHI + "/markets/orderbooks?tickers=GAME")
                self.assertEqual(result["data"]["price"], "0.0251")
                sleep.assert_called_once_with(delay)
                request = opened.call_args.args[0]
                self.assertEqual(request.get_method(), "GET")
                self.assertFalse(request.has_header("Authorization"))

    def test_auth_denial_stops_and_archived_event_does_not(self):
        for code in (401, 403, 404):
            error = HTTPError(capture.KALSHI, code, "denied or missing", {}, None)
            with TemporaryDirectory() as directory, patch("evidence.open_request", side_effect=error) as opened:
                if code == 404:
                    self.assertIsNone(Evidence(directory).read(capture.KALSHI, allow_missing=True)["data"])
                else:
                    with self.assertRaisesRegex(RuntimeError, "anonymous"):
                        Evidence(directory).read(capture.KALSHI, allow_missing=True)
                opened.assert_called_once()

    def test_only_paired_open_markets_go_in_the_book_batches(self):
        meta = metadata()
        body, query = capture.book_requests(meta)
        self.assertEqual(body, [{"token_id": "away"}, {"token_id": "home"}])
        self.assertEqual(query, "tickers=GAME-26-HOME")
        meta["gamma"]["data"][0]["closed"] = True
        with redirect_stdout(io.StringIO()):
            self.assertEqual(capture.book_requests(meta), ([], ""))

    def test_market_and_event_clarifications_are_batched_and_paginated(self):
        meta = metadata()
        meta["gamma"]["data"][0]["events"] = [{"id": "999"}]
        pages = [batch([{}] * 100), batch([{}]), batch([])]
        fetch = Mock(side_effect=pages)
        notes = capture.fetch_clarifications(meta, fetch)
        self.assertEqual(len(notes["market_id"]["data"]), 101)
        self.assertIn("market_id=44", fetch.call_args_list[0].args[0])
        self.assertIn("offset=100", fetch.call_args_list[1].args[0])
        self.assertIn("event_id=999", fetch.call_args_list[2].args[0])


class ReplayTest(unittest.TestCase):
    def setUp(self):
        meta = metadata()
        self.kalshi = meta["events"]["GAME-26"]["data"]["markets"][0]
        self.ids = ("home", "away")

    def test_one_position_cannot_price_both_outcomes(self):
        meta = metadata()
        meta["gamma"]["data"][0].update(version="v2", outcomes=["Home", "Away"], positionIds=[23, "23"])
        books = sample()
        books["poly"]["data"] = [poly_row("23", ".20")]
        text = replay(meta, [books], summary=True)
        self.assertIn("Unpriced pair", text)
        self.assertNotIn("1/1 priced", text)

    def test_missing_book_state_leaves_both_directions_unpriced(self):
        for omit_hashes in (True, False):
            with self.subTest(omit_hashes=omit_hashes):
                books = sample()
                for row in books["poly"]["data"]:
                    row["timestamp"] = None
                    if omit_hashes:
                        del row["hash"]
                self.assertEqual(compare.assess(books, self.ids, self.kalshi, 0, 0)[1], (None, None))
        for index in (0, 1):
            for field in ("timestamp", "hash"):
                with self.subTest(index=index, field=field):
                    books = sample()
                    del books["poly"]["data"][index][field]
                    self.assertEqual(compare.assess(books, self.ids, self.kalshi, 0, 0)[1], (None, None))

    def test_missing_bid_leaves_only_one_direction_unpriced(self):
        books = sample()
        books["kalshi"]["data"]["orderbooks"][0]["orderbook_fp"]["yes_dollars"] = []
        quotes, (first, second) = compare.assess(books, self.ids, self.kalshi, 0, 0)
        self.assertIn("K Y -/0.75", quotes)
        self.assertIsNone(first)
        self.assertEqual(second.cost, 110_000_000)

    def test_smaller_matched_top_fill_keeps_the_same_direction_depth_quote(self):
        books = sample()
        books["poly"]["data"][1]["asks"] = [
            {"price": ".5", "size": "5.1234"}, {"price": ".6", "size": "100"},
        ]
        kalshi_book = books["kalshi"]["data"]["orderbooks"][0]["orderbook_fp"]
        kalshi_book["yes_dollars"] = [[".649", "100"]]
        # At 5.12 units the gross legs are $2.56000 and $1.79712.
        # Kalshi aligns its debit to $1.7972 even with zero trading fees.
        quotes, (first, second) = compare.assess(books, self.ids, self.kalshi, 0, 0)
        self.assertIn("A 0.85101562 (5.12 units at the top)", quotes)
        self.assertEqual(first.cost, 94_587_660)
        self.assertEqual(second.cost, 110_000_000)

    def test_incoherent_wide_and_closed_reads_are_excluded(self):
        books = sample()
        books["poly"]["data"][0]["timestamp"] = "45"
        self.assertIn("different P", compare.assess(books, self.ids, self.kalshi, 0, 0)[0])
        books = sample()
        books["kalshi"]["end"] = "2026-11-30T12:00:11Z"
        self.assertEqual(compare.assess(books, self.ids, self.kalshi, 0, 0)[1], (None, None))
        self.kalshi["close_time"] = AS_OF
        self.assertIn("past K trading close", compare.assess(sample(), self.ids, self.kalshi, 0, 0)[0])

    def test_offline_replay_prints_rules_horizon_and_both_costs(self):
        text = replay(metadata(), [sample()])
        self.assertIn("POLYMARKET", text)
        self.assertIn("A tie pays half.", text)
        self.assertIn("Hedge: Assume a winner.", text)
        self.assertIn("1d 0h 5m", text)
        self.assertIn("A (P Yes + K No): 0.98", text)
        self.assertIn("B (P No + K Yes): 1.1", text)
        self.assertIn("below 1 on 1 reads", text)

    def test_null_fee_schedule_leaves_the_next_pair_priced(self):
        meta = metadata()
        market = meta["gamma"]["data"][0]
        meta["gamma"]["data"].insert(0, dict(market, id="43", feesEnabled=True, feeSchedule=None))
        pair = dict(meta["pairs"][0], name="Missing fee", gamma_id="43", kalshi_ticker="GAME-26-MISSING")
        meta["pairs"].insert(0, pair)
        markets = meta["events"]["GAME-26"]["data"]["markets"]
        markets.append(dict(markets[0], ticker=pair["kalshi_ticker"]))
        text = replay(meta, [sample()], summary=True)
        earlier, later = text.split("\nHome wins\n")
        self.assertIn("Missing fee", earlier)
        self.assertIn("Unpriced pair", earlier)
        self.assertIn("fee", earlier.split("Unpriced pair")[1].lower())
        self.assertIn("A (P Yes + K No): 1/1 priced, first 0.98", later)
        self.assertIn("B (P No + K Yes): 1/1 priced, first 1.1", later)

    def test_unpriceable_middle_fill_keeps_five_directional_quotes(self):
        middle = sample()
        middle["poly"]["data"][1]["asks"].insert(0, {"price": "0.351", "size": "5.1234"})
        for summary in (True, False):
            with self.subTest(summary=summary):
                text = replay(metadata(), [sample(), middle, sample()], summary=summary)
                self.assertIn("A (P Yes + K No): 2/3 priced, first 0.98, last 0.98", text)
                self.assertIn("B (P No + K Yes): 3/3 priced, first 1.1, last 1.1", text)
                if not summary:
                    self.assertEqual(text.count("A (P Yes + K No): 0.98"), 2)
                    self.assertEqual(text.count("B (P No + K Yes): 1.1"), 3)
                    self.assertIn("finer than a millionth", text)

    def test_hold_uses_the_slower_payout_and_the_sports_override(self):
        meta = metadata()
        pair = meta["pairs"][0]
        pair["poly_reference"] = "2026-12-02T12:00:00Z"
        with redirect_stdout(io.StringIO()) as output:
            compare.print_lock(pair, {"customLiveness": 900}, self.kalshi, compare.stamp(AS_OF))
        self.assertIn("later payout is 2d 0h 15m", output.getvalue())

    def test_weather_hold_shows_release_condition_and_field_estimate(self):
        meta = metadata()
        kalshi = meta["events"]["GAME-26"]["data"]["markets"][0]
        condition = ("Expiry is at the first 7 or 8 am ET after the data release, "
                     "or one week after November 30, whichever is sooner.")
        kalshi.update(early_close_condition=condition, expected_expiration_time="2026-12-01T20:00:00Z")
        books = sample()
        for venue in ("poly", "kalshi"):
            books[venue]["start"] = books[venue]["end"] = "2026-11-30T10:08:29.040Z"
        for summary in (True, False):
            with self.subTest(summary=summary):
                text = replay(meta, [books], summary=summary)
                self.assertIn(condition, text)
                self.assertIn("2026-12-01T20:00:00Z + 300s (1d 9h 56m)", text)

    def test_event_note_does_not_attach_a_sibling_markets_rule(self):
        meta = metadata()
        poly, kalshi, event, series = compare.terms(meta, meta["pairs"][0])
        poly["events"] = [{"id": "999"}]
        notes = {"event_id": batch([
            {"marketId": None, "eventId": 999, "id": 1, "content": "Event-wide update."},
            {"marketId": 45, "eventId": 999, "id": 2, "content": "Sibling-only update."},
        ])}
        with redirect_stdout(io.StringIO()) as output:
            compare.print_rules(meta["pairs"][0], poly, kalshi, event, series, notes)
        self.assertIn("Event-wide update.", output.getvalue())
        self.assertNotIn("Sibling-only update.", output.getvalue())

    def test_hand_review_has_two_unique_market_identifiers_per_pair(self):
        pairs = json.loads((capture.ROOT / "pairs.json").read_text(encoding="utf-8"))
        self.assertTrue(5 <= len(pairs) <= 10)
        for key in ("gamma_id", "kalshi_ticker"):
            self.assertEqual(len({pair[key] for pair in pairs}), len(pairs))
        for pair in pairs:
            for key in ("sources", "deadline", "exception", "hedge", "poly_yes", "kalshi_yes"):
                self.assertTrue(pair[key])
            self.assertIsNotNone(compare.stamp(pair["poly_reference"]).utcoffset())


if __name__ == "__main__":
    unittest.main()
