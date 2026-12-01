"""Record each public Base RPC exchange and replay the original response bytes."""

import gzip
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


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # A redirected request would have a different provider from the journal.
        return None


def open_request(request):
    return urllib.request.build_opener(NoRedirect()).open(request, timeout=45)


def json_bytes(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def write_atomic(path, raw):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
        temp = Path(output.name)
        try:
            output.write(raw)
            output.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def retry_delay(retry_after, number):
    delay = 2 ** number
    if retry_after:
        try:
            return max(delay, int(retry_after))
        except ValueError:
            try:
                return max(delay, parsedate_to_datetime(retry_after).timestamp() - time.time())
            except (ValueError, TypeError, OverflowError):
                pass
    return delay


class Retryable(RuntimeError):
    pass


def read_response(post, attempt):
    """Capture the bytes before JSON decoding or HTTP content decompression."""
    try:
        try:
            response = open_request(post)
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
        # Exception messages can contain URLs or proxy credentials.
        attempt["transport_error"] = type(error).__name__
        return None


def results(entries, raw, attempt):
    if "transport_error" in attempt:
        raise Retryable(attempt["transport_error"])
    status = attempt["http_status"]
    if status in (408, 429, 500, 502, 503, 504):
        raise Retryable(f"HTTP {status}")
    if not 200 <= status < 300:
        raise RuntimeError(f"HTTP {status}")
    encoding = (attempt["content_encoding"] or "identity").lower()
    if encoding == "gzip":
        raw = gzip.decompress(raw)
    elif encoding != "identity":
        raise ValueError(f"unsupported HTTP content encoding {encoding}")
    reply = json.loads(raw)
    replies = reply if isinstance(reply, list) else [reply]
    values = {}
    for item in replies:
        if not isinstance(item, dict) or item.get("jsonrpc") != "2.0":
            raise ValueError("malformed JSON-RPC response")
        if "error" in item:
            message = str(item["error"])
            if any(hint in message.lower() for hint in
                   ("rate limit", "request limit reached", "too many requests", "429", "temporarily unavailable")):
                raise Retryable(message)
            raise RuntimeError(message)
        ident = item.get("id")
        if type(ident) is not int or ident in values or "result" not in item:
            raise ValueError("missing result or invalid JSON-RPC response ID")
        values[ident] = item["result"]
    if values.keys() != {entry["id"] for entry in entries}:
        raise ValueError("JSON-RPC response IDs differ from request")
    return [values[entry["id"]] for entry in entries]


def replay(path, entries, attempts):
    if not 1 <= len(attempts) <= 5:
        raise ValueError(f"invalid attempt count in {path}")
    for number, attempt in enumerate(attempts, 1):
        if attempt["number"] != number:
            raise ValueError(f"invalid attempt number in {path}")
        raw = None
        if attempt["sha256"] is not None:
            body = path.parent / f"{number}.body.gz"
            raw = gzip.decompress(body.read_bytes())
            if digest(raw) != attempt["sha256"]:
                raise ValueError(f"saved response digest differs at {body}")
        elif "transport_error" not in attempt:
            raise ValueError(f"missing response digest in {path}")
        try:
            values = results(entries, raw, attempt)
        except Retryable:
            if number == len(attempts):
                raise
        else:
            if number != len(attempts):
                raise ValueError(f"unexpected retry after success in {path}")
            return values


class Evidence:
    def __init__(self, url, data_dir, offline=False):
        endpoint = urlsplit(url)
        if (endpoint.scheme != "https" or not endpoint.hostname or endpoint.username is not None
                or endpoint.password is not None or endpoint.query or endpoint.fragment):
            raise ValueError("use a public HTTPS RPC URL without credentials, query or fragment")
        self.url = url
        self.provider = endpoint.hostname
        # No endpoint path or HTTP request/response headers containing credentials are recorded.
        self.endpoint_hash = digest(url.rstrip("/").encode())
        self.directory = Path(data_dir) / "rpc" / self.provider
        self.offline = offline
        self.network_requests = 0

    def request(self, calls, *, fresh=False):
        entries = [{"jsonrpc": "2.0", "id": index, "method": method, "params": params}
                   for index, (method, params) in enumerate(calls, 1)]
        if not entries:
            return []
        payload = entries if len(entries) > 1 else entries[0]
        identity = {"provider": self.provider, "endpoint_hash": self.endpoint_hash, "request": payload}
        directory = self.directory / digest(json_bytes(identity))
        if self.offline or not fresh:
            for path in sorted(directory.glob("*/request.json"), reverse=True):
                record = json.loads(path.read_bytes())
                if any(record[key] != value for key, value in identity.items()):
                    raise ValueError(f"saved request differs from expected RPC at {path}")
                if record["complete"]:
                    return replay(path, entries, record["attempts"])
        if self.offline:
            raise RuntimeError(f"missing complete offline evidence for {entries[0]['method']} at {directory}")

        directory.mkdir(parents=True, exist_ok=True)
        exchange = Path(tempfile.mkdtemp(dir=directory, prefix=f"{time.time_ns()}-"))
        path = exchange / "request.json"
        record = dict(identity, attempts=[], complete=False)
        post = urllib.request.Request(self.url, data=json_bytes(payload), headers={
            "Content-Type": "application/json", "Accept-Encoding": "gzip",
            "User-Agent": "onchain-arb-lesson-17",
        })
        for number in range(1, 6):
            attempt = {"number": number, "utc": datetime.now(timezone.utc).isoformat(),
                       "http_status": None, "retry_after": None, "content_encoding": None, "sha256": None}
            record["attempts"].append(attempt)
            write_atomic(path, json_bytes(record))
            self.network_requests += 1
            raw = read_response(post, attempt)
            if raw is not None:
                write_atomic(exchange / f"{number}.body.gz", gzip.compress(raw, compresslevel=2, mtime=0))
                attempt["sha256"] = digest(raw)
            write_atomic(path, json_bytes(record))
            try:
                values = results(entries, raw, attempt)
            except Retryable as error:
                if number == 5:
                    raise RuntimeError(f"{entries[0]['method']} failed after {number} attempts: {error}") from error
                time.sleep(retry_delay(attempt["retry_after"], number))
            else:
                record["complete"] = True
                write_atomic(path, json_bytes(record))
                # The public endpoint counts individual RPC calls inside a batch.
                time.sleep(max(0.20, len(entries) * 0.08))
                return values
