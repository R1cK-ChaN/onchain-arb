"""Record the raw public RPC reads used by a Forge fork at one Ethereum block."""

from contextlib import contextmanager, suppress
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
from http.client import HTTPException, HTTPSConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import re
import sqlite3
from threading import Thread
import time
from urllib.parse import urlsplit


PROVIDERS = (
    "https://ethereum-rpc.publicnode.com",
    "https://rpc.mevblocker.io/archive",
    "https://eth.drpc.org",
)
HEADER = "eth_getBlockByNumber"
STATE_READS = {"eth_getBalance": 2, "eth_getCode": 2, "eth_getTransactionCount": 2, "eth_getStorageAt": 3}
ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}")
HASH = re.compile(r"0x[0-9a-fA-F]{64}")
DATA = re.compile(r"0x(?:[0-9a-fA-F]{2})*")
QUANTITY = re.compile(r"0x(?:0|[1-9a-fA-F][0-9a-fA-F]*)")
MULTICALL = "0xca11bde05977b3631167028862be2a173976ca11"  # PF-22
SCHEMA = """
CREATE TABLE IF NOT EXISTS attempts (
    provider TEXT NOT NULL, host TEXT NOT NULL, method TEXT NOT NULL, params TEXT NOT NULL,
    attempt INTEGER NOT NULL, utc TEXT NOT NULL, http_status INTEGER, retry_after TEXT,
    raw_reply BLOB NOT NULL, sha256 TEXT NOT NULL, accepted INTEGER NOT NULL,
    PRIMARY KEY(provider, method, params, attempt)
)
"""


def retry_delay(value, backoff):
    if value is not None:
        try:
            return max(backoff, int(value))
        except ValueError:
            try:
                return max(backoff, parsedate_to_datetime(value).timestamp() - time.time())
            except (TypeError, ValueError, OverflowError):
                pass
    return backoff


def validate_query(method, params, block):
    """Admit only the exact upstream read methods and block selectors used here."""
    if method == "eth_chainId" and params == []:
        return
    if not isinstance(params, list):
        raise ValueError("expected positional JSON-RPC parameters")
    if method == HEADER and params == [hex(block), False] and params[1] is False:
        return
    if len(params) == STATE_READS.get(method) and params[-1] == hex(block) and ADDRESS.fullmatch(params[0]):
        if method != "eth_getStorageAt" or re.fullmatch(r"0x[0-9a-fA-F]{1,64}", params[1]):
            return
    if method == "eth_call" and len(params) == 2 and params[-1] == hex(block):
        call = params[0]
        if (isinstance(call, dict) and set(call) == {"to", "data"} and call["to"].lower() == MULTICALL
                and DATA.fullmatch(call["data"])):
            return
    raise ValueError(f"unsupported method, parameters or block for {method}")


def parse_reply(method, block, status, body):
    if status != 200:
        raise ValueError(f"{method} received HTTP {status}")
    reply = json.loads(body)
    if (not isinstance(reply, dict) or reply.get("jsonrpc") != "2.0"
            or type(reply.get("id")) is not int or reply["id"] != 1):
        raise ValueError(f"{method} received a different JSON-RPC envelope")
    if "error" in reply:
        raise ValueError(f"{method} RPC error: {reply['error']}")
    result = reply.get("result")
    if method == HEADER:
        if (not isinstance(result, dict) or result.get("number") != hex(block)
                or not HASH.fullmatch(result.get("hash") or "")):
            raise ValueError(f"expected a block header for {block}")
    elif method == "eth_chainId":
        if result != "0x1":
            raise ValueError("expected Ethereum mainnet")
    else:
        pattern = {"eth_getStorageAt": HASH, "eth_getCode": DATA, "eth_call": DATA}.get(method, QUANTITY)
        if not isinstance(result, str) or not pattern.fullmatch(result):
            raise ValueError(f"unexpected {method} result")
    return result


