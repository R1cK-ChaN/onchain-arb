"""Record each public book or metadata request and replay its timed response."""

import gzip
import hashlib
import json
import re
import time
import urllib.error
import urllib.request
import zlib
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPException, IncompleteRead
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from urllib.parse import parse_qsl, urlsplit


GAMMA = "gamma-api.polymarket.com"
CLOB = "clob.polymarket.com"
DATA_API = "data-api.polymarket.com"
READ_HEADERS = ("Date", "Age", "CF-Cache-Status", "Cache-Control")
MAX_ATTEMPTS = 3


class NoRedirect(urllib.request.HTTPRedirectHandler):
    # An HTTP redirect would issue an unrecorded second request.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_request(request):
    return urllib.request.build_opener(NoRedirect()).open(request, timeout=15)


def request_identity(url, payload):
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.fragment or parts.netloc not in {GAMMA, CLOB, DATA_API}:
        raise ValueError("expected a public Polymarket HTTPS route")
    fields = {name for name, _ in parse_qsl(parts.query, keep_blank_values=True, strict_parsing=True)}
    if parts.netloc == GAMMA:
        allowed = {
            "/markets": {"active", "closed", "order", "ascending", "limit", "offset",
                         "slug", "condition_ids", "clob_token_ids"},
            "/events": {"slug"},
            "/public-search": {"q", "limit_per_type", "keep_closed_markets", "page"},
        }.get(parts.path)
        if re.fullmatch(r"/markets/[0-9]+", parts.path):
            allowed = set()
        valid = payload is None and allowed is not None and fields <= allowed
    elif parts.netloc == DATA_API:
        valid = parts.path == "/v2/resolutions" and payload is None and fields == {"condition"}
    elif parts.path == "/batch-prices-history":
        valid = (not fields and isinstance(payload, dict)
                 and set(payload) == {"markets", "start_ts", "end_ts", "fidelity"}
                 and isinstance(payload["markets"], list)
                 and all(isinstance(token, str) for token in payload["markets"])
                 and all(type(payload[name]) is int for name in ("start_ts", "end_ts", "fidelity")))
    elif parts.path == "/books":
        valid = not fields and isinstance(payload, list) and all(
            isinstance(row, dict) and set(row) == {"token_id"} and isinstance(row["token_id"], str)
            for row in payload
        )
    elif parts.path == "/book":
        valid = payload is None and fields == {"token_id"}
    else:
        valid = (payload is None and not fields
                 and re.fullmatch(r"/markets/0x[0-9a-fA-F]{64}", parts.path))
    if not valid:
        raise ValueError("unexpected route or parameters for this lesson")
    return {"provider": parts.netloc, "method": "GET" if payload is None else "POST",
            "url": url, "body": payload}


def write_bytes(path, data):
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(data)
    Path(stream.name).replace(path)


def retry_delay(header, number):
    delay = 2 ** (number - 1)
    if header:
        if header.isdigit():
            return max(delay, int(header))
        try:
            return max(delay, parsedate_to_datetime(header).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError):
            pass
    return delay


def read_attempt(request, number, now_ns):
    """Read encoded bytes even for HTTP errors. Whitelist the public headers we keep."""
    attempt = {"attempt": number, "utc": datetime.now(timezone.utc).isoformat(),
               "http_status": None, "retry_after": None, "content_encoding": None,
               "http": {}, "start_ns": now_ns()}
    raw = None
    try:
        try:
            response = open_request(request)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            attempt.update(http_status=response.status, retry_after=response.headers.get("Retry-After"),
                           content_encoding=response.headers.get("Content-Encoding"))
            attempt["http"] = {name: response.headers[name] for name in READ_HEADERS
                               if name in response.headers}
            raw = response.read()
    except IncompleteRead as error:
        raw = error.partial
        attempt["transport_error"] = "incomplete HTTP body"
    except (OSError, HTTPException) as error:
        reason = getattr(error, "reason", error)
        attempt["transport_error"] = type(reason).__name__
    attempt["end_ns"] = now_ns()
    attempt["sha256"] = hashlib.sha256(raw).hexdigest() if raw is not None else None
    return raw, attempt


