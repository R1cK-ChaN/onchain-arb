"""Offline evidence for lesson 20. All states in this file are hand-made."""

import io
import json
import sys
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

import capture
import mirror
from evidence import classify, compare


def level(price, size):
    return {"price": price, "size": size}


def listing(condition, **fields):
    return {
        "conditionId": condition, "question": "Market?", "version": "v2",
        "enableOrderBook": True, "acceptingOrders": True,
        "positionIds": [f"{condition}-yes", f"{condition}-no"], **fields,
    }


def books(market, yes_ts, no_ts, shown="9"):
    # A YES bid for 10 at .4 implies a NO ask for 10 at .6.
    def book(side, ts, size, bids, asks):
        return {
            "asset_id": f"{market}-{side}",
            "timestamp": str(ts),
            "hash": f"{market}-{side}-{ts}-{size}",
            "bids": bids,
            "asks": asks,
        }

    return {
        "yes": book("yes", yes_ts, "10", [level(".4", "10")], [level(".7", "6")]),
        "no": book("no", no_ts, shown, [level(".3", "6")], [level(".6", shown)]),
    }


BAD_LEVEL = {"side": "asks", "price": 600_000, "implied": 10_000_000, "shown": 9_000_000,
             "best": True}


def clock_window(start_ms, end_ms):
    return {"start_ns": start_ms * 1_000_000, "end_ns": end_ms * 1_000_000}


def sample(at, pair):
    differs = pair["no"]["asks"][0]["size"] == "9"
    return dict(pair, **clock_window(at, at + 10), differences=[BAD_LEVEL] if differs else [])


def follow(at, batch, single=None):
    single = sample(at + 2, batch if single is None else single)
    single["responses"] = {"yes": clock_window(at + 2, at + 10),
                           "no": clock_window(at + 3, at + 12)}
    return {"batch": sample(at, batch), "single": single}


def handmade_recording():
    # One scan of four markets, followed by targeted reads. Times are synthetic.
    markets = ["a", "b", "c", "d"]
    yield {
        "type": "header",
        "markets": [
            {"condition": m, "question": f"Market {m}?", "yes": f"{m}-yes", "no": f"{m}-no"}
            for m in markets
        ],
        "started_utc": "2000-01-01T00:00:00+00:00", "duration_s": 3, "interval_s": 2,
    }
    start = 946_684_800_000
    a = books("a", start, start)
    a_clear = books("a", start + 500, start + 500, "10")
    b = books("b", start, start - 50)
    b_clear = books("b", start, start, "10")
    c = books("c", start, start)
    d = books("d", start, start)
    d_single = books("d", start, start, "10")
    cases = [
        ("a", a, [follow(500, a_clear), follow(1000, a_clear)]),
        ("b", b, [follow(500, b), follow(1000, b_clear)]),
        ("c", c, [follow(500, c), follow(1250, c), follow(2600, c)]),
        ("d", d, [follow(500, d, d_single), follow(1000, d, d_single)]),
    ]
    pairs = {}
    for market, trigger, _ in cases:
        pairs[market] = {
            side: [trigger[side]["timestamp"], trigger[side]["hash"]] for side in ("yes", "no")
        }
        pairs[market].update(empty=False, differences=[BAD_LEVEL])
    yield {"type": "poll", "poll": 1, **clock_window(0, 10), "pairs": pairs}
    for market, trigger, rounds in cases:
        yield {
            "type": "exception", "poll": 1, "condition": market,
            "trigger": sample(0, trigger), "rounds": rounds,
        }
    yield {"type": "end", "ended_utc": "2000-01-01T00:00:03+00:00", "elapsed_ns": 3_000_000_000}


class MirrorTest(unittest.TestCase):
    def test_missing_implied_best_and_deeper_size_change(self):
        pair = books("m", 100, 100, "10")
        pair["yes"]["bids"] += [level(".39", "3"), level(".41", "1.000001")]
        pair["no"]["asks"] += [level(".61", "2.999999")]
        self.assertEqual(compare(**pair), [
            {"side": "asks", "price": 590_000, "implied": 1_000_001, "shown": 0,
             "best": True},
            {"side": "asks", "price": 610_000, "implied": 3_000_000, "shown": 2_999_999,
             "best": False},
        ])

    def test_new_best_no_bid_when_yes_asks_are_empty(self):
        pair = books("m", 100, 100, "10")
        pair["yes"]["asks"] = []
        self.assertEqual(compare(**pair), [
            {"side": "bids", "price": 300_000, "implied": 0, "shown": 6_000_000,
             "best": True}
        ])


