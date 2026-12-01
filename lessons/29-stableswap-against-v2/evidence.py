"""Record and replay the public archive's HTTP bodies for pinned Ethereum reads."""

import hashlib
import json
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from tempfile import mkdtemp
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

PUBLIC_RPCS = (
    "https://eth.drpc.org",
    "https://rpc.mevblocker.io/archive",
    "https://ethereum-rpc.publicnode.com",
)
READS = {
    "eth_chainId", "net_version", "eth_getBlockByNumber", "eth_getBlockByHash",
    "eth_getBalance", "eth_getTransactionCount", "eth_getCode", "eth_getStorageAt",
    "eth_getProof", "eth_call",
}
MAX_ATTEMPTS = 5


class NoRedirects(HTTPRedirectHandler):
    # Preserve redirects as HTTP replies and keep requests on the selected provider.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class RetryableError(RuntimeError):
    pass


def retry_delay(header, attempt):
    backoff = 2 ** attempt
    if not header:
        return backoff
    try:
        seconds = int(header)
    except ValueError:
        try:
            seconds = parsedate_to_datetime(header).timestamp() - time.time()
        except (TypeError, ValueError, OverflowError):
            return backoff
    return max(backoff, seconds)


def checked_result(request, status, raw):
    method = request["method"]
    if not 200 <= status < 300:
        error = RetryableError if status == 429 or 500 <= status < 600 else RuntimeError
        raise error(f"{method}: HTTP {status}")
    reply = json.loads(raw)
    if not isinstance(reply, dict) or reply.get("jsonrpc") != "2.0":
        raise ValueError(f"{method}: invalid JSON-RPC response")
    if type(reply.get("id")) is not int or reply["id"] != request["id"]:
        raise ValueError(f"{method}: unexpected JSON-RPC response ID")
    if "error" in reply and "result" in reply:
        raise ValueError(f"{method}: response contains both result and error")
    if "error" in reply:
        error = reply["error"]
        message = str(error["message"])
        limited = error["code"] in (429, -32005) or any(
            hint in message.lower() for hint in ("rate limit", "too many requests", "http 429")
        )
        raise (RetryableError if limited else RuntimeError)(f"{method}: {message}")
    if reply.get("result") is None:
        raise ValueError(f"{method}: missing result")
    return reply["result"]


def save_record(path, record):
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    pending.replace(path)


class Evidence:
    def __init__(self, url, directory, *, offline=False):
        self.url = url.rstrip("/")
        if self.url not in PUBLIC_RPCS:
            raise ValueError("Use an account-free public archive: " + ", ".join(PUBLIC_RPCS))
        self.provider = urlsplit(self.url).hostname
        self.directory = Path(directory) / self.provider
        self.offline = offline
        self.network_requests = 0
        self.raw_paths = []

    def call(self, method, params, *, decode=None):
        if method not in READS:
            raise ValueError(f"unsupported archive read: {method}")
        request = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        key = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()
        directory = self.directory / f"{method}-{key}"
        for path in sorted(directory.glob("*/request.json"), reverse=True):
            record = json.loads(path.read_bytes())
            if record["complete"]:
                # JSON distinguishes false from 0, even where Python dict equality does not.
                if (record["provider"] != self.provider or record["url"] != self.url
                        or json.dumps(record["request"], sort_keys=True) != json.dumps(request, sort_keys=True)):
                    raise ValueError(f"saved request differs at {path}")
                result = self._replay(path, request, record["attempts"])
                try:
                    value = decode(result) if decode else result
                except (ValueError, KeyError, TypeError):
                    if self.offline:
                        raise
                    continue
                self.raw_paths.append(path.parent / record["attempts"][-1]["body"])
                return value
        if self.offline:
            raise FileNotFoundError(f"missing raw archive reply in {directory}")
        return self._fetch(directory, request, decode)

    @staticmethod
    def _replay(path, request, attempts):
        if not 1 <= len(attempts) <= MAX_ATTEMPTS:
            raise ValueError(f"invalid attempt count at {path}")
        for number, attempt in enumerate(attempts, 1):
            name = f"attempt-{number}.body"
            when = datetime.fromisoformat(attempt["utc"])
            if (attempt["number"] != number or attempt["body"] != name
                    or when.utcoffset() != timedelta(0)
                    or type(attempt["http_status"]) is not int
                    or not isinstance(attempt["retry_after"], (str, type(None)))):
                raise ValueError(f"invalid attempt {number} at {path}")
            raw = (path.parent / name).read_bytes()
            if hashlib.sha256(raw).hexdigest() != attempt["sha256"]:
                raise ValueError(f"raw reply checksum differs at {path.parent / name}")
            try:
                result = checked_result(request, attempt["http_status"], raw)
            except RetryableError:
                if number == len(attempts):
                    raise
            else:
                if number != len(attempts):
                    raise ValueError(f"unexpected retry after success at {path}")
                return result

    def _fetch(self, directory, request, decode):
        directory.mkdir(parents=True, exist_ok=True)
        # Failed runs and concurrent writers each keep their own evidence.
        exchange = Path(mkdtemp(prefix=f"{time.time_ns()}-", dir=directory))
        path = exchange / "request.json"
        record = {"url": self.url, "provider": self.provider, "request": request, "attempts": [], "complete": False}
        post = Request(self.url, json.dumps(request).encode(), headers={
            "Content-Type": "application/json", "User-Agent": "onchain-arb-lesson-29",
        })
        opener = build_opener(NoRedirects)
        for number in range(1, MAX_ATTEMPTS + 1):
            attempt = {"number": number, "utc": datetime.now(timezone.utc).isoformat(),
                       "http_status": None, "retry_after": None, "body": None}
            record["attempts"].append(attempt)
            save_record(path, record)
            self.network_requests += 1
            try:
                response = opener.open(post, timeout=45)
            except HTTPError as error:
                response = error
            except OSError as error:
                attempt["transport_error"] = type(error).__name__
                save_record(path, record)
                raise
            with response:
                attempt["http_status"] = response.status
                attempt["retry_after"] = response.headers.get("Retry-After")
                save_record(path, record)
                raw = response.read()
            name = f"attempt-{number}.body"
            (exchange / name).write_bytes(raw)
            attempt.update(body=name, sha256=hashlib.sha256(raw).hexdigest())
            save_record(path, record)
            try:
                result = checked_result(request, attempt["http_status"], raw)
            except RetryableError:
                if number == MAX_ATTEMPTS:
                    raise
                time.sleep(retry_delay(attempt["retry_after"], number))
            else:
                value = decode(result) if decode else result
                record["complete"] = True
                save_record(path, record)
                self.raw_paths.append(exchange / name)
                return value