class ForkReads:
    """A resumable record of exact HTTP bodies. Successful reads are reused by request key."""

    def __init__(self, path, block, provider, *, offline=False):
        if provider not in PROVIDERS:
            raise ValueError("select one of the listed public RPC URLs")
        self.path = Path(path)
        self.block = block
        self.provider = provider
        url = urlsplit(provider)
        self.host, self.route = url.hostname, url.path or "/"
        self.offline = offline
        self.connection = None
        self.db = None
        self.last_request = 0.0
        self.min_interval = 0.5 if self.host == "eth.drpc.org" else 0.1

    def __enter__(self):
        if self.offline:
            path = self.path.resolve().as_uri() + "?mode=ro"
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            path = self.path
        self.db = sqlite3.connect(path, uri=self.offline, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        if not self.offline:
            self.db.execute(SCHEMA)
            self.connection = HTTPSConnection(self.host, timeout=25)
        return self

    def __exit__(self, *args):
        if self.connection is not None:
            self.connection.close()
        self.db.close()

    def _fetch(self, method, params):
        request = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        headers = {"Content-Type": "application/json", "User-Agent": "onchain-arb/lesson-04"}
        pause = self.last_request + self.min_interval - time.monotonic()
        if pause > 0:
            time.sleep(pause)
        self.last_request = time.monotonic()
        self.connection.request("POST", self.route, json.dumps(request).encode(), headers)
        response = self.connection.getresponse()
        return response.status, response.getheader("Retry-After"), response.read()

    def _checked_row(self, row):
        if row["provider"] not in PROVIDERS or row["host"] != urlsplit(row["provider"]).hostname:
            raise ValueError("unexpected fork evidence provider")
        body = row["raw_reply"]
        if not isinstance(body, bytes) or sha256(body).hexdigest() != row["sha256"]:
            raise ValueError("fork evidence host or raw reply digest differs")
        if datetime.fromisoformat(row["utc"]).utcoffset() != timedelta(0):
            raise ValueError("fork evidence requires a UTC time")
        status = row["http_status"]
        if status is None:
            if body or row["retry_after"] is not None:
                raise ValueError("connection failure has HTTP response data")
        elif type(status) is not int or not 100 <= status <= 599:
            raise ValueError("invalid HTTP response status")
        validate_query(row["method"], json.loads(row["params"]), self.block)
        try:
            result = parse_reply(row["method"], self.block, status, body)
        except ValueError:
            if row["accepted"] != 0:
                raise ValueError("invalid fork reply marked accepted")
            return None
        if row["accepted"] != 1:
            raise ValueError("valid fork reply marked rejected")
        return result

    def verify_all(self):
        """Verify every attempted provider, even when another supplied the successful fork."""
        rows = self.db.execute("SELECT * FROM attempts ORDER BY provider, method, params, attempt")
        counts = {}
        last_key, attempt, accepted = None, 0, False
        for row in rows:
            key = (row["provider"], row["method"], row["params"])
            if key == last_key and accepted:
                raise ValueError("unexpected attempt after a successful cached read")
            attempt = attempt + 1 if key == last_key else 1
            if row["attempt"] != attempt:
                raise ValueError("fork evidence attempt count differs")
            self._checked_row(row)
            counts[row["host"]] = counts.get(row["host"], 0) + 1
            last_key, accepted = key, row["accepted"]
        return counts

    def verify(self):
        return self.verify_all().get(self.host, 0)

    def items(self):
        rows = self.db.execute("SELECT * FROM attempts WHERE provider=? AND accepted=1 ORDER BY method, params",
                               (self.provider,))
        for row in rows:
            yield row["method"], json.loads(row["params"]), self._checked_row(row)

    def read(self, method, params):
        validate_query(method, params, self.block)
        params_key = json.dumps(params, separators=(",", ":"), sort_keys=True)
        key = (self.provider, method, params_key)
        row = self.db.execute("SELECT * FROM attempts WHERE provider=? AND method=? AND params=? "
                              "ORDER BY attempt DESC LIMIT 1", key).fetchone()
        if row is not None and row["accepted"]:
            return self._checked_row(row)
        if self.offline:
            raise ValueError(f"missing saved {method} for {self.block}: {params_key}")
        previous = row["attempt"] if row else 0
        for retry in range(5):
            utc = datetime.now(timezone.utc).isoformat()
            try:
                status, retry_after, body = self._fetch(method, params)
                try:
                    result = parse_reply(method, self.block, status, body)
                    error = None
                except (ValueError, UnicodeError) as exc:
                    error = exc
            except (OSError, HTTPException) as exc:
                self.connection.close()
                status, retry_after, body, error = None, None, b"", exc
            with self.db:
                self.db.execute("INSERT INTO attempts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                (self.provider, self.host, method, params_key, previous + retry + 1,
                                 utc, status, retry_after, body, sha256(body).hexdigest(), int(error is None)))
            if error is None:
                return result
            retryable = (status in (None, 429, 502, 503, 504) or
                         (status == 200 and any(mark in str(error).lower() for mark in ("rate limit", "429", "-32005"))))
            if not retryable or retry == 4:
                raise error
            time.sleep(retry_delay(retry_after, 2 ** (retry + 1)))

    @contextmanager
    def endpoint(self):
        """Serve the pinned state on loopback for Forge, one upstream request at a time."""
        if self.offline:
            raise ValueError("offline replay reads the files directly")
        block = hex(self.block)
        header = self.read(HEADER, [block, False])
        block_hash = header["hash"]

        def answer(call):
            reply = {"jsonrpc": "2.0", "id": call.get("id")}
            method, params = call.get("method"), call.get("params", [])
            try:
                if method == "eth_blockNumber" and params == []:
                    return {**reply, "result": block}
                if method not in STATE_READS and method not in (HEADER, "eth_getBlockByHash", "eth_chainId", "eth_call"):
                    return {**reply, "error": {"code": -32601, "message": "unsupported fork read method"}}
                if method in (HEADER, "eth_getBlockByHash") and len(params) == 2:
                    if params[0] in (block, "latest", block_hash) and params[1] is False:
                        return {**reply, "result": header}
                if method in STATE_READS and len(params) == STATE_READS[method]:
                    selector = params[-1]
                    if isinstance(selector, dict):
                        selector = selector.get("blockHash", selector.get("blockNumber"))
                    if selector in (block_hash, "latest"):
                        params = [*params[:-1], block]
                result = self.read(method, params)
                return {**reply, "result": result}
            except (OSError, HTTPException, ValueError, TypeError) as exc:
                return {**reply, "error": {"code": -32000, "message": str(exc)}}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                reply = [answer(q) for q in request] if isinstance(request, list) else answer(request)
                body = json.dumps(reply).encode()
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
