import gzip
import hashlib
import json
import tempfile
import unittest
from fractions import Fraction
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

import near_certain as study
import recording


END = recording.epoch("2026-11-24T20:00:00Z")


def market():
    return {
        "id": "7", "conditionId": "condition-7", "closed": True, "question": "Home win?",
        "endDate": recording.iso(END), "closedTime": recording.iso(END + 120),
        "version": "v1", "clobTokenIds": '["home", "away"]', "outcomes": '["Home", "Away"]',
        "outcomePrices": '["0","1"]', "feesEnabled": True,
        "feeSchedule": {"rate": "0.05", "exponent": 1, "takerOnly": True},
    }


def resolution():
    return {
        "condition_id": "condition-7", "status": "resolved", "payouts": [0, 1_000_000],
        "resolved_at": recording.iso(END + 7200), "resolved_block": 1234,
        "was_disputed": False,
    }


def point(offset, price):
    return {"t": END + offset, "p": price}


class PositionsTest(unittest.TestCase):
    def measure(self, histories, **changes):
        details = market() | changes
        return study.positions(study.prepare(details, resolution()), histories)[0]

    def test_first_observation_on_either_token_at_its_actual_price(self):
        rows = self.measure([
            [point(-90, "0.998"), point(-500, "0.951")],
            [point(-100, "0.99"), point(-510, "0.049")],
        ])
        low, middle, high = (rows[threshold] for threshold in study.THRESHOLDS)
        self.assertEqual((low.side, low.price, low.payout), ("Home", 951000, 0))
        self.assertEqual(low.roi, -1)
        self.assertEqual((middle.side, middle.entry, high.entry), ("Away", END - 100, END - 100))
        self.assertEqual(high.held, 7300)
        self.assertEqual(high.cost, 99_049_500)
        self.assertEqual(high.roi, Fraction(950500, 99_049_500))

    def test_threshold_is_inclusive_and_boundaries_are_half_open(self):
        rows = self.measure([
            [point(-recording.LOOKBACK - 1, "0.999"), point(-recording.LOOKBACK, "0.95"),
             point(0, "1")],
            [point(-80, "0.04")],
        ])
        self.assertEqual(list(rows), [950000])
        self.assertEqual(rows[950000].entry, END - recording.LOOKBACK)

    def test_early_close_open_and_settlement_cutoffs(self):
        history = [[point(-200, "0.99"), point(-110, "0.1"), point(-100, "0.97")],
                   [point(-105, "0.90")]]
        details = market() | {"acceptingOrdersTimestamp": recording.iso(END - 130)}
        for early in ("closedTime", "resolved_at"):
            closed, settled = details.copy(), resolution()
            (closed if early == "closedTime" else settled)[early] = recording.iso(END - 100)
            with self.subTest(early=early):
                self.assertEqual(study.positions(study.prepare(closed, settled), history)[0], {})

    def test_fractional_open_skips_the_pre_open_price(self):
        histories = [[point(-120, "0.99")], [point(-119, "0.01")]]
        openings = ("2026-11-24T19:58:00.750Z", "2026-11-24T19:58:00.000000001Z",
                    "2026-11-24T14:58:00.000000001-05:00")
        for opening in openings:
            with self.subTest(opening=opening), self.assertRaisesRegex(study.Excluded, "only one side"):
                self.measure(histories, acceptingOrdersTimestamp=opening)
        histories[0].append(point(-119, "0.97"))
        rows = self.measure(histories, acceptingOrdersTimestamp=openings[0])
        self.assertEqual(rows[970000].entry, END - 119)
        self.assertNotIn(990000, rows)
        rows = self.measure(histories, acceptingOrdersTimestamp="2026-11-24T20:58:00.000000000+01:00")
        self.assertEqual(rows[990000].entry, END - 120)

    def test_fractional_end_respects_the_six_hours_and_omits_the_cutoff_second(self):
        rows = self.measure([
            [point(-recording.LOOKBACK, "0.99"), point(-recording.LOOKBACK + 1, "0.95"),
             point(0, "1")],
            [point(-30, "0.05")],
        ], endDate="2026-11-24T20:00:00.750Z")
        self.assertEqual(list(rows), [950000])
        self.assertEqual(rows[950000].entry, END - recording.LOOKBACK + 1)

    def test_tie_does_not_depend_on_the_payout(self):
        histories = [[point(-10, "0.99")], [point(-10, "0.99")]]
        for prices in ([0, 1], [1, 0]):
            with self.subTest(prices=prices):
                payouts = [price * study.MICRO for price in prices]
                details = market() | {"outcomePrices": json.dumps(prices)}
                settled = resolution() | {"payouts": payouts}
                rows, _ = study.positions(study.prepare(details, settled), histories)
                self.assertEqual((rows[990000].side, rows[990000].payout), ("Home", payouts[0]))

    def test_duplicate_ticks_count_once_and_conflicts_are_excluded(self):
        details = study.prepare(market(), resolution())
        histories = [[point(-20, "0.96"), point(-20, "0.96"), point(-10, "0.97")],
                     [point(-20, "0.04")]]
        self.assertEqual(study.positions(details, histories)[1], {10: 1})
        histories[0].append(point(-20, "0.99"))
        with self.assertRaisesRegex(study.Excluded, "conflicting prices"):
            study.positions(details, histories)

    def test_split_cost_and_dispute(self):
        details = market() | {"outcomePrices": '["0.5","0.5"]', "umaResolutionStatuses": '["disputed"]'}
        settled = resolution() | {"payouts": [500000, 500000]}
        info = study.prepare(details, settled)
        row = study.positions(info, [[point(-40, "0.03")], [point(-40, "0.97")]])[0][970000]
        self.assertEqual((info.dispute, row.payout, row.received), ("disputed", 500000, 50_000_000))
        self.assertEqual(row.roi, Fraction(50_000_000, 97_145_500) - 1)
        self.assertEqual(study.summary([row])["losses"], 0)
        self.assertEqual(study.summary([row])["splits"], 1)

    def test_incomplete_histories_and_unusable_fees(self):
        with self.assertRaisesRegex(study.Excluded, "one side"):
            self.measure([[point(-40, "0.95")], []])
        with self.assertRaisesRegex(study.Excluded, "neither side"):
            self.measure([[point(1, "1")], []])
        for change in ({"feesEnabled": None}, {"feeSchedule": None},
                       {"feeSchedule": {"exponent": 2, "rate": "0.05", "takerOnly": True}}):
            with self.subTest(change=change), self.assertRaisesRegex(study.Excluded, "fee"):
                study.prepare(market() | change, resolution())
        self.assertEqual(study.prepare(market() | {"feesEnabled": False}, resolution()).rate, 0)

    def test_requires_confirmed_payout_and_settlement_time(self):
        for change in ({"status": "proposed"}, {"payouts": [0, 0]}, {"resolved_at": None},
                       {"payouts": [1_000_000, 0]}, {"resolved_at": recording.RESOLVED_UNTIL}):
            with self.subTest(change=change), self.assertRaises(study.Excluded):
                study.prepare(market(), resolution() | change)
        self.assertEqual(study.prepare(market(), resolution() | {"was_disputed": None}).dispute, "unknown")

    def test_malformed_fee_schedule_excludes_the_market(self):
        for schedule in ({"exponent": True, "rate": "0.01", "takerOnly": True}, ["0.01"],
                         {"exponent": 1, "rate": "unknown", "takerOnly": True}):
            with self.subTest(schedule=schedule), self.assertRaisesRegex(study.Excluded, "fee schedule"):
                study.prepare(market() | {"feeSchedule": schedule}, resolution())

    def test_fee_rounds_once_at_order_size_and_never_uses_float(self):
        self.assertEqual(study.fee(999999, 50000), 0)
        self.assertEqual(study.fee(989999, 50000), 49500)
        self.assertEqual(study.fee(1000000, 50000), 0)

    def test_annual_rate_uses_total_capital_time(self):
        losing = self.measure([[point(-500, "0.95")], [point(-400, "0.5")]])[950000]
        winning = self.measure([[point(-30, "0.01")], [point(-10, "0.99")]])[990000]
        metrics = study.summary([losing, winning])
        self.assertEqual(metrics["mean"], (losing.roi + winning.roi) / 2)
        self.assertEqual(metrics["median"], metrics["mean"])
        self.assertEqual(metrics["annual"], Fraction(
            (winning.received - winning.cost - losing.cost) * 365 * 86400,
            winning.cost * winning.held + losing.cost * losing.held))

    def test_display_hours_rounds_exact_ties_to_even(self):
        entry = recording.epoch("2026-11-24T17:31:10Z")
        settled = recording.epoch("2026-11-24T19:32:49Z")
        self.assertEqual(study.hours(settled - entry), "2.028")
        self.assertEqual(study.hours(Fraction(9, 5)), "0.000")


