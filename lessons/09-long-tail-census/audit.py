"""Compare the two published blocks with the census built from the RPC replies."""

from datetime import datetime, timezone
from fractions import Fraction

from census import (
    AGE_BUCKETS, FEE_BAND_BPS, USDC_DECIMALS, WETH_DECIMALS, age_bucket,
    amount_out, duration, percentile, reserve_weth, smooth_input,
)

OBSERVED_BLOCK = 26_527_857
EARLIER_BLOCK = 26_499_575
DAY = 86_400
WETH_UNIT = 10 ** WETH_DECIMALS


def single_input_profit(pair, buy_on):
    """The original census tested only the smooth input, rounded down to wei."""
    buy = pair["sushi_reserves"][:2]
    sell = pair["uni_reserves"][:2]
    if buy_on == "Uniswap V2":
        buy, sell = sell, buy
    size = smooth_input(buy, sell)
    if not size:
        return 0
    bought = amount_out(size, *buy)
    return max(0, amount_out(bought, sell[1], sell[0]) - size)


def usdc_value(wei, reserves, *, whole_micro_usdc=False):
    """USDC at reserve price. The CLI truncates to micro-USDC before display."""
    if reserves is None:
        return None
    micro = Fraction(wei * reserves[0], reserves[1])
    if whole_micro_usdc:
        micro = micro.numerator // micro.denominator
    return Fraction(micro, 10 ** USDC_DECIMALS)


def fixed(value, places):
    if value is None:
        return None
    # Round the fraction once, at the published precision.
    scale = 10 ** places
    rounded = round(value * scale)
    whole, digits = divmod(abs(rounded), scale)
    sign = "-" if rounded < 0 else ""
    return f"{sign}{whole}.{digits:0{places}d}"


def group_counts(rows):
    return [len(rows), sum(row["profit"] > 0 for row in rows), sum(row["net"] > 0 for row in rows)]


