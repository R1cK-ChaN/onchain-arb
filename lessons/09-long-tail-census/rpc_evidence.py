"""Capture and replay the HTTP exchanges used by the census."""

import gzip
import hashlib
import http.client
import json
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from itertools import count
from pathlib import Path
from tempfile import mkdtemp
from urllib.parse import urlsplit


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # An automatic redirect would make an unrecorded second request.
        return None


def open_request(request):
    return urllib.request.build_opener(NoRedirect()).open(request, timeout=60)


def retry_delay(header, fallback):
    if not header:
        return fallback
    try:
        seconds = int(header)
    except ValueError:
        try:
            seconds = parsedate_to_datetime(header).timestamp() - time.time()
        except (TypeError, ValueError, OverflowError):
            return fallback
    return max(fallback, seconds)


def is_rate_limit(error):
    if not isinstance(error, dict):
        return False
    message = str(error.get("message", "")).lower()
    return error.get("code") == 429 or any(hint in message for hint in ("429", "too many requests", "rate limit"))


def json_bytes(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True).encode()


def save_bytes(path, body):
    # Each new exchange has its own directory and a single writer.
    pending = path.with_suffix(".pending")
    pending.write_bytes(gzip.compress(body, compresslevel=4, mtime=0))
    pending.replace(path)


class RetryableError(RuntimeError):
    pass


def checked_result(request, attempt, raw):
    """Apply the same transport, HTTP and JSON-RPC checks in both modes."""
    method = request["method"]
    if "transport_error" in attempt:
        raise RetryableError(f"{method} failed: {attempt['transport_error']}")
    status = attempt["http_status"]
    if not 200 <= status < 300:
        error = RetryableError if status in (408, 429) or status >= 500 else RuntimeError
        raise error(f"{method} failed: HTTP {status}")
    encoding = (attempt["content_encoding"] or "identity").lower()
    if encoding == "gzip":
        raw = gzip.decompress(raw)
    elif encoding != "identity":
        raise ValueError(f"{method}: unsupported HTTP content encoding")
    reply = json.loads(raw)
    if not isinstance(reply, dict) or type(reply.get("id")) is not int or reply["id"] != request["id"]:
        raise RuntimeError(f"{method} failed: expected JSON-RPC id {request['id']}")
    if reply.get("jsonrpc") != "2.0" or ("result" in reply) == ("error" in reply):
        raise RuntimeError(f"{method} failed: invalid JSON-RPC envelope")
    if "error" in reply:
        error = RetryableError if is_rate_limit(reply["error"]) else RuntimeError
        raise error(f"{method} failed: {reply['error']}")
    if reply["result"] is None:
        # A provider can answer null for a block it cannot serve yet. Keep the
        # exchange but let a resumed census try again.
        raise RuntimeError(f"{method} failed: provider returned null")
    return reply["result"]


def fetch(post, attempt):
    try:
        try:
            response = open_request(post)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            attempt.update(
                http_status=response.status,
                retry_after=response.headers.get("Retry-After"),
                content_encoding=response.headers.get("Content-Encoding"),
            )
            return response.read()
    except http.client.IncompleteRead as error:
        attempt["transport_error"] = type(error).__name__
        return error.partial
    except (OSError, http.client.HTTPException) as error:
        # A transport exception may include the full proxy URL in its text.
        attempt["transport_error"] = type(error).__name__
        return None


def replay(directory, record):
    attempts = record["attempts"]
    if not 1 <= len(attempts) <= 6:
        raise ValueError(f"Invalid saved attempt count in {directory}")
    for number, attempt in enumerate(attempts, 1):
        if attempt["number"] != number:
            raise ValueError(f"Invalid saved attempt number in {directory}")
        utc = datetime.fromisoformat(attempt["utc"])
        if utc.utcoffset() != timezone.utc.utcoffset(None):
            raise ValueError(f"Invalid UTC time in {directory}")
        if attempt["retry_after"] is not None and not isinstance(attempt["retry_after"], str):
            raise ValueError(f"Invalid saved Retry-After in {directory}")
        raw = None
        if attempt["sha256"] is not None:
            raw = gzip.decompress((directory / f"{number}.body.gz").read_bytes())
            if hashlib.sha256(raw).hexdigest() != attempt["sha256"]:
                raise ValueError(f"Response digest mismatch in {directory}")
        elif "transport_error" not in attempt:
            raise ValueError(f"Missing response in {directory}")
        try:
            result = checked_result(record["request"], attempt, raw)
        except RetryableError:
            if number == len(attempts):
                raise
        else:
            if number != len(attempts):
                raise ValueError(f"Unexpected retry after success in {directory}")
            return result


