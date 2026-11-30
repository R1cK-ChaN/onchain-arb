"""Read the state and reference quotes together. All amounts are raw token units."""

import json
import os
import tempfile
import time
import urllib.error
import urllib.request
from email.utils import parsedate_to_datetime
from pathlib import Path

BLOCK = 16_805_001
BLOCK_HASH = "0x3502352d500eb22e3bdf067741a7680510a090e3f51ef30a99ad983266270939"
BLOCK_HASHES = {
    16_805_000: "0x90be845712cebb68dabee3094dd5568869c0fc879ae7613de4522e1a89f3f404",
    BLOCK: BLOCK_HASH,
}
RPC = "https://eth.drpc.org"
DATA = Path(__file__).resolve().parent / "data"
DAI = "0x6b175474e89094c44da98b954eedeac495271d0f"
USDC = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
USDT = "0xdac17f958d2ee523a2206206994597c13d831ec7"
WETH = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"
CURVE = "0xbebc44782c7db0a1a60cb6fe97d0b483032ff1c7"  # PF-116
V2 = "0xae461ca67b15dc8dc81ce7615e0320da1a9ab8d5"  # PF-25
FACTORY = "0x5c69bee701ef814a2b6a3edd4b1652cb9cc5aa6f"  # PF-2
MULTICALL = "0xca11bde05977b3631167028862be2a173976ca11"  # PF-22
COINS = (DAI, USDC, USDT)
DECIMALS = (18, 6, 6)


def retry_delay(header, attempt):
    backoff = 2 ** (attempt + 1)
    if not header:
        return backoff
    try:
        seconds = int(header)
    except ValueError:
        try:
            seconds = parsedate_to_datetime(header).timestamp() - time.time()
        except (TypeError, ValueError, OverflowError):
            return backoff
    return max(backoff, seconds)


def rpc(url, method, params):
    request_id = 1
    request = urllib.request.Request(
        url,
        data=json.dumps(dict(jsonrpc="2.0", id=request_id, method=method, params=params)).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "onchain-arb-lesson-29"},
    )
    for attempt in range(5):
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                reply = json.load(response)
        except urllib.error.HTTPError as error:
            if error.code != 429 or attempt == 4:
                raise
            time.sleep(retry_delay(error.headers.get("Retry-After"), attempt))
            continue
        response_id = reply.get("id") if isinstance(reply, dict) else None
        if type(response_id) is not int or response_id != request_id:
            raise RuntimeError(f"{method}: unexpected JSON-RPC response ID {response_id!r}")
        if "error" not in reply:
            return reply["result"]
        error = reply["error"]
        limited = "rate limit" in error["message"].lower() or error["code"] == 429
        if not limited or attempt == 4:
            raise RuntimeError(f"{method}: {error['message']}")
        time.sleep(2 ** (attempt + 1))


def word(value):
    return value.to_bytes(32, "big")


def calldata(selector, *args):
    return bytes.fromhex(selector) + b"".join(word(arg) for arg in args)


def aggregate(calls):
    """Encode aggregate3 with allowFailure=false for every required read (PF-22)."""
    heads, tails = [], []
    offset = 32 * len(calls)
    for target, payload in calls:
        tail = word(int(target, 16)) + word(0) + word(96) + word(len(payload))
        tail += payload + bytes(-len(payload) % 32)
        heads.append(word(offset))
        tails.append(tail)
        offset += len(tail)
    return "0x82ad56cb" + (word(32) + word(len(calls)) + b"".join(heads + tails)).hex()


def unpack(result, count):
    """Decode the array of (success, bytes). All functions here return static words."""
    data = bytes.fromhex(result.removeprefix("0x"))

    def uint(pos):
        if pos < 0 or pos + 32 > len(data):
            raise ValueError("truncated Multicall3 reply")
        return int.from_bytes(data[pos : pos + 32], "big")

    array = uint(0)
    start = array + 32
    if uint(array) != count:
        raise ValueError("wrong number of Multicall3 results")
    values = []
    for index in range(count):
        item = start + uint(start + index * 32)
        payload = item + uint(item + 32)
        length = uint(payload)
        if uint(item) != 1 or length == 0 or length % 32:
            raise ValueError(f"invalid result for call {index}")
        values.append([uint(payload + 32 + i) for i in range(0, length, 32)])
    return values


