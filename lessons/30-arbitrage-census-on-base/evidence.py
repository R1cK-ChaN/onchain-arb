"""Keep exact HTTP bodies and replay the same read-only JSON-RPC batches."""

import gzip
import hashlib
import http.client
import json
import re
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit


READS = {"eth_chainId", "eth_getBlockByNumber", "eth_getBlockReceipts",
         "eth_getTransactionReceipt", "eth_call"}
ATTEMPTS = 5


class Retryable(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Preserve the redirect itself as one recorded response.
        return None


def open_request(request):
    return urllib.request.build_opener(NoRedirect()).open(request, timeout=45)


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def write_atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        pending = Path(stream.name)
        try:
            stream.write(data)
        except BaseException:
            pending.unlink(missing_ok=True)
            raise
    pending.replace(path)


def retry_delay(value, number):
    delay = 2 ** number
    if value:
        if value.isdecimal():
            return max(delay, int(value))
        try:
            return max(delay, parsedate_to_datetime(value).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError):
            pass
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
        attempt["transport_error"] = type(getattr(error, "reason", error)).__name__
        return None


def results(body, attempt, count):
    if "transport_error" in attempt:
        raise Retryable(attempt["transport_error"])
    status = attempt["http_status"]
    if not 200 <= status < 300:
        error = Retryable if status in (408, 429, 500, 502, 503, 504) else RuntimeError
        raise error(f"RPC returned HTTP {status}")
    try:
        if (attempt["content_encoding"] or "").lower() == "gzip":
            body = gzip.decompress(body)
        parsed = json.loads(body)
    except (OSError, EOFError, ValueError) as error:
        raise Retryable("unreadable RPC response") from error
    replies = parsed if isinstance(parsed, list) else [parsed]
    by_id = {}
    for reply in replies:
        if not isinstance(reply, dict):
            raise ValueError("invalid JSON-RPC reply")
        if "error" in reply:
            detail = str(reply["error"])
            if any(word in detail.lower() for word in ("429", "rate limit", "too many requests")):
                raise Retryable("RPC rate limit")
            raise RuntimeError(f"RPC error: {detail}")
        identifier = reply.get("id")
        if (reply.get("jsonrpc") != "2.0" or type(identifier) is not int
                or identifier in by_id or "result" not in reply):
            raise ValueError("incomplete or invalid JSON-RPC batch")
        by_id[identifier] = reply["result"]
    if by_id.keys() != set(range(1, count + 1)):
        raise ValueError("incomplete JSON-RPC batch")
    return [by_id[i] for i in range(1, count + 1)]


def read_attempt(directory, attempt, number):
    if attempt["number"] != number:
        raise ValueError(f"wrong attempt number in {directory}")
    if attempt["sha256"] is None:
        if "transport_error" not in attempt:
            raise ValueError(f"missing response digest in {directory}")
        return None
    path = directory / f"{number}.body.gz"
    raw = gzip.decompress(path.read_bytes())
    if hashlib.sha256(raw).hexdigest() != attempt["sha256"]:
        raise ValueError(f"raw response digest mismatch at {path}")
    return raw


def replay(path, record, count):
    attempts = record["attempts"]
    if not 1 <= len(attempts) <= ATTEMPTS:
        raise ValueError(f"invalid attempt count in {path}")
    for number, attempt in enumerate(attempts, 1):
        raw = read_attempt(path.parent, attempt, number)
        try:
            reply = results(raw, attempt, count)
        except Retryable:
            if number == len(attempts):
                raise
        else:
            if number != len(attempts) or record["outcome"] != "success":
                raise ValueError(f"unexpected successful reply in {path}")
            return reply


def pinned(method, params):
    if method == "eth_chainId":
        return False
    if method == "eth_getTransactionReceipt":
        return True
    block = params[1] if method == "eth_call" else params[0]
    if isinstance(block, dict):
        return "blockHash" in block or str(block.get("blockNumber", "")).startswith("0x")
    return block.startswith("0x")


class Rpc:
    """Store each batch by provider and request. Offline reads never open a connection."""

    def __init__(self, data_dir, url, offline=False):
        endpoint = urlsplit(url)
        if (endpoint.scheme != "https" or not re.fullmatch(r"[a-z0-9][a-z0-9.-]*[a-z0-9]", endpoint.hostname or "")
                or endpoint.username is not None
                or endpoint.password is not None or endpoint.query or endpoint.fragment
                or endpoint.path.rstrip("/") not in ("", "/base", "/eth", "/archive")):
            raise ValueError("use an account-free HTTPS RPC endpoint without credentials")
        self.url = url
        self.provider = endpoint.hostname
        self.directory = Path(data_dir) / "raw" / self.provider
        self.offline = offline
        self.network_requests = 0

    def batch(self, calls):
        if not calls or any(method not in READS for method, _ in calls):
            raise ValueError("expected a nonempty batch of supported RPC reads")
        messages = [{"jsonrpc": "2.0", "id": i, "method": method, "params": params}
                    for i, (method, params) in enumerate(calls, 1)]
        payload = messages[0] if len(messages) == 1 else messages
        identity = {"provider": self.provider, "url": self.url, "request": payload}
        directory = self.directory / hashlib.sha256(encoded(identity)).hexdigest()
        if self.offline or all(pinned(method, params) for method, params in calls):
            failure = None
            for path in sorted(directory.glob("*/request.json"), reverse=True):
                record = json.loads(path.read_bytes())
                if encoded(record["identity"]) != encoded(identity):
                    raise ValueError(f"wrong saved request at {path}")
                if record["outcome"] == "success":
                    values = replay(path, record, len(messages))
                    if all(value is not None for value in values) or self.offline:
                        return values
                    break
                if record["outcome"] == "failed" and failure is None:
                    failure = path, record
            if self.offline:
                if failure is not None:
                    return replay(*failure, len(messages))
                raise FileNotFoundError(f"missing complete RPC evidence at {directory}")
        return self._fetch(directory, identity, len(messages))

    def _fetch(self, directory, identity, count):
        directory.mkdir(parents=True, exist_ok=True)
        exchange = Path(tempfile.mkdtemp(dir=directory, prefix=f"{time.time_ns()}-"))
        path = exchange / "request.json"
        record = {"identity": identity, "outcome": "incomplete", "attempts": []}
        post = urllib.request.Request(self.url, data=encoded(identity["request"]), headers={
            "Content-Type": "application/json", "Accept-Encoding": "gzip",
            "User-Agent": "onchain-arb-lesson-30",
        })
        for number in range(1, ATTEMPTS + 1):
            time.sleep(0.3)
            attempt = {"number": number, "utc": datetime.now(timezone.utc).isoformat(),
                       "http_status": None, "retry_after": None, "content_encoding": None,
                       "sha256": None}
            record["attempts"].append(attempt)
            write_atomic(path, encoded(record))
            self.network_requests += 1
            body = fetch(post, attempt)
            if body is not None:
                write_atomic(exchange / f"{number}.body.gz", gzip.compress(body, compresslevel=1, mtime=0))
                attempt["sha256"] = hashlib.sha256(body).hexdigest()
            try:
                values = results(body, attempt, count)
            except Retryable:
                if number == ATTEMPTS:
                    record["outcome"] = "failed"
                    write_atomic(path, encoded(record))
                    raise
                write_atomic(path, encoded(record))
                time.sleep(retry_delay(attempt["retry_after"], number))
            except (ValueError, RuntimeError):
                record["outcome"] = "failed"
                write_atomic(path, encoded(record))
                raise
            else:
                record["outcome"] = "success"
                write_atomic(path, encoded(record))
                return values
