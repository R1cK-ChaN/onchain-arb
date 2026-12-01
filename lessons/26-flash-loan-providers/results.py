"""Compare the recorded Forge tests and independently pinned quotes with the lesson."""

from datetime import datetime, timezone

from pinned_state import UNI, VAULT

WAD = 10**18
SWAP_FEE_PER_THOUSAND = 3  # Both pools use PF-4.
PREFIX = "test/FundingComparison.t.sol:"
COMPARISON = "FundingComparisonTest"
WETH = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"
ROUTES = {
    "Own WETH": ("OwnCapital", "own WETH"),
    "Uniswap V2 flash swap": ("PairFlashSwap", "pair flash swap"),
    "Aave V3 Core": ("AaveFlashLoan", "Aave flash loan"),
    "Balancer V2 Vault": ("BalancerFlashLoan", "Balancer flash loan"),
}
PAIR_UNPAID = "PairRefusesUnpaidSwap"
AAVE_UNPAID = "AaveCannotCollectWithoutApproval"
VAULT_UNPAID = "VaultRefusesUnpaidLoan"
MOCK_PAID = "BalancerPaysRoundedFeeToCollector"
MOCK_UNPAID = "VaultRefusesPrincipalWithoutFee"
SMALL = "SmallerGapRejectsAaveAndPaysZeroFeeBalancer"
MATH = "SmallerGapCoversZeroPremiumButNotAavePremium"
SUITES = {
    COMPARISON: [name for name, _ in ROUTES.values()] + [PAIR_UNPAID, AAVE_UNPAID, VAULT_UNPAID, MOCK_PAID, MOCK_UNPAID],
    "FundingSmallGapTest": [SMALL],
    "FundingMathTest": [MATH],
}
# These are the printed values to compare, never inputs to a calculation.
PUBLISHED = {
    "block_number": 26_527_187, "block_utc": "2026-11-30 09:26:47 UTC",
    "principal_wei": 4_411_703_929_376_820_811, "sale_wei": 5 * WAD,
    "sale_usdc_units": 7_667_011_989, "first_leg_usdc_units": 7_270_682_712,
    "second_leg_wei": 4_732_389_126_040_677_427, "aave_bps": 5, "balancer_rate": 0,
    "first_swap_fee_per_thousand": 3, "first_swap_fee_weth_8dp": "0.01323511", "unpaid_trials": 3,
    "mocked_fee_tests": 2, "mock_rate_bps": 1, "mock_fee_wei": 441_170_392_937_683,
    "tiny_loan_wei": 1, "tiny_fee_wei": 1, "small_sale_wei": 25 * WAD // 10,
    "small_gain_wei": 1_884_119_428_790_362, "small_aave_shortfall_wei": 321_732_535_898_049,
    "example_gas_price_wei": 10**9, "example_gas_cost_wei": 192_151_000_000_000,
}
# Fee in wei, profit in wei and isolated run gas. Order matches the English table.
PUBLISHED_ROUTES = {
    "Own WETH": (0, 320_685_196_663_856_616, 135_849),
    "Uniswap V2 flash swap": (0, 320_685_196_663_856_616, 162_544),
    "Aave V3 Core": (2_205_851_964_688_411, 318_479_344_699_168_205, 266_341),
    "Balancer V2 Vault": (0, 320_685_196_663_856_616, 192_151),
}


def quotes(state, principal, sale):
    """Apply PF-4 twice after the sale updates the SushiSwap reserves."""
    def out(amount, reserve_in, reserve_out):
        after_fee = amount * (1_000 - SWAP_FEE_PER_THOUSAND)
        return after_fee * reserve_out // (reserve_in * 1_000 + after_fee)

    sold = out(sale, state["sushi_weth"], state["sushi_usdc"])
    middle = out(principal, state["uni_weth"], state["uni_usdc"])
    back = out(middle, state["sushi_usdc"] - sold, state["sushi_weth"] + sale)
    return sold, middle, back


def check_equal(actual, expected, field):
    if actual != expected:
        raise ValueError(f"{field}: got {actual!r}, expected {expected!r}")


def named_amounts(test):
    result = {}
    for line in test["decoded_logs"]:
        label, sep, amount = line.rpartition(": ")
        if sep and amount.isdecimal():
            if label in result:
                raise ValueError(f"duplicate named amount: {label}")
            result[label] = int(amount)
    return result


