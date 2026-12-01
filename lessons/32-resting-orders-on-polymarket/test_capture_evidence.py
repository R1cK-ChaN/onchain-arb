"""Hand-made public replies exercise saving, reconstruction and coverage checks."""

import asyncio
import base64
import gzip
import io
import json
import struct
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from capture_evidence import FrameDecoder, StreamEvidence
from capture_replay import check_upgrade, replay
from recording import BOOKS, DISCOVERY, collect, now_ms, open_stream
from resting_orders import main
from test_recording import open_market


def text_frame(body):
    if len(body) < 126:
        return bytes([0x81, len(body)]) + body
    return b"\x81\x7e" + struct.pack("!H", len(body)) + body


class CaptureEvidenceTest(unittest.TestCase):
    def test_capture_and_rebuild_from_raw_after_removing_both_normalized_outputs(self):
        gamma = json.dumps([{**open_market(), "endDate": "2100-01-02T00:00:00Z"}]).encode()
        book = {"asset_id": "11", "market": "cond-a", "timestamp": "1", "hash": "state",
                "min_order_size": "5", "bids": [{"price": "0.49", "size": "8"}],
                "asks": [{"price": "0.51", "size": "8"}]}
        books = json.dumps([book]).encode()
        ack = text_frame(b'[{"event_type":"book","asset_id":"11","market":"cond-a"}]')

        def emit_trade():
            trade = json.dumps({"event_type": "last_trade_price", "market": "cond-a",
                                "asset_id": "11", "price": "0.48", "size": "5", "side": "SELL",
                                "timestamp": str(now_ms()), "transaction_hash": "handmade"}).encode()
            reader.feed_data(text_frame(trade))

        async def connect(*args, **kwargs):
            nonlocal loop, reader
            loop = asyncio.get_running_loop()
            reader = asyncio.StreamReader()
            # RFC 6455 handshake example, plus a header the recorder must discard.
            reader.feed_data(b"HTTP/1.1 101 Switching Protocols\r\n"
                             b"Sec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=\r\n"
                             b"Set-Cookie: synthetic=private\r\n\r\n" + ack)
            return reader, Mock(drain=AsyncMock(), wait_closed=AsyncMock())

        polls = 0
        loop = reader = None

        def serve(request):
            nonlocal polls
            if request.full_url == DISCOVERY:
                raw = gamma
            else:
                self.assertEqual(request.full_url, BOOKS)
                self.assertEqual(json.loads(request.data), [{"token_id": "11"}])
                polls += 1
                callback = emit_trade if polls == 1 else lambda: reader.feed_data(text_frame(b"PONG"))
                loop.call_soon_threadsafe(loop.call_later, 0.1, callback)
                raw = books
            response = io.BytesIO(raw)
            response.status = 200
            response.headers = {}
            return response

        def random_bytes(size):
            return b"the sample nonce" if size == 16 else b"\0" * size

        with tempfile.TemporaryDirectory() as tmp:
            recording = Path(tmp) / "window.jsonl"
            sidecar = Path(tmp) / "window.jsonl.markets.json.gz"
            raw = Path(tmp) / "window.jsonl.raw"
            online = io.StringIO()
            with (patch("os.urandom", side_effect=random_bytes),
                  patch("http_evidence.open_public", side_effect=serve) as fetch,
                  patch("asyncio.open_connection", side_effect=connect),
                  redirect_stdout(online)):
                main(["--record", str(recording), "--markets", "1", "--samples", "2",
                      "--interval", "2", "--horizons", "1", "--fills"])
            self.assertEqual(fetch.call_count, 3)
            self.assertIn("1 markets, 2 book polls, 1 YES trade messages", online.getvalue())
            self.assertIn("a | bid |", online.getvalue())
            journals = list((raw / "http").rglob("request.json"))
            self.assertEqual(len(journals), 3)
            for path in journals:
                journal = json.loads(path.read_bytes())
                attempt, = journal["attempts"]
                body = gzip.decompress((path.parent / attempt["file"]).read_bytes())
                self.assertEqual(body, gamma if journal["request"]["method"] == "GET" else books)
            tape = raw / "websocket.jsonl.gz"
            events = list(map(json.loads, gzip.decompress(tape.read_bytes()).splitlines()))
            upgrade = events[0][1]
            self.assertEqual((upgrade["status"], upgrade["attempt"], upgrade["retry_after"]),
                             (101, 1, None))
            self.assertNotIn(b"Cookie", base64.b64decode(upgrade["reply"]))
            self.assertEqual(base64.b64decode(events[2][-1]), ack)
            original = recording.read_bytes(), sidecar.read_bytes()
            recording.unlink()
            sidecar.unlink()
            offline = io.StringIO()
            with (patch("socket.socket", side_effect=AssertionError("network access")),
                  redirect_stdout(offline)):
                main(["--offline", str(raw), "--write-recording", str(recording),
                      "--horizons", "1", "--fills"])
            self.assertEqual(online.getvalue(), offline.getvalue())
            self.assertEqual(original, (recording.read_bytes(), sidecar.read_bytes()))

            # A tape stopped after the first poll cannot complete the sample.
            cut = events.index(["poll", 1]) + 1
            tape.write_bytes(gzip.compress(b"".join(json.dumps(e).encode() + b"\n" for e in events[:cut])))
            with self.assertRaisesRegex(ValueError, "Incomplete stream"):
                replay(raw)

    def test_upgrade_records_transport_errors_and_rate_limit_before_success(self):
        reply = (b"HTTP/1.1 429 Too Many Requests\r\nRetry-After: 9\r\n"
                 b"Cache-Control: no-store\r\nContent-Length: 0\r\n\r\n")
        accepted = (b"HTTP/1.1 101 Switching Protocols\r\nSet-Cookie: synthetic=private\r\n"
                    b" more-private-data\r\n"
                    b"Sec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=\r\n\r\n")
        nonce = "dGhlIHNhbXBsZSBub25jZQ=="
        writer = Mock()
        responses = [ConnectionError("closed"), TimeoutError(),
                     (None, writer, nonce, reply), (None, writer, nonce, accepted)]

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            with (StreamEvidence(directory) as evidence,
                  patch("recording.upgrade_stream", new=AsyncMock(side_effect=responses)),
                  patch("asyncio.sleep", new_callable=AsyncMock) as sleep):
                self.assertEqual(asyncio.run(open_stream(evidence)), (None, writer))
            records = [row[1] for row in map(json.loads, gzip.decompress(
                (directory / "websocket.jsonl.gz").read_bytes()).splitlines())]
            self.assertEqual([call.args[0] for call in sleep.await_args_list], [2, 4, 9])
            self.assertEqual([r["status"] for r in records], [None, None, 429, 101])
            self.assertEqual([r.get("transport_error") for r in records[:2]],
                             ["ConnectionError", "TimeoutError"])
            self.assertEqual(base64.b64decode(records[2]["reply"]), reply)
            self.assertNotIn(b"private", base64.b64decode(records[3]["reply"]))
            for index, record in enumerate(records, 1):
                self.assertEqual(check_upgrade(record, index), index == 4)
            with self.assertRaisesRegex(ValueError, "Retry-After"):
                check_upgrade({**records[2], "retry_after": None}, 3)

    def test_disconnect_after_saved_poll_leaves_incomplete_coverage(self):
        async def run():
            reader = asyncio.StreamReader()
            writer = Mock(drain=AsyncMock(), wait_closed=AsyncMock())
            reader.feed_data(text_frame(b'{"event_type":"book","asset_id":"11","market":"cond-a"}'))

            class DisconnectAtPoll(io.StringIO):
                def write(self, text):
                    if '"type":"poll"' in text:
                        reader.feed_eof()
                    return super().write(text)

            out = DisconnectAtPoll()
            market = {"yes_token": "11", "condition_id": "cond-a", "id": "a"}
            with (patch("recording.open_stream", new=AsyncMock(return_value=(reader, writer))),
                  patch("recording.request_json", return_value=(100, 100, 101, [])),
                  self.assertRaises(asyncio.IncompleteReadError)):
                await collect(out, [market], interval=2, samples=2)
            self.assertEqual([json.loads(r)["type"] for r in out.getvalue().splitlines()], ["poll"])
            writer.close.assert_called_once()

        asyncio.run(run())

    def test_frame_replay_rejects_bad_lengths_masks_and_continuations(self):
        for frame in (b"\x81", b"\x81\x02x", b"\x81\x80", b"\x80\x01x"):
            with self.subTest(frame=frame), self.assertRaises(ValueError):
                FrameDecoder().feed(frame)


if __name__ == "__main__":
    unittest.main()
