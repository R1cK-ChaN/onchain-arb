"""Compare the published values with saved census reads and complete Forge logs."""

import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

import figures
import report

LESSON = Path(__file__).resolve().parent
MAIN = figures.BLOCK
BLOCKS = (26_499_575, 26_527_315, MAIN)
COUNTS = dict(zip(BLOCKS, (28, 27, 29)))
INVENTORY = "Pool inventory and largest payout"
ABSENT = "(absent)"
SUMMARY_FIELDS = (
    ("Both pools paid", "Only the cheaper pool paid", "Only the dearer pool paid", "Neither pool paid"),
    ("Paid at ceiling", "Paid below ceiling", "No credit"),
    ("Readable balances", "Inventory sample", "Reserve mismatches", "Idle changes"),
    ("Funded wallets", "Sold to C", "Sold to D", "Delivered to peer"),
    ("Gains at original input", "Routes and inputs tried", "Gaining routes", "Break-even routes",
     "Losing completed routes", "Tokens gaining", "Tokens clearing allowance", "Allowance (wei)"),
    ("USDC control return (wei)", "USDC control input (wei)"),
)


def observed_values(markdown):
    """Keep individual table cells, summary sentences and the derived bound."""
    lines = markdown.split("## Observed at block ", 1)[1].split("\n## ", 1)[0].splitlines()
    values = {"Observed block": lines[0]}
    section = ""
    columns = None
    summary = 0
    for line in lines[1:]:
        if line.startswith("### "):
            section = line[4:]
            columns = None
        elif line.startswith("|"):
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            if columns is None:
                columns = cells
            elif not all(cell == "---" for cell in cells):
                if len(cells) != len(columns):
                    raise ValueError(f"wrong number of columns in {section}")
                for i, (column, cell) in enumerate(zip(columns[1:], cells[1:]), 1):
                    key = f"{section}, row {cells[0]}, {i} {column}"
                    if key in values:
                        raise ValueError(f"duplicate table cell {key}")
                    values[key] = cell
        elif line.startswith("- "):
            numbers = re.findall(r"\d+(?:,\d{3})*", line)
            fields = SUMMARY_FIELDS[summary] if summary < len(SUMMARY_FIELDS) else ()
            for i, number in enumerate(numbers):
                name = fields[i] if i < len(fields) else f"Summary {summary + 1}, value {i + 1}"
                values[name] = number.replace(",", "")
            summary += 1
        elif "rows follow the saved census order" in line:
            values["Census order length"] = re.search(r"\d+", line).group()
        elif line.startswith("The fixed-share upper bound"):
            values["Fixed-share upper bound rows"] = line
    return values


def published_tokens(observed):
    return [observed[f"{INVENTORY}, row {i}, 1 Token"].strip("`") for i in range(1, COUNTS[MAIN] + 1)]


def compare_values(block, source, expected, actual):
    """A missing file is unverified. A missing value in a supplied file is a difference."""
    for key in dict.fromkeys([*expected, *(actual or {})]):
        published = str(expected.get(key, ABSENT))
        measured = str(actual.get(key, ABSENT)) if actual is not None else ""
        status = "unverified" if actual is None else "match" if published == measured else "differs"
        yield block, key, published, measured, status, f"{block}/{source}"


def numbered(prefix, values):
    return {f"{prefix}, row {i}": value for i, value in enumerate(values, 1)}


def figure_values(counts, svg_bytes):
    block, payouts, gains, cleared = counts
    return {"Figure block": block, "Figure candidate count": sum(n for _, n in payouts),
            **{f"Figure: {label}": count for label, count in (*payouts, *gains)},
            "Figure: cleared allowance": cleared, "Figure SHA-256": hashlib.sha256(svg_bytes).hexdigest()}


def census_comparison(directory, block, observed):
    def load(name):
        path = directory / name
        if path.exists():
            data = json.loads(path.read_text())
            if data["block"] != block:
                raise ValueError(f"wrong block in {path}")
            return data

    expected = {"Census gas units": 177_185}
    actual = None
    if block in (BLOCKS[0], MAIN):
        expected["Census allowance (wei)"] = {BLOCKS[0]: 26_203_628_124_940, MAIN: 36_884_788_025_805}[block]
    if block == MAIN:
        expected["Base fee (wei per gas)"] = 208_171_053
        expected.update(numbered("Cheaper venue", [observed[f"{INVENTORY}, row {i}, 2 C"]
                                                  for i in range(1, COUNTS[MAIN] + 1)]))
    census = load("census.json")
    if census is not None:
        actual = {"Census gas units": census["gasUnits"]}
        if "Census allowance (wei)" in expected:
            actual["Census allowance (wei)"] = census["gasAllowanceWei"]
        if block == MAIN:
            actual["Base fee (wei per gas)"] = census["baseFeePerGas"]
            actual.update(numbered("Cheaper venue", census["cheapVenue"]))
    yield from compare_values(block, "census.json", expected, actual)

    expected = {"Census candidate count": COUNTS[block]}
    if block == MAIN:
        expected.update(numbered("Selected token", published_tokens(observed)))
        expected["Row 9 census input (wei)"] = 507_911_645_800_098
    selected = load("candidates.json")
    actual = None
    if selected is not None:
        actual = {"Census candidate count": len(selected["tokens"])}
        if block == MAIN:
            actual.update(numbered("Selected token", selected["tokens"]))
            if len(selected["inputs"]) >= 9:
                actual["Row 9 census input (wei)"] = selected["inputs"][8]
    yield from compare_values(block, "candidates.json", expected, actual)
    if block == MAIN:
        prepared = load("sample.json")
        pools = None if prepared is None else {
            "Distinct candidate pools": len(set(prepared["sushi"]) | set(prepared["uni"]))}
        yield from compare_values(block, "sample.json", {"Distinct candidate pools": 58}, pools)


