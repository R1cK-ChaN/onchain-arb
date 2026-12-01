"""Record each public listing page and book poll, and replay its exact response."""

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
from urllib.parse import parse_qsl, urlsplit


class MissingEvidence(ValueError):
    """A requested recording is absent, incomplete, corrupt or for another request."""


class Unavailable(RuntimeError):
    """The provider did not supply a usable response."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    # An automatic redirect would issue a second, unrecorded HTTP request.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_request(request):
    return urllib.request.build_opener(NoRedirect()).open(request, timeout=30)


def retry_delay(header, attempt, received_at=None):
    delay = 2 ** min(attempt - 1, 4)
    if header:
        try:
            seconds = int(header)
        except ValueError:
            try:
                reference_time = time.time() if received_at is None else received_at
                seconds = parsedate_to_datetime(header).timestamp() - reference_time
            except (ValueError, TypeError, OverflowError):
                return delay
        delay = max(delay, seconds)
    return delay


def atomic_write(path, body):
    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(body)
    Path(temp.name).replace(path)


def request_identity(key, url, payload):
    parts = urlsplit(url)
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", key) or parts.scheme != "https" or parts.fragment:
        raise ValueError("invalid public request or occurrence key")
    if parts.netloc == "gamma-api.polymarket.com" and parts.path == "/markets" and payload is None:
        fields = {"active", "closed", "order", "ascending", "limit", "offset"}
        if any(k not in fields for k, v in parse_qsl(parts.query, keep_blank_values=True)):
            raise ValueError("unsupported listing query")
    elif parts.netloc == "clob.polymarket.com" and parts.path == "/books" and not parts.query:
        if not isinstance(payload, list) or not all(
            isinstance(row, dict) and row.keys() == {"token_id"}
            and isinstance(row["token_id"], str) and re.fullmatch(r"[0-9]+", row["token_id"])
            for row in payload
        ):
            raise ValueError("expected public book token IDs")
    else:
        raise ValueError("unsupported public market data request")
    return {"key": key, "provider": parts.netloc, "method": "GET" if payload is None else "POST",
            "path": parts.path, "query": parts.query, "body": payload}


def receive(request, attempt):
    raw = None
    try:
        try:
            response = open_request(request)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            attempt.update(http_status=response.status, retry_after=response.headers.get("Retry-After"),
                           content_encoding=response.headers.get("Content-Encoding"))
            raw = response.read()
    except http.client.IncompleteRead as error:
        raw = error.partial
        attempt["transport_error"] = type(error).__name__
    except (OSError, http.client.HTTPException) as error:
        attempt["transport_error"] = type(error).__name__
    return raw


def decode(raw, attempt):
    """Use the same failure, retry and exact-decimal rules live and offline."""
    if attempt["ended_utc"] is None:
        return None, "interrupted request", True
    if "transport_error" in attempt:
        return None, attempt["transport_error"], True
    status = attempt["http_status"]
    if not 200 <= status < 300:
        return None, f"HTTP {status}", status in (408, 429, 500, 502, 503, 504)
    try:
        if (attempt["content_encoding"] or "").lower() == "gzip":
            raw = gzip.decompress(raw)
        result = json.loads(raw, parse_float=Decimal)
        if not isinstance(result, list) or not all(isinstance(row, dict) for row in result):
            raise ValueError("expected a JSON array of objects")
    except (OSError, EOFError, ValueError) as error:
        return None, f"unusable response: {error}", False
    return result, None, False


def read_body(directory, attempt):
    if attempt["sha256"] is None:
        if attempt["ended_utc"] is None or "transport_error" in attempt:
            return None
        raise MissingEvidence(f"missing response digest in {directory}")
    path = directory / f"attempt-{attempt['attempt']:03}.body.gz"
    try:
        raw = gzip.decompress(path.read_bytes())
    except (OSError, EOFError) as error:
        raise MissingEvidence(f"unreadable response {path}") from error
    if hashlib.sha256(raw).hexdigest() != attempt["sha256"]:
        raise MissingEvidence(f"response digest mismatch for {path}")
    return raw


class Evidence:
    def __init__(self, directory, offline=False):
        self.directory = Path(directory)
        self.offline = offline
        self.network_requests = 0
        self.last_started_utc = self.last_ended_utc = None

    def request_json(self, key, url, payload=None, *, cached_only=False):
        identity = request_identity(key, url, payload)
        directory = self.directory / "raw" / identity["provider"] / key
        path = directory / "request.json"
        record = {"request": identity, "attempts": []}
        if path.is_file():
            record = json.loads(path.read_bytes())
            if record["request"] != identity:
                raise MissingEvidence(f"request identity mismatch in {path}")
        attempts = record["attempts"]
        reason = "missing request"
        for number, attempt in enumerate(attempts, 1):
            if attempt["attempt"] != number:
                raise MissingEvidence(f"unexpected attempt number in {path}")
            result, reason, _ = decode(read_body(directory, attempt), attempt)
            if reason is None:
                if number != len(attempts):
                    raise MissingEvidence(f"extra attempt after a successful response in {path}")
                self._set_times(attempts)
                return result
        if self.offline or cached_only:
            if not attempts or attempts[-1]["ended_utc"] is None:
                raise MissingEvidence(f"{reason}: {path}")
            raise Unavailable(f"{key}: {reason}")

        if attempts and attempts[-1]["http_status"] == 429:
            previous = attempts[-1]
            received_at = datetime.fromisoformat(previous["ended_utc"]).timestamp()
            delay = retry_delay(previous["retry_after"], previous["attempt"], received_at)
            remaining = received_at + delay - time.time()
            if remaining > 0:
                time.sleep(remaining)
        directory.mkdir(parents=True, exist_ok=True)
        body = json.dumps(payload).encode() if payload is not None else None
        request = urllib.request.Request(
            url, data=body, headers={"User-Agent": "lesson-script", "Content-Type": "application/json",
                                     "Accept-Encoding": "identity"},
        )
        for retry in range(4):
            attempt = {"attempt": len(attempts) + 1, "started_utc": datetime.now(timezone.utc).isoformat(),
                       "ended_utc": None, "http_status": None, "retry_after": None,
                       "content_encoding": None, "sha256": None}
            attempts.append(attempt)
            atomic_write(path, json.dumps(record, indent=2).encode())
            self.network_requests += 1
            raw = receive(request, attempt)
            attempt["ended_utc"] = datetime.now(timezone.utc).isoformat()
            if raw is not None:
                filename = f"attempt-{attempt['attempt']:03}.body.gz"
                atomic_write(directory / filename, gzip.compress(raw, compresslevel=3, mtime=0))
                attempt["sha256"] = hashlib.sha256(raw).hexdigest()
            atomic_write(path, json.dumps(record, indent=2).encode())
            result, reason, retryable = decode(raw, attempt)
            if reason is None:
                self._set_times(attempts)
                return result
            if not retryable or retry == 3:
                raise Unavailable(f"{key}: {reason}")
            time.sleep(retry_delay(attempt["retry_after"], retry + 1))

    def _set_times(self, attempts):
        self.last_started_utc = datetime.fromisoformat(attempts[0]["started_utc"])
        self.last_ended_utc = datetime.fromisoformat(attempts[-1]["ended_utc"])