class Lesson7SubsetTest(unittest.TestCase):
    def screen(self, pair):
        market = {"condition": "m", "yes": "m-yes", "no": "m-no"}
        window = clock_window(0, 10)
        books_by_id = {book["asset_id"]: book for book in pair.values()}
        trigger = capture.pair_sample(market, books_by_id, window)
        rows = [
            {"type": "header", "markets": [market], "started_utc": "2000-01-01T00:00:00Z"},
            {"type": "poll", "poll": 1, "pairs": {"m": capture.poll_summary(trigger)}, **window},
        ]
        return rows, trigger

    def test_three_sided_book_with_paired_bids_or_asks_counts(self):
        for side in ("asks", "bids"):
            with self.subTest(removed_yes_side=side):
                pair = books("m", 100, 100, "10")
                pair["yes"][side] = []
                rows, _ = self.screen(pair)
                stats = mirror.summarize(rows)
                self.assertEqual(stats["counts"]["lesson7_pairs"], 1)
                self.assertEqual(stats["counts"]["lesson7_triggers"], 1)
                self.assertTrue(stats["events"][0]["lesson7"])

    def test_opposite_sides_or_unequal_timestamps_do_not_qualify(self):
        for same_time in (True, False):
            with self.subTest(same_time=same_time):
                pair = books("m", 100, 100 if same_time else 101, "10")
                pair["yes"]["asks"] = []
                if same_time:
                    pair["no"]["bids"] = []
                rows, _ = self.screen(pair)
                stats = mirror.summarize(rows)
                self.assertEqual(stats["counts"]["lesson7_pairs"], 0)

    def test_old_empty_side_summary_needs_raw_books_for_subset(self):
        pair = books("m", 100, 100, "10")
        pair["yes"]["asks"] = []
        rows, trigger = self.screen(pair)
        rows[1]["pairs"]["m"].pop("paired_quote", None)
        partial = mirror.summarize(rows)
        with redirect_stdout(io.StringIO()) as output:
            mirror.report(partial)
        self.assertIn("0..1 mismatches in 0..1", output.getvalue())
        rows.append({"type": "exception", "condition": "m", "poll": 1,
                     "trigger": trigger, "rounds": []})
        replayed = mirror.summarize(rows)
        self.assertEqual(replayed["counts"]["lesson7_pairs"], 1)
        self.assertEqual(replayed["counts"]["lesson7_triggers"], 1)
        self.assertTrue(replayed["events"][0]["lesson7"])
        with redirect_stdout(io.StringIO()) as output:
            mirror.report(replayed)
        self.assertIn("1 mismatches in 1 ", output.getvalue())


