"""Offline checks for the Arbitrum auction reader using hand-made logs."""

import io
import json
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import rounds


SETTINGS = rounds.Settings(offset=51, duration=60, reserve=7, min_reserve=5, resolved_rounds=(120, 119))
SLOTS = range(120, 123)
BIDDER = "0x" + "aa" * 20
OTHER = "0x" + "bb" * 20
AGENT = "0x" + "cc" * 20
ZERO = "0x" + "00" * 20


def log(topic, indexed, data, index, block=900, tx=1000):
    def encode(value):
        return f"{int(value, 16) if isinstance(value, str) else value:064x}"

    return {
        "address": rounds.AUCTION, "blockNumber": hex(block), "blockHash": "0x" + encode(block),
        "logIndex": hex(index),
        "transactionHash": "0x" + encode(tx), "transactionIndex": "0x1",
        "topics": [topic] + ["0x" + encode(value) for value in indexed],
        "data": "0x" + "".join(encode(value) for value in data),
    }


def award(round_id=120, bidder=BIDDER, controller=OTHER, bid=2**200, paid=2**100 + 1,
          offset=51, block=900):
    start = offset + round_id * 60
    return [
        log(rounds.CONTROLLER, [ZERO, controller, ZERO],
            [round_id, start, start + 59], 3, block, tx=round_id),
        log(rounds.RESOLVED, [1, bidder, controller],
            [round_id, bid, paid, start, start + 59], 4, block, tx=round_id),
    ]


def encoded_getters(offset, latest, previous):
    results = (
        (offset % 2**256, 60, 15, 10), (10**15,), (10**14,), (int(rounds.WETH, 16),),
        (int(BIDDER, 16), latest, int(OTHER, 16) if previous else 0, previous), (18,),
    )
    offsets, items = [], []
    for result in results:
        offsets.append(32 * (len(results) + len(items)))
        # Each successful result is a (bool, bytes) tuple.
        items.extend((1, 64, 32 * len(result), *result))
    return "0x" + "".join(map(rounds.word, [32, len(results), *offsets, *items]))


class ReportTest(unittest.TestCase):
    # September 22 has slots 805803..807242. The ending getter named 807239.
    offset = 1741687071

    def report(self, rows, last_resolved, other=None, *, previous=0, day="2026-09-22"):
        cache = Mock(spec=rounds.Cache)
        encoded = encoded_getters(self.offset, last_resolved, previous)
        cache.settings.return_value = rounds.decode_settings(encoded)
        start = int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp())
        stop = start + rounds.WINDOWS[day][2] * 3600
        cache.header.side_effect = [{"timestamp": hex(start - 120)}, {"timestamp": hex(stop + 60)}]
        archive_rows = rows if other is None else other
        cache.logs.side_effect = lambda first, last, cross_check=False: archive_rows if cross_check else rows
        with redirect_stdout(io.StringIO()) as output:
            rounds.report(cache, day, per_round=False, check_logs=True)
        return output.getvalue()

    def test_missing_settlement_when_both_stored_rounds_are_in_the_window(self):
        earlier = award(807235, offset=self.offset, paid=10**15)
        latest = award(807239, offset=self.offset, paid=10**15, block=901)
        self.assertIn("settled 2 |", self.report(earlier + latest, 807239, previous=807235))
        for rows, missing in ((earlier, "807239"), (latest, "807235"), ([], "807239")):
            with self.subTest(missing=missing, rows=len(rows)), self.assertRaisesRegex(ValueError, missing):
                self.report(rows, 807239, previous=807235)

    def test_missing_penultimate_settlement_in_both_march_streams(self):
        rows = [row for round_id in range(510602, 510724)
                for row in award(round_id, offset=self.offset, block=round_id)]
        # Round 510723 begins after the window. The preceding 120 are in it.
        report = self.report(rows, 510723, previous=510722, day="2026-03-01")
        self.assertIn("(244 logs)", report)
        self.assertIn("settled 120 |", report)
        del rows[-4:-2]  # Drop the assignment and award for 510722 from both streams.
        with self.assertRaisesRegex(ValueError, "510722"):
            self.report(rows, 510723, previous=510722, day="2026-03-01")

    def test_latest_settlement_outside_the_window(self):
        self.assertIn("settled 0 |", self.report([], 805802, previous=805801))
        self.assertIn("settled 1 |", self.report(award(807235, offset=self.offset), 807243))
        with self.assertRaisesRegex(ValueError, "newer"):
            self.report(award(807239, offset=self.offset), 807235)

    def test_rpc_timestamp_differences_preserve_round_start_hour(self):
        # The two rounds start at 00:59:51 and 01:00:51 UTC.
        rows = award(805862, offset=self.offset, paid=10**15)
        rows += award(805863, offset=self.offset, paid=2 * 10**15, block=901)
        primary = [dict(row, blockTimestamp="0x0") for row in rows]
        archive = [dict(row, blockTimestamp="0x6ab1c5da") for row in reversed(rows)]
        output = self.report(primary, 805863, archive)
        self.assertIn("event identities and payloads", output)
        self.assertIn("00 | 1 | 0.001 | 0.001 | 0.001\n", output)
        self.assertIn("01 | 1 | 0.002 | 0.002 | 0.002\n", output)

    def test_rpc_disagreement_on_log_identity_or_payload_fails(self):
        rows = award(807239, offset=self.offset)
        for change in ({"logIndex": "0x5"}, {"data": rows[0]["data"]}):
            with self.subTest(field=next(iter(change))), self.assertRaisesRegex(ValueError, "RPCs disagree"):
                self.report(rows, 807239, [rows[0], dict(rows[1], **change)])

    def test_removed_settlement_stops_report_before_rpc_agreement(self):
        rows = award(807239, offset=self.offset)
        removed = [rows[0], dict(rows[1], removed=True)]
        for primary, other in ((rows, removed), (removed, rows), (removed, removed)):
            with self.subTest(primary_removed=primary is removed, other_removed=other is removed):
                with patch("builtins.print") as output:
                    with self.assertRaisesRegex(ValueError, "removed"):
                        self.report(primary, 807239, other)
                    output.assert_not_called()

    def test_rpc_disagreement_on_event_position_fails(self):
        rows = award(807239, offset=self.offset)
        for field in ("transactionIndex", "blockNumber"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "RPCs disagree"):
                other = dict(rows[1], **{field: hex(int(rows[1][field], 16) + 1)})
                self.report(rows, 807239, [rows[0], other])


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


