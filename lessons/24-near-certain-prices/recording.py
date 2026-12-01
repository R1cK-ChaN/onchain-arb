"""Public reads for lesson 24. A recording is a directory of timestamped responses."""

import gzip
import hashlib
import http.client
import json
import re
import sys
import tempfile
import time
import zlib
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener


GAMMA = "https://gamma-api.polymarket.com/markets/keyset"
RESOLUTIONS = "https://data-api.polymarket.com/v2/resolutions"
HISTORY = "https://clob.polymarket.com/batch-prices-history"
POLYGON = "https://polygon-bor-rpc.publicnode.com"
CTF = "0x4d97dcd97ec945f40cf65f87097ace5ea0476045"
RESOLUTION_TOPIC = "0xb44d84d3289691f71497564b85d4233648d9dbae8cbdbb4329f301c3a0185894"
FIRST_BLOCK = 97_847_000
LAST_BLOCK = 98_197_000
END_FROM = "2026-11-24T16:00:00Z"
END_UNTIL = "2026-11-24T22:00:00Z"
WINDOWS = {
    "16-22": (END_FROM, END_UNTIL),
    "17-23": ("2026-11-24T17:00:00Z", "2026-11-24T23:00:00Z"),
}
RESOLVED_FROM = "2026-11-24T00:00:00Z"
RESOLVED_UNTIL = "2026-11-30T00:00:00Z"
LOOKBACK = 6 * 3600
FIDELITY_MINUTES = 1
SAMPLE_LIMIT = 800
DATA = Path(__file__).resolve().parent / "data"
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def epoch(text, *, round_up=False):
    moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if moment.utcoffset() is None:
        raise ValueError(f"timestamp has no timezone: {text}")
    seconds, remainder = divmod(moment - EPOCH, timedelta(seconds=1))
    if round_up:
        # fromisoformat discards digits after microseconds.
        fraction = re.search(r"[.,](\d+)(?=Z|[+-])", text)
        if remainder or (fraction and fraction[1][6:].strip("0")):
            return seconds + 1
    return seconds


