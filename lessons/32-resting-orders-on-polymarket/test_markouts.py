"""Offline checks of the hypothetical fills and their matched-horizon means."""

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import unittest
from unittest.mock import patch

from markouts import DAY_MS, END_BANDS, SPREAD_BANDS, analyze, format_report, groups_for
from resting_orders import main, rows


FIXTURE = Path(__file__).parent / "fixtures" / "handmade.jsonl"


def sample():
    return list(rows(FIXTURE))


class MarkoutsTest(unittest.TestCase):
    def test_bid_ask_and_right_censored_fill(self):
        result = analyze(sample(), (5, 10, 15))
        self.assertEqual(result.groups["all"].orders, 20)
        bid, ask, late = result.fills
        self.assertEqual((bid.market, bid.side, bid.limit, bid.trade_price),
                         ("A", "bid", 490000, 480000))
        self.assertEqual((ask.market, ask.side, ask.limit, ask.trade_price),
                         ("B", "ask", 310000, 320000))
        self.assertEqual(late.marks, {})
        # Doubled millionths preserve the exact half-spread.
        self.assertEqual((bid.spread2, bid.marks[5].drift2, bid.marks[5].net2),
                         (20000, -80000, -60000))
        self.assertEqual((ask.spread2, ask.marks[10].drift2, ask.marks[10].net2),
                         (10000, -40000, -30000))
        self.assertEqual([f.marks[15].net2 for f in (bid, ask)], [40000, 20000])

    def test_ties_delays_small_trades_and_one_fill_per_side(self):
        data = sample()
        books = [r for r in data if r["type"] == "poll"]
        placed, expires = books[0]["read_ms"], books[1]["start_ms"]
        sell = next(r for r in data if r.get("price") == 480000)
        variants = [
            dict(timestamp_ms=placed), dict(read_ms=expires), dict(timestamp_ms=expires),
            dict(side="BUY"), dict(price=490000), dict(size=4999999),
        ]
        for change in variants:
            with self.subTest(change=change):
                trial = [dict(r, **change) if r is sell else r for r in data]
                self.assertEqual([(f.market, f.side) for f in analyze(trial).fills],
                                 [("B", "ask"), ("A", "bid")])
        data[-1:-1] = [sell.copy(), dict(sell, side="BUY", price=520000)]
        result = analyze(data)
        self.assertEqual([(f.market, f.side) for f in result.fills],
                         [("A", "bid"), ("A", "ask"), ("B", "ask"), ("A", "bid")])

    def test_mark_requires_a_valid_timely_read_and_never_skips_a_missing_book(self):
        for change in ("missing", "blank hash", "crossed", "future timestamp", "gap"):
            with self.subTest(change=change):
                data = sample()
                polls = [r for r in data if r["type"] == "poll"]
                candidate = polls[2]  # first request at or after the five-second target
                if change == "missing":
                    del candidate["books"]["A"]
                elif change == "blank hash":
                    candidate["books"]["A"]["hash"] = " "
                elif change == "crossed":
                    candidate["books"]["A"]["bid"] = 475000
                elif change == "future timestamp":
                    candidate["books"]["A"]["book_ms"] = candidate["read_ms"] + 1
                else:
                    # Missing whole polls leave the next quote too far beyond the target.
                    data = [r for r in data if r is not polls[2] and r is not polls[3]]
                self.assertNotIn(5, analyze(data, (5,)).fills[0].marks)

    def test_books_without_a_nonblank_hash_cannot_fill_orders(self):
        for invalid_hash in (" ", 1):
            with self.subTest(invalid_hash=invalid_hash):
                data = sample()
                for poll in (row for row in data if row["type"] == "poll"):
                    for book in poll["books"].values():
                        book["hash"] = invalid_hash
                group = analyze(data, (5,)).groups["all"]
                self.assertEqual((len(group.fills), group.orders), (0, 0))

    def test_superseded_book_cannot_price_a_mark_or_open_an_order(self):
        data = sample()
        polls = [r for r in data if r["type"] == "poll"]
        # A goes a0 -> a1 -> a0 -> a0. Both old copies predate a1.
        for poll in polls[2:4]:
            poll["books"]["A"] = polls[0]["books"]["A"].copy()
        result = analyze(data, (5, 10, 15))
        bid, ask, _ = result.fills
        self.assertEqual(set(bid.marks), {15})
        self.assertEqual(set(ask.marks), {5, 10, 15})
        self.assertEqual(result.groups["all"].orders, 16)

        # If the book was unchanged since the last poll, it still gives a mark.
        polls[2]["books"]["A"] = polls[1]["books"]["A"].copy()
        self.assertEqual(analyze(data, (5,)).fills[0].marks[5].net2, -40000)

    def test_minimum_order_size_is_pinned_at_placement(self):
        data = sample()
        del data[0]["markets"][0]["min_size"]
        for poll in (r for r in data if r["type"] == "poll"):
            poll["books"]["A"]["min_size"] = 5_000_000
        data[1]["books"]["A"]["min_size"] = 6_000_000
        self.assertEqual([(f.market, f.side) for f in analyze(data).fills],
                         [("B", "ask"), ("A", "bid")])

    def test_quote_expires_even_when_next_poll_is_delayed(self):
        data = sample()
        first, second, *_ = [r for r in data if r["type"] == "poll"]
        data.remove(second)
        late_print = dict(next(r for r in data if r.get("price") == 480000),
                          side="BUY", price=600000, timestamp_ms=first["read_ms"] + 5001,
                          read_ms=first["read_ms"] + 5020)
        data.insert(-1, late_print)
        self.assertFalse(any(f.market == "A" and f.side == "ask" for f in analyze(data).fills))

    def test_final_mark_at_stream_end_and_missing_coverage(self):
        data = sample()
        final_poll = data[-2]
        data[-1]["end_ms"] = final_poll["read_ms"]
        late = analyze(data, (3,)).fills[-1]
        self.assertEqual(late.marks[3].read_ms, final_poll["read_ms"])
        with self.assertRaisesRegex(ValueError, "end"):
            analyze(data[:-1])
        data[0]["markets"][0]["end_ms"] = final_poll["read_ms"]
        self.assertEqual(analyze(data, (3,)).fills[-1].marks, {})

    def test_odd_price_steps_and_exact_bucket_edges(self):
        data = sample()
        data[1]["books"]["A"]["ask"] += 1
        fill = analyze(data, (5,)).fills[0]
        self.assertEqual(fill.spread2, 20001)
        self.assertEqual(fill.spread2 + fill.marks[5].drift2, -60000)
        self.assertEqual(groups_for(1000, DAY_MS), ("all", SPREAD_BANDS[0], END_BANDS[0]))
        self.assertEqual(groups_for(10000, DAY_MS * 30), ("all", SPREAD_BANDS[1], END_BANDS[1]))
        self.assertEqual(groups_for(10001, DAY_MS * 30 + 1),
                         ("all", SPREAD_BANDS[2], END_BANDS[2]))

    def test_replay_groups_orders_and_fills_by_full_width(self):
        # A quotes a 2-cent spread and B quotes 1 cent in all five order intervals.
        groups = analyze(sample()).groups
        counts = [(groups[band].orders, len(groups[band].fills)) for band in SPREAD_BANDS]
        self.assertEqual(counts, [(0, 0), (10, 1), (10, 2)])

    def test_file_trade_count_includes_shutdown_messages(self):
        data = sample()
        end = data[-1]["end_ms"]
        sale = next(row for row in data if row.get("price") == 480000)
        data.insert(-1, dict(sale, timestamp_ms=end + 1, read_ms=end + 2))
        result = analyze(data)
        self.assertIn("6 YES trade messages in the file", format_report(result))
        self.assertEqual(len(result.fills), 3)

    def test_cli_replay_needs_no_network_and_uses_matched_denominators(self):
        out = StringIO()
        with patch("socket.socket.connect", side_effect=AssertionError("network access")), redirect_stdout(out):
            main(["--replay", str(FIXTURE), "--horizons", "5", "10", "15", "--fills"])
        self.assertIn("all | 20 | 3 | 0.83333 | 5 | 2 | 1 | 0.75000 | -2.00000 | -1.25000",
                      out.getvalue())
        self.assertIn("handmade-0-1200", out.getvalue())


if __name__ == "__main__":
    unittest.main()