class EvidenceTest(unittest.TestCase):
    def test_elapsed_bounds_round_outward_after_subtracting(self):
        pair = books("m", 100, 100)
        trigger = sample(0, pair)
        first = follow(0, pair)
        last = follow(2010, pair)
        clear = follow(2100, books("m", 101, 101, "10"))
        # Independently flooring 10,999,999 and 2,010,000,001 ns gives
        # 2,000 ms, although the observed span is only 1,999.000002 ms.
        timing = [
            (trigger, 0, 2), (first["batch"], 3, 10_999_999),
            (first["single"], 3, 10_999_999),
            (last["batch"], 2_010_000_001, 2_012_000_000),
            (last["single"], 2_010_000_001, 2_013_000_000),
            (clear["batch"], 2_100_000_000, 2_110_000_000),
            (clear["single"], 2_100_000_000, 2_112_000_001),
        ]
        for record, start, end in timing:
            record.update(start_ns=start, end_ns=end)
            record.pop("responses", None)
        for old_recording in (False, True):
            with self.subTest(old_recording=old_recording):
                if old_recording:
                    for record, _, _ in timing:
                        record["start_ms"] = record.pop("start_ns") // 1_000_000
                        record["end_ms"] = record.pop("end_ns") // 1_000_000
                result = classify(trigger, [first, last, clear])
                self.assertEqual(result["stable_span_ms"], 1999)
                self.assertEqual(result["kind"], "unresolved")
                self.assertEqual(result["last_seen_ms"], 2009)
                self.assertEqual(result["first_clear_ms"], 2113)

    def test_one_matching_followup_after_two_seconds_is_not_stable(self):
        pair = books("m", 100, 100)
        clear = books("m", 101, 101, "10")
        rounds = [follow(2100, pair)] + [follow(2500 + 400 * i, clear) for i in range(6)]
        result = classify(sample(0, pair), rounds)
        self.assertEqual((result["kind"], result["stable_span_ms"]), ("unresolved", 0))

    def test_same_timestamp_endpoint_conflict_across_followup_rounds(self):
        trigger = sample(0, books("m", 90, 90))
        rounds = [
            follow(400, books("m", 100, 100), books("m", 101, 101, "10")),
            follow(800, books("m", 102, 102), books("m", 100, 100, "10")),
        ]
        for index in range(5):
            rounds.append(follow(1200 + 400 * index, books("m", 103 + index, 103 + index)))
        result = classify(trigger, rounds)
        self.assertEqual(result["kind"], "endpoints")
        self.assertEqual(result["endpoint"], {
            "outcome": "no", "side": "asks", "price": 600_000,
            "first_timestamp": 100, "other_timestamp": 100, "method": "same timestamp",
        })

    def test_same_timestamp_conflict_with_trigger_after_clear_round(self):
        trigger = sample(0, books("m", 100, 100))
        clear = books("m", 101, 101, "10")
        rounds = [follow(400, clear), follow(800, clear, books("m", 100, 100, "10"))]
        result = classify(trigger, rounds)
        self.assertEqual(result["kind"], "endpoints")
        self.assertEqual(result["endpoint"]["method"], "same timestamp")

    def test_unrelated_later_mismatch_preserves_observed_catch_up(self):
        trigger = sample(0, books("m", 100, 95))
        clear = books("m", 100, 100, "10")
        rounds = [follow(400, clear)]
        for index in range(6):
            later = books("m", 101 + index, 101 + index, "10")
            later["no"]["asks"].append(level(".7", "5"))
            rounds.append(follow(800 + 400 * index, later))
        result = classify(trigger, rounds)
        self.assertEqual((result["kind"], result["lagging"]), ("lag", "no"))
        self.assertTrue(result["reappeared"])
        self.assertIsNone(result["first_clear_ms"])

    def test_four_outcomes_and_clear_time_in_the_recording(self):
        events = [r for r in handmade_recording() if r["type"] == "exception"]
        gone, lag, stable, endpoints = [
            classify(e["trigger"], e["rounds"]) for e in events
        ]
        self.assertEqual([x["kind"] for x in (gone, lag, stable, endpoints)],
                         ["gone", "lag", "stable", "endpoints"])
        self.assertEqual(gone["first_clear_ms"], 512)
        self.assertEqual(lag["lagging"], "no")
        self.assertEqual(lag["first_clear_ms"], 1012)
        self.assertGreaterEqual(stable["last_seen_ms"], 2590)
        self.assertEqual(stable["stable_span_ms"], 2088)
        self.assertIsNone(stable["first_clear_ms"])
        self.assertIsNone(endpoints["first_clear_ms"])
        self.assertTrue(all(x["best"] for x in (gone, lag, stable, endpoints)))

    def test_failed_followup_cannot_establish_recovery(self):
        trigger = sample(0, books("m", 100, 100))
        clear = books("m", 200, 200, "10")
        r = follow(500, clear)
        r["single"]["no"] = None
        result = classify(trigger, [r])
        self.assertEqual(result["kind"], "unresolved")
        self.assertIsNone(result["first_clear_ms"])

    def test_different_times_alone_do_not_establish_endpoint_disagreement(self):
        pair = books("m", 100, 100)
        updated = books("m", 101, 101, "10")
        later = follow(500, pair, updated)
        self.assertEqual(classify(sample(0, pair), [later])["kind"], "unresolved")

    def test_unchanged_batch_brackets_a_different_single_read(self):
        pair = books("m", 100, 100)
        updated = books("m", 101, 101, "10")
        rounds = [follow(at, pair, updated) for at in (500, 1000, 1500)]
        result = classify(sample(0, pair), rounds)
        self.assertEqual(result["kind"], "endpoints")
        self.assertEqual(result["endpoint"]["method"], "bracket")

    def test_short_unchanged_sequence_does_not_establish_seconds(self):
        pair = books("m", 100, 100)
        rounds = [follow(500, pair), follow(1700, pair)]
        self.assertEqual(classify(sample(0, pair), rounds)["kind"], "unresolved")

    def test_hashes_can_settle_into_a_stable_mismatch_after_detection(self):
        trigger = sample(0, books("m", 100, 100))
        changed = books("m", 101, 101)
        rounds = [follow(at, changed) for at in (500, 1500, 2600)]
        self.assertEqual(classify(trigger, rounds)["kind"], "stable")

    def test_two_newer_states_cannot_identify_which_side_caught_up(self):
        trigger = sample(0, books("m", 100, 95))
        changed = books("m", 104, 104, "10")
        self.assertEqual(classify(trigger, [follow(500, changed)])["kind"], "gone")

    def test_a_follower_that_passes_the_leader_then_rewinds_is_not_lag(self):
        trigger = sample(0, books("m", 100, 95))
        ahead = books("m", 100, 105)
        clear = books("m", 100, 100, "10")
        result = classify(trigger, [follow(500, ahead), follow(1000, clear)])
        self.assertEqual(result["kind"], "unresolved")

    def test_an_exception_that_returns_cannot_be_counted_as_cleared(self):
        pair = books("m", 100, 100)
        clear = books("m", 110, 110, "10")
        again = books("m", 120, 120)
        result = classify(sample(0, pair), [follow(500, clear), follow(1000, again)])
        self.assertEqual(result["kind"], "unresolved")
        self.assertIsNone(result["first_clear_ms"])

    def test_later_unrelated_level_cannot_explain_the_trigger(self):
        trigger = sample(0, books("m", 100, 100))

        def at_other_level(no_size):
            pair = books("m", 110, 110, "10")
            pair["no"]["asks"].append(level(".7", no_size))
            pair["no"]["hash"] += f"-at-.7-{no_size}"
            return pair

        batch = at_other_level("5")
        for label, single_size in [("stable", "5"), ("endpoint conflict", "6")]:
            with self.subTest(label):
                single = at_other_level(single_size)
                rounds = [follow(at, batch, single) for at in (100, 1200, 2400)]
                for row in rounds:
                    for path, size in [("batch", 5), ("single", int(single_size))]:
                        row[path]["differences"] = [
                            {"side": "asks", "price": 700_000, "implied": 0,
                             "shown": size * 1_000_000, "best": False}
                        ]
                self.assertEqual(classify(trigger, rounds)["kind"], "unresolved")

    def test_stable_recurrence_after_a_clear_is_a_later_mismatch(self):
        trigger = sample(0, books("m", 100, 100))
        clear = books("m", 105, 105, "10")
        again = books("m", 110, 110)
        recurrence = [follow(at, again) for at in (500, 1500, 3000)]
        self.assertEqual(classify(trigger, recurrence)["stable_span_ms"], 2488)
        missing = follow(100, again)
        missing["single"]["no"] = None
        for label, stop in (("clear", follow(100, clear)), ("missing book", missing)):
            with self.subTest(label):
                result = classify(trigger, [stop, *recurrence])
                self.assertEqual((result["kind"], result["stable_span_ms"]), ("unresolved", 0))