class SettingsTest(unittest.TestCase):
    def test_decodes_six_getters_and_both_resolved_rounds_in_order(self):
        encoded = encoded_getters(-9, 807239, 807235)
        self.assertEqual(rounds.decode_settings(encoded),
                         rounds.Settings(-9, 60, 10**15, 10**14, (807239, 807235)))
        with self.assertRaisesRegex(ValueError, "incomplete Multicall3 result"):
            rounds.decode_settings(encoded[:-2])


class CacheTest(unittest.TestCase):
    chain_request = {"jsonrpc": "2.0", "id": 1, "method": "eth_chainId", "params": []}

    def test_legacy_cache_without_request_evidence_is_an_offline_miss(self):
        with TemporaryDirectory() as directory, patch("rounds.urllib.request.urlopen") as request:
            root = Path(directory)
            (root / "header-90.json").write_text('{"number":"0x5a"}')
            with self.assertRaisesRegex(ValueError, "missing cached"):
                rounds.Cache(True, root).header(90)
            request.assert_not_called()

    def test_rpc_rejects_wrong_response_id(self):
        reply = io.BytesIO(b'{"jsonrpc":"2.0","id":999,"result":"0x1"}')
        with patch("rounds.urllib.request.urlopen", return_value=reply):
            with self.assertRaisesRegex(ValueError, "response ID"):
                rounds.rpc(self.chain_request, rounds.RPC_URL)

    def test_http_429_honors_retry_after_then_returns_the_read(self):
        retry_at = "Thu, 01 Jan 1970 00:02:00 GMT"
        for header, now, delay in (
            ("120", 0, 120),
            (retry_at, 0, 120),
            (retry_at, 90, 30),
            (retry_at, 130, 2),
            ("invalid", 0, 2),
        ):
            with self.subTest(header=header, now=now):
                error = urllib.error.HTTPError(rounds.RPC_URL, 429, "busy", {"Retry-After": header}, None)
                reply = io.BytesIO(b'{"jsonrpc":"2.0","id":1,"result":"0xa4b1"}')
                with patch("rounds.urllib.request.urlopen", side_effect=[error, reply]), \
                     patch("rounds.time.time", return_value=now), patch("rounds.time.sleep") as sleep, \
                     redirect_stderr(io.StringIO()):
                    response = rounds.rpc(self.chain_request, rounds.RPC_URL)
                    self.assertEqual(response["result"], "0xa4b1")
                    sleep.assert_called_once_with(delay)

    def test_failed_batch_leaves_a_cache_miss(self):
        chain = io.BytesIO(b'{"jsonrpc":"2.0","id":1,"result":"0xa4b1"}')
        failure = io.BytesIO(b'{"jsonrpc":"2.0","id":1,"error":{"code":-1,"message":"incomplete"}}')
        with TemporaryDirectory() as directory, patch("rounds.urllib.request.urlopen",
                                                      side_effect=[chain, failure]) as request:
            root = Path(directory)
            with self.assertRaisesRegex(ValueError, "incomplete"):
                rounds.Cache(False, root).header(90)
            with self.assertRaisesRegex(ValueError, "missing cached"):
                rounds.Cache(True, root).header(90)
            self.assertEqual(request.call_count, 2)


