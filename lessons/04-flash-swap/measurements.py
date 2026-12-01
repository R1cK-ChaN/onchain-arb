"""Compare both recorded fork experiments with their published measurements."""

from math import isqrt
import re

CURRENT = 26_527_219
LEGACY = 26_499_359
ETH = 10**18
MULTICALL = "0xcA11bde05977b3631167028862bE2a173976CA11"
UNI = "0xb4e16d0168e52d35cacd2c6185b44281ec28c9dc"
SUSHI = "0x397ff1542f962076d0bfe58ea045ffa2d347aca0"
WETH = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"
USDC = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
TRADER = 0xA11CE
# Four-byte ABI selectors for the calls inspected in Forge's raw traces.
TRANSFER = "0xa9059cbb"
BALANCE_OF = "0x70a08231"
FLASH_ROUND_TRIP = "0xbb0dd90b"
FUNDED_ROUND_TRIP = "0x0f2e4e0f"
SWAP = "0x022c0d9f"
BORROW_USDC = "0x37a690dc"

ROUTES = "test_FlashAndFundedRoutesMatch"
LOSS = "test_LosingQuoteRevertsAndPreservesReserves"
REPAY = "test_PairRefusesARepaymentThatIsTooSmall"
FORK_TESTS = (
    ROUTES, LOSS, REPAY, "test_BreakEvenRoundTripRevertsAndPreservesReserves",
    "test_CallbackIgnoresCallersOtherThanTheActivePair",
    "test_FormerPairCallbackRevertsAfterSuccessfulSwap", "test_ActivePairWithWrongSenderReverts",
)


def reserve_calldata():
    """Batch both getReserves calls with Multicall3 aggregate3 (PF-22, PF-103)."""
    words = [32, 2, 64, 224]
    for pair in (UNI, SUSHI):
        words.extend((int(pair, 16), 0, 96, 4, 0x0902F1AC << 224))
    return "0x82ad56cb" + "".join(f"{word:064x}" for word in words)


def decode_reserves(reply):
    """Read (Uni USDC, Uni WETH, Sushi USDC, Sushi WETH) in native units."""
    if not isinstance(reply, str) or not re.fullmatch(r"0x[0-9a-fA-F]{1024}", reply):
        raise ValueError("Incomplete aggregate3 result")
    words = [int(reply[i:i + 64], 16) for i in range(2, len(reply), 64)]
    if words[:4] != [32, 2, 64, 256]:
        raise ValueError("Invalid aggregate3 array offsets")
    reserves = []
    for i in (4, 10):
        success, offset, size, usdc, weth, timestamp = words[i:i + 6]
        if (success, offset, size) != (1, 64, 96) or timestamp >= 2**32:
            raise ValueError("Unsuccessful or malformed getReserves response")
        if not (0 < usdc < 2**112 and 0 < weth < 2**112):
            raise ValueError("Invalid pool reserves")
        reserves.extend((usdc, weth))
    return tuple(reserves)


def amount_out(amount, reserve_in, reserve_out):
    return 997 * amount * reserve_out // (1000 * reserve_in + 997 * amount)


def post_sale(reserves, sale):
    u1, w1, u2, w2 = reserves
    return u1, w1, u2 - amount_out(sale, w2, u2), w2 + sale


def peak_bound(reserves):
    """Floor an upper bound on the continuous maximum, as in test_sizing.py."""
    u1, w1, u2, w2 = reserves
    a = 997**2 * u1 * w2
    b = 1000**2 * w1 * u2
    c = 997 * (1000 * u2 + 997 * u1)
    return (a + b - 2 * isqrt(a * b)) // c


def named_int(test, label, decimals=0):
    values = [line[len(label) + 2:] for line in test["decoded_logs"] if line.startswith(label + ": ")]
    if len(values) != 1 or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", values[0]):
        raise ValueError(f"Expected one unsigned Forge log for {label}")
    whole, _, fraction = values[0].partition(".")
    if len(fraction) > decimals:
        raise ValueError(f"Excess precision for {label}")
    return int(whole + fraction.ljust(decimals, "0"))


def suite(results, contract, names, block=None):
    suites = [suite for path, suite in results.items() if path.endswith(":" + contract)]
    if len(suites) != 1:
        raise ValueError(f"Missing or ambiguous suite {contract}")
    tests = suites[0]["test_results"]
    if set(tests) != {name + "()" for name in names}:
        raise ValueError(f"Unexpected test set for {contract}")
    passed = {}
    for name in names:
        test = tests[name + "()"]
        if test["status"] != "Success":
            raise ValueError(f"{name} did not pass")
        if block is not None and named_int(test, "fork block") != block:
            raise ValueError(f"Incorrect fork block for {name}")
        passed[name] = test
    return passed


def execution(test):
    arenas = [tree["arena"] for kind, tree in test["traces"] if kind == "Execution"]
    if len(arenas) != 1 or not arenas[0]:
        raise ValueError("Missing or ambiguous Forge execution trace")
    return [node["trace"] for node in arenas[0]]