def batch(url, block, calls):
    result = rpc(url, "eth_call", [{"to": MULTICALL, "data": aggregate(calls)}, hex(block)])
    return unpack(result, len(calls))


def quote_inputs():
    for i, decimals in enumerate(DECIMALS):
        unit = 10**decimals
        for j in range(3):
            if i != j:
                for dx in (unit, 1_000 * unit + 37, 1_000_000 * unit):
                    yield i, j, dx


def read_snapshot(url, block=BLOCK):
    header = rpc(url, "eth_getBlockByNumber", [hex(block), False])
    if not header or int(header["number"], 16) != block or header["hash"] != BLOCK_HASHES[block]:
        raise ValueError(f"unexpected header for Ethereum block {block}")

    # Resolve the valuation pair on this chain and check the PF-25 pair at this block.
    lookups = [
        (FACTORY, calldata("e6a43905", int(USDC, 16), int(token, 16))) for token in (DAI, WETH)
    ]
    pairs = batch(url, block, lookups)
    if pairs[0] != [int(V2, 16)] or not pairs[1][0]:
        raise ValueError("unexpected Uniswap V2 pair")
    weth_pair = f"0x{pairs[1][0]:040x}"
    calls = [(CURVE, calldata("c6610657", i)) for i in range(3)]  # coins
    calls += [(coin, calldata("313ce567")) for coin in COINS]  # decimals
    calls += [(CURVE, calldata("4903b0d1", i)) for i in range(3)]  # balances
    calls += [(CURVE, calldata("f446c1d0")), (CURVE, calldata("ddca3f43"))]  # A, fee
    for pair in (V2, weth_pair):
        calls += [(pair, calldata(sig)) for sig in ("0dfe1681", "d21220a7", "0902f1ac")]
    samples = list(quote_inputs())
    calls += [(CURVE, calldata("5e0d443f", i, j, dx)) for i, j, dx in samples]  # get_dy
    results = iter(batch(url, block, calls))

    def single():
        value, = next(results)
        return value

    if [single() for _ in COINS] != [int(address, 16) for address in COINS]:
        raise ValueError("unexpected Curve coin order")
    if tuple(single() for _ in COINS) != DECIMALS:
        raise ValueError("unexpected token decimals")
    balances = [single() for _ in COINS]
    amp, fee = single(), single()
    reserves = []
    for token0, token1 in ((DAI, USDC), (USDC, WETH)):
        if (single(), single()) != (int(token0, 16), int(token1, 16)):
            raise ValueError("unexpected Uniswap V2 token order")
        r0, r1, _ = next(results)
        if min(r0, r1) <= 0:
            raise ValueError("empty Uniswap V2 pair")
        reserves.append([r0, r1])
    return dict(
        block=block, block_hash=header["hash"], timestamp=int(header["timestamp"], 16),
        base_fee=int(header["baseFeePerGas"], 16), balances=balances, amplification=amp, fee=fee,
        dai_usdc=reserves[0], usdc_weth=reserves[1], usdc_weth_pair=weth_pair,
        quotes=[[i, j, dx, single()] for i, j, dx in samples],
    )


def snapshot(url=RPC, data=DATA, offline=False, block=BLOCK):
    """Cache complete reads by block. Atomic replacement also permits concurrent readers."""
    path = data / f"{block}.json"
    if path.is_file():
        state = json.loads(path.read_text())
        if state["block"] != block or state["block_hash"] != BLOCK_HASHES[block]:
            raise ValueError(f"wrong block in {path}")
        return state
    if offline:
        raise FileNotFoundError(f"no cached snapshot at {path}. Run once without --offline.")
    state = read_snapshot(url, block)
    data.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=data, delete=False) as f:
        json.dump(state, f, indent=2)
        f.write("\n")
    os.replace(f.name, path)
    return state