def passed_tests(forge):
    tests = {}
    for suite, names in SUITES.items():
        results = forge[PREFIX + suite]["test_results"]
        check_equal(set(results), {f"test_{name}()" for name in names}, suite)
        for name in names:
            result = results[f"test_{name}()"]
            if result["status"] != "Success":
                raise ValueError(f"{name}: {result['status']} ({result.get('reason')})")
            tests[name] = result
    return tests


def execution(test):
    arena, = (group["arena"] for phase, group in test["traces"] if phase == "Execution")
    return [frame["trace"] for frame in arena]


def one_call(test, selector, *, address=None, caller=None, success=True):
    calls = [call for call in execution(test)
             if call["data"].startswith(selector) and call["success"] is success
             and (address is None or call["address"].lower() == address)
             and (caller is None or call["caller"].lower() == caller)]
    if len(calls) != 1:
        raise ValueError(f"expected one {selector} call, found {len(calls)}")
    return calls[0]


def arguments(call):
    data = bytes.fromhex(call["data"][10:])
    if len(data) % 32:
        raise ValueError("incomplete ABI words")
    return [int.from_bytes(data[n:n + 32], "big") for n in range(0, len(data), 32)]


def callback_loan(test):
    """Read amounts[0] and fees[0] from the Vault's actual receiveFlashLoan call."""
    words = arguments(one_call(test, "0xf04f2707", caller=VAULT))
    def single(offset):
        index = offset // 32
        if offset < 128 or offset % 32 or words[index:index + 1] != [1] or index + 1 >= len(words):
            raise ValueError("expected a single-token Vault callback")
        return words[index + 1]

    token, amount, fee = map(single, words[:3])
    check_equal(token, int(WETH, 16), "Vault callback asset")
    return amount, fee


def revert_reason(call):
    data = bytes.fromhex(call["output"][2:])
    if not data:
        return "empty data"
    if data[:4].hex() != "08c379a0" or int.from_bytes(data[4:36], "big") != 32:
        raise ValueError("expected Error(string) in the failed call")
    size = int.from_bytes(data[36:68], "big")
    if 68 + size > len(data):
        raise ValueError("truncated Error(string)")
    return data[68:68 + size].decode()


