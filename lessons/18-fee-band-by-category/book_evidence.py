"""Keep and replay exact HTTP bodies for each occurrence of a public read."""

import gzip
import hashlib
import http.client
import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from tempfile import NamedTemporaryFile


class Unavailable(RuntimeError):
    """A recorded request failed at the provider or on the transport."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_request(request):
    return urllib.request.build_opener(NoRedirect()).open(request, timeout=35)


def save(path, content):
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(content)
    Path(stream.name).replace(path)


def save_json(path, value):
    save(path, (json.dumps(value, separators=(",", ":")) + "\n").encode())


def retry_delay(attempt, header, received_at=None):
    delay = 2 ** attempt
    if header:
        try:
            seconds = int(header)
        except ValueError:
            try:
                received_at = time.time() if received_at is None else received_at
                seconds = parsedate_to_datetime(header).timestamp() - received_at
            except (ValueError, TypeError, OverflowError):
                seconds = 0
        delay = max(delay, seconds)
    return delay


def read_body(request, attempt):
    try:
        try:
            response = open_request(request)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            attempt.update(http_status=response.status, retry_after=response.headers.get("Retry-After"),
                           content_encoding=response.headers.get("Content-Encoding"))
            return response.read()
    except http.client.IncompleteRead as error:
        attempt["transport_error"] = type(error).__name__
        return error.partial
    except (OSError, http.client.HTTPException) as error:
        attempt["transport_error"] = type(error).__name__
        return None


def failure(attempt):
    if "transport_error" in attempt:
        return attempt["transport_error"], True
    status = attempt["http_status"]
    if not 200 <= status < 300:
        return f"HTTP {status}", status == 429 or 500 <= status < 600
    return None, False


def decoded(raw, attempt):
    if (attempt.get("content_encoding") or "identity").lower() == "gzip":
        raw = gzip.decompress(raw)
    return json.loads(raw, parse_float=str)


class Evidence:
    def __init__(self, directory, offline=False):
        self.directory = Path(directory)
        self.offline = offline
        self.last_read_ms = None

    def request_json(self, label, url, payload=None, *, retry_failed=False):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", label):
            raise ValueError("Invalid request label")
        body = None if payload is None else json.dumps(payload, separators=(",", ":")).encode()
        request = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json",
                                         "Accept-Encoding": "gzip", "User-Agent": "onchain-arb-lesson-18"})
        identity = {"provider": request.host, "method": request.get_method(), "url": url, "body": payload}
        directory = self.directory / "raw" / request.host / label
        path = directory / "request.json"
        record = {"request": identity, "attempts": []}
        if path.is_file():
            record = json.loads(path.read_bytes())
            if identity != record["request"]:
                raise ValueError(f"Request identity differs in {path}")
            if record.get("complete"):
                _, transient = failure(record["attempts"][-1])
                if self.offline or not (retry_failed and transient):
                    return self._replay(directory, record)
        if self.offline:
            raise ValueError(f"Missing or incomplete evidence: {path}")
        directory.mkdir(parents=True, exist_ok=True)
        attempts = record["attempts"]
        if attempts and attempts[-1].get("read_ms") is not None:
            last = attempts[-1]
            received_at = last["read_ms"] / 1000
            elapsed = time.time() - received_at
            time.sleep(max(0, retry_delay(1, last["retry_after"], received_at) - elapsed))
        record["complete"] = False
        for retry in range(1, 5):
            attempt = {"attempt": len(attempts) + 1, "utc": datetime.now(timezone.utc).isoformat(),
                       "http_status": None, "retry_after": None, "sha256": None}
            attempts.append(attempt)
            save_json(path, record)
            raw = read_body(request, attempt)
            self.last_read_ms = time.time_ns() // 1_000_000
            attempt["read_ms"] = self.last_read_ms
            if raw is not None:
                save(directory / f"attempt-{attempt['attempt']:03d}.body.gz", gzip.compress(raw, 1, mtime=0))
                attempt["sha256"] = hashlib.sha256(raw).hexdigest()
            reason, retryable = failure(attempt)
            record["complete"] = not retryable or retry == 4
            save_json(path, record)
            if not reason:
                return decoded(raw, attempt)
            if record["complete"]:
                raise Unavailable(f"{request.host}: {reason}")
            time.sleep(retry_delay(retry, attempt["retry_after"]))

    def _replay(self, directory, record):
        for number, attempt in enumerate(record["attempts"], 1):
            if attempt["attempt"] != number:
                raise ValueError(f"Missing attempt in {directory}")
            raw = None
            if attempt["sha256"] is not None:
                path = directory / f"attempt-{number:03d}.body.gz"
                raw = gzip.decompress(path.read_bytes())
                if hashlib.sha256(raw).hexdigest() != attempt["sha256"]:
                    raise ValueError(f"Response digest differs in {path}")
            elif attempt.get("http_status") is not None and "transport_error" not in attempt:
                raise ValueError(f"Missing response body in {directory}")
        self.last_read_ms = attempt["read_ms"]
        reason, _ = failure(attempt)
        if reason:
            raise Unavailable(f"{record['request']['provider']}: {reason}")
        return decoded(raw, attempt)
