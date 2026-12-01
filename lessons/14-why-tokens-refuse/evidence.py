"""Record the HTTP bytes behind pinned Ethereum reads and replay them by request."""

import argparse
import gzip
import hashlib
import http.client
import json
import sqlite3
import time
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

PROVIDERS = {
    "eth.drpc.org": "/",
    "rpc.mevblocker.io": "/archive",
    "ethereum-rpc.publicnode.com": "/",
}
READS = {
    "eth_chainId", "eth_getBlockByNumber", "eth_getBlockByHash", "eth_call",
    "eth_getBalance", "eth_getStorageAt", "eth_getTransactionCount", "eth_getCode",
}
BATCH_SIZE = 20
SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY, provider TEXT NOT NULL, request TEXT NOT NULL,
    UNIQUE(provider, request)
);
CREATE TABLE IF NOT EXISTS attempts (
    request_id INTEGER NOT NULL, attempt INTEGER NOT NULL, utc TEXT NOT NULL,
    http_status INTEGER, retry_after TEXT, body_gz BLOB, sha256 TEXT, error TEXT,
    complete INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(request_id, attempt)
);
CREATE TABLE IF NOT EXISTS batch_members (
    provider TEXT NOT NULL, request TEXT NOT NULL, batch_id INTEGER NOT NULL,
    member_id INTEGER NOT NULL, PRIMARY KEY(provider, request)
);
"""


class RpcError(RuntimeError):
    pass


def wire(request):
    return json.dumps(request, sort_keys=True, separators=(",", ":"))


def rpc_request(method, params, request_id=1):
    if method not in READS:
        raise ValueError(f"unsupported read: {method}")
    return {"id": request_id, "jsonrpc": "2.0", "method": method, "params": params}


def checked(body, status, batch_size=None):
    if status != 200:
        raise RpcError(f"HTTP {status}")
    payload = json.loads(body)
    if batch_size is None:
        replies = [payload]
        expected = {1}
    else:
        if not isinstance(payload, list):
            if isinstance(payload, dict) and "error" in payload:
                raise RpcError(f"RPC batch error {payload['error']}")
            raise RpcError("expected a JSON-RPC batch reply")
        replies = payload
        expected = set(range(1, batch_size + 1))
    results = {}
    for obj in replies:
        if not isinstance(obj, dict) or obj.get("jsonrpc") != "2.0":
            raise RpcError("invalid JSON-RPC envelope or reply ID")
        index = obj.get("id")
        if type(index) is not int or index not in expected or index in results:
            raise RpcError("invalid or duplicate JSON-RPC reply ID")
        if "error" in obj:
            raise RpcError(f"RPC error {obj['error']}")
        if obj.get("result") is None:
            raise RpcError("missing RPC result")
        results[index] = obj["result"]
    if results.keys() != expected:
        raise RpcError("missing JSON-RPC reply ID")
    return results[1] if batch_size is None else results


def delay(value, attempt):
    backoff = min(60, 5 * 2**attempt)
    if value:
        try:
            return max(backoff, int(value))
        except ValueError:
            try:
                return max(backoff, parsedate_to_datetime(value).timestamp() - time.time())
            except (ValueError, OverflowError, TypeError):
                pass
    return backoff


class Rpc:
    def __init__(self, data_dir, provider="eth.drpc.org", offline=False):
        if provider not in PROVIDERS:
            raise ValueError("unknown public provider")
        self.provider = provider
        self.path = Path(data_dir).resolve() / "rpc-evidence.sqlite3"
        self.offline = offline
        self.connection = None
        self.next_start = 0.0
        if not offline:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with closing(self._open()) as db:
                db.executescript(SCHEMA)

    def _open(self):
        if self.offline:
            return sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)
        return sqlite3.connect(self.path, timeout=60)

    def close(self):
        if self.connection is not None:
            self.connection.close()
            self.connection = None

    def _post(self, request):
        time.sleep(max(0, self.next_start - time.monotonic()))
        self.next_start = time.monotonic() + 0.15
        if self.connection is None:
            self.connection = http.client.HTTPSConnection(self.provider, timeout=40)
        self.connection.request("POST", PROVIDERS[self.provider], body=request.encode(), headers={
            "Content-Type": "application/json", "Accept-Encoding": "identity", "User-Agent": "onchain-arb/lesson-14",
        })
        response = self.connection.getresponse()
        return response.status, response.getheader("Retry-After"), response.read()

    def _cached(self, db, request):
        row = db.execute("""SELECT http_status, body_gz, sha256 FROM attempts a
            JOIN requests r ON r.id = a.request_id WHERE provider=? AND request=?
            AND complete=1 ORDER BY attempt DESC LIMIT 1""", (self.provider, request)).fetchone()
        batch = None
        if row is None:
            # Older evidence files contain only individual exchanges.
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='batch_members'").fetchone():
                return None
            row = db.execute("""SELECT http_status,body_gz,sha256,r.request,m.member_id
                FROM batch_members m JOIN requests r ON r.id=m.batch_id AND r.provider=m.provider
                JOIN attempts a ON a.request_id=r.id
                WHERE m.provider=? AND m.request=? AND a.complete=1
                ORDER BY a.attempt DESC LIMIT 1""", (self.provider, request)).fetchone()
            if row is None:
                return None
            batch = json.loads(row[3])
            member_id = row[4]
            if not isinstance(batch, list) or not 1 <= member_id <= len(batch) <= BATCH_SIZE:
                raise ValueError("damaged batch member index")
            member = batch[member_id - 1]
            if member != {**json.loads(request), "id": member_id}:
                raise ValueError("saved batch does not match the requested read")
        status, packed, digest = row[:3]
        body = gzip.decompress(packed)
        if hashlib.sha256(body).hexdigest() != digest:
            raise ValueError("damaged evidence for RPC read")
        if batch is None:
            return checked(body, status)
        return checked(body, status, len(batch))[member_id]

    def call(self, method, params):
        request = wire(rpc_request(method, params))
        with closing(self._open()) as db:
            result = self._cached(db, request)
            if result is not None:
                return result
            if self.offline:
                raise RpcError(f"missing saved response: {self.provider} {method} {params}")
            return self._fetch(db, request)

    def prefetch(self, calls):
        """Record uncached reads in bounded batches for later individual replay."""
        requests = dict.fromkeys(wire(rpc_request(method, params)) for method, params in calls)
        with closing(self._open()) as db:
            pending = [request for request in requests if self._cached(db, request) is None]
            if self.offline and pending:
                raise RpcError(f"missing saved response: {self.provider} {pending[0]}")
            # dRPC's free endpoint accepts at most three JSON-RPC calls per POST.
            limit = 3 if self.provider == "eth.drpc.org" else BATCH_SIZE
            for start in range(0, len(pending), limit):
                members = pending[start:start + limit]
                batch = [{**json.loads(member), "id": index} for index, member in enumerate(members, 1)]
                self._fetch(db, wire(batch), members)

    def _fetch(self, db, request, members=None):
        batch_size = len(members) if members is not None else None
        for retry in range(6):
            stamp = datetime.now(timezone.utc).isoformat()
            with db:
                db.execute("INSERT OR IGNORE INTO requests(provider, request) VALUES (?,?)",
                           (self.provider, request))
                key, = db.execute("SELECT id FROM requests WHERE provider=? AND request=?",
                                  (self.provider, request)).fetchone()
                number, = db.execute("SELECT COALESCE(MAX(attempt),0)+1 FROM attempts WHERE request_id=?",
                                     (key,)).fetchone()
                db.execute("INSERT INTO attempts(request_id, attempt, utc, error) VALUES (?,?,?,?)",
                           (key, number, stamp, "NoRecordedResponse"))
            retry_after = None
            try:
                status, retry_after, body = self._post(request)
            except (OSError, http.client.HTTPException) as exc:
                self.close()
                with db:
                    db.execute("UPDATE attempts SET error=? WHERE request_id=? AND attempt=?",
                               (type(exc).__name__, key, number))
                if retry >= 3:
                    raise
            else:
                with db:
                    db.execute("""UPDATE attempts SET error=NULL, http_status=?, retry_after=?, body_gz=?, sha256=?
                                  WHERE request_id=? AND attempt=?""",
                               (status, retry_after, gzip.compress(body, mtime=0), hashlib.sha256(body).hexdigest(),
                                key, number))
                try:
                    result = checked(body, status, batch_size)
                except RpcError as exc:
                    throttled = any(hint in str(exc).lower() for hint in ("rate limit", "too many", "429", "-32005"))
                    if retry == 5 or (status < 500 and not throttled):
                        raise
                else:
                    with db:
                        if members is not None:
                            db.executemany("""INSERT OR REPLACE INTO batch_members
                                (provider,request,batch_id,member_id) VALUES (?,?,?,?)""",
                                ((self.provider, item, key, index) for index, item in enumerate(members, 1)))
                        db.execute("UPDATE attempts SET complete=1 WHERE request_id=? AND attempt=?", (key, number))
                    return result
            time.sleep(delay(retry_after, retry))


def request_size(request):
    payload = json.loads(request)
    items = payload if isinstance(payload, list) else [payload]
    if not 1 <= len(items) <= BATCH_SIZE:
        raise ValueError("invalid saved batch size")
    for index, item in enumerate(items, 1):
        if (not isinstance(item, dict) or type(item.get("id")) is not int
                or item.get("id") != index or item.get("jsonrpc") != "2.0"
                or item.get("method") not in READS or not isinstance(item.get("params"), list)):
            raise ValueError("invalid saved JSON-RPC request")
    return len(items) if isinstance(payload, list) else None


def audit(data_dir):
    """Verify every attempt in request/attempt order, holding one HTTP body at a time."""
    rpc = Rpc(data_dir, offline=True)
    counts = {}
    manifest = hashlib.sha256()
    first = last = previous_key = None
    total = bodies = 0
    with closing(rpc._open()) as db:
        db.execute("BEGIN")
        if db.execute("""SELECT 1 FROM requests r WHERE NOT EXISTS
                (SELECT 1 FROM attempts a WHERE a.request_id=r.id) LIMIT 1""").fetchone():
            raise ValueError("saved request has no attempts")
        rows = db.execute("""SELECT a.request_id,r.provider,r.request,a.attempt,a.utc,a.http_status,
                a.retry_after,a.error,a.complete,a.sha256,a.body_gz FROM attempts a
                LEFT JOIN requests r ON r.id=a.request_id ORDER BY a.request_id,a.attempt""")
        for key, host, request, number, utc, status, retry_after, error, complete, digest, packed in rows:
            if host not in PROVIDERS:
                raise ValueError(f"missing or unknown provider for request {key}")
            if key != previous_key:
                batch_size = request_size(request)
                previous_key, previous_number = key, 0
            if number != previous_number + 1:
                raise ValueError(f"nonconsecutive attempt {number} for request {key}")
            previous_number = number
            stamp = datetime.fromisoformat(utc)
            if stamp.tzinfo is None or stamp.utcoffset().total_seconds() != 0:
                raise ValueError(f"invalid UTC for request {key}")
            first = stamp if first is None else min(first, stamp)
            last = stamp if last is None else max(last, stamp)
            if complete not in (0, 1) or (retry_after is not None and not isinstance(retry_after, str)):
                raise ValueError(f"invalid attempt metadata for request {key}")
            host_counts = counts.setdefault(host, {"http_status": Counter(), "transport_error": Counter()})
            if status is None:
                if not isinstance(error, str) or not error or any(v is not None for v in (packed, digest, retry_after)) or complete:
                    raise ValueError(f"incomplete transport outcome for request {key}, attempt {number}")
                host_counts["transport_error"][error] += 1
            else:
                if type(status) is not int or not 100 <= status <= 599 or error is not None or packed is None:
                    raise ValueError(f"missing HTTP body or status for request {key}, attempt {number}")
                body = gzip.decompress(packed)
                if hashlib.sha256(body).hexdigest() != digest:
                    raise ValueError(f"damaged HTTP body for request {key}, attempt {number}")
                if complete:
                    checked(body, status, batch_size)
                bodies += 1
                host_counts["http_status"][str(status)] += 1
            record = [host, request, number, utc, status, retry_after, error, complete, digest]
            manifest.update((wire(record) + "\n").encode())
            total += 1
    if not total:
        raise ValueError("no saved HTTP attempts")
    return {"attempts": total, "raw_bodies": bodies, "first_utc": first.isoformat(), "last_utc": last.isoformat(),
            "providers": counts, "manifest_sha256": manifest.hexdigest()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Verify every recorded HTTP attempt without network access.")
    parser.add_argument("--offline", action="store_true", required=True)
    parser.parse_args()
    print(json.dumps(audit(Path(__file__).resolve().with_name("data")), sort_keys=True, indent=2))