class RpcEvidence:
    def __init__(self, url, evidence_dir, offline=False):
        endpoint = urlsplit(url)
        if (endpoint.scheme not in ("http", "https") or not endpoint.hostname or
                endpoint.username is not None or endpoint.password is not None or endpoint.query or endpoint.fragment):
            raise ValueError("Use a public HTTP(S) RPC URL without credentials or query parameters")
        self.url = url
        self.provider = endpoint.hostname
        # The fingerprint distinguishes URL paths/ports without recording them.
        self.endpoint_hash = hashlib.sha256(url.encode()).hexdigest()
        self.directory = Path(evidence_dir) / f"{self.provider}-{self.endpoint_hash}"
        self.offline = offline
        self.network_requests = 0
        self.request_ids = count(1)

    def call(self, method, params):
        if method not in ("eth_call", "eth_getBlockByNumber", "eth_blockNumber", "eth_chainId"):
            raise ValueError("Unsupported census RPC method")
        digest = hashlib.sha256(json_bytes(params)).hexdigest()
        directory = self.directory / f"{method}-{digest}"
        pinned = method == "eth_chainId" or (method == "eth_getBlockByNumber" and params[0].startswith("0x")) or (
            method == "eth_call" and isinstance(params[-1], dict) and "blockHash" in params[-1]
        )
        if self.offline or pinned:
            for path in sorted(directory.glob("*/request.json.gz"), reverse=True):
                record = json.loads(gzip.decompress(path.read_bytes()))
                if not record["complete"]:
                    continue
                request = record["request"]
                if (record["provider"] != self.provider or record["endpoint_hash"] != self.endpoint_hash
                        or request["method"] != method or request["params"] != params
                        or type(request["id"]) is not int or request["jsonrpc"] != "2.0"):
                    raise ValueError(f"Saved request mismatch at {path}")
                return replay(path.parent, record)
        if self.offline:
            raise RuntimeError(f"Missing complete offline evidence for {method} in {directory}")
        directory.mkdir(parents=True, exist_ok=True)
        exchange = Path(mkdtemp(dir=directory, prefix=f"{time.time_ns()}-"))
        record_path = exchange / "request.json.gz"
        request = {"jsonrpc": "2.0", "id": next(self.request_ids), "method": method, "params": params}
        record = {"provider": self.provider, "endpoint_hash": self.endpoint_hash,
                  "request": request, "attempts": [], "complete": False}
        post = urllib.request.Request(
            self.url, data=json_bytes(request),
            headers={"Content-Type": "application/json", "Accept-Encoding": "identity", "User-Agent": "lesson-script"},
        )
        for number in range(1, 7):
            attempt = {"number": number, "utc": datetime.now(timezone.utc).isoformat(),
                       "http_status": None, "retry_after": None, "content_encoding": None, "sha256": None}
            record["attempts"].append(attempt)
            save_bytes(record_path, json_bytes(record))
            self.network_requests += 1
            raw = fetch(post, attempt)
            if raw is not None:
                save_bytes(exchange / f"{number}.body.gz", raw)
                attempt["sha256"] = hashlib.sha256(raw).hexdigest()
            save_bytes(record_path, json_bytes(record))
            try:
                result = checked_result(request, attempt, raw)
            except RetryableError:
                if number == 6:
                    raise
                time.sleep(retry_delay(attempt["retry_after"], 5 * number))
            else:
                record["complete"] = True
                save_bytes(record_path, json_bytes(record))
                return result