def response(raw):
    reply = BytesIO(raw)
    reply.status = 200
    reply.headers = {}
    return reply


class PublicReadsTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("recording.time.sleep"))

    def test_equivalent_numeric_fee_exponents_in_record_and_replay(self):
        for spelling in ("1", "1.0", "10e-1"):
            with self.subTest(exponent=spelling), tempfile.TemporaryDirectory() as directory:
                raw = ('{"feesEnabled":true,"feeSchedule":{"rate":0.01,"takerOnly":true,'
                       '"exponent":' + spelling + '}}').encode()
                with patch("recording.urlopen", return_value=response(raw)):
                    for offline in (False, True):
                        details = recording.Recording(Path(directory), offline).read(recording.GAMMA)
                        self.assertEqual(study.fee_rate(details), 10000)

    def test_cohort_requires_two_distinct_nonblank_labels(self):
        for labels in (["", "Away"], ["Home", "Home"], ["  ", "Away"], ["Home", " Home "],
                       [None, "Away"]):
            page = {"markets": [market() | {"outcomes": json.dumps(labels)}]}
            with self.subTest(labels=labels), patch.object(recording.Recording, "read", return_value=page):
                self.assertEqual(recording.cohort(recording.Recording(None, True)), (0, []))

    def test_cohort_selects_800_by_hash_across_pages(self):
        ids = [f"condition-{i}" for i in range(805)]
        expected = sorted(ids, key=lambda key: hashlib.sha256(key.encode()).hexdigest())[:800]
        for order in (ids, list(reversed(ids))):
            pages = [
                {"markets": [market() | {"conditionId": key} for key in order[start:start + 100]],
                 "next_cursor": str(start + 100) if start + 100 < len(order) else None}
                for start in range(0, len(order), 100)
            ]
            with patch.object(recording.Recording, "read", side_effect=pages):
                count, sample = recording.cohort(recording.Recording(None, True))
            self.assertEqual(count, 805)
            self.assertEqual([row["conditionId"] for row in sample], expected)

    def test_record_replay_handmade_pages_and_fail_closed_when_incomplete(self):
        details = market()
        next_day = market() | {"conditionId": "outside", "endDate": recording.END_UNTIL}
        first = {"markets": [details, next_day], "next_cursor": "next"}
        second = {"markets": [details], "next_cursor": None}
        prices = {"history": {"home": [point(-30, "0.01")], "away": [point(-30, "0.99")]}}
        pages = [first, second, {"data": [resolution()]}, prices]
        with tempfile.TemporaryDirectory() as directory:
            store = Path(directory)
            with patch("recording.urlopen", side_effect=[response(json.dumps(page).encode()) for page in pages]) as read:
                written = study.run(recording.Recording(store, offline=False))
                self.assertIn("after_cursor=next", read.call_args_list[1].args[0].full_url)
                self.assertEqual(json.loads(read.call_args_list[-1].args[0].data)["markets"], ["home", "away"])
            with patch("recording.urlopen", side_effect=AssertionError("network access")):
                self.assertEqual(study.run(recording.Recording(store, offline=True)), written)
                self.assertEqual((written.frame, written.sample), (1, 1))
                self.assertEqual(written.rows[990000][0].side, "Away")
                next((store / "raw" / "clob.polymarket.com").rglob("*.body.gz")).unlink()
                with self.assertRaisesRegex(ValueError, "incomplete recording"):
                    study.run(recording.Recording(store, offline=True))

    def test_v2_identifiers_and_backoff(self):
        self.assertEqual(recording.tokens(market() | {"version": "v2", "positionIds": ["a", "b"]}), ["a", "b"])
        self.assertEqual(recording.backoff(1, "12"), 12)
        self.assertEqual(recording.backoff(3, None), 8)

    def test_integer_token_ids_select_the_same_history_as_strings(self):
        history = {"11": [point(-10, ".95")], "12": [point(-10, ".05")]}
        for ids in ([11, 12], ["11", "12"]):
            details = market() | {"version": "v2", "positionIds": ids}
            pages = [{"markets": [details]}, {"data": [resolution()]}, {"history": history}]
            with self.subTest(ids=ids), tempfile.TemporaryDirectory() as directory:
                store = Path(directory)
                with patch("recording.urlopen", side_effect=[response(json.dumps(page).encode()) for page in pages]) as fetch:
                    result = study.run(recording.Recording(store, False))
                    body = json.loads(fetch.call_args.args[0].data)
                    self.assertEqual(body["markets"], ["11", "12"])
                self.assertEqual([(row.side, row.price) for row in result.rows[950000]], [("Home", 950000)])
                self.assertEqual(study.run(recording.Recording(store, True)), result)

                # Replay the same response under the original recorder's request key.
                if ids == [11, 12]:
                    payload = json.dumps(body | {"markets": ids}, sort_keys=True, separators=(",", ":")).encode()
                    key = hashlib.sha256(recording.HISTORY.encode() + b"\n" + payload).hexdigest()
                    legacy = store / "legacy"
                    legacy.mkdir()
                    saved = legacy / f"batch-prices-history-{key}.json.gz"
                    saved.write_bytes(gzip.compress(json.dumps({"read_at": 1, "body": pages[-1]}).encode()))
                    old_source = recording.Recording(legacy, True)
                    self.assertEqual(old_source.read(recording.HISTORY, body=body | {"markets": ids}), pages[-1])
                    self.assertEqual(old_source.read_times, [1])

    def test_cohort_requires_distinct_supported_token_ids(self):
        for ids in ([11, "11"], [True, "12"], ["  ", 12]):
            page = {"markets": [market() | {"version": "v2", "positionIds": ids}]}
            with self.subTest(ids=ids), patch.object(recording.Recording, "read", return_value=page):
                self.assertEqual(recording.cohort(recording.Recording(None, True)), (0, []))

    def test_null_log_result_can_be_retried_and_empty_logs_replayed(self):
        body = {"method": "eth_getLogs", "params": [{"fromBlock": "0xa", "toBlock": "0xa"}],
                "jsonrpc": "2.0", "id": 1}
        with tempfile.TemporaryDirectory() as directory:
            online = recording.Recording(Path(directory), False)
            offline = recording.Recording(Path(directory), True)
            replies = [response(b'{"jsonrpc":"2.0","id":1,"result":null}'), response(b'{"jsonrpc":"2.0","id":1,"result":[]}')]
            with patch("recording.urlopen", side_effect=replies) as fetch:
                with self.assertRaisesRegex(ValueError, "no result"):
                    online.read(recording.POLYGON, body=body)
                with self.assertRaisesRegex(ValueError, "no result"):
                    offline.read(recording.POLYGON, body=body)
                self.assertEqual(fetch.call_count, 1)
                self.assertEqual(online.read(recording.POLYGON, body=body), {"jsonrpc": "2.0", "id": 1, "result": []})
                self.assertEqual(offline.read(recording.POLYGON, body=body), {"jsonrpc": "2.0", "id": 1, "result": []})
                self.assertEqual(fetch.call_count, 2)
            path, = Path(directory).rglob("request.json")
            attempts = json.loads(path.read_bytes())["attempts"]
            self.assertEqual([attempt["http_status"] for attempt in attempts], [200, 200])
            first, second = sorted(path.parent.glob("*.body.gz"))
            self.assertEqual(gzip.decompress(first.read_bytes()), b'{"jsonrpc":"2.0","id":1,"result":null}')
            self.assertEqual(gzip.decompress(second.read_bytes()), b'{"jsonrpc":"2.0","id":1,"result":[]}')

    def test_rate_limit_is_retried_after_server_delay(self):
        for header, delay in (("120", 120), ("Thu, 01 Jan 1970 00:02:00 GMT", 120), ("unknown", 1)):
            error = HTTPError(recording.HISTORY, 429, "busy", {"Retry-After": header}, None)
            with (self.subTest(header=header), tempfile.TemporaryDirectory() as directory,
                  patch("recording.urlopen", side_effect=[error, response(b'{"history":{}}')]),
                  patch("recording.time.sleep") as sleep, patch("recording.time.time", return_value=0),
                  patch("sys.stderr")):
                source = recording.Recording(Path(directory), False)
                self.assertEqual(source.read(recording.HISTORY), {"history": {}})
                self.assertEqual([call.args[0] for call in sleep.call_args_list], [0.4, delay, 0.4])

    def split_resolution_log(self):
        words = (2, 64, 2, 1, 1)
        return {
            "topics": [recording.RESOLUTION_TOPIC, "condition-7"], "address": recording.CTF,
            "blockNumber": hex(recording.FIRST_BLOCK + 10), "blockTimestamp": hex(END + 7200),
            "removed": False, "data": "0x" + "".join(f"{word:064x}" for word in words),
        }

    def test_incomplete_data_api_settlement_recovers_from_ctf_log(self):
        pages = {
            recording.GAMMA: {"markets": [market() | {"outcomePrices": '["0.5","0.5"]'}]},
            recording.RESOLUTIONS: {"data": [{"condition_id": "condition-7", "was_disputed": True}]},
            recording.POLYGON: {"result": [self.split_resolution_log()]},
            recording.HISTORY: {"history": {"home": [point(-30, "0.01")], "away": [point(-30, "0.99")]}},
        }
        with patch.object(recording.Recording, "read", side_effect=lambda endpoint, **kwargs: pages[endpoint]):
            result = study.run(recording.Recording(None, offline=True))
        self.assertEqual(result.settlements, {"CTF log": 1})
        self.assertEqual(result.covered, {"disputed": 1})
        row, = result.rows[990000]
        self.assertEqual((row.payout, row.block, row.settled), (500000, recording.FIRST_BLOCK + 10, END + 7200))

    def test_ctf_recovery_uses_matching_log_and_exact_split(self):
        log = self.split_resolution_log()
        with patch.object(recording.Recording, "read", return_value={"result": [log]}) as read:
            rows = recording.ctf_settlements(recording.Recording(None, True), ["condition-7"])
            self.assertEqual(read.call_count, 1)
            filters = read.call_args.kwargs["body"]["params"][0]
            self.assertEqual(filters["topics"], [recording.RESOLUTION_TOPIC, ["condition-7"]])
            self.assertEqual(int(filters["toBlock"], 16) - int(filters["fromBlock"], 16), 9999)
            self.assertEqual(rows["condition-7"]["payouts"], [500000, 500000])
            self.assertEqual(rows["condition-7"]["resolved_at"], recording.iso(END + 7200))
            log["removed"] = True
            with self.assertRaisesRegex(ValueError, "unexpected CTF"):
                recording.ctf_settlements(recording.Recording(None, True), ["condition-7"])

    def test_missing_log_timestamp_uses_the_matching_header(self):
        log = self.split_resolution_log()
        block_hash = "0x" + "ab" * 32
        log["blockHash"] = block_hash
        header = {"number": log["blockNumber"], "hash": block_hash, "timestamp": log.pop("blockTimestamp")}
        with tempfile.TemporaryDirectory() as directory:
            def recover(offline):
                source = recording.Recording(Path(directory), offline)
                return recording.ctf_settlements(source, ["condition-7"])["condition-7"]

            results = ([log], dict(header, hash="0x" + "cd" * 32), header)
            replies = [response(json.dumps({"jsonrpc": "2.0", "id": 1, "result": result}).encode()) for result in results]
            with patch("recording.urlopen", side_effect=replies) as fetch:
                with self.assertRaisesRegex(ValueError, "hash"):
                    recover(False)
                row = recover(False)
                self.assertEqual(row["resolved_at"], recording.iso(END + 7200))
                self.assertEqual(row["payouts"], [500000, 500000])
                self.assertEqual(recover(True), row)
                self.assertEqual(fetch.call_count, 3)
                request = json.loads(fetch.call_args.args[0].data)
                self.assertEqual(request["method"], "eth_getBlockByHash")
                self.assertEqual(request["params"], [block_hash, False])


if __name__ == "__main__":
    unittest.main()
