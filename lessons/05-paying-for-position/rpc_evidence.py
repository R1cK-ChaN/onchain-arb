"""Record each public RPC exchange and replay the original response bytes."""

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
from tempfile import mkdtemp
from urllib.parse import urlsplit

READ_METHODS = {
    "eth_blockNumber", "eth_chainId", "eth_getBlockByNumber", "eth_getBlockReceipts", "eth_call",
}


class RetryableError(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    # A redirect would make a second HTTP request outside the journal.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def public_host(url):
    parts = urlsplit(url)
    if (parts.scheme != "https" or not re.fullmatch(r"[A-Za-z0-9.-]+", parts.netloc)
            or not parts.hostname or ".." in parts.netloc or parts.netloc.startswith(".")
            or parts.query or parts.fragment or parts.path not in ("", "/", "/archive", "/full", "/rpc")):
        raise ValueError("use a public HTTPS RPC endpoint without credentials")
    return parts.hostname


def open_request(request):
    return urllib.request.build_opener(NoRedirect()).open(request, timeout=60)


def encoded(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True).encode()


def retry_delay(header, attempt):
    delay = 2 ** attempt
    if header:
        try:
            return max(delay, int(header))
        except ValueError:
            try:
                return max(delay, parsedate_to_datetime(header).timestamp() - time.time())
            except (ValueError, TypeError, OverflowError):
                pass
    return delay


def fetch(post, attempt):
    try:
        try:
            response = open_request(post)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            attempt["http_status"] = response.status
            attempt["retry_after"] = response.headers.get("Retry-After")
            attempt["content_encoding"] = response.headers.get("Content-Encoding")
            return response.read()
    except http.client.IncompleteRead as error:
        attempt["transport_error"] = type(error).__name__
        return error.partial
    except (OSError, http.client.HTTPException) as error:
        attempt["transport_error"] = type(error).__name__
        return None


def checked_result(payload, attempt, raw):
    method = payload["method"]
    if "transport_error" in attempt:
        raise RetryableError(f"{method}: {attempt['transport_error']}")
    status = attempt["http_status"]
    if not 200 <= status < 300:
        failure = RetryableError if status in (408, 429, 500, 502, 503, 504) else RuntimeError
        raise failure(f"{method}: HTTP {status}")
    if (attempt["content_encoding"] or "").lower() == "gzip":
        raw = gzip.decompress(raw)
    reply = json.loads(raw)
    reply_id = reply.get("id") if isinstance(reply, dict) else None
    if type(reply_id) is not int or reply_id != payload["id"]:
        raise RuntimeError(f"{method}: response ID does not match request")
    if reply.get("jsonrpc") != "2.0" or ("result" in reply) == ("error" in reply):
        raise RuntimeError(f"{method}: invalid JSON-RPC response")
    if "error" in reply:
        reason = str(reply["error"])
        failure = (RetryableError if any(term in reason.lower() for term in
                                        ("429", "too many requests", "rate limit")) else RuntimeError)
        raise failure(f"{method} failed: {reason}")
    return reply["result"]


def save_record(path, record):
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(encoded(record) + b"\n")
    temporary.replace(path)


def replay_record(path, record):
    attempts = record["attempts"]
    if not 1 <= len(attempts) <= 4:
        raise ValueError(f"invalid attempt count in {path}")
    for number, attempt in enumerate(attempts, 1):
        utc = datetime.fromisoformat(attempt["utc"])
        if attempt["attempt"] != number or utc.utcoffset() != timezone.utc.utcoffset(None):
            raise ValueError(f"invalid attempt metadata in {path}")
        raw = None
        filename = f"{number}.body.gz"
        if attempt["body"] is None and "transport_error" in attempt:
            if attempt["sha256"] is not None:
                raise ValueError(f"invalid digest for a missing body in {path}")
        else:
            if attempt["body"] != filename:
                raise ValueError(f"unexpected response filename in {path}")
            raw = gzip.decompress((path.parent / filename).read_bytes())
            if hashlib.sha256(raw).hexdigest() != attempt["sha256"]:
                raise ValueError(f"response digest mismatch in {path.parent / filename}")
        try:
            result = checked_result(record["request"], attempt, raw)
        except RetryableError:
            if number == len(attempts):
                raise
        else:
            if number != len(attempts):
                raise ValueError(f"unexpected retry after success in {path}")
            return result


class Rpc:
    def __init__(self, url, directory, offline=False):
        self.provider = public_host(url)
        self.url = url
        self.directory = Path(directory)
        self.offline = offline
        self.network_requests = 0

    def call(self, method, params):
        if method not in READ_METHODS:
            raise ValueError("unsupported RPC read")
        payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        identity = {"provider_host": self.provider, "endpoint": self.url, "request": payload}
        digest = hashlib.sha256(encoded(identity)).hexdigest()
        directory = self.directory / self.provider / f"{method}-{digest}"
        moving = method == "eth_blockNumber" or (
            method == "eth_getBlockByNumber" and params[0] in ("latest", "pending", "safe", "finalized")
        )
        if self.offline or not moving:
            for path in sorted(directory.glob("*/request.json"), reverse=True):
                record = json.loads(path.read_bytes())
                # Compare the JSON types as well: a boolean id is not the integer 1.
                if encoded({k: record.get(k) for k in identity}) != encoded(identity):
                    raise ValueError(f"saved request identity mismatch in {path}")
                if record["complete"]:
                    result = replay_record(path, record)
                    if result is not None or self.offline:
                        return result
                    break
                if self.offline and record.get("failed"):
                    return replay_record(path, record)
        if self.offline:
            raise RuntimeError(f"missing complete offline evidence for {method} in {directory}")

        directory.mkdir(parents=True, exist_ok=True)
        # Keep interrupted exchanges and prior moving-head observations when resuming.
        exchange = Path(mkdtemp(dir=directory, prefix=f"{time.time_ns()}-"))
        path = exchange / "request.json"
        record = {**identity, "attempts": [], "complete": False}
        post = urllib.request.Request(self.url, data=encoded(payload), headers={
            "Content-Type": "application/json", "Accept-Encoding": "identity",
            "User-Agent": "onchain-arb-lesson-05",
        })
        for number in range(1, 5):
            attempt = {"attempt": number, "utc": datetime.now(timezone.utc).isoformat(),
                       "http_status": None, "retry_after": None, "content_encoding": None,
                       "body": None, "sha256": None}
            record["attempts"].append(attempt)
            save_record(path, record)
            self.network_requests += 1
            raw = fetch(post, attempt)
            if raw is not None:
                filename = f"{number}.body.gz"
                (exchange / filename).write_bytes(gzip.compress(raw, compresslevel=1, mtime=0))
                attempt.update(body=filename, sha256=hashlib.sha256(raw).hexdigest())
            save_record(path, record)
            try:
                result = checked_result(payload, attempt, raw)
            except RetryableError:
                if number == 4:
                    record["failed"] = True
                    save_record(path, record)
                    raise
                time.sleep(retry_delay(attempt["retry_after"], number))
            except (ValueError, RuntimeError, OSError, EOFError):
                record["failed"] = True
                save_record(path, record)
                raise
            else:
                record["complete"] = True
                save_record(path, record)
                return result
