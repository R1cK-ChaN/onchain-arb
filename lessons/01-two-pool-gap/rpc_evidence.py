"""Record HTTP bodies and replay the checks that admitted each JSON-RPC result."""

import hashlib
import json
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from tempfile import mkdtemp
from urllib.parse import urlsplit


MAX_ATTEMPTS = 5


class RateLimited(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    # Let the caller record the 3xx body and count this single HTTP request.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_request(request, timeout):
    return urllib.request.build_opener(NoRedirect()).open(request, timeout=timeout)


def retry_delay(header, attempt, reference_time):
    delay = 2 ** (attempt - 1)
    if header:
        try:
            seconds = int(header)
        except ValueError:
            try:
                seconds = parsedate_to_datetime(header).timestamp() - reference_time
            except (TypeError, ValueError, OverflowError):
                return delay
        return max(delay, seconds)
    return delay


def checked_result(request, status, body):
    method = request["method"]
    if status == 429:
        raise RateLimited(f"{method}: HTTP 429")
    if not 200 <= status < 300:
        raise RuntimeError(f"{method}: HTTP {status}")

    reply = json.loads(body)
    reply_id = reply.get("id") if isinstance(reply, dict) else None
    if type(reply_id) is not int or reply_id != request["id"]:
        raise RuntimeError(f"{method}: expected response ID {request['id']}, got {reply_id!r}")
    if reply.get("jsonrpc") != "2.0":
        raise RuntimeError(f"{method}: invalid JSON-RPC version")
    if ("result" in reply) == ("error" in reply):
        raise RuntimeError(f"{method}: expected exactly one JSON-RPC result or error")
    if "error" in reply:
        error = reply["error"]
        if isinstance(error, dict):
            message = str(error.get("message", "")).lower()
            if error.get("code") == 429 or any(
                hint in message for hint in ("rate limit", "too many requests", "http 429")
            ):
                raise RateLimited(f"{method} failed: {error}")
        raise RuntimeError(f"{method} failed: {error}")
    return reply["result"]


def save_record(path, record):
    # The attempt directory belongs to this exchange. Publish only whole records.
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    pending.replace(path)


def replay_record(path, record):
    attempts = record["attempts"]
    if not 1 <= len(attempts) <= MAX_ATTEMPTS:
        raise ValueError(f"Invalid attempt count in {path}")
    earliest_retry = None
    for number, attempt in enumerate(attempts, 1):
        filename = f"{number}.body"
        if type(attempt["number"]) is not int or attempt["number"] != number or attempt["body"] != filename:
            raise ValueError(f"Invalid attempt {number} in {path}")
        started = datetime.fromisoformat(attempt["utc"])
        if started.tzinfo != timezone.utc:
            raise ValueError(f"Expected a UTC time for attempt {number} in {path}")
        if earliest_retry is not None and started.timestamp() < earliest_retry:
            raise ValueError(f"Retry {number} started too early in {path}")
        if type(attempt["http_status"]) is not int or not 100 <= attempt["http_status"] <= 599:
            raise ValueError(f"Invalid HTTP status in {path}")
        if attempt["retry_after"] is not None and not isinstance(attempt["retry_after"], str):
            raise ValueError(f"Invalid Retry-After in {path}")
        body = (path.parent / filename).read_bytes()
        if hashlib.sha256(body).hexdigest() != attempt["sha256"]:
            raise ValueError(f"Body digest differs for {path.parent / filename}")
        try:
            result = checked_result(record["request"], attempt["http_status"], body)
        except RateLimited:
            if number == len(attempts):
                raise
            # Only request starts are recorded. This bounds the next start
            # without assuming when the previous response actually arrived.
            start_time = started.timestamp()
            earliest_retry = start_time + retry_delay(attempt["retry_after"], number, start_time)
        else:
            if number != len(attempts):
                raise ValueError(f"Unexpected retry after success in {path}")
            return result


class Rpc:
    def __init__(self, url, cache_dir, *, offline=False):
        parts = urlsplit(url)
        if (parts.scheme not in ("http", "https") or not parts.hostname
                or parts.username is not None or parts.query or parts.fragment):
            raise ValueError("Use a public HTTP(S) RPC URL without credentials, query or fragment")
        self.url = url
        self.provider = parts.hostname
        self.endpoint_hash = hashlib.sha256(url.encode()).hexdigest()
        self.cache_dir = Path(cache_dir) / f"{self.provider}-{self.endpoint_hash}"
        self.offline = offline
        self.next_id = 1
        self.network_requests = 0

    def call(self, method, params, *, refresh=False):
        if method not in {"eth_blockNumber", "eth_chainId", "eth_getBlockByNumber", "eth_call"}:
            raise ValueError("Expected a read-only lesson RPC method")
        encoded_params = json.dumps(params, sort_keys=True)
        digest = hashlib.sha256(encoded_params.encode()).hexdigest()
        directory = self.cache_dir / f"{method}-{digest}"
        pinned = method == "eth_call" or (
            method == "eth_getBlockByNumber" and params[0].startswith("0x")
        )
        if self.offline or (pinned and not refresh):
            for path in sorted(directory.glob("*/request.json"), reverse=True):
                record = json.loads(path.read_bytes())
                if record["complete"] is False:
                    continue
                request = record["request"]
                if (record["complete"] is not True or record["provider"] != self.provider
                        or record["endpoint_hash"] != self.endpoint_hash or request["method"] != method
                        or json.dumps(request["params"], sort_keys=True) != encoded_params
                        or type(request["id"]) is not int or request["jsonrpc"] != "2.0"):
                    raise ValueError(f"Saved request does not match {method} at {path}")
                result = replay_record(path, record)
                if result is not None or self.offline:
                    return result
                break
        if self.offline:
            raise RuntimeError(f"Missing complete offline evidence for {self.provider} {method}: {directory}")
        return self._fetch(method, params, directory)

    def _fetch(self, method, params, directory):
        directory.mkdir(parents=True, exist_ok=True)
        # Keep earlier polls of a moving head, failed runs and concurrent readers.
        exchange = Path(mkdtemp(prefix=f"{time.time_ns()}-", dir=directory))
        path = exchange / "request.json"
        request = {"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params}
        self.next_id += 1
        record = {"provider": self.provider, "endpoint_hash": self.endpoint_hash,
                  "request": request, "attempts": [], "complete": False}
        post = urllib.request.Request(
            self.url, data=json.dumps(request).encode(),
            headers={"Content-Type": "application/json", "User-Agent": "onchain-arb-lesson"},
        )
        for number in range(1, MAX_ATTEMPTS + 1):
            attempt = {"number": number, "utc": datetime.now(timezone.utc).isoformat(),
                       "http_status": None, "retry_after": None, "body": None}
            record["attempts"].append(attempt)
            save_record(path, record)
            self.network_requests += 1
            try:
                response = open_request(post, timeout=20)
            except urllib.error.HTTPError as error:
                response = error
            except OSError as error:
                attempt["transport_error"] = type(error).__name__
                save_record(path, record)
                raise
            with response:
                attempt["http_status"] = response.status
                attempt["retry_after"] = response.headers.get("Retry-After")
                save_record(path, record)
                body = response.read()
            filename = f"{number}.body"
            (exchange / filename).write_bytes(body)
            attempt["body"] = filename
            attempt["sha256"] = hashlib.sha256(body).hexdigest()
            save_record(path, record)
            try:
                result = checked_result(request, attempt["http_status"], body)
            except RateLimited:
                if number == MAX_ATTEMPTS:
                    raise
                time.sleep(retry_delay(attempt["retry_after"], number, time.time()))
            else:
                record["complete"] = True
                save_record(path, record)
                return result