class EvidenceReplayTest(unittest.TestCase):
    # A one-hour window with one win and at least one empty log page at each RPC.
    day = "1970-01-02"
    first, last = 900, 50900
    start = 86400
    offset = start - 120 * 60

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        windows = patch.dict(rounds.WINDOWS, {self.day: (self.first, self.last, 1)})
        windows.start()
        self.addCleanup(windows.stop)
        self.sent = []

    def reply(self, request, timeout):
        payload = json.loads(request.data)
        method, params = payload["method"], payload["params"]
        if method == "eth_chainId":
            result = "0xa4b1"
        elif method == "eth_getBlockByNumber":
            block = int(params[0], 16)
            time = {self.first: self.start - 120, self.last: self.start + 3600}[block]
            result = {"number": hex(block), "timestamp": hex(time), "hash": "0x" + rounds.word(block),
                      "parentHash": "0x" + rounds.word(block - 1), "transactions": []}
        elif method == "eth_call":
            self.assertEqual(params[1], {"blockHash": "0x" + rounds.word(self.last), "requireCanonical": True})
            result = encoded_getters(self.offset, 120, 119)
        elif method == "eth_getLogs":
            low, high = (int(params[0][key], 16) for key in ("fromBlock", "toBlock"))
            result = []
            if low <= 901 <= high:
                rows = award(120, block=901, offset=self.offset)
                result = [dict(row, removed=False) for row in rows]
                if request.full_url == rounds.STATE_URL:
                    result = [dict(row, blockTimestamp=hex(self.start)) for row in reversed(result)]
        else:
            self.fail(f"unexpected RPC method {method}")
        response = {"jsonrpc": "2.0", "id": payload["id"], "result": result}
        self.sent.append({"endpoint": request.full_url, "request": payload, "response": response})
        return io.BytesIO(json.dumps(response).encode())

    def report(self, offline):
        with redirect_stdout(io.StringIO()) as output:
            rounds.report(rounds.Cache(offline, self.root), self.day, per_round=True, check_logs=True)
        return output.getvalue()

    def record(self):
        with patch("rounds.urllib.request.urlopen", side_effect=self.reply), patch("rounds.time.sleep"):
            return self.report(offline=False)

    def test_records_every_reply_and_rebuilds_report_offline(self):
        online = self.record()
        self.assertIn("settled 1 |", online)
        records = [json.loads(path.read_text()) for path in self.root.rglob("*.json")]
        self.assertCountEqual(records, self.sent)
        for endpoint in (rounds.RPC_URL, rounds.STATE_URL):
            pages = [r for r in records if r["endpoint"] == endpoint and r["request"]["method"] == "eth_getLogs"]
            self.assertIn([], [page["response"]["result"] for page in pages])
            ranges = sorted((int(page["request"]["params"][0]["fromBlock"], 16),
                             int(page["request"]["params"][0]["toBlock"], 16)) for page in pages)
            start = self.first
            for low, high in ranges:
                self.assertEqual(low, start)
                start = high + 1
            self.assertEqual(start, self.last + 1)
        with patch("rounds.urllib.request.urlopen", side_effect=AssertionError("unexpected network read")):
            self.assertEqual(self.report(offline=True), online)

    def test_offline_report_rechecks_log_positions_and_removal_flag(self):
        self.record()
        path, = (self.root / "tenderly").glob(f"logs-{self.first}-*.json")
        original = path.read_text()
        with patch("rounds.urllib.request.urlopen", side_effect=AssertionError("unexpected network read")):
            for field, value, error in (("blockNumber", hex(902), "RPCs disagree"),
                                        ("transactionIndex", "0x2", "RPCs disagree"), ("removed", True, "removed")):
                with self.subTest(field=field):
                    record = json.loads(original)
                    record["response"]["result"][0][field] = value
                    path.write_text(json.dumps(record))
                    with self.assertRaisesRegex(ValueError, error):
                        self.report(offline=True)

    def test_offline_rejects_misfiled_or_missing_empty_page(self):
        self.record()
        path, = (self.root / "tenderly").glob(f"logs-{self.last}-{self.last}-*.json")
        original = path.read_text()
        with patch("rounds.urllib.request.urlopen", side_effect=AssertionError("unexpected network read")):
            for field in ("endpoint", "request", "response"):
                with self.subTest(field=field):
                    record = json.loads(original)
                    if field == "endpoint":
                        record[field] = rounds.RPC_URL
                    elif field == "request":
                        record[field]["params"][0]["fromBlock"] = hex(self.last - 1)
                    else:
                        record[field]["id"] = 42
                    path.write_text(json.dumps(record))
                    with self.assertRaisesRegex(ValueError, "endpoint or request|response ID"):
                        self.report(offline=True)
            path.unlink()
            with self.assertRaisesRegex(ValueError, "missing cached"):
                self.report(offline=True)


if __name__ == "__main__":
    unittest.main()
