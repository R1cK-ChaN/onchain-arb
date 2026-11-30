"""Aave Ethereum Core liquidation events, block-end prices and health factors."""

from collections import defaultdict


POOL = "0x87870bca3f3fd6335c3f4ce8392d69350b4fa4e2"
PROVIDER = "0x2f39d218133afab8f2b819b1066c7e434ad94e9e"
WETH = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"
MULTICALL3 = "0xca11bde05977b3631167028862be2a173976ca11"
LIQUIDATION_TOPIC = "0xe413a321e8681d831f4dbccbca790d2952b56f977908e45be37335533e005286"
AGGREGATE3 = "0x82ad56cb"
GET_PRICE_ORACLE = "0xfca513a8"
GET_ASSET_PRICE = "0xb3596f07"
BASE_CURRENCY = "0xe19f4700"
BASE_CURRENCY_UNIT = "0x8c89b64f"
DECIMALS = "0x313ce567"
SYMBOL = "0x95d89b41"
GET_USER_ACCOUNT_DATA = "0xbf92857c"
HF_THRESHOLD = 10**18


def word(number):
    return number.to_bytes(32, "big")


def address_arg(address):
    data = bytes.fromhex(address.removeprefix("0x"))
    if len(data) != 20:
        raise ValueError(f"Invalid address {address}")
    return bytes(12) + data


def decode_address(data):
    if len(data) != 32 or any(data[:12]):
        raise ValueError("Expected an ABI address word")
    return "0x" + data[12:].hex()


def decode_event(log):
    topics = log["topics"]
    if (log.get("removed") or log["address"].lower() != POOL or len(topics) != 4
            or topics[0].lower() != LIQUIDATION_TOPIC):
        raise ValueError("Expected a canonical Ethereum Core LiquidationCall")
    data = bytes.fromhex(log["data"][2:])
    if len(data) != 128 or data[96:] not in (word(0), word(1)):
        raise ValueError("Invalid LiquidationCall data")
    collateral, debt, user = [decode_address(bytes.fromhex(t[2:])) for t in topics[1:]]
    return {
        "block": int(log["blockNumber"], 16),
        "tx_hash": log["transactionHash"].lower(),
        "tx_index": int(log["transactionIndex"], 16),
        "log_index": int(log["logIndex"], 16),
        "collateral": collateral,
        "debt": debt,
        "user": user,
        "debt_repaid": int.from_bytes(data[:32], "big"),
        "collateral_seized": int.from_bytes(data[32:64], "big"),
        "liquidator": decode_address(data[64:96]),
        "receive_atoken": data[96:] == word(1),
    }


def encode_aggregate3(calls):
    """Encode (target, allowFailure=true, calldata) tuples as in lesson 09."""
    heads, tails = [], []
    offset = 32 * len(calls)
    for target, calldata in calls:
        payload = bytes.fromhex(calldata[2:])
        tail = (address_arg(target) + word(1) + word(96) + word(len(payload))
                + payload + bytes(-len(payload) % 32))
        heads.append(word(offset))
        tails.append(tail)
        offset += len(tail)
    return AGGREGATE3 + (word(32) + word(len(calls)) + b"".join(heads + tails)).hex()


def decode_aggregate3(result, count):
    data = bytes.fromhex(result.removeprefix("0x"))

    def uint_at(offset):
        if offset % 32 or offset + 32 > len(data):
            raise ValueError("Truncated or unaligned Multicall3 response")
        return int.from_bytes(data[offset:offset + 32], "big")

    if uint_at(0) != 32 or uint_at(32) != count:
        raise ValueError("Unexpected Multicall3 response header or count")
    decoded = []
    for index in range(count):
        item = 64 + uint_at(64 + 32 * index)
        success = uint_at(item)
        payload = item + uint_at(item + 32)
        size = uint_at(payload)
        if success not in (0, 1) or payload + 32 + size > len(data):
            raise ValueError("Invalid Multicall3 item")
        decoded.append(data[payload + 32:payload + 32 + size] if success else None)
    return decoded


def multicall(rpc, block, calls):
    results = []
    for start in range(0, len(calls), 64):
        batch = calls[start:start + 64]
        params = [{"to": MULTICALL3, "data": encode_aggregate3(batch)}, hex(block)]
        results.extend(decode_aggregate3(rpc("eth_call", params), len(batch)))
    return results


