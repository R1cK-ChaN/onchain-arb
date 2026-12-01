#!/usr/bin/env python3
"""Re-read market terms, resolutions and price histories for the published windows."""

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

from capture import KALSHI, ROOT, fetch_metadata
from compare import UNIT, aligned_tokens, number, units
from evidence import Evidence, Unavailable

PRICES = "https://clob.polymarket.com/batch-prices-history"
RESOLUTIONS = "https://data-api.polymarket.com/v2/resolutions"
WINDOWS = (
    ("2026-11-30T09:42:06.134Z", "2026-11-30T09:50:53.250Z"),
    ("2026-11-30T10:08:27.763Z", "2026-11-30T10:10:34.581Z"),
    ("2026-11-30T12:00:25.174Z", "2026-11-30T12:02:32.414Z"),
)


def epoch_ms(text):
    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    delta = dt - datetime(1970, 1, 1, tzinfo=timezone.utc)
    return (delta.days * 86400 + delta.seconds) * 1000 + delta.microseconds // 1000


def by_id(rows, field, requested):
    result = {}
    for row in rows:
        key = row[field]
        if key not in requested or key in result:
            raise ValueError(f"Unexpected or repeated {field} {key}")
        result[key] = row
    return result


def fields(record, names):
    return {key: record[key] for key in names.split() if key in record}


def markets(metadata):
    pairs = metadata["pairs"]
    gamma = by_id(metadata["gamma"]["data"], "id", {p["gamma_id"] for p in pairs})
    rows = []
    for pair in pairs:
        ticker = pair["kalshi_ticker"]
        row = {"gamma_id": pair["gamma_id"], "kalshi_ticker": ticker}
        poly = gamma.get(pair["gamma_id"])
        if poly:
            yes, no = aligned_tokens(poly, pair["poly_yes"])
            row["poly"] = fields(poly, "conditionId question description resolutionSource version "
                                  "outcomes outcomePrices closed umaResolutionStatus customLiveness "
                                  "feesEnabled feeSchedule")
            row["poly"].update(yes_token=yes, no_token=no, yes_label=pair["poly_yes"])
        event = metadata["events"][ticker.rsplit("-", 1)[0]]["data"]
        if event:
            k = next((k for k in event["markets"] if k["ticker"] == ticker), None)
            if k is not None:
                if k["yes_sub_title"] != pair["kalshi_yes"]:
                    raise ValueError(f"Kalshi Yes label changed for {ticker}: {k['yes_sub_title']}")
                series = metadata["series"][event["event"]["series_ticker"]]["data"]["series"]
                row["kalshi"] = fields(k, "title yes_sub_title rules_primary rules_secondary "
                                       "early_close_condition close_time expected_expiration_time "
                                       "latest_expiration_time settlement_timer_seconds status result "
                                       "settlement_ts settlement_value_dollars fee_waiver_expiration_time")
                row["series"] = fields(series, "ticker fee_type fee_multiplier contract_terms_url")
                row["event"] = fields(event["event"], "settlement_sources fee_type_override "
                                      "fee_multiplier_override")
        rows.append(row)
    return rows


def chart_points(points, start, end):
    prices = [units(p["p"]) for p in points if start <= p["t"] * 1000 <= end]
    if any(price > UNIT for price in prices):
        raise ValueError("Chart price outside the unit interval")
    return {"count": len(prices), "low": number(min(prices)) if prices else None,
            "high": number(max(prices)) if prices else None}


def quote_bounds(side, complement=False):
    if side.get("low_dollars") is None or side.get("high_dollars") is None:
        return None
    low, high = units(side["low_dollars"]), units(side["high_dollars"])
    if not 0 <= low <= high <= UNIT:
        raise ValueError("Invalid candle quote range")
    if complement:
        low, high = UNIT - high, UNIT - low
    return [number(low), number(high)]


