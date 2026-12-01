#!/usr/bin/env python3
"""Compare the November 30 publication with evidence saved for the same markets."""

import argparse
import csv
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import compare
import history
from capture import fetch_clarifications, fetch_metadata
from evidence import Evidence

PURCHASE = compare.stamp("2026-11-30T12:00:26.548Z")
MARKETS = {
    "7266277": "Espanyol", "6930374": "Tampa Bay", "7414488": "NYC high",
    "7414728": "Dallas high", "3215006": "December Fed", "2243297": "Boston", "561229": "Vance",
}
WEATHER = {"7414488", "7414728"}
BOOK_LABELS = {
    "7266277": "Espanyol wins", "6930374": "Tampa Bay wins", "7414488": "NYC high near 61°F",
    "7414728": "Dallas high 60–61°F", "3215006": "Fed cuts 25 bp",
    "2243297": "Boston wins the NBA title", "561229": "Vance wins the presidency",
}
MISSING = "November 30 request records and book bodies unavailable"


def duration(start, end):
    return compare.duration(start, end).removeprefix("0d ")


def hold_estimates(pair, poly, kalshi, purchase):
    """Apply the same reference and fee-independent hold model as compare.print_lock."""
    poly_hold = kalshi_hold = None
    if poly is not None:
        challenge = int(poly.get("customLiveness") or 0) or 7200
        poly_payout = compare.stamp(pair["poly_reference"]) + timedelta(seconds=challenge)
        poly_hold = duration(purchase, poly_payout)
    if kalshi and kalshi.get("expected_expiration_time"):
        kalshi_payout = compare.stamp(kalshi["expected_expiration_time"]) + timedelta(
            seconds=kalshi["settlement_timer_seconds"]
        )
        kalshi_hold = duration(purchase, kalshi_payout)
    later = duration(purchase, max(poly_payout, kalshi_payout)) if poly_hold and kalshi_hold else None
    return poly_hold, kalshi_hold, later


def weather_scenarios(kalshi, purchase):
    """PF-100. Assume a qualifying release in time for the next morning's rule."""
    rule = (kalshi.get("early_close_condition") or "").lower()
    hours = re.search(r"7(?::00)?\s*(?:am\s*)?or\s*8(?::00)?\s*am et", rule)
    if not (hours and "release" in rule and "one week" in rule):
        return None
    holds = []
    for hour in (7, 8):
        determination = datetime(2026, 12, 1, hour, tzinfo=ZoneInfo("America/New_York"))
        payout = determination.astimezone(timezone.utc) + timedelta(seconds=kalshi["settlement_timer_seconds"])
        holds.append(f"{payout:%H:%M} UTC ({duration(purchase, payout)})")
    return holds


def weather_payouts(poly, kalshi, poly_high, kalshi_high, station, report):
    """Direction B in the published hypothetical, using the venues' current brackets."""
    bracket = re.fullmatch(r"(\d+)-(\d+)°F", poly.get("groupItemTitle", ""))
    if not (bracket and station in poly["description"] and report in kalshi["rules_primary"]
            and kalshi.get("strike_type") == "between"):
        return None
    low, high = map(int, bracket.groups())
    poly_no = int(not low <= poly_high <= high)
    kalshi_yes = int(kalshi["floor_strike"] <= kalshi_high <= kalshi["cap_strike"])
    return f"{poly_no} / {kalshi_yes}"


def published_table(readme, heading):
    lines = readme.splitlines()
    index = next(i for i, line in enumerate(lines) if line.startswith(heading))
    table = {}
    for line in lines[index + 2:]:
        if not line.startswith("|"):
            break
        title, *fields = [field.strip() for field in line.strip("|").split("|")]
        table[title] = fields
    return table


class Comparison:
    def __init__(self, output):
        self.tsv = csv.writer(output, delimiter="\t", lineterminator="\n")
        self.tsv.writerow(["Measurement", "Published", "Recomputed", "Comparison", "Evidence"])

    def row(self, name, published, actual, evidence, result=None):
        if result is None:
            result = "unavailable" if actual is None else ("match" if actual == published else "differs")
        self.tsv.writerow([name, published, actual, result, evidence])


