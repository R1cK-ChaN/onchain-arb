"""Record the raw HTTP exchanges behind the pool snapshot and replay them."""

import gzip
import hashlib
import http.client
import json
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from tempfile import NamedTemporaryFile, mkdtemp
from urllib.parse import urlsplit


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Each attempt should contact exactly the provider named in the record.
        return None


def open_request(request):
    return urllib.request.build_opener(NoRedirect()).open(request, timeout=60)


def json_bytes(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_gzip(path, data):
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temporary.write(gzip.compress(data, compresslevel=3, mtime=0))
    Path(temporary.name).replace(path)


def read_gzip(path):
    try:
        return gzip.decompress(path.read_bytes())
    except (OSError, EOFError) as error:
        raise ValueError(f"Missing or unreadable evidence at {path}") from error


def retry_delay(number, retry_after):
    delay = 2**number
    if retry_after:
        if retry_after.isdecimal():
            return max(delay, int(retry_after))
        try:
            return max(delay, parsedate_to_datetime(retry_after).timestamp() - time.time())
        except (TypeError, ValueError, OverflowError):
            pass
    return delay


class RetryableError(RuntimeError):
    pass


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


def checked_result(request, attempt, raw):
    method = request["method"]
    if "transport_error" in attempt:
        raise RetryableError(f"{method}: {attempt['transport_error']}")
    status = attempt["http_status"]
    if not 200 <= status < 300:
        error = RetryableError if status in (408, 429, 500, 502, 503, 504) else RuntimeError
        raise error(f"{method}: HTTP {status}")
    if (attempt["content_encoding"] or "").lower() == "gzip":
        raw = gzip.decompress(raw)
    reply = json.loads(raw)
    reply_id = reply.get("id") if isinstance(reply, dict) else None
    if type(reply_id) is not int or reply_id != request["id"]:
        raise RuntimeError(f"{method}: JSON-RPC response ID differs from request")
    if reply.get("jsonrpc") != "2.0":
        raise RuntimeError(f"{method}: invalid JSON-RPC version")
    if "error" in reply:
        message = str(reply["error"])
        if any(term in message.lower() for term in ("rate limit", "too many requests", "429")):
            raise RetryableError(f"{method}: {message}")
        raise RuntimeError(f"{method}: {message}")
    return reply["result"]


def replay(path, request, attempts):
    if not 1 <= len(attempts) <= 6:
        raise ValueError(f"Invalid attempt count in {path}")
    for number, attempt in enumerate(attempts, 1):
        if attempt["number"] != number:
            raise ValueError(f"Unexpected attempt number in {path}")
        raw = None
        if attempt["sha256"] is not None:
            raw = read_gzip(path.with_name(f"{number}.body.gz"))
            if digest(raw) != attempt["sha256"]:
                raise ValueError(f"Response digest mismatch for attempt {number} in {path}")
        elif "transport_error" not in attempt:
            raise ValueError(f"Missing response for attempt {number} in {path}")
        try:
            result = checked_result(request, attempt, raw)
        except RetryableError:
            if number == len(attempts):
                raise
        else:
            if number != len(attempts):
                raise ValueError(f"Unexpected retry after success in {path}")
            return result


class EvidenceRpc:
    def __init__(self, url, directory, offline=False):
        endpoint = urlsplit(url)
        if (endpoint.scheme not in ("http", "https") or not endpoint.hostname
                or endpoint.hostname in (".", "..") or endpoint.username is not None
                or endpoint.password is not None or endpoint.query or endpoint.fragment):
            raise ValueError("Use a public HTTP(S) RPC endpoint without credentials or query parameters")
        self.url = url
        self.host = endpoint.hostname
        self.directory = Path(directory) / self.host
        # Distinguish paths and ports without storing a potentially sensitive URL.
        self.endpoint_sha256 = digest(url.encode())
        self.offline = offline
        self.network_requests = 0
        self.occurrences = Counter()
        self.latest_read_utc = ""

    def call(self, method, params, *, confirm_after_reads=False):
        if method not in ("eth_getBlockByNumber", "eth_call", "eth_blockNumber", "eth_chainId"):
            raise ValueError("Unsupported method for the snapshot reader")
        request = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        key = digest(json_bytes([self.endpoint_sha256, request]))
        # Opening and closing header reads have identical parameters. Keep both.
        self.occurrences[key] += 1
        identity = {"provider": self.host, "endpoint_sha256": self.endpoint_sha256,
                    "request": request, "occurrence": self.occurrences[key]}
        directory = self.directory / f"{method}-{key}-{self.occurrences[key]}"
        for path in sorted(directory.glob("*/request.json.gz"), reverse=True):
            record = json.loads(read_gzip(path))
            if any(record[field] != value for field, value in identity.items()):
                raise ValueError(f"Saved request differs from expected {method} at {path}")
            if record["complete"]:
                utc = record["attempts"][-1]["utc"]
                # A repaired batch can be newer than the old closing header,
                # even if this process resumed after the repair.
                if confirm_after_reads and utc < self.latest_read_utc:
                    continue
                result = replay(path, request, record["attempts"])
                self.latest_read_utc = max(self.latest_read_utc, utc)
                return result
        if self.offline:
            raise ValueError(f"Missing complete offline evidence for {method} in {directory}")
        directory.mkdir(parents=True, exist_ok=True)
        # Keep any incomplete capture, and let concurrent runs write independently.
        exchange = Path(mkdtemp(prefix=f"{time.time_ns()}-", dir=directory))
        path = exchange / "request.json.gz"
        record = dict(identity, complete=False, attempts=[])
        post = urllib.request.Request(self.url, data=json_bytes(request), headers={
            "Content-Type": "application/json", "Accept-Encoding": "identity",
            "User-Agent": "onchain-arb-lesson-15",
        })
        for number in range(1, 7):
            attempt = {"number": number, "utc": datetime.now(timezone.utc).isoformat(),
                       "http_status": None, "retry_after": None, "content_encoding": None,
                       "sha256": None}
            record["attempts"].append(attempt)
            write_gzip(path, json_bytes(record))
            self.network_requests += 1
            raw = fetch(post, attempt)
            if raw is not None:
                write_gzip(exchange / f"{number}.body.gz", raw)
                attempt["sha256"] = digest(raw)
            write_gzip(path, json_bytes(record))
            try:
                result = checked_result(request, attempt, raw)
            except RetryableError:
                if number == 6:
                    raise
                time.sleep(retry_delay(number, attempt["retry_after"]))
            else:
                record["complete"] = True
                write_gzip(path, json_bytes(record))
                self.latest_read_utc = max(self.latest_read_utc, attempt["utc"])
                return result
