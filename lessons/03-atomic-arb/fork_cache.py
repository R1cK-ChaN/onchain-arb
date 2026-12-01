"""Record the exact public replies that supply one local Foundry fork."""

from collections import Counter
from contextlib import contextmanager, suppress
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
from http.client import HTTPException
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


PUBLIC_RPC = "https://ethereum-rpc.publicnode.com"
PUBLIC_ENDPOINTS = {PUBLIC_RPC, "https://eth.drpc.org", "https://rpc.mevblocker.io/archive"}
STATE_PARAMS = {
    "eth_call": 2, "eth_getBalance": 2, "eth_getCode": 2,
    "eth_getStorageAt": 3, "eth_getTransactionCount": 2,
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY,
    provider TEXT NOT NULL,
    host TEXT NOT NULL,
    utc TEXT NOT NULL,
    attempt INTEGER NOT NULL,
    request BLOB NOT NULL,
    http_status INTEGER,
    retry_after TEXT,
    response BLOB,
    response_sha256 TEXT,
    accepted INTEGER NOT NULL
)
"""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def post(provider, body):
    request = Request(provider, body, {"Content-Type": "application/json", "User-Agent": "onchain-arb/lesson-03"})
    try:
        response = build_opener(NoRedirect()).open(request, timeout=30)
    except HTTPError as exc:
        response = exc
    with response:
        return response.status, response.headers.get("Retry-After"), response.read()


def retry_delay(header, attempt):
    delay = 2 ** (attempt - 1)
    if header:
        try:
            seconds = int(header) if header.isdecimal() else parsedate_to_datetime(header).timestamp() - time.time()
            return max(delay, seconds)
        except (ValueError, TypeError, OverflowError):
            pass
    return delay


def encoded(obj):
    return json.dumps(obj, separators=(",", ":"), sort_keys=True).encode()


def as_list(obj):
    return obj if isinstance(obj, list) else [obj]


def hex_data(value, digits=None):
    return (isinstance(value, str) and re.fullmatch(r"0x[0-9a-fA-F]*", value) is not None
            and len(value) % 2 == 0 and (digits is None or len(value) == digits + 2))


class RateLimited(ValueError):
    pass


class ForkCache:
    """Resume from successful raw replies; the offline reader opens SQLite read-only."""

    def __init__(self, data_dir, block, provider=PUBLIC_RPC, *, offline=False):
        if provider not in PUBLIC_ENDPOINTS:
            raise ValueError("use one of the supported account-free Ethereum RPC endpoints")
        self.path = Path(data_dir) / f"fork-{block}.sqlite3"
        self.block = block
        self.provider = provider
        self.offline = offline
        self.last_post = 0
        self.values = {}
        self.block_hash = None

    def __enter__(self):
        if self.offline:
            self.db = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(self.path, check_same_thread=False)
            self.db.execute(SCHEMA)
        self.db.row_factory = sqlite3.Row
        try:
            self._load()
        except BaseException:
            self.db.close()
            raise
        return self

    def __exit__(self, *exc):
        self.db.close()

    def _pin(self, method, params):
        if method in ("eth_chainId", "net_version") and params == []:
            return method, params
        if not isinstance(params, list):
            raise ValueError("expected positional RPC parameters")
        tag = hex(self.block)
        if method in ("eth_getBlockByNumber", "eth_getBlockByHash") and len(params) == 2:
            ref, full = params
            if type(full) is bool:
                if method == "eth_getBlockByHash" and self.block_hash and ref == self.block_hash:
                    return method, params
                if method == "eth_getBlockByNumber" and ref in (tag, "latest"):
                    return method, [tag, full]
        if len(params) == STATE_PARAMS.get(method):
            addr = params[0]
            if method == "eth_call":
                if (not isinstance(addr, dict) or set(addr) - {"to", "data", "input"}
                        or not hex_data(addr.get("data", addr.get("input")))):
                    raise ValueError("invalid eth_call parameters")
                addr = addr.get("to")
            if not hex_data(addr, 40):
                raise ValueError("invalid account address")
            if method == "eth_getStorageAt" and not re.fullmatch(r"0x[0-9a-fA-F]{1,64}", params[1]):
                raise ValueError("invalid storage slot")
            ref = params[-1]
            if isinstance(ref, dict):
                ref = ref.get("blockHash", ref.get("blockNumber"))
            if ref in (tag, "latest") or (self.block_hash and ref == self.block_hash):
                return method, [*params[:-1], tag]
        raise ValueError(f"unsupported RPC method or block for {method}")

    def _value(self, method, result):
        if method.startswith("eth_getBlock"):
            if (not isinstance(result, dict) or result.get("number") != hex(self.block)
                    or not hex_data(result.get("hash"), 64)
                    or self.block_hash and result["hash"] != self.block_hash):
                raise ValueError("RPC header does not match the pinned block")
        elif method == "eth_chainId" or method == "net_version":
            if result != ("0x1" if method == "eth_chainId" else "1"):
                raise ValueError("unexpected chain ID")
        elif method in ("eth_getBalance", "eth_getTransactionCount"):
            if not isinstance(result, str) or re.fullmatch(r"0x[0-9a-fA-F]+", result) is None:
                raise ValueError(f"invalid quantity in {method}")
        elif not hex_data(result, 64 if method == "eth_getStorageAt" else None):
            raise ValueError(f"invalid hex data in {method}")
        return result

    def _decode(self, request, response):
        calls = as_list(json.loads(request))
        body = json.loads(response)
        replies = {}
        for item in as_list(body):
            if not isinstance(item, dict):
                raise ValueError("invalid RPC envelope")
            if "error" in item:
                error = item["error"]
                if error.get("code") in (429, -32005) or "rate limit" in str(error).lower():
                    raise RateLimited("RPC rate limited this read")
                raise ValueError(f"RPC error: {error}")
            ident = item.get("id")
            if type(ident) is not int or ident in replies or item.get("jsonrpc") != "2.0":
                raise ValueError("invalid RPC response ID or version")
            replies[ident] = item
        if set(replies) != set(range(1, len(calls) + 1)):
            raise ValueError("RPC request and response IDs differ")
        values = {}
        hashes = set()
        for ident, call in enumerate(calls, start=1):
            method, params = self._pin(call["method"], call["params"])
            if call != {"id": ident, "jsonrpc": "2.0", "method": method, "params": params}:
                raise ValueError("invalid stored RPC request")
            result = self._value(method, replies[ident].get("result"))
            key = encoded([method, params])
            if key in self.values and self.values[key] != result:
                raise ValueError("different responses for the same pinned request")
            values[key] = result
            if method.startswith("eth_getBlock"):
                hashes.add(result["hash"])
        if len(hashes) > 1:
            raise ValueError("conflicting block hashes in a batch")
        if hashes:
            self.block_hash = hashes.pop()
        return values

    def _load(self):
        self.values.clear()
        self.block_hash = None
        rows = self.db.execute("SELECT * FROM attempts WHERE provider = ? ORDER BY id", (self.provider,))
        for row in rows:
            response = row["response"]
            digest = sha256(response).hexdigest() if response is not None else None
            if row["host"] != urlsplit(self.provider).hostname or digest != row["response_sha256"]:
                raise ValueError("damaged RPC evidence")
            if row["accepted"]:
                if row["http_status"] != 200 or response is None:
                    raise ValueError("missing successful HTTP response")
                self.values.update(self._decode(row["request"], response))

    def _fetch(self, calls):
        envelopes = [{"jsonrpc": "2.0", "id": i, "method": m, "params": p} for i, (m, p) in enumerate(calls, 1)]
        body = encoded(envelopes if len(calls) > 1 else envelopes[0])
        # Keep at most one public request in flight, even with parallel Forge tests.
        for attempt in range(1, 6):
            remaining = self.last_post + 0.125 - time.monotonic()
            if remaining > 0:
                time.sleep(remaining)
            self.last_post = time.monotonic()
            utc = datetime.now(timezone.utc).isoformat()
            status = retry_after = raw = problem = None
            values = {}
            try:
                status, retry_after, raw = post(self.provider, body)
                if status != 200:
                    raise ValueError(f"upstream HTTP {status}")
                values = self._decode(body, raw)
            except (OSError, HTTPException, KeyError, ValueError) as exc:
                problem = exc
            with self.db:
                self.db.execute(
                    "INSERT INTO attempts(provider, host, utc, attempt, request, http_status, retry_after, "
                    "response, response_sha256, accepted) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (self.provider, urlsplit(self.provider).hostname, utc, attempt, body, status, retry_after,
                     raw, sha256(raw).hexdigest() if raw is not None else None, int(problem is None)),
                )
            if problem is None:
                self.values.update(values)
                return
            if attempt == 5 or (status not in (None, 429, 502, 503, 504) and not isinstance(problem, RateLimited)):
                raise problem
            time.sleep(retry_delay(retry_after, attempt))

    def read_many(self, calls):
        pinned = [self._pin(method, params) for method, params in calls]
        keys = [encoded(pair) for pair in pinned]
        missing = {key: pair for key, pair in zip(keys, pinned) if key not in self.values}
        if missing and self.offline:
            raise ValueError(f"missing raw {next(iter(missing.values()))[0]} reply for block {self.block}")
        pairs = list(missing.values())
        for start in range(0, len(pairs), 10):
            self._fetch(pairs[start:start + 10])
        return [self.values[key] for key in keys]

    def read(self, method, params):
        return self.read_many([(method, params)])[0]

    def header(self):
        return self.read("eth_getBlockByNumber", [hex(self.block), False])

    def audit(self):
        """Revalidate raw bytes and bind the complete set of accepted inputs to the run."""
        self._load()
        if not self.block_hash:
            raise ValueError(f"missing header for block {self.block}")
        counts = Counter()
        digest = sha256()
        for key, value in sorted(self.values.items()):
            method, _ = json.loads(key)
            counts[method] += 1
            digest.update(encoded([key.decode(), value]) + b"\n")
        providers = {}
        attempts_digest = sha256()
        for row in self.db.execute("SELECT * FROM attempts ORDER BY id"):
            provider, host, status = row["provider"], row["host"], row["http_status"]
            response = row["response"]
            checksum = sha256(response).hexdigest() if response is not None else None
            utc = datetime.fromisoformat(row["utc"])
            if (provider not in PUBLIC_ENDPOINTS or host != urlsplit(provider).hostname
                    or checksum != row["response_sha256"] or (status is None) != (response is None)
                    or not 1 <= row["attempt"] <= 5 or utc.utcoffset() != timezone.utc.utcoffset(utc)
                    or row["accepted"] not in (0, 1) or row["accepted"] and status != 200):
                raise ValueError("damaged RPC attempt record")
            request = row["request"]
            tally = providers.setdefault(host, {"http_attempts": 0, "rpc_requests": 0, "statuses": {}})
            tally["http_attempts"] += 1
            tally["rpc_requests"] += len(as_list(json.loads(request)))
            label = str(status) if status is not None else "transport_error"
            tally["statuses"][label] = tally["statuses"].get(label, 0) + 1
            attempts_digest.update(encoded([
                row["id"], provider, host, row["utc"], row["attempt"], sha256(request).hexdigest(),
                status, row["retry_after"], checksum, row["accepted"],
            ]) + b"\n")
        selected = providers[urlsplit(self.provider).hostname]
        return {"provider": self.provider, "block": self.block, "block_hash": self.block_hash,
                "http_attempts": selected["http_attempts"], "rpc_requests": selected["rpc_requests"],
                "unique_reads": len(self.values), "methods": dict(sorted(counts.items())),
                "reads_sha256": digest.hexdigest(), "all_providers": providers,
                "attempts_sha256": attempts_digest.hexdigest()}

    @contextmanager
    def endpoint(self):
        if self.offline:
            raise ValueError("offline replay reads SQLite directly")
        cache = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                calls = as_list(payload)
                try:
                    reads = [(c["method"], c.get("params", [])) for c in calls if c["method"] != "eth_blockNumber"]
                    results = iter(cache.read_many(reads))
                    replies = [{"jsonrpc": "2.0", "id": c["id"],
                                "result": hex(cache.block) if c["method"] == "eth_blockNumber" else next(results)}
                               for c in calls]
                except (OSError, HTTPException, TypeError, KeyError, ValueError) as exc:
                    replies = [{"jsonrpc": "2.0", "id": c.get("id"),
                                "error": {"code": -32000, "message": str(exc)}} for c in calls]
                body = encoded(replies if isinstance(payload, list) else replies[0])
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
