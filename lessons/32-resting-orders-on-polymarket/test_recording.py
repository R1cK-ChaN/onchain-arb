"""Offline checks at the boundary between public data and the recording."""

import asyncio
import gzip
import io
import json
from pathlib import Path
import unittest
from unittest.mock import AsyncMock, Mock, patch
from urllib.error import HTTPError

import recording
from markouts import analyze, read_rows
from resting_orders import rows


def open_market():
    return {
        "id": "a", "question": "Will A happen?", "conditionId": "cond-a",
        "outcomes": '["Yes","No"]', "version": "v1", "clobTokenIds": '["11","12"]',
        "positionIds": ["21", "22"], "endDate": "1970-01-02T00:00:00Z",
        "bestBid": "0.47", "bestAsk": "0.52", "orderMinSize": "5", "volume24hr": "100",
        "active": True, "closed": False, "acceptingOrders": True, "enableOrderBook": True,
    }


class PublicDataTest(unittest.TestCase):
    def test_only_the_labeled_yes_token_from_the_correct_id_family_is_selected(self):
        market = open_market()
        other = {**market, "version": "v2", "id": "b", "conditionId": "cond-b",
                 "endDate": "1970-03-01T00:00:00Z"}
        markets = [
            {**market, "outcomes": '["No","Yes"]', "clobTokenIds": '["31","32"]'},
            {**market, "closed": True, "clobTokenIds": '["41","42"]'},
            market, {**market, "id": "c", "clobTokenIds": '["51","52"]'}, other,
        ]
        chosen = recording.choose(markets, count=2, checked_ms=0)
        self.assertEqual([(m["id"], m["yes_token"]) for m in chosen], [("a", "11"), ("b", "21")])

    def test_discovery_keeps_the_first_eligible_market_per_id_condition_and_yes_token(self):
        first = {**open_market(), "id": "A", "conditionId": "c", "version": "v2",
                 "positionIds": ["11", "12"]}
        other = {**first, "id": "B", "conditionId": "d", "positionIds": ["21", "22"]}
        for collision in ({"id": "A", "conditionId": "c"}, {"id": "A"},
                          {"conditionId": "c"}, {"positionIds": ["11", "22"]}):
            with self.subTest(collision=collision):
                listed = [{**first, "closed": True}, first, {**other, **collision}, other]
                chosen = recording.choose(listed, count=2, checked_ms=0)
                data = list(rows(Path(__file__).parent / "fixtures" / "handmade.jsonl"))
                data[0]["markets"] = chosen
                _, markets, _, _, _ = read_rows(data)
                self.assertEqual([(m["id"], m["condition_id"], m["yes_token"]) for m in markets.values()],
                                 [("A", "c", "11"), ("B", "d", "21")])

    def test_rate_limit_waits_before_reading_compressed_json(self):
        limited = HTTPError(recording.GAMMA, 429, "busy", {"Retry-After": "7"}, None)
        response = io.BytesIO(gzip.compress(b'{"price":0.123456}'))
        response.headers = {"Content-Encoding": "gzip"}
        with patch("urllib.request.urlopen", side_effect=[limited, response]) as fetch:
            with patch("time.sleep") as sleep:
                _, _, _, reply = recording.request_json(recording.GAMMA)
        self.assertEqual(fetch.call_count, 2)
        sleep.assert_called_once_with(7)
        self.assertEqual(recording.millionths(reply["price"]), 123456)
        with self.assertRaises(ValueError):
            recording.millionths("0.1234567")

    def test_retry_after_target_marks_the_fill_and_first_attempt_cancels_orders(self):
        fixture = Path(__file__).parent / "fixtures" / "handmade.jsonl"
        data = list(rows(fixture))
        polls = [row for row in data if row["type"] == "poll"]
        first, second = polls[:2]
        base = first["start_ms"]
        clock = second["start_ms"]
        attempts = []
        book = {"market": "near", "asset_id": "101", "timestamp": str(clock - 10),
                "hash": "a1", "min_order_size": "5",
                "bids": [{"price": "0.46", "size": "5"}],
                "asks": [{"price": "0.48", "size": "5"}]}

        def fetch(*args, **kwargs):
            nonlocal clock
            attempts.append(clock)
            if len(attempts) == 1:
                raise HTTPError(recording.BOOKS, 429, "busy", {}, None)
            clock += 100
            response = io.BytesIO(json.dumps([book]).encode())
            response.headers = {}
            return response

        def sleep(seconds):
            nonlocal clock
            clock += seconds * 1000

        with (patch.object(recording, "now_ms", side_effect=lambda: clock),
              patch("urllib.request.urlopen", side_effect=fetch),
              patch("time.sleep", side_effect=sleep)):
            second.update(recording.book_poll({"101": data[0]["markets"][0]}))
        # This would fill the previous ask if cancellation waited for the retry.
        data.insert(-1, {"type": "trade", "market": "A", "side": "BUY", "price": 520000,
                         "size": 5000000, "timestamp_ms": base + 5050,
                         "read_ms": base + 5060, "tx_hash": "during-backoff"})
        self.assertEqual(attempts, [base + 5000, base + 7000])
        fills = analyze(data, (5,)).fills
        self.assertEqual(fills[0].marks[5].net2, -40000)
        self.assertEqual(fills[0].marks[5].read_ms, base + 7100)
        self.assertNotIn("during-backoff", [fill.tx_hash for fill in fills])
        self.assertEqual((second["start_ms"], second["request_ms"]), tuple(attempts))

    def test_batch_keys_prices_to_the_token_and_keeps_both_clocks(self):
        by_token = {
            "11": {"id": "a", "condition_id": "cond-a"},
            "21": {"id": "b", "condition_id": "cond-b"},
        }
        book = {
            "market": "cond-a", "asset_id": "11", "timestamp": "99", "hash": "state-a",
            "min_order_size": "5",
            "bids": [{"price": "0.45", "size": "2"}, {"price": "0.49", "size": "1"}],
            "asks": [{"price": "0.50", "size": "0"}, {"price": "0.52", "size": "8"}],
        }
        for invalid_hash in (" ", 1):
            with self.subTest(invalid_hash=invalid_hash):
                unpinned = {**book, "asset_id": "21", "market": "cond-b", "hash": invalid_hash}
                reply = (100, 100, 103, [{**book, "asset_id": "21"}, unpinned, book])
                with patch.object(recording, "request_json", return_value=reply):
                    poll = recording.book_poll(by_token)
                self.assertEqual((poll["start_ms"], poll["request_ms"], poll["read_ms"]), (100, 100, 103))
                self.assertEqual(poll["books"], {
                    "a": {"bid": 490000, "ask": 520000, "book_ms": 99, "hash": "state-a",
                          "min_size": 5_000_000},
                })

    def test_unusable_book_supersedes_older_two_sided_replies(self):
        market = {"id": "a", "condition_id": "cond-a", "end_ms": 10000}
        header = {"type": "header", "version": 1, "interval_ms": 1000, "markets": [market]}
        end = {"type": "end", "start_ms": 1000, "end_ms": 4100}
        sale = {"type": "trade", "market": "a", "side": "SELL", "price": 480000,
                "size": 5_000_000, "timestamp_ms": 3200, "read_ms": 3210, "tx_hash": "sale"}
        book = {"asset_id": "11", "market": "cond-a", "timestamp": "900", "hash": "old",
                "min_order_size": "5", "bids": [{"price": "0.49", "size": "5"}],
                "asks": [{"price": "0.51", "size": "5"}]}
        ask_only = dict(book, bids=[])
        del ask_only["min_order_size"]
        for name, quote in (("bid only", dict(book, asks=[])), ("ask only without minimum", ask_only),
                            ("locked", dict(book, asks=book["bids"])),
                            ("crossed", dict(book, asks=[{"price": "0.48", "size": "5"}]))):
            with self.subTest(book=name):
                newer = {**quote, "timestamp": "1900", "hash": "new"}
                replies = [(1000, 1000, 1100, [book]), (2000, 2000, 2100, [newer]),
                           (3000, 3000, 3100, [book]), (4000, 4000, 4100, [book])]
                with patch.object(recording, "request_json", side_effect=replies):
                    polls = [recording.book_poll({"11": market}) for _ in replies]
                result = analyze([header, *polls, sale, end])
                self.assertEqual((result.groups["all"].orders, len(result.fills)), (2, 0))
                self.assertEqual(polls[1]["books"]["a"]["book_ms"], 1900)


