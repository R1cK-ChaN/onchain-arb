"""Pinned, cached public inputs for lesson 22. Only read methods are used."""

import json
import time
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile, mkdtemp

from evidence import Evidence, MissingEvidence, Unavailable


RPC = "https://ethereum-rpc.publicnode.com"
ARCHIVE_RPC = "https://eth.drpc.org"
BEACON = "https://ethereum-beacon-api.publicnode.com/eth/v1"
KLINES = "https://data-api.binance.vision/api/v3/klines"
DATA = Path(__file__).resolve().parent / "data"
WETH = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"
QUOTES = {
    "USDC": "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48",
    "USDT": "0xdac17f958d2ee523a2206206994597c13d831ec7",
}
V2_FACTORY = "0x5c69bee701ef814a2b6a3edd4b1652cb9cc5aa6f"
V3_FACTORY = "0x1f98431c8ad98523631ae4a59f267346ea31f984"
MULTICALL = "0xca11bde05977b3631167028862be2a173976ca11"
V2_SWAP = "0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822"
V3_SWAP = "0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67"
BATCH_SIZE = 10


@dataclass(frozen=True)
class Pool:
    name: str
    address: str
    quote: str
    topic: str


POOLS = (
    Pool("V2 USDC", "0xb4e16d0168e52d35cacd2c6185b44281ec28c9dc", "USDC", V2_SWAP),
    Pool("V3 USDC", "0x88e6a0c2ddd26feeb64f039a2c41296fcb3f5640", "USDC", V3_SWAP),
    Pool("V3 USDT", "0x11b815efb8f581194ae79006d24e0d814b7697f6", "USDT", V3_SWAP),
)


def rpc_batch(evidence, method, params, endpoint=RPC):
    calls = [
        {"jsonrpc": "2.0", "id": index, "method": method, "params": arguments}
        for index, arguments in enumerate(params)
    ]
    replies = evidence.request_json(endpoint, calls if len(calls) > 1 else calls[0])
    if isinstance(replies, dict):
        replies = [replies]
    ordered = {reply["id"]: reply["result"] for reply in replies}
    if (len(replies) != len(calls) or set(ordered) != set(range(len(calls)))
            or any(value is None for value in ordered.values())):
        raise Unavailable(f"incomplete {method} response")
    return [ordered[index] for index in range(len(calls))]


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as output:
        json.dump(value, output, separators=(",", ":"))
        output.write("\n")
    Path(output.name).replace(path)


