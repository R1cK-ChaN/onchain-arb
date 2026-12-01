"""Keep the HTTP body and request record for each attempt at a pinned read."""

import hashlib
import http.client
import json
import os
import re
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from itertools import count
from pathlib import Path
from urllib.parse import urlsplit


def retry_delay(header, fallback, received):
    if not header:
        return fallback
    try:
        seconds = int(header)
    except ValueError:
        try:
            date = parsedate_to_datetime(header)
            if date.tzinfo is None:
                date = date.replace(tzinfo=timezone.utc)
            seconds = date.timestamp() - received
        except (ValueError, TypeError, OverflowError):
            return fallback
    return max(fallback, seconds)


def rate_limited(error):
    if isinstance(error, dict):
        if error.get("code") in (429, -32005):
            return True
        error = error.get("message", "")
    return re.search(r"too many requests|rate limit|\b429\b", str(error), re.IGNORECASE) is not None


class Retryable(Exception):
    """The provider or transport allows this request to be retried."""


def results(record, body, size):
    status = record["http_status"]
    if record["transport_error"]:
        raise Retryable(record["transport_error"])
    if status in (408, 429, 500, 502, 503, 504):
        raise Retryable(f"HTTP {status}")
    if not 200 <= status < 300:
        raise RuntimeError(f"RPC returned HTTP {status} on {record['url']}")
    try:
        replies = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise Retryable(str(error)) from error
    if isinstance(replies, dict):
        replies = [replies]
    if not isinstance(replies, list) or len(replies) != size:
        raise ValueError("incomplete JSON-RPC batch")
    by_id = {}
    for item in replies:
        reply_id = item.get("id") if isinstance(item, dict) else None
        if type(reply_id) is not int or not 1 <= reply_id <= size or reply_id in by_id:
            raise ValueError("unexpected or duplicate JSON-RPC response ID")
        by_id[reply_id] = item
    errors = [item["error"] for item in replies if "error" in item]
    for error in errors:
        if not rate_limited(error):
            raise ValueError(f"RPC error: {error}")
    if errors:
        raise Retryable(str(errors[0]))
    return [by_id[i]["result"] for i in range(1, size + 1)]


def utc_now():
    return datetime.fromtimestamp(time.time(), timezone.utc).isoformat()


def utc_seconds(value):
    date = datetime.fromisoformat(value)
    if date.utcoffset() != timezone.utc.utcoffset(None):
        raise ValueError("expected a UTC attempt timestamp")
    return date.timestamp()


def fetch(request):
    """Read bytes even on HTTP errors and keep the received prefix on EOF."""
    record = {"requested_utc": utc_now(), "http_status": None, "retry_after": None, "transport_error": None}
    body = b""
    try:
        try:
            response = urllib.request.urlopen(request, timeout=45)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            record["http_status"] = response.status
            record["retry_after"] = response.headers.get("Retry-After")
            body = response.read()
    except http.client.IncompleteRead as error:
        record["transport_error"] = str(error)
        body = error.partial
    except (OSError, http.client.HTTPException) as error:
        record["transport_error"] = f"{type(error).__name__}: {error}"
    record["received_utc"] = utc_now()
    record["body_sha256"] = hashlib.sha256(body).hexdigest()
    return record, body


def save_attempt(path, record, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    # Readers see the two files together, including after an interrupted write.
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".pending-") as name:
        staging = Path(name)
        (staging / "reply.body").write_bytes(body)
        (staging / "request.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        os.rename(staging, path)


class Evidence:
    def __init__(self, root, offline):
        self.root = Path(root)
        self.offline = offline
        self.network_requests = 0

    def rpc(self, calls, url, *, group="reads"):
        messages = [{"jsonrpc": "2.0", "id": i, "method": method, "params": params}
                    for i, (method, params) in enumerate(calls, 1)]
        payload = messages[0] if len(messages) == 1 else messages
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        host = urlsplit(url).hostname
        method = messages[0]["method"]
        key = hashlib.sha256(encoded).hexdigest()
        directory = self.root / host / group / f"{method}-{key}"
        identity = {"provider_host": host, "url": url, "group": group, "request": payload}
        request = urllib.request.Request(url, data=encoded,
                                         headers={"Content-Type": "application/json", "User-Agent": "lesson35"})

        saved = sorted(int(p.name) for p in directory.glob("[0-9]*"))
        if saved != list(range(1, len(saved) + 1)):
            raise ValueError(f"missing request attempt in {directory}")
        earliest_retry = 0
        for attempt in count(1):
            path = directory / f"{attempt:04d}"
            if attempt <= len(saved):
                record = json.loads((path / "request.json").read_bytes())
                body = (path / "reply.body").read_bytes()
            else:
                if self.offline:
                    raise FileNotFoundError(f"missing {path}; run once online to complete this request")
                time.sleep(max(0.3, earliest_retry - time.time()))
                self.network_requests += 1
                arrival, body = fetch(request)
                record = {**identity, "attempt": attempt, **arrival}
                save_attempt(path, record, body)

            if record["attempt"] != attempt or any(record[k] != v for k, v in identity.items()):
                raise ValueError(f"saved request differs at {path}")
            if hashlib.sha256(body).hexdigest() != record["body_sha256"]:
                raise ValueError(f"saved body differs at {path}")
            received = utc_seconds(record["received_utc"])
            started = utc_seconds(record["requested_utc"])
            if received < started or started + 0.000001 < earliest_retry:
                raise ValueError(f"request timestamps violate retry delay at {path}")
            try:
                values = results(record, body, len(messages))
            except Retryable as error:
                if attempt >= len(saved) + 5:
                    raise RuntimeError(f"RPC retries exhausted at {path}: {error}") from error
                backoff = 2 ** min(attempt, 5)
                earliest_retry = received + retry_delay(record["retry_after"], backoff, received)
                continue
            if attempt < len(saved):
                raise ValueError(f"additional attempts after a successful request at {path}")
            return values
