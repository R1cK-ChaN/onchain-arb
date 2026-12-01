"""Rebuild one continuous stream and its batch polls from the raw evidence."""

import base64
import gzip
import json
from pathlib import Path
from urllib.error import HTTPError

from capture_evidence import FrameDecoder, handshake_headers, utc_ms, validate_handshake
from http_evidence import Evidence
from recording import WS_HOST, decode_message, numbered_poll, recording_header


def check_upgrade(record, attempt):
    if (record["host"], record["path"], record["method"]) != (WS_HOST, "/ws/market", "GET"):
        raise ValueError("Unexpected WebSocket upgrade request")
    if (record["attempt"] != attempt or record["utc"] != utc_ms(record["start_ms"])
            or record["read_ms"] < record["start_ms"]):
        raise ValueError("Invalid WebSocket attempt record")
    if "transport_error" in record:
        if record["status"] is not None or record["retry_after"] is not None or attempt >= 4:
            raise ValueError("Invalid failed WebSocket attempt")
        return False
    response = base64.b64decode(record["reply"], validate=True)
    code, headers = handshake_headers(response)
    if code != record["status"] or headers.get("Retry-After") != record["retry_after"]:
        raise ValueError("WebSocket status or Retry-After differs from reply")
    try:
        validate_handshake(WS_HOST, record["nonce"], response)
    except HTTPError as exc:
        if (exc.code != 429 and not 500 <= exc.code <= 599) or attempt >= 4:
            raise ValueError(f"WebSocket upgrade failed with {exc.code}") from exc
        return False
    return True


def stream_rows(tape, header, http):
    by_token = {m["yes_token"]: m for m in header["markets"]}
    subscription = {"type": "market", "assets_ids": list(by_token)}
    acknowledged = set()
    decoder = FrameDecoder()
    attempt = polls = 0
    upgraded = subscribed = complete = False
    start_ms = last_read = last_poll = end_ms = None
    for line in tape:
        kind, *fields = json.loads(line)
        if complete:
            raise ValueError("Data after completed capture")
        if kind == "upgrade" and not upgraded:
            attempt += 1
            upgraded = check_upgrade(fields[0], attempt)
        elif kind == "send" and upgraded:
            sent_ms, opcode, encoded = fields
            payload = base64.b64decode(encoded, validate=True)
            if not subscribed:
                if opcode != 1 or json.loads(payload) != subscription:
                    raise ValueError("WebSocket subscription differs from discovery")
                subscribed = True
            elif opcode == 1 and payload == b"PING":
                if last_read is not None and sent_ms - last_read > 25_000:
                    raise ValueError("Market stream heartbeat timed out")
            elif opcode == 10 or (opcode == 8 and end_ms is not None):
                pass
            else:
                raise ValueError("Unexpected outgoing market stream message")
        elif kind == "frame" and subscribed and end_ms is None:
            read_ms, encoded = fields
            opcode, message = decoder.feed(base64.b64decode(encoded, validate=True))
            if opcode == 1:
                last_read = read_ms
                yield from decode_message(message, by_token, acknowledged, read_ms)
        elif kind == "start" and start_ms is None and acknowledged == by_token.keys():
            start_ms, = fields
            if start_ms < last_read:
                raise ValueError("Book polling started before acknowledgement")
        elif kind == "poll" and start_ms is not None and end_ms is None:
            polls += 1
            if fields != [polls] or polls > header["samples"]:
                raise ValueError("Unexpected book poll number")
            poll = numbered_poll(http, by_token, polls)
            if poll["start_ms"] < start_ms:
                raise ValueError("Book request before polling start")
            last_poll = poll["read_ms"]
            yield poll
        elif kind == "end" and end_ms is None and start_ms is not None:
            end_ms, = fields
            if polls != header["samples"] or end_ms != last_poll or last_read <= end_ms:
                raise ValueError("Stream did not cover the last poll")
            yield {"type": "end", "start_ms": start_ms, "end_ms": end_ms}
        elif kind == "complete" and end_ms is not None:
            complete = True
        else:
            raise ValueError(f"Unexpected {kind} in stream tape")
    if not complete:
        raise ValueError("Incomplete stream tape")


def replay(directory):
    directory = Path(directory)
    settings = json.loads((directory / "settings.json").read_bytes())
    http = Evidence(directory / "http", offline=True)
    header, reply = recording_header(http, **settings)
    with gzip.open(directory / "websocket.jsonl.gz", "rt", encoding="ascii") as tape:
        normalized = [header, *stream_rows(tape, header, http)]
    return normalized, reply
