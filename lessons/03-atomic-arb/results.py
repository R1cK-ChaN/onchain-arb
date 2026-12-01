"""Compare the published measurements with pinned reserves and the recorded Forge suite."""

from decimal import Decimal
from math import isqrt
import re

MAIN_BLOCK = 26_527_187
ORIGINAL_BLOCK = 26_499_325
WETH = 10**18
SALE = 5 * WETH
WETH_TOKEN = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"  # PF-1

# PF-22 and PF-103. Both pairs return (USDC, WETH) in that order (PF-3).
MULTICALL = "0xcA11bde05977b3631167028862bE2a173976CA11"
PAIRS = (
    "0xB4e16d0168e52d35CaCD2c6185b44281Ec28C9Dc",
    "0x397FF1542f962076d0BFE58eA045FfA2d347ACa0",
)

UNTOUCHED = "test_InsideFeeBand_RoundTripRevertsAndChangesNothing()"
WIN = "test_AfterLargeTrade_RoundTripEarnsExactlyThePredictedProfit()"
EVEN = "test_ExactBreakEvenRevertsAndChangesNothing()"
LATE = "test_SecondArbitrageurWithTheSameTradeReverts()"


def reserve_calldata():
    """Encode one aggregate3 with two required getReserves() calls."""
    words = [32, 2, 64, 224]
    for pair in PAIRS:
        words.extend((int(pair, 16), 0, 96, 4, 0x0902F1AC << 224))
    return "0x82ad56cb" + "".join(f"{word:064x}" for word in words)


def decode_reserves(reply):
    if not isinstance(reply, str) or not re.fullmatch(r"0x[0-9a-fA-F]{1024}", reply):
        raise ValueError("Incomplete Multicall3 reserve reply")
    words = [int(reply[i:i + 64], 16) for i in range(2, len(reply), 64)]
    if words[:4] != [32, 2, 64, 256]:
        raise ValueError("Unexpected Multicall3 result offsets")
    pairs = []
    for i in (4, 10):
        success, offset, length, usdc, weth, timestamp = words[i:i + 6]
        if (success, offset, length) != (1, 64, 96):
            raise ValueError("Invalid getReserves result")
        if not (0 < usdc < 2**112 and 0 < weth < 2**112 and timestamp < 2**32):
            raise ValueError("Invalid getReserves values")
        pairs.append((usdc, weth))
    return pairs


def amount_out(amount, reserve_in, reserve_out):
    return 997 * amount * reserve_out // (1000 * reserve_in + 997 * amount)


