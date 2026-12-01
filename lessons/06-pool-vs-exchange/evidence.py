"""Record HTTP response bodies and replay them against their original requests."""

import fcntl
import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPException, IncompleteRead
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # A new host or a changed POST would need its own request record.
        return None


open_request = urllib.request.build_opener(NoRedirect()).open


def request_file(url, rpc_request, data_dir):
    parsed = urlsplit(url)
    host = parsed.hostname
    if parsed.scheme not in ("http", "https") or not host or host in (".", ".."):
        raise ValueError("expected an HTTP endpoint with a provider hostname")
    identity = {"provider_host": host, "url": url}
    if rpc_request is None:
        identity.update(http_method="GET", query=parsed.query)
        name = "klines"
    else:
        name = rpc_request["method"]
        if not name.isidentifier():
            raise ValueError("invalid RPC method name")
        identity.update(http_method="POST", method=name, params=rpc_request["params"])
    key = json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
    path = Path(data_dir) / host / f"{name}-{hashlib.sha256(key).hexdigest()}" / "request.json"
    return path, identity


def save_record(path, record):
    with NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as temp:
        json.dump(record, temp, indent=2)
        temp.write("\n")
    Path(temp.name).replace(path)


def read_record(path, identity):
    if not path.exists():
        return {"request": identity, "attempts": []}
    record = json.loads(path.read_bytes())
    if record["request"] != identity:
        raise ValueError(f"request does not match {path}")
    return record


@contextmanager
def lock_request(directory):
    """Serialize writers for this request, including interrupted and parallel runs."""
    directory.mkdir(parents=True, exist_ok=True)
    fd = os.open(directory, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def retry_on_resume(url, rpc_request, *, data_dir):
    """Keep the disputed reply for offline checks and fetch it again when online."""
    path, identity = request_file(url, rpc_request, data_dir)
    with lock_request(path.parent):
        record = read_record(path, identity)
        if record["attempts"]:
            record["attempts"][-1]["retry_on_resume"] = True
            save_record(path, record)


def retry_delay(header, attempt):
    delay = 2**attempt
    if header:
        try:
            seconds = int(header)
        except ValueError:
            try:
                seconds = parsedate_to_datetime(header).timestamp() - time.time()
            except (TypeError, ValueError, OverflowError):
                return delay
        return max(delay, seconds)
    return delay


def rpc_rate_limited(error):
    if not isinstance(error, dict):
        return False
    message = str(error.get("message", "")).lower()
    return error.get("code") == 429 or any(
        hint in message for hint in ("too many requests", "rate limit", "http 429")
    )


class TemporaryFailure(RuntimeError):
    """A transport failure that can be retried after a delay."""


def checked_reply(attempt, raw, identity):
    if "transport_error" in attempt:
        raise TemporaryFailure(attempt["transport_error"])
    status = attempt["http_status"]
    if not 200 <= status < 300:
        detail = raw[:300].decode(errors="replace")
        message = f"HTTP {status} from {identity['provider_host']}: {detail}"
        if status in (408, 429) or status >= 500:
            raise TemporaryFailure(message)
        raise RuntimeError(message)
    reply = json.loads(raw)
    if identity["http_method"] == "GET":
        if not isinstance(reply, list):
            raise ValueError(f"expected a list of candles from {identity['provider_host']}")
        return reply
    method = identity["method"]
    reply_id = reply.get("id") if isinstance(reply, dict) else None
    if type(reply_id) is not int or reply_id != attempt["rpc_id"]:
        raise RuntimeError(f"{method} expected response ID {attempt['rpc_id']}, got {reply_id!r}")
    if "error" in reply:
        error = reply["error"]
        if rpc_rate_limited(error):
            raise TemporaryFailure(f"{method} failed: {error}")
        raise RuntimeError(f"{method} failed: {error}")
    if reply.get("result") is None:
        raise RuntimeError(f"{method} returned no result for {identity['params']}")
    return reply


def replay(path, record):
    attempts = record["attempts"]
    if not attempts or "sha256" not in attempts[-1]:
        raise RuntimeError(f"no complete recorded reply for {path}")
    attempt = attempts[-1]
    raw = (path.parent / f"attempt-{len(attempts):03d}.body").read_bytes()
    if hashlib.sha256(raw).hexdigest() != attempt["sha256"]:
        raise ValueError(f"response digest does not match {path}")
    return checked_reply(attempt, raw, record["request"])


def read_attempt(request, attempt):
    raw = None
    try:
        try:
            response = open_request(request, timeout=60)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            attempt["http_status"] = response.status
            attempt["retry_after"] = response.headers.get("Retry-After")
            raw = response.read()
    except (OSError, HTTPException) as error:
        if isinstance(error, IncompleteRead):
            raw = error.partial
        attempt["transport_error"] = f"{type(error).__name__}: {error}"
    return raw


def http_json(url, rpc_request=None, *, data_dir, offline=False, refresh=False):
    path, identity = request_file(url, rpc_request, data_dir)
    if offline:
        return replay(path, read_record(path, identity))

    with lock_request(path.parent):
        record = read_record(path, identity)
        attempts = record["attempts"]
        if attempts and attempts[-1].get("accepted") and not (
                refresh or attempts[-1].get("retry_on_resume")):
            return replay(path, record)

        headers = {"User-Agent": "onchain-arb-lesson", "Accept-Encoding": "identity"}
        body = None
        if rpc_request is not None:
            body = json.dumps(rpc_request).encode()
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=body, headers=headers)
        for retry in range(4):
            number = len(attempts) + 1
            attempt = {"attempt": number, "utc": datetime.now(timezone.utc).isoformat(),
                       "http_status": None, "retry_after": None}
            if rpc_request is not None:
                attempt["rpc_id"] = rpc_request["id"]
            attempts.append(attempt)
            # Reserve the attempt number before sending. A restart cannot overwrite
            # a body left behind between the HTTP read and the last metadata write.
            save_record(path, record)
            raw = read_attempt(request, attempt)
            if raw is not None:
                (path.parent / f"attempt-{number:03d}.body").write_bytes(raw)
                attempt["sha256"] = hashlib.sha256(raw).hexdigest()
            try:
                reply = checked_reply(attempt, raw, identity)
            except TemporaryFailure:
                if retry == 3:
                    raise
            else:
                attempt["accepted"] = True
                return reply
            finally:
                save_record(path, record)
            time.sleep(retry_delay(attempt["retry_after"], retry))
