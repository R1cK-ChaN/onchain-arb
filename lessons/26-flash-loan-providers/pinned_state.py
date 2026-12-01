"""Read the inputs to the funding comparison through a supplied RPC callable."""

import re


BLOCK = 26_527_187
MULTICALL3 = "0xca11bde05977b3631167028862be2a173976ca11"  # PF-22
UNI = "0xb4e16d0168e52d35cacd2c6185b44281ec28c9dc"  # PF-103
SUSHI = "0x397ff1542f962076d0bfe58ea045ffa2d347aca0"
AAVE = "0x87870bca3f3fd6335c3f4ce8392d69350b4fa4e2"  # PF-104
VAULT = "0xba12222222228d8ba445958a75a0704d566bf2c8"  # PF-105
COLLECTOR = "0xce88686553686da562ce7cea497ce749da109f9f"

# Check the collector address in the same batch as the fee read from it.
# Each tuple lists a target, a no-argument function selector and the widths
# of its return words in the Solidity ABI.
GETTERS = (
    (UNI, "0902f1ac", (112, 112, 32)),  # getReserves()
    (SUSHI, "0902f1ac", (112, 112, 32)),
    (AAVE, "074b2e43", (128,)),  # FLASHLOAN_PREMIUM_TOTAL()
    (VAULT, "d2946c2b", (160,)),  # getProtocolFeesCollector()
    (COLLECTOR, "d877845c", (256,)),  # getFlashLoanFeePercentage()
)


def word(value):
    return f"{value:064x}"


def aggregate_calldata():
    offsets, calls = [], []
    cursor = 32 * len(GETTERS)
    for target, selector, _ in GETTERS:
        offsets.append(word(cursor))
        call = word(int(target, 16)) + word(0) + word(96) + word(4) + selector.ljust(64, "0")
        calls.append(call)
        cursor += len(call) // 2
    return "0x82ad56cb" + word(32) + word(len(GETTERS)) + "".join(offsets + calls)


def decode_getters(result):
    """Decode each successful (bool, bytes) tuple and check its ABI shape."""
    if (not isinstance(result, str) or not re.fullmatch(r"0x[0-9a-fA-F]*", result)
            or (len(result) - 2) % 64):
        raise ValueError("invalid Multicall3 return data")
    words = [int(result[start:start + 64], 16) for start in range(2, len(result), 64)]
    count = len(GETTERS)
    if words[:2] != [32, count] or len(words) < 2 + count:
        raise ValueError("missing Multicall3 results")

    cursor = 2 + count
    decoded = []
    for index, (target, _, widths) in enumerate(GETTERS):
        size = len(widths)
        if (words[2 + index] != 32 * (cursor - 2)
                or words[cursor:cursor + 3] != [1, 64, 32 * size]):
            raise ValueError(f"invalid or failed getter for {target}")
        values = words[cursor + 3:cursor + 3 + size]
        if len(values) != size or any(value.bit_length() > width for value, width in zip(values, widths)):
            raise ValueError(f"invalid return words for {target}")
        decoded.append(values)
        cursor += 3 + size
    if cursor != len(words):
        raise ValueError("trailing bytes after the final getter")
    return decoded


def read_state(call):
    """Rebuild the pinned inputs from the same requests online and offline."""
    block_tag = hex(BLOCK)
    header = call("eth_getBlockByNumber", [block_tag, False])
    if not isinstance(header, dict) or header.get("number") != block_tag:
        raise ValueError(f"expected the block {BLOCK} header")
    if not re.fullmatch(r"0x[0-9a-fA-F]{64}", header.get("hash") or ""):
        raise ValueError("invalid block hash")
    if not re.fullmatch(r"0x(?:0|[1-9a-fA-F][0-9a-fA-F]*)", header.get("timestamp") or ""):
        raise ValueError("invalid block timestamp")

    request = {"to": MULTICALL3, "data": aggregate_calldata()}
    uni, sushi, (premium,), (collector,), (rate,) = decode_getters(call("eth_call", [request, block_tag]))
    if collector != int(COLLECTOR, 16):
        raise ValueError(f"Vault returned collector {collector:#042x}, but fee getter targeted {COLLECTOR}")
    return {
        "block_number": BLOCK,
        "block_hash": header["hash"].lower(),
        "timestamp": int(header["timestamp"], 16),
        "uni_usdc": uni[0],
        "uni_weth": uni[1],
        "sushi_usdc": sushi[0],
        "sushi_weth": sushi[1],
        "aave_bps": premium,
        "collector": f"{collector:#042x}",
        "balancer_rate": rate,
    }
