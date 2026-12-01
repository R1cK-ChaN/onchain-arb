"""Record public HTTP response bodies before decoding them, and replay by request."""

import gzip
import hashlib
import http.client
import json
import re
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def delay_for(header, retry):
    delay = 5 * 2**retry
    if header and header.isdecimal():
        return max(delay, int(header))
    if header:
        try:
            return max(delay, parsedate_to_datetime(header).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError):
            pass
    return delay


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # Each recorded attempt represents exactly one HTTP request.


def describe(url, payload):
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or parts.fragment:
        raise ValueError("Use a public HTTPS endpoint with no credentials")
    if payload is None:
        if (parts.hostname != "gamma-api.polymarket.com" or not re.fullmatch(r"/events(?:/\d+)?", parts.path)
                or set(urllib.parse.parse_qs(parts.query)) - {"active", "closed", "order", "ascending", "limit"}):
            raise ValueError("Expected a public Gamma event request")
        return {"host": parts.netloc, "method": "GET", "path": parts.path, "query": parts.query}
    if parts.path not in ("", "/") or parts.query:
        raise ValueError("Use a public Polygon RPC origin with no path or query credentials")
    return {"host": parts.netloc, "method": "POST", "path": parts.path or "/", "rpc": payload}


def unpack(raw, encoding):
    if encoding == "gzip":
        raw = gzip.decompress(raw)
    elif encoding not in ("", "identity"):
        raise ValueError(f"Unsupported Content-Encoding {encoding}")
    return json.loads(raw)


def atomic_write(path, raw):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".pending-", delete=False) as pending:
        pending.write(raw)
    Path(pending.name).replace(path)


def rpc_limit(reply):
    for item in reply if isinstance(reply, list) else [reply]:
        error = item.get("error") if isinstance(item, dict) else None
        if isinstance(error, dict):
            if error.get("code") in (429, -32005) or "rate limit" in str(error.get("message")).lower():
                return True
    return False


class Evidence:
    def __init__(self, root, offline=False):
        self.root = Path(root)
        self.offline = offline

    def request(self, url, payload=None):
        spec = describe(url, payload)
        key = digest(json.dumps(spec, sort_keys=True, separators=(",", ":")).encode())
        directory = self.root / spec["host"] / key
        record = directory / "request.json"
        if record.is_file():
            saved = json.loads(record.read_bytes())
            if saved["request"] != spec:
                raise ValueError(f"Wrong request in {record}")
            attempts = saved["attempts"]
            for index, row in enumerate(attempts, 1):
                if row["attempt"] != index:
                    raise ValueError(f"Missing attempt in {record}")
                if "sha256" in row:
                    raw = (directory / f"{index:04d}.body").read_bytes()
                    if digest(raw) != row["sha256"]:
                        raise ValueError(f"Changed HTTP body for attempt {index} in {directory}")
                if row["accepted"]:
                    if index != len(attempts) or row["status"] != 200 or "sha256" not in row:
                        raise ValueError(f"Unexpected accepted attempt in {record}")
                    return unpack(raw, row["contentEncoding"]), row["receivedUtc"]
        else:
            attempts = []
        if self.offline:
            raise ValueError(f"No successful saved reply for {record}")

        directory.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(
            url, data=None if payload is None else json.dumps(payload, separators=(",", ":")).encode(),
            headers={"Accept-Encoding": "gzip", "Content-Type": "application/json", "User-Agent": "lesson-script"},
        )
        opener = urllib.request.build_opener(NoRedirect)
        for retry in range(4):
            index = len(attempts) + 1
            row = {"attempt": index, "utc": utc(), "status": None, "retryAfter": None, "accepted": False}
            try:
                try:
                    response = opener.open(request, timeout=45)
                except urllib.error.HTTPError as error:
                    response = error
                with response:
                    row.update(status=response.status, retryAfter=response.headers.get("Retry-After"),
                               contentEncoding=response.headers.get("Content-Encoding", "").lower())
                    raw = response.read()
            except (OSError, http.client.HTTPException) as error:
                row["transportError"] = type(error).__name__
            else:
                # A local write failure must stop the run before using the response.
                atomic_write(directory / f"{index:04d}.body", raw)
                row["sha256"] = digest(raw)
            row["receivedUtc"] = utc()
            attempts.append(row)
            try:
                if row["status"] == 200 and "transportError" not in row:
                    reply = unpack(raw, row["contentEncoding"])
                    if payload is None or not rpc_limit(reply):
                        row["accepted"] = True
                        return reply, row["receivedUtc"]
            finally:
                atomic_write(record, (json.dumps({"request": spec, "attempts": attempts}, indent=2) + "\n").encode())
            if row["status"] is not None and row["status"] not in (200, 429) and row["status"] < 500:
                break
            if retry < 3:
                time.sleep(delay_for(row["retryAfter"], retry))
        raise RuntimeError(f"No successful reply from {spec['host']}, see {record}")
