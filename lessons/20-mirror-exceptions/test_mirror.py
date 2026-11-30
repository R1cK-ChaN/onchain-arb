"""Offline evidence for lesson 20. All states in this file are hand-made."""

import io
import json
import sys
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import capture
import mirror
from evidence import classify, compare


def level(price, size):
    return {"price": price, "size": size}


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


def sample(at, pair):
    differs = pair["no"]["asks"][0]["size"] == "9"
    return dict(pair, start_ms=at, end_ms=at + 10, differences=[BAD_LEVEL] if differs else [])


def follow(at, batch, single=None):
    single = sample(at + 2, batch if single is None else single)
    single["windows"] = {"yes": [at + 2, at + 10], "no": [at + 3, at + 12]}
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
        ("c", c, [follow(500, c), follow(1250, c), follow(2500, c)]),
        ("d", d, [follow(500, d, d_single), follow(1000, d, d_single)]),
    ]
    pairs = {}
    for market, trigger, _ in cases:
        pairs[market] = {
            side: [trigger[side]["timestamp"], trigger[side]["hash"]] for side in ("yes", "no")
        }
        pairs[market].update(empty=False, differences=[BAD_LEVEL])
    yield {"type": "poll", "poll": 1, "start_ms": 0, "end_ms": 10, "pairs": pairs}
    for market, trigger, rounds in cases:
        yield {
            "type": "exception", "poll": 1, "condition": market,
            "trigger": sample(0, trigger), "rounds": rounds,
        }
    yield {"type": "end", "ended_utc": "2000-01-01T00:00:03+00:00", "elapsed_ms": 3000}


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


class EvidenceTest(unittest.TestCase):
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
        self.assertGreaterEqual(stable["last_seen_ms"], 2490)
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
        rounds = [follow(100, clear)] + [follow(at, again) for at in (500, 1500, 3000)]
        self.assertEqual(classify(trigger, rounds)["kind"], "unresolved")


class ReplayTest(unittest.TestCase):
    def test_record_and_replay_the_same_handmade_window_without_network(self):
        def fake_capture(duration, interval, emit):
            for row in handmade_recording():
                emit(row)

        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(mirror, "DATA", Path(folder)),
            patch("socket.getaddrinfo", side_effect=AssertionError("contacted DNS")),
        ):
            with (
                patch("capture.capture", side_effect=fake_capture),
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
    def test_429_honors_retry_after_and_times_only_the_successful_read(self):
        response = io.BytesIO(b"[]")
        response.headers = {}
        url = "https://example.invalid/books"
        limit = urllib.error.HTTPError(url, 429, "Slow down", {"Retry-After": "3"}, None)
        clock = iter([0, 1, 3001, 3009])
        with (
            patch("urllib.request.urlopen", side_effect=[limit, response]),
            patch("capture.time.sleep") as sleep,
        ):
            rows, meta = capture.fetch(url, [], lambda: next(clock))
        sleep.assert_called_once_with(3)
        self.assertEqual(rows, [])
        self.assertEqual(meta["retry_errors"], ["HTTP 429"])
        self.assertEqual((meta["start_ms"], meta["end_ms"]), (3001, 3009))


if __name__ == "__main__":
    unittest.main()
