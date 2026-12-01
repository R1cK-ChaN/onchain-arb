"""Keep the exact HTTP bodies for each public read and replay them by request."""

import gzip
import hashlib
import http.client
import json
import sys
import time
import urllib.error
import urllib.request
import zlib
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from tempfile import mkdtemp
from urllib.parse import urlsplit

RPC_URL = "https://ethereum-rpc.publicnode.com"
PUBLIC_URLS = (RPC_URL, "https://rpc.mevblocker.io/archive", "https://eth.drpc.org")
READS = {
    "eth_blockNumber", "eth_chainId", "eth_getBlockByNumber",
    "eth_getBlockReceipts", "eth_getBalance", "eth_call",
}
MAX_ATTEMPTS = 4


class EvidenceError(Exception):
    """A missing or broken local record must never become a missing chain height."""


class RetryableError(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_rpc(request, timeout):
    return urllib.request.build_opener(NoRedirect).open(request, timeout=timeout)


def retry_delay(retry_after, number):
    delay = 2 ** number
    if not retry_after:
        return delay
    if retry_after.isdigit():
        return max(delay, int(retry_after))
    try:
        until = parsedate_to_datetime(retry_after)
        if until.tzinfo is None:
            until = until.replace(tzinfo=timezone.utc)
        return max(delay, until.timestamp() - time.time())
    except (ValueError, TypeError, OverflowError):
        return delay


def checked_results(calls, attempt, raw):
    if "transport_error" in attempt:
        raise RetryableError(attempt["transport_error"])
    status = attempt["http_status"]
    if not 200 <= status < 300:
        error = RetryableError if status in (408, 429) or status >= 500 else RuntimeError
        raise error(f"HTTP {status}")
    try:
        encoding = (attempt["content_encoding"] or "identity").lower()
        if encoding not in ("gzip", "identity"):
            raise ValueError(f"unexpected content encoding {encoding}")
        reply = json.loads(gzip.decompress(raw) if encoding == "gzip" else raw)
        replies = [reply] if len(calls) == 1 else reply
        if not isinstance(replies, list) or len(replies) != len(calls):
            raise ValueError("incomplete RPC batch")
        by_id = {}
        for item in replies:
            i = item["id"]
            if type(i) is not int or i in by_id or not 0 <= i < len(calls):
                raise ValueError("unexpected RPC reply ID")
            by_id[i] = item
        results = []
        for i, (method, _) in enumerate(calls):
            item = by_id[i]
            if "error" in item:
                error = item["error"]
                message = str(error).lower()
                if error.get("code") in (429, -32005) or any(
                    text in message for text in ("rate limit", "too many requests")
                ):
                    raise RetryableError(f"{method}: {error}")
                raise RuntimeError(f"{method}: {error}")
            results.append(item["result"])
        return results
    except (ValueError, KeyError, TypeError, AttributeError, OSError, EOFError, zlib.error) as exc:
        raise RetryableError(f"invalid RPC reply: {exc}") from exc


def save_record(path, record):
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    pending.replace(path)


def save_body(directory, attempt, raw):
    name = f"{attempt['number']}.body.gz"
    (directory / name).write_bytes(gzip.compress(raw, compresslevel=1, mtime=0))
    attempt.update(body=name, sha256=hashlib.sha256(raw).hexdigest())


def load_body(directory, attempt):
    name = attempt["body"]
    if name is None and "transport_error" in attempt:
        return b""
    if name != f"{attempt['number']}.body.gz":
        raise EvidenceError(f"unexpected body filename in {directory}")
    raw = gzip.decompress((directory / name).read_bytes())
    if hashlib.sha256(raw).hexdigest() != attempt["sha256"]:
        raise EvidenceError(f"body hash differs: {directory / name}")
    return raw


def replay_attempts(path, calls, record):
    attempts = record["attempts"]
    if not 1 <= len(attempts) <= MAX_ATTEMPTS:
        raise EvidenceError(f"invalid attempt count in {path}")
    for i, attempt in enumerate(attempts, 1):
        timestamp = datetime.fromisoformat(attempt["utc"])
        if attempt["number"] != i or timestamp.tzinfo != timezone.utc or "retry_after" not in attempt:
            raise EvidenceError(f"invalid attempt metadata in {path}")
        raw = load_body(path.parent, attempt)
        try:
            result = checked_results(calls, attempt, raw)
        except RetryableError as error:
            if i < len(attempts):
                continue
            if i == MAX_ATTEMPTS and record["outcome"] == "error":
                raise RuntimeError(f"RPC unavailable after four attempts: {error}") from None
        except RuntimeError:
            if i == len(attempts) and record["outcome"] == "error":
                raise
        else:
            if i == len(attempts) and record["outcome"] == "ok":
                return result
        raise EvidenceError(f"saved outcome disagrees with reply in {path}")


class Rpc:
    def __init__(self, evidence_dir, url=RPC_URL, *, offline=False):
        if url.rstrip("/") not in PUBLIC_URLS:
            raise ValueError("choose a public RPC endpoint from: " + ", ".join(PUBLIC_URLS))
        self.url = url.rstrip("/")
        self.host = urlsplit(self.url).hostname
        self.directory = Path(evidence_dir) / self.host
        self.offline = offline
        self.network_requests = 0

    def call(self, method, params):
        return self.batch([(method, params)])[0]

    def batch(self, calls):
        if not calls or any(method not in READS for method, _ in calls):
            raise ValueError("expected one or more lesson RPC reads")
        messages = [
            {"jsonrpc": "2.0", "id": i, "method": method, "params": params}
            for i, (method, params) in enumerate(calls)
        ]
        request = messages[0] if len(messages) == 1 else messages
        body = json.dumps(request, sort_keys=True, separators=(",", ":")).encode()
        directory = self.directory / hashlib.sha256(body).hexdigest()
        fresh = any(method in ("eth_chainId", "eth_blockNumber") or
                    (method == "eth_getBlockByNumber" and params[1] is False)
                    for method, params in calls)
        if self.offline or not fresh:
            for path in sorted(directory.glob("*/request.json"), reverse=True):
                try:
                    record = json.loads(path.read_bytes())
                    if (record["provider"] != self.host or record["url"] != self.url
                            or record["request"] != request):
                        raise EvidenceError(f"saved request differs: {path}")
                    outcome = record["outcome"]
                    if outcome == "pending" or (outcome == "error" and not self.offline):
                        continue
                    results = replay_attempts(path, calls, record)
                    # A provider can return null while the requested block
                    # or its receipts have not reached that node yet.
                    if not self.offline and any(value is None for value in results):
                        break
                    return results
                except (OSError, EOFError, KeyError, TypeError, ValueError, zlib.error) as exc:
                    raise EvidenceError(f"cannot replay {path}: {exc}") from exc
        if self.offline:
            raise EvidenceError(f"missing offline evidence for {calls[0][0]} in {directory}")
        return self._fetch(calls, request, body, directory)

    def _fetch(self, calls, request, body, directory):
        directory.mkdir(parents=True, exist_ok=True)
        exchange = Path(mkdtemp(prefix=f"{time.time_ns()}-", dir=directory))
        path = exchange / "request.json"
        record = {"provider": self.host, "url": self.url, "request": request,
                  "attempts": [], "outcome": "pending"}
        post = urllib.request.Request(
            self.url, data=body,
            headers={"Content-Type": "application/json", "Accept-Encoding": "gzip",
                     "User-Agent": "onchain-arb-lesson-19"},
        )
        for number in range(1, MAX_ATTEMPTS + 1):
            attempt = {"number": number, "utc": datetime.now(timezone.utc).isoformat(),
                       "http_status": None, "retry_after": None, "content_encoding": None,
                       "body": None}
            record["attempts"].append(attempt)
            save_record(path, record)
            self.network_requests += 1
            raw = None
            try:
                try:
                    response = open_rpc(post, timeout=30)
                except urllib.error.HTTPError as error:
                    response = error
                with response:
                    attempt.update(http_status=response.status,
                                   retry_after=response.headers.get("Retry-After"),
                                   content_encoding=response.headers.get("Content-Encoding"))
                    raw = response.read()
            except (OSError, http.client.HTTPException, EOFError) as exc:
                attempt["transport_error"] = type(exc).__name__
                if isinstance(exc, http.client.IncompleteRead):
                    raw = exc.partial
            if raw is not None:
                save_body(exchange, attempt, raw)
            try:
                result = checked_results(calls, attempt, raw)
            except RetryableError as error:
                if number == MAX_ATTEMPTS:
                    record["outcome"] = "error"
                    save_record(path, record)
                    raise RuntimeError(f"RPC unavailable after four attempts: {error}") from None
                save_record(path, record)
                delay = retry_delay(attempt["retry_after"], number)
                print(f"RPC: {error}; retrying in {delay}s", file=sys.stderr, flush=True)
                time.sleep(delay)
            except RuntimeError:
                record["outcome"] = "error"
                save_record(path, record)
                raise
            else:
                record["outcome"] = "ok"
                save_record(path, record)
                return result
