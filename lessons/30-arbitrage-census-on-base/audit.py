"""Compare the two census reports and the archived Ethereum rows to lesson 30."""

import argparse
from datetime import datetime, timedelta
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median

import census
import figures
import historical


LESSON = Path(__file__).resolve().parent


def table_rows(text):
    for line in text.splitlines():
        if line.startswith("|"):
            yield [cell.strip().replace("**", "") for cell in line.strip("|").split("|")]


def bilingual_tables(doc):
    # The same two figures identify the sections in both translations.
    sections = doc.split("\n## ")
    observed = next(section for section in sections if "](figures/base-loops.svg)" in section)
    reading = next(section for section in sections if "](figures/match-rates.svg)" in section)
    return {
        "Three boundary rows": [r[1:] for r in table_rows(observed) if len(r) == 4 and r[3].startswith("`")],
        "Transaction rows": [r for r in table_rows(observed) if r[0].startswith("[")],
        # "8 of 12" and "8 / 12" are the same values. Preserve the displayed precision.
        "Base and Ethereum metric rows": [
            [re.findall(r"\d+(?:\.\d+)?%?", cell) for cell in r[1:]]
            for r in table_rows(reading) if len(r) == 3 and re.match(r"\d", r[1])
        ],
    }


def number(text):
    return int(text.replace(",", ""))


def fee_shares(rows):
    """Round only after aggregating the unrounded integer fee and gain ratios."""
    if not rows:
        return [], None, None
    ratios = [Fraction(100 * row["total_fee_wei"], row["gross_raw"]) for row in rows]
    combined = Fraction(100 * sum(row["total_fee_wei"] for row in rows),
                        sum(row["gross_raw"] for row in rows))
    return [two_places(x) + "%" for x in ratios], two_places(combined) + "%", two_places(median(ratios)) + "%"


def two_places(value):
    hundredths = round(100 * value)
    return f"{hundredths // 100}.{hundredths % 100:02d}"


def exact_units(raw, decimals):
    # An even sample can have a median half a base unit above an integer.
    return census.decimal_text(Fraction(raw) / 10**decimals, decimals + 1)


def time_span_ms(first, last):
    delta = datetime.fromisoformat(last["utc"]) - datetime.fromisoformat(first["utc"])
    return delta // timedelta(milliseconds=1)


def display_time(header):
    return header["utc"].split("T")[1].split("+")[0].rstrip("0").rstrip(".")


def published_transactions(observed):
    rows = {}
    for cells in table_rows(observed):
        if not cells[0].startswith("["):
            continue
        match = re.fullmatch(r"\[([\d,]+)\]\(https://basescan\.org/tx/(0x[0-9a-f]{64})\)", cells[0])
        block, tx_hash = match.groups()
        position, length = map(int, cells[1].split("/"))
        gain, symbol = cells[3].split()
        rows[tx_hash] = {
            "block": number(block), "position": position, "transactions_in_block": length,
            "pools": int(cells[2]), "gross_gain": gain, "symbol": symbol,
            "l2_execution_wei": number(cells[4]), "l1_data_wei": number(cells[5]),
            "total_fee_wei": number(cells[6]),
        }
    return rows


def transaction_values(row):
    token = row["start_token"]
    symbol, decimals = census.TOKEN_UNITS.get(token, (token, 0))
    return {key: row[key] for key in ("block", "position", "transactions_in_block", "pools",
                                       "l2_execution_wei", "l1_data_wei", "total_fee_wei")} | {
        "symbol": symbol, "gross_gain": exact_units(row["gross_raw"], decimals),
    }