def audit_holds(report, metadata, purchase, readme, source):
    holds = published_table(readme, "| Question | Polymarket | Kalshi (expected expiry)")
    for pair in metadata["pairs"]:
        market_id = pair["gamma_id"]
        name = MARKETS[market_id]
        poly, kalshi, _, _ = compare.terms(metadata, pair)
        estimates = hold_estimates(pair, poly, kalshi, purchase)
        for label, published, actual in zip(("Poly", "Kalshi", "later"), holds[name], estimates, strict=True):
            report.row(f"{name} {label} hold", published, actual, source)
        if market_id in WEATHER:
            report.row(f"{name} expected expiry", "2026-12-01T20:00:00Z",
                       kalshi.get("expected_expiration_time") if kalshi else None, source)
            report.row(f"{name} settlement timer, seconds", 300,
                       kalshi.get("settlement_timer_seconds") if kalshi else None, source)
            times = weather_scenarios(kalshi, purchase) if kalshi else None
            report.row(f"{name} conditional payouts (Dec 1)", "12:05 UTC (1d 0h 4m), 13:05 UTC (1d 1h 4m)",
                       ", ".join(times) if times else None, source)
            if market_id == "7414488":
                inputs = (60, 60, "KLGA", "CLINYC")
            else:
                inputs = (60, 62, "KDAL", "CLIDFW")
            if poly and kalshi:
                payout = weather_payouts(poly, kalshi, *inputs)
            else:
                payout = None
            report.row(f"{name} conditional B payout at {inputs[0]}/{inputs[1]}°F (Poly No / Kalshi Yes)",
                       "0 / 0", payout, source)


def compare_range(published, bounds):
    if bounds is None or None in bounds:
        return None, "no candle evidence"
    low, high = map(compare.units, bounds)
    if published == "—":
        return " to ".join(bounds), "candle has quotes; state at the instant unknown"
    value = compare.units(published)
    if low == high:
        return compare.number(low), "fixed candle matches" if value == low else "differs"
    return " to ".join(bounds), "within minute range" if low <= value <= high else "outside minute range"


def audit_books(report, metadata, candles, readme, source):
    table = published_table(readme, "| Question | Poly Yes |")
    for pair in metadata["pairs"]:
        label = BOOK_LABELS[pair["gamma_id"]]
        fields = table[label]
        ticker = pair["kalshi_ticker"]
        minute = candles.get(ticker) or {}
        for side, published in zip(("Poly Yes", "Poly No"), fields[:2]):
            report.row(f"{label} {side} bid/ask", published, None, MISSING)
        for side, published in zip(("yes", "no"), fields[2:4]):
            for edge, price in zip(("bid", "ask"), published.split("/"), strict=True):
                bounds = minute.get("first_minute_quotes", {}).get(f"{side}_{edge}")
                actual, status = compare_range(price, bounds)
                report.row(f"{label} Kalshi {side} {edge}", price, actual, source, status)
        for route, published in zip(("A", "B"), fields[4:], strict=True):
            report.row(f"{label} 100-unit {route} cost", published, None, MISSING)


def printed_arithmetic(report, readme):
    table = published_table(readme, "| Question | Poly Yes |")
    dallas = table[BOOK_LABELS["7414728"]]
    vance = table[BOOK_LABELS["561229"]]
    sources = "README.md, November 30 first-read table and Reading the result (printed inputs only)"
    for name, first, second, expected in (
        ("Dallas best asks B", dallas[1], dallas[2], "0.98"),
        ("Vance best asks A", vance[0], vance[3], "0.997"),
    ):
        asks = [compare.units(side.split("/")[1]) for side in (first, second)]
        report.row(f"{name}, gross arithmetic", expected, compare.number(sum(asks)), sources)
    paragraph = " ".join(readme.split("## Reading the result", 1)[1].split("\n\nEarlier November 30", 1)[0].split())
    values = re.search(r"gave \$([\d.]+) before fees\. Adding \$([\d.]+) on Polymarket and "
                       r"\$([\d.]+) on Kalshi brought the total to \$(\d+\.\d+)", paragraph)
    if not values:
        raise ValueError("Could not find the published Dallas gross, fees and total")
    gross, poly_fee, kalshi_fee, published_total = values.groups()
    total = sum(compare.units(value) for value in (gross, poly_fee, kalshi_fee))
    report.row("Dallas gross plus both fees, arithmetic", published_total, compare.number(total), sources)
    report.row("Dallas B cost per unit for 100, arithmetic", dallas[-1], compare.per_share(total), sources)


