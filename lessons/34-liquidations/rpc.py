"""Cache pinned Ethereum reads. Only the listed read methods may leave this process."""

import gzip
import hashlib
import json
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
    "eth_getTransactionReceipt", "trace_transaction", "trace_replayTransaction",
}


class ReadError(RuntimeError):
    pass


class Rpc:
    def __init__(self, url=PUBLIC_NODE, *, offline=False, directory=DATA):
        self.url = url
        self.offline = offline
        # Older, unscoped entries cannot establish which endpoint supplied them.
        self.directory = directory / "rpc" / quote(url, safe="")
        self.directory.mkdir(parents=True, exist_ok=True)
        self.requests = 0

    def __call__(self, method, params):
        if method not in METHODS:
            raise ValueError(f"Unsupported read method {method}")
        key = json.dumps([method, params], sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(key.encode()).hexdigest()
        path = self.directory / f"{method}-{digest}.json.gz"
        # The cached finalized head is a witness for an offline replay.
        fresh = method == "eth_getBlockByNumber" and params[0] == "finalized"
        if path.exists() and (self.offline or not fresh):
            with gzip.open(path, "rt") as stream:
                return json.load(stream)
        if self.offline:
            raise ReadError(f"No cached {method} response for {digest[:12]}")
        request = urllib.request.Request(
            self.url,
            headers={"Content-Type": "application/json", "User-Agent": "onchain-arb-lesson-34"},
            data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode(),
        )
        for attempt in range(4):
            time.sleep(0.15)
            self.requests += 1
            delay = 2 ** (attempt + 1)
            try:
                with urllib.request.urlopen(request, timeout=35) as response:
                    reply = json.load(response)
                if "error" in reply:
                    message = str(reply["error"])
                    if not any(word in message.lower() for word in ("rate limit", "too many requests", "429")):
                        raise ReadError(f"{method}: {message}")
                elif reply.get("result") is None:
                    raise ReadError(f"{method}: missing result")
                else:
                    result = reply["result"]
                    with tempfile.NamedTemporaryFile(dir=self.directory, delete=False) as tmp:
                        with gzip.open(tmp, "wt") as stream:
                            json.dump(result, stream, separators=(",", ":"))
                    Path(tmp.name).replace(path)
                    return result
            except urllib.error.HTTPError as exc:
                message = f"HTTP {exc.code}"
                if exc.code not in (429, 502, 503, 504):
                    raise ReadError(f"{method}: {message}") from exc
                retry = exc.headers.get("Retry-After", "")
                if retry.isdigit():
                    delay = max(delay, int(retry))
            except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
                message = str(exc)
            if attempt < 3:
                time.sleep(delay)
        raise ReadError(f"{method}: {message} (after four attempts)")
