"""Serve one mainnet block to Foundry and keep its read-only inputs for replay."""

import json
import threading
import time
from contextlib import contextmanager, suppress
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

BLOCK = 26_499_325
BLOCK_HASH = "0xbdc29cf366b22cd48c0105e3629156505b684a2af4f0bb6dad6a009fee34a0f0"
PUBLIC_RPC = "https://eth.drpc.org"
DATA = Path(__file__).resolve().parent / "data"
STATE_READS = {
    "eth_getBalance", "eth_getCode", "eth_getTransactionCount", "eth_getStorageAt",
    "eth_getProof", "eth_call",
}


def pinned_read(method, params):
    if method in ("eth_chainId", "net_version"):
        return not params
    if method in ("eth_getBlockByNumber", "eth_getBlockByHash"):
        return params[0] in (hex(BLOCK), BLOCK_HASH)
    if method in STATE_READS:
        tag = params[-1]
        if isinstance(tag, dict):
            tag = tag.get("blockHash", tag.get("blockNumber"))
        return tag in (hex(BLOCK), BLOCK_HASH)
    return False


def fetch(method, params):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    request = Request(PUBLIC_RPC, body, {"Content-Type": "application/json", "User-Agent": "onchain-arb-lesson-27"})
    for delay in (1, 2, 4, 8):
        try:
            with urlopen(request, timeout=30) as response:
                reply = json.load(response)
            error = reply.get("error", {})
            if error.get("code") not in (429, -32005) and "rate limit" not in str(error).lower():
                return reply
        except HTTPError as error:
            if error.code != 429:
                raise
        time.sleep(delay)
    raise RuntimeError(f"{method} still rate-limited after four attempts")


@contextmanager
def cached_endpoint(offline):
    path = DATA / f"mainnet-{BLOCK}.json"
    if offline and not path.exists():
        raise FileNotFoundError(f"Run measure.py once online to populate {path}")
    DATA.mkdir(exist_ok=True)
    saved = json.loads(path.read_text()) if path.exists() else {}

    def answer(call):
        method, params = call["method"], call.get("params", [])
        reply = {"jsonrpc": "2.0", "id": call["id"]}
        if method == "eth_blockNumber":
            return dict(reply, result=hex(BLOCK))
        if not pinned_read(method, params):
            return dict(reply, error={"code": -32601, "message": f"Only pinned reads are served: {method}"})
        key = json.dumps([method, params], sort_keys=True)
        if saved.get(key) is None:
            if offline:
                raise RuntimeError(f"Missing cached {method} at block {BLOCK}")
            result = fetch(method, params)
            if "error" in result:
                return dict(reply, error=result["error"])
            if result["result"] is None:
                return dict(reply, result=None)
            saved[key] = result["result"]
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
