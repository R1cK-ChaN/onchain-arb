"""Cache pinned Ethereum reads. Only the listed read methods may leave this process."""

import gzip
import hashlib
import http.client
import json
from email.utils import parsedate_to_datetime
from pathlib import Path
import tempfile
import time
import urllib.error
from urllib.parse import quote
import urllib.request

DATA = Path(__file__).resolve().parent / "data"
PUBLIC_NODE = "https://rpc.mevblocker.io/archive"
METHODS = {
    "eth_chainId", "eth_getBlockByNumber", "eth_getLogs", "eth_call",
    "eth_getBlockReceipts", "eth_getTransactionReceipt", "trace_transaction", "trace_replayTransaction",
}


class ReadError(RuntimeError):
    pass


def retry_delay(header, fallback):
    if not header:
        return fallback
    try:
        seconds = int(header)
    except ValueError:
        try:
            seconds = parsedate_to_datetime(header).timestamp() - time.time()
        except (TypeError, ValueError, OverflowError):
            return fallback
    return max(fallback, seconds)


def save_cache(path, result):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        name = Path(tmp.name)
    try:
        with gzip.open(name, "wt") as stream:
            json.dump(result, stream, separators=(",", ":"))
        name.replace(path)
    finally:
        name.unlink(missing_ok=True)


class Rpc:
    def __init__(self, url=PUBLIC_NODE, *, offline=False, directory=DATA):
        self.url = url
        self.offline = offline
        # Older, unscoped entries cannot establish which endpoint supplied them.
        self.directory = directory / "rpc" / quote(url, safe="")
        self.directory.mkdir(parents=True, exist_ok=True)
        self.requests = 0
        self.next_id = 1

    def __call__(self, method, params, *, fresh=False, decode=lambda result: result):
        if method not in METHODS:
            raise ValueError(f"Unsupported read method {method}")
        key = json.dumps([method, params], sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(key.encode()).hexdigest()
        path = self.directory / f"{method}-{digest}.json.gz"
        if path.exists() and (self.offline or not fresh):
            try:
                with gzip.open(path, "rt") as stream:
                    return decode(json.load(stream))
            except (OSError, EOFError, ValueError, TypeError, KeyError, AttributeError):
                if self.offline:
                    raise
        if self.offline:
            raise ReadError(f"No cached {method} response for {digest[:12]}")
        request_id = self.next_id
        self.next_id += 1
        request = urllib.request.Request(
            self.url,
            headers={"Content-Type": "application/json", "User-Agent": "onchain-arb-lesson-34"},
            data=json.dumps({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}).encode(),
        )
        for attempt in range(4):
            time.sleep(0.15)
            self.requests += 1
            delay = 2 ** (attempt + 1)
            try:
                with urllib.request.urlopen(request, timeout=35) as response:
                    reply = json.load(response)
            except urllib.error.HTTPError as exc:
                message = f"HTTP {exc.code}"
                if exc.code not in (408, 429, 500, 502, 503, 504):
                    raise ReadError(f"{method}: {message}") from exc
                delay = retry_delay(exc.headers.get("Retry-After") if exc.headers else None, delay)
            except (OSError, EOFError, http.client.IncompleteRead, json.JSONDecodeError, UnicodeDecodeError) as exc:
                message = str(exc)
            else:
                if not isinstance(reply, dict) or type(reply.get("id")) is not int or reply["id"] != request_id:
                    raise ValueError(f"{method}: expected JSON-RPC id {request_id}")
                if "error" not in reply:
                    raw = reply.get("result")
                    if raw is None:
                        raise ReadError(f"{method}: missing result")
                    result = decode(raw)
                    save_cache(path, raw)
                    return result
                error = reply["error"]
                message = str(error)
                code = error.get("code") if isinstance(error, dict) else None
                if code not in (429, -32005) and not any(
                        word in message.lower() for word in ("rate limit", "too many requests", "429")):
                    raise ReadError(f"{method}: {message}")
            if attempt < 3:
                time.sleep(delay)
        raise ReadError(f"{method}: {message} (after four attempts)")
