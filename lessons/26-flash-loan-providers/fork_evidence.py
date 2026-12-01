"""Record the public reads behind the pinned fork, including failed HTTP attempts."""

from contextlib import contextmanager, suppress
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
from http.client import IncompleteRead
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import re
import sqlite3
from threading import Thread
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
import zlib


BLOCK = 26_527_187
PUBLIC_RPC = "https://eth.drpc.org"
PUBLIC_RPCS = (PUBLIC_RPC, "https://rpc.mevblocker.io/archive", "https://ethereum-rpc.publicnode.com")
STATE_METHODS = {
    "eth_getBalance": 2, "eth_getCode": 2, "eth_getTransactionCount": 2, "eth_getStorageAt": 3, "eth_call": 2,
}
MULTICALL = "0xca11bde05977b3631167028862be2a173976ca11"


class NoRedirect(HTTPRedirectHandler):
    # Every public HTTP attempt has its own evidence row.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


open_rpc = build_opener(NoRedirect()).open


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def retry_delay(retry_after, backoff):
    if retry_after:
        try:
            return max(int(retry_after), backoff)
        except ValueError:
            try:
                return max(parsedate_to_datetime(retry_after).timestamp() - time.time(), backoff)
            except (ValueError, TypeError, OverflowError):
                pass
    return backoff


class RateLimit(ValueError):
    pass