class Window:
    def __init__(self, first, last, offline):
        self.first = first
        self.last = last
        self.directory = DATA / f"{first}-{last}"
        self.offline = offline
        self.archive_methods = set()
        self.evidence = Evidence(self.directory, offline)

    def selected_end_hash(self):
        """Replay any finalized-head requests that originally selected this window."""
        hashes = set()
        for selection in self.directory.glob("selection-*"):
            head = finalized_head(Evidence(selection, True))
            if int(head["number"], 16) != self.last:
                raise ValueError("finalized head selection belongs to another window")
            hashes.add(head["hash"])
        if len(hashes) > 1:
            raise ValueError("finalized head selections disagree on the end hash")
        return next(iter(hashes), None)

    def rpc_batch(self, method, params):
        if method in self.archive_methods:
            return rpc_batch(self.evidence, method, params, ARCHIVE_RPC)
        if method not in ("eth_call", "eth_getLogs", "eth_getBlockReceipts", "eth_getTransactionReceipt"):
            return rpc_batch(self.evidence, method, params)
        if not self.offline:
            # Resume a completed request even when its primary provider refused it.
            try:
                return self.primary_or_archive(Evidence(self.directory, True), method, params)
            except (MissingEvidence, Unavailable):
                pass
        return self.primary_or_archive(self.evidence, method, params)

    def primary_or_archive(self, evidence, method, params):
        try:
            return rpc_batch(evidence, method, params)
        except Unavailable:
            rows = rpc_batch(evidence, method, params, ARCHIVE_RPC)
        # Keep the provider that serves this method for the rest of this window.
        self.archive_methods.add(method)
        return rows

    def many(self, method, keys, params):
        result = {}
        keys = sorted(set(keys))
        for start in range(0, len(keys), BATCH_SIZE):
            chunk = keys[start : start + BATCH_SIZE]
            count = self.evidence.network_requests
            rows = self.rpc_batch(method, [params(key) for key in chunk])
            result.update(zip(chunk, rows, strict=True))
            if self.evidence.network_requests > count:
                time.sleep(1)
        return result

    def logs(self):
        result = []
        for low in range(self.first, self.last + 1, 100):
            high = min(low + 99, self.last)
            query = {
                "fromBlock": hex(low), "toBlock": hex(high),
                "address": [pool.address for pool in POOLS], "topics": [[V2_SWAP, V3_SWAP]],
            }
            rows = self.rpc_batch("eth_getLogs", [[query]])[0]
            if any(not low <= int(row["blockNumber"], 16) <= high or row["removed"] for row in rows):
                raise ValueError("removed log or block outside the requested window")
            result.extend(rows)
        return result

    def headers(self):
        result = self.many(
            "eth_getBlockByNumber", range(self.first, self.last + 1), lambda block: [hex(block), False],
        )
        for block, header in result.items():
            if int(header["number"], 16) != block:
                raise ValueError("block number does not match requested header")
            if block > self.first and header["parentHash"] != result[block - 1]["hash"]:
                raise ValueError(f"block {block} does not name block {block - 1} as its parent")
        return result

    def receipts(self, hashes):
        return self.many("eth_getTransactionReceipt", hashes, lambda tx_hash: [tx_hash])

    def block_receipts(self, header):
        """Account for every transaction in this pinned block, including empty receipts."""
        block_hash, number = header["hash"], header["number"]
        hashes = header["transactions"]
        positions = {tx: index for index, tx in enumerate(hashes)}
        if len(positions) != len(hashes):
            raise ValueError("duplicate transaction in pinned block")

        count = self.evidence.network_requests
        batch = self.rpc_batch("eth_getBlockReceipts", [[number]])[0]
        if self.evidence.network_requests > count:
            time.sleep(1)
        indexed = {}

        def add(row):
            tx = row["transactionHash"]
            if (row["blockHash"] != block_hash or row["blockNumber"] != number
                    or positions.get(tx) != int(row["transactionIndex"], 16)):
                raise ValueError(f"receipt does not match pinned block and transaction index for {tx}")
            if tx in indexed:
                raise ValueError(f"duplicate receipt for {tx}")
            indexed[tx] = row

        for row in batch:
            add(row)
        for tx, row in self.receipts(positions.keys() - indexed.keys()).items():
            if row["transactionHash"] != tx:
                raise ValueError(f"receipt does not match requested transaction {tx}")
            add(row)
        if indexed.keys() != positions.keys():
            raise Unavailable(f"incomplete receipts for pinned block {number}")
        return indexed

    def prices(self, symbol, first_second, last_block_second, horizon):
        """Index closes by the first integer second at which each is observable."""
        closes, trades = {}, 0
        last_second = last_block_second + horizon
        for low in range(first_second - 1, last_second, 1000):
            high = min(low + 999, last_second - 1)
            url = (f"{KLINES}?symbol={symbol}&interval=1s&startTime={low * 1000}"
                   f"&endTime={high * 1000 + 999}&limit={high - low + 1}")

            try:
                if not self.offline:
                    wait = high + 1 - time.time()
                    if wait > horizon + 1:
                        raise ValueError("requested candle window is still in the future")
                    if wait > 0:
                        time.sleep(wait)
                rows = self.evidence.request_json(url)
            except Unavailable as error:
                print(f"{symbol} candle page unavailable for opening seconds {low}..{high}: {error}")
                continue
            for row in rows:
                opened, closed = row[0], row[6]
                if opened % 1000 or closed != opened + 999 or not low <= opened // 1000 <= high:
                    raise ValueError(f"unexpected {symbol} candle interval")
                second = opened // 1000 + 1
                if second in closes:
                    raise ValueError(f"duplicate {symbol} candle")
                closes[second] = price_ticks(row[4])
                if first_second <= opened // 1000 <= last_block_second:
                    trades += row[8]
        return closes, trades

    def beacon_clock(self):
        genesis = self.evidence.request_json(BEACON + "/beacon/genesis")
        spec = self.evidence.request_json(BEACON + "/config/spec")
        return int(genesis["data"]["genesis_time"]), int(spec["data"]["SECONDS_PER_SLOT"])

    def beacon_block(self, header, clock):
        genesis, seconds_per_slot = clock
        slot, remainder = divmod(int(header["timestamp"], 16) - genesis, seconds_per_slot)
        if remainder:
            raise ValueError(f"execution timestamp is off the slot clock at block {header['number']}")
        count = self.evidence.network_requests
        response = self.evidence.request_json(f"{BEACON}/beacon/blinded_blocks/{slot}")
        if self.evidence.network_requests > count:
            time.sleep(0.4)
        message = response["data"]["message"]
        payload = message["body"]["execution_payload_header"]
        if (response["execution_optimistic"] is not False or int(message["slot"]) != slot
                or int(payload["block_number"]) != int(header["number"], 16)
                or payload["block_hash"] != header["hash"]):
            raise ValueError(f"Beacon block at slot {slot} does not match the execution header")
        return response

    def check_finalized(self, header):
        """Verify the exact last execution block in its historical Beacon slot."""
        response = self.beacon_block(header, self.beacon_clock())
        if response["finalized"] is not True:
            raise ValueError("Beacon did not mark the end block as finalized")

    def proposers(self, headers):
        """Join each candidate block to its Beacon proposer by execution hash (PF-83)."""
        proposers = {}
        if not headers:
            return proposers
        try:
            clock = self.beacon_clock()
        except Unavailable as error:
            print(f"Incomplete Beacon proposer coverage: {error}")
            return proposers
        for block, header in sorted(headers.items()):
            try:
                response = self.beacon_block(header, clock)
                proposers[block] = int(response["data"]["message"]["proposer_index"])
            except Unavailable as error:
                print(f"Beacon proposer unavailable for block {block}: {error}")
        return proposers