def uint_result(data, label):
    if data is None or len(data) != 32:
        raise ValueError(f"Missing or invalid {label}")
    return int.from_bytes(data, "big")


def token_symbol(data):
    """Read the optional display label, including older bytes32 tokens."""
    if not data:
        return None
    if len(data) == 32:
        raw = data.rstrip(b"\x00")
    elif len(data) >= 64 and data[:32] == word(32):
        size = int.from_bytes(data[32:64], "big")
        if size > len(data) - 64:
            return None
        raw = data[64:64 + size]
    else:
        return None
    try:
        symbol = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return symbol if symbol.isprintable() and symbol else None


def read_market(rpc, block, assets):
    """Return quotes for the two legs and ETH fees, all from the same state."""
    assets = sorted({asset.lower() for asset in assets} | {WETH})
    calls = [(PROVIDER, GET_PRICE_ORACLE)]
    for asset in assets:
        calls.extend([(asset, DECIMALS), (asset, SYMBOL)])
    metadata = multicall(rpc, block, calls)
    if not metadata[0]:
        raise ValueError(f"Missing oracle at block {block}")
    oracle = decode_address(metadata[0])

    calls = [(oracle, BASE_CURRENCY), (oracle, BASE_CURRENCY_UNIT)]
    calls.extend((oracle, GET_ASSET_PRICE + address_arg(asset).hex()) for asset in assets)
    currency, unit, *prices = multicall(rpc, block, calls)
    base_unit = uint_result(unit, "base currency unit")
    if not currency or base_unit == 0:
        raise ValueError(f"Missing quote currency or unit at block {block}")
    quotes = {}
    for index, (asset, result) in enumerate(zip(assets, prices)):
        price = uint_result(result, f"price for {asset} at block {block}")
        decimals = uint_result(metadata[1 + 2 * index], f"decimals for {asset}")
        if price == 0 or decimals > 255:
            raise ValueError(f"Invalid quote for {asset} at block {block}")
        quotes[asset] = {
            "price": price, "decimals": decimals,
            "symbol": token_symbol(metadata[2 + 2 * index]),
        }
    return {"oracle": oracle, "base_currency": decode_address(currency),
            "base_unit": base_unit, "assets": quotes}


def value(amount, asset_quote):
    """Mark a smallest-unit token quantity in integer oracle base subunits."""
    return amount * asset_quote["price"] // 10**asset_quote["decimals"]


def format_units(amount, decimals):
    """Exact display, including negative residuals and sub-unit quantities."""
    whole, part = divmod(abs(amount), 10**decimals)
    result = str(whole)
    if part:
        result += "." + str(part).zfill(decimals).rstrip("0")
    return "-" + result if amount < 0 else result


def health_history(rpc, events, lookback=8):
    """Measure consecutive sub-threshold closes immediately before each event.

    The successful event supplies the in-block observation. A healthy close
    ends the search. A missing read preserves any known lower bound.
    """
    if lookback < 1:
        raise ValueError("lookback must cover at least the parent block")
    pending = defaultdict(set)
    results = {}
    for event in events:
        block, user = event["block"], event["user"]
        key = (block, user)
        pending[block - 1].add(key)
        results[key] = {"status": None, "first_unhealthy_block": None, "delay_blocks": None,
                        "min_delay_blocks": 0, "parent_health_factor": None}

    # Later events may reach an earlier event's lookback. Visit each block once.
    while pending:
        block = max(pending)
        keys = pending.pop(block)
        users = sorted({user for _, user in keys})
        calls = [(POOL, GET_USER_ACCOUNT_DATA + address_arg(user).hex()) for user in users]
        try:
            returned = multicall(rpc, block, calls)
        except RuntimeError:
            returned = [None] * len(users)
        factors = {user: int.from_bytes(row[-32:], "big") if row and len(row) == 192 else None
                   for user, row in zip(users, returned)}
        for key in keys:
            event_block, user = key
            distance = event_block - block
            factor = factors[user]
            result = results[key]
            if distance == 1:
                result["parent_health_factor"] = factor
            if factor is None:
                result["status"] = "unavailable"
            elif factor >= HF_THRESHOLD:
                result["first_unhealthy_block"] = block + 1
                result["delay_blocks"] = distance - 1
                result["status"] = "within_block" if distance == 1 else "end_block_crossing"
            else:
                result["min_delay_blocks"] = distance
                if distance == lookback or block == 0:
                    result["status"] = "lookback_limit"
                else:
                    pending[block - 1].add(key)
    return results
