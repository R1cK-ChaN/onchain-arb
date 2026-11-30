"""Read the two pools and QuoterV2 at a numbered mainnet block."""

import json
import os
import re
import tempfile
import time
import urllib.error
import urllib.request
from datetime import timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

DEFAULT_BLOCK = 19_000_000
DEFAULT_RPC_URL = "https://eth.drpc.org"
DATA_DIR = Path(__file__).resolve().parent / "data"

USDC = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
WETH = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"
V2_FACTORY = "0x5c69bee701ef814a2b6a3edd4b1652cb9cc5aa6f"
V3_FACTORY = "0x1f98431c8ad98523631ae4a59f267346ea31f984"
QUOTER_V2 = "0x61ffe014ba17989e743c5f6cb21bf9697530b21e"
MULTICALL3 = "0xca11bde05977b3631167028862be2a173976ca11"
FEE = 500

# Each (direction, amount) starts from the original pool state.
SAMPLES = [(True, n * 10**6) for n in (100, 10_000, 1_000_000)] + [
    (False, 10**17), (False, 10 * 10**18), (False, 500 * 10**18)
]


def retry_after_seconds(header):
    header = header.strip()
    if header.isdecimal():
        return int(header)
    try:
        date = parsedate_to_datetime(header)
        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)
        return date.timestamp() - time.time()
    except (ValueError, TypeError, OverflowError):
        return 0


def is_rate_limit(error):
    if isinstance(error, dict):
        if error.get("code") == 429:
            return True
        error = error.get("message", "")
    return re.search(r"too many requests|rate limit|\b429\b", str(error), re.IGNORECASE) is not None


