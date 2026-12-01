"""Record anonymous public HTTP reads and decode the same bytes offline."""

import gzip
import hashlib
import http.client
import json
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from tempfile import NamedTemporaryFile


class Unavailable(RuntimeError):
    """The provider did not supply this read."""


class MissingEvidence(ValueError):
    """A required request or response is missing or damaged."""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def json_bytes(value):
    return json.dumps(value, separators=(",", ":")).encode()


def write_atomic(path, data):
    with NamedTemporaryFile(dir=path.parent, delete=False) as output:
        output.write(data)
    Path(output.name).replace(path)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    # A redirect would make a second request outside this request journal.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_request(request):
    return urllib.request.build_opener(NoRedirect()).open(request, timeout=25)


def retry_delay(header, attempt):
    delay = 2 ** min(attempt, 5)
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


def fetch(request, attempt):
    raw = None
    try:
        try:
            response = open_request(request)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            attempt.update(status=response.status, retry_after=response.headers.get("Retry-After"),
                           content_encoding=response.headers.get("Content-Encoding"))
            raw = response.read()
    except http.client.IncompleteRead as error:
        raw = error.partial
        attempt["transport_error"] = type(error).__name__
    except (OSError, http.client.HTTPException) as error:
        attempt["transport_error"] = type(error).__name__
    attempt["end"] = now()
    return raw


def decode(raw, attempt, allow_missing, host, as_bytes):
    if attempt.get("transport_error"):
        raise Unavailable(f"{host}: {attempt['transport_error']}")
    status = attempt["status"]
    if status == 404 and allow_missing:
        return None
    if status in (401, 403):
        raise Unavailable(f"{host} denied an anonymous read (HTTP {status}).")
    if not 200 <= status < 300:
        raise Unavailable(f"{host} returned HTTP {status}")
    encoding = (attempt["content_encoding"] or "identity").lower()
    if encoding == "gzip":
        raw = gzip.decompress(raw)
    elif encoding != "identity":
        raise ValueError(f"Unsupported content encoding {encoding} from {host}")
    return raw if as_bytes else json.loads(raw, parse_float=str)


def saved_body(directory, attempt):
    if attempt["sha256"] is None:
        if attempt["end"] and not attempt.get("transport_error"):
            raise MissingEvidence(f"Missing response digest in {directory}")
        return None
    path = directory / f"attempt-{attempt['attempt']:03}.body.gz"
    try:
        raw = gzip.decompress(path.read_bytes())
    except (OSError, EOFError) as error:
        raise MissingEvidence(f"Unreadable response {path}") from error
    if hashlib.sha256(raw).hexdigest() != attempt["sha256"]:
        raise MissingEvidence(f"Response digest mismatch at {path}")
    return raw


def retryable(attempt):
    return attempt.get("transport_error") or attempt["status"] in (408, 429, 500, 502, 503, 504)


class Evidence:
    def __init__(self, directory, offline=False):
        self.directory = Path(directory)
        self.offline = offline

    def read(self, url, body=None, allow_missing=False, *, slot="metadata", as_bytes=False):
        """Each book sample has its own slot even when its request is identical."""
        headers = {"User-Agent": "onchain-arb-lesson-25", "Accept-Encoding": "gzip"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, headers=headers, data=None if body is None else json_bytes(body))
        identity = {"provider": request.host, "method": request.get_method(), "url": url,
                    "body": body, "slot": slot}
        directory = self.directory / "raw" / request.host / hashlib.sha256(json_bytes(identity)).hexdigest()
        path = directory / "request.json"
        journal = {"request": identity, "attempts": []}
        if path.exists():
            journal = json.loads(path.read_bytes())
            if journal["request"] != identity:
                raise MissingEvidence(f"Request identity mismatch in {path}")
        attempts = journal["attempts"]
        for number, attempt in enumerate(attempts, 1):
            if attempt["attempt"] != number:
                raise MissingEvidence(f"Missing attempt in {path}")
            raw = saved_body(directory, attempt)
        if attempts and attempts[-1]["end"]:
            last = attempts[-1]
            if self.offline or not retryable(last):
                return {"start": attempts[0]["start"], "end": last["end"],
                        "data": decode(raw, last, allow_missing, request.host, as_bytes)}
        if self.offline:
            raise MissingEvidence(f"Missing or incomplete recording {path}")
        directory.mkdir(parents=True, exist_ok=True)
        for _ in range(4):
            if attempts and retryable(attempts[-1]):
                last = attempts[-1]
                time.sleep(retry_delay(last["retry_after"], last["attempt"]))
            attempt = {"attempt": len(attempts) + 1, "start": now(), "end": None, "status": None,
                       "retry_after": None, "content_encoding": None, "sha256": None}
            attempts.append(attempt)
            write_atomic(path, json_bytes(journal))
            raw = fetch(request, attempt)
            if raw is not None:
                output = directory / f"attempt-{attempt['attempt']:03}.body.gz"
                write_atomic(output, gzip.compress(raw, compresslevel=3, mtime=0))
                attempt["sha256"] = hashlib.sha256(raw).hexdigest()
            write_atomic(path, json_bytes(journal))
            if not retryable(attempt):
                break
        return {"start": attempts[0]["start"], "end": attempt["end"],
                "data": decode(raw, attempt, allow_missing, request.host, as_bytes)}