def candle_summary(candles, start, end):
    periods = {}
    for candle in candles:
        ts = candle["end_period_ts"]
        if ts % 60 or ts in periods:
            raise ValueError(f"Unexpected one-minute candle end {ts}")
        if ts * 1000 > start and (ts - 60) * 1000 <= end:
            periods[ts] = candle
    first_end = (start // 60000 + 1) * 60
    first = periods.get(first_end)
    result = {"overlapping_minutes": len(periods)}
    if first:
        result["first_minute_end_ts"] = first_end
        result["first_minute_quotes"] = {
            "yes_bid": quote_bounds(first["yes_bid"]),
            "yes_ask": quote_bounds(first["yes_ask"]),
            "no_bid": quote_bounds(first["yes_ask"], complement=True),
            "no_ask": quote_bounds(first["yes_bid"], complement=True),
        }
    return result


def clob_outcomes(source, poly):
    reply = source.read(f"https://clob.polymarket.com/markets/{poly['conditionId']}", allow_missing=True)
    market = reply["data"]
    if market is None:
        return None
    if market["condition_id"] != poly["conditionId"]:
        raise ValueError("Unexpected CLOB market")
    ordered = [poly["yes_token"], poly["no_token"]]
    tokens = by_id(market["tokens"], "token_id", ordered)
    return {"closed": market["closed"],
            "tokens": [fields(tokens[token], "token_id outcome winner") for token in ordered]}


def contract_terms(source, rows):
    urls = {row["series"]["contract_terms_url"] for row in rows if "series" in row}
    documents = {}
    for url in sorted(urls):
        if not re.fullmatch(r"https://assets\.kalshi\.com/contract_terms/[A-Za-z0-9_-]+\.pdf", url):
            raise ValueError("Unexpected Kalshi contract-terms URL")
        try:
            pdf = source.read(url, as_bytes=True)["data"]
        except Unavailable as error:
            documents[url] = {"error": str(error)}
            continue
        if not pdf.startswith(b"%PDF-") or not pdf.rstrip().endswith(b"%%EOF"):
            raise ValueError(f"Invalid contract PDF from {url}")
        documents[url] = {"bytes": len(pdf), "sha256": hashlib.sha256(pdf).hexdigest()}
    return documents


def reread(source, rows):
    conditions = [r["poly"]["conditionId"] for r in rows if "poly" in r]
    tickers = [r["kalshi_ticker"] for r in rows]
    tokens = [r["poly"][k] for r in rows if "poly" in r for k in ("yes_token", "no_token")]
    if conditions:
        try:
            reply = source.read(RESOLUTIONS + "?" + urlencode({"condition": ",".join(conditions)}))
            results = by_id(reply["data"]["data"], "condition_id", conditions)
            for row in rows:
                if "poly" in row:
                    resolution = results.get(row["poly"]["conditionId"])
                    row["resolution"] = (fields(resolution, "status payouts resolved_at resolved_block")
                                         if resolution is not None else None)
        except Unavailable as error:
            for row in rows:
                if "poly" in row:
                    row["resolution_error"] = str(error)
    # A lifecycle record can mark a market resolved and omit the payout
    # vector (PF-95). Check the winning token reported by the public CLOB.
    for row in rows:
        resolution = row.get("resolution") or {}
        if row.get("poly", {}).get("closed") and resolution.get("payouts") is None:
            try:
                row["clob_outcomes"] = clob_outcomes(source, row["poly"])
            except Unavailable as error:
                row["clob_outcomes_error"] = str(error)
    windows = []
    for start_text, end_text in WINDOWS:
        start, end = epoch_ms(start_text), epoch_ms(end_text)
        window = {"start": start_text, "end": end_text}
        if tokens:
            try:
                reply = source.read(PRICES, {"markets": tokens, "start_ts": start // 1000,
                                            "end_ts": (end + 999) // 1000, "fidelity": 1})
                chart = reply["data"]["history"]
                if set(chart) - set(tokens):
                    raise ValueError("Unexpected token in Polymarket history")
                window["poly"] = {token: chart_points(chart[token], start, end) if token in chart else None
                                  for token in tokens}
            except Unavailable as error:
                window["poly_error"] = str(error)
        # Request the minute containing each edge. Candle highs and lows cover
        # the whole minute, including its portion outside the observed window.
        query = urlencode({"market_tickers": ",".join(tickers), "start_ts": start // 60000 * 60,
                           "end_ts": (end // 60000 + 1) * 60, "period_interval": 1})
        try:
            reply = source.read(f"{KALSHI}/markets/candlesticks?{query}")
            books = by_id(reply["data"]["markets"], "market_ticker", tickers)
            window["kalshi"] = {
                ticker: candle_summary(books[ticker]["candlesticks"], start, end) if ticker in books else None
                for ticker in tickers
            }
        except Unavailable as error:
            window["kalshi_error"] = str(error)
        windows.append(window)
    return {"markets": rows, "windows": windows, "contract_terms": contract_terms(source, rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="raw capture with fresh market metadata")
    parser.add_argument("directory", type=Path, help="store for supplementary history requests")
    parser.add_argument("--offline", action="store_true", help="use only the two saved request stores")
    args = parser.parse_args()
    if not all(p.resolve().parent == (ROOT / "data").resolve() for p in (args.capture, args.directory)):
        parser.error("use capture and history directories directly under this lesson's data/")
    manifest = json.loads((args.capture / "run.json").read_bytes())
    metadata = fetch_metadata(manifest["pairs"], Evidence(args.capture, offline=True).read)
    result = reread(Evidence(args.directory, offline=args.offline), markets(metadata))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, RuntimeError, ValueError) as error:
        sys.exit(f"Cannot audit market history: {error}")
