"""Offline checks at the boundary between public data and the recording."""

import asyncio
import gzip
import io
import unittest
from unittest.mock import AsyncMock, Mock, patch
from urllib.error import HTTPError

import recording


class PublicDataTest(unittest.TestCase):
    def test_only_the_labeled_yes_token_from_the_correct_id_family_is_selected(self):
        market = {
            "id": "a", "question": "Will A happen?", "conditionId": "cond-a",
            "outcomes": '["Yes","No"]', "version": "v1", "clobTokenIds": '["11","12"]',
            "positionIds": ["21", "22"], "endDate": "1970-01-02T00:00:00Z",
            "bestBid": "0.47", "bestAsk": "0.52", "orderMinSize": "5", "volume24hr": "100",
            "active": True, "closed": False, "acceptingOrders": True, "enableOrderBook": True,
        }
        other = {**market, "version": "v2", "id": "b", "endDate": "1970-03-01T00:00:00Z"}
        markets = [
            {**market, "outcomes": '["No","Yes"]', "clobTokenIds": '["31","32"]'},
            {**market, "closed": True, "clobTokenIds": '["41","42"]'},
            market, {**market, "id": "c", "clobTokenIds": '["51","52"]'}, other,
        ]
        chosen = recording.choose(markets, count=2, checked_ms=0)
        self.assertEqual([(m["id"], m["yes_token"]) for m in chosen], [("a", "11"), ("b", "21")])

    def test_rate_limit_waits_before_reading_compressed_json(self):
        limited = HTTPError(recording.GAMMA, 429, "busy", {"Retry-After": "7"}, None)
        response = io.BytesIO(gzip.compress(b'{"price":0.123456}'))
        response.headers = {"Content-Encoding": "gzip"}
        with patch("urllib.request.urlopen", side_effect=[limited, response]) as fetch:
            with patch("time.sleep") as sleep:
                price = recording.request_json(recording.GAMMA)["price"]
        self.assertEqual(fetch.call_count, 2)
        sleep.assert_called_once_with(7)
        self.assertEqual(recording.millionths(price), 123456)
        with self.assertRaises(ValueError):
            recording.millionths("0.1234567")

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
        with patch.object(recording, "now_ms", side_effect=[100, 103]):
            with patch.object(recording, "request_json", return_value=[{**book, "asset_id": "21"}, book]):
                poll = recording.book_poll(by_token)
        self.assertEqual((poll["start_ms"], poll["read_ms"]), (100, 103))
        self.assertEqual(poll["books"], {
            "a": {"bid": 490000, "ask": 520000, "book_ms": 99, "hash": "state-a",
                  "min_size": 5_000_000},
        })


class PublicStreamTest(unittest.IsolatedAsyncioTestCase):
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