class Evidence:
    """A provider-specific cache backed by the exact HTTP bodies in request order."""

    def __init__(self, data_dir, provider=PUBLIC_RPC, offline=False):
        self.path = Path(data_dir) / "fork-rpc.sqlite3"
        self.provider = provider.rstrip("/")
        if self.provider not in PUBLIC_RPCS:
            raise ValueError("Choose a supported public RPC endpoint without credentials")
        self.host = urlsplit(self.provider).hostname
        self.offline = offline
        self._cache = {}
        self._block_hash = None

    def __enter__(self):
        if self.offline:
            self.db = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(self.path, check_same_thread=False)
            self.db.execute("""CREATE TABLE IF NOT EXISTS attempts (
                host TEXT NOT NULL, request TEXT NOT NULL, attempt INTEGER NOT NULL,
                utc TEXT NOT NULL, http_status INTEGER, retry_after TEXT,
                raw_zlib BLOB, transport_error TEXT, accepted INTEGER NOT NULL,
                UNIQUE (host, request, attempt))""")
        try:
            self.verify()
        except BaseException:
            self.db.close()
            raise
        return self

    def __exit__(self, *exc):
        self.db.close()

    def _pinned(self, method, params):
        """Normalize Forge's references to this fork before any upstream request."""
        height = hex(BLOCK)
        if method == "eth_chainId" and params == []:
            return method, params
        if method in ("eth_getBlockByNumber", "eth_getBlockByHash") and len(params) == 2:
            tag, full = params
            numbered = method == "eth_getBlockByNumber" and tag in (height, "latest")
            hashed = method == "eth_getBlockByHash" and self._block_hash and tag == self._block_hash
            if type(full) is bool and (numbered or hashed):
                return "eth_getBlockByNumber", [height, full]
        if method in STATE_METHODS and len(params) == STATE_METHODS[method]:
            tag = params[-1]
            if isinstance(tag, dict):
                tag = tag.get("blockHash", tag.get("blockNumber"))
            if tag in (height, "latest") or self._block_hash and tag == self._block_hash:
                if method == "eth_call":
                    call = params[0]
                    if (not isinstance(call, dict) or set(call) != {"to", "data"}
                            or call["to"].lower() != MULTICALL or not re.fullmatch(r"0x[0-9a-fA-F]*", call["data"])):
                        raise ValueError("Expected a pinned Multicall3 read")
                elif not re.fullmatch(r"0x[0-9a-fA-F]{40}", params[0]):
                    raise ValueError("Invalid account address")
                if method == "eth_getStorageAt" and not re.fullmatch(r"0x[0-9a-fA-F]{1,64}", params[1]):
                    raise ValueError("Invalid storage slot")
                return method, [*params[:-1], height]
        raise ValueError(f"Unsupported method or block: {method}")

    def _decode(self, payload, raw):
        batch = isinstance(payload, list)
        calls = payload if batch else [payload]
        reply = json.loads(raw)
        items = reply if batch and isinstance(reply, list) else [reply]
        by_id = {}
        for item in items:
            if not isinstance(item, dict) or item.get("jsonrpc") != "2.0":
                raise ValueError("Invalid JSON-RPC reply")
            error = item.get("error")
            if isinstance(error, dict):
                if error.get("code") in (429, -32005) or "rate limit" in str(error).lower():
                    raise RateLimit("Upstream JSON-RPC rate limit")
                raise ValueError(f"Upstream JSON-RPC error: {error.get('code')} {error.get('message')}")
            if type(item.get("id")) is not int or item["id"] in by_id or item.get("result") is None:
                raise ValueError("Missing result or invalid JSON-RPC ID")
            by_id[item["id"]] = item["result"]
        if set(by_id) != {call["id"] for call in calls}:
            raise ValueError("Upstream reply IDs do not match the requests")
        results = {}
        for call in calls:
            method, params = self._pinned(call["method"], call["params"])
            if (method, params) != (call["method"], call["params"]):
                raise ValueError("Stored request does not contain the pinned block")
            result = by_id[call["id"]]
            if method == "eth_getBlockByNumber":
                if (not isinstance(result, dict) or result.get("number") != hex(BLOCK)
                        or not re.fullmatch(r"0x[0-9a-f]{64}", str(result.get("hash")))
                        or self._block_hash and self._block_hash != result["hash"]):
                    raise ValueError(f"Header differs from pinned block {BLOCK}")
            elif method == "eth_chainId":
                if result != "0x1":
                    raise ValueError("Expected Ethereum mainnet")
            else:
                if method == "eth_getStorageAt":
                    pattern = r"0x[0-9a-fA-F]{64}"
                elif method in ("eth_getCode", "eth_call"):
                    pattern = r"0x(?:[0-9a-fA-F]{2})*"
                else:
                    pattern = r"0x[0-9a-fA-F]+"
                if not isinstance(result, str) or not re.fullmatch(pattern, result):
                    raise ValueError(f"Invalid hex result for {method}")
            results[canonical([method, params])] = result
        return results

    def _remember(self, results):
        for key, result in results.items():
            if key in self._cache and self._cache[key] != result:
                raise ValueError("Conflicting results for a pinned request")
            if json.loads(key)[0] == "eth_getBlockByNumber":
                if self._block_hash and self._block_hash != result["hash"]:
                    raise ValueError("Conflicting pinned block hashes")
                self._block_hash = result["hash"]
            self._cache[key] = result

    def verify(self):
        """Read accepted values from their raw bodies for both online and offline checks."""
        self._cache.clear()
        self._block_hash = None
        count = 0
        rows = self.db.execute(
            "SELECT request, attempt, utc, http_status, raw_zlib, transport_error, accepted "
            "FROM attempts WHERE host = ? ORDER BY rowid", (self.host,)
        )
        last_attempt = {}
        for request, attempt, utc, status, compressed, error, accepted in rows:
            count += 1
            if attempt != last_attempt.get(request, 0) + 1 or datetime.fromisoformat(utc).utcoffset().total_seconds() != 0:
                raise ValueError("Invalid attempt number or UTC time")
            last_attempt[request] = attempt
            payload = json.loads(request)
            for call in payload if isinstance(payload, list) else [payload]:
                if self._pinned(call["method"], call["params"]) != (call["method"], call["params"]):
                    raise ValueError("Unexpected request in fork evidence")
            if compressed is None:
                if accepted or not error:
                    raise ValueError("Missing HTTP response body")
                continue
            raw = zlib.decompress(compressed)
            if accepted:
                if status != 200 or error:
                    raise ValueError("Accepted result has no successful HTTP reply")
                self._remember(self._decode(payload, raw))
        digest = hashlib.sha256()
        for method, params, result in self.reads():
            digest.update((canonical([method, params, result]) + "\n").encode())
        return {"requests": count, "successful_reads": len(self._cache), "sha256": digest.hexdigest()}

    def reads(self):
        for key in sorted(self._cache):
            method, params = json.loads(key)
            yield method, params, self._cache[key]

    def _fetch(self, keys):
        calls = [{"method": method, "params": params, "jsonrpc": "2.0", "id": i}
                 for i, (method, params) in enumerate(map(json.loads, keys), 1)]
        payload = calls[0] if len(calls) == 1 else calls
        request = canonical(payload)
        http = Request(self.provider, request.encode(), {
            "Content-Type": "application/json", "User-Agent": "onchain-arb/lesson-26", "Accept-Encoding": "identity",
        })
        previous, = self.db.execute(
            "SELECT COALESCE(MAX(attempt), 0) FROM attempts WHERE host = ? AND request = ?", (self.host, request)
        ).fetchone()
        max_attempts = 7
        for i in range(max_attempts):
            utc = datetime.now(timezone.utc).isoformat()
            status = retry_after = raw = transport_error = None
            results = None
            retry = False
            try:
                try:
                    response = open_rpc(http, timeout=30)
                except HTTPError as exc:
                    response = exc
                with response:
                    status = response.code
                    retry_after = response.headers.get("Retry-After")
                    raw = response.read()
                if status != 200:
                    retry = status in (408, 429, 500, 502, 503, 504)
                    raise ValueError(f"HTTP {status}")
                results = self._decode(payload, raw)
            except (OSError, ValueError, IncompleteRead) as exc:
                failure = exc
                if isinstance(exc, IncompleteRead):
                    raw = exc.partial
                if raw is None or isinstance(exc, IncompleteRead):
                    transport_error = type(exc).__name__
                retry = retry or isinstance(exc, (OSError, RateLimit, IncompleteRead))
            with self.db:
                self.db.execute(
                    "INSERT INTO attempts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (self.host, request, previous + i + 1, utc, status, retry_after,
                     zlib.compress(raw) if raw is not None else None, transport_error, int(results is not None)),
                )
            if results is not None:
                self._remember(results)
                return
            if not retry or i + 1 == max_attempts:
                raise RuntimeError(f"{self.host} failed to serve {calls[0]['method']}: {failure}") from failure
            time.sleep(retry_delay(retry_after, 2**i))

    def _read_many(self, calls):
        keys = [canonical(self._pinned(method, params)) for method, params in calls]
        missing = list(dict.fromkeys(key for key in keys if key not in self._cache))
        if missing:
            if self.offline:
                raise ValueError(f"Missing recorded request: {missing[0]}")
            self._fetch(missing)
        return [self._cache[key] for key in keys]

    def read(self, method, params):
        return self._read_many([(method, params)])[0]

    def _answer(self, request):
        batch = isinstance(request, list)
        calls = request if batch else [request]
        replies = [{"jsonrpc": "2.0", "id": call.get("id")} for call in calls]
        try:
            # Forge asks the local fork for its height. All upstream block reads name that height.
            remote = [(call["method"], call.get("params", [])) for call in calls if call["method"] != "eth_blockNumber"]
            values = iter(self._read_many(remote))
            for call, reply in zip(calls, replies):
                reply["result"] = hex(BLOCK) if call["method"] == "eth_blockNumber" else next(values)
        except (RuntimeError, ValueError, TypeError, KeyError) as error:
            for reply in replies:
                reply["error"] = {"code": -32000, "message": str(error)}
        return replies if batch else replies[0]

    @contextmanager
    def endpoint(self):
        answer = self._answer

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                response = canonical(answer(json.loads(body))).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(response)))
                self.end_headers()
                with suppress(BrokenPipeError, ConnectionResetError):
                    self.wfile.write(response)

            def log_message(self, *args):
                pass

        # One upstream POST at a time. If Forge supplies a batch, keep it as one POST.
        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield f"http://127.0.0.1:{server.server_port}"
            finally:
                server.shutdown()
                thread.join()
