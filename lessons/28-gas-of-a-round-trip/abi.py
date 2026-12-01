"""Encode the benchmark calls and decode its two Multicall3 reserve replies."""

import re


SELECTORS = {
    "approve(address,uint256)": "095ea7b3",
    "balanceOf(address)": "70a08231",
    "transfer(address,uint256)": "a9059cbb",
    "swap(uint256,uint256,address,bytes)": "022c0d9f",
    "roundTrip(address,address,address,uint256)": "0f2e4e0f",
    "roundTrip(uint112,uint112,uint112,uint112,uint112,uint112,uint112)": "6e7eaf6e",
}


def word(value, bits=256):
    if type(value) is not int or not 0 <= value < 1 << bits:
        raise ValueError(f"invalid uint{bits}")
    return f"{value:064x}"


def address_word(address):
    if not isinstance(address, str) or not re.fullmatch(r"0x[0-9a-fA-F]{40}", address):
        raise ValueError("invalid address")
    return address[2:].lower().rjust(64, "0")


def calldata(signature, *args):
    selector = SELECTORS[signature]
    types = signature.partition("(")[2][:-1].split(",")
    head, tail = [], []
    for kind, value in zip(types, args, strict=True):
        if kind == "address":
            head.append(address_word(value))
        elif kind == "bytes":
            if value != "0x":
                raise ValueError("expected empty swap callback data")
            head.append(word(32 * len(types)))
            tail.append(word(0))
        else:
            head.append(word(value, int(kind[4:])))
    return "0x" + selector + "".join(head + tail)


def reserve_calldata(uni, sushi):
    # PF-22. Each tuple occupies five words: target, allowFailure, offset,
    # byte length and the padded getReserves selector.
    tuples = [
        address_word(pair) + word(0) + word(96) + word(4) + "0902f1ac".ljust(64, "0")
        for pair in (uni, sushi)
    ]
    return "0x82ad56cb" + word(32) + word(2) + word(64) + word(64 + 5 * 32) + "".join(tuples)


def decode_reserves(output):
    # Each of the two (success, returnData) tuples contains a three-word
    # getReserves reply. Check the canonical offsets and lengths as well as
    # the integer widths before using either pair's reserve values.
    if not isinstance(output, str) or not output.startswith("0x"):
        raise ValueError("invalid Multicall3 reserve reply")
    data = bytes.fromhex(output[2:])
    words = [int.from_bytes(data[i:i + 32], "big") for i in range(0, len(data), 32)]
    if len(data) != 16 * 32 or words[:4] != [32, 2, 64, 64 + 6 * 32]:
        raise ValueError("expected two reserve replies")
    reserves = []
    for start in (4, 10):
        ok, offset, length, reserve0, reserve1, timestamp = words[start:start + 6]
        if (ok, offset, length) != (1, 64, 96):
            raise ValueError("expected a successful getReserves result")
        if max(reserve0, reserve1) >= 1 << 112 or timestamp >= 1 << 32:
            raise ValueError("reserve or timestamp exceeds its ABI width")
        reserves.extend((reserve0, reserve1))
    return reserves
