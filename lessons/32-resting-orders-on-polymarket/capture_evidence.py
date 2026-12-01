"""Retain incoming public market frames, local clocks and poll order in one tape."""

import base64
import gzip
import hashlib
import http.client
import io
import json
from datetime import datetime, timezone
from urllib.error import HTTPError


def utc_ms(ms):
    return datetime.fromtimestamp(ms // 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") + f".{ms % 1000:03}Z"


class StreamEvidence:
    def __init__(self, directory):
        self.directory = directory
        self.frame_ms = None

    def __enter__(self):
        self.tape = gzip.open(self.directory / "websocket.jsonl.gz", "xt", encoding="ascii", compresslevel=1)
        return self

    def __exit__(self, *exc):
        self.tape.close()

    def event(self, *fields):
        self.tape.write(json.dumps(fields, separators=(",", ":")) + "\n")

    def frame(self, frame, read_ms):
        self.frame_ms = read_ms
        self.event("frame", read_ms, base64.b64encode(frame).decode("ascii"))

    def sent(self, opcode, payload, sent_ms):
        self.event("send", sent_ms, opcode, base64.b64encode(payload).decode("ascii"))

    def handshake(self, attempt, start_ms, read_ms, nonce=None, response=None, *, error=None):
        from recording import WS_HOST

        record = dict(host=WS_HOST, method="GET", path="/ws/market", attempt=attempt,
                      start_ms=start_ms, utc=utc_ms(start_ms), read_ms=read_ms,
                      status=None, retry_after=None)
        if error is not None:
            record["transport_error"] = type(error).__name__
        else:
            code, headers = handshake_headers(response)
            record.update(status=code, retry_after=headers.get("Retry-After"), nonce=nonce,
                          reply=base64.b64encode(public_upgrade_fields(response)).decode("ascii"))
        self.event("upgrade", record)


def public_upgrade_fields(response):
    # Drop credentials and unknown extension headers, including their continuation lines.
    public = {b"upgrade", b"connection", b"sec-websocket-accept", b"retry-after", b"date",
              b"server", b"cache-control", b"content-type", b"content-encoding", b"content-length",
              b"transfer-encoding", b"vary", b"cf-ray", b"cf-cache-status", b"strict-transport-security"}
    status, *fields = response.splitlines(keepends=True)
    kept = [status]
    keep = False
    for line in fields:
        if line == b"\r\n":
            kept.append(line)
            break
        if line[:1] not in (b" ", b"\t"):
            keep = line.partition(b":")[0].lower() in public
        if keep:
            kept.append(line)
    return b"".join(kept)


def handshake_headers(response):
    status, fields = response.split(b"\r\n", 1)
    return int(status.split()[1]), http.client.parse_headers(io.BytesIO(fields))


def validate_handshake(host, nonce, response):
    code, headers = handshake_headers(response)
    if code != 101:
        raise HTTPError(host, code, "WebSocket upgrade failed", headers, None)
    magic = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
    expected = base64.b64encode(hashlib.sha1((nonce + magic).encode()).digest()).decode()
    if headers.get("Sec-WebSocket-Accept") != expected:
        raise OSError("Invalid WebSocket handshake response")


class FrameDecoder:
    """Assemble fragmented text and allow control frames between fragments."""

    def __init__(self):
        self.pending = bytearray()
        self.fragmented = False

    def check_size(self, size):
        if size + len(self.pending) > 16_000_000:
            raise ValueError("Oversized market message")

    def feed(self, raw):
        if len(raw) < 2:
            raise ValueError("Incomplete WebSocket frame header")
        first, second = raw[:2]
        if first & 112 or second & 128:
            raise ValueError("Unexpected extended or masked server frame")
        size = second & 127
        offset = 2
        if size >= 126:
            offset += 2 if size == 126 else 8
            size = int.from_bytes(raw[2:offset], "big")
        self.check_size(size)
        if len(raw) != offset + size:
            raise ValueError("Wrong length on WebSocket frame")
        opcode, body = first & 15, raw[offset:]
        if opcode == 8:
            raise ConnectionError("Public market stream closed")
        if opcode in (9, 10):
            return opcode, body
        if opcode != (0 if self.fragmented else 1):
            raise ValueError("Unexpected market frame opcode")
        self.pending.extend(body)
        self.fragmented = not first & 128
        if self.fragmented:
            return None, None
        message = bytes(self.pending)
        self.pending.clear()
        return 1, message