class PublicStreamTest(unittest.IsolatedAsyncioTestCase):
    async def test_subscribed_book_and_trade_are_recorded_to_jsonl(self):
        market = {"yes_token": "11", "condition_id": "cond-a", "id": "a"}
        ack = b'[{"event_type":"book","asset_id":"11","market":"cond-a"}]'
        trade = (b'{"event_type":"last_trade_price","asset_id":"11","market":"cond-a",'
                 b'"side":"SELL","price":"0.481234","size":"5.000001","timestamp":"104",'
                 b'"transaction_hash":"sample-tx"}')
        reader = asyncio.StreamReader()
        reader.feed_data(bytes([0x81, len(ack)]) + ack)
        trade_frame = b"\x81\x7e" + len(trade).to_bytes(2, "big") + trade
        writer = Mock(wait_closed=AsyncMock())
        loop = asyncio.get_running_loop()

        def batch_reply(url, body):
            self.assertEqual((url, body), (recording.BOOKS, [{"token_id": "11"}]))
            loop.call_soon_threadsafe(reader.feed_data, trade_frame + b"\x81\x04PONG")
            book = {"asset_id": "11", "market": "cond-a", "timestamp": "103",
                    "hash": "state-a", "min_order_size": "5",
                    "bids": [{"price": "0.49", "size": "7"}],
                    "asks": [{"price": "0.51", "size": "8"}]}
            return 102, 102, 109, [book]

        out = io.StringIO()
        with (patch.object(recording, "open_stream", new_callable=AsyncMock, return_value=(reader, writer)),
              patch.object(recording, "send_frame", new_callable=AsyncMock) as send,
              patch.object(recording, "request_json", side_effect=batch_reply),
              patch.object(recording, "now_ms", side_effect=[100, 101, 105, 110])):
            await asyncio.wait_for(recording.collect(out, [market], interval=2, samples=1), timeout=2)
        _, opcode, payload = send.await_args_list[0].args
        self.assertEqual((opcode, json.loads(payload)), (1, {"type": "market", "assets_ids": ["11"]}))
        trade_row = {"type": "trade", "market": "a", "side": "SELL", "price": 481234,
                     "size": 5_000_001, "timestamp_ms": 104, "read_ms": 105,
                     "tx_hash": "sample-tx"}
        poll = {
            "type": "poll", "start_ms": 102, "request_ms": 102, "read_ms": 109,
            "books": {"a": {"bid": 490000, "ask": 510000, "book_ms": 103,
                            "hash": "state-a", "min_size": 5_000_000}},
        }
        *events, end = map(json.loads, out.getvalue().splitlines())
        self.assertCountEqual(events, [trade_row, poll])
        self.assertEqual(end, {"type": "end", "start_ms": 101, "end_ms": 109})

    async def test_ping_between_fragments_keeps_one_whole_message(self):
        reader = asyncio.StreamReader()
        reader.feed_data(bytes.fromhex("01 01") + b"A" + bytes.fromhex("89 01") + b"?"
                         + bytes.fromhex("80 01") + b"B")
        with patch.object(recording, "send_frame", new_callable=AsyncMock) as send:
            frames = recording.messages(reader, None)
            self.assertEqual(await anext(frames), b"AB")
            await frames.aclose()
        send.assert_awaited_once_with(None, 10, b"?")

    async def test_truncated_stream_cannot_mark_the_recording_complete(self):
        reader = asyncio.StreamReader()
        reader.feed_data(bytes.fromhex("81 04") + b"ab")
        reader.feed_eof()
        writer = Mock(drain=AsyncMock(), wait_closed=AsyncMock())
        out = io.StringIO()
        with patch.object(recording, "open_stream", new_callable=AsyncMock, return_value=(reader, writer)):
            with self.assertRaises(asyncio.IncompleteReadError):
                await recording.collect(out, [{"yes_token": "11"}], interval=2, samples=2)
        self.assertEqual(out.getvalue(), "")
        writer.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