def publication_comparison(block, header, counts, pairs, rows, gas_cost, usdc_per_weth,
                           batch_sizes, successful_reads, symbol_count):
    """Return the observations at published precision and flag each disagreement."""
    if block not in (EARLIER_BLOCK, OBSERVED_BLOCK):
        raise ValueError("There is no published census for this block")

    checks = {}
    result = {"block": block, "block_hash": header["hash"], "checks": checks}

    def check(label, published, observed, *, matches=None):
        checks[label] = {
            "published": published,
            "observed": observed,
            "matches": published == observed if matches is None else matches,
        }

    pairs_by_token = {pair["token"]: pair for pair in pairs}
    single = {row["token"]: single_input_profit(pairs_by_token[row["token"]], row["buy_on"])
              for row in rows}
    seed_above = {token for token, profit in single.items() if profit > gas_cost}
    expanded_above = {row["token"] for row in rows if row["net"] > 0}
    expanded_positive = {row["token"] for row in rows if row["profit"] > 0}
    seed_positive = {token for token, profit in single.items() if profit > 0}
    recent = [row for row in rows if row["age"] < DAY]
    check("Single input, positive", 706 if block == EARLIER_BLOCK else 726, len(seed_positive))
    check("Expanded inputs, positive", 742 if block == EARLIER_BLOCK else 764, len(expanded_positive))
    check("Single input, above estimate", 28 if block == EARLIER_BLOCK else 29, len(seed_above))
    check("Expanded inputs, above estimate", 28 if block == EARLIER_BLOCK else 29, len(expanded_above))
    check("Same tokens above estimate at both choices of input", True, seed_above == expanded_above)

    if block == EARLIER_BLOCK:
        excluded = {token: profit for token, profit in single.items() if 0 < profit <= gas_cost}
        check("Single input, positive and excluded", 678, len(excluded))
        check("Estimate, USDC", "0.04466835", fixed(usdc_value(gas_cost, usdc_per_weth), 8))
        # The text names an amount but no token. Identify the nearest excluded
        # gain, so the audit also reports a concrete value when none matches.
        target = "0.04143304"
        nearest = None
        if excluded and usdc_per_weth:
            nearest = min(excluded, key=lambda token: abs(
                usdc_value(excluded[token], usdc_per_weth) - Fraction(target)))
        amount = usdc_value(excluded[nearest], usdc_per_weth) if nearest is not None else None
        check("One excluded single-input gain, USDC", target, fixed(amount, 8))
        result["excluded_example"] = (
            {"token": nearest, "profit_wei": str(excluded[nearest])} if nearest is not None else None
        )
        check("Under one day, all / single-input positive / above estimate", [306, 186, 0],
              [len(recent), sum(row["token"] in seed_positive for row in recent),
               sum(row["token"] in seed_above for row in recent)])
        return result

    def report_usdc(wei, places):
        return fixed(usdc_value(wei, usdc_per_weth, whole_micro_usdc=True), places)

    def percent(part, total):
        return fixed(Fraction(100 * part, total), 2) if total else None

    stamp = datetime.fromtimestamp(int(header["timestamp"], 16), timezone.utc)
    check("Header timestamp, UTC", "2026-11-30 11:41:11", stamp.strftime("%Y-%m-%d %H:%M:%S"))
    check("Base fee, gwei", "0.176694162", fixed(Fraction(int(header["baseFeePerGas"], 16), 10**9), 9))
    check("Uniswap V2 USDC per WETH", "1660.76", report_usdc(WETH_UNIT, 2))
    check("Contract reads / successful / symbol lookups", [20649, 20649, 15],
          [sum(batch_sizes), successful_reads, symbol_count])
    check("Multicall3 batches / largest batch", [73, 300], [len(batch_sizes), max(batch_sizes, default=0)])
    check("SushiSwap / against WETH / on both / positive reserves", [4843, 3426, 1339, 1264],
          [counts["sushi"], counts["against_weth"], counts["on_both"], len(rows)])
    smaller = [min(row["sushi_weth"], row["uni_weth"]) for row in rows]
    depths = [percentile(smaller, rank) for rank in (50, 90, 99)] if rows else []
    check("Smaller pool p50 / p90 / p99, WETH", ["0.000003283", "0.1311", "7.0092"],
          [fixed(Fraction(amount, WETH_UNIT), places) for amount, places in zip(depths, (9, 4, 4))])
    median_usdc = usdc_value(depths[0], usdc_per_weth) if depths else None
    check("Median smaller pool, USDC", "<0.01", fixed(median_usdc, 8),
          matches=median_usdc is not None and median_usdc < Fraction(1, 100))
    gaps = [row["gap_bps"] for row in rows]
    check("Reserve-price gap p50 / p90, bps", [954, 10709196],
          [round(percentile(gaps, rank)) for rank in (50, 90)] if rows else [])
    outside = sum(gap > FEE_BAND_BPS for gap in gaps)
    check("Fee band, bps", "60.3", fixed(FEE_BAND_BPS, 1))
    check("Outside fee band, pairs / percent", [939, "74.29"], [outside, percent(outside, len(rows))])
    gross = sum(row["profit"] for row in rows)
    net = sum(row["net"] for row in rows if row["net"] > 0)
    check("Gross gain, WETH / USDC", ["2.439802", "4051.93"],
          [fixed(Fraction(gross, WETH_UNIT), 6), report_usdc(gross, 2)])
    check("Fixed estimate, wei / USDC", [31307555093970, "0.051994"], [gas_cost, report_usdc(gas_cost, 6)])
    check("Above-estimate gain after gas, WETH / USDC", ["2.438393", "4049.59"],
          [fixed(Fraction(net, WETH_UNIT), 6), report_usdc(net, 2)])

    published_buckets = [[0, 0, 0], [4, 2, 0], [61, 32, 0], [225, 148, 2], [416, 304, 5], [558, 278, 22]]
    for (_, label), published in zip(AGE_BUCKETS, published_buckets):
        check(f"{label}, all / positive / above", published,
              group_counts([row for row in rows if age_bucket(row["age"]) == label]))
    check("Age table totals, all / positive / above", [1264, 764, 29], group_counts(rows))

    figure_rows = (
        ("Under 1 day", recent),
        ("1 to <30 days", [row for row in rows if DAY <= row["age"] < 30 * DAY]),
        ("30+ days", [row for row in rows if row["age"] >= 30 * DAY]),
    )
    groups = [[label, *group_counts(members)[1:]] for label, members in figure_rows]
    result["figure_groups"] = groups
    check("Figure bars, positive / above", [[182, 2], [304, 5], [278, 22]], [g[1:] for g in groups])
    check("Figure legend, positive / above", [764, 29], [sum(g[i] for g in groups) for i in (1, 2)])

    top = sorted(rows, key=lambda row: -row["net"])[:3]
    published_top = [
        ["0x9ea3b5b4ec044b70375236a281986106457b20ef", "1,269.030266", "0.494250", "3763.64", "6 h"],
        ["0xdada00a9c23390112d08a1377cc59f7d03d9df55", "0.263811", "0.000231", "198.81", "32 d"],
        ["0x368335dff7107a8de1c7e8ca8fd7490c56b187d1", "0.020000", "0.000101", "32.66", "745 d"],
    ]
    for rank, published in enumerate(published_top):
        observed = None
        if rank < len(top):
            row = top[rank]
            observed = [row["token"], reserve_weth(row["sushi_weth"]), reserve_weth(row["uni_weth"]),
                        report_usdc(row["net"], 2), duration(row["age"])]
        check(f"Rank {rank + 1}, token / Sushi WETH / Uni WETH / net USDC / age", published, observed)

    excluded = [row["profit"] for row in rows if 0 < row["profit"] <= gas_cost]
    check("Positive quotes excluded, pairs / gross USDC", [735, "0.83131"],
          [len(excluded), fixed(usdc_value(sum(excluded), usdc_per_weth), 5)])
    check("Additional positive quotes", 38, len(expanded_positive - seed_positive))
    older = [row for row in rows if row["age"] >= DAY]
    recent_above = sum(row["net"] > 0 for row in recent)
    older_above = sum(row["net"] > 0 for row in older)
    check("Under one day, all / above / other / percent above", [290, 2, 288, "0.69"],
          [len(recent), recent_above, len(recent) - recent_above, percent(recent_above, len(recent))])
    check("At least one day, all / above / percent above", [974, 27, "2.77"],
          [len(older), older_above, percent(older_above, len(older))])
    check("Largest quote in under-one-day group", True, bool(top) and top[0]["age"] < DAY)
    return result
