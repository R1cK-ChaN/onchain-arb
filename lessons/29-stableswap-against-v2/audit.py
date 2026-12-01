#!/usr/bin/env python3
"""Compare the published measurements with the retained RPC bodies and Forge logs."""

import argparse
import csv
import hashlib
import os
import re
import sys
from datetime import datetime, timezone
from fractions import Fraction

import figures
from compare import decimal, fee_hurdle, gas_cost, marginal_prices, quote_rates, token
from curve_math import CurvePool, FEE_DENOMINATOR
from evidence import Evidence
from routes import DAI, USDC, V2_FEE_DEN, V2_FEE_NUM, Route, amount_out
from snapshot import BLOCK, BLOCK_HASHES, DATA, DECIMALS, RPC, read_snapshot

ROOT = DATA.parent


def fixed(value, places):
    return f"{decimal(value):.{places}f}"


def published_table(readme, heading):
    table, = (part for part in readme.split("\n\n") if part.startswith(f"| {heading}"))
    header, _, *rows = table.splitlines()
    return [
        [re.sub(r"(?<=\d),(?=\d)", "", cell.strip().strip("*").replace("−", "-")) for cell in line.strip("|").split("|")]
        for line in [header, *rows]
    ]


def state_rows(state, header, calls):
    """Compare the published text and tables at the precision used in the lesson."""
    block = state["block"]
    pool = CurvePool(state["balances"], state["amplification"], state["fee"])
    dai, usdc = state["dai_usdc"]
    ru, rw = state["usdc_weth"]
    curve, v2 = marginal_prices(pool, dai, usdc)
    hurdle = fee_hurdle(pool)
    surplus = 10_000 * (curve / v2 - 1) - hurdle
    cost_bound = Fraction(16_800 * state["base_fee"] * ru, rw)
    best = [Route(pool, dai, usdc, first).best() for first in (True, False)]

    yield "Block hash", BLOCK_HASHES[block], state["block_hash"], header
    yield "Best net result (USDC)", "0", (
        "0" if max(profit for _, profit in best) < cost_bound else "undetermined"
    ), f"{header} {calls}"
    samples = state["quotes"]
    inputs = {(i, j, dx) for i, j, dx, _ in samples}
    published_inputs = set()
    for i, decimals in enumerate((18, 6, 6)):
        unit = 10**decimals
        for j in range(3):
            if i != j:
                published_inputs.update((i, j, dx) for dx in (unit, 1000 * unit + 37, 1_000_000 * unit))
    matches = sum(pool.get_dy(i, j, dx) == out for i, j, dx, out in samples)
    scope = "Cross-check: " if block == BLOCK - 1 else ""
    yield scope + "get_dy matches / chain quotes", "18/18", f"{matches}/{len(samples)}", calls
    yield scope + "get_dy ordered pairs", "6", str(len({(i, j) for i, j, _ in inputs})), calls
    yield scope + "Inputs per pair (1 token, 1000 tokens + 37 raw units, 1000000 tokens)", "True", str(
        inputs == published_inputs
    ), calls
    if block == BLOCK - 1:
        size, profit = best[0]
        yield "Curve-first best input (USDC)", "750.841279", token(size), calls
        yield "Curve-first maximum gross profit (USDC)", "0.034278", token(profit), calls
        yield "Estimated gas lower bound (USDC, displayed to six places)", "1.358894", fixed(cost_bound / 10**6, 6), f"{header} {calls}"
        yield "Gap above fee hurdle (bp)", "0.91626", fixed(surplus, 5), calls
        return

    readme = (ROOT / "README.md").read_text()
    when = datetime.fromtimestamp(state["timestamp"], timezone.utc)
    yield "Timestamp (UTC)", "2023-03-11 13:00:11", when.strftime("%Y-%m-%d %H:%M:%S"), header
    yield "Base fee (gwei)", "52.453696266", token(state["base_fee"], 9), header
    yield "1 ETH marked in USDC", "1562.98296892", fixed(Fraction(ru * 10**12, rw), 8), calls
    balances = [token(x, d) for x, d in zip(state["balances"], DECIMALS, strict=True)]
    fee_percent = Fraction(pool.fee * 100, FEE_DENOMINATOR)
    quantities = [*balances, f"{state['amplification']} and {fixed(fee_percent, 2)}%",
                  token(pool.d, 18), token(dai, 18), token(usdc)]
    for (name, published), actual in zip(published_table(readme, "Pool quantity")[1:], quantities, strict=True):
        yield name, published, actual, calls

    ratio = Fraction(pool.xp[USDC], pool.xp[DAI])
    yield "Pool USDC/DAI above 8", "True", str(ratio > 8), calls
    yield "Curve fee multiplier", "0.9999", fixed(1 - fee_percent / 100, 4), calls
    yield "V2 fee multiplier", "0.997", fixed(Fraction(V2_FEE_NUM, V2_FEE_DEN), 3), calls
    i, j, dx = DAI, 2, 1000 * 10**18 + 37
    chain_quote, = (out for a, b, x, out in samples if (a, b, x) == (i, j, dx))
    yield "Middle DAI input, get_dy (USDT)", "932.654476", token(chain_quote), calls
    yield "Middle DAI input, exchange arithmetic (USDT)", "932.654475", token(pool.exchange_dy(i, j, dx)), calls

    columns, *published_rates = published_table(readme, "Input tokens")
    rates = {}
    for size, *expected in published_rates:
        rates[int(size)] = quote_rates(pool, dai, usdc, int(size))
        for name, value, actual in zip(columns[1:], expected, rates[int(size)], strict=True):
            yield f"{size} tokens: {name}", value, fixed(actual, 8), calls
    for column, name, expected in ((0, "Curve", "0.05"), (1, "V2", "5.68")):
        drop = 100 * (1 - rates[1_000_000][column] / rates[1][column])
        yield f"{name} price drop, 1 to 1000000 USDC (%)", expected, fixed(drop, 2), calls
    yield "100 million USDC, Curve DAI per USDC (rounded)", "0.40455", fixed(rates[100_000_000][0], 5), calls
    yield "Initial Curve DAI (millions, rounded)", "41", fixed(Fraction(state["balances"][DAI], 10**24), 0), calls
    yield "Curve marginal DAI/USDC", "0.97954533", fixed(curve, 8), calls
    yield "V2 marginal DAI/USDC", "0.97651177", fixed(v2, 8), calls
    yield "Fee-free gap (bp)", "31.06521", fixed(surplus + hurdle, 5), calls
    yield "Fee hurdle (bp)", "31.09338", fixed(hurdle, 5), calls
    yield "Gap below fee hurdle (bp)", "0.02817", fixed(-surplus, 5), calls
    for name, (size, profit) in zip(("Curve-first", "V2-first"), best, strict=True):
        yield f"{name} best input (micro-USDC)", "0", str(size), calls
        yield f"{name} maximum gross profit (micro-USDC)", "0", str(profit), calls
    dai_back = amount_out(1, usdc, dai)
    yield "1 micro-USDC via V2, first leg (raw DAI)", "973582239219", str(dai_back), calls
    yield "1 micro-USDC via V2, second leg (micro-USDC)", "0", str(pool.exchange_dy(DAI, USDC, dai_back)), calls
    route = Route(pool, dai, usdc, False)
    yield "1 micro-USDC via V2, Python outcome", "revert", "revert" if route.output(1) is None else "swap", calls
    yield "2 micro-USDC via V2, Python return (micro-USDC)", "1", str(route.output(2)), calls