class ReplayTest(unittest.TestCase):
    def test_trigger_asset_ids_must_match_the_market_roster(self):
        for side in ("yes", "no"):
            with self.subTest(side=side):
                rows = list(handmade_recording())
                rows[0]["markets"][0][side] = f"other-{side}"
                with self.assertRaisesRegex(ValueError, "asset_id"):
                    mirror.summarize(rows)

    def test_record_and_replay_the_same_handmade_window_without_network(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(mirror, "DATA", Path(folder)),
            patch("socket.getaddrinfo", side_effect=AssertionError("contacted DNS")),
        ):
            with (
                patch("mirror.capture", return_value=handmade_recording()),
                patch.object(sys, "argv", ["mirror.py", "--record", "handmade.jsonl"]),
                redirect_stderr(io.StringIO()),
                redirect_stdout(io.StringIO()) as recorded,
            ):
                mirror.main()
            path = Path(folder, "handmade.jsonl")
            with path.open(encoding="utf-8") as stream:
                stats = mirror.summarize(map(json.loads, stream))
            self.assertEqual(stats["kinds"], {
                "gone": 1, "lag": 1, "stable": 1, "endpoints": 1, "unresolved": 0,
            })
            with (
                patch.object(sys, "argv", ["mirror.py", "--replay", str(path)]),
                redirect_stdout(io.StringIO()) as replayed,
            ):
                mirror.main()
            self.assertTrue(recorded.getvalue().strip())
            self.assertEqual(replayed.getvalue(), recorded.getvalue())

    def test_unfinished_recording_keeps_triggers_that_have_no_followup(self):
        rows = list(handmade_recording())[:2]
        stats = mirror.summarize(rows)
        self.assertIsNone(stats["end"])
        self.assertEqual(stats["kinds"]["unresolved"], 4)


