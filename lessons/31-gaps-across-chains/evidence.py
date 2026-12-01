"""Record and replay the HTTP exchanges behind the lesson's read-only RPCs."""

import gzip
import hashlib
import http.client
import json
import sys
import time
import urllib.error
import urllib.request
import zlib
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from tempfile import mkdtemp
from urllib.parse import urlsplit


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


open_request = urllib.request.build_opener(NoRedirect).open
READ_METHODS = {"eth_chainId", "eth_getBlockByNumber", "eth_call"}
MAX_ATTEMPTS = 6


class RetryableError(RuntimeError):
    pass


def retry_delay(header, minimum):
    if header:
        if header.isdecimal():
            return max(minimum, int(header))
        try:
            when = parsedate_to_datetime(header)
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            return max(minimum, when.timestamp() - time.time())
        except (ValueError, TypeError, OverflowError):
            pass
    return minimum


def result_from(request, status, body):
    method = request["method"]
    if status in (408, 429, 502, 503, 504):
        raise RetryableError(f"{method} returned HTTP {status}")
    if not 200 <= status < 300:
        raise RuntimeError(f"{method} returned HTTP {status}")
    reply = json.loads(body)
    reply_id = reply.get("id") if isinstance(reply, dict) else None
    if type(reply_id) is not int or reply_id != request["id"]:
        raise ValueError(f"{method} response ID differs from request")
    if reply.get("jsonrpc") != "2.0":
        raise ValueError(f"{method} returned an invalid JSON-RPC version")
    if "error" in reply:
        error = reply["error"]
        if isinstance(error, dict):
            message = str(error.get("message", "")).lower()
            if error.get("code") in (429, -32005) or any(
                term in message for term in ("too many requests", "rate limit", "http 429")
            ):
                raise RetryableError(f"{method} rate limited")
        raise ValueError(f"{method} returned an RPC error: {error}")
    if reply.get("result") is None:
        raise ValueError(f"{method} returned no data")
    return reply["result"]


def save_record(path, record):
    # Each capture has its own directory. Only complete JSON reaches readers.
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def save_body(directory, attempt, body):
    filename = f"{attempt['number']}.body.gz"
    (directory / filename).write_bytes(gzip.compress(body, compresslevel=5, mtime=0))
    attempt.update(body=filename, sha256=hashlib.sha256(body).hexdigest())


def replay_attempts(directory, record):
    attempts = record["attempts"]
    if not 1 <= len(attempts) <= MAX_ATTEMPTS:
        raise ValueError("invalid saved attempt count")
    for number, attempt in enumerate(attempts, 1):
        stamp = datetime.fromisoformat(attempt["utc"].replace("Z", "+00:00"))
        if attempt["number"] != number or stamp.utcoffset() != timedelta(0):
            raise ValueError("invalid saved attempt number or UTC time")
        status = attempt["http_status"]
        retry_after = attempt["retry_after"]
        if retry_after is not None and not isinstance(retry_after, str):
            raise ValueError("invalid saved Retry-After")
        if status is not None and (type(status) is not int or not 100 <= status <= 599):
            raise ValueError("invalid saved HTTP status")
        body = None
        if attempt["body"] is not None:
            if attempt["body"] != f"{number}.body.gz" or status is None:
                raise ValueError("invalid saved response body reference")
            body = gzip.decompress((directory / attempt["body"]).read_bytes())
            if hashlib.sha256(body).hexdigest() != attempt["sha256"]:
                raise ValueError("saved response checksum differs")
        if "transport_error" in attempt and number < len(attempts):
            continue
        if status is None or body is None or "transport_error" in attempt:
            raise ValueError("incomplete saved HTTP response")
        try:
            result = result_from(record["request"], status, body)
        except RetryableError:
            if number == len(attempts):
                raise
        else:
            if number != len(attempts):
                raise ValueError("unexpected retry after a successful response")
            return result