def scheduled_open(poly, kalshi):
    """Do the accepting/open and closing timestamps bracket the metadata request interval?"""
    start = compare.stamp("2026-11-30T12:00:08.565Z")
    end = compare.stamp("2026-11-30T12:00:21.602Z")
    if not (poly and kalshi and poly.get("acceptingOrdersTimestamp") and kalshi.get("open_time")
            and kalshi.get("close_time")):
        return None
    closed = poly.get("closedTime")
    if poly["closed"] and not closed:
        return None
    if closed:
        # Gamma also returns ISO offsets without minutes (e.g. "+00").
        closed = re.sub(r"([+-]\d{2})$", r"\1:00", closed)
    return (compare.stamp(poly["acceptingOrdersTimestamp"]) <= start
            and (not closed or end < compare.stamp(closed))
            and compare.stamp(kalshi["open_time"]) <= start and end < compare.stamp(kalshi["close_time"]))


def missing_books(report, readme):
    table = published_table(readme, "| Question whose cost moved")
    for label, values in table.items():
        for field, published in zip(("A range", "B range", "B first to last"), values, strict=True):
            report.row(f"{label} {field}", published, None, MISSING)
    for label, published in (
        ("Open pairs in original replies", "7"),
        ("Metadata request window UTC", "12:00:08.565–12:00:21.602"),
        ("Clarification request window UTC", "12:00:21.611–12:00:25.174"),
        ("First book request window UTC", "12:00:25.174–12:00:26.548"),
        ("Full book request window UTC", "12:00:25.174–12:02:32.414"),
        ("Paired reads; duration range in seconds", "5; 1.230–1.621"),
        ("Directions priced per read; total; below $1", "13/14; 65; 5 (NYC B)"),
        ("Fed Kalshi No, reads missing the ask", "5/5"),
        ("Pairs with all priced directions unchanged", "Espanyol, Tampa Bay, Fed, Boston, Vance"),
        ("Vance A gross / net per unit", "0.997 / 1.0072925"),
        ("Dallas B first best asks, Poly + Kalshi", "0.58 + 0.40 = 0.98"),
        ("Dallas B units at Kalshi best ask", "1"),
        ("Dallas B gross, Poly fee, Kalshi fee, total", "100.9014 + 0.2436 + 1.7144 = 102.8594"),
        ("Weather figure first NYC / Dallas B costs", "0.581047 / 1.028594"),
        ("Dallas B below $1, 09:42:06.134–09:50:53.250 UTC", "11/11"),
        ("Dallas B below $1, 10:08:27.763–10:10:34.581 UTC", "4/5"),
        ("Dallas B above $1, 12:00:25.174–12:02:32.414 UTC", "5/5"),
        ("NYC B below $1, 12:00:25.174–12:02:32.414 UTC", "5/5"),
        ("Book capture SHA-256", "970c2fc80e7db668df79f4305af779595fa234f36df0dafdc7ec89b4bbb3b2b7"),
    ):
        report.row(label, published, None, MISSING)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="read saved files only (the default)")
    parser.add_argument("directory", type=Path, help="capture with fresh metadata for the seven published IDs")
    parser.add_argument("history", type=Path, help="saved historical price and resolution requests")
    args = parser.parse_args()
    report = Comparison(sys.stdout)
    readme = (compare.ROOT / "README.md").read_text(encoding="utf-8")
    read = Evidence(args.directory, offline=True).read
    manifest = json.loads((args.directory / "run.json").read_bytes())
    metadata = fetch_metadata(manifest["pairs"], read)
    source = f"{args.directory.name}/raw (market metadata)"
    audit_holds(report, metadata, PURCHASE, readme, source)
    scheduled = []
    for pair in metadata["pairs"]:
        poly, kalshi, _, _ = compare.terms(metadata, pair)
        scheduled.append(scheduled_open(poly, kalshi))
        report.row(f"{MARKETS[pair['gamma_id']]} Polymarket minimum (current metadata)", 5,
                   poly.get("orderMinSize") if poly else None, source)
    report.row("Pairs whose current opening/closing fields bracket the original metadata read",
               7, sum(scheduled) if None not in scheduled else None, source)
    for key, batch in fetch_clarifications(metadata, read).items():
        report.row(f"Gamma {key} clarifications (current lookup)", 0, len(batch["data"]), source)
    saved = history.reread(Evidence(args.history, offline=True), history.markets(metadata))
    noon = next(row for row in saved["windows"] if row["start"] == history.WINDOWS[-1][0])
    audit_books(report, metadata, noon.get("kalshi", {}), readme,
                f"{args.history.name}/raw/external-api.kalshi.com (minute ending 12:01 UTC)")
    printed_arithmetic(report, readme)
    missing_books(report, readme)


if __name__ == "__main__":
    main()
