"""Pinned Uniswap v3 pool state and two single-pool quotes, in raw units."""

from typing import NamedTuple

from gas import gas_calls, gas_cost


SIZE_WEI = 10**17  # 0.1 WETH on each side
FEE = 500
MULTICALL3 = "0xcA11bde05977b3631167028862bE2a173976CA11"
# QuoterV2 uses these limits when its caller supplies zero (PF-59).
MIN_QUOTE_PRICE = 4295128739 + 1
MAX_QUOTE_PRICE = 1461446703485210103287273052203988822378723970342 - 1


class Deployment(NamedTuple):
    factory: str
    quoter: str
    weth: str
    usdc: str
    pool: str


POOLS = {
    "ethereum": Deployment(
        factory="0x1F98431c8aD98523631AE4a59f267346ea31F984",
        quoter="0x61fFE014bA17989E743c5F6cB21bF9697530B21e",
        weth="0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2",
        usdc="0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48",
        pool="0x88e6a0c2ddd26feeb64f039a2c41296fcb3f5640",
    ),
    "base": Deployment(
        factory="0x33128a8fC17869897dcE68Ed026d694621f6FDfD",
        quoter="0x3d4e44Eb1374240CE5F1B871ab261CD16335B76a",
        weth="0x4200000000000000000000000000000000000006",
        usdc="0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
        pool="0xd0b53d9277642d899df5c87a3966a349a798f224",
    ),
    "arbitrum": Deployment(
        factory="0x1F98431c8aD98523631AE4a59f267346ea31F984",
        quoter="0x61fFE014bA17989E743c5F6cB21bF9697530B21e",
        weth="0x82aF49447D8a07e3bd95BD0d56f35241523fBab1",
        usdc="0xaf88d065e77c8cC2239327C5EDb3A432268e5831",
        pool="0xc6962004f452be9203591991d15f6b388e09e8d0",
    ),
}


def word(value):
    """One ABI word without the 0x prefix."""
    if isinstance(value, str):
        value = int(value, 16)
    return f"{value:064x}"


def calldata(selector, *args):
    return selector + "".join(word(arg) for arg in args)


def encode_aggregate3(calls):
    """ABI-encode the (address, bool, bytes)[] argument, as in lesson 9."""
    heads, tails = [], []
    offset = 32 * len(calls)
    for target, data in calls:
        payload = data.removeprefix("0x")
        size = len(payload) // 2
        padded = payload + "00" * (-size % 32)
        tail = word(target) + word(0) + word(96) + word(size) + padded
        heads.append(word(offset))
        tails.append(tail)
        offset += len(tail) // 2
    return "0x82ad56cb" + word(32) + word(len(calls)) + "".join(heads + tails)


def decode_aggregate3(result, count):
    """Require one complete (true, bytes) result for every requested read."""
    if not isinstance(result, str):
        raise ValueError("expected hex data from Multicall3")
    raw = bytes.fromhex(result.removeprefix("0x"))

    def integer(offset):
        field = raw[offset:offset + 32]
        if len(field) != 32:
            raise ValueError("truncated Multicall3 response")
        return int.from_bytes(field, "big")

    array = integer(0)
    if integer(array) != count:
        raise ValueError("wrong number of Multicall3 results")
    heads = array + 32
    outputs = []
    for i in range(count):
        item = heads + integer(heads + 32 * i)
        body = item + integer(item + 32)
        size = integer(body)
        payload = raw[body + 32:body + 32 + size]
        if integer(item) != 1 or not size or len(payload) != size:
            raise ValueError(f"incomplete Multicall3 result at index {i}")
        outputs.append("0x" + payload.hex())
    return outputs


def words(result, expected):
    data = result[2:]
    if len(data) != expected * 64:
        raise ValueError(f"expected {expected} ABI words, got {len(data)} hex digits")
    return tuple(int(data[i:i + 64], 16) for i in range(0, len(data), 64))


