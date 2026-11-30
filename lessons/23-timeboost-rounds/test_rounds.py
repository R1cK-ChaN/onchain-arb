"""Offline checks for the Arbitrum auction reader using hand-made logs."""

import io
import unittest
import urllib.error
from contextlib import redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import rounds


SETTINGS = rounds.Settings(offset=51, duration=60, reserve=7, min_reserve=5, last_resolved=120)
SLOTS = range(120, 123)
BIDDER = "0x" + "aa" * 20
OTHER = "0x" + "bb" * 20
AGENT = "0x" + "cc" * 20
ZERO = "0x" + "00" * 20


def log(topic, indexed, data, index, block=900, tx=1000):
    def encode(value):
        return f"{int(value, 16) if isinstance(value, str) else value:064x}"

    return {
        "address": rounds.AUCTION, "blockNumber": hex(block), "logIndex": hex(index),
        "transactionHash": "0x" + encode(tx),
        "topics": [topic] + ["0x" + encode(value) for value in indexed],
        "data": "0x" + "".join(encode(value) for value in data),
    }


def award(round_id=120, bidder=BIDDER, controller=OTHER, bid=2**200, paid=2**100 + 1):
    start = 51 + round_id * 60
    return [
        log(rounds.CONTROLLER, [ZERO, controller, ZERO], [round_id, start, start + 59], 3),
        log(rounds.RESOLVED, [1, bidder, controller], [round_id, bid, paid, start, start + 59], 4),
    ]


class AuctionTest(unittest.TestCase):
    def test_coverage_includes_previous_round_and_all_of_last_round(self):
        self.assertEqual(rounds.slot_range(7200, 7380, 7189, 7431, SETTINGS), SLOTS)
        for left, right in [(7191, 7431), (7189, 7430)]:
            with self.assertRaisesRegex(ValueError, "coverage"):
                rounds.slot_range(7200, 7380, left, right, SETTINGS)

    def test_controller_at_award_then_transfers_in_chain_order(self):
        rows = award()
        rows.append(log(rounds.CONTROLLER, [OTHER, BIDDER, AGENT], [120, 7260, 7310], 0, 901))
        rows.append(log(rounds.CONTROLLER, [BIDDER, AGENT, BIDDER], [120, 7270, 7310], 1, 901))
        wins = rounds.read_wins(reversed(rows), SLOTS, SETTINGS)
        self.assertEqual(list(wins), [120])
        self.assertEqual(wins[120].bidder, BIDDER)
        self.assertEqual(wins[120].controllers, [OTHER, BIDDER, AGENT])
        self.assertEqual(wins[120].paid, 2**100 + 1)

    def test_single_bid_self_nomination_and_missing_slots(self):
        rows = award(controller=BIDDER, bid=80, paid=7)
        rows[1]["topics"][1] = "0x" + "0" * 64
        wins = rounds.read_wins(rows, SLOTS, SETTINGS)
        self.assertEqual(wins[120].controllers, [BIDDER])
        self.assertFalse(wins[120].multi)
        self.assertEqual(rounds.price_stats(wins.values()), (1, 7, 7, 7, 7))
        self.assertEqual(rounds.read_wins([], SLOTS, SETTINGS), {})
        self.assertEqual(rounds.price_stats([]), (0, 0, None, None, None))

    def test_neighboring_rounds_are_excluded_even_if_the_events_were_scanned(self):
        rows = award(119) + award(123)
        self.assertEqual(rounds.read_wins(rows, SLOTS, SETTINGS), {})

    def test_resolution_requires_matching_initial_controller_in_same_transaction(self):
        rows = award()
        for first in [[], [award(controller=AGENT)[0]], [dict(rows[0], transactionHash="0xdead")]]:
            with self.assertRaisesRegex(ValueError, "initial"):
                rounds.read_wins(first + rows[1:], SLOTS, SETTINGS)

    def test_duplicate_round_or_unmatched_assignment_fails(self):
        rows = award()
        for bad in [rows + [dict(rows[1], logIndex="0x7")], rows[:1]]:
            with self.assertRaises(ValueError):
                rounds.read_wins(bad, SLOTS, SETTINGS)

    def test_broken_transfer_chain_fails(self):
        rows = award() + [log(rounds.CONTROLLER, [AGENT, BIDDER, AGENT], [120, 7260, 7310], 5)]
        with self.assertRaisesRegex(ValueError, "controller"):
            rounds.read_wins(rows, SLOTS, SETTINGS)

    def test_removed_log_and_changed_schedule_fail(self):
        for bad in [dict(award()[0], removed=True), log(rounds.TIMING, [], [0] * 5, 0)]:
            with self.assertRaises(ValueError):
                rounds.read_wins([bad], SLOTS, SETTINGS)

    def test_abi_widths_and_round_timestamps_are_checked(self):
        rows = award()
        for data in [rows[1]["data"][:-2], rows[1]["data"][:-64] + f"{7311:064x}"]:
            with self.assertRaises(ValueError):
                rounds.read_wins([rows[0], dict(rows[1], data=data)], SLOTS, SETTINGS)

    def test_large_integer_payment_keeps_every_wei(self):
        with_one = 10**20 + 1
        wins = rounds.read_wins(award(paid=with_one), SLOTS, SETTINGS)
        self.assertEqual(rounds.price_stats(wins.values())[1], with_one)
        self.assertEqual(rounds.weth(with_one), "100.000000000000000001")

    def test_won_rounds_and_clock_slots_have_different_denominators(self):
        rows = award(paid=14)
        for row in award(122, bidder=AGENT, controller=AGENT, paid=17):
            rows.append(dict(row, blockNumber="0x400"))
        wins = rounds.read_wins(rows, SLOTS, SETTINGS)
        self.assertEqual(rounds.price_stats(wins.values()), (2, 31, 15, 14, 17))
        self.assertEqual(rounds.share(1, len(wins)), "50.00%")
        self.assertEqual(rounds.share(1, len(SLOTS)), "33.33%")
        self.assertEqual(rounds.share(0, 0), "n/a")


class CacheTest(unittest.TestCase):
    def test_offline_hit_and_miss_make_no_rpc_calls(self):
        with TemporaryDirectory() as directory, patch("rounds.rpc") as request:
            cache = rounds.Cache(True, Path(directory))
            (Path(directory) / "header-90.json").write_text('{"number":"0x5a"}')
            self.assertEqual(cache.header(90)["number"], "0x5a")
            with self.assertRaisesRegex(ValueError, "missing cached"):
                cache.header(91)
            request.assert_not_called()

    def test_http_429_honors_retry_after_then_returns_the_read(self):
        error = urllib.error.HTTPError(rounds.RPC_URL, 429, "busy", {"Retry-After": "7"}, None)
        reply = io.BytesIO(b'{"jsonrpc":"2.0","id":1,"result":"0xa4b1"}')
        with patch("rounds.urllib.request.urlopen", side_effect=[error, reply]), \
             patch("rounds.time.sleep") as sleep, redirect_stderr(io.StringIO()):
            self.assertEqual(rounds.rpc("eth_chainId", []), "0xa4b1")
            sleep.assert_called_once_with(7)

    def test_failed_batch_leaves_a_cache_miss(self):
        with TemporaryDirectory() as directory, patch("rounds.rpc", return_value="0xa4b1"):
            cache = rounds.Cache(False, Path(directory))

            def fail():
                raise ValueError("incomplete request")

            with self.assertRaisesRegex(ValueError, "incomplete"):
                cache.get("batch", fail)
            self.assertEqual(list(Path(directory).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
