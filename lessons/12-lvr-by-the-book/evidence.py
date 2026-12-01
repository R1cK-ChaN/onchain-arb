"""Record each public HTTP request and replay its original response body."""

import hashlib
import http.client
import json
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit


class MissingEvidence(RuntimeError):
    """No completed attempt is available for this exact request."""


class ProviderError(RuntimeError):
    """The provider returned an HTTP error or the transfer failed."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Expose redirects as HTTP replies instead of silently making another request."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


open_request = urllib.request.build_opener(NoRedirect).open


def retry_delay(header, attempt):
    delay = 2 ** (attempt + 1)
    if header:
        try:
            seconds = int(header)
        except ValueError:
            try:
                seconds = parsedate_to_datetime(header).timestamp() - time.time()
            except (ValueError, TypeError, OverflowError):
                return delay
        delay = max(delay, seconds)
    return delay


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def save(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
    Path(tmp.name).replace(path)


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def read_attempt(directory):
    path = directory / "attempt.json"
    if not path.is_file():  # The process may have stopped after reserving an attempt number.
        return None, None
    record = json.loads(path.read_bytes())
    if not record["complete"]:
        return None, None
    if record["attempt"] != int(directory.name):
        raise RuntimeError(f"wrong attempt number in {path}")
    body = None
    if record["sha256"] is not None:
        body = (directory / "reply.body").read_bytes()
        if (len(body) != record["size_bytes"]
                or hashlib.sha256(body).hexdigest() != record["sha256"]):
            raise RuntimeError(f"response body differs from its receipt in {directory}")
    if record["error"] is None and (body is None or not 200 <= record["http_status"] < 300):
        raise RuntimeError(f"incomplete HTTP evidence in {directory}")
    return record, body


def reusable(payload, body):
    """A later online run can retry an HTTP 200 containing a JSON-RPC refusal."""
    if not isinstance(payload, dict) or "jsonrpc" not in payload:
        return True
    try:
        reply = json.loads(body)
    except (ValueError, UnicodeError):
        return False
    return isinstance(reply, dict) and "result" in reply and "error" not in reply


class Evidence:
    def __init__(self, data_dir, *, offline=False):
        self.root = Path(data_dir) / "raw"
        self.offline = offline
        self.network_attempts = 0

    def read(self, url, payload=None):
        host = urlsplit(url).hostname
        method = "GET" if payload is None else "POST"
        description = {"provider_host": host, "method": method, "url": url, "payload": payload}
        identity = json_bytes(description)
        directory = self.root / host / hashlib.sha256(identity).hexdigest()
        request_file = directory / "request.json"
        if request_file.is_file():
            if request_file.read_bytes() != identity:
                raise RuntimeError(f"request does not match {request_file}")
        elif not self.offline:
            directory.mkdir(parents=True, exist_ok=True)
            save(request_file, identity)
        else:
            raise MissingEvidence(f"missing request evidence at {request_file}")

        attempts = sorted((p for p in directory.iterdir() if p.name.isdecimal()),
                          key=lambda p: int(p.name))
        latest = latest_body = None
        for attempt in attempts:
            record, body = read_attempt(attempt)
            if record is not None:
                latest, latest_body = record, body
        if latest is not None:
            if latest["error"] is None:
                if self.offline or reusable(payload, latest_body):
                    return latest_body
            elif self.offline:
                raise ProviderError(latest["error"], latest["http_status"])
        if self.offline:
            raise MissingEvidence(f"no completed attempt at {directory}")

        # A stopped process may have left during the sleep following a 429.
        if latest is not None and latest.get("retry_not_before_utc"):
            remaining = datetime.fromisoformat(latest["retry_not_before_utc"]).timestamp() - time.time()
            if remaining > 0:
                time.sleep(remaining)

        request = urllib.request.Request(
            url, data=None if payload is None else json_bytes(payload),
            headers={"Content-Type": "application/json", "User-Agent": "onchain-arb-lesson"},
        )
        number = int(attempts[-1].name) if attempts else 0
        for retry in range(6):
            while True:
                number += 1
                target = directory / f"{number:04d}"
                try:
                    target.mkdir()
                    break
                except FileExistsError:
                    continue
            record, body = self._fetch(target, number, request, retry)
            if record["error"] is None:
                return body
            status = record["http_status"]
            if retry == 5 or (status is not None and 300 <= status < 500 and status != 429):
                raise ProviderError(record["error"], status)
            time.sleep(retry_delay(record["retry_after"], retry))

    def _fetch(self, directory, number, request, retry):
        path = directory / "attempt.json"
        record = {"attempt": number, "requested_at_utc": utc_now(), "complete": False,
                  "http_status": None, "retry_after": None, "size_bytes": None,
                  "sha256": None, "error": None}
        save(path, json_bytes(record))
        self.network_attempts += 1
        body = None
        try:
            try:
                response = open_request(request, timeout=60)
            except urllib.error.HTTPError as error:
                response = error  # Its headers and body are evidence too.
            with response:
                status = response.status
                record["http_status"] = status
                record["retry_after"] = response.headers.get("Retry-After")
                if not 200 <= status < 300:
                    record["error"] = f"HTTP {status} reading {request.full_url}"
                body = response.read()
        except (OSError, http.client.HTTPException) as error:
            if isinstance(error, http.client.IncompleteRead):
                body = error.partial
            record["error"] = f"could not read {request.full_url}: {error}"

        if body is not None:
            save(directory / "reply.body", body)
            record["size_bytes"] = len(body)
            record["sha256"] = hashlib.sha256(body).hexdigest()
        if record["http_status"] == 429:
            deadline = time.time() + retry_delay(record["retry_after"], retry)
            record["retry_not_before_utc"] = datetime.fromtimestamp(deadline, timezone.utc).isoformat()
        record["complete"] = True
        save(path, json_bytes(record))
        return record, body
