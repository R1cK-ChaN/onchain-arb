"""Record public HTTP bodies and request attempts for online and offline reads."""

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


def compact(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def atomic(path, data):
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
    Path(tmp.name).replace(path)


def delay(attempt, retry_after):
    wait = 2 ** attempt
    if retry_after:
        try:
            return max(wait, int(retry_after))
        except ValueError:
            try:
                return max(wait, parsedate_to_datetime(retry_after).timestamp() - time.time())
            except (ValueError, OverflowError, TypeError):
                pass
    return wait


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_public(request):
    return urllib.request.build_opener(NoRedirect()).open(request, timeout=25)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def decode(raw, encoding):
    if encoding == "gzip":
        raw = gzip.decompress(raw)
    elif encoding not in ("identity", None):
        raise ValueError(f"unexpected HTTP Content-Encoding {encoding}")
    return json.loads(raw, parse_float=str)


class Evidence:
    def __init__(self, directory, offline=False):
        self.directory = Path(directory)
        self.offline = offline
        self.network_requests = 0
        self.last_body = None

    def request_json(self, url, body=None, *, sample=None):
        payload = None if body is None else compact(body)
        request = urllib.request.Request(url, data=payload, headers={
            "User-Agent": "onchain-arb-lesson-32", "Accept-Encoding": "gzip",
            "Content-Type": "application/json",
        })
        identity = {"url": url, "provider": request.host, "method": request.get_method(),
                    "body": body, "sample": sample}
        directory = self.directory / "raw" / request.host / digest(compact(identity))
        journal = directory / "request.json"
        record = {"request": identity, "attempts": []}
        if journal.is_file():
            record = json.loads(journal.read_bytes())
            if record["request"] != identity:
                raise ValueError(f"request identity mismatch in {journal}")
        attempts = record["attempts"]
        for index, attempt in enumerate(attempts, 1):
            if attempt["attempt"] != index or attempt.get("read_ms", attempt["start_ms"]) < attempt["start_ms"]:
                raise ValueError(f"invalid attempt sequence or time in {journal}")
            raw = None
            if attempt.get("sha256"):
                if attempt["file"] != f"attempt-{index:03}.body.gz":
                    raise ValueError(f"invalid response file in {journal}")
                raw = gzip.decompress((directory / attempt["file"]).read_bytes())
                if digest(raw) != attempt["sha256"]:
                    raise ValueError(f"response digest mismatch in {directory}")
            if attempt.get("success"):
                if (index != len(attempts) or raw is None or attempt["http_status"] != 200
                        or "transport_error" in attempt):
                    raise ValueError(f"invalid successful response in {journal}")
                self.last_body = (directory / attempt["file"]).relative_to(self.directory).as_posix()
                return (attempts[0]["start_ms"], attempt["start_ms"], attempt["read_ms"],
                        decode(raw, attempt["content_encoding"]))
        if self.offline:
            raise ValueError(f"missing successful reply for {url} in {journal}")

        # A restarted process still owes the provider any outstanding Retry-After.
        if attempts and "retry_at_ms" in attempts[-1]:
            remaining = (attempts[-1]["retry_at_ms"] - time.time_ns() // 1_000_000) / 1000
            if remaining > 0:
                time.sleep(remaining)
        directory.mkdir(parents=True, exist_ok=True)
        for retry in range(1, 5):
            attempt = {"attempt": len(attempts) + 1,
                       "utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                       "start_ms": time.time_ns() // 1_000_000, "http_status": None,
                       "content_encoding": None, "retry_after": None, "success": False}
            attempts.append(attempt)
            atomic(journal, compact(record))
            raw = None
            self.network_requests += 1
            try:
                try:
                    response = open_public(request)
                except urllib.error.HTTPError as error:
                    response = error
                with response:
                    attempt.update(http_status=response.status,
                                   content_encoding=response.headers.get("Content-Encoding"),
                                   retry_after=response.headers.get("Retry-After"))
                    raw = response.read()
            except http.client.IncompleteRead as error:
                raw = error.partial
                attempt["transport_error"] = "IncompleteRead"
            except (OSError, http.client.HTTPException) as error:
                attempt["transport_error"] = type(error).__name__
            attempt["read_ms"] = time.time_ns() // 1_000_000
            if raw is not None:
                name = f"attempt-{attempt['attempt']:03}.body.gz"
                atomic(directory / name, gzip.compress(raw, compresslevel=1, mtime=0))
                attempt.update(file=name, sha256=digest(raw))
            status = attempt["http_status"]
            if "transport_error" not in attempt and status == 200:
                atomic(journal, compact(record))
                result = decode(raw, attempt["content_encoding"])
                attempt["success"] = True
                atomic(journal, compact(record))
                self.last_body = (directory / name).relative_to(self.directory).as_posix()
                return attempts[0]["start_ms"], attempt["start_ms"], attempt["read_ms"], result
            retryable = "transport_error" in attempt or status in (408, 429) or 500 <= status < 600
            if retryable:
                wait = delay(retry, attempt["retry_after"])
                attempt["retry_at_ms"] = attempt["read_ms"] + round(wait * 1000)
            atomic(journal, compact(record))
            if retry == 4 or not retryable:
                reason = attempt.get("transport_error") or f"HTTP {status}"
                raise OSError(f"{reason} for {url} (see {journal})")
            time.sleep(wait)