def iso(seconds):
    return (EPOCH + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")


def array(value):
    if isinstance(value, str):
        value = json.loads(value, parse_float=Decimal)
    return value if isinstance(value, list) else []


def tokens(market):
    field = {"v1": "clobTokenIds", "v2": "positionIds"}.get(market.get("version"))
    try:
        ids = array(market.get(field))
    except ValueError:
        return []
    if any(type(token) not in (str, int) or not str(token).strip() for token in ids):
        return []
    return ids


def backoff(attempt, retry_after):
    delay = 2 ** attempt
    if not retry_after:
        return delay
    try:
        return max(delay, int(retry_after))
    except ValueError:
        pass
    try:
        return max(delay, parsedate_to_datetime(retry_after).timestamp() - time.time())
    except (ValueError, TypeError, OverflowError):
        return delay


class NoRedirect(HTTPRedirectHandler):
    # A redirect would make another request outside the attempt journal.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def urlopen(request, *, timeout):
    return build_opener(NoRedirect()).open(request, timeout=timeout)


def download(request, attempt):
    """Capture the HTTP body before content decoding, including HTTP errors."""
    try:
        try:
            response = urlopen(request, timeout=45)
        except HTTPError as error:
            response = error
        with response:
            attempt.update(http_status=response.status, retry_after=response.headers.get("Retry-After"),
                           content_encoding=response.headers.get("Content-Encoding"))
            return response.read()
    except http.client.IncompleteRead as error:
        attempt["transport_error"] = type(error).__name__
        return error.partial
    except (OSError, http.client.HTTPException) as error:
        attempt["transport_error"] = type(error).__name__
        return None


def check_reply(endpoint, body, reply, *, legacy=False):
    if isinstance(reply, dict) and "error" in reply:
        raise ValueError(f"public read failed at {endpoint}: {reply['error']}")
    if endpoint != POLYGON:
        return
    if not isinstance(reply, dict) or reply.get("result") is None:
        raise ValueError(f"{body['method']} returned no result")
    if not legacy:
        if reply.get("jsonrpc") != "2.0":
            raise ValueError("unexpected Polygon JSON-RPC version")
        reply_id = reply.get("id")
        if type(reply_id) is not type(body["id"]) or reply_id != body["id"]:
            raise ValueError("Polygon response ID does not match the request")
    if body["method"] == "eth_getLogs" and not isinstance(reply["result"], list):
        raise ValueError("eth_getLogs did not return a list")
    if body["method"] == "eth_getBlockByHash":
        header = reply["result"]
        if not isinstance(header, dict) or str(header.get("hash")).lower() != body["params"][0]:
            raise ValueError("Polygon header hash does not match the resolution log")
        if not re.fullmatch(r"0x[0-9a-fA-F]+", str(header.get("timestamp"))):
            raise ValueError("Polygon header has no valid timestamp")


def json_bytes(data):
    return json.dumps(data, separators=(",", ":"), sort_keys=True).encode()


def atomic_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(data)
    Path(temp.name).replace(path)


def request_key(url, payload):
    return hashlib.sha256(url.encode() + b"\n" + (payload or b"")).hexdigest()


def saved_body(directory, attempt):
    if attempt["sha256"] is None:
        if attempt["read_at"] is not None and not attempt["transport_error"]:
            raise ValueError(f"incomplete recording, missing body digest in {directory}")
        return None
    path = directory / f"attempt-{attempt['attempt']:03}.body.gz"
    try:
        raw = gzip.decompress(path.read_bytes())
    except (OSError, EOFError, zlib.error) as error:
        raise ValueError(f"incomplete recording, unreadable {path}") from error
    if hashlib.sha256(raw).hexdigest() != attempt["sha256"]:
        raise ValueError(f"response digest mismatch for {path}")
    return raw


def decode_reply(endpoint, body, attempt, raw):
    if attempt["transport_error"]:
        raise ValueError(f"public read failed at {endpoint}: {attempt['transport_error']}")
    status = attempt["http_status"]
    if status is None or not 200 <= status < 300:
        raise ValueError(f"HTTP {status} from {endpoint}")
    if (attempt["content_encoding"] or "").lower() == "gzip":
        raw = gzip.decompress(raw)
    reply = json.loads(raw, parse_float=Decimal)
    check_reply(endpoint, body, reply)
    return reply


class Recording:
    def __init__(self, directory, offline):
        self.directory = directory
        self.offline = offline
        self.read_times = []
        self.network_requests = 0

    def read_legacy(self, url, endpoint, query_body, normalized_body):
        # The first recorder keyed some history batches with integer IDs.
        for body in (query_body, normalized_body):
            key = request_key(url, json_bytes(body) if body is not None else None)
            path = self.directory / f"{endpoint.rsplit('/', 1)[1]}-{key}.json.gz"
            if path.exists():
                with gzip.open(path, "rt") as saved:
                    result = json.load(saved, parse_float=Decimal)
                check_reply(endpoint, body, result["body"], legacy=True)
                self.read_times.append(result["read_at"])
                return result["body"]
        raise ValueError(f"incomplete recording, missing {path}")

    def read(self, endpoint, *, query=None, body=None):
        url = endpoint + ("?" + urlencode(query) if query else "")
        original_body = body
        if endpoint == HISTORY and body:
            body = body | {"markets": list(map(str, body["markets"]))}
        raw_dir = self.directory / "raw"
        if self.offline and not raw_dir.exists():
            return self.read_legacy(url, endpoint, original_body, body)
        payload = json_bytes(body) if body is not None else None
        request = Request(url, data=payload, headers={
            "User-Agent": "onchain-arb-lesson-24", "Accept-Encoding": "gzip",
            "Content-Type": "application/json",
        })
        directory = raw_dir / request.host / request_key(url, payload)
        path = directory / "request.json"
        identity = {"provider": request.host, "method": request.get_method(), "url": url, "body": body}
        record = {"request": identity, "attempts": []}
        if path.exists():
            record = json.loads(path.read_bytes())
            if record["request"] != identity:
                raise ValueError(f"request identity mismatch in {path}")
            attempts = record["attempts"]
            for index, attempt in enumerate(attempts, 1):
                if attempt["attempt"] != index:
                    raise ValueError(f"attempt sequence mismatch in {path}")
                raw = saved_body(directory, attempt)
            if attempts and attempt["read_at"] is not None:
                try:
                    reply = decode_reply(endpoint, body, attempt, raw)
                except (ValueError, OSError, EOFError):
                    if self.offline:
                        raise
                else:
                    self.read_times.append(attempt["read_at"])
                    return reply
        if self.offline:
            raise ValueError(f"incomplete recording, missing response for {path}")

        directory.mkdir(parents=True, exist_ok=True)
        attempts = record["attempts"]
        for retry in range(5):
            time.sleep(0.4)
            attempt = {"attempt": len(attempts) + 1, "utc": datetime.now(timezone.utc).isoformat(),
                       "http_status": None, "retry_after": None, "content_encoding": None,
                       "sha256": None, "read_at": None, "transport_error": None}
            attempts.append(attempt)
            atomic_write(path, json_bytes(record))
            self.network_requests += 1
            raw = download(request, attempt)
            attempt["read_at"] = int(time.time())
            if raw is not None:
                filename = f"attempt-{attempt['attempt']:03}.body.gz"
                atomic_write(directory / filename, gzip.compress(raw, compresslevel=3, mtime=0))
                attempt["sha256"] = hashlib.sha256(raw).hexdigest()
            atomic_write(path, json_bytes(record))
            try:
                reply = decode_reply(endpoint, body, attempt, raw)
            except ValueError:
                retryable = attempt["transport_error"] or attempt["http_status"] in (408, 429, 500, 502, 503, 504)
                if not retryable or retry == 4:
                    raise
                delay = backoff(retry, attempt["retry_after"])
                print(f"Retrying public read in {delay:.0f}s", file=sys.stderr)
                time.sleep(delay)
            else:
                self.read_times.append(attempt["read_at"])
                return reply


def cohort(source, window="16-22"):
    end_from, end_until = WINDOWS[window]
    query = dict(closed="true", end_date_min=end_from, end_date_max=end_until,
                 order="id", ascending="true", limit=100)
    candidates = {}
    seen_cursors = set()
    while True:
        page = source.read(GAMMA, query=query)
        for market in page["markets"]:
            if market.get("closed") is not True or not market.get("endDate"):
                continue
            if not epoch(end_from) <= epoch(market["endDate"]) < epoch(end_until):
                continue
            condition = market.get("conditionId")
            sides = tokens(market)
            labels = array(market.get("outcomes"))
            if len(labels) != 2 or not all(isinstance(label, str) and label.strip() for label in labels):
                continue
            if (condition and labels[0].strip() != labels[1].strip() and len(sides) == 2
                    and str(sides[0]) != str(sides[1])):
                candidates.setdefault(condition, market)
        cursor = page.get("next_cursor")
        if not cursor:
            break
        if cursor in seen_cursors:
            raise ValueError("Gamma repeated its page cursor")
        seen_cursors.add(cursor)
        query["after_cursor"] = cursor
    ranked = sorted(candidates, key=lambda key: (hashlib.sha256(key.encode()).digest(), key))
    return len(ranked), [candidates[key] for key in ranked[:SAMPLE_LIMIT]]


def batches(items, size):
    for start in range(0, len(items), size):
        yield items[start:start + size]


def log_timestamp(source, log, timestamps):
    block_hash = (log.get("blockHash") or "").lower()
    stamp = log.get("blockTimestamp")
    if stamp is None:
        if not block_hash:
            raise ValueError(f"CTF log at block {log['blockNumber']} has neither a timestamp nor a hash")
        if block_hash in timestamps:
            return timestamps[block_hash]
        reply = source.read(POLYGON, body={
            "jsonrpc": "2.0", "id": 1, "method": "eth_getBlockByHash", "params": [block_hash, False],
        })
        stamp = reply["result"]["timestamp"]
    timestamp = int(stamp, 16)
    if block_hash:
        timestamps[block_hash] = timestamp
    return timestamp


def ctf_settlements(source, conditions):
    pending = set(conditions)
    recovered = {}
    timestamps = {}
    for first in range(FIRST_BLOCK, LAST_BLOCK + 1, 10000):
        if not pending:
            break
        last = min(first + 9999, LAST_BLOCK)
        result = source.read(POLYGON, body={
            "jsonrpc": "2.0", "id": 1, "method": "eth_getLogs", "params": [{
                "fromBlock": hex(first), "toBlock": hex(last), "address": CTF,
                "topics": [RESOLUTION_TOPIC, sorted(pending)],
            }],
        })
        for log in result["result"]:
            topic, condition = log["topics"][:2]
            block = int(log["blockNumber"], 16)
            if (log["address"].lower() != CTF or topic != RESOLUTION_TOPIC or condition not in pending
                    or log["removed"] or not first <= block <= last):
                raise ValueError("unexpected CTF resolution log")
            data = bytes.fromhex(log["data"][2:])
            words = [int.from_bytes(data[offset:offset + 32], "big") for offset in range(0, len(data), 32)]
            if len(data) != 160 or words[:3] != [2, 64, 2]:
                raise ValueError("unexpected binary payout vector")
            total = sum(words[3:])
            if not total or any(value * 1_000_000 % total for value in words[3:]):
                raise ValueError("CTF payout cannot be expressed in millionths")
            recovered[condition] = {
                "status": "resolved", "payouts": [value * 1_000_000 // total for value in words[3:]],
                "resolved_at": iso(log_timestamp(source, log, timestamps)), "resolved_block": block,
                "ctf_log": True,
            }
            pending.remove(condition)
    return recovered


def observations(source, sample, window="16-22"):
    end_from, end_until = WINDOWS[window]
    resolutions = {}
    for group in batches(sample, 20):
        conditions = ",".join(market["conditionId"] for market in group)
        result = source.read(RESOLUTIONS, query={"condition": conditions})
        resolutions.update((row["condition_id"], row) for row in result["data"])
    missing = []
    for market in sample:
        key = market["conditionId"]
        row = resolutions.get(key) or {}
        if market["version"] == "v1" and not (row.get("resolved_at") and row.get("payouts")
                                               and row.get("resolved_block")):
            missing.append(key)
    recovered = ctf_settlements(source, missing)
    for key in missing:
        resolutions[key] = resolutions.get(key, {}) | {"ctf_checked": True} | recovered.get(key, {})
    for markets in batches(sample, 10):
        ids = [token for market in markets for token in tokens(market)]
        result = source.read(HISTORY, body={
            "markets": ids, "start_ts": epoch(end_from) - LOOKBACK,
            "end_ts": epoch(end_until), "fidelity": FIDELITY_MINUTES,
        })
        history = result["history"]
        for market in markets:
            yield market, resolutions.get(market["conditionId"]), [
                history.get(str(token), []) for token in tokens(market)
            ]