def summarize(forge, state):
    """Return stable measurements. Integrity errors raise; publication differences are listed."""
    tests = passed_tests(forge)
    logs = named_amounts(tests["OwnCapital"])
    principal = logs["route input (WETH wei)"]
    sale = logs["WETH sold into SushiSwap (wei)"]
    sold, middle, back = quotes(state, principal, sale)
    setup = {
        "fork block": state["block_number"], "WETH sold into SushiSwap (wei)": sale,
        "USDC the whale received (base units)": sold, "Aave premium (bps)": state["aave_bps"],
        "Vault fee rate (1e18 = 100%)": state["balancer_rate"], "route input (WETH wei)": principal,
        "first leg output (USDC base units)": middle, "second leg output (WETH wei)": back,
    }
    for name in SUITES[COMPARISON]:
        amounts = named_amounts(tests[name])
        check_equal({k: amounts[k] for k in setup}, setup, f"{name} setup vs pinned reads")

    aave_fee = (principal * state["aave_bps"] + 9_999) // 10_000
    vault_fee = (principal * state["balancer_rate"] + WAD - 1) // WAD
    routes = {}
    for route, (name, label) in ROUTES.items():
        test = tests[name]
        amounts = named_amounts(test)
        fee = amounts["additional lender fee (WETH wei)"]
        profit = amounts["profit after lender fee, before gas (WETH wei)"]
        gas = amounts["gas used by the isolated run transaction"]
        check_equal(fee, {"Aave V3 Core": aave_fee, "Balancer V2 Vault": vault_fee}.get(route, 0), f"{route} fee")
        check_equal(profit, back - principal - fee, f"{route} profit")
        check_equal(gas, int(test["gas_snapshots"][COMPARISON][label]), f"{route} isolated gas")
        routes[route] = {"fee_wei": fee, "profit_wei": profit, "gas": gas}

    failed_collection = one_call(tests[AAVE_UNPAID], "0x23b872dd", address=WETH, success=False)
    check_equal(arguments(failed_collection)[2], principal + aave_fee, "Aave collection amount")
    unpaid = {
        "Uniswap": revert_reason(one_call(tests[PAIR_UNPAID], "0x022c0d9f", address=UNI, success=False)),
        "Aave WETH transferFrom": revert_reason(failed_collection),
        "Balancer": revert_reason(one_call(tests[VAULT_UNPAID], "0x5c38449e", address=VAULT, success=False)),
    }
    tiny_revert = revert_reason(one_call(tests[MOCK_UNPAID], "0x5c38449e", address=VAULT, success=False))
    mock_rates = []
    for name in (MOCK_PAID, MOCK_UNPAID):
        getter = one_call(tests[name], "0xd877845c", address=state["collector"].lower())
        mock_rates.append(int(getter["output"], 16))
    check_equal(mock_rates[0], mock_rates[1], "mock fee rates")
    mock_rate = mock_rates[0]
    if mock_rate % (WAD // 10_000) != 0:
        raise ValueError("mock rate is not a whole number of basis points")
    loan, mock_fee = callback_loan(tests[MOCK_PAID])
    tiny, tiny_fee = callback_loan(tests[MOCK_UNPAID])
    check_equal(loan, principal, "mock loan")
    for amount, fee in ((loan, mock_fee), (tiny, tiny_fee)):
        check_equal(fee, (amount * mock_rate + WAD - 1) // WAD, "rounded callback fee")

    small = tests[SMALL]
    small_sale = int(one_call(small, "0xd0e30db0", address=WETH)["value"], 16)
    _, _, small_back = quotes(state, principal, small_sale)
    gain = small_back - principal
    balancer_run = one_call(small, "0x7c1b0cd8")
    aave_run = one_call(small, "0x7c1b0cd8", success=False)
    check_equal(arguments(balancer_run), [3, principal, 1], "small-gap Balancer input")
    check_equal(arguments(aave_run), [2, principal, 1], "small-gap Aave input")
    balance = "0x70a08231" + balancer_run["address"][2:].lower().zfill(64)
    balances = [call for call in execution(small) if call["data"].lower() == balance
                and call["address"].lower() == WETH and call["success"]]
    if not balances:
        raise ValueError("missing small-gap final borrower balance")
    check_equal(int(balances[-1]["output"], 16), gain - vault_fee, "small-gap final borrower balance")

    block_utc = datetime.fromtimestamp(state["timestamp"], timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    # Round the fee to the eight WETH decimals printed in Observed, using integers.
    units = (principal * SWAP_FEE_PER_THOUSAND + 1000 * 10**10 // 2) // (1000 * 10**10)
    example_price = 10**9  # Hypothetical gas price used in Reading the result.
    measured = {
        "block_number": state["block_number"], "block_utc": block_utc,
        "principal_wei": principal, "sale_wei": sale, "sale_usdc_units": sold,
        "first_leg_usdc_units": middle, "second_leg_wei": back,
        "aave_bps": state["aave_bps"], "balancer_rate": state["balancer_rate"],
        "first_swap_fee_per_thousand": SWAP_FEE_PER_THOUSAND,
        "first_swap_fee_weth_8dp": f"{units // 10**8}.{units % 10**8:08d}",
        "unpaid_trials": len(unpaid), "mocked_fee_tests": len(mock_rates),
        "mock_rate_bps": mock_rate * 10_000 // WAD, "mock_fee_wei": mock_fee,
        "tiny_loan_wei": tiny, "tiny_fee_wei": tiny_fee, "small_sale_wei": small_sale,
        "small_gain_wei": gain, "small_aave_shortfall_wei": aave_fee - gain,
        "example_gas_price_wei": example_price, "example_gas_cost_wei": routes["Balancer V2 Vault"]["gas"] * example_price,
    }
    differences = {}

    def compare(field, actual, printed):
        if actual != printed:
            differences[field] = {"published": printed, "rerun": actual}

    for field, printed in PUBLISHED.items():
        compare(field, measured[field], printed)
    for route, row in PUBLISHED_ROUTES.items():
        for field, printed in zip(("fee_wei", "profit_wei", "gas"), row):
            compare(f"{route} {field}", routes[route][field], printed)
    reverts = {**unpaid, "Balancer missing fee": tiny_revert, "Small-gap Aave": revert_reason(aave_run)}
    expected_reverts = {"Uniswap": "UniswapV2: INSUFFICIENT_INPUT_AMOUNT", "Aave WETH transferFrom": "empty data",
                        "Balancer": "BAL#515", "Balancer missing fee": "BAL#602", "Small-gap Aave": "no WETH profit"}
    for name, printed in expected_reverts.items():
        compare(name, reverts[name], printed)
    return {**measured, "block_hash": state["block_hash"], "routes": routes, "reverts": reverts,
            "passed_tests": sorted(tests), "differences": differences}
