"""Serve Foundry the read-only inputs for this lesson's pinned fork."""

from collections import Counter
from contextlib import closing, contextmanager, suppress
from datetime import timezone
from email.utils import parsedate_to_datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
from shutil import which
import sqlite3
import subprocess
import sys
from threading import Thread
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent
BLOCK = 26_499_325
BLOCK_HASH = "0xbdc29cf366b22cd48c0105e3629156505b684a2af4f0bb6dad6a009fee34a0f0"
PUBLIC_RPC = "https://eth.drpc.org"
STATE_READS = {"eth_getBalance": 2, "eth_getCode": 2, "eth_getStorageAt": 3, "eth_getTransactionCount": 2}


def pinned_read(method, params):
    if len(params) == 2:
        if method == "eth_getBlockByHash" and params[0] == BLOCK_HASH:
            return "eth_getBlockByNumber", [hex(BLOCK), params[1]]
        if method == "eth_getBlockByNumber" and params[0] in ("latest", hex(BLOCK)):
            return method, [hex(BLOCK), params[1]]
    if len(params) == STATE_READS.get(method):
        block = params[-1]
        if isinstance(block, dict):
            block = block.get("blockHash", block.get("blockNumber"))
        if block in ("latest", hex(BLOCK), BLOCK_HASH):
            return method, [*params[:-1], hex(BLOCK)]
    raise ValueError(f"unsupported read or block: {method}")


def retry_delay(header, attempt):
    delay = 2**attempt
    if not header:
        return delay
    try:
        seconds = int(header)
    except ValueError:
        try:
            deadline = parsedate_to_datetime(header)
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=timezone.utc)
            seconds = deadline.timestamp() - time.time()
        except (ValueError, TypeError, OverflowError):
            return delay
    return max(delay, seconds)


def fetch(method, params, counts=None):
    if counts is None:
        counts = Counter()
    request_id = 1
    payload = json.dumps({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}).encode()
    request = Request(PUBLIC_RPC, payload, {"Content-Type": "application/json", "User-Agent": "onchain-arb/lesson-28"})
    for attempt in range(5):
        counts["upstream"] += 1
        try:
            with urlopen(request, timeout=30) as response:
                reply = json.load(response)
        except HTTPError as exc:
            if exc.code != 429 or attempt == 4:
                raise
            time.sleep(retry_delay(exc.headers.get("Retry-After"), attempt))
            continue
        response_id = reply.get("id") if isinstance(reply, dict) else None
        if type(response_id) is not int or response_id != request_id:
            raise ValueError("upstream JSON-RPC response ID does not match request")
        if "error" in reply:
            error = reply["error"]
            if attempt < 4 and ("rate limit" in str(error).lower() or error.get("code") in (429, -32005)):
                time.sleep(2**attempt)
                continue
            raise ValueError(str(error))
        result = reply["result"]
        if result is None:
            raise ValueError(f"upstream has no data for {method} at {BLOCK}")
        if method == "eth_getBlockByNumber":
            if result.get("hash") != BLOCK_HASH or result.get("number") != hex(BLOCK):
                raise ValueError(f"upstream did not return block {BLOCK} with the pinned hash")
        return result


@contextmanager
def fork_cache(*, offline=False):
    """Start a loopback RPC. Cache successful public reads under data/."""
    data = ROOT / "data"
    data.mkdir(exist_ok=True)
    cache_only = offline or os.environ.get("FORK_CACHE_ONLY") == "1"
    counts = Counter()
    with closing(sqlite3.connect(data / f"fork-{BLOCK}.sqlite3", timeout=30, check_same_thread=False)) as db:
        db.execute("CREATE TABLE IF NOT EXISTS reads (request TEXT PRIMARY KEY, result TEXT NOT NULL)")

        def reply(request):
            envelope = {"jsonrpc": "2.0", "id": request.get("id")}
            method = request.get("method")
            if method in ("eth_chainId", "eth_blockNumber"):
                return {**envelope, "result": "0x1" if method == "eth_chainId" else hex(BLOCK)}
            try:
                method, params = pinned_read(method, request.get("params", []))
            except (ValueError, KeyError, IndexError, TypeError):
                return {**envelope, "error": {"code": -32601, "message": f"unsupported method or block: {method}"}}
            key = json.dumps([method, params], separators=(",", ":"))
            row = db.execute("SELECT result FROM reads WHERE request = ?", (key,)).fetchone()
            if row:
                counts["hits"] += 1
                return {**envelope, "result": json.loads(row[0])}
            counts["misses"] += 1
            if cache_only:
                return {**envelope, "error": {"code": -32000, "message": f"fork cache miss: {key}"}}
            try:
                result = fetch(method, params, counts)
            except (OSError, URLError, ValueError, KeyError) as exc:
                return {**envelope, "error": {"code": -32000, "message": f"{method}: {exc}"}}
            with db:
                db.execute("INSERT OR IGNORE INTO reads VALUES (?, ?)", (key, json.dumps(result)))
            return {**envelope, "result": result}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                response = [reply(item) for item in request] if isinstance(request, list) else reply(request)
                body = json.dumps(response).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                # Foundry sometimes cancels redundant reads as a test finishes.
                with suppress(BrokenPipeError, ConnectionResetError):
                    self.wfile.write(body)

            def log_message(self, *args):
                pass

        # One upstream request at a time, even when Foundry fetches in parallel.
        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield f"http://127.0.0.1:{server.server_port}"
            finally:
                server.shutdown()
                thread.join()
                print(f"Fork cache: {counts['upstream']} upstream HTTP requests, "
                      f"{counts['hits']} cache hits, {counts['misses']} cache misses.", file=sys.stderr)


if __name__ == "__main__":
    with fork_cache(offline="--offline" in sys.argv[1:]) as upstream:
        forge = which("forge") or str(Path.home() / ".foundry" / "bin" / "forge")
        command = [forge, "test", "--root", str(ROOT), *sys.argv[1:]]
        env = {**os.environ, "RPC_URL": upstream, "FOUNDRY_NO_STORAGE_CACHING": "true"}
        sys.exit(subprocess.run(command, env=env).returncode)
