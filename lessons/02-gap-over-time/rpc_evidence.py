"""Keep the provider's HTTP bodies and the request that produced each one."""

import hashlib
import json
import time
import urllib.error
import urllib.request
from email.utils import parsedate_to_datetime
from itertools import count
from pathlib import Path
from tempfile import mkdtemp
from urllib.parse import urlsplit


def retry_delay(header, backoff):
    if not header:
        return backoff
    try:
        seconds = int(header)
    except ValueError:
        try:
            seconds = parsedate_to_datetime(header).timestamp() - time.time()
        except (ValueError, TypeError, OverflowError):
            return backoff
    return max(backoff, seconds)


def is_rate_limit(error):
    if not isinstance(error, dict):
        return False
    message = str(error.get("message", "")).lower()
    return error.get("code") == 429 or any(
        hint in message for hint in ("too many requests", "rate limit", "http 429")
    )


class RetryableError(RuntimeError):
    pass


def checked_result(request, status, body):
    method = request["method"]
    if not 200 <= status < 300:
        error = RetryableError if status == 429 or status >= 500 else RuntimeError
        detail = body[:300].decode(errors="replace")
        raise error(f"{method} failed: HTTP {status} {detail}")
    reply = json.loads(body)
    reply_id = reply.get("id") if isinstance(reply, dict) else None
    if type(reply_id) is not int or reply_id != request["id"]:
        raise RuntimeError(f"{method}: expected reply id {request['id']}, got {reply_id!r}")
    if "error" in reply:
        error = RetryableError if is_rate_limit(reply["error"]) else RuntimeError
        raise error(f"{method} failed: {reply['error']}")
    return reply["result"]


def save_record(path, record):
    # Each exchange has its own directory. Readers see only complete JSON.
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    pending.replace(path)


def replay_record(path, record):
    attempts = record["attempts"]
    if not 1 <= len(attempts) <= 4:
        raise ValueError(f"Invalid attempt count in {path}")
    for number, attempt in enumerate(attempts, 1):
        filename = f"{number}.body"
        if attempt["number"] != number or attempt["body"] != filename:
            raise ValueError(f"Invalid attempt {number} in {path}")
        body = (path.parent / filename).read_bytes()
        try:
            result = checked_result(record["request"], attempt["http_status"], body)
        except RetryableError:
            if number == len(attempts):
                raise
        else:
            if number != len(attempts):
                raise ValueError(f"Unexpected retry after success in {path}")
            return result


class Rpc:
    def __init__(self, url, cache_dir=Path(__file__).resolve().with_name("data") / "rpc", *, offline=False):
        self.url = url
        self.provider = urlsplit(url).hostname
        self.endpoint_hash = hashlib.sha256(url.encode()).hexdigest()
        self.cache_dir = Path(cache_dir) / f"{self.provider}-{self.endpoint_hash}"
        self.offline = offline
        self.network_requests = 0
        self.request_ids = count(1)

    def call(self, method, params):
        # The old flat cache stored only result values. Only exchanges with
        # original HTTP bodies can supply the evidence for this replay.
        digest = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()
        directory = self.cache_dir / f"{method}-{digest}"
        pinned = method in {"eth_getLogs", "eth_call", "eth_getTransactionReceipt"} or (
            method == "eth_getBlockByNumber" and params[0].startswith("0x")
        )
        if pinned or self.offline:
            for path in sorted(directory.glob("*/request.json"), reverse=True):
                record = json.loads(path.read_bytes())
                if not record["complete"]:
                    continue
                request = record["request"]
                if (record["provider"] != self.provider or record["endpoint_hash"] != self.endpoint_hash
                        or request["method"] != method or request["params"] != params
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
        # Preserve failed and interrupted exchanges, including moving-head
        # reads. Concurrent clients cannot overwrite one another's evidence.
        exchange = Path(mkdtemp(dir=directory, prefix=f"{time.time_ns()}-"))
        path = exchange / "request.json"
        request = {"jsonrpc": "2.0", "id": next(self.request_ids), "method": method, "params": params}
        record = {"provider": self.provider, "endpoint_hash": self.endpoint_hash,
                  "request": request, "attempts": [], "complete": False}
        post = urllib.request.Request(
            self.url, data=json.dumps(request).encode(),
            headers={"Content-Type": "application/json", "User-Agent": "onchain-arb-lesson"},
        )
        for number in range(1, 5):
            attempt = {"number": number, "http_status": None, "retry_after": None, "body": None}
            record["attempts"].append(attempt)
            save_record(path, record)
            self.network_requests += 1
            try:
                response = urllib.request.urlopen(post, timeout=30)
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
            save_record(path, record)
            try:
                result = checked_result(request, attempt["http_status"], body)
            except RetryableError:
                if number == 4:
                    raise
                time.sleep(retry_delay(attempt["retry_after"], 5 * 2**(number - 1)))
            else:
                record["complete"] = True
                save_record(path, record)
                return result