def read_pool(chain, block_hash, eth_call, block_time, base_fee):
    config = POOLS[chain]
    weth, usdc, pool = config.weth, config.usdc, config.pool
    pool_calls = [
        (config.factory, calldata("0x1698ee82", weth, usdc, FEE)),  # getPool
        (pool, "0x0dfe1681"),  # token0()
        (pool, "0xd21220a7"),  # token1()
        (pool, "0xddca3f43"),  # fee()
        (weth, "0x313ce567"),  # decimals()
        (usdc, "0x313ce567"),
        (pool, "0x3850c7bd"),  # slot0()
        (pool, "0x1a686502"),  # liquidity()
        (weth, calldata("0x70a08231", pool)),  # balanceOf(pool)
        (usdc, calldata("0x70a08231", pool)),
        (config.quoter, calldata("0xbd21704a", usdc, weth, SIZE_WEI, FEE, 0)),  # exact output
        (config.quoter, calldata("0xc6a5026a", weth, usdc, SIZE_WEI, FEE, 0)),  # exact input
        # Locate the first liquid price on each side with one input atom (PF-290).
        (config.quoter, calldata("0xc6a5026a", usdc, weth, 1, FEE, 0)),
        (config.quoter, calldata("0xc6a5026a", weth, usdc, 1, FEE, 0)),
    ]
    calls = pool_calls + gas_calls(chain, block_time)
    request = {"to": MULTICALL3, "data": encode_aggregate3(calls)}

    def decode(reply):
        results = decode_aggregate3(reply, len(calls))
        snapshot = decode_pool(chain, block_hash, results[:len(pool_calls)])
        snapshot["gas_results"] = results[len(pool_calls):]
        return snapshot, gas_cost(chain, base_fee, snapshot["gas_results"], block_time)

    return eth_call(request, block_hash, decode)


def decode_pool(chain, block_hash, results):
    config = POOLS[chain]
    weth, usdc, pool = config.weth, config.usdc, config.pool
    found_pool, token0, token1, fee, weth_decimals, usdc_decimals = (
        words(result, 1)[0] for result in results[:6]
    )
    weth_address, usdc_address = int(weth, 16), int(usdc, 16)
    if (
        found_pool != int(pool, 16)
        or [token0, token1] != sorted((weth_address, usdc_address))
        or (fee, weth_decimals, usdc_decimals) != (FEE, 18, 6)
    ):
        raise ValueError(f"{chain} block {block_hash}: unexpected pool address, tokens, fee or decimals")

    sqrt_price = words(results[6], 7)[0]
    liquidity, weth_balance, usdc_balance = (words(result, 1)[0] for result in results[7:10])
    buy_usdc = words(results[10], 4)[0]
    sell_usdc, sell_end_price, _, _ = words(results[11], 4)
    # A swap ending at its price limit might have consumed only part of the input.
    if sell_end_price in (MIN_QUOTE_PRICE, MAX_QUOTE_PRICE):
        raise ValueError(f"{chain} block {block_hash}: sell quote reached its price limit")
    if min(sqrt_price, buy_usdc, sell_usdc) <= 0:
        raise ValueError(f"{chain} block {block_hash}: zero stored price or fixed-size quote")

    def first_liquid_price(result):
        output, price, _, _ = words(result, 4)
        if output != 0 or not MIN_QUOTE_PRICE < price < MAX_QUOTE_PRICE:
            raise ValueError(f"{chain} block {block_hash}: invalid one-atom quote")
        return price

    return {
        "pool": pool,
        "weth_is_token0": token0 == weth_address,
        "fee": fee,
        "sqrt_price_x96": sqrt_price,
        "buy_sqrt_price_x96": first_liquid_price(results[12]),
        "sell_sqrt_price_x96": first_liquid_price(results[13]),
        "liquidity": liquidity,
        "weth_balance": weth_balance,
        "usdc_balance": usdc_balance,
        "buy_usdc": buy_usdc,
        "sell_usdc": sell_usdc,
    }
