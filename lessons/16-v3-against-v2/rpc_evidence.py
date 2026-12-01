"""Keep the original HTTP bodies for the lesson's read-only archive requests."""

import gzip
import hashlib
import json
import re
import tempfile
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPException, IncompleteRead
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class RateLimited(RuntimeError):
    pass


def retry_delay(header, minimum):
    value = (header or "").strip()
    if value.isdecimal():
        return max(minimum, int(value))
    try:
        date = parsedate_to_datetime(value)
        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)
        return max(minimum, date.timestamp() - time.time())
    except (ValueError, TypeError, OverflowError):
        return minimum


def checked_result(request, status, body):
    method = request["method"]
    if status == 429:
        raise RateLimited(f"{method}: HTTP 429")
    if status != 200:
        raise RuntimeError(f"{method}: HTTP {status}")
    reply = json.loads(body)
    if not isinstance(reply, dict) or reply.get("jsonrpc") != "2.0":
        raise ValueError(f"{method}: invalid JSON-RPC envelope")
    if type(reply.get("id")) is not int or reply["id"] != request["id"]:
        raise RuntimeError(f"{method}: response ID does not match request {request['id']}")
    if "error" in reply:
        error = reply["error"]
        code = error.get("code") if isinstance(error, dict) else None
        message = error.get("message", "") if isinstance(error, dict) else error
        if code in (429, -32005) or re.search(r"too many requests|rate limit|\b429\b", str(message), re.I):
            raise RateLimited(f"{method}: {error}")
        raise RuntimeError(f"{method}: {error}")
    if "result" not in reply:
        raise ValueError(f"{method}: missing result")
    return reply["result"]


def save_json(path, value):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            json.dump(value, file, sort_keys=True, indent=2)
            file.write("\n")
            file.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def save_body(directory, attempt, body):
    filename = f"{attempt['number']}.body.gz"
    (directory / filename).write_bytes(gzip.compress(body, mtime=0))
    attempt.update(body=filename, body_sha256=sha256(body))


def replay(path, record):
    attempts = record["attempts"]
    if not 1 <= len(attempts) <= 5:
        raise ValueError(f"Invalid attempt count in {path}")
    for number, attempt in enumerate(attempts, 1):
        filename = f"{number}.body.gz"
        if (attempt["number"] != number or attempt["body"] != filename
                or type(attempt["http_status"]) is not int
                or attempt["retry_after"] is not None and not isinstance(attempt["retry_after"], str)
                or datetime.fromisoformat(attempt["utc"]).utcoffset() != timezone.utc.utcoffset(None)):
            raise ValueError(f"Invalid attempt {number} in {path}")
        body = gzip.decompress((path.parent / filename).read_bytes())
        if sha256(body) != attempt["body_sha256"]:
            raise ValueError(f"Body checksum differs in {path}")
        try:
            result = checked_result(record["request"], attempt["http_status"], body)
        except RateLimited:
            if number == len(attempts):
                raise
        else:
            if number != len(attempts):
                raise ValueError(f"Unexpected retry after success in {path}")
            return result


class RpcEvidence:
    def __init__(self, directory, url=None, *, offline=False):
        self.directory = Path(directory)
        self.url = url
        self.offline = offline
        self.network_requests = 0
        if offline and url is None:
            self.provider = json.loads((self.directory / "provider.json").read_bytes())
        elif offline and isinstance(url, dict):
            self.provider = url
        else:
            address = urlsplit(url)
            if (address.scheme != "https" or not address.hostname or address.username is not None
                    or address.password is not None or address.query or address.fragment):
                raise ValueError("Use a public HTTPS RPC endpoint without credentials or a query")
            # Only the public host is recorded. The hash distinguishes paths on that host.
            self.provider = {"host": address.hostname, "endpoint_sha256": sha256(url.encode())}
        if (not re.fullmatch(r"[a-z0-9][a-z0-9.-]*", self.provider["host"])
                or not re.fullmatch(r"[a-f0-9]{64}", self.provider["endpoint_sha256"])):
            raise ValueError("Invalid provider identity")
        self.opener = None if offline else build_opener(NoRedirect)

    def call(self, method, params, *, slot=""):
        request = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        identity = {"provider": self.provider, "request": request, "slot": slot}
        digest = sha256(json.dumps(identity, sort_keys=True).encode())
        directory = self.directory / self.provider["host"] / digest
        for path in sorted(directory.glob("*/request.json"), reverse=True):
            record = json.loads(path.read_bytes())
            # JSON distinguishes booleans from integers in the ID and params.
            saved = {key: record[key] for key in identity}
            if json.dumps(saved, sort_keys=True) != json.dumps(identity, sort_keys=True):
                raise ValueError(f"Saved provider or request differs in {path}")
            if record["complete"]:
                return replay(path, record)
        if self.offline:
            raise FileNotFoundError(f"Missing raw reply for {method} in {directory}")
        directory.mkdir(parents=True, exist_ok=True)
        exchange = Path(tempfile.mkdtemp(prefix=f"{time.time_ns()}-", dir=directory))
        path = exchange / "request.json"
        record = dict(identity, attempts=[], complete=False)
        post = Request(self.url, json.dumps(request).encode(), {
            "Content-Type": "application/json", "User-Agent": "onchain-arb-lesson-16",
        })
        for number in range(1, 6):
            attempt = {"number": number, "utc": datetime.now(timezone.utc).isoformat(),
                       "http_status": None, "retry_after": None, "body": None}
            record["attempts"].append(attempt)
            save_json(path, record)
            self.network_requests += 1
            try:
                try:
                    response = self.opener.open(post, timeout=40)
                except HTTPError as error:
                    response = error
                with response:
                    attempt["http_status"] = response.status
                    attempt["retry_after"] = response.headers.get("Retry-After")
                    save_json(path, record)
                    body = response.read()
            except (OSError, HTTPException) as error:
                attempt["transport_error"] = type(error).__name__
                if isinstance(error, IncompleteRead):
                    save_body(exchange, attempt, error.partial)
                save_json(path, record)
                raise
            save_body(exchange, attempt, body)
            save_json(path, record)
            try:
                result = checked_result(request, attempt["http_status"], body)
            except RateLimited:
                if number == 5:
                    raise
                time.sleep(retry_delay(attempt["retry_after"], 2**(number - 1)))
            else:
                record["complete"] = True
                save_json(path, record)
                return result
