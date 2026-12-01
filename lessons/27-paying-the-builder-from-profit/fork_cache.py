"""Serve one mainnet block to Foundry and keep its read-only inputs for replay."""

import json
import threading
import time
from contextlib import contextmanager, suppress
from email.utils import parsedate_to_datetime
from functools import partial
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

BLOCK = 26_499_325
BLOCK_HASH = "0xbdc29cf366b22cd48c0105e3629156505b684a2af4f0bb6dad6a009fee34a0f0"
PUBLIC_RPC = "https://eth.drpc.org"
DATA = Path(__file__).resolve().parent / "data"
HEADER_READS = {"eth_getBlockByNumber", "eth_getBlockByHash"}
STATE_READS = {
    "eth_getBalance", "eth_getCode", "eth_getTransactionCount", "eth_getStorageAt",
    "eth_getProof", "eth_call",
}


def pinned_read(method, params):
    if method in ("eth_chainId", "net_version"):
        return not params
    if method in HEADER_READS:
        return params[0] in (hex(BLOCK), BLOCK_HASH)
    if method in STATE_READS:
        tag = params[-1]
        if isinstance(tag, dict):
            tag = tag.get("blockHash", tag.get("blockNumber"))
        return tag in (hex(BLOCK), BLOCK_HASH)
    return False


def retry_delay(header, backoff):
    if header:
        if header.isdecimal():
            return max(backoff, int(header))
        try:
            return max(backoff, parsedate_to_datetime(header).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError):
            pass
    return backoff


def fetch(method, params, *, requests=None):
    request_id = 1
    body = json.dumps({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}).encode()
    request = Request(PUBLIC_RPC, body, {"Content-Type": "application/json", "User-Agent": "onchain-arb-lesson-27"})
    for attempt in range(4):
        delay = 2 ** attempt
        try:
            if requests is not None:
                requests[method] += 1
            with urlopen(request, timeout=30) as response:
                reply = json.load(response)
            if not isinstance(reply, dict):
                raise RuntimeError(f"{method} expected one JSON-RPC response")
            error = reply.get("error", {})
            if error.get("code") not in (429, -32005) and "rate limit" not in str(error).lower():
                if type(reply.get("id")) is not int or reply["id"] != request_id:
                    raise RuntimeError(f"{method} response ID does not match request ID {request_id}")
                return reply
        except HTTPError as error:
            if error.code != 429:
                raise
            delay = retry_delay(error.headers.get("Retry-After"), delay)
        if attempt < 3:
            time.sleep(delay)
    raise RuntimeError(f"{method} still rate-limited after four attempts")


def matches_pinned_header(header):
    return isinstance(header, dict) and header.get("number") == hex(BLOCK) and header.get("hash") == BLOCK_HASH


@contextmanager
def cached_endpoint(offline, *, requests=None):
    path = DATA / f"mainnet-{BLOCK}.json"
    if offline and not path.exists():
        raise FileNotFoundError(f"Run measure.py once online to populate {path}")
    DATA.mkdir(exist_ok=True)
    saved = json.loads(path.read_text()) if path.exists() else {}
    upstream = fetch if requests is None else partial(fetch, requests=requests)

    def answer(call):
        method, params = call["method"], call.get("params", [])
        reply = {"jsonrpc": "2.0", "id": call["id"]}
        if method == "eth_blockNumber":
            return dict(reply, result=hex(BLOCK))
        if not pinned_read(method, params):
            return dict(reply, error={"code": -32601, "message": f"Only pinned reads are served: {method}"})
        key = json.dumps([method, params], sort_keys=True)
        if method in HEADER_READS and key in saved and not matches_pinned_header(saved[key]):
            del saved[key]
        if saved.get(key) is None:
            if offline:
                raise RuntimeError(f"Missing cached {method} at block {BLOCK}")
            result = upstream(method, params)
            if "error" in result:
                return dict(reply, error=result["error"])
            value = result["result"]
            if value is None:
                return dict(reply, result=None)
            if method in HEADER_READS and not matches_pinned_header(value):
                raise RuntimeError(f"Header does not match pinned block {BLOCK}")
            saved[key] = value
        return dict(reply, result=saved[key])

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            try:
                reply = [answer(call) for call in payload] if isinstance(payload, list) else answer(payload)
            except (OSError, RuntimeError) as error:
                self.send_error(502, str(error))
                return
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
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()
            if not offline:
                temporary = path.with_suffix(".tmp")
                temporary.write_text(json.dumps(saved))
                temporary.replace(path)