def observed_checks(check, observed, report):
    headers = [row for row in table_rows(observed) if len(row) == 4 and row[3].startswith("`")]
    for (label, block, utc, block_hash), key in zip(headers, ("parent", "first_block", "last_block"),
                                                   strict=True):
        check(label, {"number": number(block), "utc": f"2026-11-30T{utc}+00:00",
                      "hash": block_hash.strip("`")}, report[key])

    expected = published_transactions(observed)
    rows = report["transactions"]
    actual = {row["hash"]: transaction_values(row) for row in rows}
    check("Transaction hashes in table order", list(expected), [row["hash"] for row in rows])
    for tx_hash in sorted(expected.keys() | actual.keys()):
        check(tx_hash, expected.get(tx_hash), actual.get(tx_hash))

    outcomes = report["receipts_by_result"]
    check("Receipts", 7892, report["receipts"])
    check("Receipts by first outcome", {
        "failed": 1452, "fewer_than_two_swaps": 6247, "arbitrage": 12, "unknown_pool": 105,
        "unresolved_v4": 46, "not_simple_cycle": 28, "amount_mismatch": 1, "unsupported_swap": 1,
    }, outcomes)
    candidates = report["receipts"] - outcomes.get("failed", 0) - outcomes.get("fewer_than_two_swaps", 0)
    check("Candidates", 193, candidates)
    check("Rejected candidates", 181, candidates - len(rows))
    unverified = report["candidates_with_unverified_pool_by_result"]
    check("Candidates with unverified emitters", 122, sum(unverified.values()))
    check("Unverified emitters by first outcome",
          {"unknown_pool": 105, "unresolved_v4": 16, "unsupported_swap": 1}, unverified)
    check("Unresolved receipts with just one V4 log from an unofficial manager", 3,
          report["unresolved_with_only_unofficial_v4"])
    check("Matches removed by the sandwich screen", 0, outcomes.get("sandwich_unwind", 0))
    check("Blocks by match count", {"0": 290, "1": 9, "3": 1}, report["blocks_by_arbitrage_count"])
    weth = [row for row in rows if row["start_token"] == census.WETH]
    usdc = [row for row in rows if row["start_token"] == census.USDC]
    check("WETH gains above their own fee", 8, sum(r["gross_raw"] > r["total_fee_wei"] for r in weth))
    check("Total WETH gain", "0.000050083352655856", exact_units(sum(r["gross_raw"] for r in weth), 18))
    check("Fees on WETH routes, wei", 26753320371550, sum(r["total_fee_wei"] for r in weth))
    check("USDC gains", 4, len(usdc))
    check("Total USDC gain", "0.021594", exact_units(sum(r["gross_raw"] for r in usdc), 6))
    check("Median USDC gain", "0.004713",
          exact_units(median(Fraction(r["gross_raw"]) for r in usdc), 6) if usdc else None)
    check("L2 execution, wei", 37910916316726, sum(r["l2_execution_wei"] for r in rows))
    check("L1 data, wei", 38404538450, sum(r["l1_data_wei"] for r in rows))
    check("Operator fees, wei", [0], sorted({r["operator_wei"] for r in rows}))
    senders = report["transactions_by_sender"]
    targets = report["transactions_by_target"]
    check("Distinct senders", 11, len(senders))
    check("Senders with two matches", 1, list(senders.values()).count(2))
    check("Counts by target", [1, 1, 5, 5], sorted(targets.values()))
    published_targets = re.findall(r"\]\(https://basescan\.org/address/(0x[0-9a-f]{40})\)", observed)
    check("Five-match targets", sorted(published_targets), sorted(t for t, n in targets.items() if n == 5))
    positions = [(r["position"] - 1, r["transactions_in_block"] - r["position"]) for r in rows]
    check("More / fewer transactions before than after", [6, 5],
          [sum(a > b for a, b in positions), sum(a < b for a, b in positions)])
    check("Equal numbers before and after", [[64255543, 34, 33, 33]],
          [[r["block"], r["position"], a, b] for r, (a, b) in zip(rows, positions) if a == b])
    check("Positions in block 64,255,550", [[5, 30], [9, 30], [21, 30]],
          [[r["position"], r["transactions_in_block"]] for r in rows if r["block"] == 64255550])
    check("Blocks with two leading deposits", 300, report["blocks_with_two_leading_deposits"])
    check("Matched swap signatures", {"v2_v3_only": 5, "v4": 1, "other_base": 6},
          report["matched_signature_groups"])
    check("Losing openings", 0, report["losing_openings"])

    shares, combined, middle = fee_shares(weth)
    alt = next(line for line in observed.splitlines() if line.endswith("](figures/base-loops.svg)"))
    check("Figure 1 fee shares in table order, then combined and median",
          re.findall(r"[\d.]+%", alt), shares + [combined, middle])
    routes = [(r["block"], r["position"], r["gross_raw"], r["total_fee_wei"]) for r in weth]
    svg_check(check, "base-loops.svg", figures.base_loops(routes) if routes else None)


def svg_check(check, name, rendered):
    expected = (LESSON / "figures" / name).read_bytes()
    actual = sha256(rendered.encode()).hexdigest() if rendered else None
    check(name + " SHA-256", sha256(expected).hexdigest(), actual)


def metric_table(report, weth):
    rows = report["transactions"]
    routes = [row for row in rows if row["start_token"] == weth]
    _, combined, middle = fee_shares(routes)
    count, blocks, elapsed = len(rows), report["blocks"], report["elapsed_ms"]
    return {
        "Matches / blocks / minutes": f"{count} / {blocks} / {Fraction(elapsed, 60000)}",
        "Matches per block": two_places(Fraction(count, blocks)),
        "Matches per minute": two_places(Fraction(60000 * count, elapsed)),
        "WETH-gain transactions": f"{len(routes)} of {count}",
        "Median gross gain in WETH, WETH routes only":
            exact_units(median(Fraction(r["gross_raw"]) for r in routes), 18) if routes else None,
        "Median fee in ETH, all matches":
            exact_units(median(Fraction(r["total_fee_wei"]) for r in rows), 18) if rows else None,
        "Total fees / total gross gain, WETH routes only": combined,
        "Median of each WETH route's fee / gain": middle,
    }