def sizing(uni_usdc, uni_weth, sushi_usdc, sushi_weth):
    """Replay both estimates at the reserves after the fork sale."""
    a = 997**2 * uni_usdc * sushi_weth
    b = 1000**2 * uni_weth * sushi_usdc
    c = 997 * (1000 * sushi_usdc + 997 * uni_usdc)
    split = max(0, (isqrt(a) * isqrt(b) - b) // c)
    joint = max(0, (isqrt(a * b) - b) // c)
    middle = amount_out(split, uni_weth, uni_usdc)
    denominator = 997 * (uni_usdc - middle)
    minimum = (1000 * uni_weth * middle + denominator - 1) // denominator
    return split, joint, minimum


def fork_tests(output):
    suites = [suite for name, suite in output.items() if name.endswith(":TwoPoolArbTest")]
    if len(suites) != 1:
        raise ValueError("Expected one TwoPoolArbTest suite")
    return suites[0]["test_results"]


def forge_logs(block, tests):
    logs = {}
    for name in (UNTOUCHED, WIN, EVEN, LATE):
        test = tests.get(name, {})
        if test.get("status") != "Success":
            raise ValueError(f"Missing successful Forge test at {block}: {name}")
        values = {}
        for line in test["decoded_logs"]:
            key, sep, value = line.rpartition(": ")
            if sep and re.fullmatch(r"[+-]?\d+(?:\.\d+)?", value):
                if key in values:
                    raise ValueError(f"Duplicate Forge log in {name}: {key}")
                values[key] = Decimal(value)
        if values.get("fork block") != block:
            raise ValueError(f"Wrong or missing fork block in {name}")
        logs[name] = values
    return logs


def last_trade(test, amount, expected_back, check_reserves=False):
    """Read the final roundTrip call and the Solidity test's before/after reads."""
    execution, = [arena for kind, arena in test["traces"] if kind == "Execution"]
    calls = [node["trace"] for node in execution["arena"] if node["parent"] == 0]
    # roundTrip(address,address,address,uint256) on the selected route.
    calldata = "0x0f2e4e0f" + "".join(f"{int(address, 16):064x}" for address in (*PAIRS, WETH_TOKEN))
    indices = [i for i, call in enumerate(calls) if call["data"].startswith(calldata)]
    if not indices:
        raise ValueError("Missing roundTrip execution trace")
    i = indices[-1]
    trade = calls[i]
    if trade["data"] != calldata + f"{amount:064x}":
        raise ValueError("Final roundTrip input differs from the quote")
    if trade["success"]:
        if int(trade["output"], 16) != expected_back - amount:
            raise ValueError("roundTrip return differs from the quote")
        outcome = "Filled"
    else:
        # NotProfitable(uint256,uint256) carries both the input and would-be return.
        if trade["output"] != f"0x843e30ec{amount:064x}{expected_back:064x}":
            raise ValueError("Unexpected roundTrip revert data")
        outcome = "Reverted"

    def before_after(address, data):
        def matches(call):
            return call["success"] and call["address"].lower() == address.lower() and call["data"] == data

        before = [call["output"] for call in calls[:i] if matches(call)]
        after = [call["output"] for call in calls[i + 1:] if matches(call)]
        if not before or not after:
            raise ValueError("Missing before/after reads around roundTrip")
        return before[-1], after[0]

    # balanceOf(TRADER) directly in the test, outside the roundTrip subcalls.
    before, after = before_after(WETH_TOKEN, f"0x70a08231{0xa11ce:064x}")
    changes = []
    if check_reserves:
        for pair in PAIRS:
            before_pair, after_pair = before_after(pair, "0x0902f1ac")
            if not all(re.fullmatch(r"0x[0-9a-fA-F]{192}", value) for value in (before_pair, after_pair)):
                raise ValueError("Incomplete getReserves trace")
            changes.append(before_pair[2:130] != after_pair[2:130])
    return outcome, int(after, 16) - int(before, 16), any(changes)


def compare(block, forge_json, multicall_result):
    """Return display strings at the published precision, including any mismatches."""
    if block not in (MAIN_BLOCK, ORIGINAL_BLOCK):
        raise ValueError(f"No published measurements at {block}")
    tests = fork_tests(forge_json)
    logs = forge_logs(block, tests)
    (uni_usdc, uni_weth), (sushi_usdc, sushi_weth) = decode_reserves(multicall_result)
    pre_gap = sushi_usdc * uni_weth * 1_000_000 // (sushi_weth * uni_usdc) - 1_000_000
    untouched = amount_out(amount_out(WETH, uni_weth, uni_usdc), sushi_usdc, sushi_weth)

    seller_received = amount_out(SALE, sushi_weth, sushi_usdc)
    sushi_usdc -= seller_received
    sushi_weth += SALE
    sale_gap = sushi_usdc * uni_weth * 1_000_000 // (sushi_weth * uni_usdc) - 1_000_000
    split, joint, candidate = sizing(uni_usdc, uni_weth, sushi_usdc, sushi_weth)

    def trial(amount):
        middle = amount_out(amount, uni_weth, uni_usdc)
        return middle, amount_out(middle, sushi_usdc, sushi_weth)

    middle, back = trial(candidate)
    profit = back - candidate
    small = candidate * 90 // 100
    large = candidate * 110 // 100
    small_profit = trial(small)[1] - small
    large_profit = trial(large)[1] - large
    even_in = amount_out(1, sushi_usdc, sushi_weth)
    even_back = trial(even_in)[1]

    uni_after = (uni_usdc - middle, uni_weth + candidate)
    sushi_after = (sushi_usdc + middle, sushi_weth - back)
    final_gap = sushi_after[0] * uni_after[1] * 1_000_000 // (sushi_after[1] * uni_after[0]) - 1_000_000
    late_back = amount_out(amount_out(candidate, uni_after[1], uni_after[0]), *sushi_after)

    sale_value = SALE * uni_usdc // uni_weth
    profit_value = profit * uni_usdc // uni_weth
    shortfall = sale_value - seller_received
    remainder = shortfall - profit_value
    lower_bound = 997**2 - 1000**2  # In hundredths of a basis point (PF-4).

    def checked(test, label, raw, places=0):
        if logs[test].get(label) != Decimal(raw).scaleb(-places):
            raise ValueError(f"Forge and pinned reserves disagree at {block}, {test}: {label}")

    checked(UNTOUCHED, "gap, SushiSwap vs Uniswap (bps)", pre_gap, 2)
    checked(UNTOUCHED, "1 WETH in would return (WETH)", untouched, 18)
    checked(WIN, "gap before the large trade (bps)", pre_gap, 2)
    checked(WIN, "large trade sold (WETH)", SALE, 18)
    checked(WIN, "large trade received (USDC)", seller_received, 6)
    checked(WIN, "gap after the large trade (bps)", sale_gap, 2)
    checked(WIN, "candidate input (WETH)", candidate, 18)
    checked(WIN, "first swap quote (USDC)", middle, 6)
    checked(WIN, "predicted profit (WETH)", profit, 18)
    checked(WIN, "profit at 90% of candidate input (WETH)", small_profit, 18)
    checked(WIN, "profit at 110% of candidate input (WETH)", large_profit, 18)
    checked(WIN, "actual profit (WETH)", profit, 18)
    checked(WIN, "round trip return (WETH)", back, 18)
    checked(WIN, "WETH sold at pre-sale Uniswap price (USDC)", sale_value, 6)
    checked(WIN, "seller shortfall (USDC)", shortfall, 6)
    checked(WIN, "actual profit at pre-sale Uniswap price (USDC)", profit_value, 6)
    checked(WIN, "shortfall less arbitrage profit (USDC)", remainder, 6)
    checked(WIN, "gap after the round trip (bps)", final_gap, 2)
    checked(EVEN, "break-even input and quoted return (wei of WETH)", even_in)
    checked(LATE, "first arbitrageur's profit (WETH)", profit, 18)
    checked(LATE, "second would have got back (WETH)", late_back, 18)
    checked(LATE, "for an input of (WETH)", candidate, 18)
    if even_in != even_back or not (untouched < WETH and back > candidate > late_back):
        raise ValueError(f"Reserve quotes disagree with the Forge outcomes at {block}")

    untouched_outcome, untouched_delta, untouched_changed = last_trade(tests[UNTOUCHED], WETH, untouched, True)
    first_outcome, first_delta, _ = last_trade(tests[WIN], candidate, back)
    late_outcome, late_delta, _ = last_trade(tests[LATE], candidate, late_back)
    even_outcome, even_delta, even_changed = last_trade(tests[EVEN], even_in, even_back, True)
    if first_delta != profit:
        raise ValueError("Traced balance gain differs from the reported Forge profit")
    rows = []

    def row(name, unit, published, observed):
        rows.append(dict(measurement=name, unit=unit, published=published, rerun=observed, match=published == observed))

    def number(name, unit, published, raw, places=0, display=None):
        precision = places if display is None else display
        sign = "+" if published.startswith("+") else ""
        actual = format(Decimal(raw).scaleb(-places), f"{sign}.{precision}f")
        row(name, unit, published, actual)

    row("Untouched outcome", "outcome", "Reverted", untouched_outcome)
    row("First trader outcome", "outcome", "Filled", first_outcome)
    row("Late trader outcome", "outcome", "Reverted", late_outcome)

    if block == ORIGINAL_BLOCK:
        number("Split-root estimate", "WETH", "4.406347091505514387", split, 18)
        number("Joint-root estimate", "WETH", "4.406347091505514388", joint, 18)
        number("Joint minus split", "wei", "1", joint - split)
        number("Smallest input", "WETH", "4.406347091025662580", candidate, 18)
        if trial(candidate - 1)[0] >= middle:
            raise ValueError("Candidate is not the lower edge of the first-hop output")
        for name, amount in (("split", split), ("joint", joint), ("smallest", candidate)):
            output, returned = trial(amount)
            number(f"First hop, {name}", "USDC", "7469.187385", output, 6)
            number(f"Final return, {name}", "WETH", "4.732193294363645966", returned, 18)
        number("Extra profit over split-root estimate", "wei", "479851807", profit - (trial(split)[1] - split))
        return rows

    number("Gap before sale", "bps", "+3.82", pre_gap, 2)
    number("Untouched input", "WETH", "1", WETH, 18, 0)
    number("Untouched return", "WETH", "0.978585762217428441", untouched, 18)
    number("Untouched loss", "WETH", "0.021414237782571559", WETH - untouched, 18)
    number("Sale input", "WETH", "5", SALE, 18, 0)
    number("Sale proceeds", "USDC", "7667.011989", seller_received, 6)
    number("Sale value at Uniswap spot", "USDC", "8272.285823", sale_value, 6)
    number("Gap after sale", "bps", "-1363.22", sale_gap, 2)
    number("Candidate input", "WETH", "4.404983422107371163", candidate, 18)
    number("First swap", "USDC", "7259.616739", middle, 6)
    number("Final return", "WETH", "4.725669314670625858", back, 18)
    number("Quoted profit", "WETH", "0.320685892563254695", profit, 18)
    number("WETH balance gain", "WETH", "0.320685892563254695", first_delta, 18)
    number("Profit at 90% input", "WETH", "0.317676228352479880", small_profit, 18)
    number("Profit at 110% input", "WETH", "0.317716800435886324", large_profit, 18)
    number("Gap after round trip", "bps", "-57.88", final_gap, 2)
    gas = logs[WIN].get("gasleft delta around _roundTripAs in this test")
    if gas is None or gas <= 0 or gas != int(gas):
        raise ValueError(f"Missing or invalid Forge gas timer at {block}")
    number("Gas around _roundTripAs", "gas", "156185", int(gas))
    number("Break-even input", "wei", "697730027", even_in)
    number("Break-even return", "wei", "697730027", even_back)
    row("Break-even outcome", "outcome", "Reverted", even_outcome)
    number("Late trader return", "WETH", "4.124265435532794202", late_back, 18)
    number("Seller shortfall", "USDC", "605.273834", shortfall, 6)
    number("Arbitrage profit at Uniswap spot", "USDC", "530.561072", profit_value, 6)
    number("Shortfall less profit", "USDC", "74.712762", remainder, 6)
    number("Lower fee boundary", "bps", "-59.91", lower_bound, 2)
    number("Margin inside lower boundary", "bps", "2.03", final_gap - lower_bound, 2)
    number("Late trader quoted loss", "WETH", "0.280717986574576961", candidate - late_back, 18)
    for name, changed in (("Untouched", untouched_changed), ("Break-even", even_changed)):
        row(f"{name} reserve changes", "both pairs", "unchanged", "changed" if changed else "unchanged")
    for name, delta in (("Untouched", untouched_delta), ("Break-even", even_delta), ("Late trader", late_delta)):
        number(f"{name} balance change", "wei", "0", delta)
    number("Figure, untouched quote", "WETH", "-0.021", untouched - WETH, 18, 3)
    number("Figure, first trader quote and gain", "WETH", "+0.321", profit, 18, 3)
    number("Figure, late trader quote", "WETH", "-0.281", late_back - candidate, 18, 3)
    return rows


def figure_scenarios(rows):
    """Use unrounded wei for the plotted coordinates and the passing tests' outcomes."""
    values = {row["measurement"]: row["rerun"] for row in rows}

    def wei(label):
        return int(Decimal(values[label]).scaleb(18))

    return (
        ("Inside the fee band", values["Untouched outcome"], -wei("Untouched loss"), int(values["Untouched balance change"])),
        ("First after the sale", values["First trader outcome"], wei("Quoted profit"), wei("WETH balance gain")),
        ("Second, same trade", values["Late trader outcome"], -wei("Late trader quoted loss"), int(values["Late trader balance change"])),
    )