def calls(traces, selector, address=None):
    return [t for t in traces if t["data"].startswith(selector) and (address is None or t["address"] == address)]


def one(entries):
    if len(entries) != 1:
        raise ValueError(f"Expected one matching trace, found {len(entries)}")
    return entries[0]


def arg(trace, index):
    start = 10 + 64 * index
    word = trace["data"][start:start + 64]
    if len(word) != 64:
        raise ValueError("Incomplete trace calldata")
    return int(word, 16)


def route_trades(routes, pre_sale):
    """Get each funding path's executed amounts and compare them with the independent reserve reads."""
    traces = execution(routes)
    caller = traces[0]["address"]
    transfers = calls(traces, TRANSFER, WETH)
    sale = arg(one([t for t in transfers if arg(t, 0) == int(SUSHI, 16)]), 1)
    deposit = arg(one([t for t in transfers if t["caller"] == caller and arg(t, 0) == TRADER]), 1)
    balances = [int(t["output"], 16) for t in calls(traces, BALANCE_OF, WETH) if arg(t, 0) == TRADER]
    flash = one(calls(traces, FLASH_ROUND_TRIP))
    funded = one(calls(traces, FUNDED_ROUND_TRIP))
    uni_swaps = calls(traces, SWAP, UNI)      # Flash and funded.
    sushi_swaps = calls(traces, SWAP, SUSHI)  # Sale, flash, funded.
    if len(uni_swaps) != 2 or len(sushi_swaps) != 3 or len(balances) < 2:
        raise ValueError("Incomplete route or balance traces")
    u1, w1, u2, w2 = post_sale(pre_sale, sale)
    trades = {}
    for name, route, uni, sushi, start in (
        ("funded", funded, uni_swaps[1], sushi_swaps[2], balances[0] + deposit),
        ("flash", flash, uni_swaps[0], sushi_swaps[1], balances[0]),
    ):
        paid = arg(route, 3)
        middle = arg(uni, 0)
        back = arg(sushi, 1)
        profit = int(route["output"], 16)
        if not (middle == amount_out(paid, w1, u1) and back == amount_out(middle, u2, w2)
                and profit == back - paid):
            raise ValueError(f"{name} trace disagrees with pinned reserves")
        for value, log, decimals in (
            (paid, "round-trip size (WETH)", 18), (middle, "USDC from Uniswap", 6),
            (back, "WETH back from SushiSwap", 18), (profit, "gross profit on each route (WETH)", 18),
        ):
            if value != named_int(routes, log, decimals):
                raise ValueError(f"{name} trace disagrees with {log}")
        trades[name] = dict(start=start, paid=paid, middle=middle, back=back, profit=profit,
                            gas=named_int(routes, name + " call gas"))
    if balances[-1] != trades["funded"]["start"] + trades["funded"]["profit"]:
        raise ValueError("Funded trader balance disagrees with returned profit")
    return sale, trades