def finalized_head(evidence):
    return rpc_batch(evidence, "eth_getBlockByNumber", [["finalized", False]])[0]


def latest_window(blocks):
    # The moving head must be read afresh before we know its window directory.
    DATA.mkdir(parents=True, exist_ok=True)
    selection = Path(mkdtemp(prefix="selection-", dir=DATA))
    evidence = Evidence(selection, False)
    head = finalized_head(evidence)
    last = int(head["number"], 16)
    if last < blocks - 1:
        raise ValueError("window begins before block zero")
    window = Window(last - blocks + 1, last, False)
    window.directory.mkdir(parents=True, exist_ok=True)
    selection.rename(window.directory / selection.name)
    window.evidence.network_requests += evidence.network_requests
    return window, head["hash"]


PRICE_UNIT = 10**8


def price_ticks(text):
    whole, _, fraction = text.partition(".")
    if not whole.isdigit() or (fraction and not fraction.isdigit()) or fraction[8:].strip("0"):
        raise ValueError(f"invalid eight-decimal price: {text}")
    price = int(whole) * PRICE_UNIT + int(fraction[:8].ljust(8, "0"))
    if price <= 0:
        raise ValueError(f"nonpositive price: {text}")
    return price


def word(value):
    return f"{value:064x}" if isinstance(value, int) else value[2:].rjust(64, "0")


def multicall_words(window, calls, block_hash):
    """PF-22. Every requested function must return one ABI word at this hash."""
    heads, tails = [], []
    offset = 32 * len(calls)
    for target, calldata in calls:
        size = len(calldata) // 2
        tail = word(target) + word(0) + word(96) + word(size) + calldata.ljust((size + 31) // 32 * 64, "0")
        heads.append(word(offset))
        tails.append(tail)
        offset += len(tail) // 2
    data = "0x82ad56cb" + word(32) + word(len(calls)) + "".join(heads + tails)
    params = [{"to": MULTICALL, "data": data}, {"blockHash": block_hash, "requireCanonical": True}]
    reply = window.rpc_batch("eth_call", [params])
    raw = bytes.fromhex(reply[0][2:])

    def number(position):
        field = raw[position : position + 32]
        if len(field) != 32:
            raise ValueError("truncated Multicall3 reply")
        return int.from_bytes(field, "big")

    array = number(0)
    start = array + 32
    if number(array) != len(calls):
        raise ValueError("incomplete Multicall3 reply")
    values = []
    for index in range(len(calls)):
        item = start + number(start + index * 32)
        payload = item + number(item + 32)
        if number(item) != 1 or number(payload) != 32:
            raise ValueError("pool metadata call failed or returned an unexpected size")
        values.append(number(payload + 32))
    return values


def pool_balances(window, block_hash):
    """Verify factory lookups, token order and units before interpreting swaps."""
    calls = [(token, "313ce567") for token in (WETH, *QUOTES.values())]
    for pool in POOLS:
        quote_token = QUOTES[pool.quote]
        pair = word(WETH) + word(quote_token)
        if pool.topic == V2_SWAP:
            calls.append((V2_FACTORY, "e6a43905" + pair))
        else:
            calls.append((V3_FACTORY, "1698ee82" + pair + word(500)))
        calls.extend([(pool.address, "0dfe1681"), (pool.address, "d21220a7"),
                      (WETH, "70a08231" + word(pool.address))])
    values = multicall_words(window, calls, block_hash)
    if values[:3] != [18, 6, 6]:
        raise ValueError("unexpected token decimals")
    balances = {}
    for index, pool in enumerate(POOLS):
        start = 3 + index * 4
        address, token0, token1, balance = values[start : start + 4]
        ordered = sorted([int(WETH, 16), int(QUOTES[pool.quote], 16)])
        if address != int(pool.address, 16) or [token0, token1] != ordered:
            raise ValueError(f"factory address or token order mismatch for {pool.name}")
        balances[pool] = balance
    return balances
