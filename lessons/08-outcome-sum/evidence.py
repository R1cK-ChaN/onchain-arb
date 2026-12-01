"""Journal the lesson's public HTTP reads and decode the same bytes on replay."""

import gzip
import hashlib
import http.client
import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal
from email.utils import parsedate_to_datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit


class Unavailable(RuntimeError):
    """The recorded provider attempt did not return usable data."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_request(request):
    return urllib.request.build_opener(NoRedirect()).open(request, timeout=45)


def utc():
    return datetime.now(timezone.utc).isoformat()


def json_bytes(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def write_atomic(path, data):
    with NamedTemporaryFile(dir=path.parent, delete=False) as output:
        output.write(data)
    Path(output.name).replace(path)


def retry_delay(header, attempt, received=None):
    delay = 2 ** attempt
    if header:
        try:
            seconds = int(header)
        except ValueError:
            try:
                seconds = parsedate_to_datetime(header).timestamp() - (time.time() if received is None else received)
            except (ValueError, TypeError, OverflowError):
                seconds = 0
        delay = max(delay, seconds)
    return delay


def fetch(request, attempt):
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


def decode(attempt, raw):
    status = attempt["http_status"]
    if "transport_error" in attempt:
        return None, attempt["transport_error"], True
    if not 200 <= status < 300:
        return None, f"HTTP {status}", status in (408, 429) or 500 <= status <= 599
    try:
        encoding = (attempt["content_encoding"] or "identity").lower()
        if encoding == "gzip":
            raw = gzip.decompress(raw)
        elif encoding != "identity":
            raise ValueError(f"unknown content encoding {encoding}")
        result = json.loads(raw, parse_float=Decimal)
    except (ValueError, OSError, EOFError) as error:
        return None, f"invalid response: {error}", False
    if isinstance(result, dict) and "jsonrpc" in result and "error" in result:
        reason = str(result["error"])
        return None, reason, any(word in reason.lower() for word in ("429", "rate limit", "too many"))
    return result, None, False


def read_body(directory, attempt):
    digest = attempt["sha256"]
    if digest is None and "transport_error" in attempt:
        return None
    path = directory / f"attempt-{attempt['attempt']:03}.body.gz"
    raw = gzip.decompress(path.read_bytes())
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"response digest mismatch in {path}")
    return raw


class Evidence:
    def __init__(self, directory, offline=False):
        self.directory = Path(directory)
        self.offline = offline
        self.network_requests = 0
        self.windows = {}

    def window(self, label, url, payload=None):
        """First attempted send to final response, for a request already decoded."""
        return self.windows[label, url, json_bytes(payload)]

    def json(self, label, url, payload=None):
        parts = urlsplit(url)
        if not re.fullmatch(r"[a-zA-Z0-9_.-]+", label) or label in {".", ".."}:
            raise ValueError("invalid request label")
        if parts.scheme != "https" or parts.netloc != parts.hostname:
            raise ValueError("expected a public HTTPS host")
        body = json_bytes(payload) if payload is not None else None
        request = urllib.request.Request(url, data=body, headers={
            "User-Agent": "onchain-arb-lesson-08", "Accept-Encoding": "gzip",
            "Content-Type": "application/json",
        })
        identity = {"provider": parts.hostname, "method": request.get_method(), "url": url,
                    "body": payload}
        directory = self.directory / "raw" / parts.hostname / label
        path = directory / "request.json"
        record = {"request": identity, "attempts": []}
        if path.is_file():
            record = json.loads(path.read_bytes())
            if record["request"] != identity:
                raise ValueError(f"request identity mismatch in {path}")
        attempts = record["attempts"]
        for number, attempt in enumerate(attempts, 1):
            if attempt["attempt"] != number:
                raise ValueError(f"attempt numbering mismatch in {path}")
            if attempt["end_utc"] is None:
                continue  # Process stopped after journaling the outbound request.
            result, error, retryable = decode(attempt, read_body(directory, attempt))
            if error is None:
                if number != len(attempts):
                    raise ValueError(f"unexpected attempts after success in {path}")
                self.windows[label, url, json_bytes(payload)] = attempts[0]["utc"], attempt["end_utc"]
                return result
            if number == len(attempts):
                if self.offline:
                    raise Unavailable(f"{label}: {error}")
                if retryable:
                    received = datetime.fromisoformat(attempt["end_utc"]).timestamp()
                    deadline = received + retry_delay(attempt["retry_after"], min(number, 4), received)
                    remaining = deadline - time.time()
                    if remaining > 0:
                        time.sleep(remaining)
        if self.offline:
            raise FileNotFoundError(f"missing or incomplete evidence in {path}")

        directory.mkdir(parents=True, exist_ok=True)
        for retry in range(1, 5):
            attempt = {"attempt": len(attempts) + 1, "utc": utc(), "end_utc": None,
                       "http_status": None, "retry_after": None, "content_encoding": None,
                       "sha256": None}
            attempts.append(attempt)
            write_atomic(path, json_bytes(record))
            self.network_requests += 1
            raw = fetch(request, attempt)
            attempt["end_utc"] = utc()
            if raw is not None:
                attempt["sha256"] = hashlib.sha256(raw).hexdigest()
                file = directory / f"attempt-{attempt['attempt']:03}.body.gz"
                write_atomic(file, gzip.compress(raw, compresslevel=1, mtime=0))
            write_atomic(path, json_bytes(record))
            result, error, retryable = decode(attempt, raw)
            if error is None:
                self.windows[label, url, json_bytes(payload)] = attempts[0]["utc"], attempt["end_utc"]
                return result
            if not retryable or retry == 4:
                raise Unavailable(f"{label}: {error}")
            time.sleep(retry_delay(attempt["retry_after"], retry))