def current_comparisons(results, pre_sale):
    tests = suite(results, "FlashSwapArbTest", FORK_TESTS, CURRENT)
    suite(results, "SizingTest", ("test_RoundingAtBlock26499359", "test_NeighborAtBlock26527219"))
    sale, trades = route_trades(tests[ROUTES], pre_sale)
    comparisons = [("sale into SushiSwap (WETH wei)", 5 * ETH, sale)]
    for name, expected_start, expected_gas in (("funded", 50 * ETH, 148_634), ("flash", 0, 247_339)):
        trade = trades[name]
        comparisons.extend((
            (f"{name} starting balance (WETH wei)", expected_start, trade["start"]),
            (f"{name} WETH paid (wei)", 4_406_744_034_496_239_460, trade["paid"]),
            (f"{name} USDC from Uniswap (micro-USDC)", 7_262_568_333, trade["middle"]),
            (f"{name} WETH from SushiSwap (wei)", 4_727_696_776_328_325_214, trade["back"]),
            (f"{name} gross WETH gain (wei)", 320_952_741_832_085_754, trade["profit"]),
            (f"{name} call gas", expected_gas, trade["gas"]),
        ))

    losing = one(calls(execution(tests[LOSS]), FLASH_ROUND_TRIP))
    repayment = arg(losing, 3)
    loss_return = named_int(tests[LOSS], "WETH back for a 1 WETH repayment", 18)
    u1, w1, u2, w2 = pre_sale
    if loss_return != amount_out(amount_out(repayment, w1, u1), u2, w2):
        raise ValueError("Untouched-pool quote disagrees with pinned reserves")
    repay_traces = execution(tests[REPAY])
    borrow_calls = calls(repay_traces, BORROW_USDC)
    if len(borrow_calls) != 2:
        raise ValueError("Missing short or full repayment trace")
    short, full = borrow_calls
    received = named_int(tests[REPAY], "USDC taken before paying", 6)
    if received != arg(short, 1) or received != arg(full, 1) or received != amount_out(arg(full, 2), w1, u1):
        raise ValueError("Borrowed USDC disagrees with repayment calldata or reserve quote")
    borrower = int(short["address"], 16)
    balances = [int(t["output"], 16) for t in calls(repay_traces, BALANCE_OF, USDC) if arg(t, 0) == borrower]
    if len(balances) != 2 or full["address"] != short["address"]:
        raise ValueError("Missing borrower balance checks")
    # Solidity Error(string) selector, dynamic offset, length and UTF-8 bytes.
    revert_k = "0x08c379a0" + f"{32:064x}{12:064x}" + b"UniswapV2: K".hex().ljust(64, "0")
    comparisons.extend((
        ("extra flash gas", 98_705, trades["flash"]["gas"] - trades["funded"]["gas"]),
        ("losing repayment (WETH wei)", ETH, repayment),
        ("losing quote return (WETH wei)", 978_646_505_254_588_776, loss_return),
        ("losing call reverted", True, not losing["success"]),
        ("borrowed USDC (micro-USDC)", 1_649_176_913, received),
        ("short repayment (WETH wei)", 99 * ETH // 100, arg(short, 2)),
        ("short repayment reverted with UniswapV2: K", True, not short["success"] and short["output"] == revert_k),
        ("borrower's USDC after short repayment (micro-USDC)", 0, balances[0]),
        ("full repayment (WETH wei)", ETH, arg(full, 2)),
        ("full repayment succeeded", True, full["success"]),
        ("borrower's USDC after full repayment (micro-USDC)", 1_649_176_913, balances[1]),
        ("gross profit reaches whole-wei upper bound", True,
         trades["flash"]["profit"] == peak_bound(post_sale(pre_sale, sale))),
    ))
    return comparisons


def historical_comparisons(funded, flash, pre_sale, rounded_sale, rounded_trades):
    funded_name = "test_AfterLargeTrade_RoundTripEarnsExactlyThePredictedProfit"
    flash_name = "test_WithNothing_FlashRoundTripEarnsTheLesson3Profit"
    funded = suite(funded, "TwoPoolArbTest", [funded_name], LEGACY)[funded_name]
    flash = suite(flash, "FlashSwapArbTest", [flash_name], LEGACY)[flash_name]
    gas_label = "gas used by the call, without the 21,000 base"
    funded_gas, flash_gas = named_int(funded, gas_label), named_int(flash, gas_label)
    if rounded_sale != named_int(funded, "large trade sold (WETH)", 18):
        raise ValueError("Different sales for original and rounded routes")
    reserves = post_sale(pre_sale, rounded_sale)
    u1, w1, u2, w2 = reserves
    comparisons = [
        ("original funded call gas", 156_185, funded_gas),
        ("original flash call gas", 247_252, flash_gas),
        ("original extra flash gas", 91_067, flash_gas - funded_gas),
    ]
    for name, test, input_label, profit_label in (
        ("funded", funded, "best input (WETH)", "actual profit (WETH)"),
        ("flash", flash, "round-trip size (WETH)", "trader's WETH after"),
    ):
        paid = named_int(test, input_label, 18)
        middle = amount_out(paid, w1, u1)
        # First input whose floored output covers the same micro-USDC (PF-4).
        divisor = 997 * (u1 - middle)
        smaller = (1000 * w1 * middle + divisor - 1) // divisor
        rounded = rounded_trades[name]
        if rounded["paid"] != smaller or rounded["middle"] != middle:
            raise ValueError(f"Rounded {name} input or output disagrees with minimum integer input")
        old_profit = named_int(test, profit_label, 18)
        if old_profit != amount_out(middle, u2, w2) - paid:
            raise ValueError(f"Original {name} profit disagrees with pinned reserves")
        comparisons.extend((
            (f"original {name} WETH input (wei)", 4_411_703_929_376_820_811, paid),
            (f"original {name} USDC output (micro-USDC)", 7_479_709_944, middle),
            (f"smaller {name} WETH input (wei)", 4_411_703_929_230_475_491, rounded["paid"]),
            (f"smaller {name} USDC output (micro-USDC)", 7_479_709_944, rounded["middle"]),
            (f"{name} gross profit improvement (wei)", 146_345_320, rounded["profit"] - old_profit),
            (f"{name} improved profit reaches whole-wei upper bound", True, rounded["profit"] == peak_bound(reserves)),
        ))
    return comparisons


def report(current, legacy_funded, legacy_flash, reserves, rounded):
    rounded_test = suite(rounded, "FlashSwapArbTest", [ROUTES], LEGACY)[ROUTES]
    sale, rounded_trades = route_trades(rounded_test, reserves[LEGACY])
    rows = []
    for block, comparisons in (
        (CURRENT, current_comparisons(current, reserves[CURRENT])),
        (LEGACY, historical_comparisons(legacy_funded, legacy_flash, reserves[LEGACY], sale, rounded_trades)),
    ):
        for label, published, rerun in comparisons:
            rows.append(dict(block=block, measurement=label, published=published, rerun=rerun, match=published == rerun))
    return {"comparisons": rows}