def fork_rows(state, fork, header, calls):
    readme = (ROOT / "README.md").read_text()
    fork_header, *table = published_table(readme, "Fork at")
    published_input = fork_header[0].split()[2]
    pool = CurvePool(state["balances"], state["amplification"], state["fee"])
    dai, usdc = state["dai_usdc"]
    logs = "data/fork/forge.json.gz"
    combined = f"{logs} {header} {calls}"
    yield "B", "Fork block hash", state["block_hash"], fork["block_hash"], "data/fork/run.json " + header
    # The dust test asserts whole-route rollback and a one-unit return for input two.
    yield "B", "V2-first fork dust test (1 reverts and retains input, 2 returns 1)", "pass", (
        "pass" if fork["dust_passed"] else "fail"
    ), logs
    dust = fork["dust"]
    for name, key, expected in (
        ("First fork input (micro-USDC)", "first_input", 1),
        ("First leg of reverted fork trade (raw DAI)", "v2_dai_output", 973_582_239_219),
        ("USDC retained after revert (micro-USDC of input)", "first_retained", 1),
        ("Second fork input (micro-USDC)", "second_input", 2),
        ("USDC returned for second fork input (micro-USDC)", "second_returned", 1),
    ):
        yield "B", name, str(expected), str(dust[key]), logs
    for column, key in enumerate(("curve_first", "v2_first"), 1):
        route = fork["routes"][key]
        name = fork_header[column]
        size, returned = route["input"], route["returned"]
        gross = returned - size
        cost = gas_cost(route["route_gas"], state["base_fee"], state["usdc_weth"])
        net = gross - cost
        python_return = Route(pool, dai, usdc, column == 1).output(size)
        yield "A", name + " Python return (USDC)", table[0][column], token(python_return), calls
        yield "B", name + " input (USDC)", published_input, token(size), logs
        results = [token(returned), token(gross), str(route["curve_gas"]), str(route["route_gas"]),
                   token(cost), token(net)]
        for row, result, kind in zip(table, results, ("B", "B", "B", "B", "A+B", "A+B"), strict=True):
            yield kind, f"{name}: {row[0]}", row[column], result, logs if kind == "B" else combined
        if key == "curve_first":
            svg = figures.measured_figure(state, fork)
            published = (ROOT / "figures" / "quotes-by-size.svg").read_bytes()
            yield "A+B", "Rendered figure SHA-256", hashlib.sha256(published).hexdigest(), (
                hashlib.sha256(svg.encode()).hexdigest()
            ), combined


def audit():
    from fork_replay import replay

    headers = []
    times = []
    for block in (BLOCK - 1, BLOCK):
        archive = Evidence(os.environ.get("RPC_URL", RPC), DATA / "state-rpc", offline=True)
        state = read_snapshot(archive.call, block)
        header, _, calls = [str(path.relative_to(ROOT)) for path in archive.raw_paths]
        headers.append(header)
        times.append(state["timestamp"])
        for name, published, actual, evidence in state_rows(state, header, calls):
            yield block, "A", name, published, actual, evidence
    yield BLOCK, "A", "Time since previous block (seconds)", "12", str(times[1] - times[0]), " ".join(headers)
    for kind, name, published, actual, evidence in fork_rows(state, replay(), header, calls):
        yield BLOCK, kind, name, published, actual, evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="use only the retained files (default)")
    parser.parse_args()
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(("block", "kind", "measurement", "published", "rerun", "evidence (lesson-relative)", "result"))
    matches = True
    for row in audit():
        equal = row[3] == row[4]
        writer.writerow((*row, "match" if equal else "DIFFERS"))
        matches = matches and equal
    return 0 if matches else 1


if __name__ == "__main__":
    sys.exit(main())
