"""Save public HTTP response bodies and replay the same requests offline."""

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
    """The provider could not supply this request."""


class MissingEvidence(ValueError):
    """A required recording is missing, interrupted or corrupt."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    # Redirects would issue another HTTP request outside the attempt journal.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_request(request):
    return urllib.request.build_opener(NoRedirect()).open(request, timeout=40)


def json_bytes(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def write_atomic(path, data):
    with NamedTemporaryFile(dir=path.parent, delete=False) as output:
        output.write(data)
    Path(output.name).replace(path)


def retry_delay(attempt, retry_after):
    delay = 2 ** attempt
    if retry_after:
        if retry_after.isdigit():
            return max(delay, int(retry_after))
        try:
            return max(delay, parsedate_to_datetime(retry_after).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError):
            pass
    return delay


def fetch(request, attempt):
    """Return exact HTTP body bytes, even for HTTP errors or a truncated read."""
    raw = None
    try:
        try:
            response = open_request(request)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            attempt.update(http_status=response.status, retry_after=response.headers.get("Retry-After"),
                           content_encoding=response.headers.get("Content-Encoding"))
            raw = response.read()
    except http.client.IncompleteRead as error:
        raw = error.partial
        attempt["transport_error"] = str(error)
    except (OSError, http.client.HTTPException) as error:
        attempt["transport_error"] = str(error)
    return raw


def interpret(raw, attempt, request):
    """Use one decoder for live and replayed bodies, including provider errors."""
    status = attempt["http_status"]
    if "transport_error" in attempt:
        return None, attempt["transport_error"], True
    if not 200 <= status < 300:
        return None, f"HTTP {status} from {request.host}", status in (408, 429, 500, 502, 503, 504)
    try:
        if (attempt["content_encoding"] or "").lower() == "gzip":
            raw = gzip.decompress(raw)
        result = json.loads(raw)
    except (OSError, EOFError, ValueError) as error:
        return None, f"invalid JSON response from {request.host}: {error}", False
    if request.data is not None:
        messages = result if isinstance(result, list) else [result]
        errors = [str(item["error"]) for item in messages if isinstance(item, dict) and "error" in item]
        if errors:
            reason = "; ".join(errors)
            return None, reason, any(term in reason.lower() for term in ("429", "rate limit", "too many"))
    return result, None, False


def saved_body(directory, attempt):
    if attempt["sha256"] is None:
        if "transport_error" not in attempt:
            raise MissingEvidence(f"missing response digest in {directory}")
        return None
    path = directory / f"attempt-{attempt['attempt']:03}.body.gz"
    try:
        raw = gzip.decompress(path.read_bytes())
    except (OSError, EOFError) as error:
        raise MissingEvidence(f"unreadable saved response {path}") from error
    if hashlib.sha256(raw).hexdigest() != attempt["sha256"]:
        raise MissingEvidence(f"response digest mismatch for {path}")
    return raw


class Evidence:
    def __init__(self, directory, offline):
        self.directory = Path(directory)
        self.offline = offline
        self.network_requests = 0

    def request_json(self, url, body=None):
        request = urllib.request.Request(
            url, data=None if body is None else json_bytes(body),
            headers={"User-Agent": "onchain-arb-lesson-22", "Content-Type": "application/json",
                     "Accept-Encoding": "identity"},
        )
        identity = {"url": url, "provider": request.host, "method": request.get_method(), "body": body}
        digest = hashlib.sha256(json_bytes(identity)).hexdigest()
        directory = self.directory / "raw" / request.host / digest
        path = directory / "request.json"
        record = {"request": identity, "attempts": []}
        if path.exists():
            record = json.loads(path.read_bytes())
            if record["request"] != identity:
                raise MissingEvidence(f"request identity mismatch in {path}")
            attempts = record["attempts"]
            if attempts and attempts[-1]["complete"]:
                attempt = attempts[-1]
                result, reason, _ = interpret(saved_body(directory, attempt), attempt, request)
                if reason is None:
                    return result
                if self.offline:
                    raise Unavailable(reason)
        if self.offline:
            raise MissingEvidence(f"missing or incomplete recording for {url} in {path}")

        directory.mkdir(parents=True, exist_ok=True)
        attempts = record["attempts"]
        for retry in range(1, 6):
            attempt = {
                "attempt": len(attempts) + 1, "utc": datetime.now(timezone.utc).isoformat(),
                "http_status": None, "retry_after": None, "content_encoding": None,
                "sha256": None, "complete": False,
            }
            attempts.append(attempt)
            write_atomic(path, json_bytes(record))
            self.network_requests += 1
            raw = fetch(request, attempt)
            if raw is not None:
                filename = f"attempt-{attempt['attempt']:03}.body.gz"
                write_atomic(directory / filename, gzip.compress(raw, compresslevel=3, mtime=0))
                attempt["sha256"] = hashlib.sha256(raw).hexdigest()
            result, reason, retryable = interpret(raw, attempt, request)
            attempt["complete"] = reason is None or not retryable or retry == 5
            write_atomic(path, json_bytes(record))
            if reason is None:
                return result
            if attempt["complete"]:
                raise Unavailable(reason)
            time.sleep(retry_delay(retry, attempt["retry_after"]))