def published_fork_values(block):
    if block == BLOCKS[0]:
        return {"Tokens gaining at census input": 0, "Tokens clearing allowance": 1,
                "Best gain for present row 22 (wei)": 46_102_904_821_720}
    if block == BLOCKS[1]:
        return {"Tokens gaining before gas": 4, "Tokens clearing allowance": 0}
    return {"Row 9 direct input (wei)": 507_911_645_800_098,
            "Row 9 direct return (wei)": 257_141_421_891_991,
            "Row 9 direct loss (wei)": 250_770_223_908_107,
            "Largest gain in sample (wei)": 16_280_789_438_542,
            "Buy-stage dust": 46, "Sell-stage dust": 60,
            "Quotes checked by the fork": 29, "Pool token pairs checked by the fork": 58}


def measured_fork_values(block, header, cases, row22_token):
    _, _, base_fee, _, gas_units = header
    if gas_units is None:
        raise ValueError("the run is missing its gas allowance")
    gains = [[trip for trip in case.trips if trip.status == "ok" and trip.net > 0] for case in cases]
    cleared = sum(any(trip.net > base_fee * gas_units for trip in trips) for trips in gains)
    if block == BLOCKS[0]:
        target = [trips for case, trips in zip(cases, gains) if case.token == row22_token]
        return {"Tokens gaining at census input": sum(any(trip.size == case.input for trip in trips)
                                                     for case, trips in zip(cases, gains)),
                "Tokens clearing allowance": cleared,
                "Best gain for present row 22 (wei)": max((trip.net for trips in target for trip in trips), default=0)}
    if block == BLOCKS[1]:
        return {"Tokens gaining before gas": sum(bool(trips) for trips in gains), "Tokens clearing allowance": cleared}
    result = {"Largest gain in sample (wei)": max((trip.net for trips in gains for trip in trips), default=0),
              "Quotes checked by the fork": len(cases), "Pool token pairs checked by the fork": 2 * len(cases)}
    for stage in ("buy", "sell"):
        result[f"{stage.title()}-stage dust"] = sum(trip.stage == stage and trip.status == "dust"
                                                  for case in cases for trip in case.trips)
    if len(cases) >= 9:
        original = next((trip for trip in cases[8].trips if trip.route == 0 and trip.size == cases[8].input), None)
        if original and original.status == "ok":
            result.update({"Row 9 direct input (wei)": original.size, "Row 9 direct return (wei)": original.back,
                           "Row 9 direct loss (wei)": -original.net})
    return result


def comparisons(root, block, readme):
    directory = root / str(block)
    observed = observed_values(readme)
    yield from census_comparison(directory, block, observed)
    expected = published_fork_values(block)
    actual = generated = measured_figure = None
    log = directory / "fork.log"
    if log.is_file() and log.stat().st_size:
        with log.open() as stream:
            header, control, cases = report.parse(stream)
        if header[0] != block:
            raise ValueError(f"wrong block in {log}")
        actual = measured_fork_values(block, header, cases, published_tokens(observed)[21])
        if block == MAIN:
            generated = observed_values(report.render(header, control, cases))
            counts = figures.measured_counts(header, cases)
            measured_figure = figure_values(counts, figures.payout_and_gains(*counts).encode())
    yield from compare_values(block, "fork.log", expected, actual)
    if block == MAIN:
        yield from compare_values(block, "fork.log", observed, generated)
        published = (LESSON / "figures/payouts-and-gains.svg").read_bytes()
        counts = (figures.BLOCK, figures.PAYOUTS, figures.GAINS, figures.CLEARED_ALLOWANCE)
        yield from compare_values(block, "fork.log", figure_values(counts, published), measured_figure)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=LESSON / "data" / "online")
    parser.add_argument("--block", type=int, choices=BLOCKS)
    parser.add_argument("--offline", action="store_true", help="read local files only (the default)")
    args = parser.parse_args()
    readme = (LESSON / "README.md").read_text()
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(("block", "measurement", "published", "rerun", "status", "source"))
    different = False
    for block in ([args.block] if args.block else BLOCKS):
        for row in comparisons(args.root, block, readme):
            writer.writerow(row)
            different |= row[4] == "differs"
    return int(different)


if __name__ == "__main__":
    sys.exit(main())