class RpcEvidence:
    def __init__(self, directory, url, offline=False):
        endpoint = urlsplit(url)
        if (endpoint.scheme != "https" or not endpoint.hostname or endpoint.username is not None
                or endpoint.password is not None or endpoint.query or endpoint.fragment):
            raise ValueError("expected a public HTTPS endpoint without credentials or query")
        self.url = url
        self.host = endpoint.hostname
        self.endpoint_hash = hashlib.sha256(url.encode()).hexdigest()
        self.directory = Path(directory) / self.host
        self.offline = offline
        self.network_requests = 0

    def call(self, method, params, *, scope=None, decode=None):
        if method not in READ_METHODS:
            raise ValueError("unsupported read method")
        request = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        identity = {"provider": self.host, "endpoint_sha256": self.endpoint_hash,
                    "scope": scope, "request": request}
        encoded_identity = json.dumps(identity, sort_keys=True)
        key = hashlib.sha256(encoded_identity.encode()).hexdigest()
        directory = self.directory / f"{method}-{key}"
        for path in sorted(directory.glob("*/request.json"), reverse=True):
            try:
                record = json.loads(path.read_bytes())
                if record["complete"] is False:
                    continue
                recorded_identity = {key: record[key] for key in identity}
                if (record["complete"] is not True
                        or json.dumps(recorded_identity, sort_keys=True) != encoded_identity):
                    raise ValueError("saved request differs from requested provider or parameters")
                raw = replay_attempts(path.parent, record)
                return raw if decode is None else decode(raw)
            except (ValueError, RuntimeError, KeyError, TypeError, OSError, EOFError, zlib.error) as exc:
                if self.offline:
                    raise ValueError(f"invalid evidence in {path}: {exc}") from exc
                break
        if self.offline:
            raise RuntimeError(f"missing complete offline evidence for {method} in {directory}")
        return self._fetch(directory, identity, decode)

    def _fetch(self, directory, identity, decode):
        directory.mkdir(parents=True, exist_ok=True)
        capture = Path(mkdtemp(dir=directory, prefix=f"{time.time_ns()}-"))
        path = capture / "request.json"
        record = dict(identity, attempts=[], complete=False)
        request = identity["request"]
        post = urllib.request.Request(self.url, json.dumps(request).encode(),
                                      {"Content-Type": "application/json",
                                       "User-Agent": "onchain-arb-lesson31/1"})
        for number in range(1, MAX_ATTEMPTS + 1):
            time.sleep(0.15)
            attempt = {"number": number, "utc": datetime.now(timezone.utc).isoformat(),
                       "http_status": None, "retry_after": None, "body": None}
            record["attempts"].append(attempt)
            save_record(path, record)
            self.network_requests += 1
            try:
                try:
                    response = open_request(post, timeout=25)
                except urllib.error.HTTPError as error:
                    response = error
                with response:
                    attempt["http_status"] = response.status
                    attempt["retry_after"] = response.headers.get("Retry-After")
                    body = response.read()
            except (OSError, http.client.HTTPException) as exc:
                attempt["transport_error"] = type(exc).__name__
                if isinstance(exc, http.client.IncompleteRead):
                    save_body(capture, attempt, exc.partial)
                save_record(path, record)
                if number == MAX_ATTEMPTS:
                    raise RuntimeError(f"{self.host} {request['method']}: {type(exc).__name__}") from exc
            else:
                save_body(capture, attempt, body)
                save_record(path, record)
                try:
                    raw = result_from(request, attempt["http_status"], body)
                except RetryableError:
                    if number == MAX_ATTEMPTS:
                        raise
                else:
                    result = raw if decode is None else decode(raw)
                    record["complete"] = True
                    save_record(path, record)
                    return result
            delay = retry_delay(attempt["retry_after"], 2 ** number)
            print(f"{self.host}: retrying {request['method']} in {delay}s", file=sys.stderr)
            time.sleep(delay)
