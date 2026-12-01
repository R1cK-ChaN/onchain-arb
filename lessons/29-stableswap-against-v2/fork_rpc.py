"""Serve one pinned block to Forge and replay its exact loopback HTTP exchanges."""

import gzip
import json
import re
import sys
from contextlib import contextmanager, suppress
from datetime import datetime, timezone
from functools import partial
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

from snapshot import BLOCK, BLOCK_HASH

STATE_READS = {"eth_getCode", "eth_getBalance", "eth_getTransactionCount", "eth_getStorageAt"}


def pinned(method, params):
    """Forward only the methods and arguments needed by Forge at the published block."""
    if method == "eth_chainId" and not params:
        return method, []
    if method in ("eth_getBlockByNumber", "eth_getBlockByHash") and len(params) == 2:
        tag, full = params
        allowed = (hex(BLOCK), "latest") if method == "eth_getBlockByNumber" else (BLOCK_HASH,)
        if tag in allowed and type(full) is bool:
            return "eth_getBlockByNumber", [hex(BLOCK), full]
    if method in STATE_READS and len(params) == (3 if method == "eth_getStorageAt" else 2):
        tag = params[-1]
        if isinstance(tag, dict):
            if set(tag) not in ({"blockHash"}, {"blockHash", "requireCanonical"}, {"blockNumber"}):
                raise ValueError("unexpected block identifier")
            if "requireCanonical" in tag and type(tag["requireCanonical"]) is not bool:
                raise ValueError("unexpected block identifier")
            tag = tag.get("blockHash", tag.get("blockNumber"))
        if tag not in (BLOCK_HASH, hex(BLOCK), "latest") or not re.fullmatch("0x[0-9a-fA-F]{40}", params[0]):
            raise ValueError("unexpected fork block or account")
        if method == "eth_getStorageAt" and not re.fullmatch("0x[0-9a-fA-F]{1,64}", params[1]):
            raise ValueError("unexpected fork storage slot")
        return method, [*params[:-1], hex(BLOCK)]
    raise ValueError(f"unsupported fork method or block: {method}")


def check_read(method, result):
    if method == "eth_getBlockByNumber":
        if not isinstance(result, dict) or (result.get("number"), result.get("hash")) != (hex(BLOCK), BLOCK_HASH):
            raise ValueError("pinned fork header differs")
    elif method == "eth_chainId":
        if result != "0x1":
            raise ValueError("unexpected chain ID for the fork")
    else:
        pattern = {"eth_getCode": "0x(?:[0-9a-fA-F]{2})*", "eth_getStorageAt": "0x[0-9a-fA-F]{64}"}
        if not isinstance(result, str) or not re.fullmatch(pattern.get(method, "0x[0-9a-fA-F]+"), result):
            raise ValueError(f"invalid {method} result")
    return result


def answer(request, evidence, methods):
    if request.get("jsonrpc") != "2.0" or type(request.get("id")) is not int:
        raise ValueError("invalid Forge request")
    if set(request) - {"jsonrpc", "id", "method", "params"}:
        raise ValueError("unexpected fields in Forge request")
    method, params = request["method"], request.get("params", [])
    if params is None and method == "anvil_nodeInfo":
        params = []
    if not isinstance(params, list):
        raise ValueError("unexpected Forge request parameters")
    response = {"jsonrpc": "2.0", "id": request["id"]}
    if method == "eth_blockNumber" and not params:
        return dict(response, result=hex(BLOCK))
    # Foundry probes optional Anvil and combined account methods before using standard RPC.
    if method == "eth_getAccountInfo":
        pinned("eth_getBalance", params)
    if (method == "anvil_nodeInfo" and not params) or method == "eth_getAccountInfo":
        return dict(response, error={"code": -32601, "message": f"unsupported method: {method}"})
    method, params = pinned(method, params)
    result = evidence.call(method, params, decode=partial(check_read, method))
    methods.add(method)
    return dict(response, result=result)


def response_bytes(body, evidence, methods):
    request = json.loads(body)
    if isinstance(request, list):
        result = [answer(row, evidence, methods) for row in request]
    else:
        result = answer(request, evidence, methods)
    return json.dumps(result).encode()


def record_exchange(body, evidence, methods, tape):
    when = datetime.now(timezone.utc).isoformat()
    response = response_bytes(body, evidence, methods)
    row = {"provider": "127.0.0.1", "utc": when, "attempt": 1, "http_status": 200, "retry_after": None,
           "request": body.decode("utf-8"), "response": response.decode("utf-8")}
    tape.write(json.dumps(row, separators=(",", ":")) + "\n")
    return response


@contextmanager
def fork_endpoint(evidence, tape):
    """Serialize upstream reads and record request and response bodies sent over loopback."""
    methods = set()
    errors = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            try:
                response = record_exchange(body, evidence, methods, tape)
            except (ValueError, OSError, KeyError, TypeError, RuntimeError) as error:
                errors.append(str(error))
                print(f"Fork read failed: {error}", file=sys.stderr)
                self.send_error(502)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            with suppress(BrokenPipeError, ConnectionResetError):
                self.wfile.write(response)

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
    if errors:
        raise RuntimeError(f"fork proxy: {errors[0]}")


def check_transcript(path, evidence):
    methods = set()
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if (row["provider"], row["http_status"], row["attempt"], row["retry_after"]) != ("127.0.0.1", 200, 1, None):
                raise ValueError("unexpected loopback request metadata")
            if datetime.fromisoformat(row["utc"]).utcoffset() != timezone.utc.utcoffset(None):
                raise ValueError("expected UTC in loopback evidence")
            actual = response_bytes(row["request"].encode(), evidence, methods)
            if actual != row["response"].encode():
                raise ValueError("saved Forge response differs from the archived read")
    if not (STATE_READS | {"eth_getBlockByNumber", "eth_chainId"}).issubset(methods):
        raise ValueError("incomplete fork reads")