def interpret(raw, attempt):
    if "transport_error" in attempt:
        return None, attempt["transport_error"], True
    status = attempt["http_status"]
    if not isinstance(status, int):
        raise ValueError("missing HTTP status in saved attempt")
    if not 200 <= status < 300:
        return None, f"HTTP {status}", status == 429 or 500 <= status < 600
    try:
        encoding = (attempt["content_encoding"] or "identity").lower()
        if encoding == "gzip":
            raw = gzip.decompress(raw)
        elif encoding != "identity":
            raise ValueError("unsupported content encoding")
        return json.loads(raw), None, False
    except (OSError, EOFError, ValueError, zlib.error) as error:
        return None, f"invalid response ({type(error).__name__})", True


def body_path(directory, number):
    return directory / f"attempt-{number:03d}.body.gz"


def load_body(directory, attempt):
    digest = attempt["sha256"]
    path = body_path(directory, attempt["attempt"])
    if digest is None:
        if not attempt.get("transport_error") or path.exists():
            raise ValueError(f"missing response digest in {directory}")
        return None
    try:
        raw = gzip.decompress(path.read_bytes())
    except (EOFError, OSError, zlib.error) as error:
        raise ValueError(f"unreadable raw body {path}") from error
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"response digest differs for {path}")
    return raw


def validate_attempt(attempt, number, path):
    required = {"attempt", "utc", "start_ns", "end_ns", "http_status", "retry_after",
                "content_encoding", "http", "sha256"}
    if not required.issubset(attempt):
        raise ValueError(f"incomplete attempt {number} in {path}")
    moment = datetime.fromisoformat(attempt["utc"])
    if (attempt["attempt"] != number or moment.utcoffset() != timezone.utc.utcoffset(moment)
            or type(attempt["start_ns"]) is not int or type(attempt["end_ns"]) is not int
            or not 0 <= attempt["start_ns"] <= attempt["end_ns"]):
        raise ValueError(f"invalid attempt {number} in {path}")


class Archive:
    def __init__(self, directory, offline=False):
        self.directory = Path(directory)
        self.offline = offline
        self.used = set()
        self.lock = Lock()
        self.network_requests = 0

    def fetch(self, url, payload, now_ns, *, key):
        """A key identifies one occurrence, including concurrent follow-up reads."""
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,179}", key):
            raise ValueError("invalid request key")
        identity = request_identity(url, payload)
        directory = self.directory / identity["provider"] / key
        path = directory / "request.json"
        with self.lock:
            if path in self.used:
                raise ValueError(f"duplicate request key {key}")
            self.used.add(path)

        if path.is_file():
            record = json.loads(path.read_bytes())
            if record["request"] != identity:
                raise ValueError(f"request identity differs in {path}")
        elif self.offline:
            raise ValueError(f"missing request {path}")
        else:
            directory.mkdir(parents=True, exist_ok=True)
            record = {"request": identity, "attempts": []}

        request = urllib.request.Request(
            url, None if payload is None else json.dumps(payload).encode(),
            headers={"User-Agent": "lesson-script", "Content-Type": "application/json",
                     "Accept-Encoding": "gzip"},
        )
        attempts = record["attempts"]
        if len(attempts) > MAX_ATTEMPTS:
            raise ValueError(f"too many attempts in {path}")
        errors = []
        for number in range(1, MAX_ATTEMPTS + 1):
            saved = number <= len(attempts)
            if saved:
                attempt = attempts[number - 1]
                validate_attempt(attempt, number, path)
                raw = load_body(directory, attempt)
            elif self.offline:
                raise ValueError(f"missing attempt {number} in {path}")
            else:
                with self.lock:
                    self.network_requests += 1
                raw, attempt = read_attempt(request, number, now_ns)
                validate_attempt(attempt, number, path)
                if raw is not None:
                    write_bytes(body_path(directory, number), gzip.compress(raw, compresslevel=1, mtime=0))
                attempts.append(attempt)
                write_bytes(path, json.dumps(record, indent=2).encode() + b"\n")
            value, reason, retryable = interpret(raw, attempt)
            if reason is None or not retryable or number == MAX_ATTEMPTS:
                if len(attempts) != number:
                    raise ValueError(f"unexpected extra attempts in {path}")
                meta = {name: attempt[name] for name in ("start_ns", "end_ns", "http")}
                if errors:
                    meta["retry_errors"] = errors
                if reason is not None:
                    meta["error"] = reason
                return value, meta
            errors.append(reason)
            if not self.offline and number == len(attempts):
                time.sleep(retry_delay(attempt["retry_after"], number))

    def finish(self):
        requests = set(self.directory.glob("*/*/request.json"))
        if requests != self.used:
            raise ValueError("recorded requests differ from the requests used by this run")
