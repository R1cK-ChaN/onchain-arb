"""Read the two pinned reserve results and reconstruct the lesson's integer quotes."""

import json
import re

from fork_cache import BLOCK, HEADER_READS, matches_pinned_header, pinned_read

# PF-22 and PF-103 identify Multicall3 and the two USDC/WETH pairs.
MULTICALL = "0xcA11bde05977b3631167028862bE2a173976CA11"
UNI = "0xB4e16d0168e52d35CaCD2c6185b44281Ec28C9Dc"
SUSHI = "0x397FF1542f962076d0BFE58eA045FfA2d347ACa0"
ETH = 10**18
INPUT = 44 * ETH // 10
SHOCK = 5 * ETH
BREAK_EVEN = 9_138_540_382_957_862_545  # Input exercised in ProfitBid.t.sol.


def reserve_calldata():
    """Encode aggregate3 with two required getReserves() calls, in pool order."""
    words = [32, 2, 64, 224]  # Array offset, length and offsets to its two tuples.
    for pair in (UNI, SUSHI):
        words.extend((int(pair, 16), 0, 96, 4, 0x0902F1AC << 224))
    return "0x82ad56cb" + "".join(f"{word:064x}" for word in words)


def decode_reserves(reply):
    """Decode the two successful (bool, bytes) results with three words per pool."""
    if not isinstance(reply, str) or not re.fullmatch(r"0x[0-9a-fA-F]{1024}", reply):
        raise ValueError("Incomplete Multicall3 reserve reply")
    words = [int(reply[start:start + 64], 16) for start in range(2, len(reply), 64)]
    if words[:4] != [32, 2, 64, 256]:
        raise ValueError("Unexpected Multicall3 array or offsets")
    reserves = []
    for index in (4, 10):
        success, offset, length, usdc, weth, timestamp = words[index:index + 6]
        if (success, offset, length) != (1, 64, 96):
            raise ValueError("Invalid getReserves result")
        if not (0 < usdc < 2**112 and 0 < weth < 2**112 and timestamp < 2**32):
            raise ValueError("Invalid getReserves values")
        reserves.append((usdc, weth))
    return reserves


def cached_reserves(path):
    """Select precisely the pinned Multicall3 input from the saved RPC requests."""
    saved = json.loads(path.read_text())
    calldata = reserve_calldata()
    headers = []
    reserves = []
    for key, reply in saved.items():
        method, params = json.loads(key)
        if not pinned_read(method, params):
            raise ValueError(f"Cached request is outside the pinned fork: {method}")
        if method in HEADER_READS:
            headers.append(reply)
        if method == "eth_call" and len(params) == 2:
            tx = params[0]
            data = tx.get("input", tx.get("data", "")).lower()
            if tx.get("to", "").lower() == MULTICALL.lower() and data == calldata:
                reserves.append(decode_reserves(reply))
    if not headers or not all(matches_pinned_header(header) for header in headers):
        raise ValueError(f"Missing or incorrect cached header for block {BLOCK}")
    if not reserves or any(pairs != reserves[0] for pairs in reserves):
        raise ValueError(f"Missing or conflicting reserve reads for block {BLOCK}")
    return reserves[0]


def market_quotes(reserves):
    """Follow the actual reserve changes through the local sale and winning trade (PF-4)."""
    def out(amount, reserve_in, reserve_out):
        return amount * 997 * reserve_out // (reserve_in * 1000 + amount * 997)

    (uni_usdc, uni_weth), (sushi_usdc, sushi_weth) = reserves
    middle = out(INPUT, uni_weth, uni_usdc)
    untouched = out(middle, sushi_usdc, sushi_weth)
    sushi_usdc -= out(SHOCK, sushi_weth, sushi_usdc)
    sushi_weth += SHOCK
    back = out(middle, sushi_usdc, sushi_weth)
    next_middle = out(INPUT, uni_weth + INPUT, uni_usdc - middle)
    second = out(next_middle, sushi_usdc + middle, sushi_weth - back)
    break_even_middle = out(BREAK_EVEN, uni_weth, uni_usdc)
    smaller_middle = out(BREAK_EVEN - 1, uni_weth, uni_usdc)
    return {
        "untouched": untouched, "gross": back - INPUT, "second": second,
        "break_even_input": BREAK_EVEN, "break_even_middle": break_even_middle,
        "break_even_return": out(break_even_middle, sushi_usdc, sushi_weth),
        "smaller_middle": smaller_middle, "smaller_return": out(smaller_middle, sushi_usdc, sushi_weth),
    }


def check_forge(output, quotes):
    """Match the named tests and their emitted amounts to the independently quoted trades."""
    test_output, separator, summary = output.partition("\nSuite result: ")
    if not separator or not summary.startswith("ok. 7 passed; 0 failed; 0 skipped;") or "\nSuite result: " in summary:
        raise ValueError("Missing or unsuccessful Forge suite result")
    logs = {}
    current = None
    for line in test_output.splitlines():
        passed = re.match(r"\[PASS\] (test_\w+)\(\)", line)
        if passed:
            current = logs.setdefault(passed[1], [])
        value = re.match(r"\s*(gross WETH wei|paid ETH wei|kept WETH wei|losing quote WETH wei): (\d+)\b", line)
        if value and current is not None:
            current.append((value[1], int(value[2])))

    def split(bps):
        gross = quotes["gross"]
        paid = gross * bps // 10_000
        return [("gross WETH wei", gross), ("paid ETH wei", paid), ("kept WETH wei", gross - paid)]

    second = [("losing quote WETH wei", quotes["second"])]
    expected = {
        "test_EitherOrderPaysOnlyTheFirstBid": split(2500) + second + split(7500) + second,
        "test_ExactBreakEvenRevertsAndOneWeiProfitSucceeds": [],
        "test_InvalidShareReverts": [],
        "test_LossPaysNothing": [("losing quote WETH wei", quotes["untouched"])],
        "test_OneWeiAboveNetRollsEverythingBack": split(7500),
        "test_RecipientRejectsEthAndUndoesTheTrade": [],
        "test_ZeroAndFullShare": split(0) + split(10_000),
    }
    for name, amounts in expected.items():
        if logs.get(name) != amounts:
            raise ValueError(f"Missing Forge pass or mismatched amounts for {name}")
    if (quotes["break_even_middle"] != quotes["smaller_middle"]
            or quotes["break_even_return"] != quotes["break_even_input"]
            or quotes["smaller_return"] != quotes["break_even_input"]):
        raise ValueError("Cached reserves disagree with the Forge break-even and one-wei trades")
