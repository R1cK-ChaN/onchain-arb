"""Record public, pinned RPC reads and serve them to a local Forge process."""

import hashlib
import http.client
import json
import re
import sqlite3
import time
import zlib
from collections import Counter
from contextlib import contextmanager, suppress
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

PUBLIC_RPC = "https://eth.drpc.org"
PUBLIC_ENDPOINTS = {
    PUBLIC_RPC,
    "https://ethereum-rpc.publicnode.com",
    "https://rpc.mevblocker.io/archive",
}
ACCOUNT_READS = {"eth_getBalance", "eth_getTransactionCount", "eth_getCode", "eth_getStorageAt"}
HEADERS = {"eth_getBlockByNumber", "eth_getBlockByHash"}
HASH = re.compile(r"0x[0-9a-fA-F]{64}")
ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}")
QUANTITY = re.compile(r"0x(?:0|[1-9a-fA-F][0-9a-fA-F]*)")
BYTES = re.compile(r"0x(?:[0-9a-fA-F]{2})*")

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    host TEXT, request_key TEXT, method TEXT, params TEXT,
    PRIMARY KEY (host, request_key)
);
CREATE TABLE IF NOT EXISTS attempts (
    host TEXT, request_key TEXT, attempt INTEGER, utc TEXT, http_status INTEGER,
    retry_after TEXT, transport_error TEXT, sha256 TEXT, raw_zlib BLOB, accepted INTEGER,
    PRIMARY KEY (host, request_key, attempt)
);
"""


def compact(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def checked_raw(method, checksum, compressed):
    raw = zlib.decompress(compressed)
    if digest(raw) != checksum:
        raise ValueError(f"damaged raw reply for {method}")
    return raw


def request_key(method, params):
    return digest(compact([method, params]).encode())


def retry_delay(value, fallback):
    if value:
        try:
            return max(fallback, int(value))
        except ValueError:
            try:
                return max(fallback, parsedate_to_datetime(value).timestamp() - time.time())
            except (TypeError, ValueError, OverflowError):
                pass
    return fallback


class RateLimited(ValueError):
    pass


class Evidence:
    def __init__(self, data_dir, block, provider=PUBLIC_RPC, offline=False):
        provider = provider.rstrip("/")
        if provider not in PUBLIC_ENDPOINTS:
            raise ValueError("use a supported public RPC URL without credentials")
        self.block = block
        self.tag = hex(block)
        self.block_hash = None
        self.url = urlsplit(provider)
        self.host = self.url.hostname
        self.path = Path(data_dir) / f"rpc-{block}.sqlite3"
        self.offline = offline
        self.connection = None
        self.next_request = 0.0
        self.http_count = 0

    def __enter__(self):
        if self.offline:
            self.db = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True,
                                      check_same_thread=False)
            self.db.execute("PRAGMA temp_store=MEMORY")
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(self.path, timeout=60, check_same_thread=False)
            self.db.executescript(SCHEMA)
        return self

    def __exit__(self, *exc):
        if self.connection:
            self.connection.close()
        self.db.close()

    def header(self):
        return self.call("eth_getBlockByNumber", [self.tag, False])

    def _pinned(self, method, params):
        if not isinstance(params, list):
            raise ValueError("RPC parameters must be a list")
        if method in {"eth_chainId", "net_version", "eth_blockNumber"} and not params:
            return params
        if method in HEADERS and len(params) == 2 and type(params[1]) is bool:
            tag = self.tag if method == "eth_getBlockByNumber" else self.block_hash
            if tag and params[0] == tag:
                return params
        if method in ACCOUNT_READS | {"eth_call"}:
            length = 3 if method == "eth_getStorageAt" else 2
            if len(params) != length:
                raise ValueError(f"invalid parameters for {method}")
            if method == "eth_call":
                tx = params[0]
                if (not isinstance(tx, dict) or set(tx) - {"to", "data", "input"}
                        or not ADDRESS.fullmatch(tx.get("to", ""))):
                    raise ValueError("invalid call")
                if not BYTES.fullmatch(tx.get("data", tx.get("input", ""))):
                    raise ValueError("invalid call data")
            elif not ADDRESS.fullmatch(params[0]):
                raise ValueError("invalid account")
            if method == "eth_getStorageAt" and not re.fullmatch(r"0x[0-9a-fA-F]{1,64}", params[1]):
                raise ValueError("invalid storage slot")
            tag = params[-1]
            if isinstance(tag, dict):
                if tag == {"blockHash": self.block_hash} and self.block_hash:
                    return params
                if tag == {"blockNumber": self.tag}:
                    return params
            elif tag == self.tag:
                return params
        raise ValueError(f"unsupported RPC method or block for {method}")

    def _value(self, method, raw):
        reply = json.loads(raw)
        if (not isinstance(reply, dict) or reply.get("jsonrpc") != "2.0"
                or type(reply.get("id")) is not int or reply["id"] != 1):
            raise ValueError(f"incorrect JSON-RPC envelope for {method}")
        if "error" in reply:
            error = reply["error"]
            message = str(error).lower()
            if (isinstance(error, dict) and error.get("code") in (429, -32005)
                    or any(term in message for term in ("rate limit", "too many requests", "429"))):
                raise RateLimited(f"upstream rate limit for {method}")
            raise ValueError(f"{method} returned RPC error {error}")
        result = reply.get("result")
        if method in HEADERS:
            if (not isinstance(result, dict) or result.get("number") != self.tag
                    or not HASH.fullmatch(result.get("hash", ""))
                    or self.block_hash is not None and result["hash"] != self.block_hash):
                raise ValueError(f"header does not match block {self.block}")
            self.block_hash = result["hash"]
        elif method in {"eth_getBalance", "eth_getTransactionCount"}:
            if not isinstance(result, str) or not QUANTITY.fullmatch(result):
                raise ValueError(f"invalid result for {method}")
        elif method in {"eth_call", "eth_getCode", "eth_getStorageAt"}:
            pattern = HASH if method == "eth_getStorageAt" else BYTES
            if not isinstance(result, str) or not pattern.fullmatch(result):
                raise ValueError(f"invalid result for {method}")
        elif result != {"eth_chainId": "0x1", "net_version": "1"}.get(method):
            raise ValueError("unexpected chain identity")
        return result

    def _post(self, body):
        if self.connection is None:
            self.connection = http.client.HTTPSConnection(self.host, timeout=45)
        self.connection.request("POST", self.url.path or "/", body, {
            "Content-Type": "application/json", "User-Agent": "onchain-arb/lesson-10",
        })
        with self.connection.getresponse() as response:
            return response.status, response.getheader("Retry-After"), response.read()

    def _cached(self, method, row):
        return self._value(method, checked_raw(method, *row))

    def call(self, method, params):
        self._pinned(method, params)
        if method == "eth_blockNumber":
            return self.tag
        key = request_key(method, params)
        row = self.db.execute(
            "SELECT r.method, r.params, a.http_status, a.sha256, a.raw_zlib "
            "FROM attempts a LEFT JOIN requests r USING(host,request_key) "
            "WHERE a.host=? AND a.request_key=? AND a.accepted=1 "
            "ORDER BY a.attempt DESC LIMIT 1", (self.host, key),
        ).fetchone()
        if row:
            if row[:3] != (method, compact(params), 200):
                raise ValueError(f"damaged request record for {method}")
            return self._cached(method, row[3:])
        if self.offline:
            raise ValueError(f"missing {self.host} reply for {method} ({key})")
        payload = compact({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
        for retry in range(8):
            pause = self.next_request - time.monotonic()
            if pause > 0:
                time.sleep(pause)
            self.next_request = time.monotonic() + 0.32
            self.http_count += 1
            utc = datetime.now(timezone.utc).isoformat()
            status = after = raw = transport_error = failure = None
            try:
                status, after, raw = self._post(payload)
            except (OSError, http.client.HTTPException) as err:
                transport_error = type(err).__name__
                failure = RuntimeError(f"{self.host} {method}: {transport_error}")
                if self.connection:
                    self.connection.close()
                    self.connection = None
            else:
                if status == 200:
                    try:
                        result = self._value(method, raw)
                    except (ValueError, TypeError) as err:
                        failure = err
                else:
                    failure = RuntimeError(f"{self.host} {method}: HTTP {status}")
            # One commit per HTTP attempt makes completed responses available after interruption.
            with self.db:
                self.db.execute("INSERT OR IGNORE INTO requests VALUES (?,?,?,?)",
                                (self.host, key, method, compact(params)))
                self.db.execute(
                    "INSERT INTO attempts SELECT ?,?,COALESCE(MAX(attempt),0)+1,?,?,?,?,?,?,? "
                    "FROM attempts WHERE host=? AND request_key=?",
                    (self.host, key, utc, status, after, transport_error,
                     digest(raw) if raw is not None else None,
                     zlib.compress(raw, 3) if raw is not None else None, int(failure is None),
                     self.host, key),
                )
            if failure is None:
                return result
            transient = transport_error or status in (408, 429, 500, 502, 503, 504) or isinstance(failure, RateLimited)
            if not transient or retry == 7:
                raise failure
            time.sleep(retry_delay(after, min(60, 2 ** (retry + 1))))

    def last_attempt_id(self):
        return self.db.execute("SELECT COALESCE(MAX(rowid),0) FROM attempts WHERE host=?",
                               (self.host,)).fetchone()[0]

    def request_inventory(self):
        """Verify the raw bytes and hash every public attempt in recording order."""
        query = """
            SELECT a.rowid, r.method, r.params, a.request_key, a.attempt, a.utc,
                   a.http_status, a.retry_after, a.transport_error, a.accepted, a.sha256, a.raw_zlib
            FROM attempts a LEFT JOIN requests r USING(host,request_key)
            WHERE a.host=? ORDER BY a.rowid
        """
        sequence, statuses, methods = Counter(), Counter(), Counter()
        accepted = 0
        checksum = hashlib.sha256()
        for row in self.db.execute(query, (self.host,)):
            index, method, encoded, key, number, utc, status, after, error, success, sha, blob = row
            params = None if encoded is None else json.loads(encoded)
            if method is None or request_key(method, params) != key:
                raise ValueError(f"damaged request record at attempt {index}")
            self._pinned(method, params)
            sequence[key] += 1
            if number != sequence[key]:
                raise ValueError(f"missing or reordered attempt for {method}")
            offset = datetime.fromisoformat(utc).utcoffset()
            if offset is None or offset.total_seconds() != 0:
                raise ValueError(f"missing UTC time for {method}")
            if success not in (0, 1):
                raise ValueError(f"invalid acceptance flag for {method}")
            if status is None:
                if not error or success or blob is not None or sha is not None or after is not None:
                    raise ValueError(f"incomplete transport error record for {method}")
            else:
                if error is not None or blob is None or not 100 <= status <= 599:
                    raise ValueError(f"incomplete HTTP record for {method}")
                raw = checked_raw(method, sha, blob)
                if success:
                    if status != 200:
                        raise ValueError(f"invalid HTTP status for accepted {method}")
                    self._value(method, raw)
            record = [self.host, index, key, number, utc, status, after, error, success, sha]
            checksum.update(compact(record).encode() + b"\n")
            accepted += success
            methods[method] += 1
            statuses[str(status) if status is not None else "no_response"] += 1
        return {"host": self.host, "block": self.block, "requests": len(sequence),
                "attempts": sum(methods.values()), "accepted": accepted, "methods": dict(methods),
                "http_status": dict(statuses), "sha256": checksum.hexdigest()}

    def state_reads(self, through=None):
        """Yield the original, verified replies for Forge account and storage reads."""
        self.header()
        query = """
            SELECT r.method,r.params,r.request_key,a.http_status,a.sha256,a.raw_zlib
            FROM requests r JOIN attempts a USING(host,request_key)
            WHERE r.host=? AND a.accepted=1 AND a.rowid<=? AND r.method IN (?,?,?,?)
            ORDER BY r.method,r.params
        """
        limit = self.last_attempt_id() if through is None else through
        rows = self.db.execute(query, (self.host, limit, *sorted(ACCOUNT_READS)))
        for method, encoded, key, status, checksum, blob in rows:
            params = json.loads(encoded)
            if status != 200 or request_key(method, params) != key:
                raise ValueError(f"damaged request parameters for {method}")
            self._pinned(method, params)
            yield method, params, self._cached(method, (checksum, blob))

    @contextmanager
    def endpoint(self):
        """One local client for Forge. Limit HTTP upstream to one request at a time."""
        self.header()

        def answer(call):
            reply = {"jsonrpc": "2.0", "id": call["id"]}
            try:
                method, params = call["method"], call.get("params", [])
                # Forge can ask its private endpoint for the latest block during setup.
                if method == "eth_getBlockByNumber" and len(params) == 2 and params[0] == "latest":
                    params = [self.tag, params[1]]
                if method in ACCOUNT_READS and params and params[-1] == "latest":
                    params = [*params[:-1], self.tag]
                reply["result"] = self.call(method, params)
            except (KeyError, TypeError, ValueError, RuntimeError, OSError) as error:
                reply["error"] = {"code": -32000, "message": str(error)}
            return reply

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                response = [answer(call) for call in payload] if isinstance(payload, list) else answer(payload)
                body = json.dumps(response).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                with suppress(BrokenPipeError, ConnectionResetError):
                    self.wfile.write(body)

            def log_message(self, *args):
                pass

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield f"http://127.0.0.1:{server.server_port}"
            finally:
                server.shutdown()
                thread.join()