def rpc(method, params):
    request_id = 1
    body = json.dumps({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
    request = urllib.request.Request(
        os.environ.get("RPC_URL", DEFAULT_RPC_URL), data=body.encode(),
        headers={"Content-Type": "application/json", "User-Agent": "onchain-arb-lesson-16"},
    )
    for attempt in range(5):
        delay = 2**attempt
        try:
            with urllib.request.urlopen(request, timeout=40) as response:
                reply = json.load(response)
        except urllib.error.HTTPError as error:
            if error.code != 429 or attempt == 4:
                raise RuntimeError(f"{method} failed with HTTP {error.code}") from error
            delay = max(delay, retry_after_seconds(error.headers.get("Retry-After", "")))
        else:
            reply_id = reply.get("id")
            if type(reply_id) is not int or reply_id != request_id:
                raise RuntimeError(f"{method} expected response ID {request_id}, got {reply_id!r}")
            if "error" not in reply:
                return reply["result"]
            if attempt == 4 or not is_rate_limit(reply["error"]):
                raise RuntimeError(f"{method} failed: {reply['error']}")
        time.sleep(delay)


def word(value):
    """One ABI word, sign-extended for signed tick and word indices."""
    if isinstance(value, str):
        value = int(value, 16)
    return (value % (1 << 256)).to_bytes(32, "big")


def call(target, selector, *args):
    return target, bytes.fromhex(selector) + b"".join(word(a) for a in args)


def encode_aggregate(calls):
    """PF-22. Each tuple contains (target, allowFailure=false, calldata)."""
    heads, tails = [], []
    offset = 32 * len(calls)
    for target, data in calls:
        tail = word(target) + word(0) + word(96) + word(len(data)) + data
        tail += bytes(-len(data) % 32)
        heads.append(word(offset))
        tails.append(tail)
        offset += len(tail)
    args = word(32) + word(len(calls)) + b"".join(heads + tails)
    return "0x82ad56cb" + args.hex()


def decode_aggregate(reply, count):
    """Decode aggregate3's (bool, bytes)[] and reject partial batches."""
    raw = bytes.fromhex(reply.removeprefix("0x"))

    def number(offset):
        field = raw[offset : offset + 32]
        if len(field) != 32:
            raise ValueError("incomplete Multicall3 ABI word")
        return int.from_bytes(field, "big")

    array = number(0)
    if number(array) != count:
        raise ValueError("incomplete Multicall3 batch")
    heads = array + 32
    results = []
    for i in range(count):
        item = heads + number(heads + 32 * i)
        body = item + number(item + 32)
        size = number(body)
        payload = raw[body + 32 : body + 32 + size]
        if number(item) != 1 or size == 0 or size % 32 or len(payload) != size:
            raise ValueError(f"invalid Multicall3 result at index {i}")
        words = [int.from_bytes(payload[j : j + 32], "big") for j in range(0, size, 32)]
        results.append(words)
    return results


def read_many(block, calls):
    results = []
    # ticks() returns eight words per call. Keep the response small.
    for start in range(0, len(calls), 64):
        chunk = calls[start : start + 64]
        result = rpc("eth_call", [{"to": MULTICALL3, "data": encode_aggregate(chunk)}, hex(block)])
        results.extend(decode_aggregate(result, len(chunk)))
    return results


def signed(value):
    return value - (1 << 256) if value >= 1 << 255 else value


def read_ticks(block, v3_addr, tick, spacing):
    compressed = tick // spacing
    # Load complete words spanning 32 possible initialized ticks on either side.
    positions = range((compressed - 32) // 256, (compressed + 32) // 256 + 1)
    replies = read_many(block, [call(v3_addr, "5339c296", p) for p in positions])  # tickBitmap
    bitmap = {p: value for p, (value,) in zip(positions, replies)}
    ticks = [(p * 256 + bit) * spacing
             for p, bits in bitmap.items()
             for bit in range(256) if bits & (1 << bit)]
    tick_rows = read_many(block, [call(v3_addr, "f30dba93", t) for t in ticks])  # ticks
    liquidity_net = {}
    for t, row in zip(ticks, tick_rows):
        if len(row) != 8 or not row[0] or row[7] != 1:
            raise ValueError(f"tick {t} disagrees with its bitmap")
        liquidity_net[t] = signed(row[1])
    return bitmap, liquidity_net


def read_quotes(block):
    quote_calls = []
    for zero_for_one, amount in SAMPLES:
        token_in, token_out = (USDC, WETH) if zero_for_one else (WETH, USDC)
        quote_calls.append(call(QUOTER_V2, "c6a5026a", token_in, token_out, amount, FEE, 0))
    quotes = []
    for (direction, amount), row in zip(SAMPLES, read_many(block, quote_calls)):
        out, price, crossed, gas = row
        quotes.append(dict(zero_for_one=direction, amount_in=amount, amount_out=out,
                           sqrt_price_x96=price, crossings=crossed, gas_estimate=gas))
    return quotes


def fetch_snapshot(block):
    header = rpc("eth_getBlockByNumber", [hex(block), False])
    if not header or int(header["number"], 16) != block:
        raise ValueError(f"no header for block {block}")
    (v3,), (v2,) = read_many(block, [
        call(V3_FACTORY, "1698ee82", USDC, WETH, FEE),  # getPool
        call(V2_FACTORY, "e6a43905", USDC, WETH),       # getPair
    ])
    if not v2 or not v3:
        raise ValueError(f"factory returned an empty pool address at block {block}")
    v3_addr, v2_addr = f"0x{v3:040x}", f"0x{v2:040x}"
    state = read_many(block, [
        call(v3_addr, "3850c7bd"),  # slot0
        call(v3_addr, "1a686502"),  # liquidity
        call(v3_addr, "d0c93a7c"),  # tickSpacing
        call(v3_addr, "ddca3f43"),  # fee
        call(v3_addr, "0dfe1681"), call(v3_addr, "d21220a7"),  # token0, token1
        call(v2_addr, "0dfe1681"), call(v2_addr, "d21220a7"),
        call(v2_addr, "0902f1ac"),  # getReserves
    ])
    slot0, (liquidity,), (spacing,), (fee,), (v3_t0,), (v3_t1,), (v2_t0,), (v2_t1,), reserves = state
    tokens = (int(USDC, 16), int(WETH, 16))
    if (v3_t0, v3_t1) != tokens or (v2_t0, v2_t1) != tokens or fee != FEE or spacing <= 0:
        raise ValueError("unexpected pool tokens, fee, or spacing")
    tick = signed(slot0[1])
    bitmap, liquidity_net = read_ticks(block, v3_addr, tick, spacing)
    quotes = read_quotes(block)

    # Number-pinned calls agree on the same state only while the block stays canonical.
    if rpc("eth_getBlockByNumber", [hex(block), False])["hash"] != header["hash"]:
        raise ValueError(f"block {block} changed during sampling")
    return dict(
        block=block, block_hash=header["hash"], timestamp=int(header["timestamp"], 16),
        base_fee=int(header["baseFeePerGas"], 16), v3_pool=v3_addr, v2_pair=v2_addr,
        reserve0=reserves[0], reserve1=reserves[1], quotes=quotes,
        pool=dict(sqrt_price_x96=slot0[0], tick=tick, liquidity=liquidity,
                  tick_spacing=spacing, fee=fee, bitmap=bitmap, liquidity_net=liquidity_net),
    )


def load_snapshot(block=DEFAULT_BLOCK, *, offline=False):
    if block <= 0:
        raise ValueError("block must be positive")
    path = DATA_DIR / f"snapshot-{block}.json"
    if path.exists():
        snapshot = json.loads(path.read_text())
        if snapshot["block"] != block:
            raise ValueError(f"{path} contains the wrong block")
        for key in ("bitmap", "liquidity_net"):
            snapshot["pool"][key] = {int(k): v for k, v in snapshot["pool"][key].items()}
        return snapshot
    if offline:
        raise FileNotFoundError(f"no saved snapshot for block {block} at {path}")
    snapshot = fetch_snapshot(block)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as output:
        temp = Path(output.name)
        try:
            json.dump(snapshot, output)
            output.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
    return snapshot
