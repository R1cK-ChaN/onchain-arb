"""Offline checks using invented books. Run unittest discovery in this directory."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from fractions import Fraction
from pathlib import Path
from urllib.error import HTTPError
from unittest.mock import Mock, patch

import book_evidence
import collect_books
import fee_band
from band_stats import analyze, format_report, measure_side, percentiles


FIXTURE = Path(__file__).parent / "fixtures" / "handmade.jsonl"


def recording():
    with FIXTURE.open() as stream:
        header, *polls = (json.loads(line) for line in stream)
    return header, polls


def market(yes, rate="0.01", **fields):
    return {
        "active": True,
        "closed": False,
        "acceptingOrders": True,
        "enableOrderBook": True,
        "outcomes": '["Yes","No"]',
        "negRisk": True,
        "negRiskMarketID": "group",
        "version": "v1",
        "clobTokenIds": json.dumps([str(yes), str(yes + 1)]),
        "feesEnabled": rate != "0",
        "feeSchedule": {"rate": rate, "exponent": 1},
        **fields,
    }


def event(markets, **fields):
    return {
        "id": "1",
        "title": "Synthetic election",
        "active": True,
        "closed": False,
        "negRisk": True,
        "negRiskMarketID": "group",
        "negRiskAugmented": False,
        "markets": markets,
        **fields,
    }


class DiscoveryTest(unittest.TestCase):
    def test_malformed_enabled_fee_is_unknown(self):
        for schedule in (
            {"exponent": True, "rate": "0.01", "takerOnly": True},
            ["0.01"],
            {"exponent": 1, "rate": "-0.01"},
        ):
            with self.subTest(schedule=schedule):
                self.assertIsNone(collect_books.fee_rate(market(11, feeSchedule=schedule)))

    def test_unknown_mixed_and_off_target_fees_do_not_enter_a_class(self):
        for extra_market in (
            market(23, feeSchedule=None),
            market(23, "0.05"),
            market(23, feeSchedule={"rate": "0.01", "exponent": 2}),
        ):
            with self.subTest(market=extra_market):
                self.assertIsNone(collect_books.event_spec(event([market(21), extra_market]), 50))
        self.assertIsNone(collect_books.event_spec(event([market(21, "0.02"), market(23, "0.02")]), 50))

    def test_fee_free_and_both_yes_identifier_formats(self):
        legacy = market(11, "0", positionIds=["91", "92"])
        newer = market(93, "0", version="v2", positionIds=["13", "14"])
        spec = collect_books.event_spec(event([legacy, newer]), 50)
        self.assertEqual((spec["rate"], spec["tokens"], spec["discovery_ms"]), (0, ["11", "13"], 50))

    def test_yes_positions_must_be_distinct(self):
        for pair in (["011", "15"], ["013", "13"], ["13", None]):
            with self.subTest(pair=pair):
                markets = [market(11), market(13, clobTokenIds=pair)]
                self.assertIsNone(collect_books.event_spec(event(markets), 50))
        newer = market(13, version="v2", positionIds=["013", "14"])
        self.assertEqual(collect_books.event_spec(event([market(11), newer]), 50)["tokens"], ["11", "13"])

    def test_missing_or_unsupported_version_excludes_the_event(self):
        unknown = market(11, version="v3", positionIds=["21", "22"])
        missing = dict(unknown)
        del missing["version"]
        for row in (unknown, missing):
            with self.subTest(version=row.get("version")):
                self.assertIsNone(collect_books.event_spec(event([row, market(13)]), 50))

    def test_rate_finer_than_one_millionth_cannot_round_into_a_class(self):
        rate = "0.049999999999999999999999999999999999"
        self.assertIsNone(collect_books.event_spec(event([market(11, rate), market(13, rate)]), 50))
        with self.assertRaises(ValueError):
            collect_books.to_micro(rate)

    def test_a_foreign_market_or_reversed_outcomes_cannot_enter_a_sum(self):
        for fields in ({"negRiskMarketID": "other"}, {"outcomes": '["No","Yes"]'}):
            with self.subTest(fields=fields):
                markets = [market(11), market(13, **fields)]
                self.assertIsNone(collect_books.event_spec(event(markets), 50))

    def test_only_resolved_no_can_drop_out_of_a_complete_event(self):
        tradable = [market(91), market(93)]
        for gone, expected in (
            (market(95, closed=True, outcomePrices='["0","1"]'), True),
            (market(95, closed=True, outcomePrices='["1","0"]'), False),
            (market(95, acceptingOrders=False), False),
        ):
            with self.subTest(gone=gone):
                self.assertEqual(collect_books.is_complete(event([*tradable, gone])), expected)
        self.assertFalse(collect_books.is_complete(event(tradable, negRiskAugmented=True)))

    def test_two_events_near_batch_limit_keep_their_legs_together(self):
        events = [{"tokens": [str(i) for i in range(498)]}, {"tokens": ["498", "499", "500"]}]
        self.assertEqual(list(collect_books.event_batches(events)), [e["tokens"] for e in events])

    def test_volume_order_within_each_class_and_deduplication_between_pages(self):
        def candidate(number, rate):
            return event([market(10 * number, rate), market(10 * number + 2, rate)], id=str(number))

        a, b, c = [candidate(i, "0") for i in (1, 2, 3)]
        d, e, f = [candidate(i, "0.01") for i in (4, 5, 6)]
        g, h = [candidate(i, "0.05") for i in (7, 8)]
        pages = [
            {"discovery_ms": 1, "events": [a, b, c, d, g]},
            {"discovery_ms": 2, "events": [d, e, f, h]},
        ]
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(collect_books, "PAGE_SIZE", 5), \
                patch.object(collect_books, "listed_page", side_effect=pages), \
                patch.object(collect_books.time, "sleep"):
            picked = collect_books.discover(6, book_evidence.Evidence(directory))
        self.assertEqual([spec["id"] for spec in picked], ["1", "4", "7", "2", "5", "8"])

    def test_short_class_redistributes_its_slot_in_volume_order(self):
        rates = ["0", "0.01", "0.01", "0.01", "0.05", "0.05", "0.05"]
        candidates = [
            event([market(10 * i, rate), market(10 * i + 2, rate)], id=str(i))
            for i, rate in enumerate(rates, 1)
        ]
        with tempfile.TemporaryDirectory() as directory, patch.object(
            collect_books, "listed_page", return_value={"discovery_ms": 1, "events": candidates}
        ):
            picked = collect_books.discover(6, book_evidence.Evidence(directory))
        self.assertEqual([spec["id"] for spec in picked], ["1", "2", "5", "3", "6", "4"])


class BooksTest(unittest.TestCase):
    def test_top_skips_zero_size(self):
        empty = {"price": "0.30", "size": "0"}
        quoted = {"price": "0.60", "size": "100"}
        self.assertEqual(collect_books.top([empty, quoted], min), [600_000, 100_000_000])
        self.assertEqual(collect_books.top([quoted, dict(empty, price="0.90")], max), [600_000, 100_000_000])
        self.assertIsNone(collect_books.top([empty], max))
        with self.assertRaises(ValueError):
            collect_books.top([dict(empty, size="-1"), quoted], min)

    def test_unpinned_bids_are_not_priced(self):
        spec = collect_books.event_spec(event([market(11), market(13)]), 0)
        for book_hash in (" ", 123):
            with self.subTest(book_hash=book_hash):
                reply = [
                    {"asset_id": token, "hash": book_hash, "timestamp": "10",
                     "bids": [{"price": "0.60", "size": "100"}], "asks": []}
                    for token in spec["tokens"]
                ]
                evidence = Mock(last_read_ms=collect_books.now_ms())
                evidence.request_json.return_value = reply
                with patch.object(collect_books, "now_ms", return_value=evidence.last_read_ms):
                    poll = collect_books.read_poll([spec], 0, evidence, 1)
                fee_band.check_poll(poll, set(spec["tokens"]), -1, 0)
                result = analyze({"events": [spec], "interval_ms": 1000}, [poll])
                self.assertEqual(result.by_rate[10_000, "bid"].gaps, [])

    def test_best_bid_and_ask_keep_their_size_in_either_order(self):
        bids = [{"price": "0.45", "size": "2.5"}, {"price": "0.44", "size": "7"}]
        asks = [{"price": "0.46", "size": "8"}, {"price": "0.47", "size": "3.5"}]
        for bid_levels, ask_levels in ((bids, asks), (bids[::-1], asks[::-1])):
            with self.subTest(bids=bid_levels, asks=ask_levels):
                reply = [{"asset_id": "11", "hash": "x", "timestamp": "1",
                          "bids": bid_levels, "asks": ask_levels}]
                evidence = Mock(last_read_ms=collect_books.now_ms())
                evidence.request_json.return_value = reply
                poll = collect_books.read_poll([{"tokens": ["11"]}], 0, evidence, 1)
                book = poll["books"]["11"]
                self.assertEqual((book["bid"], book["ask"]),
                                 ([450_000, 2_500_000], [460_000, 8_000_000]))

    def test_response_order_and_missing_book_do_not_shift_outcomes(self):
        event = {"tokens": ["11", "12", "13"]}
        raw_books = [
            {"asset_id": "13", "hash": "x", "timestamp": "58000", "bids": [], "asks": []},
            {"asset_id": "11", "hash": "y", "timestamp": "59000",
             "bids": [{"price": "0.1", "size": "4"}, {"price": "0.2", "size": "1.25"}],
             "asks": [{"price": "0.6", "size": "4"}, {"price": "0.3", "size": "2.5"}]},
        ]
        evidence = Mock(last_read_ms=collect_books.now_ms())
        evidence.request_json.return_value = raw_books
        with patch.object(collect_books, "now_ms", return_value=evidence.last_read_ms):
            poll = collect_books.read_poll([event], 0, evidence, 1)
        self.assertEqual(set(poll["books"]), {"11", "13"})
        first = poll["books"]["11"]
        self.assertEqual((first["bid"], first["ask"]), ([200_000, 1_250_000], [300_000, 2_500_000]))
        self.assertEqual((first["hash"], first["timestamp_ms"]), ("y", 59_000))
        self.assertIsNone(poll["books"]["13"]["bid"])
        self.assertLessEqual(poll["started_ms"], first["read_ms"])
        self.assertLessEqual(first["read_ms"], poll["ended_ms"])

    def test_rate_limit_honors_retry_after(self):
        url = collect_books.BOOKS_URL
        limited = HTTPError(url, 429, "Too Many Requests", {"Retry-After": "7"}, None)
        response = io.BytesIO(b"[]")
        response.headers = {}
        response.status = 200
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(book_evidence, "open_request", side_effect=[limited, response]), \
                patch.object(collect_books.time, "sleep") as wait, redirect_stderr(io.StringIO()):
            self.assertEqual(book_evidence.Evidence(directory).request_json("test", url, [{"token_id": "11"}]), [])
        self.assertGreaterEqual(wait.call_args.args[0], 7)


class MeasurementsTest(unittest.TestCase):
    def setUp(self):
        self.header, self.polls = recording()
        self.result = analyze(self.header, self.polls)

    def test_one_set_fee_is_cut_per_leg_before_summing(self):
        group = self.result.by_rate[10_000, "bid"]
        # Both fees start with 0.00249..., so rounding each gives 0.00498.
        self.assertEqual(group.gaps, [5_200, 5_200, 4_990])
        self.assertEqual(group.fees, [4_980, 4_980, 4_990])
        self.assertEqual(group.ratios, [Fraction(260, 249), Fraction(260, 249), 1])
        self.assertEqual(percentiles(group.ratios), "1.000/1.044/1.044/1.044")
        self.assertEqual(group.depths, [2_500_000, 2_500_000])  # equality is inside

    def test_fee_free_crossings_have_depth_but_no_ratio(self):
        group = self.result.by_rate[0, "bid"]
        self.assertEqual(group.gaps, [20_000, 0, 0, 0])
        self.assertEqual(group.ratios, [])
        self.assertEqual(group.depths, [1_250_000])
        self.assertEqual(group.spans_ms, [0])

    def test_report_counts_both_edge_endpoints(self):
        poll = self.polls[0]
        poll["books"]["21"]["bid"][0] = 500_000
        # With these bids each two-leg set costs 4,990 micro-USDC in fees.
        for gap, expected in ((3_991, 0), (3_992, 1), (5_988, 1), (5_989, 0)):
            with self.subTest(gap=gap):
                poll["books"]["22"]["bid"][0] = 500_000 + gap
                result = analyze(self.header, [poll])
                self.assertEqual(result.by_rate[10_000, "bid"].ratios, [Fraction(gap, 4_990)])
                rows = (line.split() for line in format_report(result).splitlines())
                row = next(cells for cells in rows if cells[:2] == ["0.01", "bid"])
                self.assertEqual(int(row[6]), expected)

    def test_asks_use_one_minus_the_sum_and_require_every_offer(self):
        group = self.result.by_rate[50_000, "ask"]
        self.assertEqual(group.gaps, [50_000] * 3)
        self.assertEqual(group.fees, [32_450] * 3)
        self.assertEqual(group.depths, [600_000] * 3)
        self.assertEqual(len(self.result.by_rate[0, "ask"].gaps), 0)
        self.assertLess(self.result.by_rate[10_000, "ask"].ratios[0], 0)

    def test_empty_bid_is_unsold_but_a_missing_book_censors_the_event(self):
        group = self.result.by_rate[50_000, "bid"]
        self.assertEqual(group.gaps, [-410_000] * 4)
        self.assertEqual(group.fees, [20_790] * 4)
        self.assertEqual(len(self.result.by_rate[10_000, "bid"].gaps), 3)
        # A three-outcome event is still in that group with one empty bid.
        self.assertEqual(self.result.by_outcomes[3, "bid"].gaps, group.gaps)
        self.assertCountEqual(self.result.by_outcomes[2, "bid"].gaps,
                              [20_000, 0, 0, 0, 5_200, 5_200, 4_990])

    def test_durations_use_elapsed_time_and_distinguish_unchanged_books(self):
        low = self.result.by_rate[10_000, "bid"]
        self.assertEqual(low.spans_ms, [10_000])
        self.assertEqual(low.matched_pairs, 1)
        high = self.result.by_rate[50_000, "ask"]
        self.assertCountEqual(high.spans_ms, [10_000, 0])
        self.assertEqual(high.matched_pairs, 0)

    def test_cross_tab_groups_all_tradable_legs_and_keeps_zero_fees_separate(self):
        for count, bucket in ((4, 2), (5, 5), (9, 5), (10, 10), (19, 10), (20, 20)):
            with self.subTest(count=count):
                header, polls = recording()
                high = header["events"][2]
                books = polls[0]["books"]
                for i in range(count - len(high["tokens"])):
                    token = f"extra{i}"
                    high["tokens"].append(token)
                    books[token] = {**books["33"], "bid": None, "ask": None}
                table = analyze(header, polls[:1]).by_rate_size
                self.assertEqual(table[50_000, bucket, "bid"].fees, [20_790])
                self.assertEqual(table[0, 2, "bid"].fees, [0])
                self.assertEqual(table[0, 2, "bid"].ratios, [])

    def test_skipped_poll_and_long_gap_split_runs(self):
        for cause in ("skipped poll", "long gap"):
            with self.subTest(cause=cause):
                header, polls = recording()
                first, second = polls[:2]
                if cause == "skipped poll":
                    second["seq"] += 1
                else:
                    second["started_ms"] += 20_000
                    second["ended_ms"] += 20_000
                    for book in second["books"].values():
                        book["read_ms"] += 20_000
                result = analyze(header, [first, second])
                group = result.by_rate[10_000, "bid"]
                self.assertEqual(group.spans_ms, [0, 0])
                self.assertEqual(group.matched_pairs, 0)

    def test_a_positive_rate_can_still_round_to_zero(self):
        books = [{"bid": [999_999, 2_000_000]}, {"bid": [2, 1_000_000]}]
        state = measure_side(books, 10_000, "bid")
        self.assertEqual((state.gap, state.fee, state.depth, state.ratio),
                         (1, 0, 1_000_000, None))


class RecordingTest(unittest.TestCase):
    def replay_two_bids(self, tokens, book_hash):
        header, polls = recording()
        header["events"] = [dict(header["events"][0], tokens=tokens)]
        poll = polls[0]
        poll["books"] = {
            token: {"bid": [600_000, 100_000_000], "ask": None, "hash": book_hash,
                    "timestamp_ms": 10, "read_ms": poll["ended_ms"]}
            for token in tokens
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "two-bids.jsonl"
            path.write_text(json.dumps(header) + "\n" + json.dumps(poll) + "\n")
            return fee_band.replay(path).by_rate[0, "bid"].gaps

    def test_replay_rejects_aliased_yes_tokens(self):
        with self.assertRaisesRegex(ValueError, "line 1: .*distinct YES tokens"):
            self.replay_two_bids(["11", "011"], "h")
        self.assertEqual(self.replay_two_bids(["11", "013"], "h"), [200_000])

    def test_replay_rejects_blank_hash(self):
        with self.assertRaisesRegex(ValueError, "line 2: invalid book identity"):
            self.replay_two_bids(["11", "13"], " ")

    def test_capture_only_polls_on_full_intervals(self):
        header, _ = recording()
        for duration, expected in ((59, [0]), (60, [0, 60]), (61, [0, 60])):
            with self.subTest(duration=duration), tempfile.TemporaryDirectory() as directory:
                now = 0
                starts = []

                def sleep(seconds):
                    nonlocal now
                    now += seconds

                def read(events, seq, evidence, attempt):
                    starts.append(now)
                    return {"type": "poll", "seq": seq, "started_ms": now * 1000,
                            "ended_ms": now * 1000, "books": {}}

                with patch.object(collect_books, "read_poll", side_effect=read), \
                        patch.object(fee_band.time, "monotonic", side_effect=lambda: now), \
                        patch.object(fee_band.time, "sleep", side_effect=sleep), redirect_stderr(io.StringIO()):
                    run = {"duration": duration, "interval": 60, "attempt": 0, "polls": []}
                    fee_band.capture(Path(directory) / "test.jsonl", header["events"],
                                     book_evidence.Evidence(directory), run)
                self.assertEqual(starts, expected)

    def test_replay_from_cli_needs_no_endpoint(self):
        header, polls = recording()
        output = io.StringIO()
        with patch.object(book_evidence, "open_request", side_effect=AssertionError("network access")), \
                patch.object(sys, "argv", ["fee_band.py", "--replay", str(FIXTURE)]), \
                redirect_stdout(output):
            fee_band.main()
        self.assertIn(format_report(analyze(header, polls)), output.getvalue())

    def test_record_can_be_replayed_with_its_exact_book_observations(self):
        header, polls = recording()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "example.jsonl"
            argv = ["fee_band.py", "--record", path.name, "--duration", "0", "--interval", "10",
                    "--events", "3"]
            output = io.StringIO()
            with patch.object(fee_band, "DATA", path.parent), \
                    patch.object(collect_books, "discover", return_value=header["events"]), \
                    patch.object(collect_books, "read_poll", return_value=polls[0]) as read, \
                    patch.object(sys, "argv", argv), redirect_stdout(output), redirect_stderr(io.StringIO()):
                fee_band.main()
            read.assert_called_once()
            recorded_header, poll = map(json.loads, path.read_text().splitlines())
            self.assertEqual(recorded_header["events"], header["events"])
            self.assertEqual(poll, polls[0])
            self.assertEqual(output.getvalue().strip(), format_report(fee_band.replay(path)))
            self.assertEqual(output.getvalue().strip(), format_report(analyze(header, polls[:1])))

    def test_replay_rejects_out_of_window_book_with_line_number(self):
        header, polls = recording()
        poll = polls[0]
        poll["books"]["11"]["read_ms"] = poll["ended_ms"] + 1
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.jsonl"
            path.write_text(json.dumps(header) + "\n" + json.dumps(poll) + "\n")
            with self.assertRaisesRegex(ValueError, "line 2"):
                fee_band.replay(path)


if __name__ == "__main__":
    unittest.main()