class CaptureTest(unittest.TestCase):
    def setUp(self):
        self.archive = Mock(offline=False)

    def test_one_position_cannot_supply_both_books(self):
        rows = [listing("C1", positionIds=[23, "23"]), listing("C1", positionIds=[23, 24])]
        book = {"asset_id": "23", "timestamp": "10", "hash": "state-23",
                "bids": [level("0.20", "100")], "asks": [level("0.30", "100")]}
        with patch.object(self.archive, "fetch", return_value=(rows, {})):
            market, = capture.pick_markets(1, self.archive)
        sample = capture.pair_sample(market, {"23": book}, {})
        self.assertIsNone(sample["differences"])
        self.assertEqual((market["yes"], market["no"]), ("23", "24"))

    def test_repeated_condition_counts_once(self):
        rows = [listing("C1"), listing("C1", question="Duplicate?"), listing("C2")]
        with patch.object(self.archive, "fetch", return_value=(rows, {})):
            markets = capture.pick_markets(2, self.archive)
        self.assertEqual([m["condition"] for m in markets], ["C1", "C2"])
        self.assertEqual(markets[0]["question"], "Market?")

    def test_page_after_ineligible_rows(self):
        first = [listing("C1", acceptingOrders=False) for _ in range(3)]
        pages = [(first, {}), ([listing("C2")], {})]
        with patch.object(self.archive, "fetch", side_effect=pages) as fetch:
            market, = capture.pick_markets(1, self.archive)
        self.assertEqual(market["condition"], "C2")
        queries = [parse_qs(urlsplit(call.args[0]).query) for call in fetch.call_args_list]
        self.assertEqual([query["offset"] for query in queries], [["0"], ["3"]])
        self.assertEqual(queries[1], {**queries[0], "offset": ["3"]})

    def test_malformed_v1_ids_do_not_hide_a_valid_row(self):
        rows = [listing("C1", version="v1", clobTokenIds="broken"), listing("C1")]
        with patch.object(self.archive, "fetch", return_value=(rows, {})):
            market, = capture.pick_markets(1, self.archive)
        self.assertEqual((market["yes"], market["no"]), ("C1-yes", "C1-no"))

    def test_short_last_page_reports_unique_market_count(self):
        with patch.object(self.archive, "fetch", side_effect=[([listing("C1")] * 2, {})]):
            with self.assertRaisesRegex(RuntimeError, "Only 1 of 2"):
                capture.pick_markets(2, self.archive)

    def test_unidentified_books_cannot_trigger_followup(self):
        market = {"yes": "m-yes", "no": "m-no"}
        pair = books("m", 10, 10)
        for state_hash in (" ", 123):
            rows = [dict(book, hash=state_hash) for book in pair.values()]
            for batch in (True, False):
                reply = rows if batch else rows[0]
                with self.subTest(state_hash=state_hash, batch=batch):
                    tokens = ["m-yes", "m-no"] if batch else ["m-yes"]
                    with patch.object(self.archive, "fetch", return_value=(reply, {})):
                        result, meta = capture.read_books(tokens, batch, lambda: 0, self.archive, "scan")
                    self.assertEqual(result, {})
                    self.assertIn("error", meta)
                    self.assertIsNone(capture.pair_sample(market, result, meta)["differences"])

        with patch.object(self.archive, "fetch", return_value=(list(pair.values()), {})):
            result, meta = capture.read_books(
                ["m-yes", "m-no"], True, lambda: 0, self.archive, "scan",
            )
        self.assertEqual(capture.pair_sample(market, result, meta)["differences"], [BAD_LEVEL])

    def test_market_selection_uses_only_the_supported_versions_and_ids(self):
        common = {
            "enableOrderBook": True, "acceptingOrders": True, "question": "Market?",
            "conditionId": "invalid", "clobTokenIds": '["11","12"]', "positionIds": ["22", "23"],
        }
        valid = [dict(common, version=v, conditionId=v) for v in ("v1", "v2")]
        for invalid in (
            dict(common, version="v3"),
            common,
            dict(common, version="v2", positionIds=[None, "23"]),
            dict(common, version="v2", positionIds=[" ", "23"]),
            dict(common, version="v2", positionIds=[True, "23"]),
            dict(common, version="v1", clobTokenIds='["11",null]'),
        ):
            with self.subTest(invalid=invalid), patch.object(
                self.archive, "fetch", return_value=([invalid, *valid], {})
            ):
                markets = capture.pick_markets(2, self.archive)
                self.assertEqual([(m["condition"], m["yes"], m["no"]) for m in markets],
                                 [("v1", "11", "12"), ("v2", "22", "23")])

    def test_duration_runs_from_the_first_scan_start(self):
        clock_ns = 0

        def advance(seconds):
            nonlocal clock_ns
            clock_ns += round(seconds * 1_000_000_000)

        def read(tokens, batch, now_ns, archive, key):
            start = now_ns()
            advance(0.010)
            return {}, {"start_ns": start, "end_ns": now_ns()}

        with (
            patch.object(capture, "pick_markets", return_value=[{
                "condition": "m", "yes": "m-yes", "no": "m-no",
            }]),
            patch.object(capture, "read_books", side_effect=read),
            patch("capture.time.monotonic_ns", side_effect=lambda: clock_ns),
            patch("capture.time.monotonic", side_effect=lambda: clock_ns / 1_000_000_000),
            patch("capture.time.sleep", side_effect=advance),
        ):
            rows = list(capture.capture(300, 4, self.archive))
        starts = [row["start_ns"] for row in rows if row["type"] == "poll"]
        self.assertEqual((len(starts), starts[0], starts[-1]), (76, 0, 300_000_000_000))
        self.assertEqual(rows[-1]["elapsed_ns"], 300_010_000_000)

    def test_429_honors_retry_after_and_times_only_the_successful_read(self):
        response = io.BytesIO(b"[]")
        response.headers = {}
        response.status = 200
        url = "https://clob.polymarket.com/books"
        limit = urllib.error.HTTPError(url, 429, "Slow down", {"Retry-After": "3"}, None)
        clock = iter([0, 1, 3001, 3009])
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("http_archive.open_request", side_effect=[limit, response]),
            patch("capture.time.sleep") as sleep,
        ):
            rows, meta = mirror.Archive(folder).fetch(url, [], lambda: next(clock), key="scan")
        sleep.assert_called_once_with(3)
        self.assertEqual(rows, [])
        self.assertEqual(meta["retry_errors"], ["HTTP 429"])
        self.assertEqual((meta["start_ns"], meta["end_ns"]), (3001, 3009))


if __name__ == "__main__":
    unittest.main()