def compare(directory, full_ethereum=False):
    def report(name):
        return json.loads((directory / name).read_bytes())

    base, earlier, eth = (report(name) for name in ("base.json", "earlier-base.json", "ethereum.json"))
    doc = (LESSON / "README.md").read_text(encoding="utf-8")
    observed, reading = doc.split("\n## Observed\n", 1)[1].split("\n## Reading the result\n", 1)
    reading = reading.split("\n## ", 1)[0]
    records = []

    def check(metric, published, actual):
        records.append(dict(evidence=evidence, metric=metric, published=published,
                            actual=actual, agrees=published == actual))

    evidence = "base.json"
    observed_checks(check, observed, base)
    check("From parent / first included to end, milliseconds", [60000, 59800],
          [base["elapsed_ms"], time_span_ms(base["first_block"], base["last_block"])])

    evidence = "earlier-base.json"
    check("Earlier Base inclusive range", [64234373, 64234672],
          [earlier["first_block"]["number"], earlier["last_block"]["number"]])
    check("Earlier Base duration, milliseconds", 60000, earlier["elapsed_ms"])
    check("Earlier Base matches", 4, len(earlier["transactions"]))
    earlier_weth = [r for r in earlier["transactions"] if r["start_token"] == census.WETH]
    check("Earlier Base WETH matches", 1, len(earlier_weth))
    check("Earlier Base WETH fee share", "97.87%", fee_shares(earlier_weth)[1])

    evidence = "ethereum.json"
    check("Ethereum parent / first / last blocks", [26527424, 26527425, 26527474],
          [eth[key]["number"] for key in ("parent", "first_block", "last_block")])
    check("Ethereum parent / first / last UTC",
          ["2026-11-30T10:14:23.000+00:00", "2026-11-30T10:14:35.000+00:00",
           "2026-11-30T10:24:23.000+00:00"], [eth[k]["utc"] for k in ("parent", "first_block", "last_block")])
    check("Ethereum parent / first to last, milliseconds", [600000, 588000],
          [eth["elapsed_ms"], time_span_ms(eth["first_block"], eth["last_block"])])
    check("USDT in archived Ethereum rows", 1, sum(r["start_token"] == historical.USDT for r in eth["transactions"]))
    check("Ethereum archived rows with different fields", [], eth["archive_comparison"])
    check("Losing openings reported by the archived Ethereum scan", 0, eth["archived_losing_openings"])

    table_reports = [("base.json", 0, metric_table(base, census.WETH)),
                     ("ethereum.json", 1, metric_table(eth, historical.WETH))]
    if full_ethereum:
        evidence = "ethereum-full.json"
        full = report(evidence)
        check("Rescanned Ethereum rows differing from the archive", [], full["archive_comparison"])
        check("Losing openings in complete Ethereum window", 0, full["losing_openings"])
        table_reports.append((evidence, 1, metric_table(full, historical.WETH)))

    published_table = {cells[0]: cells[1:] for cells in table_rows(reading)}
    for evidence, column, values in table_reports:
        for label, actual in values.items():
            published = published_table[label][column]
            if label.startswith("Median fee in ETH") and actual is not None:
                # Preserve the published precision, including any extra half wei in the replay.
                whole, _, decimal = actual.partition(".")
                places = len(published.partition(".")[2])
                actual = whole + "." + decimal.ljust(places, "0")
            check(label, published, actual)

    evidence = "base.json + ethereum.json"
    windows = [(name, display_time(r["parent"]) + "–" + display_time(r["last_block"]), len(r["transactions"]))
               for name, r in (("Base", base), ("Ethereum", eth))]
    rates = [(label, [values[label] for _, _, values in table_reports[:2]]) for label, _ in figures.RATES]
    svg_check(check, "match-rates.svg", figures.match_rates(windows, rates))
    evidence = "README.md tables verified above"
    zh_tables = bilingual_tables((LESSON / "README.zh.md").read_text(encoding="utf-8"))
    for table, english in bilingual_tables(doc).items():
        check("README.zh.md: " + table, zh_tables[table], english)
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, help="directory containing base.json, earlier-base.json and ethereum.json")
    parser.add_argument("--full-ethereum", action="store_true", help="also check the full scan in ethereum-full.json")
    args = parser.parse_args()
    records = compare(args.reports, args.full_ethereum)
    failures = sum(not record["agrees"] for record in records)
    print(json.dumps({"comparisons": records, "matches": len(records) - failures, "mismatches": failures}, indent=2))
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
